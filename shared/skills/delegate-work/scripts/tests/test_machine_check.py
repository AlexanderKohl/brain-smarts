"""Behavioural tests for new-run's machine check (SMART-RULE-0037).

Every measurement is injected; nothing depends on this computer's memory. The owner profile is a
fictional fixture.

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
from test_delegation import NOW, run_cli  # noqa: E402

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

    def new_run(self, free_mb, logical, hostname="example-laptop", *extra: str) -> tuple[int, str, str, str]:
        self.count += 1
        run_id = f"RUN-M{self.count}"
        measured = {"free_mb": free_mb, "logical_processors": logical, "hostname": hostname}
        err = io.StringIO()
        with mock.patch.object(machine_check, "measure_machine", return_value=measured), redirect_stderr(err):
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


if __name__ == "__main__":
    unittest.main()
