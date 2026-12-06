"""Stage 4 review round 1, packet A, fixes A1 to A3 (FIXES-round1.md; findings 1, 5, 6): switch.recover acts
only under install.lock and never while another process holds it; the journal records every root file as
backed_up (with its digest) or absent, a revert restores all or nothing and unlinks only what was absent,
a revert run twice, by two starts in turn or by two recovers at once leaves one revert's root; a journal
that fails the proof or names anything but a version or a root file of the switch is refused and nothing
changes; a failed autostart during a revert finishes the restores, leaves the autostart-pending marker
that tray, agent and install starts retry under the lock and cli and page never touch.

Every test here failed on the code before the fixes."""
from __future__ import annotations

import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import contextlib
import io
import json
import os
import shutil
import subprocess
import sys
import threading
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import test_install_4b_unit as fixtures  # noqa: E402  (the 4B root: a fake Python, real manifests)
from admin_page import proof  # noqa: E402
from install import layout, start, switch  # noqa: E402

RECOVER_CHILD = r'''
import os, sys
sys.path.insert(0, sys.argv[1])
from admin_page import proof
from install import switch
root = sys.argv[2]
real, inside = proof.prove, os.path.normcase(root)
proof.prove = lambda paths: [line for line in real(paths) if os.path.normcase(line).startswith(inside)]
switch.AUTOSTART = lambda root, name: None
try:
    print(switch.recover(root))
except switch.SwitchError as exc:
    print("refused", type(exc).__name__)
'''


def snapshot(root: Path) -> dict[str, str]:
    """Every file and folder of the root (relative path: SHA-256, or 'folder') but install.lock, which
    taking the lock creates and which cannot be read while another handle holds it."""
    found = {}
    for current, folders, files in os.walk(root):
        for item in folders:
            found[os.path.relpath(os.path.join(current, item), root)] = "folder"
        for item in files:
            if item == switch.LOCK:
                continue
            path = Path(current) / item
            found[os.path.relpath(path, root)] = start._sha256(path)
    return found


def make_home(case) -> tuple[Path, Path]:
    """A home folder and, under it, the installed root layout.root names (USERPROFILE set to the home)."""
    home = fixtures.temporary(case, "r1a-home-")
    root = home.joinpath(*layout.ROOT_PARTS)
    root.mkdir(parents=True)
    patcher = mock.patch.dict(os.environ, {"USERPROFILE": str(home)})
    patcher.start()
    case.addCleanup(patcher.stop)
    return home, root


class TwoVersions(unittest.TestCase):
    """A root with 1.0.0 current and a 1.1.0 partial ready to switch to; the proof real inside the root."""

    def setUp(self):
        self.home, self.root = make_home(self)
        real, inside = proof.prove, os.path.normcase(str(self.root))
        for patcher in (mock.patch.object(proof, "prove", side_effect=lambda paths: [
                line for line in real(paths) if os.path.normcase(line).startswith(inside)]),
                        mock.patch.object(switch, "AUTOSTART", lambda root, name: None)):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.python = fixtures.make_python(self.root)
        layout.write(self.root, "https://example.com/owner/brain.git")
        self.first = fixtures.make_partial(self.root, "1.0.0")
        switch.apply(self.root, self.first)
        self.second = fixtures.make_partial(self.root, "1.1.0", commit="b" * 40)

    def crash_at(self, step: str) -> dict:
        """switch.apply to 1.1.0 dying right after `step` was taken: the journal and the backup stay."""
        fail = mock.Mock(side_effect=RuntimeError("power cut"))
        real_record = switch._record

        def record(root, journal, recorded):
            real_record(root, journal, recorded)
            if recorded == step:
                raise RuntimeError("power cut before " + step)
        with mock.patch.object(switch, "_record", record), mock.patch.object(switch, "_revert", fail):
            with self.assertRaises(switch.SwitchError):
                switch.apply(self.root, self.second)
        journal = json.loads((self.root / switch.JOURNAL).read_text("utf-8"))
        self.assertEqual(journal["steps"][-1], step)
        return journal

    def current(self) -> str:
        return json.loads((self.root / "current.json").read_text("utf-8"))["current"]


class JournalTest(TwoVersions):
    def test_the_journal_records_every_root_file_as_backed_up_with_its_digest_or_absent(self):
        journal = self.crash_at("renamed")
        self.assertEqual(journal["format"], switch.FORMAT)
        files = journal["files"]
        self.assertEqual(set(files), set(switch.BACKED_UP))
        for name in ("start.py", "ROOT-MANIFEST.json", "current.json"):
            self.assertEqual(files[name]["state"], "backed_up", name)
            self.assertEqual(files[name]["sha256"], start._sha256(self.root / switch.BACKUP / name))
        self.assertEqual(files["start.previous.py"], {"state": "absent"})  # the first install had no start.py

    def test_a_truncated_backup_copy_is_never_restored_and_the_journal_stays(self):
        before = (self.root / "current.json").read_bytes()
        self.crash_at("current")  # every file moved; current.json not yet replaced
        copy = self.root / switch.BACKUP / "current.json"
        copy.write_bytes(copy.read_bytes()[:5])
        with self.assertRaises(switch.SwitchError) as caught:
            switch.recover(self.root)
        self.assertIn("does not match the digest", str(caught.exception))
        self.assertIn("by hand", str(caught.exception))
        self.assertEqual((self.root / "current.json").read_bytes(), before)
        self.assertTrue((self.root / switch.JOURNAL).exists())
        self.assertTrue((self.root / "start.py").exists(), "nothing is deleted when a copy is bad")

    def test_a_revert_cut_short_in_its_clean_up_is_finished_by_the_next_start_without_deleting_anything(self):
        before = snapshot(self.root)
        self.crash_at("start")
        real = shutil.rmtree

        def remove_then_die(path, *args, **kwargs):
            real(path, ignore_errors=True)
            raise OSError("killed inside the clean-up")
        with mock.patch.object(switch.shutil, "rmtree", remove_then_die):
            with self.assertRaises(OSError):
                switch.recover(self.root)
        self.assertFalse((self.root / switch.JOURNAL).exists(), "the journal goes before the backup")
        self.assertIsNone(switch.recover(self.root))
        self.assertEqual(snapshot(self.root), before)

    def test_a_finished_backup_without_a_journal_is_removed(self):
        (self.root / switch.BACKUP).mkdir()
        (self.root / switch.BACKUP / "current.json").write_text("{}", "utf-8")
        self.assertIsNone(switch.recover(self.root))
        self.assertFalse((self.root / switch.BACKUP).exists())

    def test_recover_twice_and_by_two_processes_at_once_leaves_the_root_of_one_revert(self):
        before = snapshot(self.root)
        self.crash_at("root-manifest")
        children = [subprocess.Popen([sys.executable, "-c", RECOVER_CHILD, str(SCRIPTS), str(self.root)],
                                     stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True) for _ in range(2)]
        results = sorted(child.communicate(timeout=120)[0].strip() for child in children)
        self.assertEqual(results, ["None", "reverted"], [child.stderr for child in children])
        self.assertEqual(snapshot(self.root), before)
        self.assertIsNone(switch.recover(self.root))
        self.assertEqual(snapshot(self.root), before)


class LockTest(TwoVersions):
    def hold(self):
        """install.lock held by secret_store.repo.repo_lock on another handle until release is set."""
        from secret_store.repo import repo_lock

        held, release = threading.Event(), threading.Event()

        def run():
            with repo_lock(self.root / switch.LOCK, timeout=5):
                held.set()
                release.wait(10)
        thread = threading.Thread(target=run, daemon=True)
        thread.start()
        held.wait(5)
        self.addCleanup(thread.join, 5)
        self.addCleanup(release.set)
        return release

    def test_a_held_lock_refuses_recover_after_the_wait_and_reverts_nothing(self):
        self.crash_at("start")
        after = snapshot(self.root)
        self.hold()
        with mock.patch.object(switch, "RECOVER_WAIT_SECONDS", 0.3):
            with self.assertRaises(switch.InstallRunning) as caught:
                switch.recover(self.root)
        self.assertIn("an install is running; start again when it finishes", str(caught.exception))
        self.assertEqual(snapshot(self.root), after)

    def test_a_held_lock_stops_the_start_with_the_message(self):
        self.crash_at("start")
        self.hold()
        err = io.StringIO()
        with mock.patch.object(switch, "RECOVER_WAIT_SECONDS", 0.3), \
                mock.patch.object(start, "BOOT", lambda version: None), contextlib.redirect_stderr(err):
            self.assertEqual(start.main(["tray"], root=self.root), start.REFUSED)
        self.assertIn("an install is running; start again when it finishes", err.getvalue())
        self.assertTrue((self.root / switch.JOURNAL).exists())

    def test_without_a_journal_or_backup_no_lock_is_taken(self):
        self.hold()
        with mock.patch.object(switch, "RECOVER_WAIT_SECONDS", 0.3), \
                mock.patch.object(switch, "hold_lock", side_effect=AssertionError("locked")):
            self.assertIsNone(switch.recover(self.root))

    def test_a_caller_holding_the_lock_passes_lock_held(self):
        self.crash_at("start")
        with switch.hold_lock(self.root, 1.0):
            with mock.patch.object(switch, "RECOVER_WAIT_SECONDS", 0.2):
                self.assertEqual(switch.recover(self.root, lock_held=True), "reverted")
        self.assertEqual(self.current(), self.first)

    def test_the_start_boots_again_when_current_changed_while_it_waited(self):
        """An install finished while this start waited for the lock: current.json names 1.1.0 now."""
        booted = []
        order = [self.first, self.second]

        def recover(root, **_):
            switch.apply(self.root, self.second)  # the other install's switch, finished before our turn
            return None
        with mock.patch.object(start, "BOOT", lambda version: booted.append(version.name)), \
                mock.patch.object(switch, "recover", recover), \
                mock.patch.object(start, "check_interpreter", return_value=["stop here"]), mock.patch("sys.stderr"):
            self.assertEqual(start.main(["agent"], root=self.root), start.REFUSED)
        self.assertEqual(booted, order)


class PlantedJournalTest(TwoVersions):
    def plant(self, **fields) -> dict:
        journal = {"files": {}, "format": switch.FORMAT, "from": self.first, "kind": "install",
                   "steps": ["backup", "renamed"], "to": self.second}
        journal.update(fields)
        (self.root / switch.JOURNAL).write_text(json.dumps(journal), "utf-8")
        return journal

    def assertRefusedUnchanged(self, fragment: str):
        before = snapshot(self.root)
        with self.assertRaises(switch.SwitchError) as caught:
            switch.recover(self.root)
        self.assertIn(fragment, str(caught.exception))
        self.assertIn("by hand", str(caught.exception))
        self.assertEqual(snapshot(self.root), before)

    def test_a_version_name_with_path_parts_is_refused_and_nothing_moves(self):
        planted = self.root / "versions" / self.second.replace("1.1.0", "..\\..\\x")
        self.plant(to="..\\..\\x-bbbbbbbbbbbb")
        self.assertRefusedUnchanged("not a version name")
        self.assertFalse(planted.exists())
        self.plant(**{"from": "C:\\other\\1.0.0-aaaaaaaaaaaa"})
        self.assertRefusedUnchanged("not a version name")

    def test_a_file_name_outside_the_switch_set_or_an_unknown_format_is_refused(self):
        self.plant(files={"config\\layout.json": {"state": "absent"}}, steps=["backup", "renamed", "start"])
        self.assertRefusedUnchanged("not a root file the switch writes")
        self.plant(format=2)
        self.assertRefusedUnchanged("format")
        self.plant(steps=["backup", "evil"])
        self.assertRefusedUnchanged("steps")

    def test_a_failed_proof_of_the_root_or_the_journal_is_refused_before_the_journal_is_read(self):
        self.plant()
        with mock.patch.object(proof, "prove", return_value=[f"{self.root / switch.JOURNAL}: Modify for Users"]) \
                as prove, mock.patch.object(switch, "_read_journal", side_effect=AssertionError("read")):
            self.assertRefusedUnchanged("Modify for Users")
        proved = {os.path.normcase(str(p)) for p in prove.call_args.args[0]}
        self.assertEqual(proved, {os.path.normcase(str(self.root)), os.path.normcase(str(self.root / switch.JOURNAL))})

    def test_the_start_refuses_the_planted_journal_and_status_still_runs(self):
        self.plant(to="..\\..\\x-bbbbbbbbbbbb")
        err = io.StringIO()
        with mock.patch.object(start, "BOOT", lambda version: None), contextlib.redirect_stderr(err):
            self.assertEqual(start.main(["tray"], root=self.root), start.REFUSED)
        self.assertIn("by hand", err.getvalue())
        self.assertTrue((self.root / switch.JOURNAL).exists())
        out = io.StringIO()
        with mock.patch.object(start, "BOOT", lambda version: None), contextlib.redirect_stdout(out):
            self.assertEqual(start.main(["status"], root=self.root), 0)
        self.assertIn("unfinished switch", out.getvalue())
        self.assertTrue((self.root / switch.JOURNAL).exists(), "status recovers nothing")

    def test_the_boot_never_uses_a_journal_name_outside_the_version_pattern(self):
        self.assertIsNone(start._version_name("..\\..\\x-bbbbbbbbbbbb"))
        self.assertIsNone(start._version_name("C:\\x\\1.0.0-aaaaaaaaaaaa"))
        self.assertEqual(start._version_name(self.first), self.first)
        self.plant(to="..\\..\\x-bbbbbbbbbbbb")
        self.assertEqual(start.boot_version(self.root), self.root / "versions" / self.first)


class AutostartTest(TwoVersions):
    def test_a_failed_autostart_during_the_revert_finishes_the_restores_and_leaves_the_marker(self):
        before = snapshot(self.root)
        self.crash_at("root-manifest")
        warnings = []
        with mock.patch.object(switch, "AUTOSTART", mock.Mock(side_effect=subprocess.TimeoutExpired("ps", 120))):
            self.assertEqual(switch.recover(self.root, warn=warnings.append), "reverted")
        self.assertFalse((self.root / switch.JOURNAL).exists())
        self.assertFalse((self.root / switch.BACKUP).exists())
        self.assertTrue(switch.autostart_pending(self.root))
        marker = json.loads((self.root / switch.AUTOSTART_PENDING).read_text("utf-8"))
        self.assertEqual(marker["version"], self.first)
        self.assertEqual(len(warnings), 1)
        self.assertIn("retries it", warnings[0])
        (self.root / switch.AUTOSTART_PENDING).unlink()
        self.assertEqual(snapshot(self.root), before)

    def test_retry_autostart_registers_the_current_version_and_removes_the_marker(self):
        switch.mark_autostart_pending(self.root, self.first, "TimeoutExpired")
        registered = []
        with mock.patch.object(switch, "AUTOSTART", lambda root, name: registered.append(name)):
            self.assertEqual(switch.retry_autostart(self.root), "retried")
        self.assertEqual(registered, [self.first])
        self.assertFalse(switch.autostart_pending(self.root))
        self.assertIsNone(switch.retry_autostart(self.root))
        switch.mark_autostart_pending(self.root, self.first, "again")
        with mock.patch.object(switch, "AUTOSTART", mock.Mock(side_effect=OSError("no powershell"))):
            self.assertIn("no powershell", switch.retry_autostart(self.root))
        self.assertTrue(switch.autostart_pending(self.root))

    def run_main(self, argv):
        registered = []
        patches = [mock.patch.object(start, "BOOT", lambda version: None),
                   mock.patch.object(start, "check_interpreter", return_value=[]),
                   mock.patch.object(start, "verify", return_value=[]),
                   mock.patch.object(start, "set_path", lambda version, python: None),
                   mock.patch.object(start, "admit_tools", return_value={"git_environment": {}}),
                   mock.patch.object(start, "install", return_value=None),
                   mock.patch.object(start, "RUN_ENTRY", lambda command, args: 0),
                   mock.patch.object(switch, "AUTOSTART", lambda root, name: registered.append(name)),
                   mock.patch("sys.stderr")]
        with contextlib.ExitStack() as stack:
            for patcher in patches:
                stack.enter_context(patcher)
            start.main(argv, root=self.root)
        return registered

    def test_tray_agent_and_install_starts_retry_the_marker_under_the_lock_but_cli_and_page_never(self):
        for entry in (["cli", "vaultctl", "status"], ["page"], ["tray"]):
            switch.mark_autostart_pending(self.root, self.first, "x")
            self.assertEqual(self.run_main(entry), [], entry)
            self.assertTrue(switch.autostart_pending(self.root), entry)
        for entry in (["agent"], ["install"]):
            switch.mark_autostart_pending(self.root, self.first, "x")
            self.assertEqual(self.run_main(entry), [self.first], entry)
            self.assertFalse(switch.autostart_pending(self.root), entry)

    def test_the_retry_is_skipped_while_another_process_holds_the_lock(self):
        from secret_store.repo import repo_lock

        switch.mark_autostart_pending(self.root, self.first, "x")
        with repo_lock(self.root / switch.LOCK, timeout=5):
            self.assertEqual(self.run_main(["agent"]), [])
        self.assertTrue(switch.autostart_pending(self.root))


if __name__ == "__main__":
    unittest.main()
