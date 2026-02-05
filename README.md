# Rohlik MCP Proxy Server

A Docker-based proxy MCP (Model Context Protocol) server for the Rohlik MCP service that forwards requests to `https://mcp.rohlik.cz/mcp` while automatically injecting authentication headers.

## Features

- **Transparent Proxying**: Forwards all MCP protocol messages bidirectionally between clients and the Rohlik MCP server
- **Authentication Injection**: Automatically injects `rhl-email` and `rhl-pass` headers from environment variables
- **SSE/Streaming Support**: Uses Server-Sent Events (SSE) for real-time communication
- **Docker-based**: Easy deployment with Docker and Docker Compose
- **Health Monitoring**: Built-in health check endpoint
- **Connection State Management**: Properly handles streaming protocols and maintains connection state

## Prerequisites

- Docker and Docker Compose installed
- Rohlik account credentials (email and password)

## Quick Start

### 1. Clone and Configure

```bash
# Copy the example environment file
cp .env.example .env

# Edit .env with your Rohlik credentials
nano .env  # or use your preferred editor
```

Update the `.env` file with your credentials:
```env
RHL_EMAIL=your-email@gmail.com
RHL_PASS=your-password
```

### 2. Build and Run with Docker Compose

```bash
# Build and start the proxy server
docker-compose up -d

# View logs
docker-compose logs -f rohlik-mcp-proxy

# Stop the server
docker-compose down
```

The proxy server will be available at:
- **MCP SSE Endpoint**: `http://localhost:8000/sse`
- **Health Check**: `http://localhost:8000/health`
- **Info**: `http://localhost:8000/`

### 3. Alternative: Run with Docker

```bash
# Build the image
docker build -t rohlik-mcp-proxy .

# Run the container
docker run -d \
  --name rohlik-mcp-proxy \
  -p 8000:8000 \
  -e RHL_EMAIL="email@gmail.com" \
  -e RHL_PASS="vaseheslo" \
  rohlik-mcp-proxy

# View logs
docker logs -f rohlik-mcp-proxy

# Stop the container
docker stop rohlik-mcp-proxy
docker rm rohlik-mcp-proxy
```

## Configuration

### Environment Variables

| Variable | Required | Default | Description |
|----------|----------|---------|-------------|
| `RHL_EMAIL` | Yes | - | Your Rohlik account email |
| `RHL_PASS` | Yes | - | Your Rohlik account password |
| `ROHLIK_MCP_URL` | No | `https://mcp.rohlik.cz/mcp` | Rohlik MCP backend endpoint |

### MCP Client Configuration

Configure your MCP client (e.g., Claude Desktop, ChatGPT) to connect to the proxy:

```json
{
  "mcpServers": {
    "rohlik": {
      "url": "http://localhost:8000/sse",
      "transport": "sse"
    }
  }
}
```

Or for `fastmcp` client:

```python
from fastmcp import Client

async with Client("http://localhost:8000/sse") as client:
    tools = await client.list_tools()
    print(tools)
```

## Development

### Local Development (Without Docker)

```bash
# Install uv package manager
pip install uv

# Install dependencies
uv pip install -e .

# Set environment variables
export RHL_EMAIL="your-email@gmail.com"
export RHL_PASS="your-password"

# Run the proxy server
python proxy_server.py
```

### Project Structure

```
rohlik-mcp-proxy/
├── proxy_server.py       # Main proxy server implementation
├── pyproject.toml        # Python project configuration
├── Dockerfile            # Docker image definition
├── docker-compose.yml    # Docker Compose configuration
├── .env.example          # Environment variables template
├── .gitignore           # Git ignore rules
└── README.md            # This file
```

## How It Works

1. **Client Connection**: MCP client connects to the proxy's SSE endpoint (`/sse`)
2. **Request Forwarding**: Proxy receives MCP requests from the client
3. **Header Injection**: Proxy adds authentication headers (`rhl-email`, `rhl-pass`) to each request
4. **Backend Communication**: Proxy forwards the authenticated request to Rohlik MCP server
5. **Response Streaming**: Proxy streams the response back to the client
6. **Bidirectional Flow**: Process repeats for all subsequent requests

```
┌─────────────┐         ┌──────────────────┐         ┌─────────────────┐
│             │         │                  │         │                 │
│ MCP Client  │ <-----> │  Rohlik Proxy    │ <-----> │ Rohlik MCP      │
│             │   SSE   │  (adds headers)  │  HTTPS  │ Backend Server  │
│             │         │                  │         │                 │
└─────────────┘         └──────────────────┘         └─────────────────┘
                        Port 8000                    mcp.rohlik.cz
```

## Health Check

The proxy includes a built-in health check endpoint:

```bash
curl http://localhost:8000/health
# Returns: OK
```

Docker Compose automatically monitors this endpoint and restarts the container if it becomes unhealthy.

## Security Considerations

- **Credentials Storage**: Never commit your `.env` file with real credentials to version control
- **Network Security**: For production use, consider running the proxy behind a reverse proxy with HTTPS
- **Access Control**: The proxy exposes authentication credentials only to the backend server
- **Password Safety**: Credentials are passed via environment variables and HTTP headers (ensure HTTPS in production)

## Troubleshooting

### Container won't start

```bash
# Check logs
docker-compose logs rohlik-mcp-proxy

# Common issues:
# - Missing RHL_EMAIL or RHL_PASS environment variables
# - Port 8000 already in use
```

### Connection refused

```bash
# Verify the container is running
docker-compose ps

# Check if port is accessible
curl http://localhost:8000/health
```

### Authentication errors

```bash
# Verify credentials are set correctly
docker-compose exec rohlik-mcp-proxy env | grep RHL_

# Update credentials in .env and restart
docker-compose restart rohlik-mcp-proxy
```

## License

This project is provided as-is for integration with the Rohlik MCP service.

## Related Documentation

- [Model Context Protocol (MCP)](https://modelcontextprotocol.io/)
- [FastMCP Documentation](https://gofastmcp.com/)
- [Rohlik MCP Service](https://mcp.rohlik.cz/)
