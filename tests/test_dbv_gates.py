"""Run the script inlined in the dbv-gates workflow against a scratch git repository."""

import os
import re
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

WORKFLOW = Path(__file__).resolve().parents[1] / ".github" / "workflows" / "dbv-gates.yml"
SCRIPT = textwrap.dedent(re.search(r"<<'PY'\n(.*?)\n\s*PY\n", WORKFLOW.read_text(), re.S).group(1))
GOOD = "Refs #1\n"


class Gates(unittest.TestCase):
    def run_gates(self, body, path="app.js", text="ok\n", event="pull_request", user="someone"):
        with tempfile.TemporaryDirectory() as repo:
            def git(*args):
                return subprocess.run(
                    ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false",
                     "-c", "core.hooksPath=/dev/null", *args],
                    cwd=repo, text=True, capture_output=True, check=True).stdout.strip()

            git("init", "-q")
            git("commit", "-q", "--allow-empty", "-m", "base")
            base = git("rev-parse", "HEAD")
            target = Path(repo, path)
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(text)
            git("add", "-A")
            git("commit", "-q", "-m", "head")
            env = dict(os.environ, PR_BODY=body, PR_USER=user, PR_BASE_SHA=base, GITHUB_EVENT_NAME=event,
                       PR_HEAD_SHA=git("rev-parse", "HEAD"))
            return subprocess.run([sys.executable, "-I", "-c", SCRIPT], cwd=repo, env=env,
                                  text=True, capture_output=True)

    def test_closing_keyword_fails(self):
        result = self.run_gates("Closes #1\n")
        self.assertEqual(result.returncode, 1, result.stderr)
        self.assertIn("closing keyword", result.stdout)

    def test_good_body_passes(self):
        result = self.run_gates(GOOD)
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)

    def test_control_file_needs_both_lines(self):
        self.assertEqual(self.run_gates(GOOD, ".github/workflows/x.yml").returncode, 1)
        body = GOOD + "Undo: revert\nEnforcement lost: none\n"
        self.assertEqual(self.run_gates(body, ".github/workflows/x.yml").returncode, 0)

    def test_skip_marker_in_security_test_fails(self):
        # Split so this file does not trip the gate it tests.
        marker = "@pytest.mark." + "skip\n"
        self.assertEqual(self.run_gates(GOOD, "tests/test_auth.py", marker).returncode, 1)

    def test_hook_and_plugin_paths_are_control_files(self):
        for path in ("scripts/hooks/x.py", "plugins/p/hooks/x.py", "plugins/p/scripts/x.sh"):
            with self.subTest(path=path):
                self.assertEqual(self.run_gates(GOOD, path).returncode, 1)

    def test_unsupported_event_fails(self):
        for event in ("push", "pull_request_target", "merge_group"):
            with self.subTest(event=event):
                result = self.run_gates(GOOD, event=event)
                self.assertEqual(result.returncode, 1, result.stderr)
                self.assertIn("unsupported event", result.stdout)

    def test_dependency_bot_is_skipped(self):
        result = self.run_gates("Closes #1\n", user="dependabot[bot]")
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertIn("SKIP", result.stdout)

    def test_fenced_closing_keyword_is_exempt(self):
        result = self.run_gates("```\nCloses #1\n```\n")
        self.assertEqual(result.returncode, 0, result.stdout + result.stderr)


if __name__ == "__main__":
    unittest.main()
