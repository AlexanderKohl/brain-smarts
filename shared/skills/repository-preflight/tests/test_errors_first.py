"""A failing preflight says why: its ERROR lines reach the reader, however many warnings there are.

The hook, the finish and its background report run for real (SMART-RULE-0022): test_session's throwaway
brain, this skill's own scripts seeded into it, the memory skeleton's pre-commit hook switched on, and a
stand-in preflight that fails with one ERROR line and a page of WARNING lines. What these tests do not
prove: that the real preflight fails for the right reasons (test_preflight.py does that).
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import background  # noqa: E402
import check_output  # noqa: E402
import hooks  # noqa: E402
import test_background  # noqa: E402  (modules, not their test classes: a class named here would run twice)
import test_session  # noqa: E402
from test_session import commit_all, git, write  # noqa: E402

SKILL = "shared/skills/repository-preflight"
SKELETON_HOOK = Path(__file__).resolve().parents[3] / "templates" / "memory-skeleton" / ".githooks" / "pre-commit"
ERROR = "ERROR: duplicate id TASK-sam-2026-0008: /memory/tasks/open/ferns.md, /memory/tasks/open/moss.md"
WARNINGS = 120
# Fails while the memory holds BROKEN.md, with one error and more warnings than any cut-off shows.
NOISY_PREFLIGHT = f"""import pathlib, sys
root = pathlib.Path(sys.argv[sys.argv.index("--root") + 1])
broken = (root / "memory" / "BROKEN.md").exists()
print("FAIL: invented brain" if broken else "PASS: invented brain")
if broken:
    print({ERROR!r})
for n in range({WARNINGS}):
    print(f"WARNING: /memory/projects/garden-{{n}}: garden:brain/tasks/STATE.md: differs from the generated one")
sys.exit(1 if broken else 0)
"""


class ErrorsFirstTest(unittest.TestCase):
    def test_errors_are_whole_and_warnings_only_counted(self):
        said = check_output.errors_first("FAIL: example\nERROR: first\n  its second line\nWARNING: a\n  more of a\n"
                                         "ERROR: second\nWARNING: b\n")
        self.assertEqual(said[:4], ["FAIL: example", "ERROR: first", "  its second line", "ERROR: second"])
        self.assertEqual(len(said), 5)
        self.assertIn("2 warnings", said[4])

    def test_a_crash_is_kept_whole(self):
        crash = ["Traceback (most recent call last):", "ValueError: example"]
        self.assertEqual(check_output.errors_first("\n".join(crash)), crash)
        self.assertEqual(check_output.errors_first(""), [])

    def test_one_warning_is_counted_in_the_singular(self):
        self.assertIn("1 warning ", check_output.errors_first("ERROR: x\nWARNING: y")[-1])


def seed_skill(root: Path) -> None:
    """This skill's own scripts in a throwaway brain, with the noisy preflight in place of the real one."""
    for script in SCRIPTS.glob("*.py"):
        write(root / SKILL / "scripts" / script.name, script.read_text(encoding="utf-8"))
    write(root / SKILL / "hooks/events.json", hooks.EVENTS.read_text(encoding="utf-8"))
    write(root / SKILL / "scripts/preflight.py", NOISY_PREFLIGHT)


class SaysWhy(unittest.TestCase):
    def assert_says_why(self, text: str) -> None:
        self.assertIn(ERROR, text)
        self.assertNotIn("WARNING:", text)
        self.assertIn(f"{WARNINGS} warnings", text)


@unittest.skipUnless(test_session.HAS_GIT, "git is not installed")
class HookMessageTests(SaysWhy):
    """One commit in a brain's memory, on a branch of its own, through the hook Git runs."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="hook-message-", ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "brain"
        self.memory = self.root / "memory"
        write(self.root / "CONTRACT.md", "# contract\n")
        seed_skill(self.root)
        write(self.memory / ".githooks/pre-commit", SKELETON_HOOK.read_text(encoding="utf-8"))
        (self.memory / ".githooks/pre-commit").chmod(0o755)
        write(self.memory / "BROKEN.md", "the second task with one number\n")
        git(self.memory, "init", "-q", "-b", "work")
        git(self.memory, "config", "core.hooksPath", ".githooks")
        git(self.memory, "add", "-A")

    def commit(self) -> subprocess.CompletedProcess:
        return subprocess.run(["git", "-C", str(self.memory), "commit", "-m", "example"], capture_output=True,
                              text=True, encoding="utf-8", env={**os.environ, **test_session.FICTIONAL})

    def test_the_hook_names_the_error_not_the_warnings(self):
        refused = self.commit()
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("the repository preflight fails for memory", refused.stderr)
        self.assert_says_why(refused.stderr)

    def test_the_hook_shows_a_preflight_that_crashed(self):
        write(self.root / SKILL / "scripts/preflight.py", "raise RuntimeError('invented crash')\n")
        refused = self.commit()
        self.assertNotEqual(refused.returncode, 0)
        self.assertIn("invented crash", refused.stderr)


@unittest.skipUnless(test_session.HAS_GIT, "git is not installed")
class FinishMessageTests(SaysWhy):
    """A finish that the check stops, in a copy of test_session's throwaway brain."""

    start = test_session.SessionTests.start
    tearDown = test_session.SessionTests.tearDown
    background_finish = test_background.BackgroundFinishTests.background_finish

    def setUp(self):
        test_session.SessionTests.setUp(self)
        seed_skill(self.shared)
        write(self.shared / ".gitignore", "library/\nmemory/\n__pycache__/\ntemp/\n.claude/\n")
        write(self.shared / "memory/.githooks/pre-commit", SKELETON_HOOK.read_text(encoding="utf-8"))
        (self.shared / "memory/.githooks/pre-commit").chmod(0o755)
        for repo in (self.shared, self.shared / "memory"):
            commit_all(repo, "the real hooks")
            git(repo, "push", "-q", "origin", "main")
        self.copy = self.start("alpha")
        # The record that fails the check is there already, as one that came in with another merge.
        write(self.copy / "memory/BROKEN.md", "the second task with one number\n")
        write(self.copy / "memory/boards/index.html", "this copy's page\n")
        git(self.copy / "memory", "add", "-A")
        git(self.copy / "memory", "-c", "core.hooksPath=none", "commit", "-q", "-m", "arrives")

    def test_a_merge_commit_the_hook_refuses_names_the_error_in_the_finish_and_in_its_report(self):
        # main rebuilt the same generated page, so the finish must commit the merge itself.
        write(self.shared / "memory/boards/index.html", "main's page\n")
        git(self.shared / "memory", "-c", "core.hooksPath=none", "commit", "-q", "-a", "-m", "main rebuilds")
        git(self.shared / "memory", "push", "-q", "origin", "main")
        code, out = self.background_finish("alpha")
        self.assertEqual(code, 0, out)
        record = test_background.wait_for_end(self.shared, "finish", "alpha")
        finish_said = Path(record["log"]).read_text(encoding="utf-8")
        self.assertIn("memory: could not commit the merge", finish_said)
        self.assert_says_why(finish_said)
        self.assert_says_why(background.report(self.shared))

    def test_a_finish_whose_own_check_fails_names_the_error(self):
        code, out = test_session.cli("--root", str(self.shared), "finish", "alpha", "--sessions", str(self.sessions),
                                     "--foreground", "--answered")
        self.assertEqual(code, 1, out)
        self.assertIn("nothing was pushed", out)
        self.assert_says_why(out)


class ReportTailTest(unittest.TestCase):
    def test_an_error_above_the_last_lines_is_still_reported(self):
        lines = [f"  {ERROR}"] + [f"shared checkout line {n}" for n in range(background.TAIL_LINES)]
        with mock.patch.object(Path, "read_text", return_value="\n".join(lines)):
            self.assertEqual(background.tail("example.log"), lines)


if __name__ == "__main__":
    unittest.main()
