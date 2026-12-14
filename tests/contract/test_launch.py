"""The launch flags the manifest declares, checked against the real binary."""

from __future__ import annotations

import re
import subprocess
import unittest

from harness import MOCK_REPLY, GrokCase, integration, require_grok


def help_options(grok: str) -> set[str]:
    out = subprocess.run([grok, "--help"], capture_output=True, text=True, check=True).stdout
    return set(re.findall(r"(?<![\w-])(--?[A-Za-z][\w-]*)", out))


class DeclaredFlags(unittest.TestCase):
    def test_every_declared_flag_is_a_grok_option(self) -> None:
        options = help_options(require_grok(self))
        launch = integration()["launch"]
        declared = {
            "oneshot_flag": launch["oneshot_flag"],
            "model_flag": launch["model_flag"],
            "instruction_flag": launch["instruction_flag"].split()[0],
            "yolo": launch["yolo"]["flag"],
        }
        if "resume" in launch:
            declared["resume"] = launch["resume"]["flag"]
        for key, flag in declared.items():
            self.assertIn(flag, options, f"{key} = {flag!r} is not in `grok --help`")

    def test_the_command_is_the_grok_binary(self) -> None:
        # `agent` is the same binary under Cursor's name; never detect Grok by it.
        self.assertEqual(integration()["command"], "grok")

    def test_version_reports_grok(self) -> None:
        out = subprocess.run([require_grok(self), "--version"], capture_output=True, text=True, check=True).stdout
        self.assertRegex(out, r"^grok \d+\.\d+\.\d+")


class LaunchBehavior(GrokCase):
    def test_oneshot_and_model_flags_print_one_reply(self) -> None:
        launch = integration()["launch"]
        result = self.run_grok(launch["oneshot_flag"], "say hi", launch["model_flag"], "mock")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(result.stdout.strip(), MOCK_REPLY)

    def test_instruction_flag_reaches_the_system_prompt(self) -> None:
        launch = integration()["launch"]
        marker = "AOE-CONTRACT-RULE-7f3e"
        instruction = launch["instruction_flag"].replace("{}", marker).split(" ", 1)
        result = self.run_grok(*instruction, launch["oneshot_flag"], "say hi")
        self.assertEqual(result.returncode, 0, result.stderr)
        (session,) = self.sessions()
        self.assertIn(marker, (session / "system_prompt.txt").read_text())

    def test_yolo_flag_runs_a_tool_that_otherwise_needs_approval(self) -> None:
        launch = integration()["launch"]
        # A network command needs approval, which a headless run cannot ask for.
        url = f"http://127.0.0.1:{self.server.server_address[1]}/v1/models"
        prompt = f"TOOL:curl -s {url} -o fetched.json"
        refused = self.run_grok(launch["oneshot_flag"], prompt)
        self.assertIn("permission required", refused.stderr)
        self.assertFalse((self.project / "fetched.json").exists())
        allowed = self.run_grok(launch["yolo"]["flag"], launch["oneshot_flag"], prompt)
        self.assertEqual(allowed.returncode, 0, allowed.stderr)
        self.assertTrue((self.project / "fetched.json").exists(), allowed.stdout + allowed.stderr)


if __name__ == "__main__":
    unittest.main()
