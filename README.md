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

## ChatGPT custom MCP OAuth (Auth0)

The hosted endpoint supports Auth0-issued JWT access tokens in addition to the existing private operator Bearer token. ChatGPT users must authorize with OAuth; do not give the operator token to ChatGPT users.

Set these Render environment variables after configuring Auth0:

- `AUTH0_DOMAIN`: Auth0 tenant domain only, for example `example.us.auth0.com` (no scheme).
- `AUTH0_AUDIENCE`: Auth0 API Identifier. Set it to the exact MCP resource URL, `https://deepseek-remote-mcp.onrender.com/mcp`.
- `MCP_PUBLIC_URL`: `https://deepseek-remote-mcp.onrender.com/mcp`.

Auth0 tenant setup:

1. Create an Auth0 API with the identifier above and enable JWT signing with RS256.
2. Add an API permission such as `mcp:invoke`, then enable the API's Resource Parameter Compatibility Profile so RFC 8707 `resource` requests from MCP clients map to the API audience.
3. Enable offline access / refresh tokens for the API and tenant so ChatGPT can renew access. The resource metadata advertises `offline_access`.
4. Enable Dynamic Client Registration in Auth0 tenant Advanced Settings. Configure default third-party application permissions for this API, including `mcp:invoke`, before allowing DCR.
5. Keep the tenant's user login connection enabled and require consent for third-party clients as appropriate.

After configuring Auth0, set the three Render variables above and redeploy. The server publishes protected-resource metadata at `/.well-known/oauth-protected-resource`, advertises the Auth0 issuer, and validates RS256 JWT signature, issuer, audience, and required claims against Auth0 JWKS. The old operator Bearer token remains valid for private maintenance and must never be shared with end users.

In ChatGPT web, open Plugins → + → Add custom MCP server, use the endpoint above, select OAuth, and complete the authorization flow. Custom MCP connections require an eligible Business or Enterprise/Edu workspace and workspace permissions; they are not available on personal Free accounts. ChatGPT custom MCP connections are currently configured on the web, not the mobile app.

Do not paste Auth0 client secrets, Render environment values, or operator tokens into chat or commit them to Git.
