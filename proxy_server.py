"""
Rohlik MCP Proxy Server

A reverse proxy that forwards MCP requests to the Rohlik MCP service
while injecting authentication headers from environment variables.
"""

import os
import logging
from starlette.applications import Starlette
from starlette.requests import Request
from starlette.responses import Response, PlainTextResponse, StreamingResponse
from starlette.routing import Route
from starlette.middleware import Middleware
from starlette.middleware.cors import CORSMiddleware
import httpx
import uvicorn

# Configure logging
logging.basicConfig(
    level=logging.INFO,
    format='%(asctime)s - %(name)s - %(levelname)s - %(message)s'
)
logger = logging.getLogger(__name__)

# Environment variables - validate early to ensure type safety
_rhl_email = os.getenv("RHL_EMAIL")
_rhl_pass = os.getenv("RHL_PASS")

if not _rhl_email or not _rhl_pass:
    raise ValueError(
        "Missing required environment variables: RHL_EMAIL and RHL_PASS must be set"
    )

# Now we can safely assign as non-None strings
RHL_EMAIL: str = _rhl_email
RHL_PASS: str = _rhl_pass
ROHLIK_MCP_URL: str = os.getenv("ROHLIK_MCP_URL", "https://mcp.rohlik.cz/mcp")

logger.info(f"Rohlik MCP Proxy configured for {ROHLIK_MCP_URL}")
logger.info(f"Using authentication for: {RHL_EMAIL}")


async def proxy_handler(request: Request) -> Response:
    """
    Main proxy handler that forwards all requests to Rohlik MCP
    with authentication headers injected.
    No OAuth required - credentials are injected from environment variables.
    """
    # Build the target URL
    target_url = ROHLIK_MCP_URL
    
    # Get query parameters from the original request
    if request.url.query:
        target_url = f"{target_url}?{request.url.query}"
    
    # Prepare headers - copy all headers from client and add authentication
    headers = dict(request.headers)
    headers["rhl-email"] = RHL_EMAIL
    headers["rhl-pass"] = RHL_PASS
    
    # Remove headers that shouldn't be forwarded
    headers.pop("host", None)
    headers.pop("origin", None)
    headers.pop("authorization", None)  # Don't forward OAuth to backend
    
    logger.info(f"Proxying {request.method} request to {target_url}")
    logger.info(f"Query: {request.url.query}")
    logger.info(f"Auth headers being sent - rhl-email: {RHL_EMAIL}, rhl-pass: {'*' * len(RHL_PASS)}")
    logger.debug(f"All headers: {headers}")
    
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
                    logger.warning(f"Stream error (client likely disconnected): {e}")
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
    return PlainTextResponse(
        f"Rohlik MCP Proxy Server\n"
        f"Proxying to: {ROHLIK_MCP_URL}\n"
        f"MCP Endpoint: /mcp\n"
        f"Health Check: /health\n"
        f"\n"
        f"Use this proxy URL in your MCP client:\n"
        f"http://localhost:8000/mcp\n"
    )


# Create Starlette app with CORS middleware
app = Starlette(
    debug=True,
    routes=[
        Route("/", root_handler, methods=["GET"]),
        Route("/health", health_check, methods=["GET"]),
        Route("/mcp", proxy_handler, methods=["GET", "POST", "PUT", "DELETE", "PATCH", "OPTIONS"]),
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
    logger.info("MCP endpoint: http://0.0.0.0:8000/mcp")
    logger.info(f"Forwarding to: {ROHLIK_MCP_URL}")
    
    uvicorn.run(
        app,
        host="0.0.0.0",
        port=8000,
        log_level="info",
    )
