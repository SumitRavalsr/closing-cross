# Angel One MCP architecture

The repository contains one Python service. Broker requests run against Angel One on demand. Session, refresh, and feed tokens live in process memory and the project has no application database.

| Path | Responsibility |
| --- | --- |
| `src/angel_one_mcp/server.py` | MCP routing, typed tools, input validation, paging, and response limits |
| `src/angel_one_mcp/smartapi/` | Credential loading, authentication, allowlisted HTTPS actions and reads, and WebSocket capture |
| src/angel_one_mcp/socket_transport.py | Private socket listener with separate MCP protocol sessions |
| 	ests/ | Mocked broker requests and MCP security checks |
| `src/angel_one_mcp/http_transport.py` | Bearer-token enforcement for Streamable HTTP |
| `deploy/` | HTTPS proxy, VPS installation, device tokens, and encrypted credential provisioning |
| `pyproject.toml`, `uv.lock` | Package configuration and locked Python dependencies |
| `Dockerfile`, `compose.*.yaml` | Source-mounted development and a built, non-root production image |

A systemd service manages one non-root MCP container, a Caddy reverse proxy, and the decrypted broker credential under `/run`. The proxy publishes only TCP 443 and manages the public IP certificate. The internal HTTP listener uses stateless MCP, checks a device token on each request, and registers only read tools. The token directory and broker credential are read-only mounts. Remote clients share one broker client, login token, and request limiter.

The broker client uses fixed Angel One hosts, blocks redirects, sanitizes credential fields from tool responses, and rate-limits REST requests. It can refresh expired sessions for reads. The local transports register live account tools. Each write is sent once. After an error, check broker state before attempting it again. Each WebSocket capture holds a slot for its feed and releases it when the tool returns. REST requests can run during a capture.

[Operations](OPERATIONS.md) · [VPS setup](MCP_SETUP.md)
