"""A control character in a Markdown file fails the validator (PROPOSAL-fix-rules-checked-on-paper, B).

A Windows path written through a layer that reads backslashes as escapes loses them: a backslash
and b become a backspace, which a terminal hides. Every fixture is invented. Run from the brain root:
    python -m unittest discover -s shared/skills/repository-preflight/tests -v
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_preflight import Brain, md  # noqa: E402

BACKSPACE, TAB, ESCAPE = chr(8), chr(9), chr(27)


def controls(errors: list[str]) -> list[str]:
    return [e for e in errors if "control character" in e]


class ControlCharacterTests(unittest.TestCase):
    def setUp(self) -> None:
        self.brain = Brain()

    def tearDown(self) -> None:
        self.brain.close()

    def test_a_backspace_where_a_path_lost_its_backslash_fails_with_file_and_line(self) -> None:
        body = "Line one.\n\nRead C:" + chr(92) + "example" + BACKSPACE + "rain" + chr(92) + "STATE.md first.\n"
        self.brain.write("shared/note-a.md", md("note-a", body))
        found = controls(self.brain.run().errors)
        self.assertEqual(len(found), 1, found)
        self.assertIn("/shared/note-a.md: control character U+0008 on line", found[0])
        self.assertIn("backslash read as an escape", found[0])

    def test_tabs_and_both_line_endings_pass(self) -> None:
        body = "A" + TAB + "tab.\r\nA Windows line.\nA Unix line.\n"
        self.brain.write("shared/note-b.md", md("note-b", body))
        self.assertEqual(controls(self.brain.run().errors), [])

    def test_several_are_one_error_that_counts_them(self) -> None:
        body = "First " + ESCAPE + " here.\n\nAnd " + ESCAPE + " here.\n"
        self.brain.write("memory/note-c.md", md("note-c", body))
        found = controls(self.brain.run().errors)
        self.assertEqual(len(found), 1, found)
        self.assertIn("U+001B", found[0])
        self.assertIn("(2 in the file)", found[0])


if __name__ == "__main__":
    unittest.main()
