"""Behavioural tests for card slice S3: new-packet's slice fields (C6), new-run --plan with a card (C7)
and the run metrics close-run records and summarise prints (C8). Tests T26 to T32 of the card.

Run from the repository root:
    python -m unittest discover -s shared/skills/delegate-work/scripts/tests -p "test_run_metrics.py"

`slices` is always a stub in sys.modules (C10): these tests never import the real slices.py. All data
is invented.
"""

from __future__ import annotations

import os
import shutil
import sys
import tempfile
import types
import unittest
from datetime import datetime
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1]
SKILL = SCRIPTS.parent
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import cards  # noqa: E402
import delegation  # noqa: E402
import run_metrics  # noqa: E402
from test_delegation import roomy_machine, run_cli  # noqa: E402

NOW = "2026-12-10T10:00:00+10:00"
CARD_REF = "/temp/delegation/cards/CARD-20261210-100000-widgets.md"
CARD_ID = "CARD-20261210-100000-widgets"
PLAN_REF = "/temp/plans/fictional-plan.md"
CARD_BODY = "\n# Widgets\n\n## Slices\n\nFour slices of an invented widget store.\n"
MEASURE = "elapsed from packet creation to result file; waiting on dispatch and on questions included"
P06 = (f"error: --plan names card {CARD_ID}, whose slices wait for one another; SMART-RULE-0024 grants more "
       "than four workers only to slices that need no other's result: --max-workers 4 at most, or cut the card")


def stub_slices(shape: dict, calls: list) -> types.ModuleType:
    module = types.ModuleType("slices")

    def plan_shape(fields: dict, body: str) -> dict:
        calls.append(fields.get("id"))
        return shape

    module.plan_shape = plan_shape
    return module


def at(clock: str) -> str:
    return f"2026-12-10T{clock}:00+10:00"


class SliceThreeTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="brain-run-metrics-"))
        roomy_machine(self)
        (self.root / "CONTRACT.md").write_text("---\nid: x\n---\n# contract\n", encoding="utf-8")
        (self.root / "RULES.md").write_text("---\nid: r\n---\n# rules\n", encoding="utf-8")
        templates = self.root / "shared" / "skills" / "delegate-work" / "templates"
        templates.mkdir(parents=True)
        for name in ("run.template.md", "packet.template.md", "result.template.md", "card.template.md",
                     "definition-of-done.md"):
            shutil.copy(SKILL / "templates" / name, templates / name)
        plan = self.root / PLAN_REF.lstrip("/")
        plan.parent.mkdir(parents=True)
        plan.write_text("---\nid: fictional-plan\n---\n# A fictional build plan\n", encoding="utf-8")
        self.calls: list = []

    def tearDown(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)

    # ------------------------------------------------------------ helpers

    def cli(self, *argv: str, now: str = NOW) -> tuple[int, str]:
        return run_cli("--root", str(self.root), "--now", now, *argv)

    def write_card(self, checked: bool = True, edited: bool = False) -> Path:
        """A development card with a valid checked_hash and a passing paper check, written directly."""
        path = self.root / CARD_REF.lstrip("/")
        path.parent.mkdir(parents=True, exist_ok=True)
        meta = {"id": CARD_ID, "title": "Widgets", "type": "development_card", "schema_version": "0.2",
                "contract": "/CONTRACT.md", "status": "paper-checked", "design_model": "claude-fable-5-1",
                "check_level": "ordinary", "risk_areas": [], "examples_first": "false", "checked_hash": None,
                "paper_verdict": None, "paper_hash": None, "created": NOW, "updated": NOW}
        path.write_text(cards.render_front_matter(meta) + CARD_BODY, encoding="utf-8")
        fields, body, _ = cards.load_card(self.root, CARD_REF)
        digest = cards.spec_hash(fields, body)
        if checked:
            meta.update(checked_hash=digest, paper_verdict="pass", paper_hash=digest)
        path.write_text(cards.render_front_matter(meta) + CARD_BODY + ("\nEdited later.\n" if edited else ""),
                        encoding="utf-8")
        return path

    def new_run(self, run_id: str, *extra: str) -> tuple[int, str]:
        return self.cli("new-run", "--context-tokens", "1000", "--title", "Widgets", "--why-parallel",
                        "disjoint slices of one card", "--run-id", run_id, *extra)

    def run_folder(self, run_id: str) -> Path:
        return self.root / "temp/delegation/runs" / run_id

    def packets(self, run_id: str) -> list[str]:
        return sorted(p.name for p in self.run_folder(run_id).glob("W??.md"))

    def packet(self, run_id: str, *extra: str, now: str = NOW) -> tuple[int, str]:
        return self.cli("new-packet", "--context-tokens", "1000", "--run", run_id, "--title", "S2 Widget store",
                        "--objective", "Build the widget store.", "--model-reason", "fixture", *extra, now=now)

    def card_packet(self, run_id: str, path: str, *extra: str, now: str = NOW) -> tuple[int, str]:
        return self.packet(run_id, "--writes", "paths", "--path", path, "--check-level", "ordinary",
                           "--test-command", "T", "--card", CARD_REF, *extra, now=now)

    def report(self, run_id: str, short: str, clock: str | None, status: str = "completed") -> None:
        """Set the result's status and give its file the modification time `clock` (HH:MM)."""
        path = self.run_folder(run_id) / f"{short}.result.md"
        meta, body = delegation.load(path)
        meta["status"] = status
        delegation.write(path, meta, body)
        if clock:
            stamp = datetime.fromisoformat(at(clock)).timestamp()
            os.utime(path, (stamp, stamp))

    def close(self, run_id: str) -> tuple[int, str]:
        return self.cli("close-run", "--run", run_id, "--status", "synthesised", "--host", "H", "--parallel", "yes",
                        "--context-tokens", "1000")

    def run_meta(self, run_id: str) -> dict:
        return delegation.load(self.run_folder(run_id) / "RUN.md")[0]

    # ------------------------------------------------------------ C7: new-run --plan with a card

    def test_new_run_plan_with_stubbed_plan_shape(self) -> None:  # T26, E35
        self.write_card()
        shapes = [({"findings": ["Slices has no slice: ..."], "slices": 0, "single_wave": False},
                   f"error: --plan names card {CARD_ID}, whose Slices fail check-card: Slices has no slice: ..."),
                  ({"findings": [], "slices": 4, "single_wave": False}, P06)]
        for shape, message in shapes:
            with mock.patch.dict(sys.modules, {"slices": stub_slices(shape, self.calls)}):
                code, out = self.new_run("RUN-PLAN", "--plan", CARD_REF, "--max-workers", "8")
            self.assertEqual((code, out), (1, message))
            self.assertFalse(self.run_folder("RUN-PLAN").exists())
        with mock.patch.dict(sys.modules, {"slices": stub_slices({"findings": [], "slices": 6, "single_wave": True},
                                                                 self.calls)}):
            code, out = self.new_run("RUN-PLAN", "--plan", CARD_REF, "--max-workers", "8")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.run_meta("RUN-PLAN")["max_workers"], "8")
        self.assertEqual(self.run_meta("RUN-PLAN")["plan"], CARD_REF)
        self.assertEqual(self.calls, [CARD_ID] * 3)
        with mock.patch.dict(sys.modules, {"slices": stub_slices({"findings": [], "slices": 4, "single_wave": False},
                                                                 self.calls)}):
            self.assertEqual(self.new_run("RUN-FOUR", "--plan", CARD_REF, "--max-workers", "4")[0], 0)
            self.assertEqual(self.new_run("RUN-PLAIN")[0], 0)
            self.assertEqual(self.new_run("RUN-FILE", "--plan", PLAN_REF, "--max-workers", "6")[0], 0)
        self.assertEqual(self.calls, [CARD_ID] * 4)  # neither the run without --plan nor the plain plan file
        self.assertEqual(self.run_meta("RUN-FILE")["plan"], PLAN_REF)

    def test_new_run_plan_refuses_unchecked_and_changed_card(self) -> None:  # T27, E22
        self.write_card(checked=False)
        with mock.patch.dict(sys.modules, {"slices": stub_slices({"findings": [], "single_wave": True}, self.calls)}):
            code, out = self.new_run("RUN-PLAN", "--plan", CARD_REF, "--max-workers", "6")
            self.assertEqual((code, out), (1, f"error: --plan names card {CARD_ID}, which has not passed check-card"))
            path = self.write_card(edited=True)
            fields, body = cards.split_front_matter(path.read_text(encoding="utf-8"))
            old, new = fields["checked_hash"], cards.spec_hash(fields, body)
            code, out = self.new_run("RUN-PLAN", "--plan", CARD_REF, "--max-workers", "6")
        self.assertNotEqual(old, new)
        self.assertEqual((code, out), (1, f"error: --plan names card {CARD_ID}, which changed since check-card "
                                          f"(hash {old} vs {new}): run check-card again"))
        self.assertFalse(self.run_folder("RUN-PLAN").exists())
        self.assertEqual(self.calls, [])  # refused before plan_shape is reached

    # ------------------------------------------------------------ C6: new-packet --card-slice --card-wave

    def test_new_packet_card_slice_and_wave_fields(self) -> None:  # T28, E23
        self.write_card()
        for run_id in ("RUN-A", "RUN-B"):
            self.assertEqual(self.new_run(run_id)[0], 0)
        code, out = self.card_packet("RUN-A", "/tools/s2.py", "--card-slice", "S2", "--card-wave", "1")
        self.assertEqual((code, out), (0, "/temp/delegation/runs/RUN-A/W01.md\n"))
        code, out = self.card_packet("RUN-B", "/tools/s2.py")
        self.assertEqual(code, 0, out)
        sliced = self.run_folder("RUN-A") / "W01.md"
        meta = delegation.load(sliced)[0]
        keys = list(meta)
        self.assertEqual(keys[keys.index("card_role") + 1:keys.index("card_role") + 3], ["card_slice", "card_wave"])
        self.assertEqual((meta["card_slice"], meta["card_wave"]), ("S2", "1"))
        plain = (self.run_folder("RUN-B") / "W01.md").read_text(encoding="utf-8")
        self.assertNotIn("card_slice", plain)
        self.assertNotIn("card_wave", plain)
        text = sliced.read_text(encoding="utf-8")
        self.assertIn("card_role: build\ncard_slice: S2\ncard_wave: 1\n", text)
        without = text.replace("card_slice: S2\ncard_wave: 1\n", "").replace("RUN-A", "RUN-B")
        self.assertEqual(without, plain)

    def test_new_packet_card_slice_refusals(self) -> None:  # T29, E24
        self.write_card()
        self.assertEqual(self.new_run("RUN-X")[0], 0)
        cases = [(("--card-slice", "S2", "--card-wave", "1"), "error: --card-slice and --card-wave need --card"),
                 (("--writes", "paths", "--path", "/tools/s2.py", "--check-level", "ordinary", "--test-command", "T",
                   "--card", CARD_REF, "--card-slice", "S2"), "error: --card-slice and --card-wave go together"),
                 (("--writes", "paths", "--path", "/tools/s2.py", "--check-level", "ordinary", "--test-command", "T",
                   "--card", CARD_REF, "--card-wave", "1"), "error: --card-slice and --card-wave go together")]
        for argv, message in cases:
            self.assertEqual(self.packet("RUN-X", *argv), (1, message))
        for bad in (("two", "1"), ("S0", "1"), ("S2", "0")):
            code, out = self.card_packet("RUN-X", "/tools/s2.py", "--card-slice", bad[0], "--card-wave", bad[1])
            self.assertEqual((code, out), (1, "error: --card-slice must be S<n> and --card-wave a positive integer"))
        self.assertEqual(self.packets("RUN-X"), [])

    # ------------------------------------------------------------ C8: close-run metrics

    def test_close_run_records_metrics_and_summarise_prints_them(self) -> None:  # T30, E25
        self.write_card()
        self.assertEqual(self.new_run("RUN-X")[0], 0)
        for n, wave, clock in ((1, "1", "10:00"), (2, "1", "10:00"), (3, "1", "10:00"), (4, "2", "10:30")):
            code, out = self.card_packet("RUN-X", f"/tools/s{n}.py", "--card-slice", f"S{n}", "--card-wave", wave,
                                         now=at(clock))
            self.assertEqual(code, 0, out)
        self.report("RUN-X", "W02", None, status="question")  # W02 asked at 10:15, was answered and resumed
        for short, clock in (("W01", "10:20"), ("W02", "10:25"), ("W03", "10:28"), ("W04", "10:50")):
            self.report("RUN-X", short, clock)
        code, out = self.close("RUN-X")
        self.assertEqual((code, out), (0, "/temp/delegation/runs/RUN-X/RUN.md\n"))
        meta = self.run_meta("RUN-X")
        self.assertEqual(list(meta)[-1], "parallel_metrics")
        self.assertEqual(meta["parallel_metrics"], {"packets": "4", "widest_wave": "3", "elapsed_minutes": "50.0",
                                                    "packet_elapsed_minutes": "93.0", "measure": MEASURE,
                                                    "unreadable": "none"})
        self.assertEqual(list(meta["parallel_metrics"]), ["packets", "widest_wave", "elapsed_minutes",
                                                          "packet_elapsed_minutes", "measure", "unreadable"])
        code, out = self.cli("summarise", "--run", "RUN-X")
        self.assertEqual(code, 0, out)
        lines = out.splitlines()
        status = next(i for i, line in enumerate(lines) if line.startswith("status: "))
        self.assertEqual(lines[status + 1], "metrics: packets 4; widest wave 3; elapsed 50.0 min; packet elapsed "
                                            "93.0 min (creation to result, waits included)")
        self.assertEqual(lines[status + 2], "")
        self.assertEqual(self.new_run("RUN-OPEN")[0], 0)
        code, out = self.cli("summarise", "--run", "RUN-OPEN")
        self.assertEqual(code, 0, out)
        self.assertNotIn("metrics:", out)

    def test_hand_run_has_null_widest_wave(self) -> None:  # T31, E26
        self.assertEqual(self.new_run("RUN-H")[0], 0)
        for _ in range(2):
            self.assertEqual(self.packet("RUN-H")[0], 0)
        self.report("RUN-H", "W01", "10:10")
        self.report("RUN-H", "W02", "10:20")
        self.assertEqual(self.close("RUN-H"), (0, "/temp/delegation/runs/RUN-H/RUN.md\n"))
        figures = self.run_meta("RUN-H")["parallel_metrics"]
        self.assertEqual((figures["packets"], figures["widest_wave"]), ("2", None))
        self.assertEqual((figures["elapsed_minutes"], figures["packet_elapsed_minutes"]), ("20.0", "30.0"))
        self.assertIn("widest_wave: null", (self.run_folder("RUN-H") / "RUN.md").read_text(encoding="utf-8"))
        code, out = self.cli("summarise", "--run", "RUN-H")
        self.assertIn("metrics: packets 2; widest wave -; elapsed 20.0 min; packet elapsed 30.0 min "
                      "(creation to result, waits included)\n", out)

    def test_unreadable_or_pending_result_is_left_out_with_warning(self) -> None:  # T32, E27
        self.assertEqual(self.new_run("RUN-U")[0], 0)
        for _ in range(3):
            self.assertEqual(self.packet("RUN-U")[0], 0)
        self.report("RUN-U", "W01", "10:10")
        (self.run_folder("RUN-U") / "W03.result.md").write_bytes(b"---\nstatus: completed\n\xff\xfe\x80\n---\n")
        self.assertEqual(self.close("RUN-U"), (0, "/temp/delegation/runs/RUN-U/RUN.md\n"))
        figures = self.run_meta("RUN-U")["parallel_metrics"]
        self.assertEqual((figures["packets"], figures["unreadable"]), ("3", "W03"))
        self.assertEqual((figures["elapsed_minutes"], figures["packet_elapsed_minutes"]), ("10.0", "10.0"))
        code, out = self.cli("summarise", "--run", "RUN-U")
        self.assertEqual(code, 0, out)
        lines = out.splitlines()
        status = next(i for i, line in enumerate(lines) if line.startswith("status: "))
        self.assertEqual(lines[status + 1:status + 3], [
            "WARN metrics: /temp/delegation/runs/RUN-U/W03.result.md could not be read",
            "metrics: packets 3; widest wave -; elapsed 10.0 min; packet elapsed 10.0 min "
            "(creation to result, waits included)"])
        self.assertIn("| W03 | S2 Widget store | unreadable | - | - | 0 | 0 |", lines)
        # M01 from summarise, here for a packet whose `created` cannot be parsed (its result is readable).
        self.assertEqual(self.new_run("RUN-V")[0], 0)
        for _ in range(2):
            self.assertEqual(self.packet("RUN-V")[0], 0)
        self.report("RUN-V", "W01", "10:10")
        self.report("RUN-V", "W02", "10:20")
        packet = self.run_folder("RUN-V") / "W02.md"
        meta, body = delegation.load(packet)
        meta["created"] = "not a time"
        delegation.write(packet, meta, body)
        self.assertEqual(self.close("RUN-V"), (0, "/temp/delegation/runs/RUN-V/RUN.md\n"))
        self.assertEqual(self.run_meta("RUN-V")["parallel_metrics"]["unreadable"], "W02")
        code, out = self.cli("summarise", "--run", "RUN-V")
        self.assertEqual(code, 0, out)
        lines = out.splitlines()
        status = next(i for i, line in enumerate(lines) if line.startswith("status: "))
        self.assertEqual(lines[status + 1:status + 3], [
            "WARN metrics: /temp/delegation/runs/RUN-V/W02.result.md could not be read",
            "metrics: packets 2; widest wave -; elapsed 10.0 min; packet elapsed 10.0 min "
            "(creation to result, waits included)"])

    def test_metrics_line_and_warnings_directly(self) -> None:  # C8 helpers on a loaded mapping
        figures = {"packets": "1", "widest_wave": None, "elapsed_minutes": None, "packet_elapsed_minutes": None,
                   "measure": MEASURE, "unreadable": "W01 W03"}
        self.assertEqual(run_metrics.metrics_line(figures), "metrics: packets 1; widest wave -; elapsed - min; "
                                                            "packet elapsed - min (creation to result, waits included)")
        self.assertEqual(run_metrics.unreadable_lines(figures, "/temp/delegation/runs/R"),
                         ["WARN metrics: /temp/delegation/runs/R/W01.result.md could not be read",
                          "WARN metrics: /temp/delegation/runs/R/W03.result.md could not be read"])


if __name__ == "__main__":
    unittest.main()
