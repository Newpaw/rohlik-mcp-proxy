"""
Rohlik MCP Proxy Server

A reverse proxy that forwards MCP requests to the Rohlik MCP service
while injecting authentication headers from a base64url path token
(with optional environment variable fallback).
"""

import os
import logging
import base64
import binascii
import json
import time
from typing import Any

import jwt  # PyJWT
from jwt import PyJWKClient

from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response, PlainTextResponse, StreamingResponse
from starlette.routing import Route
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
import httpx
import uvicorn


def _env_flag(name: str, default: bool = False) -> bool:
    """Parse an environment flag like 1/0, true/false, yes/no."""
    raw = os.getenv(name)
    if raw is None:
        return default
    value = raw.strip().lower()
    if value in {"1", "true", "yes", "y", "on"}:
        return True
    if value in {"0", "false", "no", "n", "off"}:
        return False
    return default

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)
logging.getLogger("httpx").setLevel(logging.WARNING)
ACCESS_LOG_ENABLED = _env_flag("ACCESS_LOG", True)
if not ACCESS_LOG_ENABLED:
    logging.getLogger("uvicorn.access").setLevel(logging.WARNING)

# Environment variables - optional fallback auth
RHL_EMAIL = os.getenv("RHL_EMAIL")
RHL_PASS = os.getenv("RHL_PASS")
ROHLIK_MCP_URL: str = os.getenv("ROHLIK_MCP_URL", "https://mcp.rohlik.cz/mcp")

# Optional OAuth/OIDC protection for the proxy itself.
# Use this when your MCP client (e.g. ChatGPT web UI) can do OAuth.
OAUTH_REQUIRED = _env_flag("OAUTH_REQUIRED", False)
OAUTH_JWKS_URL = os.getenv("OAUTH_JWKS_URL")  # e.g. https://issuer/.well-known/jwks.json
OAUTH_ISSUER = os.getenv("OAUTH_ISSUER")      # optional strict check
OAUTH_AUDIENCE = os.getenv("OAUTH_AUDIENCE")  # optional strict check
# For discovery (RFC 9728) — helps clients know which authorization server to use.
OAUTH_AUTH_SERVERS = [s.strip() for s in (os.getenv("OAUTH_AUTH_SERVERS") or "").split(",") if s.strip()]

_jwk_client: PyJWKClient | None = None
_jwk_client_inited_at = 0.0

logger.info(f"Rohlik MCP Proxy configured for {ROHLIK_MCP_URL}")
if OAUTH_REQUIRED:
    if not OAUTH_JWKS_URL:
        logger.warning("OAUTH_REQUIRED=1 but OAUTH_JWKS_URL is not set — auth will fail closed.")
    else:
        logger.info("OAuth protection is ENABLED (OAUTH_REQUIRED=1)")
if RHL_EMAIL and RHL_PASS:
    logger.info("Default authentication loaded from environment variables")
else:
    logger.info("No default authentication found; expecting base64 credentials in URL path")


def _decode_auth_token(auth_b64: str) -> tuple[str, str]:
    """Decode a base64url token in the form email:password."""
    padding = "=" * (-len(auth_b64) % 4)
    try:
        decoded = base64.urlsafe_b64decode((auth_b64 + padding).encode("ascii")).decode("utf-8")
    except (binascii.Error, UnicodeDecodeError):
        raise ValueError("Invalid base64 credentials")

    if ":" not in decoded:
        raise ValueError("Invalid credential format. Expected email:password.")

    email, password = decoded.split(":", 1)
    if not email or not password:
        raise ValueError("Invalid credential format. Expected email:password.")

    return email, password


def _get_jwk_client() -> PyJWKClient:
    """Get (and periodically refresh) the JWK client."""
    global _jwk_client, _jwk_client_inited_at
    if not OAUTH_JWKS_URL:
        raise RuntimeError("OAUTH_JWKS_URL is not set")

    now = time.time()
    # Re-init every 10 minutes to pick up key rotation.
    if _jwk_client is None or (now - _jwk_client_inited_at) > 600:
        _jwk_client = PyJWKClient(OAUTH_JWKS_URL)
        _jwk_client_inited_at = now
    return _jwk_client


def _verify_bearer_token(authz: str) -> dict[str, Any]:
    """Verify an OAuth/OIDC Bearer token (JWT) using JWKS."""
    if not authz or not authz.lower().startswith("bearer "):
        raise ValueError("Missing Bearer token")
    token = authz.split(" ", 1)[1].strip()
    if not token:
        raise ValueError("Missing Bearer token")

    jwk_client = _get_jwk_client()
    signing_key = jwk_client.get_signing_key_from_jwt(token)

    options = {
        "verify_signature": True,
        "verify_exp": True,
        "verify_aud": bool(OAUTH_AUDIENCE),
        "verify_iss": bool(OAUTH_ISSUER),
    }

    return jwt.decode(
        token,
        signing_key.key,
        algorithms=["RS256", "ES256", "EdDSA"],
        audience=OAUTH_AUDIENCE,
        issuer=OAUTH_ISSUER,
        options=options,
    )


def _should_authenticate(request: Request) -> bool:
    if request.method == "OPTIONS":
        return False
    path = request.url.path
    # Protect only the MCP routes.
    return path == "/mcp" or path.startswith("/mcp/")


async def _auth_guard(request: Request) -> Response | None:
    """Return a 401/403 Response if auth fails; otherwise None."""
    if not OAUTH_REQUIRED:
        return None
    if not _should_authenticate(request):
        return None

    if not OAUTH_JWKS_URL:
        return PlainTextResponse("OAuth is enabled but JWKS is not configured", status_code=500)

    try:
        # Primary: standard OAuth header
        authz = request.headers.get("authorization", "")
        if authz and authz.lower().startswith("bearer "):
            _verify_bearer_token(authz)
            return None

        # Cloudflare Access often forwards a JWT assertion in this header
        cf_jwt = request.headers.get("cf-access-jwt-assertion", "").strip()
        if cf_jwt:
            _verify_bearer_token(f"Bearer {cf_jwt}")
            return None

        raise ValueError("Missing Bearer token")

    except Exception as exc:
        # Keep error generic; don't leak parsing details.
        logger.info(f"Unauthorized request: {type(exc).__name__}")
        return PlainTextResponse("Unauthorized", status_code=401, headers={"WWW-Authenticate": "Bearer"})


async def proxy_handler(request: Request) -> Response:
    """
    Main proxy handler that forwards all requests to Rohlik MCP
    with authentication headers injected.
    No OAuth required - credentials are injected from the URL path token
    or environment variables when configured.
    """
    auth_fail = await _auth_guard(request)
    if auth_fail is not None:
        return auth_fail

    # Build the target URL
    target_url = ROHLIK_MCP_URL
    
    # Get query parameters from the original request
    if request.url.query:
        target_url = f"{target_url}?{request.url.query}"
    
    auth_b64 = request.path_params.get("auth_b64")
    auth_source = "path"
    if auth_b64:
        try:
            auth_email, auth_pass = _decode_auth_token(auth_b64)
        except ValueError as exc:
            return PlainTextResponse(str(exc), status_code=400)
    else:
        if not (RHL_EMAIL and RHL_PASS):
            return PlainTextResponse(
                "Missing credentials. Provide base64 credentials in the URL path as "
                "/mcp/{token} or set RHL_EMAIL/RHL_PASS.",
                status_code=400,
            )
        auth_email, auth_pass = RHL_EMAIL, RHL_PASS
        auth_source = "env"

    # Prepare headers - copy all headers from client and add authentication
    headers = dict(request.headers)
    headers["rhl-email"] = auth_email
    headers["rhl-pass"] = auth_pass
    accept_header = headers.get("accept", "")
    if request.method == "GET" and "text/event-stream" not in accept_header.lower():
        headers["accept"] = "text/event-stream"
    
    # Remove headers that shouldn't be forwarded
    headers.pop("host", None)
    headers.pop("origin", None)
    headers.pop("authorization", None)  # Don't forward OAuth to backend
    
    if request.method == "GET":
        logger.debug(f"Proxying GET request to {target_url}")
        logger.debug(f"Query: {request.url.query}")
        logger.debug(f"Auth source: {auth_source}")
    else:
        logger.info(f"Proxying {request.method} request to {target_url}")
        logger.info(f"Query: {request.url.query}")
        logger.info(f"Auth source: {auth_source}")
    if logger.isEnabledFor(logging.DEBUG):
        safe_headers = dict(headers)
        if "rhl-email" in safe_headers:
            safe_headers["rhl-email"] = "***"
        if "rhl-pass" in safe_headers:
            safe_headers["rhl-pass"] = "***"
        logger.debug(f"All headers: {safe_headers}")
    
    async with httpx.AsyncClient(timeout=None, follow_redirects=True) as client:
        if request.method == "GET":
            # For GET requests, stream the response (used for SSE)
            req = client.build_request(
                method="GET",
                url=target_url,
                headers=headers,
            )
            
            response = await client.send(req, stream=True)
            
            # Create streaming response with proper error handling
            async def stream_response():
                try:
                    async for chunk in response.aiter_bytes():
                        yield chunk
                except (httpx.ReadError, httpx.RemoteProtocolError, Exception) as e:
                    # SSE streams commonly end with a read/protocol error when
                    # either side closes. Treat these as normal unless there's
                    # a meaningful error message.
                    err_type = type(e).__name__
                    err_msg = str(e)
                    client_disconnected = await request.is_disconnected()
                    if client_disconnected or not err_msg:
                        logger.debug(f"Stream closed ({err_type}): {err_msg}")
                    else:
                        logger.warning(f"Stream error ({err_type}): {err_msg}")
                    # Don't re-raise - just end the stream gracefully
                finally:
                    try:
                        await response.aclose()
                    except Exception as e:
                        logger.debug(f"Error closing response: {e}")
            
            # Prepare response headers
            response_headers = dict(response.headers)
            # Ensure we don't send transfer-encoding headers as Starlette handles it
            response_headers.pop("transfer-encoding", None)
            response_headers.pop("content-length", None)
            
            return StreamingResponse(
                stream_response(),
                status_code=response.status_code,
                headers=response_headers,
            )
            
        elif request.method == "POST":
            # For POST requests, forward the body
            body = await request.body()
            
            logger.debug(f"POST body: {body[:200]}")  # Log first 200 bytes
            
            response = await client.post(
                target_url,
                content=body,
                headers=headers,
            )
            
            logger.info(f"Response status: {response.status_code}")
            logger.debug(f"Response body: {response.text[:200]}")  # Log first 200 chars
            
            return Response(
                content=response.content,
                status_code=response.status_code,
                headers=dict(response.headers),
            )
        
        else:
            # For other methods, just forward as-is
            body = await request.body()
            
            response = await client.request(
                method=request.method,
                url=target_url,
                content=body,
                headers=headers,
            )
            
            return Response(
                content=response.content,
                status_code=response.status_code,
                headers=dict(response.headers),
            )


async def health_check(request: Request) -> PlainTextResponse:
    """Health check endpoint for monitoring."""
    return PlainTextResponse("OK")


async def root_handler(request: Request) -> PlainTextResponse:
    """Root endpoint with service information."""
    auth_status = "ENABLED" if OAUTH_REQUIRED else "disabled"
    return PlainTextResponse(
        f"Rohlik MCP Proxy Server\n"
        f"Proxying to: {ROHLIK_MCP_URL}\n"
        f"OAuth protection: {auth_status}\n"
        f"MCP Endpoint (env): /mcp\n"
        f"MCP Endpoint (path): /mcp/<base64url(email:password)>\n"
        f"Health Check: /health\n"
    )


async def oauth_protected_resource(request: Request) -> Response:
    """OAuth 2.0 Protected Resource Metadata (RFC 9728)."""
    # Minimal metadata to help MCP clients discover the auth server.
    # If you don't use discovery, you can ignore this endpoint.
    base = str(request.base_url).rstrip("/")
    data = {
        "resource": base,
        "authorization_servers": OAUTH_AUTH_SERVERS,
        "bearer_methods_supported": ["header"],
        "resource_documentation": base + "/",
    }
    return Response(content=json.dumps(data), media_type="application/json")


# Create Starlette app with CORS middleware
app = Starlette(
    debug=True,
    routes=[
        Route("/", root_handler, methods=["GET"]),
        Route("/health", health_check, methods=["GET"]),
        Route("/.well-known/oauth-protected-resource", oauth_protected_resource, methods=["GET"]),
        Route("/mcp", proxy_handler, methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"]),
        Route("/mcp/{auth_b64}", proxy_handler, methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"]),
    ],
    middleware=[
        Middleware(
            CORSMiddleware,
            allow_origins=["*"],
            allow_credentials=True,
            allow_methods=["*"],
            allow_headers=["*"],
        )
    ],
)


if __name__ == "__main__":
    logger.info("Starting Rohlik MCP Proxy Server...")
    logger.info("Server will be available at http://0.0.0.0:8000")
    logger.info("MCP endpoint (env): http://0.0.0.0:8000/mcp")
    logger.info("MCP endpoint (path): http://0.0.0.0:8000/mcp/<base64url(email:password)>")
    logger.info(f"Forwarding to: {ROHLIK_MCP_URL}")
    
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=8000,
        log_level="info",
        access_log=ACCESS_LOG_ENABLED,
    )
