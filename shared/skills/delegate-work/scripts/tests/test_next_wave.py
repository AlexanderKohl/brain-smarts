"""Behavioural tests for waves.py, the next-wave command, and the real plan_shape path of new-run --plan
(card CARD-20261210-210340-parallel-slices-from-a-card, slice S4: T12-T25, T36-T38), and the processor
gate of next-wave (card CARD-20261215-083935-computer-wide-processor-check-before-wor, slice S3: T12, T13).

Run from the repository root:
    python -m unittest discover -s shared/skills/delegate-work/scripts/tests -p "test_next_wave.py"

Every test drives the command line through delegation.main. All data is invented.
"""

from __future__ import annotations

import functools
import io
import shutil
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1]
SKILL = SCRIPTS.parent
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import cards  # noqa: E402
import delegation  # noqa: E402
import machine_check  # noqa: E402
import processor_load  # noqa: E402
import test_delegation_cards as wiring  # noqa: E402  (a module, so its tests are not collected twice)
from test_cards import CARD_REF, REVIEW_REF, card_text  # noqa: E402
from test_delegation import roomy_machine, run_cli  # noqa: E402

NOW = "2026-09-15T08:00:00+10:00"
CARD_ID = "CARD-20260915-080000-fixture"
FLAT_REF = "/temp/delegation/cards/CARD-20260915-080000-flat.md"
OTHER_REF = "/temp/delegation/cards/CARD-20260915-080000-other.md"
PLAN_REF = "/temp/plans/fictional-plan.md"
PROSE = {"Slices": "One slice: /tools/widget.py and its tests.",
         "Surface": "`/tools/widget.py` lines 1-40, the `add` and `show` commands."}
WAITING_E7 = "waiting: S4 (waits S1 S3; S1 W01 pending, S3 W03 pending)"


def slices_sections(count: int = 4, waits: dict | None = None, prefix: str = "s") -> dict:
    """Slices and Surface of `count` slices; by default S4 waits for S1 and S3 and uses S1's C2."""
    waits = {4: "S1 S3"} if waits is None else waits
    blocks, surface = [], []
    for n in range(1, count + 1):
        blocks.append(f"### S{n} Part {n}\n\n```slice\nobjective: Build part {n}.\nwrites: /tools/{prefix}{n}.py\n"
                      f"tests: /tools/test_{prefix}{n}.py\ntest_command: python -m unittest tools/test_{prefix}{n}.py\n"
                      f"waits: {waits.get(n, 'none')}\nprovides: {'C2' if n == 1 else 'none'}\n"
                      f"uses: {'C2' if n == 4 and waits else 'none'}\nrung: bounded-judgement\n```\n")
        surface.append(f"- changes `/tools/{prefix}{n}.py`")
    return {"Slices": "How the work is cut.\n\n" + "\n".join(blocks), "Surface": "\n".join(surface)}


def quiet_processors(case: unittest.TestCase, busy: float = 0.1) -> mock.MagicMock:
    """C8 of the processor-check card: a sampler reading of `busy`, so no test reads this computer's
    processors or starts a sampler; returns the mock so a test can change the reading."""
    patcher = mock.patch.object(processor_load, "current_load", return_value={
        "busy": busy, "window_seconds": 60, "measured_at": time.time(), "source": "sampler"})
    started = patcher.start()
    case.addCleanup(patcher.stop)
    return started


class NextWaveTestCase(unittest.TestCase):
    def setUp(self) -> None:
        wiring.CardWiringTestCase.setUp(self)
        self.processors = quiet_processors(self)

    tearDown = wiring.CardWiringTestCase.tearDown
    cli = wiring.CardWiringTestCase.cli
    packet = wiring.CardWiringTestCase.packet
    code_packet = wiring.CardWiringTestCase.code_packet
    run_path = wiring.CardWiringTestCase.run_path
    meta = wiring.CardWiringTestCase.meta
    packets = wiring.CardWiringTestCase.packets
    fill_result = wiring.CardWiringTestCase.fill_result
    validate = wiring.CardWiringTestCase.validate

    # ------------------------------------------------------------ helpers

    def card(self, ref: str = CARD_REF, sections: dict | None = None, **fields) -> Path:
        """The fixture card of four slices (or `sections`), checked and paper-checked."""
        path = self.root / ref.lstrip("/")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(card_text({"id": Path(ref).stem, **fields}, sections or slices_sections()).encode("utf-8"))
        for argv in (("check-card", "--card", ref),
                     ("paper-check", "--card", ref, "--model", "opus", "--verdict", "pass", "--result", REVIEW_REF)):
            code, out = self.cli(*argv)
            self.assertEqual(code, 0, out)
        return path

    def legacy_card(self, ref: str = CARD_REF) -> Path:
        """A card written before the slice grammar: prose Slices behind a valid checked and paper hash."""
        path = self.root / ref.lstrip("/")
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(card_text({"id": Path(ref).stem}, PROSE).encode("utf-8"))
        fields, body = cards.split_front_matter(path.read_text(encoding="utf-8"))
        digest = cards.spec_hash(fields, body)
        cards.rewrite_front_matter(path, NOW, checked_hash=digest, paper_verdict="pass", paper_hash=digest)
        return path

    def open_run(self, run_id: str = "RUN-X", workers: int = 4, *extra: str) -> str:
        code, out = self.cli("new-run", "--context-tokens", "1000", "--title", "Slices", "--why-parallel",
                             "disjoint slices of one card", "--run-id", run_id, "--max-workers", str(workers), *extra)
        self.assertEqual(code, 0, out)
        return run_id

    def next_wave(self, *extra: str, run: str = "RUN-X", card: str = CARD_REF) -> tuple[int, str]:
        return self.cli("next-wave", "--run", run, "--card", card, "--context-tokens", "1000", *extra)

    def complete(self, short: str, run: str = "RUN-X", **fields) -> None:
        self.fill_result(short, run=run, **fields)
        code, out = self.validate("--packet", short, run=run)
        self.assertEqual(code, 0, out)

    def lines(self, out: str, start: str) -> list[str]:
        return [line for line in out.splitlines() if line.startswith(start)]

    def machine(self, free_mb: int, logical: int):
        return mock.patch.object(machine_check, "measure_machine", return_value={
            "free_mb": free_mb, "logical_processors": logical, "hostname": "example-host"})

    # ------------------------------------------------------------ waves of a card

    def test_first_wave_writes_three_packets_and_dispatch_block(self) -> None:  # T12, E7
        self.card()
        self.open_run()
        code, out = self.next_wave()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.packets("RUN-X"), ["W01.md", "W02.md", "W03.md"])
        checked = cards.load_card(self.root, CARD_REF)[0]["checked_hash"]
        for n in (1, 2, 3):
            meta = self.meta(self.run_path(f"W0{n}", "RUN-X"))
            self.assertEqual((meta["card"], meta["card_hash"], meta["card_role"], meta["card_slice"], meta["card_wave"]),
                             (CARD_REF, checked, "build", f"S{n}", "1"))
            self.assertEqual(meta["model"], "worker-bounded-judgement")
            self.assertEqual(meta["write_paths"], [f"/tools/s{n}.py", f"/tools/test_s{n}.py"])
            self.assertEqual(meta["test_command"], f"python -m unittest tools/test_s{n}.py")
            self.assertEqual(meta["check_level"], "ordinary")
            self.assertEqual(meta["context_refs"][0], CARD_REF)
            self.assertEqual(meta["max_tool_calls"], "35")
            keys = list(meta)
            self.assertEqual(keys[keys.index("card_role") + 1:keys.index("card_role") + 3], ["card_slice", "card_wave"])
        tail = out.strip().splitlines()[-8:]
        self.assertEqual(tail[0], "written: W01 S1 (wave 1); W02 S2 (wave 1); W03 S3 (wave 1)")
        self.assertEqual(tail[1], "Dispatch 3 packet(s) in one message:")
        for line in tail[2:5]:
            self.assertTrue(line.startswith("You are a worker agent for the Portable AI Brain"), line)
        self.assertEqual(tail[5:], ["dispatched: none", WAITING_E7, "done: none"])

    def test_second_wave_after_valid_results_then_all_done(self) -> None:  # T13, E8
        self.card()
        self.open_run()
        self.assertEqual(self.next_wave()[0], 0)
        for short in ("W01", "W02", "W03"):
            self.complete(short)
        code, out = self.next_wave()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.packets("RUN-X"), ["W01.md", "W02.md", "W03.md", "W04.md"])
        meta = self.meta(self.run_path("W04", "RUN-X"))
        self.assertEqual((meta["card_slice"], meta["card_wave"]), ("S4", "2"))
        self.assertIn("written: W04 S4 (wave 2)", out)
        self.assertEqual(len(self.lines(out, "You are a worker agent")), 1)
        self.assertIn("done: S1 (W01), S2 (W02), S3 (W03)", out)
        self.complete("W04")
        code, out = self.next_wave()
        self.assertEqual(code, 0, out)
        self.assertEqual(len(self.packets("RUN-X")), 4)
        self.assertEqual(out.strip().splitlines(), ["written: none", "dispatched: none", "waiting: none",
                                                    "done: S1 (W01), S2 (W02), S3 (W03), S4 (W04)",
                                                    "all 4 slices done"])

    def test_pending_dependency_waits(self) -> None:  # T14, E9
        self.card()
        self.open_run()
        self.next_wave()
        self.complete("W01")
        self.complete("W02")
        code, out = self.next_wave()
        self.assertEqual(code, 0, out)
        self.assertEqual(out.strip().splitlines(), ["written: none", "dispatched: S3 (W03 pending)",
                                                    "waiting: S4 (waits S1 S3; S3 W03 pending)",
                                                    "done: S1 (W01), S2 (W02)"])
        self.assertEqual(len(self.packets("RUN-X")), 3)

    def test_budget_short_is_refused_before_writing(self) -> None:  # T15, E10
        self.card()
        self.open_run("RUN-Y", 2)
        code, out = self.next_wave(run="RUN-Y")
        self.assertEqual((code, out), (1, f"error: run RUN-Y has room for 2 more packet(s) but card {CARD_ID} still "
                                          "needs 4: open the run with --max-workers 4"))
        self.assertEqual(self.packets("RUN-Y"), [])
        self.card(OTHER_REF, slices_sections(1, {}, prefix="o"))
        self.open_run()
        self.next_wave()
        self.assertEqual(self.code_packet("/tools/other.py", "--card", OTHER_REF, run="RUN-X")[0], 0)
        for short in ("W01", "W02", "W03"):
            self.complete(short)
        code, out = self.next_wave()
        self.assertEqual((code, out), (1, f"error: run RUN-X has room for 0 more packet(s) but card {CARD_ID} still "
                                          "needs 1: open the run with --max-workers 5"))
        self.assertEqual(len(self.packets("RUN-X")), 4)

    def test_machine_room_and_owner_override(self) -> None:  # T16, E11
        self.card()
        for run_id in ("RUN-X", "RUN-O"):
            self.open_run(run_id)
            code, out = self.code_packet("/tools/s1.py", "--path", "/tools/test_s1.py", "--card", CARD_REF,
                                         "--card-slice", "S1", "--card-wave", "1", run=run_id)
            self.assertEqual(code, 0, out)
        with self.machine(2300, 4):
            code, out = self.next_wave()
            self.assertEqual(code, 0, out)
            self.assertEqual(self.packets("RUN-X"), ["W01.md", "W02.md"])
            self.assertEqual(self.meta(self.run_path("W02", "RUN-X"))["card_slice"], "S2")
            self.assertIn("waiting: S3 (machine: memory allows 3, processors allow 1 with 1 in flight); "
                          "S4 (waits S1 S3; S1 W01 pending, S3 not dispatched)", out)
            code, out = self.next_wave("--owner-override", "owner says so", run="RUN-O")
        self.assertEqual(code, 0, out)
        self.assertIn("written: W02 S2 (wave 1); W03 S3 (wave 1)", out)

    def test_memory_room_not_reduced_by_pending(self) -> None:  # T37, E34
        self.card()
        self.open_run()
        self.code_packet("/tools/s1.py", "--path", "/tools/test_s1.py", "--card", CARD_REF, "--card-slice", "S1",
                         "--card-wave", "1", run="RUN-X")
        with self.machine(900, 32):
            code, out = self.next_wave()
        self.assertEqual(code, 0, out)
        self.assertEqual(self.packets("RUN-X"), ["W01.md", "W02.md"])
        self.assertIn("waiting: S3 (machine: memory allows 1, processors allow 15 with 1 in flight); "
                      "S4 (waits S1 S3; S1 W01 pending, S3 not dispatched)", out)

    # ------------------------------------------------------------ examples-first

    def test_examples_first_writes_test_writer_first(self) -> None:  # T17, E12
        self.card(risk_areas=["stored-data"], examples_first="true")
        self.open_run("RUN-T", 1)
        code, out = self.next_wave(run="RUN-T")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.packets("RUN-T"), ["W01.md"])
        meta = self.meta(self.run_path("W01", "RUN-T"))
        self.assertEqual(meta["card_role"], "test-writer")
        self.assertNotIn("card_slice", meta)
        self.assertEqual(meta["write_paths"], [f"/tools/test_s{n}.py" for n in (1, 2, 3, 4)])
        self.assertEqual((meta["model"], meta["max_tool_calls"]), ("test-writer", "140"))
        self.assertEqual(meta["title"], "Tests first: Fixture card")
        self.assertEqual(meta["test_command"], " ; ".join(f"python -m unittest tools/test_s{n}.py" for n in (1, 2, 3, 4)))
        sentence = ("test-writer: W01 (pending); the build waves need --tests-first RUN-T/W01 in a fresh run once it "
                    "validates")
        self.assertIn("written: W01 test-writer", out)
        self.assertIn(sentence, out)
        code, out = self.next_wave(run="RUN-T")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.packets("RUN-T"), ["W01.md"])
        self.assertIn(sentence, out)

    def test_build_wave_with_tests_first(self) -> None:  # T18, E13
        self.card(risk_areas=["stored-data"], examples_first="true")
        self.open_run("RUN-T", 1)
        self.next_wave(run="RUN-T")
        test_file = self.root / "tools" / "test_s1.py"
        test_file.parent.mkdir(parents=True)
        test_file.write_text("# failing test\n", encoding="utf-8")
        self.complete("W01", run="RUN-T", changed_paths=["/tools/test_s1.py"], validation=["fixture: fails"])
        self.open_run("RUN-Z")
        code, out = self.next_wave("--tests-first", "RUN-T/W01", run="RUN-Z")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.packets("RUN-Z"), ["W01.md", "W02.md", "W03.md"])
        for n in (1, 2, 3):
            meta = self.meta(self.run_path(f"W0{n}", "RUN-Z"))
            self.assertEqual((meta["card_role"], meta["card_slice"]), ("build", f"S{n}"))
            self.assertEqual(meta["tests_first"], "/temp/delegation/runs/RUN-T/W01.result.md")
            self.assertTrue(meta["tests_first_hash"])

    # ------------------------------------------------------------ refusals

    def test_unpaper_checked_card_is_refused_before_writing(self) -> None:  # T19, E14
        path = self.root / CARD_REF.lstrip("/")
        path.parent.mkdir(parents=True)
        path.write_bytes(card_text({"id": CARD_ID}, slices_sections()).encode("utf-8"))
        self.assertEqual(self.cli("check-card", "--card", CARD_REF)[0], 0)
        self.open_run()
        code, out = self.next_wave()
        self.assertEqual((code, out), (1, f"error: card {CARD_ID} has not passed paper-check (verdict none)"))
        self.assertEqual(self.packets("RUN-X"), [])

    def test_prose_slices_card_is_n02(self) -> None:  # T20, E15
        self.legacy_card()
        self.open_run()
        code, out = self.next_wave()
        self.assertEqual(code, 1)
        self.assertTrue(out.startswith(f"error: card {CARD_ID} Slices: Slices has no slice: write each as a heading"),
                        out)
        self.assertEqual(self.packets("RUN-X"), [])

    def test_run_with_other_hash_is_n07(self) -> None:  # T21, E16
        path = self.card()
        self.open_run()
        self.next_wave()
        old = self.meta(self.run_path("W01", "RUN-X"))["card_hash"]
        path.write_bytes(path.read_bytes().replace(b"Deleting widgets.", b"Deleting and renaming widgets."))
        self.assertEqual(self.cli("check-card", "--card", CARD_REF)[0], 0)
        code, out = self.next_wave()
        self.assertEqual((code, out), (1, f"error: card {CARD_ID} has not passed paper-check (verdict none)"))
        self.assertEqual(self.cli("paper-check", "--card", CARD_REF, "--model", "opus", "--verdict", "pass",
                                  "--result", REVIEW_REF)[0], 0)
        new = cards.load_card(self.root, CARD_REF)[0]["checked_hash"]
        self.assertNotEqual(old, new)
        code, out = self.next_wave()
        self.assertEqual((code, out), (1, f"error: run RUN-X holds W01 for card {CARD_ID} at hash {old}; the card is "
                                          f"now at hash {new}: open a new run for it"))
        self.assertEqual(len(self.packets("RUN-X")), 3)

    def test_done_flag_releases_wave_two(self) -> None:  # T22, E17
        self.card()
        self.open_run("RUN-W", 1)
        code, out = self.next_wave("--done", "S1", "--done", "S2", "--done", "S3", run="RUN-W")
        self.assertEqual(code, 0, out)
        self.assertEqual(self.packets("RUN-W"), ["W01.md"])
        meta = self.meta(self.run_path("W01", "RUN-W"))
        self.assertEqual((meta["card_slice"], meta["card_wave"]), ("S4", "2"))
        self.assertIn("done: S1 (--done), S2 (--done), S3 (--done)", out)

    def test_done_unknown_slice_is_n03(self) -> None:  # T23, E18
        self.card()
        self.open_run()
        code, out = self.next_wave("--done", "S9")
        self.assertEqual((code, out), (1, f"error: --done S9 is not a slice of card {CARD_ID}"))
        self.assertEqual(self.packets("RUN-X"), [])

    def test_dry_run_writes_nothing(self) -> None:  # T24, E19
        self.card()
        self.open_run()
        run_md = self.root / "temp/delegation/runs/RUN-X/RUN.md"
        before, mtime = run_md.read_bytes(), run_md.stat().st_mtime_ns
        code, out = self.next_wave("--dry-run")
        self.assertEqual(code, 0, out)
        self.assertEqual(out.strip().splitlines(), ["would write: W01 S1 (wave 1); W02 S2 (wave 1); W03 S3 (wave 1)",
                                                    "dispatched: none", WAITING_E7, "done: none"])
        self.assertEqual(self.packets("RUN-X"), [])
        self.assertEqual((run_md.read_bytes(), run_md.stat().st_mtime_ns), (before, mtime))

    def test_overlap_with_hand_packet_stops_wave_and_keeps_written(self) -> None:  # T25, E20
        self.card()
        plan = self.root / PLAN_REF.lstrip("/")
        plan.parent.mkdir(parents=True)
        plan.write_text("---\nid: fictional-plan\n---\n# A fictional plan\n", encoding="utf-8")
        self.open_run("RUN-X", 5, "--plan", PLAN_REF)
        self.assertEqual(self.code_packet("/tools/s2.py", "--no-card", "hand-written", run="RUN-X")[0], 0)
        stop = ("error: next-wave stopped at S2: error: /tools/s2.py overlaps /tools/s2.py, already named by W01; "
                "split the work so no two packets change the same file, or give one worker its own worktree")
        code, out = self.next_wave()
        self.assertEqual(code, 1)
        self.assertTrue(out.endswith(stop), out)
        self.assertEqual(self.packets("RUN-X"), ["W01.md", "W02.md"])
        self.assertTrue(self.run_path("W02", "RUN-X", result=True).is_file())
        self.assertEqual(self.meta(self.run_path("W02", "RUN-X"))["card_slice"], "S1")
        code, out = self.next_wave()
        self.assertEqual(code, 1)
        self.assertIn("dispatched: S1 (W02 pending)", out)
        self.assertTrue(out.endswith(stop), out)
        self.assertEqual(self.packets("RUN-X"), ["W01.md", "W02.md"])

    def test_incomplete_packet_is_n10(self) -> None:  # T36, E33
        self.card()
        self.open_run()
        with self.machine(900, 32):
            self.assertEqual(self.next_wave()[0], 0)
        run = self.root / "temp/delegation/runs/RUN-X"
        shutil.copy(run / "W01.md", run / "W02.md")  # a process that died between new-packet's writes
        code, out = self.next_wave()
        self.assertEqual((code, out), (1, "error: run RUN-X has an incomplete packet W02 (no result skeleton): delete "
                                          "/temp/delegation/runs/RUN-X/W02.md and /temp/delegation/runs/RUN-X/"
                                          "W02.result.md, then run next-wave again; when W02 is not the highest-"
                                          "numbered packet, open a new run instead (new-packet numbers packets by "
                                          "counting files)"))
        self.assertEqual(self.packets("RUN-X"), ["W01.md", "W02.md"])
        self.open_run("RUN-V")
        self.assertEqual(self.code_packet("/tools/other.py", "--no-card", "hand-written", run="RUN-V")[0], 0)
        (self.root / "temp/delegation/runs/RUN-V/W01.result.md").write_text("no front matter\n", encoding="utf-8")
        code, out = self.next_wave(run="RUN-V")
        self.assertEqual(code, 1)
        self.assertTrue(out.startswith("error: run RUN-V has an incomplete packet W01 (front matter unreadable): "
                                       "delete /temp/delegation/runs/RUN-V/W01.md and "), out)
        (run / "W02.md").unlink()
        with self.machine(900, 32):
            code, out = self.next_wave()
        self.assertEqual(code, 0, out)
        self.assertIn("written: W02 S2 (wave 1)", out)

    def test_stray_wxx_file_numbers_as_new_packet(self) -> None:  # review r1 finding 2
        self.card()
        self.open_run()
        with self.machine(900, 32):
            self.assertEqual(self.next_wave()[0], 0)
        self.complete("W01")
        run = self.root / "temp/delegation/runs/RUN-X"
        (run / "Wxx.md").write_text("a stray file\n", encoding="utf-8")
        with self.machine(900, 32):
            code, out = self.next_wave()
        self.assertEqual(code, 0, out)
        self.assertTrue((run / "W03.md").is_file())
        self.assertFalse((run / "W02.md").exists())
        self.assertIn("written: W03 S2 (wave 1)", out)
        self.assertEqual(self.meta(self.run_path("W03", "RUN-X"))["card_slice"], "S2")
        self.assertIn("W03", self.lines(out, "You are a worker agent")[0])

    def test_closed_run_is_n06(self) -> None:  # C5 step 1
        self.card()
        self.open_run()
        self.assertEqual(self.cli("close-run", "--run", "RUN-X", "--status", "abandoned", "--host", "H",
                                  "--parallel", "no", "--context-tokens", "1000")[0], 0)
        code, out = self.next_wave()
        self.assertEqual((code, out), (1, "error: run RUN-X is closed (status abandoned)"))

    # ------------------------------------------------------------ the processor gate (SMART-RULE-0037)

    def next_wave_err(self, *extra: str, run: str = "RUN-X") -> tuple[int, str, str]:
        """next-wave with stderr captured: (code, stdout, stderr)."""
        err = io.StringIO()
        with redirect_stderr(err):
            code, out = self.next_wave(*extra, run=run)
        return code, out, err.getvalue()

    def test_processor_gate_passes_quietly_and_refuses_before_any_packet(self) -> None:  # T12, E10, E11
        self.card(sections=slices_sections(2, {}))
        self.open_run()
        self.processors.return_value = {**self.processors.return_value, "busy": 0.5}
        code, out, err = self.next_wave_err()
        self.assertEqual(code, 0, out)
        lines = out.strip().splitlines()[-7:]  # after new-packet's own lines, as test_first_wave reads them
        self.assertEqual(lines[:2], ["written: W01 S1 (wave 1); W02 S2 (wave 1)", "Dispatch 2 packet(s) in one message:"])
        self.assertTrue(all(line.startswith("You are a worker agent for the Portable AI Brain") for line in lines[2:4]))
        self.assertEqual(lines[4:], ["dispatched: none", "waiting: none", "done: none"])
        self.assertEqual(err, "")
        self.assertEqual(self.packets("RUN-X"), ["W01.md", "W02.md"])

        self.open_run("RUN-Q")
        self.processors.return_value = {**self.processors.return_value, "busy": 0.95}
        clock = [0.0]
        gate = functools.partial(processor_load.wait_for_processors, now=lambda: clock[0],
                                 pause=lambda seconds: clock.__setitem__(0, clock[0] + seconds))
        with mock.patch.object(processor_load, "wait_for_processors", side_effect=gate):
            code, out, err = self.next_wave_err(run="RUN-Q")
        self.assertEqual((code, out), (1, "error: next-wave refused: the processors stayed at or above 75 % for 600 s "
                                          "(last reading 95 % over 60 s); wait for the load to drop, or "
                                          "--owner-override REASON"))
        self.assertEqual(self.packets("RUN-Q"), [])
        said = err.splitlines()
        self.assertEqual(said[0], "next-wave: waiting for the processors: 95 % busy over the last 60 s, the start "
                                  "threshold is 75 % (SMART-RULE-0037); waited 0 s of 600 s")
        self.assertEqual([line.rsplit("waited ", 1)[1] for line in said], [f"{s} s of 600 s" for s in range(0, 600, 30)])

        code, out, err = self.next_wave_err("--owner-override", "owner says so", run="RUN-Q")
        self.assertEqual(code, 0, out)
        self.assertIn("written: W01 S1 (wave 1); W02 S2 (wave 1)", out)
        self.assertEqual(err, "warning: processors 95 % busy over 60 s, above the 75 % start threshold; owner override "
                              "recorded\n")

    def test_dry_run_reads_once_without_waiting_or_sampler(self) -> None:  # T13, E12
        self.card()
        self.open_run()
        self.processors.return_value = {**self.processors.return_value, "busy": 0.95}
        self.processors.reset_mock()
        expected = ["would write: W01 S1 (wave 1); W02 S2 (wave 1); W03 S3 (wave 1)", "dispatched: none", WAITING_E7,
                    "done: none"]
        with mock.patch.object(processor_load, "wait_for_processors") as waited, \
                mock.patch.object(processor_load, "start_sampler") as started:
            code, out, err = self.next_wave_err("--dry-run")
            self.assertEqual(code, 0, out)
            self.assertEqual(out.strip().splitlines(), expected)
            self.assertEqual(err, "next-wave --dry-run: processors 95 % busy over 60 s, at or above the 75 % start "
                                  "threshold; the real call would wait\n")
            self.processors.assert_called_once_with(start=False)
            self.processors.return_value = {**self.processors.return_value, "busy": 0.5}
            code, out, err = self.next_wave_err("--dry-run")
            self.assertEqual((code, out.strip().splitlines(), err), (0, expected, ""))
            self.processors.side_effect = processor_load.Unsampled("no load reading on darwin")
            code, out, err = self.next_wave_err("--dry-run")
            self.assertEqual((code, out.strip().splitlines()), (0, expected))
            self.assertEqual(err, "warning: processor load could not be measured (no load reading on darwin); the "
                                  "processor check of SMART-RULE-0037 is skipped\n")
        waited.assert_not_called()
        started.assert_not_called()
        self.assertEqual(self.packets("RUN-X"), [])

    # ------------------------------------------------------------ new-run --plan with the real slices.py

    def test_new_run_plan_real_cards_end_to_end(self) -> None:  # T38, E21, E22
        self.card(FLAT_REF, slices_sections(6, {}, prefix="f"))
        self.card()
        plan = self.root / PLAN_REF.lstrip("/")
        plan.parent.mkdir(parents=True)
        plan.write_text("---\nid: fictional-plan\n---\n# A fictional plan\n", encoding="utf-8")
        for run_id, ref, workers in (("RUN-F", FLAT_REF, 6), ("RUN-C", CARD_REF, 4), ("RUN-P", PLAN_REF, 6)):
            self.open_run(run_id, workers, "--plan", ref)
            meta = self.meta(self.root / "temp/delegation/runs" / run_id / "RUN.md")
            self.assertEqual((meta["plan"], meta["max_workers"]), (ref, str(workers)))
        refusals = []
        unchecked = self.root / "temp/delegation/cards/CARD-20260915-080000-unchecked.md"
        unchecked.write_bytes(card_text({"id": unchecked.stem}, slices_sections()).encode("utf-8"))
        refusals.append((unchecked, 4, f"error: --plan names card {unchecked.stem}, which has not passed check-card"))
        flat = self.root / FLAT_REF.lstrip("/")
        old = cards.load_card(self.root, FLAT_REF)[0]["checked_hash"]
        flat.write_bytes(flat.read_bytes().replace(b"Deleting widgets.", b"Deleting and renaming widgets."))
        fields, body, _ = cards.load_card(self.root, FLAT_REF)
        refusals.append((flat, 6, f"error: --plan names card {flat.stem}, which changed since check-card (hash {old} "
                                  f"vs {cards.spec_hash(fields, body)}): run check-card again"))
        refusals.append((self.root / CARD_REF.lstrip("/"), 8,
                         f"error: --plan names card {CARD_ID}, whose slices wait for one another; SMART-RULE-0024 "
                         "grants more than four workers only to slices that need no other's result: --max-workers 4 "
                         "at most, or cut the card"))
        legacy = self.legacy_card("/temp/delegation/cards/CARD-20260915-080000-legacy.md")
        refusals.append((legacy, 4, f"error: --plan names card {legacy.stem}, whose Slices fail check-card: Slices has no "
                                    "slice: write each as a heading '### S<n> <title>' followed by a ```slice block "
                                    "with objective, writes, tests, test_command, waits, provides, uses, rung (see "
                                    "/shared/skills/delegate-work/references/slices.md)"))
        for path, workers, message in refusals:
            code, out = self.cli("new-run", "--context-tokens", "1000", "--title", "T", "--why-parallel", "W",
                                 "--run-id", "RUN-REFUSED", "--plan", delegation.root_path(path, self.root),
                                 "--max-workers", str(workers))
            self.assertEqual((code, out), (1, message))
            self.assertFalse((self.root / "temp/delegation/runs/RUN-REFUSED").exists())


if __name__ == "__main__":
    unittest.main()
