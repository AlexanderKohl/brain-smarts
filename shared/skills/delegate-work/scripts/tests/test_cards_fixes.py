"""Tests for the five findings of the review of the card pipeline (grok-card-pipeline-r1).

Run from the repository root:
    python -m unittest discover -s shared/skills/delegate-work/scripts/tests -p "test_cards_fixes.py"

The helpers of test_delegation_cards.py are borrowed by composition, so that module's tests are
not collected twice. All data is invented.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import delegation  # noqa: E402
import test_delegation_cards as wiring  # noqa: E402  (a module, so its tests are not collected here)

RUN = wiring.RUN
CARD_REF = wiring.CARD_REF
REASON = 'because the "small" model failed'
WINDOWS_PATH = "C:\\src\\a.py"


class ReviewFixesTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.w = wiring.CardWiringTestCase("test_delegation_py_stays_at_or_under_800_lines_and_packet_text_is_used")
        self.w.setUp()
        self.addCleanup(self.w.doCleanups)
        self.addCleanup(self.w.tearDown)
        self.root = self.w.root

    def display(self, path: Path) -> str:
        return delegation.root_path(path, self.root)

    # ------------------------------------------------------------ finding 1: quote and unquote round trip

    def test_quotes_and_backslashes_survive_answer_and_check_card(self) -> None:
        w = self.w
        w.new_run()
        code, out = w.cli("new-packet", "--context-tokens", "1000", "--run", RUN, "--title", "Ask",
                          "--objective", "Ask.", "--model-reason", REASON)
        self.assertEqual(code, 0, out)
        self.assertEqual(w.meta(w.run_path("W01"))["model_reason"], REASON)
        result = w.question_result("W01", host=WINDOWS_PATH)
        self.assertEqual(w.meta(result)["host"], WINDOWS_PATH)
        code, out = w.answer("1=yes")
        self.assertEqual(code, 0, out)
        self.assertEqual(w.meta(w.run_path("W01"))["model_reason"], REASON)
        self.assertEqual(w.meta(result)["host"], WINDOWS_PATH)
        title = 'Fix the "quoted" path C:\\src\\b.py'
        card = self.root / CARD_REF.lstrip("/")
        card.parent.mkdir(parents=True, exist_ok=True)
        card.write_text(wiring.card_text({"title": title}), encoding="utf-8")
        for _ in range(2):
            code, out = w.cli("check-card", "--card", CARD_REF)
            self.assertEqual(code, 0, out)
            self.assertEqual(w.meta(card)["title"], title)

    # ------------------------------------------------------------ finding 2: R27 before any write

    def test_missing_definition_of_done_template_writes_no_packet(self) -> None:
        w = self.w
        w.checked_card()
        w.new_run()
        (self.root / "shared/skills/delegate-work/templates/definition-of-done.md").unlink()
        code, out = w.code_packet("/x.py", "--card", CARD_REF)
        self.assertEqual((code, out.strip()),
                         (1, "error: templates/definition-of-done.md is missing; the skill is incomplete"))
        self.assertEqual(w.packets(), [])
        self.assertFalse(w.run_path("W01", result=True).exists())

    # ------------------------------------------------------------ finding 3: unreadable files are worded

    def test_answer_on_an_unreadable_result_is_a_worded_error(self) -> None:
        w = self.w
        w.new_run()
        w.packet()
        result = w.question_result("W01")
        result.write_bytes(result.read_bytes() + b"\xff\xfe")
        code, out = w.answer("1=yes")
        self.assertEqual(code, 1)
        self.assertTrue(out.startswith(f"error: cannot read {self.display(result)}: 'utf-8' codec can't decode"), out)

    def test_tests_first_with_an_unreadable_packet_or_result_is_a_worded_error(self) -> None:
        w = self.w
        w.examples_first_card()
        w.new_run()
        code, out = w.code_packet("/x/tests/test_a.py", "--card", CARD_REF, "--card-role", "test-writer")
        self.assertEqual(code, 0, out)
        for path in (w.run_path("W01"), w.run_path("W01", result=True)):
            saved = path.read_bytes()
            path.write_bytes(saved + b"\xff\xfe")
            # A worktree build packet: the overlap check of a paths packet would read W01.md first.
            code, out = w.packet("--writes", "worktree", "--check-level", "ordinary", "--test-command", "t",
                                 "--card", CARD_REF, "--tests-first", f"{RUN}/W01")
            self.assertEqual(code, 1)
            self.assertTrue(out.startswith(f"error: cannot read {self.display(path)}: "), out)
            path.write_bytes(saved)
        self.assertEqual(w.packets(), ["W01.md"])

    def test_validate_result_reports_an_unreadable_card_or_tests_first_result(self) -> None:
        w = self.w
        w.examples_first_card()
        w.new_run()
        w.pair_tests_first()
        (self.root / "x/a.py").write_text("x\n", encoding="utf-8")
        w.fill_result("W02", changed_paths=["/x/a.py"], validation=["ran"])
        locked = {Path(CARD_REF).name, "W01.result.md"}
        real = Path.read_bytes

        def read_bytes(path: Path) -> bytes:
            if path.name in locked:
                raise OSError("locked by another program")
            return real(path)

        with mock.patch.object(Path, "read_bytes", read_bytes):
            code, out = w.validate("--packet", "W02")
        self.assertEqual(code, 1, out)
        display = f"ERROR /temp/delegation/runs/{RUN}/W02.result.md: "
        self.assertIn(display + f"{CARD_REF} cannot be read: locked by another program", out)
        self.assertIn(display + f"/temp/delegation/runs/{RUN}/W01.result.md cannot be read: locked by another program",
                      out)

    # ------------------------------------------------------------ finding 4: new-card cleans up a failed write

    def test_a_failed_new_card_write_leaves_no_file_and_a_retry_succeeds(self) -> None:
        w = self.w
        w.new_run()
        real_open = Path.open

        class Broken:
            def __init__(self, handle) -> None:
                self.handle = handle

            def __enter__(self):
                return self

            def __exit__(self, *exc) -> None:
                self.handle.close()

            def write(self, data: bytes) -> int:
                raise OSError("disk full")

        def fake_open(path: Path, mode: str = "r", *args, **kwargs):
            handle = real_open(path, mode, *args, **kwargs)
            return Broken(handle) if mode == "xb" else handle

        ref = "/temp/delegation/cards/CARD-20260915-080000-cards.md"
        with mock.patch.object(Path, "open", fake_open):
            code, out = w.cli("new-card", "--title", "Cards", "--run", RUN)
        self.assertEqual((code, out.strip()), (1, f"error: cannot write {ref}: disk full"))
        self.assertFalse((self.root / ref.lstrip("/")).exists())
        code, out = w.cli("new-card", "--title", "Cards", "--run", RUN)
        self.assertEqual((code, out.strip()), (0, ref))

    # ------------------------------------------------------------ round 2: new-card front matter and reads

    def test_new_card_title_with_backslashes_and_quotes_reads_back_as_typed(self) -> None:
        w = self.w
        w.new_run()
        title = "a" + "\\" * 2 + "b say " + "\\" + '"hi' + "\\" + '" C:' + "\\" + "src"  # a\\b say \"hi\" C:\src
        code, out = w.cli("new-card", "--title", title, "--run", RUN)
        self.assertEqual(code, 0, out)
        card = self.root / out.strip().lstrip("/")
        fields, body = wiring.cards.split_front_matter(card.read_text(encoding="utf-8"))
        self.assertEqual((fields["title"], fields["created"], fields["updated"]), (title, wiring.NOW, wiring.NOW))
        self.assertIn(f"\n# {title}\n", body)
        card.write_text(wiring.card_text(fields), encoding="utf-8")  # the design worker fills every section
        code, out = w.cli("check-card", "--card", self.display(card))
        self.assertEqual(code, 0, out)
        self.assertEqual(w.meta(card)["title"], title)

    def test_new_card_with_an_unreadable_run_or_template_is_a_worded_error(self) -> None:
        w = self.w
        w.new_run()
        template = self.root / "shared/skills/delegate-work/templates/card.template.md"
        run_md = self.root / f"temp/delegation/runs/{RUN}/RUN.md"
        for path in (run_md, template):
            saved = path.read_bytes()
            path.write_bytes(saved + b"\xff\xfe")
            code, out = w.cli("new-card", "--title", "Cards", "--run", RUN)
            self.assertEqual(code, 1)
            self.assertTrue(out.startswith(f"error: cannot read {self.display(path)}: 'utf-8' codec"), out)
            path.write_bytes(saved)
        self.assertFalse((self.root / "temp/delegation/cards").exists())


class ProposedAnswerPlacementTestCase(unittest.TestCase):
    """A proposed answer counts anywhere in its own question's text, never in another question's."""

    MISSING = "question {} has no 'Proposed answer:' line"

    def errors(self, text: str) -> list[str]:
        return wiring.cards.validate_questions(text)

    def test_inline_in_the_numbered_line_is_accepted(self) -> None:
        self.assertEqual(self.errors("1. Does E7 apply to folders too? Proposed answer: yes, a folder overlaps"), [])

    def test_inline_in_the_paragraph_is_accepted(self) -> None:
        text = "1. Does E7 apply to folders too?\n   The card is silent. Proposed answer: yes, it overlaps"
        self.assertEqual(self.errors(text), [])

    def test_own_line_is_accepted_as_before(self) -> None:
        self.assertEqual(self.errors("1. Files too?\nProposed answer: yes"), [])
        self.assertEqual(self.errors("1. Files too?\n- **Proposed answer:** yes"), [])

    def test_missing_is_refused(self) -> None:
        self.assertEqual(self.errors("1. Files too?\n   I would say yes."), [self.MISSING.format(1)])

    def test_empty_is_refused(self) -> None:
        for text in ("1. Files too?\nProposed answer:", "1. Files too? Proposed answer:   \n",
                     "1. Files too?\n**Proposed answer:**"):
            self.assertEqual(self.errors(text), [self.MISSING.format(1)], text)

    def test_an_answer_under_question_2_does_not_satisfy_question_1(self) -> None:
        for second in ("2. Folders too?\nProposed answer: yes", "2. Folders too? Proposed answer: yes"):
            text = "1. Files too?\n   No answer here.\n" + second
            self.assertEqual(self.errors(text), [self.MISSING.format(1)], text)

    def test_inline_answer_is_accepted_by_validate_result_and_answer(self) -> None:
        w = wiring.CardWiringTestCase("test_delegation_py_stays_at_or_under_800_lines_and_packet_text_is_used")
        w.setUp()
        self.addCleanup(w.doCleanups)
        self.addCleanup(w.tearDown)
        w.new_run()
        w.packet()
        w.question_result("W01", "1. Files too? Proposed answer: yes")
        code, out = w.validate("--packet", "W01")
        self.assertEqual(code, 0, out)
        code, out = w.answer("1=yes")
        self.assertEqual(code, 0, out)


if __name__ == "__main__":
    unittest.main()
