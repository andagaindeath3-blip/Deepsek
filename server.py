#!/usr/bin/env python3
"""Local stdio MCP bridge to the thevibeworks/deepseek-cli free tier.

Uses only the Python standard library. DeepSeek prompts are sent through the
repository's community gateway; a dedicated config directory keeps existing
paid DeepSeek API keys out of this integration.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

SERVER_NAME = "deepseek-free-desktop"
SERVER_VERSION = "0.2.0"
MAX_PROMPT_CHARS = 100_000
CLI_TIMEOUT_SECONDS = 550

HOME = Path.home()
CONFIG_DIR = HOME / ".config" / "deepseek-free-mcp"
STATE_DIR = HOME / ".local" / "state" / "deepseek-free-mcp"
INSTALL_DIR = HOME / ".local" / "share" / "deepseek-free-mcp"
SETTINGS_FILE = INSTALL_DIR / "settings.json"

INSTRUCTIONS = (
    "Desktop-only DeepSeek tool using the thevibeworks/deepseek-cli free tier. "
    "The bridge isolates DeepSeek config and removes inherited API-key/base-URL "
    "environment variables, so it uses the community free gateway rather than a "
    "paid key. The gateway receives prompts and relays them to DeepSeek. Do not "
    "send confidential or sensitive material. Daily quota and availability are "
    "controlled by the third-party gateway."
)

TOOLS = [
    {
        "name": "deepseek_free_setup",
        "description": (
            "Enroll this computer in the repository's no-key DeepSeek free tier. "
            "Creates a local anonymous proof-of-work token; does not require a "
            "DeepSeek API key, email, or payment card."
        ),
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "deepseek_free_status",
        "description": "Show free-tier enrollment, remaining daily quota, and reset time.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "deepseek_chat",
        "description": (
            "Send a prompt to DeepSeek Flash through the community free-tier gateway. "
            "Uses a separate local free-tier credential store and never reads the "
            "normal DeepSeek API-key config. Prompts leave this computer."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "description": "The text prompt to send to DeepSeek.", "minLength": 1},
                "session": {"type": "string", "description": "Optional local conversation name (letters, digits, hyphens, underscores; max 64 chars)."},
                "effort": {"type": "string", "enum": ["low", "high", "max"], "description": "Reasoning effort. Defaults to high."},
                "think": {"type": "boolean", "description": "Enable DeepSeek reasoning. Defaults to true."},
            },
            "required": ["prompt"],
            "additionalProperties": False,
        },
    },
]


def _load_settings() -> dict[str, Any]:
    try:
        data = json.loads(SETTINGS_FILE.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _find_cli() -> str | None:
    configured = _load_settings().get("cli_path")
    if isinstance(configured, str) and configured and Path(configured).is_file():
        return configured

    for name in ("deepseek", "deepseek.exe", "ds", "ds.exe"):
        found = shutil.which(name)
        if found:
            return found

    suffix = ".exe" if os.name == "nt" else ""
    candidates = [
        HOME / "go" / "bin" / f"deepseek{suffix}",
        HOME / "go" / "bin" / f"ds{suffix}",
        HOME / "bin" / f"deepseek{suffix}",
    ]
    for candidate in candidates:
        if candidate.is_file():
            return str(candidate)
    return None


def _environment() -> dict[str, str]:
    env = os.environ.copy()
    # Make this integration use its own free-tier enrollment and avoid
    # accidentally using any API key or base URL from a different setup.
    for key in ("DEEPSEEK_API_KEY", "DEEPSEEK_BASE_URL", "DEEPSEEK_FREE_URL"):
        env.pop(key, None)
    env["DEEPSEEK_CONFIG_DIR"] = str(CONFIG_DIR)
    env["DEEPSEEK_STATE_DIR"] = str(STATE_DIR)
    return env


def _run_cli(args: list[str], timeout: int = CLI_TIMEOUT_SECONDS) -> tuple[int, str, str]:
    cli = _find_cli()
    if not cli:
        return 127, "", (
            "DeepSeek CLI is not installed. Run the included install.py script; "
            "it installs github.com/thevibeworks/deepseek-cli and configures this server."
        )
    try:
        proc = subprocess.run(
            [cli, *args],
            stdin=subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            errors="replace",
            timeout=timeout,
            env=_environment(),
            shell=False,
            check=False,
        )
        return proc.returncode, proc.stdout.strip(), proc.stderr.strip()
    except subprocess.TimeoutExpired:
        return 124, "", f"DeepSeek request timed out after {timeout} seconds."
    except OSError as exc:
        return 126, "", f"Could not start DeepSeek CLI: {exc}"


def _setup() -> str:
    code, stdout, stderr = _run_cli(["free"], timeout=120)
    if code == 0:
        return stdout or stderr or "Free-tier enrollment completed."
    detail = stderr or stdout or f"CLI exited with code {code}"
    return f"Free-tier enrollment failed: {detail}"


def _status() -> str:
    code, stdout, stderr = _run_cli(["free", "status", "--json"], timeout=30)
    if code != 0:
        detail = stderr or stdout or f"CLI exited with code {code}"
        return (
            "Could not read free-tier status. Run deepseek_free_setup first. "
            f"Details: {detail}"
        )
    try:
        obj = json.loads(stdout)
        return json.dumps(obj, ensure_ascii=False, indent=2)
    except json.JSONDecodeError:
        return stdout or "The CLI returned an empty status response."


def _chat(args: dict[str, Any]) -> str:
    prompt = args.get("prompt")
    if not isinstance(prompt, str) or not prompt.strip():
        raise ValueError("prompt is required and must not be empty")
    if len(prompt) > MAX_PROMPT_CHARS:
        raise ValueError(f"prompt exceeds the {MAX_PROMPT_CHARS:,}-character limit")

    effort = args.get("effort", "high")
    if effort not in ("low", "high", "max"):
        raise ValueError("effort must be one of: low, high, max")

    think = args.get("think", True)
    if not isinstance(think, bool):
        raise ValueError("think must be a boolean")

    cmd = ["chat", prompt, "--model", "deepseek-flash", "--effort", effort]
    cmd.extend(["--think", "on" if think else "off", "--stream=false"])

    session = args.get("session", "")
    if session:
        if not isinstance(session, str) or not re.fullmatch(r"[A-Za-z0-9_-]{1,64}", session):
            raise ValueError("session must contain 1-64 letters, digits, hyphens, or underscores")
        cmd.extend(["--session", session])

    code, stdout, stderr = _run_cli(cmd)
    if code != 0:
        detail = stderr or stdout or f"CLI exited with code {code}"
        return (
            "DeepSeek free-tier request failed. Check your daily quota with "
            "deepseek_free_status; a full shared gateway pool or rate limit may "
            f"require waiting until reset. Details: {detail}"
        )
    if not stdout:
        return "DeepSeek returned an empty response."
    return stdout


def _tool_result(text: str, is_error: bool = False) -> dict[str, Any]:
    return {"content": [{"type": "text", "text": text}], "isError": is_error}


def _dispatch_tool(name: str, arguments: Any) -> dict[str, Any]:
    if not isinstance(arguments, dict):
        return _tool_result("Tool arguments must be a JSON object.", True)
    try:
        if name == "deepseek_free_setup":
            result = _setup()
        elif name == "deepseek_free_status":
            result = _status()
        elif name == "deepseek_chat":
            result = _chat(arguments)
        else:
            return _tool_result(f"Unknown tool: {name}", True)
        failed = result.startswith(("Free-tier enrollment failed:", "Could not read free-tier status.", "DeepSeek free-tier request failed."))
        return _tool_result(result, failed)
    except (ValueError, TypeError) as exc:
        return _tool_result(str(exc), True)
    except Exception as exc:  # Keep protocol process alive for unexpected tool errors.
        print(f"Tool error ({name}): {exc}", file=sys.stderr, flush=True)
        return _tool_result("Unexpected local MCP server error. See desktop app logs.", True)


def _respond(message_id: Any, result: dict[str, Any] | None = None, error: dict[str, Any] | None = None) -> None:
    response: dict[str, Any] = {"jsonrpc": "2.0", "id": message_id}
    if error is not None:
        response["error"] = error
    else:
        response["result"] = result or {}
    sys.stdout.write(json.dumps(response, ensure_ascii=False, separators=(",", ":")) + "\n")
    sys.stdout.flush()


def main() -> None:
    # MCP stdio transport: one JSON-RPC message per line. Never write logs to stdout.
    for raw in sys.stdin:
        raw = raw.strip()
        if not raw:
            continue
        try:
            message = json.loads(raw)
        except json.JSONDecodeError:
            print("Ignoring malformed JSON-RPC input", file=sys.stderr, flush=True)
            continue
        if not isinstance(message, dict):
            continue

        method = message.get("method")
        message_id = message.get("id")
        params = message.get("params") or {}

        # Notifications have no id and must not receive a response.
        if message_id is None:
            continue

        if method == "initialize":
            requested_version = params.get("protocolVersion", "2025-03-26") if isinstance(params, dict) else "2025-03-26"
            _respond(message_id, {
                "protocolVersion": requested_version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": SERVER_NAME, "version": SERVER_VERSION},
                "instructions": INSTRUCTIONS,
            })
        elif method == "ping":
            _respond(message_id, {})
        elif method == "tools/list":
            _respond(message_id, {"tools": TOOLS})
        elif method == "tools/call":
            if not isinstance(params, dict):
                _respond(message_id, error={"code": -32602, "message": "Invalid params"})
            else:
                name = params.get("name", "")
                result = _dispatch_tool(name, params.get("arguments", {}))
                _respond(message_id, result)
        else:
            _respond(message_id, error={"code": -32601, "message": f"Method not found: {method}"})


if __name__ == "__main__":
    main()
