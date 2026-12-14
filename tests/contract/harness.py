"""Run the real `grok` binary against a local mock model, in a throwaway HOME.

Grok refuses to start a session without a login, but it accepts a custom
OpenAI-compatible model with its own `api_key`. The mock below is that model:
it streams Chat Completions replies, so a full session runs (hooks, tools,
session store) with no xAI account and no network beyond localhost.

The prompt drives the mock:
- `TOOL:<command>` answers with one `run_terminal_command` call, then text.
- `BADREQ` answers with HTTP 400, which Grok does not retry.
- anything else answers with plain text.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import tempfile
import threading
import time
import tomllib
import unittest
import uuid
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

REPO = Path(__file__).resolve().parents[2]
MOCK_REPLY = "Mock reply: done."


def manifest() -> dict:
    with open(REPO / "aoe-plugin.toml", "rb") as f:
        return tomllib.load(f)


def integration() -> dict:
    (entry,) = manifest()["agent_integrations"]
    return entry


def grok_binary() -> str | None:
    return os.environ.get("GROK_BIN") or shutil.which("grok")


def require_grok(case: unittest.TestCase) -> str:
    binary = grok_binary()
    if binary is None:
        if os.environ.get("CI"):
            case.fail("grok is not installed; CI must install it before the contract tests")
        case.skipTest("grok is not installed; set GROK_BIN or put grok on PATH")
    return binary


def user_texts(request: dict) -> list[str]:
    return [_text(m) for m in request.get("messages", []) if m.get("role") == "user"]


def _text(message: dict) -> str:
    content = message.get("content")
    if isinstance(content, list):
        return " ".join(part.get("text", "") for part in content if isinstance(part, dict))
    return content or ""


class _MockModel(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def log_message(self, *args) -> None:
        pass

    def _json(self, code: int, body: dict) -> None:
        data = json.dumps(body).encode()
        self.send_response(code)
        self.send_header("content-type", "application/json")
        self.send_header("content-length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self) -> None:
        if self.path.endswith("/models"):
            return self._json(200, {"object": "list", "data": [{"id": "mock-1", "object": "model"}]})
        self._json(404, {"error": "not found"})

    def do_POST(self) -> None:
        length = int(self.headers.get("content-length") or 0)
        body = json.loads(self.rfile.read(length) or b"{}")
        self.server.requests.append(body)
        messages = body.get("messages", [])
        last = messages[-1] if messages else {}
        users = user_texts(body)
        prompt = users[-1] if users else ""
        fresh = last.get("role") == "user"
        if fresh and "BADREQ" in prompt:
            return self._json(400, {"error": {"message": "mock invalid request", "type": "invalid_request_error"}})
        tool_call = None
        if fresh and "TOOL:" in prompt:
            command = prompt.split("TOOL:", 1)[1].split("\n", 1)[0].strip()
            arguments = {"command": command, "description": "Run the contract test command."}
            tool_call = {
                "id": "call_" + uuid.uuid4().hex[:8],
                "type": "function",
                "function": {"name": "run_terminal_command", "arguments": json.dumps(arguments)},
            }
        base = {"id": "chatcmpl-" + uuid.uuid4().hex[:8], "object": "chat.completion.chunk",
                "created": int(time.time()), "model": body.get("model")}
        self.send_response(200)
        self.send_header("content-type", "text/event-stream")
        self.send_header("connection", "close")
        self.end_headers()

        def event(choice: dict | None, usage: dict | None = None) -> None:
            chunk = dict(base, choices=[choice] if choice else [])
            if usage:
                chunk["usage"] = usage
            self.wfile.write(b"data: " + json.dumps(chunk).encode() + b"\n\n")
            self.wfile.flush()

        if tool_call:
            delta = {"role": "assistant", "tool_calls": [dict(tool_call, index=0)]}
            event({"index": 0, "delta": delta, "finish_reason": None})
            event({"index": 0, "delta": {}, "finish_reason": "tool_calls"})
        else:
            event({"index": 0, "delta": {"role": "assistant", "content": MOCK_REPLY}, "finish_reason": None})
            event({"index": 0, "delta": {}, "finish_reason": "stop"})
        event(None, {"prompt_tokens": 10, "completion_tokens": 5, "total_tokens": 15})
        self.wfile.write(b"data: [DONE]\n\n")
        self.wfile.flush()
        self.close_connection = True


class GrokCase(unittest.TestCase):
    """One mock model and one throwaway HOME per test."""

    def setUp(self) -> None:
        self.grok = require_grok(self)
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _MockModel)
        self.server.requests = []
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)
        self.home = Path(tempfile.mkdtemp(prefix="grok-contract-"))
        self.addCleanup(shutil.rmtree, self.home, True)
        self.grok_home = self.home / ".grok"
        self.grok_home.mkdir()
        port = self.server.server_address[1]
        (self.grok_home / "config.toml").write_text(
            "[cli]\nauto_update = false\n\n"
            "[model.mock]\nmodel = \"mock-1\"\n"
            f"base_url = \"http://127.0.0.1:{port}/v1\"\n"
            "name = \"Mock\"\napi_key = \"sk-mock\"\napi_backend = \"chat_completions\"\n"
            "context_window = 128000\n\n"
            "[models]\ndefault = \"mock\"\n"
        )
        # A repo, so the launch folder is its own workspace root.
        self.project = self.home / "project"
        self.project.mkdir()
        subprocess.run(["git", "init", "-q", str(self.project)], check=True)

    def env(self, **extra: str) -> dict:
        env = {
            "HOME": str(self.home),
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "LANG": "C.UTF-8",
            "GROK_DISABLE_AUTOUPDATER": "1",
        }
        env.update(extra)
        return env

    def run_grok(self, *args: str, timeout: int = 120, **env: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [self.grok, *args], cwd=self.project, env=self.env(**env),
            capture_output=True, text=True, timeout=timeout,
        )

    def sessions(self) -> list[Path]:
        root = self.grok_home / "sessions"
        if not root.exists():
            return []
        return sorted(p for group in root.iterdir() if group.is_dir() for p in group.iterdir() if p.is_dir())
