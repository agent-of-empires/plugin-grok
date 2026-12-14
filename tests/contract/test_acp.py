"""Grok's ACP server, `grok agent stdio`, checked against the real binary.

AoE cannot launch it from a plugin yet (README.md, Structured view): a plugin
ACP agent starts by its bare binary name with no arguments. These tests keep
the evidence for the declaration AoE would need.
"""

from __future__ import annotations

import json
import select
import subprocess
import time

from harness import MOCK_REPLY, GrokCase

ACP_ARGV = ["agent", "stdio"]


class AcpServer(GrokCase):
    def setUp(self) -> None:
        super().setUp()
        self.proc = subprocess.Popen(
            [self.grok, *ACP_ARGV], cwd=self.project, env=self.env(),
            stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL,
        )
        self.addCleanup(self.proc.wait, 10)
        self.addCleanup(self.proc.stdout.close)
        self.addCleanup(self.proc.stdin.close)
        self.next_id = 0
        self.notifications: list[dict] = []

    def call(self, method: str, params: dict, timeout: float = 60) -> dict:
        self.next_id += 1
        request = {"jsonrpc": "2.0", "id": self.next_id, "method": method, "params": params}
        self.proc.stdin.write((json.dumps(request) + "\n").encode())
        self.proc.stdin.flush()
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            ready, _, _ = select.select([self.proc.stdout], [], [], 0.5)
            if not ready:
                continue
            line = self.proc.stdout.readline()
            self.assertTrue(line, f"grok {' '.join(ACP_ARGV)} exited during {method}")
            message = json.loads(line)
            if message.get("id") == self.next_id and ("result" in message or "error" in message):
                return message
            if "method" in message and "id" not in message:
                self.notifications.append(message)
        self.fail(f"no reply to {method} within {timeout}s")

    def initialize(self) -> dict:
        reply = self.call("initialize", {
            "protocolVersion": 1,
            "clientCapabilities": {"fs": {"readTextFile": False, "writeTextFile": False}, "terminal": False},
        })
        self.assertIn("result", reply, reply)
        return reply["result"]

    def test_initialize_advertises_protocol_1_and_session_load(self) -> None:
        result = self.initialize()
        self.assertEqual(result["protocolVersion"], 1)
        self.assertTrue(result["agentCapabilities"]["loadSession"])
        # No `agentInfo`: the version is only in `_meta`.
        self.assertNotIn("agentInfo", result)
        self.assertRegex(result["_meta"]["agentVersion"], r"^\d+\.\d+\.\d+")

    def test_a_prompt_runs_a_turn(self) -> None:
        self.initialize()
        created = self.call("session/new", {"cwd": str(self.project), "mcpServers": []})
        self.assertIn("result", created, created)
        session_id = created["result"]["sessionId"]
        reply = self.call("session/prompt", {
            "sessionId": session_id, "prompt": [{"type": "text", "text": "say hi"}],
        })
        self.assertEqual(reply.get("result", {}).get("stopReason"), "end_turn", reply)
        text = "".join(
            n["params"]["update"].get("content", {}).get("text", "")
            for n in self.notifications
            if n.get("method") == "session/update"
            and n["params"]["update"].get("sessionUpdate") == "agent_message_chunk"
        )
        self.assertIn(MOCK_REPLY, text)
