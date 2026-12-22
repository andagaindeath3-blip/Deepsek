# DeepSeek Free Desktop MCP

Local STDIO MCP bridge for the free tier in [`thevibeworks/deepseek-cli`](https://github.com/thevibeworks/deepseek-cli). It adds three desktop MCP tools to ChatGPT Desktop: free-tier setup, quota status, and DeepSeek chat.

## What is free

The repository documents anonymous enrollment through a proof-of-work token, without a DeepSeek API key, account, email, or payment card. The free gateway currently lists 30 requests/day, 60,000 input tokens/day, 20,000 output tokens/day, and up to 4,000 output tokens per request. Limits and availability are controlled by the third-party gateway and may change.

**Privacy:** prompts are sent from this computer to the community gateway and relayed to DeepSeek. The repository states it does not log prompts/completions and records token counts/costs; this statement is not independently verified. Do not use it for secrets or confidential data.

## Desktop requirements

- ChatGPT Desktop with MCP server support.
- Python 3.10 or newer.
- Go 1.26.5 or newer (the repository's current `go.mod` declares `go 1.26.5`).

## Install

1. Download/extract this folder on the desktop computer.
2. Open a terminal in the extracted folder.
3. Run:

   ```bash
   python install.py
   ```

   On some systems the command may be `python3 install.py`.

The installer runs `go install github.com/thevibeworks/deepseek-cli/cmd/deepseek@latest`, installs `server.py` under `~/.local/share/deepseek-free-mcp`, and writes a single `[mcp_servers.deepseek_free]` section to `~/.codex/config.toml`. Existing unrelated MCP configuration is preserved.

4. Restart ChatGPT Desktop.
5. Open **Settings → MCP servers** and check that `deepseek_free` appears and is enabled.
6. In a chat, call `deepseek_free_setup` once. Then use `deepseek_free_status` and `deepseek_chat`.

## Tools

- `deepseek_free_setup()` — enrolls the local computer in the no-key free tier.
- `deepseek_free_status()` — reports enrollment and remaining daily quota.
- `deepseek_chat(prompt, session?, effort?, think?)` — sends a text prompt to DeepSeek Flash. `session` is optional and stored locally.

## Free-only safeguards

The bridge uses its own `DEEPSEEK_CONFIG_DIR` and `DEEPSEEK_STATE_DIR`, removes inherited `DEEPSEEK_API_KEY` and base-URL environment variables, and never reads the normal DeepSeek API-key file. It does not fall back to paid API credentials. It only requests `deepseek-flash`, not Pro.

This is a third-party community service, not a first-party DeepSeek integration. Its quota, upstream credits, and uptime can change. The integration does not change ChatGPT's selected model or add DeepSeek to the ChatGPT model picker.

## Official desktop setup reference

The ChatGPT desktop app supports local STDIO MCP servers through the shared Codex configuration. See the [OpenAI MCP guide](https://learn.chatgpt.com/docs/extend/mcp?surface=app), especially **Configure in the ChatGPT desktop app**.
