"""What the finish asks the agent about the rules and the model (rule_review.py, SMART-RULE-0036).

Every repository here is invented, in a temporary folder. Run from the brain root:
    python -m unittest discover -s shared/skills/repository-preflight/tests -p "test_rule_review.py"
"""

from __future__ import annotations

import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import rule_review  # noqa: E402

HAS_GIT = shutil.which("git") is not None
FICTIONAL = {"GIT_AUTHOR_NAME": "Example Tester", "GIT_AUTHOR_EMAIL": "tester@example.com",
             "GIT_COMMITTER_NAME": "Example Tester", "GIT_COMMITTER_EMAIL": "tester@example.com"}
OLD = "Example Model 1.0 <noreply@example.com>"
NEW = "Example Model 2.0 <noreply@example.com>"


def git(repo: Path, *args: str) -> str:
    done = subprocess.run(["git", "-c", "commit.gpgsign=false", "-C", str(repo), *args],
                          capture_output=True, text=True, check=True)
    return done.stdout.strip()


@unittest.skipUnless(HAS_GIT, "git is not installed")
class RuleReviewTests(unittest.TestCase):
    def setUp(self):
        self.env = mock.patch.dict(os.environ, FICTIONAL)
        self.env.start()
        os.environ.pop(rule_review.JOB_ENV, None)
        self.copy = Path(tempfile.mkdtemp(prefix="rule-review-"))
        (self.copy / "memory").mkdir()
        git(self.copy, "init", "-q", "-b", "main")
        self.commit("start", OLD)
        git(self.copy, "branch", "base")

    def tearDown(self):
        self.env.stop()
        shutil.rmtree(self.copy, ignore_errors=True)

    def commit(self, subject: str, co_author: str | None) -> None:
        (self.copy / "notes.md").write_text(subject + "\n", encoding="utf-8")
        git(self.copy, "add", "-A")
        message = subject + (f"\n\nTool: test\nCo-Authored-By: {co_author}\n" if co_author else "\n")
        git(self.copy, "commit", "-q", "-m", message)

    def models(self, **lists) -> None:
        path = self.copy / rule_review.MODELS
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(lists), encoding="utf-8")

    def lines(self) -> list[str]:
        return rule_review.lines(self.copy, [(self.copy, "base")])

    def model_lines(self) -> list[str]:
        return [line for line in self.lines() if line.startswith("model not yet rule-tested")]

    def test_the_three_questions_are_printed_for_a_session_that_wrote(self):
        self.commit("first", None)
        found = self.lines()
        self.assertEqual(found[:len(rule_review.QUESTIONS)], list(rule_review.QUESTIONS))
        self.assertEqual(self.model_lines(), [])           # a commit without a trailer names no model
        self.assertEqual(found[-1], rule_review.THEN)      # the last line says how to go on
        self.assertIn("--answered", found[-1])
        self.assertIn("--foreground", found[-1])           # and how to wait, which SMART-RULE-0009 asks for at a release
        self.assertIn("One such line per reply in all, a model line included", "\n".join(found))

    def test_a_copy_without_a_commit_of_its_own_is_asked_nothing(self):
        self.assertEqual(self.lines(), [])                 # only a session that wrote is asked
        self.assertEqual(rule_review.ask(self.copy, [(self.copy, "base")]), 0)

    def test_the_lines_say_what_a_hard_limit_and_the_rule_test_are(self):
        self.commit("first", None)
        said = "\n".join(self.lines())
        self.assertIn("never suggest dropping a hard limit before the rule test has a result for it", said)
        self.assertIn("A hard limit is a rule whose breach a script refuses, or a rule that says \"never\" about "
                      "credentials, money, personal data, a write to an outside system or a deletion", said)
        self.assertIn("The rule test is the owner's evaluation harness", said)
        self.assertIn("/" + rule_review.MODELS, said)

    def test_ask_prints_the_lines_and_returns_the_exit_code_of_a_finish_that_asked(self):
        self.commit("first", NEW)
        out = io.StringIO()
        with redirect_stdout(out):
            self.assertEqual(rule_review.ask(self.copy, [(self.copy, "base")]), rule_review.STOP)
        self.assertEqual(out.getvalue().splitlines(), self.lines())

    def test_a_model_the_rule_test_has_not_run_on_is_named_once_with_what_to_do(self):
        self.models(tested=[{"model": "Example Model 1.0", "date": "2026-11-07"}])
        self.commit("first", NEW)
        self.commit("second", NEW)
        found = self.model_lines()
        self.assertEqual(len(found), 1)
        self.assertIn("Example Model 2.0 made this session's commits", found[0])
        self.assertNotIn("noreply@example.com", found[0])
        self.assertIn("Write it under `offered` in that file and commit that in this copy now", found[0])
        self.assertIn("say that the rule test must be brought up to date before it can run on it", found[0])

    def test_a_tested_model_is_not_named_whatever_the_spelling(self):
        self.models(tested=[{"model": "example  model 2.0 (long context)", "date": "2027-01-02"}])
        self.commit("first", NEW)
        self.assertEqual(self.model_lines(), [])

    def test_a_declined_offer_is_not_made_again(self):
        self.models(tested=[], declined=[{"model": "Example Model 2.0", "date": "2027-01-02"}])
        self.commit("first", NEW)
        self.assertEqual(self.model_lines(), [])

    def test_an_offer_already_made_is_not_made_again(self):
        self.models(offered=[{"model": "Example Model 2.0", "date": "2027-01-02"}])
        self.commit("first", NEW)
        self.assertEqual(self.model_lines(), [])

    def test_an_offer_another_thread_has_pushed_counts_though_this_copy_lacks_it(self):
        self.models(offered=[{"model": "Example Model 2.0", "date": "2027-01-02"}])
        self.commit("the list as another thread pushed it", OLD)
        git(self.copy, "branch", "-f", "base")             # the base branch holds the entry
        self.models(tested=[])                             # this copy's own file does not
        self.commit("first", NEW)
        self.assertEqual(self.model_lines(), [])

    def test_a_co_author_that_is_not_a_model_is_ignored(self):
        self.models(ignore=["Example Colleague"])
        self.commit("first", "Example Colleague <colleague@example.com>")
        self.assertEqual(self.model_lines(), [])

    def test_a_run_is_offered_only_when_the_rule_test_is_ready(self):
        self.models(ready=True, tested=[])
        self.commit("first", NEW)
        found = self.model_lines()
        self.assertIn("tell the owner and offer to run the rule test on it", found[0])
        self.assertNotIn("brought up to date", found[0])

    def test_only_this_sessions_commits_count(self):
        self.models(tested=[{"model": "Example Model 2.0"}])
        self.commit("first", NEW)                          # the base's commit names the untested 1.0
        self.assertEqual(self.model_lines(), [])

    def test_a_missing_list_counts_as_empty_and_the_line_says_so(self):
        self.commit("first", NEW)
        found = self.model_lines()
        self.assertEqual(len(found), 1)
        self.assertIn("(the list does not exist yet)", found[0])

    def test_an_unreadable_list_counts_as_empty_and_the_line_says_so(self):
        path = self.copy / rule_review.MODELS
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("{not json", encoding="utf-8")
        self.commit("first", NEW)
        self.assertIn("(the list could not be read)", self.model_lines()[0])

    def test_a_commit_without_a_trailer_names_no_model(self):
        self.commit("first", None)
        self.assertEqual(self.model_lines(), [])

    def test_a_brain_without_a_memory_is_asked_nothing(self):
        self.commit("work", NEW)
        self.assertTrue(self.lines())
        (self.copy / "memory").rmdir()
        self.assertEqual(self.lines(), [])

    def test_the_copys_own_ready_setting_wins_over_the_base_branchs(self):
        self.models(ready=True)
        self.commit("the list says the rule test can run", OLD)
        git(self.copy, "branch", "-f", "base")
        self.models(ready=False)
        self.commit("work", NEW)
        [line] = self.model_lines()
        self.assertIn("must be brought up to date", line)
        self.assertNotIn("offer to run the rule test", line)

    def test_nothing_is_printed_inside_a_background_job_or_without_a_copy(self):
        self.commit("first", NEW)
        self.assertEqual(rule_review.lines(self.copy, []), [])
        with mock.patch.dict(os.environ, {rule_review.JOB_ENV: "record.json"}):
            self.assertEqual(self.lines(), [])


if __name__ == "__main__":
    unittest.main()
