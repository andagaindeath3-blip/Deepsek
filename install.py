#!/usr/bin/env python3
"""Install the DeepSeek free MCP server for the ChatGPT desktop MCP host."""
from __future__ import annotations

import json
import os
import platform
import re
import shutil
import subprocess
import sys
from pathlib import Path

REPO_INSTALL = "github.com/thevibeworks/deepseek-cli/cmd/deepseek@latest"
SERVER_DIR = Path.home() / ".local" / "share" / "deepseek-free-mcp"
CODEX_CONFIG = Path.home() / ".codex" / "config.toml"


def run(command: list[str], *, capture: bool = False) -> subprocess.CompletedProcess:
    print("+", " ".join(command))
    return subprocess.run(command, check=True, text=True, capture_output=capture)


def quote_toml(value: str) -> str:
    # JSON string escaping is compatible with TOML basic strings for filesystem paths.
    return json.dumps(value, ensure_ascii=False)


def find_go_binary() -> Path:
    go = shutil.which("go")
    if not go:
        raise RuntimeError(
            "Go is not installed. Install Go 1.26.5 or newer from https://go.dev/dl/ "
            "and rerun this script."
        )
    run([go, "install", REPO_INSTALL])
    gobin = subprocess.run([go, "env", "GOBIN"], text=True, capture_output=True, check=True).stdout.strip()
    if gobin:
        bin_dir = Path(gobin)
    else:
        gopath = subprocess.run([go, "env", "GOPATH"], text=True, capture_output=True, check=True).stdout.strip()
        bin_dir = Path(gopath.split(os.pathsep)[0]) / "bin"
    exe = "deepseek.exe" if os.name == "nt" else "deepseek"
    candidate = bin_dir / exe
    if not candidate.is_file():
        found = shutil.which("deepseek")
        if found:
            candidate = Path(found)
        else:
            raise RuntimeError(f"Go install finished, but the deepseek executable was not found at {candidate}")
    return candidate.resolve()


def replace_server_section(text: str, replacement: str) -> str:
    lines = text.splitlines()
    kept: list[str] = []
    skipping = False
    for line in lines:
        stripped = line.strip()
        if stripped.startswith("[") and stripped.endswith("]"):
            section = stripped[1:-1].strip()
            if section == "mcp_servers.deepseek_free" or section.startswith("mcp_servers.deepseek_free."):
                skipping = True
                continue
            skipping = False
        if not skipping:
            kept.append(line)
    base = "\n".join(kept).rstrip()
    return (base + "\n\n" if base else "") + replacement.rstrip() + "\n"


def main() -> int:
    if sys.version_info < (3, 10):
        print("Python 3.10 or newer is required.", file=sys.stderr)
        return 2
    try:
        cli_path = find_go_binary()
    except (RuntimeError, subprocess.CalledProcessError) as exc:
        print(f"\nInstall failed: {exc}", file=sys.stderr)
        return 2

    SERVER_DIR.mkdir(parents=True, exist_ok=True)
    server_source = Path(__file__).resolve().parent / "server.py"
    if not server_source.is_file():
        print("server.py is missing beside install.py", file=sys.stderr)
        return 2
    installed_server = SERVER_DIR / "server.py"
    shutil.copy2(server_source, installed_server)

    settings = {"cli_path": str(cli_path)}
    (SERVER_DIR / "settings.json").write_text(json.dumps(settings, indent=2), encoding="utf-8")

    CODEX_CONFIG.parent.mkdir(parents=True, exist_ok=True)
    current = CODEX_CONFIG.read_text(encoding="utf-8") if CODEX_CONFIG.exists() else ""
    python_path = Path(sys.executable).resolve()
    section = "\n".join([
        "[mcp_servers.deepseek_free]",
        f"command = {quote_toml(str(python_path))}",
        f"args = [{quote_toml(str(installed_server))}]",
        "startup_timeout_sec = 20",
        "tool_timeout_sec = 600",
        'default_tools_approval_mode = "prompt"',
    ])
    updated = replace_server_section(current, section)
    CODEX_CONFIG.write_text(updated, encoding="utf-8")

    print("\nDeepSeek Free MCP has been installed for the desktop MCP host.")
    print(f"Server: {installed_server}")
    print(f"CLI:    {cli_path}")
    print(f"Config: {CODEX_CONFIG}")
    print("\nNext: restart ChatGPT Desktop, open Settings → MCP servers, and confirm deepseek_free is enabled.")
    print("Then ask ChatGPT to call deepseek_free_setup once, followed by deepseek_chat.")
    print("The bridge uses a dedicated free-tier config directory and ignores existing paid API-key environment settings.")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
