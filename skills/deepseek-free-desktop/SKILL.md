---
name: deepseek-free-desktop
description: Use when the user wants to send a prompt to DeepSeek through the locally installed, desktop-only free-tier MCP server.
---

# DeepSeek Free Desktop

Use the local `deepseek-free` MCP tools only when they are present in the desktop host. Label their output as a DeepSeek response; do not imply that ChatGPT's underlying model has changed.

## Available tools

- `deepseek_free_setup`: enroll this computer in the community free tier using proof-of-work. No DeepSeek API key, email, or payment card is required.
- `deepseek_free_status`: check enrollment and remaining daily quota.
- `deepseek_chat`: send a text prompt to the `deepseek-flash` model. Optional local session names allow follow-up turns.

## Free-tier details and privacy

- The integration is based on `https://github.com/thevibeworks/deepseek-cli`.
- The repository currently documents a daily quota of 30 requests, 60,000 input tokens, 20,000 output tokens, and a 4,000-token output cap per request. The quota resets daily according to the gateway's status response.
- This is a community-operated third-party gateway, not an official free DeepSeek API. Prompts are relayed through that gateway to DeepSeek. The repository says prompts and completions are not logged, while token counts and cost are recorded; this is the operator's claim and is not independently verified here.
- Do not send passwords, private keys, API keys, personal records, confidential business data, or files unless the user explicitly asks and accepts third-party processing.
- The free quota or shared upstream budget can be exhausted, and the gateway can become unavailable or change. Do not promise uninterrupted access.
- The server isolates its own config directory and removes inherited `DEEPSEEK_API_KEY`, `DEEPSEEK_BASE_URL`, and `DEEPSEEK_FREE_URL` settings. It therefore does not intentionally use the user's paid API-key configuration.

## Desktop setup

1. Extract the supplied package on the desktop computer.
2. Install Python 3.10+ and Go 1.26.5+ if they are not already installed.
3. Run `python install.py` from the extracted folder. The installer installs `github.com/thevibeworks/deepseek-cli`, copies the local MCP server to the user's application-data directory, and adds a `deepseek_free` STDIO server to `~/.codex/config.toml` without replacing unrelated settings.
4. Restart ChatGPT Desktop. Open Settings → MCP servers and confirm `deepseek_free` is enabled.
5. Call `deepseek_free_setup` once, then use `deepseek_free_status` and `deepseek_chat`.

The ChatGPT desktop app shares its MCP configuration with the Codex host. This setup is desktop-only; the local server is not available to ChatGPT web or mobile clients. The server uses STDIO and runs on the user's computer; it is not a hosted endpoint.

## Usage rules

1. Before sending content to DeepSeek, make sure the user explicitly asked to use DeepSeek for that content. Do not silently forward conversation history or attachments.
2. Use `deepseek_free_status` when the user asks about remaining quota or reports a limit error.
3. If the tool is absent, report that desktop installation or restart is needed. Never claim that DeepSeek ran unless the tool call actually succeeded.
4. If the gateway returns a rate-limit or empty-pool error, report it plainly; do not loop/retry aggressively or fall back to a paid API key.
