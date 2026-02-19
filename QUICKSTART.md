# Quick Start Guide

## Start the Proxy

```bash
# 1. Generate a base64url token
python - <<'PY'
import base64
print(base64.urlsafe_b64encode(b"email@gmail.com:password").decode())
PY

# 2. Start with Docker Compose
#
# Note: docker-compose.yml expects an external network named "cloudflare".
# Create it with: docker network create cloudflare
docker-compose up -d

# 3. View logs
docker-compose logs -f rohlik-mcp-proxy
```

## Test with MCP Inspector

```bash
# Use the MCP Inspector to test
npx @modelcontextprotocol/inspector http://localhost:8000/mcp/<base64url-token>
```

## Use in Claude Desktop

Add to your Claude Desktop config (~/.config/Claude/claude_desktop_config.json):

```json
{
  "mcpServers": {
    "rohlik": {
      "url": "http://localhost:8000/mcp/<base64url-token>",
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

### Verify your base64url token
```bash
python - <<'PY'
import base64
print(base64.urlsafe_b64decode(b"<base64url-token>").decode())
PY
```

## Stop the Proxy

```bash
docker-compose down
```
