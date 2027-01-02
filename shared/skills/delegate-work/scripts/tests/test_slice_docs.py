"""Checks the texts that teach the Slices form: SKILL.md, the reference, the card template, the design worker (E28).

Run from the repository root:
    python -m unittest discover -s shared/skills/delegate-work/scripts/tests -p "test_slice_docs.py"
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[2]
ROOT = SKILL.parents[2]

SKILL_MD = SKILL / "SKILL.md"
REFERENCE = SKILL / "references" / "slices.md"
TEMPLATE = SKILL / "templates" / "card.template.md"
DESIGN_WORKER = ROOT / ".claude" / "agents" / "design-worker.md"

# 7,911 words by wc -w on 10 December 2026, plus 300; plus 124 on 2 January 2027 for a single worker without a
# packet and a card built without the paper check, which leaves the 20 words of room there were before.
SKILL_WORD_LIMIT = 8343
SLICE_KEYS = (
    "objective",
    "writes",
    "tests",
    "test_command",
    "waits",
    "provides",
    "uses",
    "rung",
    "reads",
    "tool_calls",
)
PROJECT_HEADING = "## A card about a project repository"
PLAN_SENTENCE = "five to eight workers are granted only to a card whose slices all have `waits: none`"


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


class SliceDocsTestCase(unittest.TestCase):
    def test_skill_words_and_names(self) -> None:
        text = read(SKILL_MD)
        self.assertLessEqual(len(text.split()), SKILL_WORD_LIMIT)
        for name in ("next-wave", "references/slices.md", "slices.py", "waves.py", "run_metrics.py"):
            self.assertIn(name, text, name)

        self.assertTrue(REFERENCE.is_file(), REFERENCE)
        reference = read(REFERENCE)
        for key in SLICE_KEYS:
            self.assertIn(f"`{key}`", reference, key)
        self.assertIn(PLAN_SENTENCE, " ".join(reference.split()).lower())

        template = read(TEMPLATE)
        for phrase in ("### S<n> <title>", "- changes /path", "eight when none does"):
            self.assertIn(phrase, template, phrase)

        worker = read(DESIGN_WORKER)
        for phrase in ("by write path", "at most four slices when any slice waits"):
            self.assertIn(phrase, worker, phrase)

        # E15: the texts of a card about a project repository.
        self.assertIn("project_root", text)
        self.assertIn("project_root: null", template)
        self.assertIn("project_root", worker)
        for name in ("project_root", "K31", "K32", "N11", "P08", "widget-shop", "PowerShell 7", "cmd.exe"):
            self.assertIn(name, reference, name)
        self.assert_no_real_folder(reference)

    def assert_no_real_folder(self, reference: str) -> None:
        """The project section names only invented folders: no user folder of a real Windows or Linux computer."""
        self.assertIn(PROJECT_HEADING, reference)
        section = reference.split(PROJECT_HEADING, 1)[1]
        section = re.split(r"(?m)^## ", section, maxsplit=1)[0]
        self.assertNotIn("C:/Users/", section)
        self.assertNotIn("C:" + "\\Users\\", section)  # split so this file holds no such path itself
        for match in re.finditer("/ho" + "me/", section):
            self.assertTrue(
                section.startswith("/ho" + "me/someone/", match.start()),
                section[match.start() : match.start() + 40],
            )


if __name__ == "__main__":
    unittest.main()
