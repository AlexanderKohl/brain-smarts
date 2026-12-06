"""Stage 4 review round 2, packet R, fixes R1 to R6 (FIXES-round2.md as changed by PAPER-CHECK-round2.md;
findings M1, M2, L6, L7, L8, L10): a current copy that fails its boot is refused with the rollback command,
also as a child under -I, and a root with nothing to go back to says so; rollback boots previous first
whether or not current is intact, status keeps current first; a revert runs a version's
install_vault_agent_login.ps1 only when the script matches that version's manifest and passes the proof,
a switch whose autostart step succeeds removes the autostart-pending marker, and rollback retries no
autostart; the autostart retry moves from the start's tray entry to the tray's _after_start, under
install.lock, on a worker thread, telling the owner only when it fails, and the PowerShell runs without a
console window; rollback admits no tools; a clean-up that fails after current.json is written leaves the
switch made, the next start completes it, and the hand-over's go-back completes such a journal first.

Every test here failed on the code before the fixes."""
from __future__ import annotations

import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import contextlib
import io
import json
import os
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
import test_r1_a_start as start_fixtures  # noqa: E402  (Installed: 1.0.0 then 1.1.0 by the real switch)
import agent_update  # noqa: E402
from admin_page import proof  # noqa: E402
from install import manifest, prune, start, switch  # noqa: E402

AUTOSTART_SCRIPT = Path("skill") / "scripts" / "install_vault_agent_login.ps1"


def add_autostart_script(root: Path, name: str, text: str = "param($PythonExe, $Root)\n") -> Path:
    """Give versions\\<name> the autostart script the export always holds, and record it in its manifest."""
    version = root / "versions" / name
    recorded = manifest.read(version)
    script = version / AUTOSTART_SCRIPT
    script.write_text(text, "utf-8")
    manifest.write(version, version=recorded.get("version"), commit=recorded.get("commit"),
                   python=root / "python" / recorded["python"]["name"], start=version.joinpath(*start.VERSION_START))
    return script


# The root's start.py as a child with -I -B on the 4B fixture root (whose python.exe is bytes): the very start.py the
# root holds is loaded, sys.executable stands in for the fixture's Python in check_interpreter, the proof is read
# inside the root, the entry and the tools are stubs. Round 3 kept this script until round 6 moved the row tests onto
# the real root (tests/real_root.py); this one test of round 2 keeps it, since it is about the refusal's text alone.
CHILD = r'''
import importlib.util, os, sys
scripts, root, script = sys.argv[1], sys.argv[2], sys.argv[3]
command = sys.argv[4:]
sys.path.append(scripts)  # the fixture copies hold the boot modules only: secret_store and the like come from here
spec = importlib.util.spec_from_file_location("running_start", script)
module = importlib.util.module_from_spec(spec)
sys.modules["running_start"] = module
spec.loader.exec_module(module)
inside = os.path.normcase(root)
real_boot = module.BOOT

def boot(version):
    real_boot(version)
    import install
    from admin_page import proof
    from install import switch
    for name in ("mirror", "source"):  # verify imports them; the fixture copies hold the boot modules only
        spec = importlib.util.spec_from_file_location(f"install.{name}", os.path.join(scripts, "install", name + ".py"))
        loaded = importlib.util.module_from_spec(spec)
        sys.modules[f"install.{name}"] = loaded
        spec.loader.exec_module(loaded)
        setattr(install, name, loaded)
    real = proof.prove
    proof.prove = lambda paths: [line for line in real(paths) if os.path.normcase(line).startswith(inside)]
    switch.AUTOSTART = lambda root, name: None
module.BOOT = boot
real_check = module.check_interpreter

def check_interpreter(root, name, **kw):  # the fixture's python.exe is bytes: this interpreter stands in
    from install import switch
    modules = [name for name in sys.modules if name != "site"]  # a private Python has no site; this one has
    return real_check(root, name, executable=str(switch.python_of(root, name) / "python.exe"), modules=modules, **kw)
module.check_interpreter = check_interpreter
module.confirm_window = lambda offer, **options: True
module.set_path = lambda version, python: None
module.admit_tools = lambda root: {"git_environment": {}}
module.RUN_ENTRY = lambda command, args: print("entry", command, *args) or 0
code = module.main(command, root=root)
print("exit", code)
sys.exit(code)
'''


def run_child(script: str, *args: str) -> tuple[int, str]:
    done = subprocess.run([sys.executable, "-I", "-B", "-c", script, str(SCRIPTS), *map(str, args)], capture_output=True,
                          text=True, stdin=subprocess.DEVNULL, timeout=300, env=dict(os.environ))
    return done.returncode, done.stdout + done.stderr


class RefusalTest(start_fixtures.Installed):
    """R1 (M1): the refusal of a current copy that fails its boot names the way back."""

    def test_a_failing_current_run_as_a_child_under_isolation_prints_the_rollback_command(self):
        self.break_current()
        # The proof is read inside the root (round 3, T2): unpatched, previous fails it on the ancestors of the
        # temporary root and the table's no-copy-starts row is printed, which is right (the go-back would fail too).
        code, out = run_child(CHILD, self.root, self.root / "start.py", "agent")
        done = subprocess.CompletedProcess([], code, out, out)
        self.assertEqual(done.returncode, start.REFUSED, done.stderr)
        expected = (f"{self.python / 'python.exe'} -I -B "
                    f"{self.root.joinpath('versions', self.first, *start.VERSION_START)} rollback")
        self.assertIn(expected, done.stderr)
        self.assertNotIn("Traceback", done.stderr)
        self.assertNotIn("start.py status", done.stderr, "status names no command")

    def test_without_a_previous_copy_the_refusal_says_nothing_is_there_to_go_back_to(self):
        self.break_current()
        (self.root / "current.json").write_text(json.dumps({"current": self.second, "previous": None}), "utf-8")
        code, calls, err = self.run_main(["agent"])
        self.assertEqual(code, start.REFUSED)
        self.assertIn("nothing is there to go back to", err)
        self.assertIn("first.py", err)
        self.assertNotIn("rollback", err)
        self.assertNotIn("status", err)

    def test_when_previous_fails_its_boot_too_the_first_refusal_is_printed_alone(self):
        self.break_current()
        path = self.root / "versions" / self.first / "skill" / "scripts" / "install" / "layout.py"
        path.write_bytes(path.read_bytes() + b"#")
        code, calls, err = self.run_main(["agent"])
        self.assertEqual(code, start.REFUSED)
        self.assertEqual(err.count("The credential skill does not start:"), 1)
        self.assertIn(f"{self.first} fails too", err)
        self.assertIn("first.py", err)
        self.assertNotIn("Go back", err)
        self.assertNotIn("status", err)


class BootOrderTest(start_fixtures.Installed):
    """R2 (M2): rollback boots previous first; status keeps current first."""

    def test_rollback_boots_previous_first_with_an_intact_current(self):
        self.assertEqual(start.boot_problems(self.root / "versions" / self.second), [])
        self.assertEqual(start.boot_version(self.root, previous_first=True), self.root / "versions" / self.first)
        self.assertEqual(start.boot_version(self.root, fallback=True), self.root / "versions" / self.second,
                         "status keeps current first")
        code, calls, err = self.run_main(["rollback"])
        self.assertEqual(code, 0, err)
        self.assertEqual(calls[0], ("boot", self.first))
        self.assertEqual(self.current(), (self.first, self.second))

    def test_rollback_falls_back_to_current_when_previous_fails_its_boot(self):
        path = self.root / "versions" / self.first / "skill" / "scripts" / "install" / "layout.py"
        path.write_bytes(path.read_bytes() + b"#")
        self.assertEqual(start.boot_version(self.root, previous_first=True), self.root / "versions" / self.second)


class RevertAutostartTest(start_fixtures.Installed):
    """R3 (L6): the autostart script of a revert runs only when it matches the version's manifest."""

    def crash_switching_back(self) -> None:
        """switch.rollback to 1.0.0 dying right after the autostart step: the journal and the backup stay."""
        real_record = switch._record

        def record(root, journal, recorded):
            real_record(root, journal, recorded)
            if recorded == "root-manifest":
                raise RuntimeError("power cut")
        with mock.patch.object(switch, "_record", record), mock.patch.object(switch, "_revert", side_effect=RuntimeError("x")):
            with self.assertRaises(switch.SwitchError):
                switch.rollback(self.root)
        self.assertTrue((self.root / switch.JOURNAL).exists())

    def recover(self) -> tuple[list[str], list[str]]:
        registered, warnings = [], []
        with mock.patch.object(switch, "AUTOSTART", lambda root, name: registered.append(name)):
            self.assertEqual(switch.recover(self.root, warn=warnings.append), "reverted")
        return registered, warnings

    def test_a_revert_runs_the_script_only_when_it_matches_the_manifest_and_the_proof(self):
        (self.root / "versions" / self.second / AUTOSTART_SCRIPT).unlink()  # the fixture now holds one; 1.1.0 (from) has none
        self.crash_switching_back()
        registered, warnings = self.recover()
        self.assertEqual(registered, [])
        self.assertTrue(switch.autostart_pending(self.root))
        self.assertIn("install_vault_agent_login.ps1: it is missing", warnings[0])
        (self.root / switch.AUTOSTART_PENDING).unlink()
        script = add_autostart_script(self.root, self.second)
        self.crash_switching_back()
        registered, warnings = self.recover()
        self.assertEqual((registered, warnings), ([self.second], []))
        self.assertFalse(switch.autostart_pending(self.root))
        script.write_text("param($PythonExe, $Root)\nStart-Process planted.exe\n", "utf-8")
        self.crash_switching_back()
        registered, warnings = self.recover()
        self.assertEqual(registered, [])
        self.assertTrue(switch.autostart_pending(self.root))
        self.assertEqual(self.current(), (self.second, self.first), "the restores are finished all the same")

    def test_a_failed_proof_of_the_script_or_the_manifest_writes_the_marker(self):
        add_autostart_script(self.root, self.second)
        self.crash_switching_back()
        real = proof.prove
        script = os.path.normcase(str(self.root / "versions" / self.second / AUTOSTART_SCRIPT))

        def prove(paths):
            problems = real(paths)
            if any(os.path.normcase(str(p)) == script for p in paths):
                problems.append(f"{script}: Modify for Users. Repair: remove it")
            return problems
        with mock.patch.object(proof, "prove", prove):
            registered, warnings = self.recover()
        self.assertEqual(registered, [])
        self.assertTrue(switch.autostart_pending(self.root))
        self.assertIn("Modify for Users", json.loads((self.root / switch.AUTOSTART_PENDING).read_text("utf-8"))["why"])

    def test_a_switch_whose_autostart_step_succeeds_removes_the_marker(self):
        switch.mark_autostart_pending(self.root, self.second, "TimeoutExpired")
        switch.rollback(self.root)
        self.assertEqual(self.current(), (self.first, self.second))
        self.assertFalse(switch.autostart_pending(self.root))

    def test_rollback_retries_no_autostart(self):
        switch.mark_autostart_pending(self.root, self.second, "TimeoutExpired")
        with mock.patch.object(switch, "retry_autostart") as retry:
            code, calls, err = self.run_main(["rollback"])
        self.assertEqual(code, 0, err)
        retry.assert_not_called()


class NoToolsTest(start_fixtures.Installed):
    """R5 (L8): going back runs no git, so no tool is admitted and a tool problem does not block it."""

    def test_rollback_admits_no_tools_and_a_tool_problem_does_not_block_it(self):
        code, calls, err = self.run_main(["rollback"])
        self.assertEqual(code, 0, err)
        self.assertNotIn("admit", [call[0] for call in calls])
        switch.rollback(self.root)  # 1.1.0 current again
        refused = mock.Mock(side_effect=start.Refused(["git: Modify for Users"]))
        code, calls, err = self.run_main(["rollback"], admit_tools=refused)
        self.assertEqual(code, 0, err)
        self.assertEqual(self.current(), (self.first, self.second))


class CleanUpTest(start_fixtures.Installed):
    """R6 (L10): a failed clean-up after current.json is written leaves the switch made."""

    def leave_journal(self) -> None:
        """switch.rollback to 1.0.0 whose clean-up fails: current.json names 1.0.0, the journal stays."""
        with mock.patch.object(switch, "_finish", side_effect=OSError("locked by a search indexer")):
            self.assertEqual(switch.rollback(self.root), self.first)
        self.assertEqual(self.current(), (self.first, self.second))
        self.assertTrue((self.root / switch.JOURNAL).exists())

    def test_apply_reports_the_switch_as_made_and_the_next_start_completes_the_clean_up(self):
        self.leave_journal()
        self.assertEqual(switch.recover(self.root), "completed")
        self.assertFalse((self.root / switch.JOURNAL).exists())
        self.assertFalse((self.root / switch.BACKUP).exists())
        self.assertEqual(self.current(), (self.first, self.second))

    def test_recover_warns_when_the_finished_journal_cannot_be_removed(self):
        self.leave_journal()
        warnings = []
        with mock.patch.object(switch, "_finish", side_effect=OSError("still locked")):
            self.assertEqual(switch.recover(self.root, warn=warnings.append), "completed")
        self.assertEqual(len(warnings), 1)
        self.assertIn("still locked", warnings[0])
        self.assertTrue((self.root / switch.JOURNAL).exists())
        code, calls, err = self.run_main(["agent"])
        self.assertEqual(code, 0, err)
        self.assertFalse((self.root / switch.JOURNAL).exists(), "the next start removes it")

    def test_the_hand_over_goes_back_when_the_journal_of_the_finished_switch_is_left(self):
        with mock.patch.object(switch, "_finish", side_effect=OSError("locked")):
            switch.apply(self.root, fixtures.make_partial(self.root, "1.2.0", commit="c" * 40))
        third = self.current()[0]
        self.assertTrue(third.startswith("1.2.0-"))
        self.assertTrue((self.root / switch.JOURNAL).exists())
        self.assertEqual(agent_update._rollback_locked(self.root), self.second)
        self.assertEqual(self.current(), (self.second, third))
        self.assertFalse((self.root / switch.JOURNAL).exists())


class StartEntryTest(start_fixtures.Installed):
    """R4 (L7): the start's tray entry retries no autostart; agent and install still do."""

    def retried_by(self, argv) -> list[str]:
        registered = []
        switch.mark_autostart_pending(self.root, self.second, "x")
        with mock.patch.object(switch, "AUTOSTART", lambda root, name: registered.append(name)), \
                mock.patch.object(start, "install", return_value=None):
            code, calls, err = self.run_main(argv, admit_tools=lambda root: {"git_environment": {}})
        self.assertEqual(code, 0 if argv != ["install"] else start.UNCHANGED, err)
        return registered

    def test_the_tray_entry_retries_no_autostart_but_agent_and_install_do(self):
        self.assertEqual(self.retried_by(["tray"]), [])
        self.assertTrue(switch.autostart_pending(self.root))
        self.assertEqual(self.retried_by(["agent"]), [self.second])
        self.assertEqual(self.retried_by(["install"]), [self.second])

    def test_the_autostart_powershell_runs_without_a_console_window(self):
        with mock.patch.object(switch.subprocess, "run", return_value=mock.Mock(returncode=0, stderr=b"")) as run:
            switch._autostart(self.root, self.second)
        flags = run.call_args.kwargs.get("creationflags", 0)
        self.assertTrue(flags & subprocess.CREATE_NO_WINDOW, run.call_args.kwargs)
        self.assertIn(str(self.root / "versions" / self.second / AUTOSTART_SCRIPT), run.call_args.args[0])


@unittest.skipUnless(sys.platform == "win32", "the tray is a Windows program")
class TrayRetryTest(unittest.TestCase):
    """R4 (L7): the tray retries the marker after its agent runs, under install.lock, on a worker thread."""

    def setUp(self):
        import vault_tray

        self.vault_tray = vault_tray
        self.root = fixtures.temporary(self, "r2r-tray-")
        fixtures.make_python(self.root)
        self.name = "1.1.0-bbbbbbbbbbbb"
        folder = self.root / "versions" / self.name
        folder.mkdir(parents=True)
        manifest.write(folder, version="1.1.0", commit="b" * 40, python=self.root / "python" / "3.13.7")
        (self.root / "current.json").write_text(json.dumps({"current": self.name, "previous": None}), "utf-8")
        self.said, self.logged = [], []
        app = vault_tray.VaultTrayApp.__new__(vault_tray.VaultTrayApp)
        app._stop, app._switching, app._worker, app._icon, app._watcher = threading.Event(), threading.Lock(), None, None, None
        app._autostart_thread, app._root, app.relaunch_args = None, self.root, []
        app._notify = self.said.append
        app.agent = mock.Mock()
        app.agent._store = object()
        self.app = app
        for patcher in (mock.patch.object(vault_tray, "log_tray", self.logged.append),
                        mock.patch.object(prune, "prune", return_value=[])):
            patcher.start()
            self.addCleanup(patcher.stop)

    def after_start(self) -> None:
        self.app._after_start()
        thread = self.app._autostart_thread
        if thread is not None:
            thread.join(timeout=30)
            self.assertFalse(thread.is_alive())

    def test_the_marker_is_retried_under_the_lock_on_a_worker_thread_and_nothing_is_said_on_success(self):
        from secret_store.errors import SecretStoreError
        from secret_store.repo import repo_lock

        switch.mark_autostart_pending(self.root, self.name, "TimeoutExpired")
        release, seen = threading.Event(), {}

        def autostart(root, name):
            seen["thread"] = threading.current_thread().name
            try:
                with repo_lock(root / switch.LOCK, timeout=0.2):
                    seen["lock"] = "free"
            except SecretStoreError:
                seen["lock"] = "held"
            release.wait(30)
        with mock.patch.object(switch, "AUTOSTART", autostart):
            self.app._after_start()
            thread = self.app._autostart_thread
            self.assertIsNotNone(thread)
            self.assertTrue(thread.is_alive(), "the retry runs on a worker thread, not before the icon")
            self.assertIsNot(thread, threading.current_thread())
            release.set()
            thread.join(timeout=30)
        self.assertEqual(seen["lock"], "held", "the retry runs under install.lock")
        self.assertFalse(switch.autostart_pending(self.root))
        self.assertEqual(self.said, [], "nothing is said when the retry succeeds")

    def test_a_failed_retry_is_said_once_and_the_marker_stays(self):
        switch.mark_autostart_pending(self.root, self.name, "TimeoutExpired")
        with mock.patch.object(switch, "AUTOSTART", mock.Mock(side_effect=OSError("no powershell"))):
            self.after_start()
        self.assertEqual(len(self.said), 1)
        self.assertIn("autostart could not be rewritten", self.said[0])
        self.assertIn("no powershell", self.said[0])
        self.assertTrue(switch.autostart_pending(self.root))

    def test_without_a_marker_no_thread_starts_and_a_held_lock_leaves_the_retry_to_the_next_start(self):
        from secret_store.repo import repo_lock

        self.after_start()
        self.assertIsNone(self.app._autostart_thread)
        switch.mark_autostart_pending(self.root, self.name, "x")
        with mock.patch.object(switch, "AUTOSTART", mock.Mock()) as autostart, repo_lock(self.root / switch.LOCK, timeout=5):
            self.after_start()
        autostart.assert_not_called()
        self.assertTrue(switch.autostart_pending(self.root))
        self.assertEqual(self.said, [])


if __name__ == "__main__":
    unittest.main()
