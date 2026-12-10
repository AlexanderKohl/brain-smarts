"""Behavioural tests for resolve and new-packet --project-root (card CARD-20261211-030844, slice S1: T12, T20).

Run from the repository root:
    python -m unittest discover -s shared/skills/delegate-work/scripts/tests -p "test_[dr]*.py"

Every path is a temporary folder made for the test; all data is invented.
"""

from __future__ import annotations

import shutil
import sys
import tempfile
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import delegation  # noqa: E402
from test_cards import CARD_REF  # noqa: E402
from test_delegation import TEST_COMMAND  # noqa: E402
import test_delegation_cards as wiring  # noqa: E402  (a module, so its tests are not collected twice)

RUN = "RUN-TEST"
TODAY_KEYS = wiring.TODAY_KEYS


def sentence(proj: str) -> str:
    return (f"Paths that begin with `{proj}` are absolute and are used as written; only the other paths "
            "that begin with `/` are relative to the brain root.")


class ResolvePathsTestCase(unittest.TestCase):
    # The fixtures of CardWiringTestCase, borrowed without inheriting (and so re-running) its tests;
    # bound in the class body, never at module level, where discovery would collect the class again.
    _FIXTURE = wiring.CardWiringTestCase
    tearDown = _FIXTURE.tearDown
    cli, new_run, packet, code_packet = _FIXTURE.cli, _FIXTURE.new_run, _FIXTURE.packet, _FIXTURE.code_packet
    checked_card, run_path, meta, packets = _FIXTURE.checked_card, _FIXTURE.run_path, _FIXTURE.meta, _FIXTURE.packets

    def setUp(self) -> None:
        wiring.CardWiringTestCase.setUp(self)
        self.proj_dir = Path(tempfile.mkdtemp(prefix="widget-shop-"))
        self.addCleanup(shutil.rmtree, self.proj_dir, True)
        self.proj = self.proj_dir.resolve().as_posix()  # the accepted form: forward slashes, no trailing slash

    def hand_packet(self, *extra: str, run: str = RUN) -> tuple[int, str]:
        return self.cli("new-packet", "--context-tokens", "1000", "--run", run, "--title", "T", "--objective", "O",
                        "--writes", "paths", "--path", f"{self.proj}/new.py", "--check-level", "none",
                        "--model-reason", "r", *extra)

    def test_absolute_new_path_and_hand_packet(self) -> None:  # T12, E12
        brain = self.root
        self.assertFalse((self.proj_dir / "new.py").exists())
        self.assertEqual(delegation.resolve(brain, f"{self.proj}/new.py"), Path(f"{self.proj}/new.py"))
        self.assertEqual(delegation.resolve(brain, self.proj), Path(self.proj))
        self.assertEqual(delegation.resolve(brain, "/tools/x.py"), brain / "tools/x.py")
        # The new path is not joined under the brain root, on Windows and Linux alike.
        self.assertFalse(str(delegation.resolve(brain, f"{self.proj}/a/b/new.py")).startswith(str(brain)))
        # By hand with a card: the packet keeps the paths as given, as today.
        self.checked_card()
        self.new_run()
        code, out = self.code_packet(f"{self.proj}/new.py", "--card", CARD_REF, "--context", self.proj)
        self.assertEqual(code, 0, out)
        meta = self.meta(self.run_path("W01"))
        self.assertEqual(meta["write_paths"], [f"{self.proj}/new.py"])
        self.assertEqual(meta["context_refs"], [CARD_REF, self.proj])
        self.assertNotIn("project_root", meta)

    def test_check_functions_keep_todays_messages(self) -> None:  # C2
        self.new_run()
        code, out = self.hand_packet()
        self.assertEqual(code, 0, out)
        run = self.root / "temp/delegation/runs" / RUN
        with self.assertRaises(SystemExit) as caught:
            delegation.check_write_overlap(self.root, delegation.packet_files(run), [f"{self.proj}/new.py"])
        self.assertEqual(str(caught.exception.code),
                         f"error: {self.proj}/new.py overlaps {self.proj}/new.py, already named by W01; split the "
                         "work so no two packets change the same file, or give one worker its own worktree")
        with self.assertRaises(SystemExit) as caught:
            delegation.check_context_refs(self.root, [self.proj, f"{self.proj}/app.js"])
        self.assertEqual(str(caught.exception.code), f"error: context reference {self.proj}/app.js does not exist")
        delegation.check_context_refs(self.root, [self.proj])  # an existing reference passes

    def test_new_packet_project_root_flag(self) -> None:  # T20, E20
        self.new_run()
        self.new_run("RUN-PLAIN")
        code, out = self.hand_packet("--project-root", self.proj)
        self.assertEqual(code, 0, out)
        meta, body = delegation.load(self.run_path("W01"))
        self.assertEqual(meta["project_root"], self.proj)
        keys = list(meta)
        self.assertEqual(keys.index("project_root"), keys.index("facts_verified") + 1)
        self.assertIn(f"Nothing else outside the run folder. {sentence(self.proj)}\n", body)
        code, prompt = self.cli("dispatch-prompt", "--run", RUN, "--packet", "W01")
        self.assertEqual(code, 0, prompt)
        self.assertIn(f"Paths that begin with `/` are relative to that root. {sentence(self.proj)} Read the work "
                      "packet at", prompt)

        code, out = self.hand_packet(run="RUN-PLAIN")
        self.assertEqual(code, 0, out)
        meta, body = delegation.load(self.run_path("W01", run="RUN-PLAIN"))
        self.assertEqual(list(meta), TODAY_KEYS["none"])
        self.assertNotIn("are absolute and are used as written", body)
        self.assertIn("Nothing else outside the run folder.\n", body)
        code, prompt = self.cli("dispatch-prompt", "--run", "RUN-PLAIN", "--packet", "W01")
        self.assertIn("Paths that begin with `/` are relative to that root. Read the work packet at", prompt)

        self.new_run("RUN-BAD")
        for bad in (f"{self.proj}/missing", self.proj + "/", self.proj.replace("/", "\\")):
            code, out = self.hand_packet("--project-root", bad, run="RUN-BAD")
            self.assertEqual(code, 1, out)
            self.assertEqual(out, f"error: --project-root {bad} is not an existing folder in the accepted form "
                                  "(see check-card K31)")
        self.assertEqual(self.packets(run="RUN-BAD"), [])  # P08 before any file is written

    def test_test_command_untouched_by_the_flag(self) -> None:
        self.new_run()
        code, out = self.cli("new-packet", "--context-tokens", "1000", "--run", RUN, "--title", "T", "--objective",
                             "O", "--writes", "paths", "--path", f"{self.proj}/new.py", "--check-level", "small",
                             "--test-command", TEST_COMMAND, "--model-reason", "r", "--project-root", self.proj)
        self.assertEqual(code, 0, out)
        self.assertEqual(self.meta(self.run_path("W01"))["test_command"], TEST_COMMAND)


if __name__ == "__main__":
    unittest.main()
