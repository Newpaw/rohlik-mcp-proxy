"""
Rohlik MCP Proxy Server

A proxy server that forwards MCP requests to the Rohlik MCP service
while injecting authentication headers from environment variables.
"""

import os
import asyncio
from typing import Optional
from fastmcp import FastMCP
from fastmcp.server.providers.proxy import ProxyClient
from starlette.requests import Request
from starlette.responses import Response, PlainTextResponse
import httpx
import logging

# Configure logging
logging.basicConfig(level=logging.INFO)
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


class RohlikProxyClient:
    """Custom HTTP client that injects Rohlik authentication headers."""
    
    def __init__(self, url: str, email: str, password: str):
        self.url = url
        self.headers = {
            "rhl-email": email,
            "rhl-pass": password,
        }
        self.client = httpx.AsyncClient(timeout=60.0)
    
    async def proxy_request(self, request_data: bytes) -> bytes:
        """Forward MCP request with authentication headers."""
        response = await self.client.post(
            self.url,
            content=request_data,
            headers={
                **self.headers,
                "Content-Type": "application/json",
            },
        )
        response.raise_for_status()
        return response.content
    
    async def close(self):
        """Close the HTTP client."""
        await self.client.aclose()


# Create FastMCP server
mcp = FastMCP(
    name="RohlikProxy",
    instructions="""
    This is a proxy server for the Rohlik MCP service.
    It forwards all MCP requests to the Rohlik backend while
    handling authentication automatically.
    
    Use the available tools to browse products, manage your cart,
    and place orders on Rohlik.
    """,
)

# Store proxy client for custom routing
rohlik_client: Optional[RohlikProxyClient] = None


@mcp.custom_route("/sse", methods=["GET", "POST"])
async def sse_proxy(request: Request) -> Response:
    """
    Proxy SSE endpoint that forwards requests to Rohlik MCP
    with authentication headers injected.
    """
    global rohlik_client
    
    if rohlik_client is None:
        rohlik_client = RohlikProxyClient(
            ROHLIK_MCP_URL,
            RHL_EMAIL,
            RHL_PASS,
        )
    
    # For SSE, we need to handle streaming
    if request.method == "GET":
        # Forward GET request for SSE connection
        async def event_stream():
            async with httpx.AsyncClient(timeout=None) as client:
                async with client.stream(
                    "GET",
                    ROHLIK_MCP_URL,
                    headers={
                        "rhl-email": RHL_EMAIL,
                        "rhl-pass": RHL_PASS,
                        "Accept": "text/event-stream",
                    },
                ) as response:
                    async for chunk in response.aiter_bytes():
                        yield chunk
        
        from starlette.responses import StreamingResponse
        return StreamingResponse(
            event_stream(),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "Connection": "keep-alive",
            },
        )
    
    # Handle POST request
    # Forward POST request with authentication
    body = await request.body()
    
    async with httpx.AsyncClient(timeout=60.0) as client:
        response = await client.post(
            ROHLIK_MCP_URL,
            content=body,
            headers={
                "rhl-email": RHL_EMAIL,
                "rhl-pass": RHL_PASS,
                "Content-Type": request.headers.get("Content-Type", "application/json"),
            },
        )
        
        return Response(
            content=response.content,
            status_code=response.status_code,
            headers=dict(response.headers),
        )


@mcp.custom_route("/health", methods=["GET"])
async def health_check(request: Request) -> PlainTextResponse:
    """Health check endpoint for monitoring."""
    return PlainTextResponse("OK")


@mcp.custom_route("/", methods=["GET"])
async def root(request: Request) -> PlainTextResponse:
    """Root endpoint with service information."""
    return PlainTextResponse(
        f"Rohlik MCP Proxy Server\n"
        f"Proxying to: {ROHLIK_MCP_URL}\n"
        f"MCP SSE Endpoint: /sse\n"
        f"Health Check: /health\n"
    )


if __name__ == "__main__":
    # Run with HTTP transport using SSE
    logger.info("Starting Rohlik MCP Proxy Server...")
    logger.info("Server will be available at http://0.0.0.0:8000")
    logger.info("MCP SSE endpoint: http://0.0.0.0:8000/sse")
    
    mcp.run(
        transport="sse",
        host="0.0.0.0",
        port=8000,
    )
