"""`session.py finish` asks the rule questions before it merges anything (SMART-RULE-0036).

The finish runs for real in test_session's throwaway brain (SMART-RULE-0022). What the lines say for each
state of the model list is proved in test_rule_review.py. Run from the brain root:
    python -m unittest discover -s shared/skills/repository-preflight/tests -p "test_finish_questions.py"
"""
from __future__ import annotations

import json
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import background  # noqa: E402
import rule_review  # noqa: E402
import session  # noqa: E402
import test_session  # noqa: E402  (the module, not its test class: a class named here would run twice)
from test_session import cli, git, write  # noqa: E402

MODEL = "Example Model 2.0 <noreply@example.com>"
TRAILERS = f"\n\nTool: test\nCo-Authored-By: {MODEL}\n"


@unittest.skipUnless(test_session.HAS_GIT, "git is not installed")
class FinishQuestionsTest(unittest.TestCase):
    start = test_session.SessionTests.start
    on_origin = test_session.SessionTests.on_origin
    tearDown = test_session.SessionTests.tearDown

    def setUp(self):
        test_session.SessionTests.setUp(self)
        self.copy = self.start("alpha")
        write(self.copy / "memory" / "fresh.md", "a new note\n")
        self.commit("A note")

    def commit(self, subject: str) -> None:
        git(self.copy / "memory", "add", "-A")
        git(self.copy / "memory", "commit", "-q", "-m", subject + TRAILERS)

    def finish(self, name: str, *extra: str) -> tuple[int, str]:
        """A finish as an agent types it first: without `--answered`. It waits unless a test says otherwise."""
        wait = () if "--background" in extra else ("--foreground",)
        return cli("--root", str(self.shared), "finish", name, "--sessions", str(self.sessions),
                   "--no-preflight", *wait, *extra)

    def test_a_finish_asks_first_and_merges_nothing(self):
        code, out = self.finish("alpha")
        self.assertEqual(code, rule_review.STOP, out)
        lines = out.splitlines()
        self.assertEqual(lines[:len(rule_review.QUESTIONS)], list(rule_review.QUESTIONS))
        self.assertTrue(lines[-2].startswith("model not yet rule-tested: Example Model 2.0 made this session's "
                                             "commits"), out)
        self.assertEqual(lines[-1], rule_review.THEN)
        self.assertTrue((self.copy / "memory" / "fresh.md").is_file())       # the copy is still open
        with self.assertRaises(Exception):
            self.on_origin("memory", "fresh.md")                             # and nothing was pushed

    def test_a_yes_is_recorded_in_the_open_copy_and_delivered_by_the_same_finish(self):
        self.assertEqual(self.finish("alpha")[0], rule_review.STOP)
        write(self.copy / rule_review.MODELS, json.dumps({"offered": [{"model": "Example Model 2.0"}]}))
        write(self.copy / "memory" / "learning.md", "---\nrule_candidate: EXAMPLE-RULE-0001\n---\n")
        self.commit("What the answers need")
        code, out = self.finish("alpha", "--answered")
        self.assertEqual(code, 0, out)
        self.assertNotIn(rule_review.QUESTIONS[0], out)
        self.assertIn("session alpha finished and removed", out.splitlines())
        self.assertIn("EXAMPLE-RULE-0001", self.on_origin("memory", "learning.md"))
        self.assertIn("Example Model 2.0", self.on_origin("memory", rule_review.MODELS.split("/", 1)[1]))

    def test_a_background_finish_asks_before_the_job_starts(self):
        code, out = self.finish("alpha", "--background")
        self.assertEqual(code, rule_review.STOP, out)
        self.assertIn(rule_review.QUESTIONS[0], out.splitlines())
        self.assertNotIn("started in the background", out)
        self.assertFalse(background.record_path(self.shared, "finish", "alpha").exists())

    def test_in_a_thread_the_prompt_hook_runs_for_a_finish_without_a_flag_asks_before_the_job_starts(self):
        background.report(self.shared, "thread-a")                           # what the per-prompt hook does
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "thread-a"}):
            code, out = cli("--root", str(self.shared), "finish", "alpha", "--sessions", str(self.sessions),
                            "--no-preflight")
        self.assertEqual(code, rule_review.STOP, out)
        self.assertFalse(background.record_path(self.shared, "finish", "alpha").exists())

    def test_inside_a_background_job_nothing_is_asked(self):
        with mock.patch.dict(os.environ, {background.JOB_ENV: "a-record"}):
            code, out = self.finish("alpha")
        self.assertEqual(code, 0, out)
        self.assertNotIn(rule_review.QUESTIONS[0], out)
        self.assertIn("a new note", self.on_origin("memory", "fresh.md"))

    def test_a_copy_without_a_commit_of_its_own_is_asked_nothing_and_finishes(self):
        self.start("empty")
        code, out = self.finish("empty")
        self.assertEqual(code, 0, out)
        self.assertNotIn(rule_review.QUESTIONS[0], out)
        self.assertIn("session empty finished and removed", out.splitlines())

    def test_start_says_that_the_finish_asks_first(self):
        code, out = cli("--root", str(self.shared), "start", "beta", "--sessions", str(self.sessions))
        self.assertEqual(code, 0, out)
        self.assertIn("finish beta (it asks first, SMART-RULE-0036; then the same command with --answered)", out)

    def test_the_command_for_a_copy_another_thread_left_carries_answered(self):
        lines = session.waiting(self.shared, self.sessions, hours=0)
        self.assertEqual(len(lines), 1, lines)
        self.assertTrue(lines[0].endswith("session.py finish alpha --keep --answered"), lines[0])
        self.assertIn("its thread cannot be asked", lines[0])

    def test_a_finish_of_no_copy_asks_nothing(self):
        code, out = self.finish("nobody")
        self.assertEqual(code, 1, out)
        self.assertNotIn(rule_review.QUESTIONS[0], out)


if __name__ == "__main__":
    unittest.main()
