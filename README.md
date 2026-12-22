# DeepSeek Free Desktop + Remote MCP

This repository contains the original local STDIO bridge and a separate authenticated HTTP MCP adapter for hosting on Render.

## Render remote MCP

- Runtime: Docker (multi-stage image builds the upstream DeepSeek CLI and runs the Python HTTP adapter).
- Endpoint: `https://YOUR-SERVICE.onrender.com/mcp`
- Health: `https://YOUR-SERVICE.onrender.com/healthz`
- Transport: stateless Streamable HTTP MCP, JSON-RPC over POST.
- Authentication: HTTP Bearer token supplied as the Render environment variable `MCP_AUTH_TOKEN` (minimum 32 characters).

Set `MCP_AUTH_TOKEN` in Render before using the endpoint. Never commit it to GitHub or expose it in client-side code.

The service uses the community no-key DeepSeek gateway, not the official paid DeepSeek API. Its free-tier enrollment and daily quota are shared by the service's authorized caller(s), and prompts are sent to the third-party gateway. Do not send secrets or confidential data.

The service currently stores free-tier state in the container's temporary filesystem. A restart or redeploy can require running `deepseek_free_setup` again and may reset local session state. The original local STDIO installation remains available separately via `python install.py`.
