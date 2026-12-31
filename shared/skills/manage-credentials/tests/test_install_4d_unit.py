"""Packet 4D of Stage 4 (design credential-admin-stage-4.md 7, decision 7): the autostart and setup.

install_vault_agent_login.ps1 takes 4A's -PythonExe and -Root (the names switch._autostart passes),
points the shortcut and the logon task at <root>\\python\\<v>\\pythonw.exe -I -B <root>\\start.py tray
with the root as the working folder, finds the current version's Python when none is given, and
refuses a Python outside the root, a python.exe, a root without start.py, and a missing current.json.
Its -Print mode writes nothing, so these tests never touch the real Startup folder or task list.
setup_store starts the Windows tray through start.py from the installed root and never the checkout's
vault_tray.py, stops with the repair when nothing is installed, reads the configuration and the relay
clone from the layout once installed, skips the brain sync when it runs from the installed copy, and
leaves macOS as it was. Every name is fictional."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
SCRIPTS = SKILL / "scripts"
SCRIPT = SCRIPTS / "install_vault_agent_login.ps1"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(HERE))

import setup_store  # noqa: E402
from install import layout, manifest, switch  # noqa: E402

ORIGIN = "https://github.com/example-owner/brain.git"
VERSION = "1.1.0-0123456789ab"
PYTHON = "3.13.7"
POWERSHELL = (Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0"
              / "powershell.exe")


def temporary(case, prefix):
    folder = Path(tempfile.mkdtemp(prefix=prefix))
    case.addCleanup(shutil.rmtree, folder, True)
    return folder


def installed_root(case, current=True, with_layout=True):
    """A fictional installed root: start.py, python\\<v>\\pythonw.exe, a version naming that Python,
    current.json and config\\layout.json. Empty files: nothing here runs."""
    root = temporary(case, "vault-4d-") / "vault"
    (root / "python" / PYTHON).mkdir(parents=True)
    (root / "python" / PYTHON / "pythonw.exe").write_bytes(b"")
    (root / "start.py").write_text("# fictional\n", "utf-8")
    version = root / "versions" / VERSION
    (version / "skill" / "scripts").mkdir(parents=True)
    (version / manifest.NAME).write_text(json.dumps({"format": manifest.FORMAT, "files": {},
                                                     "python": {"name": PYTHON, "manifest": "0"}}), "utf-8")
    if current:
        (root / "current.json").write_text(json.dumps({"current": VERSION, "previous": None}), "utf-8")
    if with_layout:
        layout.write(root, ORIGIN)
    return root


@unittest.skipUnless(sys.platform == "win32" and POWERSHELL.is_file(), "the autostart script is Windows only")
class AutostartScriptTests(unittest.TestCase):
    def run_script(self, *args, environ=None):
        return subprocess.run([str(POWERSHELL), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass",
                               "-File", str(SCRIPT), *args], capture_output=True, stdin=subprocess.DEVNULL,
                              timeout=120, env=environ)

    def printed(self, *args, environ=None):
        done = self.run_script(*args, "-Print", environ=environ)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        return json.loads(done.stdout.decode("utf-8", "replace").strip())

    def refused(self, *args):
        done = self.run_script(*args, "-Print")
        self.assertNotEqual(done.returncode, 0)
        return done.stderr.decode("utf-8", "replace") + done.stdout.decode("utf-8", "replace")

    def test_shortcut_and_task_start_the_installed_tray_in_the_root(self):
        root = installed_root(self)
        pythonw = root / "python" / PYTHON / "pythonw.exe"
        shown = self.printed("-PythonExe", str(pythonw), "-Root", str(root))
        self.assertEqual(shown["target"], str(pythonw))
        self.assertEqual(shown["arguments"], f'-I -B "{root / "start.py"}" tray')
        self.assertEqual(shown["working_directory"], str(root))
        self.assertEqual(shown["task"], "PortableAIBrainVaultAgent")

    def test_without_python_the_current_versions_python_is_taken(self):
        root = installed_root(self)
        shown = self.printed("-Root", str(root))
        self.assertEqual(shown["target"], str(root / "python" / PYTHON / "pythonw.exe"))

    def test_without_root_the_layout_root_of_this_login_is_taken(self):
        root = installed_root(self)
        environ = {**os.environ, "USERPROFILE": str(root.parent / "profile")}
        target = Path(environ["USERPROFILE"]).joinpath(*layout.ROOT_PARTS)
        target.parent.mkdir(parents=True)
        shutil.move(str(root), str(target))
        shown = self.printed(environ=environ)
        self.assertEqual(shown["working_directory"], str(target))
        self.assertEqual(target, layout.root({"USERPROFILE": environ["USERPROFILE"]}))

    def test_a_python_outside_the_root_is_refused(self):
        root = installed_root(self)
        elsewhere = temporary(self, "python-elsewhere-") / "pythonw.exe"
        elsewhere.write_bytes(b"")
        self.assertIn("not inside", self.refused("-PythonExe", str(elsewhere), "-Root", str(root)))

    def test_a_console_python_is_refused(self):
        root = installed_root(self)
        console = root / "python" / PYTHON / "python.exe"
        console.write_bytes(b"")
        self.assertIn("not a pythonw.exe", self.refused("-PythonExe", str(console), "-Root", str(root)))

    def test_a_root_without_start_py_is_refused(self):
        root = installed_root(self)
        (root / "start.py").unlink()
        self.assertIn("start.py is missing", self.refused("-Root", str(root)))

    def test_no_current_version_and_no_python_is_refused(self):
        root = installed_root(self, current=False)
        self.assertIn("current.json is missing", self.refused("-Root", str(root)))

    def test_a_relative_root_is_refused(self):
        self.assertIn("not an absolute", self.refused("-Root", "vault"))

    def test_switch_autostart_call_matches_the_script(self):
        """The command 4A's switch._autostart runs, with -Print added, is accepted as it stands."""
        root = installed_root(self)
        shutil.copyfile(SCRIPT, root / "versions" / VERSION / "skill" / "scripts" / SCRIPT.name)
        with mock.patch.object(switch.subprocess, "run",
                               return_value=subprocess.CompletedProcess([], 0, b"", b"")) as run:
            switch._autostart(root, VERSION)
        command = run.call_args.args[0]
        self.assertIn("-PythonExe", command)
        self.assertIn("-Root", command)
        done = subprocess.run([*command, "-Print"], capture_output=True, stdin=subprocess.DEVNULL, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace"))
        shown = json.loads(done.stdout.decode("utf-8", "replace").strip())
        self.assertEqual(shown["target"], str(root / "python" / PYTHON / "pythonw.exe"))
        self.assertEqual(shown["working_directory"], str(root))


class AutostartScriptTextTests(unittest.TestCase):
    def test_the_checkout_tray_and_the_path_python_are_gone(self):
        text = SCRIPT.read_text("utf-8")
        self.assertNotIn("vault_tray.py", text)
        self.assertNotIn("Get-Command python", text)
        self.assertNotIn("$repoRoot", text)
        for name in ("[string]$PythonExe", "[string]$Root", "[switch]$Uninstall"):
            self.assertIn(name, text)


# The private Python's interpreter follows the host (layout.interpreter): pythonw.exe on Windows, bin/python3.13 on a
# Mac (Setup on an installed Mac: tests/test_mac_vault.py, T24).
PYTHONW = "pythonw.exe is the Windows interpreter, chosen by the host"


class SetupStoreTests(unittest.TestCase):
    def setup_for(self, installed, platform="win32"):
        brain = temporary(self, "brain-4d-")
        return setup_store.Setup(brain, say=lambda _text: None, platform=platform, installed=installed)

    @unittest.skipUnless(os.name == "nt", PYTHONW)
    def test_the_windows_tray_starts_through_start_py_in_the_root(self):
        root = installed_root(self)
        with mock.patch.object(setup_store.child_process, "popen_detached") as popen:
            self.setup_for(root).start_agent()
        command, options = popen.call_args.args[0], popen.call_args.kwargs
        self.assertEqual(command, [str(root / "python" / PYTHON / "pythonw.exe"), "-I", "-B",
                                   str(root / "start.py"), "tray"])
        self.assertEqual(options["cwd"], str(root))
        self.assertFalse(any("vault_tray.py" in part for part in command))

    def test_without_an_installed_copy_windows_stops_and_names_first_py(self):
        with mock.patch.object(setup_store.child_process, "popen") as popen:
            with self.assertRaises(setup_store.SetupError) as raised:
                self.setup_for(None).start_agent()
        self.assertIn("first.py", str(raised.exception))
        popen.assert_not_called()

    @unittest.skipUnless(os.name == "nt", PYTHONW)
    def test_a_copy_missing_its_python_stops(self):
        root = installed_root(self)
        (root / "python" / PYTHON / "pythonw.exe").unlink()
        with mock.patch.object(setup_store.child_process, "popen") as popen:
            with self.assertRaises(setup_store.SetupError) as raised:
                self.setup_for(root).start_agent()
        self.assertIn("pythonw.exe is missing", str(raised.exception))
        popen.assert_not_called()

    def test_a_copy_without_a_current_version_stops(self):
        root = installed_root(self)
        (root / "current.json").write_text("{}", "utf-8")
        with self.assertRaises(setup_store.SetupError) as raised:
            self.setup_for(root).tray_command()
        self.assertIn("names no current version", str(raised.exception))

    def test_macos_keeps_the_agent_from_this_folder(self):
        log = temporary(self, "tray-log-") / "tray.log"
        with mock.patch("vault_agent_runtime.tray_log_path", return_value=log), \
                mock.patch.object(setup_store.child_process, "popen") as popen:
            self.setup_for(None, platform="darwin").start_agent()
        command = popen.call_args.args[0]
        self.assertEqual(command[1:], [str(setup_store.SCRIPTS / "vault_agent.py"), "serve"])

    def test_once_installed_the_configuration_is_in_the_roots_config(self):
        root = installed_root(self)
        setup = self.setup_for(root)
        self.assertEqual(setup.config_path, root / "config" / "secret-store.json")
        setup.set_config(enabled=True, person="alex-example")
        self.assertEqual(json.loads((root / "config" / "secret-store.json").read_text("utf-8")),
                         {"enabled": True, "person": "alex-example"})
        self.assertFalse((setup.root / "memory").exists())

    def test_before_an_install_the_configuration_stays_in_the_brain(self):
        setup = self.setup_for(None)
        self.assertEqual(setup.config_path,
                         setup.root / "memory" / "skills" / "manage-credentials" / "config" / "secret-store.json")

    def test_an_installed_copy_without_its_layout_stops(self):
        root = installed_root(self, with_layout=False)
        with self.assertRaises(setup_store.SetupError) as raised:
            _ = self.setup_for(root).config_path
        self.assertIn("layout.json", str(raised.exception))

    def test_the_relay_clone_comes_from_the_layout(self):
        root = installed_root(self)
        self.assertEqual(self.setup_for(root).relay_clone(), root / "clones" / "brain-team-relay")

    def test_installed_root_only_on_windows_and_only_with_current_json(self):
        root = installed_root(self)
        profile = root.parent / "profile"
        target = profile.joinpath(*layout.ROOT_PARTS)
        environ = {"USERPROFILE": str(profile), "HOME": str(profile)}
        self.assertIsNone(setup_store._installed_root("darwin", environ))
        self.assertIsNone(setup_store._installed_root("win32", environ))
        target.parent.mkdir(parents=True)
        shutil.move(str(root), str(target))
        self.assertEqual(setup_store._installed_root("win32", environ), target)
        self.assertIsNone(setup_store._installed_root("win32", {}))

    def test_from_copy_only_inside_the_root(self):
        root = installed_root(self)
        self.assertTrue(setup_store._from_copy(root, root / "versions" / VERSION / "skill" / "scripts"))
        self.assertFalse(setup_store._from_copy(root, SCRIPTS))
        self.assertFalse(setup_store._from_copy(root, Path(str(root) + "-other") / "scripts"))
        self.assertFalse(setup_store._from_copy(None, SCRIPTS))

    def test_run_from_the_installed_copy_setup_does_not_sync_the_checkout(self):
        from test_setup_store import TEAM, FakeGitHub, FakeSetup
        root = installed_root(self)
        setup = FakeSetup(root, statuses=[TEAM], migrated=True, github=FakeGitHub(), installed=root)
        setup.missing = []
        with mock.patch.object(setup_store, "_installed_root", return_value=root), \
                mock.patch.object(setup_store, "SCRIPTS", root / "versions" / VERSION / "skill" / "scripts"), \
                mock.patch("sys.stderr", io.StringIO()):
            code = setup_store.main([], setup=setup)
        self.assertEqual(code, 0, setup.lines)
        self.assertNotIn(("run", "sync.py"), setup.log)
        self.assertTrue(any(line.startswith("Not bringing the brain up to date") for line in setup.lines))


if __name__ == "__main__":
    unittest.main()
