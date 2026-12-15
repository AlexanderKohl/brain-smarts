"""Behavioural tests for new-run's machine check (SMART-RULE-0037).

Every measurement is injected; nothing depends on this computer's memory or processor load, and no
processor sampler is started (processor_load.current_load is patched, card C8). The owner profile is
a fictional fixture.

Run from the repository root:
    python -m unittest discover -s shared/skills/delegate-work/scripts/tests -v
"""

from __future__ import annotations

import io
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1]
SKILL = SCRIPTS.parent
sys.path.insert(0, str(SCRIPTS))

import delegation  # noqa: E402
import machine_check  # noqa: E402
import processor_load  # noqa: E402
from test_delegation import NOW, quiet_processors, run_cli  # noqa: E402

OWNER = """---
id: owner
contract: /CONTRACT.md
owner_name: Example Owner
machines:
  - hostname: example-laptop
    name: Example laptop
    agent_session_cost_mb: 600
    measured: 2026-01-01
  - hostname: example-desktop
    name: Example desktop
    agent_session_cost_mb: 450
    measured: 2026-01-02
active_skills:
  - example-skill
---

# Owner
"""


class MachineCheckTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.root = Path(tempfile.mkdtemp(prefix="brain-machine-check-"))
        (self.root / "CONTRACT.md").write_text("---\nid: x\n---\n# contract\n", encoding="utf-8")
        templates = self.root / "shared" / "skills" / "delegate-work" / "templates"
        templates.mkdir(parents=True)
        for name in ("run.template.md", "packet.template.md", "result.template.md"):
            shutil.copy(SKILL / "templates" / name, templates / name)
        (self.root / "memory").mkdir()
        (self.root / "memory" / "OWNER.md").write_text(OWNER, encoding="utf-8")
        self.common = ["--root", str(self.root), "--now", NOW]
        self.count = 0

    def tearDown(self) -> None:
        shutil.rmtree(self.root, ignore_errors=True)

    def new_run(self, free_mb, logical, hostname="example-laptop", *extra: str,
                busy: float = 0.1) -> tuple[int, str, str, str]:
        self.count += 1
        run_id = f"RUN-M{self.count}"
        measured = {"free_mb": free_mb, "logical_processors": logical, "hostname": hostname}
        err = io.StringIO()
        self.load = mock.Mock(return_value=quiet_processors(busy))
        with mock.patch.object(machine_check, "measure_machine", return_value=measured), \
                mock.patch.object(processor_load, "current_load", self.load), redirect_stderr(err):
            code, out = run_cli(*self.common, "new-run", "--context-tokens", "1000", "--title", "T",
                                "--why-parallel", "independent audits", "--run-id", run_id, *extra)
        return code, out, err.getvalue(), run_id

    def run_meta(self, run_id: str) -> dict:
        meta, _ = delegation.load(self.root / "temp/delegation/runs" / run_id / "RUN.md")
        return meta

    def test_the_owner_profile_row_for_this_hostname_gives_the_session_cost(self) -> None:
        self.assertEqual(machine_check.recorded_session_cost(self.root, "example-desktop"), 450)
        self.assertEqual(machine_check.recorded_session_cost(self.root, "EXAMPLE-LAPTOP.local"), 600)
        self.assertIsNone(machine_check.recorded_session_cost(self.root, "another-host"))

    def test_formula_keeps_back_a_fifth_and_divides_the_rest_by_the_session_cost(self) -> None:
        figures = machine_check.machine_capacity(2000, 16, 600)
        self.assertEqual((figures["margin_mb"], figures["by_memory"], figures["by_processors"], figures["allowed"]),
                         (400, 2, 8, 2))
        self.assertEqual(machine_check.machine_capacity(1000, 16, 100)["margin_mb"], 300)  # at least 300 MB
        tight = machine_check.machine_capacity(500, 16, 600)
        self.assertEqual((tight["allowed"], tight["tight"]), (1, True))  # always at least one

    def test_run_past_memory_is_refused_naming_the_figures(self) -> None:
        code, out, _, run_id = self.new_run(2000, 16)  # default four workers
        self.assertNotEqual(code, 0)
        for figure in ("4 workers", "example-laptop", "2000 MB free", "400 MB kept back", "600 MB per session",
                       "16 logical processors", "allowed 2", "SMART-RULE-0037"):
            self.assertIn(figure, out)
        self.assertFalse((self.root / "temp/delegation/runs" / run_id).exists())

    def test_run_past_the_processors_is_refused(self) -> None:
        code, out, _, _ = self.new_run(64000, 4, "example-laptop", "--max-workers", "3")
        self.assertNotEqual(code, 0)
        self.assertIn("4 logical processors give 2", out)

    def test_run_within_capacity_records_the_figures(self) -> None:
        code, out, _, run_id = self.new_run(2000, 16, "example-laptop", "--max-workers", "2")
        self.assertEqual(code, 0, out)
        machine = self.run_meta(run_id)["machine"]
        self.assertEqual(machine["hostname"], "example-laptop")
        self.assertEqual(machine["allowed"], "2")
        self.assertEqual(machine["session_cost_mb"], "600")

    def test_owner_override_proceeds_and_records_the_reason(self) -> None:
        code, out, err, run_id = self.new_run(2000, 16, "example-laptop", "--owner-override",
                                              "owner accepts the load for this batch")
        self.assertEqual(code, 0, out)
        self.assertIn("owner override recorded", err)
        meta = self.run_meta(run_id)
        self.assertEqual(meta["owner_override"], "owner accepts the load for this batch")
        self.assertEqual(meta["max_workers"], "4")

    def test_a_tight_machine_still_allows_one_with_a_warning(self) -> None:
        code, out, err, _ = self.new_run(500, 8, "example-laptop", "--max-workers", "1")
        self.assertEqual(code, 0, out)
        self.assertIn("even one session is tight", err)

    def test_a_computer_with_no_recorded_cost_is_refused_more_than_one_worker(self) -> None:
        code, out, _, _ = self.new_run(64000, 32, "unrecorded-host")
        self.assertNotEqual(code, 0)
        self.assertIn("records no agent_session_cost_mb for hostname unrecorded-host", out)
        code, out, _, _ = self.new_run(64000, 32, "unrecorded-host", "--max-workers", "1")
        self.assertEqual(code, 0, out)

    def test_unmeasurable_free_memory_is_refused_more_than_one_worker(self) -> None:
        code, out, _, _ = self.new_run(None, 8)
        self.assertNotEqual(code, 0)
        self.assertIn("free memory could not be measured", out)

    def test_the_trial_and_plan_budgets_are_checked_too(self) -> None:
        plan = self.root / "plan.md"
        plan.write_text("---\nid: p\n---\n# plan\n", encoding="utf-8")
        code, out, _, _ = self.new_run(2000, 16, "example-laptop", "--plan", str(plan), "--max-workers", "6")
        self.assertNotEqual(code, 0)
        self.assertIn("6 workers", out)
        code, out, _, _ = self.new_run(2000, 16, "example-laptop", "--trial-workers", "5",
                                       "--trial-reason", "measured trial")
        self.assertNotEqual(code, 0)
        self.assertIn("5 workers", out)

    # ------------------------------------------------------------ the processor gate (card C4)

    def test_t9_a_run_on_quiet_processors_records_the_four_processor_fields(self) -> None:
        """E5: two workers, memory allowing two, 40 % busy: the run opens at once with the figures."""
        code, out, err, run_id = self.new_run(2000, 16, "example-laptop", "--max-workers", "2", busy=0.40)
        self.assertEqual(code, 0, out)
        self.assertNotIn("processor", err)
        machine = self.run_meta(run_id)["machine"]
        self.assertEqual((machine["allowed"], machine["session_cost_mb"], machine["free_mb"]), ("2", "600", "2000"))
        self.assertEqual(float(machine["processor_busy_percent"]), 40.0)
        self.assertEqual(int(machine["processor_window_seconds"]), 60)
        self.assertEqual(int(machine["processor_waited_seconds"]), 0)
        self.assertIn(machine["processor_unmeasured"], (None, "null"))
        self.load.assert_called_once()

    def test_t9_an_unmeasured_memory_run_records_the_processor_fields_too(self) -> None:
        code, out, _, run_id = self.new_run(None, 8, "example-laptop", "--max-workers", "1", busy=0.30)
        self.assertEqual(code, 0, out)
        machine = self.run_meta(run_id)["machine"]
        self.assertEqual(float(machine["processor_busy_percent"]), 30.0)
        self.assertEqual(int(machine["processor_waited_seconds"]), 0)

    def test_t10_processors_busy_for_the_whole_wait_refuse_the_run(self) -> None:
        """E7: 90 % for 600 s of injected time: L02, no run folder, L01 at 0 s and every 30 s."""
        clock = [0.0]
        real_wait = processor_load.wait_for_processors

        def advance(seconds: float) -> None:
            clock[0] += seconds

        def timed_wait(*args, **kwargs):
            return real_wait(*args, now=lambda: clock[0], **kwargs)

        with mock.patch.object(processor_load, "pause", side_effect=advance), \
                mock.patch.object(processor_load, "wait_for_processors", side_effect=timed_wait):
            code, out, err, run_id = self.new_run(2000, 16, "example-laptop", "--max-workers", "2", busy=0.90)
        self.assertEqual(code, 1)
        self.assertEqual(out, "error: new-run refused: the processors stayed at or above 75 % for 600 s "
                              "(last reading 90 % over 60 s); wait for the load to drop, or "
                              "--owner-override REASON")
        self.assertFalse((self.root / "temp/delegation/runs" / run_id).exists())
        waiting = [line for line in err.splitlines() if "waiting for the processors" in line]
        self.assertEqual(len(waiting), 20)
        self.assertEqual(waiting[0], "new-run: waiting for the processors: 90 % busy over the last 60 s, the start "
                                     "threshold is 75 % (SMART-RULE-0037); waited 0 s of 600 s")
        self.assertTrue(waiting[1].endswith("waited 30 s of 600 s"))
        self.assertTrue(waiting[-1].endswith("waited 570 s of 600 s"))
        self.assertEqual(clock[0], 600.0)

    def test_t11_a_run_memory_refuses_never_waits_for_the_processors(self) -> None:
        """E9: more workers than memory allows (two), 90 % busy: today's memory refusal, no processor gate.
        Three workers, not E9's five: above four, new-run refuses earlier on the run budget (SMART-RULE-0024)."""
        code, out, err, run_id = self.new_run(2000, 16, "example-laptop", "--max-workers", "3", busy=0.90)
        self.assertEqual(code, 1)
        self.assertEqual(out, "error: new-run refused: 3 workers is more than this machine (example-laptop) can "
                              "carry under SMART-RULE-0037: 2000 MB free, 400 MB kept back, 600 MB per session "
                              "gives 2 by memory; 16 logical processors give 8; allowed 2. Use --max-workers 2, "
                              "wait for memory to free up, or --owner-override REASON.")
        self.assertNotIn("waiting for the processors", err)
        self.load.assert_not_called()
        self.assertFalse((self.root / "temp/delegation/runs" / run_id).exists())


if __name__ == "__main__":
    unittest.main()
