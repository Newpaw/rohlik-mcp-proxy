# Quick Start Guide

## Start the Proxy

```bash
# 1. Create environment file
cp .env.example .env

# 2. Edit .env with your Rohlik credentials
# Set RHL_EMAIL and RHL_PASS

# 3. Start with Docker Compose
#
# Note: docker-compose.yml expects an external network named "cloudflare".
# Create it with: docker network create cloudflare
docker-compose up -d

# 4. View logs
docker-compose logs -f rohlik-mcp-proxy
```

## Test with MCP Inspector

```bash
# Use the MCP Inspector to test
npx @modelcontextprotocol/inspector http://localhost:8000/mcp
```

## Use in Claude Desktop

Add to your Claude Desktop config (~/.config/Claude/claude_desktop_config.json):

```json
{
  "mcpServers": {
    "rohlik": {
      "url": "http://localhost:8000/mcp",
      "transport": "streamable-http"
    }
  }
}
```

## Troubleshooting

### Check if proxy is running
```bash
curl http://localhost:8000/health
# Should return: OK
```

### Check proxy info
```bash
curl http://localhost:8000/
# Shows proxy configuration
```

### View detailed logs
```bash
docker-compose logs -f rohlik-mcp-proxy
```

### Verify environment variables are set
```bash
docker-compose exec rohlik-mcp-proxy env | grep RHL_
```

## Stop the Proxy

```bash
docker-compose down
```
