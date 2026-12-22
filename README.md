# DeepSeek Free Desktop + Remote MCP

This repository contains the original local STDIO bridge and an authenticated remote MCP server for Render.

## Hosted MCP service

- MCP endpoint: `https://deepseek-remote-mcp.onrender.com/mcp`
- Health check: `https://deepseek-remote-mcp.onrender.com/healthz`
- Transport: stateless JSON-RPC over Streamable HTTP (POST).
- Authentication: HTTP Bearer token, configured only on the Render service as `MCP_AUTH_TOKEN` (minimum 32 characters).
- Runtime: Docker on Render.

The service requires a valid Bearer token for every MCP POST request. Keep the token in the MCP client's server-side secret/environment configuration. Do not put it in browser code, commit it to Git, paste it into issue trackers, or share it in chat.

### MCP client configuration

For an MCP client that supports remote Streamable HTTP servers, add a server entry equivalent to:

```json
{
  "mcpServers": {
    "deepseek-remote": {
      "type": "http",
      "url": "https://deepseek-remote-mcp.onrender.com/mcp",
      "headers": {
        "Authorization": "Bearer ${DEEPSEEK_MCP_TOKEN}"
      }
    }
  }
}
```

Replace `${DEEPSEEK_MCP_TOKEN}` using the client's supported secret/environment-variable mechanism. Some clients use a different configuration format; preserve the endpoint and Authorization header semantics.

### Available tools

- `deepseek_free_setup` — enroll the shared service in the community free tier.
- `deepseek_free_status` — inspect the shared enrollment/quota status.
- `deepseek_chat` — send a prompt to DeepSeek Flash. Optional arguments: `session`, `effort` (`low`, `high`, or `max`), and `think`.

The free-tier enrollment and quota are shared by authorized callers of this hosted service. Avoid running setup repeatedly unless the status tool indicates setup is needed.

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

## Authentication without Auth0

The hosted server uses one static Bearer token. No Auth0 tenant, OAuth client, JWT validation, or OAuth discovery configuration is required.

- Keep `MCP_AUTH_TOKEN` configured in Render. It must be at least 32 characters.
- In an MCP client that supports a custom HTTP Bearer header, set the Authorization header to `Bearer <your-token>` using that client's secure secret store.
- Never put the token in source code, a public browser bundle, Git, screenshots, or chat messages. Rotate it in Render if it is exposed.

Example for a compatible remote MCP client:

```json
{
  "mcpServers": {
    "deepseek-remote": {
      "type": "http",
      "url": "https://deepseek-remote-mcp.onrender.com/mcp",
      "headers": {
        "Authorization": "Bearer ${DEEPSEEK_MCP_TOKEN}"
      }
    }
  }
}
```

This is static-token authentication, not OAuth. A client that only supports OAuth or unauthenticated connections cannot use this configuration. ChatGPT custom MCP availability is controlled by the ChatGPT workspace and plan; this server-side change does not enable custom MCP on personal Free accounts. If a supported ChatGPT workspace does not offer a Bearer/API-key header option, this token method cannot be selected there.

Do not paste the token or any Render environment-variable value into chat.
