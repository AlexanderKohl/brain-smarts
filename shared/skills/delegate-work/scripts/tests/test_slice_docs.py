"""Checks the texts that teach the Slices form: SKILL.md, the reference, the card template, the design worker (E28).

Run from the repository root:
    python -m unittest discover -s shared/skills/delegate-work/scripts/tests -p "test_slice_docs.py"
"""

from __future__ import annotations

import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[2]
ROOT = SKILL.parents[2]

SKILL_MD = SKILL / "SKILL.md"
REFERENCE = SKILL / "references" / "slices.md"
TEMPLATE = SKILL / "templates" / "card.template.md"
DESIGN_WORKER = ROOT / ".claude" / "agents" / "design-worker.md"

SKILL_WORD_LIMIT = 8211  # 7,911 words by wc -w on 10 December 2026, plus 300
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


if __name__ == "__main__":
    unittest.main()
