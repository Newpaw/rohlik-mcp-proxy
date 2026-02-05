"""
Test script for the Rohlik MCP Proxy Server

This script tests the proxy server endpoints without requiring
a full MCP client connection.
"""

import asyncio
import base64
import httpx


async def test_health_endpoint():
    """Test the health check endpoint."""
    print("Testing health endpoint...")
    async with httpx.AsyncClient() as client:
        try:
            response = await client.get("http://localhost:8000/health")
            print(f"  Status: {response.status_code}")
            print(f"  Response: {response.text}")
            assert response.status_code == 200
            assert response.text == "OK"
            print("  ✓ Health check passed")
            return True
        except Exception as e:
            print(f"  ✗ Health check failed: {e}")
            return False


async def test_root_endpoint():
    """Test the root info endpoint."""
    print("\nTesting root endpoint...")
    async with httpx.AsyncClient() as client:
        try:
            response = await client.get("http://localhost:8000/")
            print(f"  Status: {response.status_code}")
            print(f"  Response:\n{response.text}")
            assert response.status_code == 200
            print("  ✓ Root endpoint passed")
            return True
        except Exception as e:
            print(f"  ✗ Root endpoint failed: {e}")
            return False


async def test_mcp_endpoint():
    """Test that MCP endpoint is accessible."""
    print("\nTesting MCP endpoint accessibility...")
    async with httpx.AsyncClient(timeout=5.0) as client:
        try:
            # Just test if the endpoint responds (may fail auth at backend)
            token = base64.urlsafe_b64encode(b"email@gmail.com:password").decode()
            response = await client.get(f"http://localhost:8000/mcp/{token}")
            print(f"  Status: {response.status_code}")
            print(f"  Headers: {dict(response.headers)}")
            # Any response means the proxy is working
            print("  ✓ MCP endpoint is accessible")
            return True
        except httpx.TimeoutException:
            print("  ⚠ MCP endpoint timeout (expected for stream)")
            return True
        except Exception as e:
            print(f"  ✗ MCP endpoint failed: {e}")
            return False


async def main():
    """Run all tests."""
    print("=" * 60)
    print("Rohlik MCP Proxy Server Test Suite")
    print("=" * 60)
    print("\nMake sure the proxy server is running:")
    print("  docker-compose up -d")
    print("  or")
    print("  python proxy_server.py")
    print()
    
    results = []
    
    # Run tests
    results.append(await test_health_endpoint())
    results.append(await test_root_endpoint())
    results.append(await test_mcp_endpoint())
    
    # Summary
    print("\n" + "=" * 60)
    passed = sum(results)
    total = len(results)
    print(f"Test Results: {passed}/{total} passed")
    
    if passed == total:
        print("✓ All tests passed!")
        return 0
    else:
        print("✗ Some tests failed")
        return 1


if __name__ == "__main__":
    exit_code = asyncio.run(main())
    exit(exit_code)
