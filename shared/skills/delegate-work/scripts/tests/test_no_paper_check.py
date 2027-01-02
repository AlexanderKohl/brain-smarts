"""A card may be built without the paper check when the conductor says why (SMART-RULE-0024).

Run from the repository root:
    python -m unittest discover -s shared/skills/delegate-work/scripts/tests -p "test_no_paper_check.py"

`--no-paper-check REASON` lifts only the paper check: check-card, the frozen card hash, examples
first and the Definition of Done stay. All data is invented.
"""

from __future__ import annotations

import sys
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(Path(__file__).resolve().parent))

from test_cards import CARD_REF, card_text  # noqa: E402
import test_delegation_cards as wiring  # noqa: E402  (a module, so its tests are not collected twice)
import test_next_wave as waves_tests  # noqa: E402
from test_next_wave import slices_sections  # noqa: E402

WHY = "a one-file change the conductor read whole"


class NoPaperCheckTestCase(unittest.TestCase):
    setUp = waves_tests.NextWaveTestCase.setUp
    tearDown = wiring.CardWiringTestCase.tearDown
    cli = wiring.CardWiringTestCase.cli
    new_run = wiring.CardWiringTestCase.new_run
    packet = wiring.CardWiringTestCase.packet
    code_packet = wiring.CardWiringTestCase.code_packet
    run_path = wiring.CardWiringTestCase.run_path
    meta = wiring.CardWiringTestCase.meta
    packets = wiring.CardWiringTestCase.packets
    open_run = waves_tests.NextWaveTestCase.open_run
    next_wave = waves_tests.NextWaveTestCase.next_wave

    def unpapered_card(self, sections: dict | None = None, **fields) -> Path:
        """A card that passed check-card and was never checked on paper."""
        path = self.root / CARD_REF.lstrip("/")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(card_text({"id": Path(CARD_REF).stem, **fields}, sections).encode("utf-8"))
        code, out = self.cli("check-card", "--card", CARD_REF)
        self.assertEqual(code, 0, out)
        return path

    def test_a_build_packet_from_an_unpapered_card_carries_the_reason_the_hash_and_the_definition_of_done(self):
        card = self.unpapered_card()
        self.new_run()
        code, out = self.code_packet("/x.py", "--card", CARD_REF)
        self.assertEqual(code, 1, out)
        self.assertIn("has not passed paper-check (verdict none)", out)
        code, out = self.code_packet("/x.py", "--card", CARD_REF, "--no-paper-check", WHY)
        self.assertEqual(code, 0, out)
        meta = self.meta(self.run_path("W01"))
        self.assertEqual((meta["card"], meta["card_hash"], meta["card_role"], meta["no_paper_check_reason"]),
                         (CARD_REF, self.meta(card)["checked_hash"], "build", WHY))
        text = self.run_path("W01").read_text(encoding="utf-8")
        self.assertIn(f"No paper check of the card: {WHY} (conductor's decision).", text)
        self.assertIn("D1 ", self.run_path("W01", result=True).read_text(encoding="utf-8"))

    def test_a_card_that_passed_the_paper_check_records_no_reason(self):
        card = self.unpapered_card()
        result = self.root / "temp" / "paper.md"
        result.write_text("nothing fails\n", encoding="utf-8")
        code, out = self.cli("paper-check", "--card", CARD_REF, "--model", "another-model", "--verdict", "pass",
                             "--result", "/temp/paper.md")
        self.assertEqual(code, 0, out)
        self.new_run()
        code, out = self.code_packet("/x.py", "--card", CARD_REF, "--no-paper-check", WHY)
        self.assertEqual(code, 0, out)
        self.assertNotIn("no_paper_check_reason", self.meta(self.run_path("W01")))
        self.assertNotIn("No paper check of the card", self.run_path("W01").read_text(encoding="utf-8"))
        self.assertEqual(self.meta(card)["paper_verdict"], "pass")

    def test_a_failed_paper_check_of_the_cards_current_text_is_not_lifted(self):
        self.unpapered_card()
        result = self.root / "temp" / "paper.md"
        result.write_text("the second write loses the first\n", encoding="utf-8")
        code, out = self.cli("paper-check", "--card", CARD_REF, "--model", "another-model", "--verdict", "fail",
                             "--result", "/temp/paper.md")
        self.assertEqual(code, 0, out)
        self.new_run()
        code, out = self.code_packet("/x.py", "--card", CARD_REF, "--no-paper-check", WHY)
        self.assertEqual(code, 1, out)
        self.assertIn("has not passed paper-check (verdict fail)", out)
        self.assertEqual(self.packets(), [])

    def test_a_reason_of_spaces_lifts_nothing(self):
        self.unpapered_card()
        self.new_run()
        code, out = self.code_packet("/x.py", "--card", CARD_REF, "--no-paper-check", "  ")
        self.assertEqual(code, 1, out)
        self.assertIn("has not passed paper-check", out)
        self.assertEqual(self.packets(), [])

    def test_an_unchecked_card_is_still_refused(self):
        path = self.root / CARD_REF.lstrip("/")
        path.parent.mkdir(parents=True)
        path.write_text(card_text(), encoding="utf-8")
        self.new_run()
        code, out = self.code_packet("/x.py", "--card", CARD_REF, "--no-paper-check", WHY)
        self.assertEqual(code, 1, out)
        self.assertIn("has not passed check-card", out)

    def test_an_examples_first_card_still_needs_its_test_writer(self):
        self.unpapered_card(risk_areas=["money"], examples_first="true")
        self.new_run()
        code, out = self.code_packet("/x/a.py", "--card", CARD_REF, "--no-paper-check", WHY)
        self.assertEqual(code, 1, out)
        self.assertIn("is examples-first: a build packet needs --tests-first", out)
        code, out = self.code_packet("/x/tests/test_a.py", "--card", CARD_REF, "--card-role", "test-writer",
                                     "--no-paper-check", WHY)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.meta(self.run_path("W01"))["no_paper_check_reason"], WHY)

    def test_next_wave_passes_the_reason_to_every_slice_packet(self):
        self.unpapered_card(slices_sections())
        self.open_run()
        code, out = self.next_wave()
        self.assertEqual(code, 1, out)
        self.assertEqual(self.packets("RUN-X"), [])
        code, out = self.next_wave("--no-paper-check", WHY)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.packets("RUN-X"), ["W01.md", "W02.md", "W03.md"])
        for n in (1, 2, 3):
            self.assertEqual(self.meta(self.run_path(f"W0{n}", "RUN-X"))["no_paper_check_reason"], WHY)


if __name__ == "__main__":
    unittest.main()
