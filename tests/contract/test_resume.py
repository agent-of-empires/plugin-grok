"""Session id capture and resume, checked against the real binary.

AoE's identity hook runs `aoe __extract-session-id --field session-id`, which
reads the top-level `session_id` of the hook's stdin JSON, and its status
hooks only trust a payload carrying the compact `"session_id":"<id>"` form.
The id it captures goes back to Grok as `--resume <id>`.
"""

from __future__ import annotations

import json
import re

from harness import GrokCase, integration, user_texts

SESSION_ID = re.compile(r'"session_id":"([0-9a-f-]{36})"')


class SessionIdentity(GrokCase):
    def setUp(self) -> None:
        super().setUp()
        self.log = self.home / "hook-calls"
        self.log.mkdir()
        record = "sh -c 'cat > \"$AOE_CONTRACT_LOG/$(date +%s%N)-$0.json\"' "
        events = {decl["event"] for decl in integration()["hooks"]["events"] if "identity_field" in decl}
        self.assertEqual(events, {"SessionStart", "UserPromptSubmit"})
        hooks = {event: [{"hooks": [{"type": "command", "command": record + event}]}] for event in events}
        hooks_file = self.home / integration()["hooks"]["settings_rel_path"]
        hooks_file.parent.mkdir(parents=True, exist_ok=True)
        hooks_file.write_text(json.dumps({"hooks": hooks}))

    def turn(self, *args: str) -> list[tuple[str, str, dict]]:
        """One headless turn; return (event, compact session id, payload) per identity hook call."""
        result = self.run_grok("-p", *args, AOE_CONTRACT_LOG=str(self.log))
        self.assertEqual(result.returncode, 0, result.stderr)
        calls = []
        for path in sorted(self.log.iterdir(), key=lambda p: int(p.name.split("-")[0])):
            raw = path.read_text()
            compact = SESSION_ID.search(raw)
            self.assertIsNotNone(compact, f"no compact session_id in {path.name}: {raw[:200]}")
            calls.append((path.stem.split("-", 1)[1], compact.group(1), json.loads(raw)))
            path.unlink()
        return calls

    def test_identity_hooks_carry_the_session_id(self) -> None:
        calls = self.turn("say hi")
        self.assertEqual([event for event, _, _ in calls], ["SessionStart", "UserPromptSubmit"])
        (session,) = self.sessions()
        for _, compact, payload in calls:
            self.assertEqual(compact, session.name)
            self.assertEqual(payload["session_id"], session.name)

    def test_resume_flag_continues_the_captured_session(self) -> None:
        launch = integration()["launch"]
        self.assertEqual(launch["resume"], {"kind": "flag", "flag": "--resume"})
        (_, first_id, _), *_ = self.turn("first turn AOE-1")
        before = len(self.server.requests)
        calls = self.turn(launch["resume"]["flag"], first_id, "second turn AOE-2")
        # The model sees the first turn again. Grok may also send side requests
        # (such as a title) that carry only the latest exchange.
        prompts = [" ".join(user_texts(request)) for request in self.server.requests[before:]]
        self.assertTrue(any("AOE-1" in p and "AOE-2" in p for p in prompts), prompts)
        self.assertEqual({compact for _, compact, _ in calls}, {first_id})
        start = next(payload for event, _, payload in calls if event == "SessionStart")
        self.assertEqual(start["source"], "load")
        (session,) = self.sessions()
        self.assertEqual(session.name, first_id)
