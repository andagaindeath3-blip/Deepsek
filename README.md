# DeepSeek Free Desktop + Remote MCP

This repository contains the original local STDIO bridge and a public unauthenticated remote MCP server for Render.

## Hosted MCP service

- MCP endpoint: `https://deepseek-remote-mcp.onrender.com/mcp`
- Health check: `https://deepseek-remote-mcp.onrender.com/healthz`
- Transport: stateless JSON-RPC over Streamable HTTP (POST).
- Authentication: none. The hosted MCP endpoint is public.
- Runtime: Docker on Render.

The service does not require an Authorization header. Anyone who knows the endpoint can call its tools. The DeepSeek free-tier enrollment and quota are shared, so public access can lead to quota exhaustion or abuse. Do not send secrets or confidential information.

### MCP client configuration

For an MCP client that supports remote Streamable HTTP servers and unauthenticated connections, add a server entry equivalent to:

```json
{
  "mcpServers": {
    "deepseek-remote": {
      "type": "http",
      "url": "https://deepseek-remote-mcp.onrender.com/mcp"
    }
  }
}
```

No Authorization header is required. Keep the endpoint URL exactly as shown.

### Available tools

- `deepseek_free_setup` — enroll the shared service in the community free tier.
- `deepseek_free_status` — inspect the shared enrollment/quota status.
- `deepseek_chat` — send a prompt to DeepSeek Flash. Optional arguments: `session`, `effort` (`low`, `high`, or `max`), and `think`.

The free-tier enrollment and quota are shared by all callers of this hosted service. Avoid running setup repeatedly unless the status tool indicates setup is needed.

### Provider fallback

By default, chat uses the community no-key free gateway. If that shared pool returns HTTP 402 because its upstream credit is unavailable, configure `DEEPSEEK_API_KEY` as a secret environment variable on the Render service (Dashboard → Environment). The server passes it to the CLI without logging it, and chat then uses the official DeepSeek API instead of the community pool. Never paste the key into chat, source files, or GitHub. You can leave the key unset to continue using the free community gateway when its pool is available.

## Persistent state

The hosted adapter uses Neon PostgreSQL when `DATABASE_URL` is configured. It stores a compressed archive of the DeepSeek CLI config and session state in `public.deepseek_mcp_state`, restores that archive during startup, and saves it after CLI operations. If `DATABASE_URL` is absent, the service falls back to ephemeral container storage; state may then be lost on restart or redeploy.

The database archive can contain local CLI configuration and session data. Restrict database access and do not share its connection string. Neon persistence does not make the third-party free gateway private or change its data-handling practices.

## Privacy and service limitations

This is a community bridge, not an official DeepSeek API or an OpenAI-operated integration. Prompts are sent to the third-party community gateway. Do not submit passwords, API keys, wallet seed phrases, private keys, personal records, or confidential business information.

The Render Free service may sleep when idle and can have cold-start delays. The free gateway may impose shared quotas, availability limits, or change its behavior independently of this repository.

## Local STDIO installation

The original local desktop bridge remains separate from the hosted HTTP service. Install it using:

```bash
python install.py
```

## Public access (no authentication)

The hosted MCP endpoint accepts requests without OAuth, Auth0, or a Bearer token. In ChatGPT, select **No authentication** and use the endpoint URL above. This endpoint is public: anyone who discovers the URL can invoke its tools and consume the shared free-tier quota. Rotate or restrict the service if abuse occurs.
