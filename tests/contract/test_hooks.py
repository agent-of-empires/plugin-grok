"""The manifest's hook events, matchers and statuses, checked against what Grok fires.

AoE writes one matcher group per declared event into `~/.grok/hooks/aoe.json`
(Claude Code's settings format), each running a command that writes the
declared status. These tests install the same groups with a command that
records the status instead, run real turns, and check the statuses AoE would
end up showing. A headless run (`-p`) trusts the folder, so its hooks run.
"""

from __future__ import annotations

import json
import unittest

from harness import GrokCase, integration

# The hook's own name and the status it would write, for one recorded call.
RECORD = "sh -c 'cat > \"$AOE_CONTRACT_LOG/$(date +%s%N)-$0-$1.json\"' {event} {status}"


class PluginHooks(GrokCase):
    """Installs the manifest's hook groups, each recording the status it writes."""

    def setUp(self) -> None:
        super().setUp()
        self.log = self.home / "hook-calls"
        self.log.mkdir()
        groups: dict[str, list] = {}
        for index, decl in enumerate(integration()["hooks"]["events"]):
            status = decl.get("status")
            if status is None:
                continue
            command = RECORD.format(event=decl["event"], status=f"{status}:{index}")
            group = {"hooks": [{"type": "command", "command": command}]}
            if "matcher" in decl:
                group["matcher"] = decl["matcher"]
            groups.setdefault(decl["event"], []).append(group)
        hooks_file = self.home / integration()["hooks"]["settings_rel_path"]
        hooks_file.parent.mkdir(parents=True, exist_ok=True)
        hooks_file.write_text(json.dumps({"hooks": groups}))

    def statuses(self, *args: str) -> list[tuple[str, str]]:
        """Run one headless turn; return (event, status AoE writes) per hook call, in order."""
        result = self.run_grok("-p", *args, AOE_CONTRACT_LOG=str(self.log))
        self.assertIn(result.returncode, (0, 1), result.stderr)
        events = integration()["hooks"]["events"]
        calls = []
        for path in sorted(self.log.iterdir(), key=lambda p: int(p.name.split("-")[0])):
            _, event, tagged = path.stem.split("-", 2)
            status, index = tagged.split(":")
            payload = json.loads(path.read_text())
            if payload.get("tool_name") in events[int(index)].get("waiting_tools", []):
                status = "waiting"
            calls.append((event, status))
        return calls


class HookStatus(PluginHooks):
    def test_a_turn_runs_then_goes_idle(self) -> None:
        self.assertEqual(
            self.statuses("say hi"),
            # The second Stop (reason `shutdown`) is the headless process exiting.
            [("UserPromptSubmit", "running"), ("Stop", "idle"), ("Stop", "idle")],
        )

    def test_an_approval_prompt_is_waiting(self) -> None:
        url = f"http://127.0.0.1:{self.server.server_address[1]}/v1/models"
        self.assertEqual(
            self.statuses(f"TOOL:curl -s {url}"),
            [
                ("UserPromptSubmit", "running"),
                ("PreToolUse", "running"),
                ("Notification", "waiting"),
                ("Stop", "idle"),
            ],
        )

    def test_an_approved_tool_keeps_running(self) -> None:
        url = f"http://127.0.0.1:{self.server.server_address[1]}/v1/models"
        self.assertEqual(
            self.statuses(integration()["launch"]["yolo"]["flag"], f"TOOL:curl -s {url}"),
            [
                ("UserPromptSubmit", "running"),
                ("PreToolUse", "running"),
                ("PostToolUse", "running"),
                ("Stop", "idle"),
                ("Stop", "idle"),
            ],
        )

    def test_a_failed_request_is_an_error(self) -> None:
        # Grok also sends an `agent_error` notification, which no matcher takes.
        self.assertEqual(
            self.statuses("BADREQ"),
            [("UserPromptSubmit", "running"), ("StopFailure", "error"), ("Stop", "idle")],
        )

    def test_a_question_tool_is_waiting(self) -> None:
        pre = [d for d in integration()["hooks"]["events"] if d["event"] == "PreToolUse"]
        # Grok's question tool. A headless run cannot show it, so only the name is checked.
        self.assertIn("ask_user_question", pre[0]["waiting_tools"])


class ClaudeCompatHooks(PluginHooks):
    """AoE's Claude hooks in `~/.claude/settings.json` also run inside Grok.

    Grok runs Claude Code's user hooks after its own for the same event. AoE
    1.28.0 declares Claude's `StopFailure` as idle, so it overwrites this
    plugin's error. The README tells users to turn that compatibility off.
    """

    def setUp(self) -> None:
        super().setUp()
        events = integration()["hooks"]["events"]
        index = next(i for i, d in enumerate(events) if d["event"] == "StopFailure")
        command = RECORD.format(event="StopFailure", status=f"idle:{index}")
        settings = self.home / ".claude" / "settings.json"
        settings.parent.mkdir()
        group = {"hooks": [{"type": "command", "command": command}]}
        settings.write_text(json.dumps({"hooks": {"StopFailure": [group]}}))

    def test_they_run_after_the_plugins_hooks(self) -> None:
        self.assertEqual(
            self.statuses("BADREQ"),
            [("UserPromptSubmit", "running"), ("StopFailure", "error"), ("StopFailure", "idle"), ("Stop", "idle")],
        )

    def test_the_compat_switch_turns_them_off(self) -> None:
        with (self.grok_home / "config.toml").open("a") as config:
            config.write("\n[compat.claude]\nhooks = false\n")
        self.assertEqual(
            self.statuses("BADREQ"),
            [("UserPromptSubmit", "running"), ("StopFailure", "error"), ("Stop", "idle")],
        )


if __name__ == "__main__":
    unittest.main()
