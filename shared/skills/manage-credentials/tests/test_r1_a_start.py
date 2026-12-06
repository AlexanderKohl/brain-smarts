"""Stage 4 review round 1, packet A, fixes A4 to A7 (FIXES-round1.md; findings 2, 8, 11, 12): start.py
rollback and status run when the current copy fails (booted from previous, previous verified, on previous's
own Python and start.py, which the refusal and agent_update.go_back name); start.py never prunes, the tray
does once its agent's state file exists, reading tray-state.json before it writes it and keeping the version
the tray before it named, with its Python, and nothing when that file is absent or malformed; the start
proof covers the mirror, the clones and the data folder and is repeated once; the start refuses when its
own root is not layout.root(os.environ); a refusal under pythonw is written to the tray's log.

Every test here failed on the code before the fixes."""
from __future__ import annotations

import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import contextlib
import io
import json
import os
import sys
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import test_install_4b_unit as fixtures  # noqa: E402  (the 4B root: a fake Python, real manifests)
from test_r1_a_recovery import make_home  # noqa: E402
import agent_update  # noqa: E402
from admin_page import proof  # noqa: E402
from install import layout, manifest, prune, start, switch  # noqa: E402


class Installed(unittest.TestCase):
    """1.0.0 then 1.1.0 installed by the real switch, 1.1.0 current; the proof real inside the root."""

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
        switch.apply(self.root, self.second)

    def break_current(self):
        """1.1.0 fails its boot check and its verification: one byte of a boot module changed."""
        path = self.root / "versions" / self.second / "skill" / "scripts" / "install" / "switch.py"
        path.write_bytes(path.read_bytes() + b"#")
        self.assertTrue(start.boot_problems(self.root / "versions" / self.second))

    def run_main(self, argv, **patches):
        calls, err = [], io.StringIO()
        stack = contextlib.ExitStack()
        stack.enter_context(mock.patch.object(start, "BOOT", lambda version: calls.append(("boot", version.name))))
        stack.enter_context(mock.patch.object(start, "check_interpreter", side_effect=lambda root, name, **kw: calls.append(
            ("interpreter", name, str(kw.get("script") or ""))) or []))
        stack.enter_context(mock.patch.object(start, "set_path", lambda version, python: calls.append(("path", version.name))))
        stack.enter_context(mock.patch.object(start, "admit_tools", side_effect=lambda root: calls.append(("admit",)) or {}))
        stack.enter_context(mock.patch.object(start, "confirm_window", return_value=True))
        stack.enter_context(mock.patch.object(start, "RUN_ENTRY", side_effect=lambda command, args: calls.append(("run", command)) or 0))
        stack.enter_context(contextlib.redirect_stderr(err))
        stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
        for target, value in patches.items():
            stack.enter_context(mock.patch.object(start, target, value))
        with stack:
            code = start.main(argv, root=self.root)
        return code, calls, err.getvalue()

    def current(self) -> tuple[str | None, str | None]:
        data = json.loads((self.root / "current.json").read_text("utf-8"))
        return data.get("current"), data.get("previous")


class RollbackTest(Installed):
    def test_rollback_runs_when_the_current_copy_fails_booting_from_previous(self):
        self.break_current()
        code, calls, err = self.run_main(["rollback"])
        self.assertEqual(code, 0, err)
        self.assertEqual(self.current(), (self.first, self.second))
        kinds = [call[0] for call in calls]
        self.assertEqual(kinds, ["boot", "interpreter", "path"])
        self.assertEqual(calls[0], ("boot", self.first))
        own = str(self.root.joinpath("versions", self.first, *start.VERSION_START))
        self.assertEqual(calls[1], ("interpreter", self.first, own), "previous's own Python and start.py")
        self.assertEqual(calls[2], ("path", self.first))

    def test_rollback_refuses_when_previous_fails_too(self):
        self.break_current()
        path = self.root / "versions" / self.first / "site-packages" / "dependency.py"
        path.write_text("VALUE = 2\n", "utf-8")
        code, calls, err = self.run_main(["rollback"])
        self.assertEqual(code, start.REFUSED)
        self.assertIn(f"{self.first} does not verify", err)
        self.assertEqual(self.current(), (self.second, self.first))
        self.assertNotIn("path", [call[0] for call in calls])

    def test_an_ordinary_start_with_a_failing_current_refuses_and_names_previous_python_and_start(self):
        self.break_current()
        code, calls, err = self.run_main(["agent"])
        self.assertEqual(code, start.REFUSED)
        self.assertNotIn("run", [call[0] for call in calls])
        self.assertEqual(self.current(), (self.second, self.first))
        expected = (f"{self.python / 'python.exe'} -I -B "
                    f"{self.root.joinpath('versions', self.first, *start.VERSION_START)} rollback")
        self.assertIn(expected, err)
        self.assertNotIn(f"-I -B {self.root / 'start.py'} rollback", err, "the root's start.py is unverified then")

    def test_status_runs_when_the_current_copy_fails(self):
        self.break_current()
        out = io.StringIO()
        with mock.patch.object(start, "BOOT", lambda version: None), contextlib.redirect_stdout(out):
            self.assertEqual(start.main(["status"], root=self.root), 0)
        self.assertIn(f"{self.first}: verifies", out.getvalue())
        self.assertIn(f"{self.second}: does not verify", out.getvalue())
        self.assertEqual(start.boot_version(self.root, fallback=True), self.root / "versions" / self.first)
        with self.assertRaises(start.Refused):
            start.boot_version(self.root)

    def test_go_back_runs_previous_python_on_previous_start_py(self):
        command = agent_update.go_back_command(self.root)
        self.assertEqual(command, [str(self.python / "python.exe"), "-I", "-B",
                                   str(self.root / "versions" / self.first / switch.VERSION_START), "rollback"])
        import child_process

        with mock.patch.object(child_process, "run", return_value=SimpleNamespace(returncode=0, stdout="", stderr="")) as run:
            self.assertEqual(agent_update.go_back(self.root), (True, ""))
        self.assertEqual(run.call_args.args[0], command)
        (self.root / "current.json").write_text(json.dumps({"current": self.second, "previous": None}), "utf-8")
        ok, why = agent_update.go_back(self.root)
        self.assertFalse(ok)
        self.assertIn("no previous", why)


class RootTest(Installed):
    def test_a_start_py_outside_the_root_of_this_sign_in_refuses(self):
        other = fixtures.temporary(self, "r1a-other-")
        with mock.patch.dict(os.environ, {"USERPROFILE": str(other)}):
            code, calls, err = self.run_main(["agent"])
        self.assertEqual(code, start.REFUSED)
        self.assertIn("not in the installed root of this sign-in", err)
        self.assertIn(str(other.joinpath(*layout.ROOT_PARTS, "start.py")), err)
        self.assertEqual([call[0] for call in calls], ["boot"])
        code, calls, err = self.run_main(["agent"])
        self.assertEqual(code, 0, err)
        self.assertEqual(calls[-1], ("run", "agent"))

    def test_a_refusal_under_pythonw_is_written_to_the_tray_log(self):
        self.break_current()
        log = self.home / ".portable-ai-brain" / "vault-agent" / "tray.log"
        with mock.patch.object(sys, "stderr", None), mock.patch.object(start, "BOOT", lambda version: None):
            self.assertEqual(start.main(["tray"], root=self.root), start.REFUSED)
        text = log.read_text("utf-8")
        self.assertIn("start.py: The credential skill does not start:", text)
        self.assertIn("rollback", text)


class ProofTest(Installed):
    def test_the_proof_covers_the_mirror_refs_packed_refs_objects_folder_clones_and_data(self):
        mirror = self.root / layout.MIRROR
        (mirror / "refs" / "remotes" / "origin").mkdir(parents=True)
        (mirror / "refs" / "remotes" / "origin" / "main").write_text("a" * 40 + "\n", "utf-8")
        (mirror / "objects" / "ab").mkdir(parents=True)
        (mirror / "objects" / "ab" / "cdef").write_bytes(b"object")
        places = layout.paths(self.root)
        for clone in (places.personal_clone, places.team_clone):
            (clone / ".git").mkdir(parents=True)
            (clone / ".git" / "config").write_text("[core]\n", "utf-8")
        places.vault_data.mkdir()
        (places.vault_data / "token-relay.json").write_text("{}", "utf-8")
        (places.vault_data / "other.txt").write_text("x", "utf-8")
        proved = {os.path.normcase(str(p)) for p in start.proof_paths(self.root, self.root / "versions" / self.second,
                                                                       self.python)}

        def assertProved(path, expected=True):
            self.assertEqual(os.path.normcase(str(path)) in proved, expected, path)
        for path in (mirror, mirror / "refs", mirror / "refs" / "remotes" / "origin" / "main", mirror / "objects",
                     places.personal_clone, places.personal_clone / ".git", places.team_clone, places.vault_data,
                     places.vault_data / "token-relay.json"):
            assertProved(path)
        for path in (mirror / "packed-refs", mirror / "objects" / "ab" / "cdef", places.relay_clone,
                     places.vault_data / "other.txt", places.personal_clone / ".git" / "config"):
            assertProved(path, False)
        (mirror / "packed-refs").write_text("# pack-refs\n", "utf-8")
        proved = {os.path.normcase(str(p)) for p in start.proof_paths(self.root, self.root / "versions" / self.second,
                                                                       self.python)}
        assertProved(mirror / "packed-refs")
        self.assertEqual(start.verify(self.root), [])

    def test_a_file_replaced_mid_proof_is_proved_again_once(self):
        answers = [["X: it does not exist. Repair: create it"], []]
        with mock.patch.object(proof, "prove", side_effect=lambda paths: answers.pop(0)) as prove:
            self.assertEqual(start.verify(self.root), [])
        self.assertEqual(prove.call_count, 2)
        answers = [["X: Modify for Users"], ["X: Modify for Users"], []]
        with mock.patch.object(proof, "prove", side_effect=lambda paths: answers.pop(0)) as prove:
            self.assertEqual(start.verify(self.root), ["X: Modify for Users"])
        self.assertEqual(prove.call_count, 2)


class PruneTest(unittest.TestCase):
    def setUp(self):
        self.root = fixtures.temporary(self, "r1a-prune-")
        for python in ("3.12.1", "3.13.7", "3.14.0", "3.15.0"):
            fixtures.make_python(self.root, python)
        names = {"0.8.0-dddddddddddd": "3.15.0", "0.9.0-cccccccccccc": "3.12.1", "1.0.0-aaaaaaaaaaaa": "3.13.7",
                 "1.1.0-bbbbbbbbbbbb": "3.14.0"}
        for name, python in names.items():
            folder = self.root / "versions" / name
            folder.mkdir(parents=True)
            manifest.write(folder, python=self.root / "python" / python)
        (self.root / "current.json").write_text(json.dumps({"current": "1.1.0-bbbbbbbbbbbb",
                                                           "previous": "1.0.0-aaaaaaaaaaaa"}), "utf-8")

    def test_the_old_trays_version_and_its_python_are_kept(self):
        removed = prune.prune(self.root, locked=True, keep="0.9.0-cccccccccccc")
        self.assertEqual(sorted(path.name for path in removed), ["0.8.0-dddddddddddd", "3.15.0"])
        self.assertTrue((self.root / "versions" / "0.9.0-cccccccccccc").is_dir())
        self.assertTrue((self.root / "python" / "3.12.1").is_dir())

    def test_the_tray_state_file_names_the_version_or_nothing(self):
        self.assertIsNone(prune.tray_version(self.root))
        (self.root / prune.TRAY_STATE).write_text("{not json", "utf-8")
        self.assertIsNone(prune.tray_version(self.root))
        (self.root / prune.TRAY_STATE).write_text(json.dumps({"format": 1, "version": "..\\x"}), "utf-8")
        self.assertIsNone(prune.tray_version(self.root))
        (self.root / prune.TRAY_STATE).write_text(json.dumps({"format": 7, "version": "1.0.0-aaaaaaaaaaaa"}), "utf-8")
        self.assertIsNone(prune.tray_version(self.root))
        path = prune.write_tray_state(self.root, "1.1.0-bbbbbbbbbbbb", pid=4242)
        self.assertEqual(path, self.root / prune.TRAY_STATE)
        self.assertEqual(prune.tray_version(self.root), "1.1.0-bbbbbbbbbbbb")
        self.assertEqual(json.loads(path.read_text("utf-8"))["pid"], 4242)

    def test_start_py_prunes_nothing(self):
        home, root = make_home(self)
        fixtures.make_python(root)
        layout.write(root, "https://example.com/owner/brain.git")
        with mock.patch.object(switch, "AUTOSTART", lambda root, name: None):
            switch.apply(root, fixtures.make_partial(root, "1.0.0"))
        patches = [mock.patch.object(start, "BOOT", lambda version: None),
                   mock.patch.object(start, "check_interpreter", return_value=[]),
                   mock.patch.object(start, "verify", return_value=[]),
                   mock.patch.object(start, "set_path", lambda version, python: None),
                   mock.patch.object(start, "admit_tools", return_value={}),
                   mock.patch.object(start, "RUN_ENTRY", lambda command, args: 0),
                   mock.patch.object(prune, "prune"), mock.patch.object(prune, "plan"), mock.patch("sys.stderr")]
        with contextlib.ExitStack() as stack:
            pruned, planned = [stack.enter_context(patcher) for patcher in patches][6:8]
            for entry in (["tray"], ["agent"]):
                self.assertEqual(start.main(entry, root=root), 0)
        pruned.assert_not_called()
        planned.assert_not_called()


@unittest.skipUnless(sys.platform == "win32", "the tray is a Windows program")
class TrayPruneTest(unittest.TestCase):
    def setUp(self):
        import vault_tray

        self.vault_tray = vault_tray
        self.root = fixtures.temporary(self, "r1a-tray-")
        (self.root / "current.json").write_text(json.dumps({"current": "1.1.0-bbbbbbbbbbbb",
                                                           "previous": "1.0.0-aaaaaaaaaaaa"}), "utf-8")
        self.order, self.said = [], []
        app = vault_tray.VaultTrayApp.__new__(vault_tray.VaultTrayApp)
        app._stop, app._switching, app._worker, app._icon, app._watcher = threading.Event(), threading.Lock(), None, None, None
        app._root, app.relaunch_args = self.root, []
        app._notify = self.said.append
        app.agent = mock.Mock()
        app.agent._store = object()
        self.app = app
        patcher = mock.patch.object(vault_tray, "log_tray", lambda line: self.order.append(("log", line)))
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_tray_reads_the_state_file_before_it_writes_it_and_keeps_that_version(self):
        prune.write_tray_state(self.root, "0.9.0-cccccccccccc", pid=1)
        real = prune.tray_version

        def read(root):
            self.order.append(("read", real(root)))
            return real(root)
        with mock.patch.object(prune, "tray_version", read), \
                mock.patch.object(prune, "prune", side_effect=lambda root, **kw: self.order.append(("prune", kw)) or []):
            self.app._after_start()
        self.assertEqual(prune.tray_version(self.root), "1.1.0-bbbbbbbbbbbb", "this tray's own version is written")
        self.assertEqual(json.loads((self.root / prune.TRAY_STATE).read_text("utf-8"))["pid"], os.getpid())
        self.assertEqual(self.order, [("read", "0.9.0-cccccccccccc"), ("prune", {"keep": "0.9.0-cccccccccccc"})])

    def test_an_absent_or_malformed_state_file_prunes_nothing_and_is_still_written(self):
        with mock.patch.object(prune, "prune") as pruned:
            self.app._after_start()
        pruned.assert_not_called()
        self.assertEqual(prune.tray_version(self.root), "1.1.0-bbbbbbbbbbbb")
        (self.root / prune.TRAY_STATE).write_text("{malformed", "utf-8")
        with mock.patch.object(prune, "prune") as pruned:
            self.app._after_start()
        pruned.assert_not_called()
        self.assertEqual(prune.tray_version(self.root), "1.1.0-bbbbbbbbbbbb")

    def test_a_pending_autostart_is_reported(self):
        switch.mark_autostart_pending(self.root, "1.1.0-bbbbbbbbbbbb", "TimeoutExpired")
        with mock.patch.object(prune, "prune", return_value=[]):
            self.app._after_start()
        self.app._autostart_thread.join(30)
        self.assertEqual(len(self.said), 1)
        self.assertIn("autostart could not be rewritten", self.said[0])

    def test_run_prunes_only_after_the_agent_wrote_its_state_file(self):
        app = self.app
        app.pystray = mock.MagicMock()
        app.Image = app.ImageDraw = mock.MagicMock()
        patches = [mock.patch.object(self.vault_tray, "prepare_runtime_dir", lambda: None),
                   mock.patch.object(app, "_start_broker", lambda: self.order.append(("broker",))),
                   mock.patch.object(app, "_after_start", lambda: self.order.append(("after start",))),
                   mock.patch.object(app, "_watch_updates", lambda: None),
                   mock.patch.object(self.vault_tray, "_make_icon", lambda *a: None)]
        with contextlib.ExitStack() as stack:
            for patcher in patches:
                stack.enter_context(patcher)
            app.pystray.Icon.return_value.run.side_effect = lambda **kw: self.order.append(("icon run",))
            self.assertEqual(app.run(prompt_on_start=False), 0)
            self.assertEqual([step for step in self.order if step[0] != "log"],
                             [("broker",), ("after start",), ("icon run",)])
            self.order.clear()
            app._stop.clear()
            with mock.patch.object(app, "_start_broker", side_effect=self.vault_tray.CredentialError("did not start")), \
                    mock.patch.object(self.vault_tray, "_show_error", lambda message: None), \
                    mock.patch.object(self.vault_tray, "broker_available", lambda: False):
                app._another_agent = False
                self.assertEqual(app.run(prompt_on_start=False), 2)
        self.assertNotIn(("after start",), self.order, "a tray whose agent did not start prunes nothing")


if __name__ == "__main__":
    unittest.main()
