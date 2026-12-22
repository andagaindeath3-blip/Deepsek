#!/usr/bin/env python3
"""Public, stateless Streamable HTTP MCP endpoint for Render.

This adapts the repository's existing DeepSeek CLI bridge for a single trusted
MCP client. The free-tier enrollment and quota are shared by this service.
"""
from __future__ import annotations

import json
import os
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

PORT = int(os.environ.get("PORT", "10000"))
MCP_PUBLIC_URL = os.environ.get("MCP_PUBLIC_URL", "https://deepseek-remote-mcp.onrender.com/mcp").rstrip("/")
CLI = os.environ.get("DEEPSEEK_CLI", "deepseek")
DEEPSEEK_BASE_URL = os.environ.get("DEEPSEEK_BASE_URL", "https://api.deepseek.com").rstrip("/")
DEEPSEEK_MODEL = os.environ.get("DEEPSEEK_MODEL", "deepseek-chat")
WEB_PROVIDER_ENTRY = Path(os.environ.get("DEEPSEEK_WEB_PROVIDER_ENTRY", "/opt/deepseek-web-provider/dist/index.js"))
WEB_PROVIDER_LOCK = threading.RLock()
MAX_BODY = 1_500_000
CLI_TIMEOUT = 550
CONFIG_DIR = Path(os.environ.get("DEEPSEEK_CONFIG_DIR", "/tmp/deepseek-config"))
STATE_DIR = Path(os.environ.get("DEEPSEEK_STATE_DIR", "/tmp/deepseek-state"))
STATE_LOCK = threading.RLock()
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
STORAGE_READY = False

TOOLS = [
    {
        "name": "deepseek_chat",
        "description": "Send a prompt to DeepSeek. Uses the free DeepSeek website provider with DEEPSEEK_USER_TOKEN or DEEPSEEK_EMAIL plus DEEPSEEK_PASSWORD; falls back to the official API only when website credentials are absent.",
        "inputSchema": {
            "type": "object",
            "properties": {
                "prompt": {"type": "string", "minLength": 1, "description": "Prompt to send to DeepSeek."},
                "session": {"type": "string", "description": "Optional session name; letters, digits, underscore and hyphen only, max 64 chars."},
                "effort": {"type": "string", "enum": ["low", "high", "max"], "default": "high"},
                "think": {"type": "boolean", "default": True},
            },
            "required": ["prompt"],
            "additionalProperties": False,
        },
    },
]


def _state_archive() -> bytes:
    import io
    import tarfile

    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w:gz") as archive:
        for root, prefix in ((CONFIG_DIR, "config"), (STATE_DIR, "state")):
            root.mkdir(parents=True, exist_ok=True)
            for current, dirs, files in os.walk(root, followlinks=False):
                dirs[:] = [d for d in dirs if not (Path(current) / d).is_symlink()]
                for filename in files:
                    path = Path(current) / filename
                    if path.is_symlink() or not path.is_file():
                        continue
                    relative = path.relative_to(root).as_posix()
                    archive.add(path, arcname=f"{prefix}/{relative}", recursive=False)
    return buffer.getvalue()


def _restore_archive(payload: bytes) -> None:
    import io
    import tarfile

    roots = {"config": CONFIG_DIR, "state": STATE_DIR}
    with tarfile.open(fileobj=io.BytesIO(payload), mode="r:gz") as archive:
        for member in archive.getmembers():
            parts = Path(member.name).parts
            if not parts or parts[0] not in roots or len(parts) < 2:
                continue
            if not member.isfile():
                continue
            root = roots[parts[0]]
            destination = root.joinpath(*parts[1:])
            if not destination.resolve().is_relative_to(root.resolve()):
                continue
            source = archive.extractfile(member)
            if source is None:
                continue
            destination.parent.mkdir(parents=True, exist_ok=True)
            with source, destination.open("wb") as target:
                target.write(source.read())
            try:
                destination.chmod(member.mode & 0o600)
            except OSError:
                pass


def initialize_persistent_storage() -> None:
    global STORAGE_READY
    if not DATABASE_URL:
        STORAGE_READY = True
        print("DATABASE_URL is not configured; using ephemeral local state.", flush=True)
        return
    import psycopg

    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    with psycopg.connect(DATABASE_URL, connect_timeout=15) as connection:
        connection.execute("""
            CREATE TABLE IF NOT EXISTS public.deepseek_mcp_state (
                state_key TEXT PRIMARY KEY CHECK (state_key = 'default'),
                payload BYTEA NOT NULL,
                updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
            )
        """)
        row = connection.execute(
            "SELECT payload FROM public.deepseek_mcp_state WHERE state_key = 'default'"
        ).fetchone()
        if row and row[0]:
            _restore_archive(bytes(row[0]))
        else:
            connection.execute(
                """INSERT INTO public.deepseek_mcp_state (state_key, payload)
                   VALUES ('default', %s)
                   ON CONFLICT (state_key) DO NOTHING""",
                (_state_archive(),),
            )
    STORAGE_READY = True
    print("Persistent DeepSeek state storage is ready.", flush=True)


def persist_state() -> None:
    if not DATABASE_URL:
        return
    import psycopg

    payload = _state_archive()
    with psycopg.connect(DATABASE_URL, connect_timeout=15) as connection:
        connection.execute(
            """INSERT INTO public.deepseek_mcp_state (state_key, payload, updated_at)
               VALUES ('default', %s, now())
               ON CONFLICT (state_key) DO UPDATE
               SET payload = EXCLUDED.payload, updated_at = now()""",
            (payload,),
        )


def run_cli(args: list[str], timeout: int = CLI_TIMEOUT) -> tuple[int, str, str]:
    CONFIG_DIR.mkdir(parents=True, exist_ok=True)
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    # Route the existing CLI transport through DeepSeek. Keep credentials
    # server-side; never log or return them.
    env = os.environ.copy()
    env["DEEPSEEK_CONFIG_DIR"] = str(CONFIG_DIR)
    env["DEEPSEEK_BASE_URL"] = DEEPSEEK_BASE_URL
    env["DEEPSEEK_STATE_DIR"] = str(STATE_DIR)
    with STATE_LOCK:
        try:
            p = subprocess.run(
                [CLI, *args], stdin=subprocess.DEVNULL, stdout=subprocess.PIPE,
                stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace",
                timeout=timeout, env=env, shell=False, check=False,
            )
            result = (p.returncode, p.stdout.strip(), p.stderr.strip())
        except subprocess.TimeoutExpired:
            result = (124, "", f"DeepSeek request timed out after {timeout} seconds.")
        except OSError as exc:
            result = (126, "", f"Could not start DeepSeek CLI: {exc}")
        try:
            persist_state()
        except Exception as exc:
            print(f"Persistent state save failed: {type(exc).__name__}", flush=True)
            if DATABASE_URL:
                return 125, "", "Persistent state could not be saved; the operation was not confirmed."
        return result



def run_web_provider(prompt: str, session: str = "", effort: str = "high", think: bool = True) -> tuple[int, str, str]:
    """Run the pinned upstream MCP provider through its STDIO JSON-RPC interface."""
    if not WEB_PROVIDER_ENTRY.is_file():
        return 126, "", "The bundled DeepSeek web provider is not installed in this image."
    token = os.environ.get("DEEPSEEK_USER_TOKEN", "").strip()
    email = os.environ.get("DEEPSEEK_EMAIL", "").strip()
    password = os.environ.get("DEEPSEEK_PASSWORD", "")
    if not token and not (email and password):
        return 126, "", "Configure DEEPSEEK_EMAIL and DEEPSEEK_PASSWORD (free website login), or DEEPSEEK_USER_TOKEN, in Render Environment."
    requests = [
        {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {
            "protocolVersion": "2025-03-26", "capabilities": {},
            "clientInfo": {"name": "deepseek-remote-mcp", "version": "1.0.0"}}},
        {"jsonrpc": "2.0", "method": "notifications/initialized"},
        {"jsonrpc": "2.0", "id": 2, "method": "tools/call", "params": {
            "name": "deepseek_chat", "arguments": {
                "message": prompt,
                "model": DEEPSEEK_MODEL if DEEPSEEK_MODEL in ("deepseek-chat", "deepseek-reasoner") else "deepseek-chat",
                "max_tokens": 8192 if effort == "max" else 4096,
                "temperature": 0.2 if effort == "low" else 0.7,
                "session_key": session or None}}}
    ]
    payload = "".join(json.dumps(item, ensure_ascii=False) + "\n" for item in requests)
    env = os.environ.copy()
    # Force the upstream provider into its free website-backed auth mode.
    # Prefer an explicitly supplied website token; otherwise use email/password.
    env.pop("DEEPSEEK_API_KEY", None)
    env.pop("DEEPSEEK_BASE_URL", None)
    if token:
        env.pop("DEEPSEEK_EMAIL", None)
        env.pop("DEEPSEEK_PASSWORD", None)
        env["DEEPSEEK_USER_TOKEN"] = token
    else:
        env.pop("DEEPSEEK_USER_TOKEN", None)
        env["DEEPSEEK_EMAIL"] = email
        env["DEEPSEEK_PASSWORD"] = password
    with WEB_PROVIDER_LOCK:
        try:
            completed = subprocess.run(
                ["node", str(WEB_PROVIDER_ENTRY)], input=payload,
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                encoding="utf-8", errors="replace", timeout=CLI_TIMEOUT,
                env=env, shell=False, check=False)
        except subprocess.TimeoutExpired:
            return 124, "", "DeepSeek website request timed out."
        except OSError as exc:
            return 126, "", f"Could not start DeepSeek website provider: {type(exc).__name__}"
    response = None
    for line in completed.stdout.splitlines():
        try:
            item = json.loads(line)
        except json.JSONDecodeError:
            continue
        if isinstance(item, dict) and item.get("id") == 2:
            response = item
    if response is None:
        # Surface useful provider diagnostics while redacting configured credentials.
        diagnostic = (completed.stderr or "").strip()
        for secret in (token, email, password):
            if secret:
                diagnostic = diagnostic.replace(secret, "[REDACTED]")
        diagnostic = diagnostic[-4000:]
        if diagnostic:
            return completed.returncode or 1, "", "DeepSeek website provider returned no MCP tool response. Provider diagnostics: " + diagnostic
        return completed.returncode or 1, "", "DeepSeek website provider returned no MCP tool response; provider stderr was empty."
    if "error" in response:
        return 1, "", str(response["error"].get("message", "DeepSeek provider error"))
    result = response.get("result", {})
    parts = result.get("content", [])
    output = "\n".join(part.get("text", "") for part in parts if isinstance(part, dict) and part.get("type") == "text").strip()
    failed = bool(result.get("isError")) or not output
    return (1 if failed else 0), output, ("DeepSeek website provider reported an error." if failed else "")


def tool_result(name: str, args: Any) -> dict[str, Any]:
    if not isinstance(args, dict):
        return {"content": [{"type": "text", "text": "Tool arguments must be an object."}], "isError": True}
    allowed_arguments = {
        "deepseek_chat": {"prompt", "session", "effort", "think"},
    }
    if name not in allowed_arguments:
        return {"content": [{"type": "text", "text": f"Unknown tool: {name}"}], "isError": True}
    unexpected = set(args) - allowed_arguments[name]
    if unexpected:
        return {"content": [{"type": "text", "text": "Unexpected argument(s): " + ", ".join(sorted(unexpected))}], "isError": True}
    if name == "deepseek_chat":
        prompt = args.get("prompt")
        effort = args.get("effort", "high")
        think = args.get("think", True)
        session = args.get("session", "")
        if not isinstance(prompt, str) or not prompt.strip() or len(prompt) > 100_000:
            value, failed = "prompt must contain 1 to 100,000 characters.", True
        elif effort not in ("low", "high", "max") or not isinstance(think, bool):
            value, failed = "Invalid effort or think value.", True
        elif session and (not isinstance(session, str) or len(session) > 64 or not all(c.isalnum() or c in "_-" for c in session)):
            value, failed = "session may contain only letters, digits, underscore and hyphen (max 64).", True
        elif os.environ.get("DEEPSEEK_USER_TOKEN", "").strip() or (os.environ.get("DEEPSEEK_EMAIL", "").strip() and os.environ.get("DEEPSEEK_PASSWORD", "")):
            code, out, err = run_web_provider(prompt, session, effort, think)
            value = out if code == 0 and out else ("DeepSeek website request failed. " + (err or out or f"Provider exited with code {code}"))
            failed = code != 0
        elif os.environ.get("DEEPSEEK_API_KEY"):
            command = ["chat", prompt, "--model", DEEPSEEK_MODEL, "--effort", effort, "--think", "on" if think else "off", "--stream=false"]
            if session:
                command.extend(["--session", session])
            code, out, err = run_cli(command)
            value = out if code == 0 and out else ("DeepSeek API request failed. " + (err or out or f"CLI exited with code {code}"))
            failed = code != 0
        else:
            value, failed = "Configure DEEPSEEK_EMAIL and DEEPSEEK_PASSWORD for free website-backed mode (no API key or user token needed), or DEEPSEEK_USER_TOKEN as an alternative, in the private Render environment.", True
    else:
        value, failed = f"Unknown tool: {name}", True
    return {"content": [{"type": "text", "text": value}], "isError": bool(failed)}


class Handler(BaseHTTPRequestHandler):
    server_version = "DeepSeekRemoteMCP/1.0"

    def log_message(self, fmt: str, *args: Any) -> None:
        # Avoid logging request bodies, prompts, auth headers, or query strings.
        print(f"{self.client_address[0]} {fmt % args}", flush=True)

    def _json(self, status: int, payload: Any) -> None:
        data = json.dumps(payload, ensure_ascii=False, separators=(",", ":")).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(data)

    def do_HEAD(self) -> None:
        if self.path in ("/", "/healthz"):
            self.send_response(200)
            self.send_header("Content-Type", "application/json; charset=utf-8")
            self.send_header("Cache-Control", "no-store")
            self.send_header("Content-Length", "0")
            self.end_headers()
        elif self.path == "/mcp":
            self.send_response(405)
            self.send_header("Allow", "POST")
            self.send_header("Content-Length", "0")
            self.end_headers()
        else:
            self.send_response(404)
            self.send_header("Content-Length", "0")
            self.end_headers()

    def do_GET(self) -> None:
        if self.path == "/":
            self._json(200, {"service": "DeepSeek Remote MCP", "endpoint": "/mcp", "health": "/healthz"})
        elif self.path == "/healthz":
            self._json(200, {"ok": True, "service": "deepseek-remote-mcp"})
        elif self.path == "/mcp":
            self.send_response(405)
            self.send_header("Allow", "POST")
            self.send_header("Content-Length", "0")
            self.end_headers()
        else:
            self._json(404, {"error": "not_found"})

    def do_POST(self) -> None:
        if self.path != "/mcp":
            self._json(404, {"error": "not_found"})
            return
        try:
            length = int(self.headers.get("Content-Length", "0"))
        except ValueError:
            length = 0
        if length < 1 or length > MAX_BODY:
            self._json(413, {"error": "invalid_content_length"})
            return
        try:
            request = json.loads(self.rfile.read(length))
        except (json.JSONDecodeError, UnicodeDecodeError):
            self._json(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32700, "message": "Parse error"}})
            return
        if not isinstance(request, dict) or request.get("jsonrpc") != "2.0":
            self._json(400, {"jsonrpc": "2.0", "id": None, "error": {"code": -32600, "message": "Invalid Request"}})
            return
        message_id = request.get("id")
        if message_id is None:
            self.send_response(202)
            self.send_header("Content-Length", "0")
            self.end_headers()
            return
        method = request.get("method")
        params = request.get("params") or {}
        if method == "initialize":
            version = params.get("protocolVersion", "2025-03-26") if isinstance(params, dict) else "2025-03-26"
            result = {
                "protocolVersion": version,
                "capabilities": {"tools": {"listChanged": False}},
                "serverInfo": {"name": "deepseek-remote-mcp", "version": "1.2.0"},
                "instructions": "Public unauthenticated remote DeepSeek MCP bridge. Anyone with the endpoint can call it. Prompts are sent to the configured DeepSeek provider; do not send secrets or confidential data.",
            }
        elif method == "ping":
            result = {}
        elif method == "tools/list":
            result = {"tools": TOOLS}
        elif method == "tools/call":
            if not isinstance(params, dict) or not isinstance(params.get("name"), str):
                self._json(200, {"jsonrpc": "2.0", "id": message_id, "error": {"code": -32602, "message": "Invalid params"}})
                return
            result = tool_result(params["name"], params.get("arguments", {}))
        else:
            self._json(200, {"jsonrpc": "2.0", "id": message_id, "error": {"code": -32601, "message": f"Method not found: {method}"}})
            return
        self._json(200, {"jsonrpc": "2.0", "id": message_id, "result": result})


if __name__ == "__main__":
    initialize_persistent_storage()
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
