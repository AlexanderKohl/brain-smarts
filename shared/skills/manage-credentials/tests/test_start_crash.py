"""Stage 4 (design credential-admin-stage-4.md 2 steps 8 and 10, 6 "switch", 8 "Switch and rollback"): a real
process that dies mid-switch leaves switch.json, and the next start.py completes or undoes the recorded steps
before it verifies.

The switch runs in a child process of its own (the real install/switch.py on a 4B root: a fake Python, real
copies, manifests and journal), which ends itself with os._exit, the way a power cut or a killed process ends
it: no exception, no finally, no revert. It dies once at every boundary of every step of an install and of a
rollback: before the step is recorded, after it is recorded and before its action, and after the last action
before the journal is removed. Then start.main(["status"]) runs in this process, and the root must be, byte
for byte, what it was before the switch (reverted), or the finished switch (completed), with the autostart
named again for the copy that stays current and start.verify passing."""
from __future__ import annotations

import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import contextlib
import hashlib
import io
import json
import os
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

SKILL = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL / "scripts"
sys.path.insert(0, str(SCRIPTS))
import test_install_4b_unit as fixtures  # noqa: E402  (the 4B root)
from admin_page import proof  # noqa: E402
from install import layout, start, switch  # noqa: E402

CRASH = 9
CHILD = r'''
import os, sys
sys.path.insert(0, sys.argv[1])
from install import switch
root, name, kind, step, when, log = sys.argv[2:8]

def autostart(root, version):
    with open(log, "a", encoding="utf-8") as stream:
        stream.write(version + "\n")
switch.AUTOSTART = autostart
real_record, real_finish = switch._record, switch._finish

def record(root, journal, recorded):
    if recorded == step and when == "before":
        os._exit(9)
    real_record(root, journal, recorded)
    if recorded == step and when == "after":
        os._exit(9)

def finish(root):
    if when == "finish":
        os._exit(9)
    real_finish(root)
switch._record, switch._finish = record, finish
if kind == "install":
    switch.apply(root, name)
else:
    switch.rollback(root)
os._exit(0)
'''


def snapshot(root: Path) -> dict[str, str]:
    """Every file and folder of the root: its relative path and its SHA-256 (folders: 'folder')."""
    found = {}
    for current, folders, files in os.walk(root):
        for item in folders:
            found[os.path.relpath(os.path.join(current, item), root)] = "folder"
        for item in files:
            path = os.path.join(current, item)
            found[os.path.relpath(path, root)] = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    return found


@unittest.skipUnless(sys.platform == "win32", "Stage 4 is Windows only (decision 6)")
class CrashTest(unittest.TestCase):
    def make_root(self, kind: str) -> tuple[Path, str, str]:
        home = fixtures.temporary(self, "crash-root-")
        root = layout.root({"USERPROFILE": str(home), "HOME": str(home)})
        root.mkdir(parents=True)
        fixtures.make_python(root)
        layout.write(root, "https://example.com/owner/brain.git")
        with mock.patch.object(switch, "AUTOSTART", lambda root, name: None):
            first = fixtures.make_partial(root, "1.0.0")
            switch.apply(root, first)
            second = fixtures.make_partial(root, "1.1.0", commit="b" * 40)
            if kind == "rollback":
                switch.apply(root, second)
        return root, first, second

    def crash(self, root: Path, name: str, kind: str, step: str, when: str) -> Path:
        log = root.parent / "autostart.log"
        done = subprocess.run([sys.executable, "-c", CHILD, str(SCRIPTS), str(root), name, kind, step, when, str(log)],
                              capture_output=True, text=True, stdin=subprocess.DEVNULL, timeout=120)
        self.assertEqual(done.returncode, CRASH, f"{kind} {when} {step}: the child did not die there: {done.stderr}")
        self.assertTrue((root / switch.JOURNAL).is_file(), f"{kind} {when} {step}: no journal was left")
        return log

    def next_start(self, root: Path) -> tuple[list[str], str]:
        """start.py's own order: switch.recover before anything is verified; the boot is recorded, not run."""
        booted, autostart, err = [], [], io.StringIO()
        home = str(root.parent.parent)  # start.py refuses a root that is not layout.root(os.environ)
        inside, real = os.path.normcase(str(root)), proof.prove  # recover proves the root: what lies inside it only
        with mock.patch.object(start, "BOOT", lambda version: booted.append(version.name)), \
                mock.patch.object(proof, "prove", side_effect=lambda paths: [
                    line for line in real(paths) if os.path.normcase(line).startswith(inside)]), \
                mock.patch.object(switch, "AUTOSTART", lambda root, name: autostart.append(name)), \
                mock.patch.dict(os.environ, {"USERPROFILE": home, "HOME": home}), \
                mock.patch.object(start, "check_interpreter", return_value=["stop here"]), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):
            self.assertEqual(start.main(["agent"], root=root), start.REFUSED)
        return autostart, err.getvalue()

    def verified(self, root: Path) -> list[str]:
        inside = os.path.normcase(str(root))
        real = proof.prove
        with mock.patch.object(proof, "prove", side_effect=lambda paths: [
                line for line in real(paths) if os.path.normcase(line).startswith(inside)]):
            return start.verify(root)

    def cases(self, kind: str):
        # "aside" is taken only by kind repair (round 3, T1): an install or rollback child never dies there
        steps = [step for step in switch.STEPS if step != "aside" and (kind == "install" or step != "renamed")]
        for step in steps:
            for when in ("before", "after"):
                yield step, when
        yield "current", "finish"

    def check_kind(self, kind: str) -> None:
        for step, when in self.cases(kind):
            with self.subTest(kind=kind, step=step, when=when):
                root, first, second = self.make_root(kind)
                stays, goes = (first, second) if kind == "install" else (second, first)
                before = snapshot(root)
                self.crash(root, second if kind == "install" else "", kind, step, when)
                autostart, said = self.next_start(root)
                self.assertFalse((root / switch.JOURNAL).exists())
                self.assertFalse((root / switch.BACKUP).exists())
                current = json.loads((root / "current.json").read_text("utf-8"))["current"]
                if when == "finish":  # every action was done: the switch is completed, not undone
                    self.assertIn("completed", said)
                    self.assertEqual(current, goes)
                    self.assertEqual(autostart, [])
                else:
                    self.assertIn("reverted", said)
                    self.assertEqual(current, stays)
                    after = snapshot(root)
                    # the recovery takes install.lock and leaves it, empty, as every install does: not state
                    if after.get(switch.LOCK) == hashlib.sha256(b"").hexdigest():
                        del after[switch.LOCK]
                    self.assertEqual(after, before, "the root is not what it was before the switch")
                    autostart_done = switch.STEPS.index(step) > switch.STEPS.index("autostart") or (
                        step == "autostart" and when == "after")
                    self.assertEqual(autostart, [stays] if autostart_done else [])
                self.assertEqual(self.verified(root), [])

    def test_an_install_that_dies_at_any_step_is_undone_or_completed_by_the_next_start(self):
        self.check_kind("install")

    def test_a_rollback_that_dies_at_any_step_is_undone_or_completed_by_the_next_start(self):
        self.check_kind("rollback")


if __name__ == "__main__":
    unittest.main()
