# DeepSeek Free Desktop + Remote MCP

This repository contains the original local STDIO bridge and a Bearer-protected remote MCP server for Render.

## Hosted MCP service

- MCP endpoint: `https://deepseek-remote-mcp.onrender.com/mcp`
- Health check: `https://deepseek-remote-mcp.onrender.com/healthz`
- Transport: stateless JSON-RPC over Streamable HTTP (POST).
- Authentication: HTTP Bearer token from the Render `MCP_AUTH_TOKEN` secret.
- Runtime: Docker on Render.

Every POST to `/mcp` must include `Authorization: Bearer <MCP_AUTH_TOKEN>`. Requests without the correct token receive HTTP 401. If the Render secret is missing, the MCP endpoint fails closed with HTTP 503. The `/healthz` endpoint remains public for Render health checks.

### MCP client configuration

For an MCP client that supports remote Streamable HTTP servers with Bearer/API-key authentication, configure the endpoint and supply the Render `MCP_AUTH_TOKEN` as the Bearer token:

```json
{
  "mcpServers": {
    "deepseek-remote": {
      "type": "http",
      "url": "https://deepseek-remote-mcp.onrender.com/mcp",
      "headers": { "Authorization": "Bearer <MCP_AUTH_TOKEN>" }
    }
  }
}
```

Do not put the token in GitHub or source code. Read/copy it only from Render's Environment page and enter it into the MCP client's protected API-key/Bearer authentication field.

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

## Authentication setup

In Render, keep `MCP_AUTH_TOKEN` set as a secret environment variable. In the MCP client, select Bearer/API-key authentication and use the exact same token value. Do not select **No authentication**. If the token must be rotated, update the Render secret and the MCP client's credential together.
