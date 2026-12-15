"""SMART-RULE-0022: the old tray's hand-over after a switch (design credential-admin-stage-4.md 2 step 9 and 8,
"Restart"), with real processes, a real installed root and the real go-back.

Stage 4 took away the restart on the checkout this file used to run end to end; the tray now restarts only
after an install has switched current.json (agent_update.hand_over). Here the new tray is a real child
process, the state file is the test's own (tests/hermetic.py), the switch and its go-back are the real
install/switch.py under the real install.lock, and only the clock is faked where the wait is 2 minutes:
  - a new tray that writes the state file: the old tray may end, nothing is switched back;
  - no state file within 2 minutes (fake clock): the new tray process is ended, current.json, start.py and the
    autostart go back to the previous copy, and the previous tray is started on it;
  - a new tray that ends at once: the same, without waiting;
  - install.lock held by another install: nothing goes back, nothing more starts, the repair is named.
Nothing of the user's is touched; every process the test started is ended."""
from __future__ import annotations

import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import json
import subprocess
import sys
import os
import time
import unittest
from pathlib import Path
from unittest import mock

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
import agent_update  # noqa: E402
import test_install_4b_unit as fixtures  # noqa: E402  (the 4B root: a fake Python, real copies and switch)
import vault_agent_runtime  # noqa: E402
from admin_page import proof  # noqa: E402
from install import layout, manifest, switch  # noqa: E402

WRITES_STATE = ("import json, os, sys, time\n"
                "time.sleep(0.5)\n"
                "path = sys.argv[1]\n"
                "open(path + '.tmp', 'w').write(json.dumps({'pid': os.getpid()}))\n"
                "os.replace(path + '.tmp', path)\n"
                "time.sleep(60)\n")
SILENT = "import time\ntime.sleep(60)\n"
ENDS = "import sys\nsys.exit(3)\n"


class FakeClock:
    """2 minutes pass in a moment: each sleep moves the clock ten times on and lets the real process run."""

    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds * 10
        time.sleep(0.01)


@unittest.skipUnless(sys.platform == "win32", "Stage 4 is Windows only (decision 6)")
class RealHandOverTest(unittest.TestCase):
    def setUp(self):
        self.root = fixtures.temporary(self, "handover-root-") / "vault"
        self.root.mkdir()
        fixtures.make_python(self.root)
        layout.write(self.root, "https://example.com/owner/brain.git")
        self.autostart = []
        patch = mock.patch.object(switch, "AUTOSTART", lambda root, name: self.autostart.append(name))
        patch.start()
        self.addCleanup(patch.stop)
        real, inside = proof.prove, os.path.normcase(str(self.root))  # the proof is read inside the root (round 3, T2)
        patch = mock.patch.object(proof, "prove", side_effect=lambda paths: [
            line for line in real(paths) if os.path.normcase(line).startswith(inside)])
        patch.start()
        self.addCleanup(patch.stop)
        self.first = fixtures.make_partial(self.root, "1.0.0")
        switch.apply(self.root, self.first)
        self.second = fixtures.make_partial(self.root, "1.1.0", commit="b" * 40)
        switch.apply(self.root, self.second)
        self.assertEqual(self.autostart, [self.second])
        self.state = vault_agent_runtime.state_path()
        self.state.parent.mkdir(parents=True, exist_ok=True)
        self.addCleanup(self._remove_state)
        self._remove_state()
        self.processes, self.started = [], []
        self.addCleanup(self._end_all)
        self.logs, self.said = [], []

    def _remove_state(self):
        for path in (self.state, self.state.with_name(self.state.name + ".tmp")):
            try:
                path.unlink()
            except FileNotFoundError:
                pass

    def _end_all(self):
        for process in self.processes:
            if process.poll() is None:
                process.kill()
            process.wait(10)

    def launcher(self, *scripts):
        """launch(root, args): a real child per call, running the next script; records the current copy."""
        queue = list(scripts)

        def launch(root, args):
            self.started.append((switch.current_name(root), list(args)))
            process = subprocess.Popen([sys.executable, "-c", queue.pop(0), str(self.state)],
                                       stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            self.processes.append(process)
            return process
        return launch

    def current(self):
        data = json.loads((self.root / "current.json").read_text("utf-8"))
        return data["current"], data["previous"]

    def start_bytes_of(self, name):
        return (self.root / "versions" / name / switch.VERSION_START).read_bytes()

    def test_a_new_tray_that_writes_its_state_file_keeps_the_new_copy(self):
        done = agent_update.hand_over(self.root, ["--no-prompt"], log=self.logs.append, notify=self.said.append,
                                      launch=self.launcher(WRITES_STATE), seconds=20)
        self.assertTrue(done)
        self.assertEqual(self.current(), (self.second, self.first))
        self.assertEqual(self.started, [(self.second, ["--no-prompt"])])
        self.assertIsNone(self.processes[0].poll(), "the new tray is left running")
        self.assertEqual(self.said, [])

    def test_no_state_file_within_two_minutes_ends_the_new_tray_and_goes_back(self):
        clock = FakeClock()
        done = agent_update.hand_over(self.root, ["--no-prompt"], log=self.logs.append, notify=self.said.append,
                                      launch=self.launcher(SILENT, SILENT), clock=clock, sleep=clock.sleep)
        self.assertFalse(done)
        self.assertGreaterEqual(clock.now - 1000.0, agent_update.RETURN_SECONDS)
        self.assertIsNotNone(self.processes[0].poll(), "the new tray was not ended")
        self.assertEqual(self.current(), (self.first, self.second))
        self.assertEqual((self.root / switch.START).read_bytes(), self.start_bytes_of(self.first))
        self.assertEqual(self.autostart[-1], self.first, "the autostart was not switched back")
        self.assertEqual(self.started, [(self.second, ["--no-prompt"]), (self.first, ["--no-prompt"])])
        self.assertFalse((self.root / switch.JOURNAL).exists())
        self.assertEqual(switch.verify_root(self.root), [])
        self.assertEqual(manifest.verify(self.root / "versions" / self.first), [])
        self.assertIn("within 120 seconds", self.logs[-1])
        self.assertIn("went back to 1.0.0", self.said[0])

    def test_a_new_tray_that_ends_goes_back_at_once(self):
        clock = FakeClock()
        launch = self.launcher(ENDS, SILENT)
        went_back = []

        def launch_and_wait(root, args):  # the real child has ended before the first look
            process = launch(root, args)
            if len(self.processes) == 1:
                process.wait(20)
            else:
                went_back.append(clock.now - 1000.0)  # previous is started once the go-back is made
            return process
        done = agent_update.hand_over(self.root, [], log=self.logs.append, notify=self.said.append,
                                      launch=launch_and_wait, clock=clock, sleep=clock.sleep)
        self.assertFalse(done)
        self.assertEqual(len(went_back), 1)
        self.assertLess(went_back[0], agent_update.RETURN_SECONDS)  # then T4 watches previous's relaunch
        self.assertEqual(self.current(), (self.first, self.second))
        self.assertIn("exit code 3", self.said[0])

    def test_a_held_install_lock_leaves_the_new_copy_and_names_the_repair(self):
        from secret_store.repo import repo_lock

        clock = FakeClock()
        with mock.patch.object(agent_update, "LOCK_SECONDS", 0.5), \
                repo_lock(self.root / agent_update.INSTALL_LOCK, timeout=5):
            done = agent_update.hand_over(self.root, [], log=self.logs.append, notify=self.said.append,
                                          launch=self.launcher(SILENT, SILENT), clock=clock, sleep=clock.sleep)
        self.assertFalse(done)
        self.assertEqual(self.current(), (self.second, self.first))
        self.assertEqual(len(self.started), 1, "nothing is started while going back failed")
        self.assertIn("start.py rollback", self.said[0])


if __name__ == "__main__":
    unittest.main()
