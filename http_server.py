#!/usr/bin/env python3
"""Authenticated, stateless Streamable HTTP MCP endpoint for Render.

This adapts the repository's existing DeepSeek CLI bridge for a single trusted
MCP client. The free-tier enrollment and quota are shared by this service.
"""
from __future__ import annotations

import hmac
import json
import os
import subprocess
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

PORT = int(os.environ.get("PORT", "10000"))
AUTH_TOKEN = os.environ.get("MCP_AUTH_TOKEN", "")
AUTH0_DOMAIN = os.environ.get("AUTH0_DOMAIN", "").strip().removeprefix("https://").removesuffix("/")
AUTH0_AUDIENCE = os.environ.get("AUTH0_AUDIENCE", "").strip()
AUTH0_ISSUER = f"https://{AUTH0_DOMAIN}/" if AUTH0_DOMAIN else ""
MCP_PUBLIC_URL = os.environ.get("MCP_PUBLIC_URL", "https://deepseek-remote-mcp.onrender.com/mcp").rstrip("/")
AUTH0_JWKS_URL = f"https://{AUTH0_DOMAIN}/.well-known/jwks.json" if AUTH0_DOMAIN else ""
CLI = os.environ.get("DEEPSEEK_CLI", "deepseek")
MAX_BODY = 1_500_000
CLI_TIMEOUT = 550
CONFIG_DIR = Path(os.environ.get("DEEPSEEK_CONFIG_DIR", "/tmp/deepseek-config"))
STATE_DIR = Path(os.environ.get("DEEPSEEK_STATE_DIR", "/tmp/deepseek-state"))
STATE_LOCK = threading.RLock()
DATABASE_URL = os.environ.get("DATABASE_URL", "").strip()
STORAGE_READY = False

TOOLS = [
    {
        "name": "deepseek_free_setup",
        "description": "Enroll the Render service in the community no-key DeepSeek free tier. The service's enrollment and daily quota are shared by its authorized MCP client.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "deepseek_free_status",
        "description": "Show the shared free-tier enrollment and remaining quota.",
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "deepseek_chat",
        "description": "Send a prompt to DeepSeek Flash through the community free-tier gateway. Prompts leave this server and are sent to the third-party gateway.",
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
    env = os.environ.copy()
    for key in ("DEEPSEEK_API_KEY", "DEEPSEEK_BASE_URL", "DEEPSEEK_FREE_URL"):
        env.pop(key, None)
    env["DEEPSEEK_CONFIG_DIR"] = str(CONFIG_DIR)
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


def tool_result(name: str, args: Any) -> dict[str, Any]:
    if not isinstance(args, dict):
        return {"content": [{"type": "text", "text": "Tool arguments must be an object."}], "isError": True}
    allowed_arguments = {
        "deepseek_free_setup": set(),
        "deepseek_free_status": set(),
        "deepseek_chat": {"prompt", "session", "effort", "think"},
    }
    if name not in allowed_arguments:
        return {"content": [{"type": "text", "text": f"Unknown tool: {name}"}], "isError": True}
    unexpected = set(args) - allowed_arguments[name]
    if unexpected:
        return {"content": [{"type": "text", "text": "Unexpected argument(s): " + ", ".join(sorted(unexpected))}], "isError": True}
    if name == "deepseek_free_setup":
        code, out, err = run_cli(["free"], 120)
        value = out or err or ("Free-tier enrollment completed." if code == 0 else f"CLI exited with code {code}")
    elif name == "deepseek_free_status":
        code, out, err = run_cli(["free", "status", "--json"], 30)
        if code == 0:
            try:
                value = json.dumps(json.loads(out), ensure_ascii=False, indent=2)
            except json.JSONDecodeError:
                value = out or "The CLI returned an empty status response."
        else:
            value = "Could not read free-tier status. Run deepseek_free_setup first. " + (err or out or f"CLI exited with code {code}")
    elif name == "deepseek_chat":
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
        else:
            command = ["chat", prompt, "--model", "deepseek-flash", "--effort", effort, "--think", "on" if think else "off", "--stream=false"]
            if session:
                command.extend(["--session", session])
            code, out, err = run_cli(command)
            value = out if code == 0 and out else ("DeepSeek free-tier request failed. " + (err or out or f"CLI exited with code {code}"))
            failed = code != 0
    else:
        value, failed = f"Unknown tool: {name}", True
    if name == "deepseek_free_setup":
        failed = code != 0
    elif name == "deepseek_free_status":
        failed = code != 0 or value.startswith("Could not read")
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

    def _authorized(self) -> bool:
        supplied = self.headers.get("Authorization", "")
        if AUTH_TOKEN and hmac.compare_digest(supplied, "Bearer " + AUTH_TOKEN):
            return True
        if not (AUTH0_DOMAIN and AUTH0_AUDIENCE and supplied.startswith("Bearer ")):
            return False
        token = supplied[7:].strip()
        if not token or len(token) > 16384:
            return False
        try:
            import jwt
            from jwt import PyJWKClient
            jwks = PyJWKClient(AUTH0_JWKS_URL, cache_jwk_set=True, lifespan=300)
            signing_key = jwks.get_signing_key_from_jwt(token)
            claims = jwt.decode(token, signing_key.key, algorithms=["RS256"], audience=AUTH0_AUDIENCE, issuer=AUTH0_ISSUER, options={"require": ["exp", "iat", "iss", "aud", "sub"]}, leeway=60)
            granted_scopes = set(str(claims.get("scope", "")).split())
            return bool(claims.get("sub")) and "mcp:invoke" in granted_scopes
        except Exception:
            return False

    def _auth_challenge(self) -> None:
        metadata = MCP_PUBLIC_URL.split("/mcp", 1)[0] + "/.well-known/oauth-protected-resource"
        body = b'{"error":"unauthorized"}'
        self.send_response(401)
        self.send_header("WWW-Authenticate", f'Bearer resource_metadata="{metadata}"')
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Cache-Control", "no-store")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def _resource_metadata(self) -> dict[str, Any]:
        return {"resource": MCP_PUBLIC_URL, "authorization_servers": [AUTH0_ISSUER], "scopes_supported": ["openid", "profile", "offline_access", "mcp:invoke"], "bearer_methods_supported": ["header"]}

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
        elif self.path in ("/.well-known/oauth-protected-resource", "/.well-known/oauth-protected-resource/mcp"):
            if not (AUTH0_DOMAIN and AUTH0_AUDIENCE):
                self._json(404, {"error": "oauth_not_configured"})
            else:
                self._json(200, self._resource_metadata())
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
        if not self._authorized():
            self._auth_challenge()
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
                "serverInfo": {"name": "deepseek-remote-mcp", "version": "1.0.0"},
                "instructions": "Authenticated remote bridge to the community DeepSeek free-tier gateway. The free-tier enrollment and quota are shared by this service. Do not send secrets or confidential data.",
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
    if not AUTH_TOKEN or len(AUTH_TOKEN) < 32:
        raise SystemExit("MCP_AUTH_TOKEN must be configured with at least 32 characters.")
    initialize_persistent_storage()
    ThreadingHTTPServer(("0.0.0.0", PORT), Handler).serve_forever()
