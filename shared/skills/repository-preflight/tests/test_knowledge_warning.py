"""A new `unverified` line in the memory's knowledge is a warning: the whole check passes and says it, and
the commit is made and says it.

Two real runs (SMART-RULE-0022): the whole preflight over test_preflight's fictional brain, and one commit
through the hook Git runs, with test_errors_first's throwaway brain and a stand-in preflight that passes
with this warning among others. What these tests do not prove: which lines count (test_checks_b.py does).
"""
from __future__ import annotations

import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import check_output  # noqa: E402
import checks_b  # noqa: E402
import test_errors_first  # noqa: E402  (modules, not their test classes: a class named here would run twice)
import test_preflight  # noqa: E402
import test_session  # noqa: E402
from test_session import git, write  # noqa: E402

KNOWLEDGE = "/memory/projects/garden/KNOWLEDGE.md"
OURS = f"WARNING: {KNOWLEDGE}: {checks_b.NEW_UNVERIFIED}"
OTHER = "WARNING: /memory/projects/garden: garden:brain/tasks/STATE.md: differs from the generated one"
# Passes, with the knowledge warning between two of another kind.
PASSING_PREFLIGHT = f"""import sys
sys.stdout.reconfigure(encoding="utf-8")
print("PASS: invented brain")
for line in ({OTHER!r}, {OURS!r}, {OTHER!r}):
    print(line)
"""


class ShownAtAPassTest(unittest.TestCase):
    def test_only_the_knowledge_warning_is_picked(self):
        self.assertEqual(check_output.shown_at_a_pass("\n".join(["PASS: example", OTHER, OURS, "ERROR: x"])), [OURS])
        self.assertEqual(check_output.shown_at_a_pass(""), [])

    def test_the_words_looked_for_are_the_words_the_check_writes(self):
        self.assertTrue(all(kind in checks_b.NEW_UNVERIFIED for kind in check_output.SHOWN_AT_A_PASS))
        checks_b.NEW_UNVERIFIED.encode("ascii")   # the hook reads the check through a pipe: no dash to garble


@unittest.skipUnless(test_preflight.HAS_GIT, "git is not installed")
class WholeCheckTest(unittest.TestCase):
    def test_a_new_unverified_line_is_one_warning_and_the_check_still_passes(self):
        brain = test_preflight.Brain()
        self.addCleanup(brain.close)
        start = test_preflight.md("owner-knowledge", "# Knowledge\n\n- Grout is charcoal (verified by the owner 2026-09-20)\n",
                                  type="knowledge")
        brain.write("memory/KNOWLEDGE.md", start)
        brain.write(".gitignore", "memory/\n")
        test_preflight.init_repo(brain.root)
        test_preflight.init_repo(brain.root / "memory")
        before = brain.run()
        brain.write("memory/KNOWLEDGE.md", start + "- Sealer: two coats (as of 2026-09-20; unverified)\n")
        after = brain.run()
        self.assertEqual(after.errors, before.errors)
        self.assertTrue(after.passed, after.errors)
        self.assertEqual([w for w in after.warnings if w not in before.warnings],
                         [f"/memory/KNOWLEDGE.md: {checks_b.NEW_UNVERIFIED}"])


@unittest.skipUnless(test_session.HAS_GIT, "git is not installed")
class CommitTest(unittest.TestCase):
    """One commit in a brain's memory through the hook Git runs."""

    def setUp(self):
        folder = tempfile.TemporaryDirectory(prefix="knowledge-warning-", ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "brain"
        self.memory = self.root / "memory"
        write(self.root / "CONTRACT.md", "# contract\n")
        test_errors_first.seed_skill(self.root)
        write(self.root / test_errors_first.SKILL / "scripts/preflight.py", PASSING_PREFLIGHT)
        write(self.memory / ".githooks/pre-commit", test_errors_first.SKELETON_HOOK.read_text(encoding="utf-8"))
        (self.memory / ".githooks/pre-commit").chmod(0o755)
        write(self.memory / "projects/garden/KNOWLEDGE.md", "- Sealer: two coats (unverified)\n")
        git(self.memory, "init", "-q", "-b", "work")
        git(self.memory, "config", "core.hooksPath", ".githooks")
        git(self.memory, "add", "-A")

    def test_the_commit_is_made_and_the_hook_shows_this_warning_alone(self):
        done = subprocess.run(["git", "-C", str(self.memory), "commit", "-m", "example"], capture_output=True,
                              text=True, encoding="utf-8", env={**os.environ, **test_session.FICTIONAL})
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(git(self.memory, "rev-list", "--count", "HEAD").strip(), "1")
        self.assertIn(f"the commit is not refused. {OURS}", done.stderr)
        self.assertNotIn("STATE.md", done.stderr)


if __name__ == "__main__":
    unittest.main()
