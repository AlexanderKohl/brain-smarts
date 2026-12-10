"""delegation.sections ignores '## ' lines inside a ``` fenced code block.

Run from the repository root:
    python -m unittest discover -s shared/skills/delegate-work/scripts/tests -v
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))

import delegation  # noqa: E402

FENCE = "```"


class SectionsFenceTests(unittest.TestCase):
    def test_heading_inside_fence_is_not_a_section(self) -> None:
        body = "\n".join(["## Contract", "Quoted:", FENCE, "## Inner", "text", FENCE])
        found = delegation.sections(body)
        self.assertEqual(list(found), ["Contract"])
        self.assertIn("## Inner", found["Contract"])

    def test_heading_after_fence_closes_is_a_section_again(self) -> None:
        body = "\n".join(["## A", FENCE, "## Quoted", FENCE, "## B", "after"])
        found = delegation.sections(body)
        self.assertEqual(found, {"A": f"{FENCE}\n## Quoted\n{FENCE}", "B": "after"})

    def test_unclosed_fence_swallows_the_rest(self) -> None:
        body = "\n".join(["## A", FENCE, "## B", "x", "## C", "y"])
        found = delegation.sections(body)
        self.assertEqual(found, {"A": f"{FENCE}\n## B\nx\n## C\ny"})

    def test_body_without_fences_gives_the_old_result(self) -> None:
        body = "Preamble\n\n## One\n\nfirst line\n  ## not a heading\n\n## Two\n## Three  \nlast\n"
        self.assertEqual(
            delegation.sections(body),
            {"One": "first line\n  ## not a heading", "Two": "", "Three": "last"},
        )

    def test_fence_with_language_tag_counts_as_a_fence(self) -> None:
        body = "\n".join(["## A", "  ```markdown", "## Quoted", "  ```", "## B"])
        found = delegation.sections(body)
        self.assertEqual(found, {"A": "```markdown\n## Quoted\n  ```", "B": ""})


if __name__ == "__main__":
    unittest.main()
