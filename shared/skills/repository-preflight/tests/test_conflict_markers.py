"""An unresolved Git conflict marker fails the validator in every brain repository.

Every fixture is invented. Run from the brain root:
    python -m unittest discover -s shared/skills/repository-preflight/tests -v
"""
from __future__ import annotations

import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from preflight_base import message_layer  # noqa: E402
from test_preflight import Brain, git, md  # noqa: E402

OPEN, MIDDLE, CLOSE = "<" * 7, "=" * 7, ">" * 7       # never written out: this file is checked too
CONFLICT = f"{OPEN} HEAD\nOne side.\n{MIDDLE}\nThe other.\n{CLOSE} origin/main\n"


class ConflictMarkerTests(unittest.TestCase):
    def setUp(self) -> None:
        self.brain = Brain()
        self.addCleanup(self.brain.close)
        (self.brain.root / "library").mkdir()
        (self.brain.root / ".gitignore").write_text("/memory/\n/library/\n/temp/\n", encoding="utf-8")
        for repo in (self.brain.root, self.brain.root / "memory", self.brain.root / "library"):
            git(repo, "init", "-q", "-b", "main")
            git(repo, "config", "user.email", "agent@example.com")
            git(repo, "config", "user.name", "Example Agent")

    def markers(self) -> list[str]:
        return [e for e in self.brain.run().errors if "conflict marker" in e]

    def test_markers_fail_in_each_repository_whatever_the_file_type(self) -> None:
        self.brain.write("shared/tool.py", "x = 1\n" + CONFLICT)
        self.brain.write("library/skills/example/data.json", CONFLICT)
        self.brain.write("memory/note.md", md("note", CONFLICT))
        found = self.markers()
        self.assertEqual([message_layer(e) for e in found], ["mechanics", "library", "memory"], found)
        self.assertIn("/shared/tool.py: unresolved Git conflict marker on line 2 (2 in the file)", found[0])

    def test_a_conflicted_merge_marked_resolved_with_add_fails(self) -> None:
        memory = self.brain.root / "memory"
        note = lambda text: self.brain.write("memory/note.md", md("note", text))  # noqa: E731
        note("Start.\n")
        git(memory, "add", ".")
        git(memory, "commit", "-q", "-m", "start")
        git(memory, "checkout", "-q", "-b", "side")
        note("Side.\n")
        git(memory, "commit", "-q", "-am", "side")
        git(memory, "checkout", "-q", "main")
        note("Main.\n")
        git(memory, "commit", "-q", "-am", "main")
        merged = subprocess.run(["git", "-C", str(memory), "merge", "side"], capture_output=True)
        self.assertNotEqual(merged.returncode, 0)
        git(memory, "add", "note.md")
        self.assertEqual(len(self.markers()), 1)

    def test_what_only_looks_like_a_marker_passes(self) -> None:
        body = f"A heading\n{MIDDLE}\n\n> {OPEN} quoted\n\n{OPEN}< longer\n\ntext {CLOSE} text\n"
        self.brain.write("shared/note.md", md("note", body))
        self.assertEqual(self.markers(), [])

    def test_raw_evidence_and_scratch_are_not_checked(self) -> None:
        self.brain.write("memory/raw/2026/01/example/mail.txt", CONFLICT)
        self.brain.write("temp/scratch.txt", CONFLICT)
        self.assertEqual(self.markers(), [])


if __name__ == "__main__":
    unittest.main()
