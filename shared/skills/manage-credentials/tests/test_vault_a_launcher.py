"""Packet A of the one-command join (plan credential-one-command-join-stage1-plan.md 5): the launcher names the
absolute interpreter and start.py, never a bare python; a missing interpreter exits 2; brain_vault.main from a
checkout forwards an argument list through brain_vault._run_in_console; a layout error exits 2; a switch writes the
launcher; guard_checkout names brain-vault; console_stdin is False for a pipe and for the null device; a verb
whose module is not built exits 2 with its sentence."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import io
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import brain_vault  # noqa: E402
import console_check  # noqa: E402
import portable_vault  # noqa: E402
from install import launcher, layout, manifest, start, switch  # noqa: E402

NAME = "1.0.0-aaaaaaaaaaaa"
# The launcher follows the host: brain-vault.cmd for cmd on Windows, a sh script on a Mac (tests/test_mac_vault.py, T22).
BATCH_FILE = "brain-vault.cmd and its double quotes: the Windows launcher, chosen by the host"


def temporary(test):
    folder = Path(tempfile.mkdtemp(prefix="vault-a-"))
    test.addCleanup(shutil.rmtree, folder, True)
    return folder


def fake_root(test, python_folder=None):
    """A throwaway installed root whose current.json names NAME; python_of gives python_folder when given."""
    root = temporary(test) / "vault"
    root.mkdir()
    folder = python_folder or root / "python" / "3.13.7"
    patches = [mock.patch.object(switch, "current_name", return_value=NAME),
               mock.patch.object(switch, "python_of", return_value=Path(folder))]
    for patcher in patches:
        patcher.start()
        test.addCleanup(patcher.stop)
    return root


@unittest.skipUnless(os.name == "nt", BATCH_FILE)
class LauncherText(unittest.TestCase):
    def test_absolute_interpreter_and_start_never_bare_python(self):
        root = fake_root(self)
        path = launcher.write(root)
        self.assertEqual(path, root / launcher.NAME)
        body = path.read_bytes().decode(launcher.ENCODING)
        python = str(root / "python" / "3.13.7" / "python.exe")
        self.assertIn(f'"{python}" -I -B "{root / "start.py"}" cli brain_vault.py %*', body)
        self.assertNotRegex(body, r'(?m)^python\b|[\s"]python(\.exe)?\s')
        self.assertIsNone(launcher.stale(root))
        path.write_text("@echo off\r\n", "utf-8")
        self.assertIn("names another interpreter", launcher.stale(root))
        path.unlink()
        self.assertIn("does not exist", launcher.stale(root))

    def test_command_quotes_a_word_with_a_space(self):
        self.assertEqual(launcher.command(Path("x"), ["vault_credentials.py", "get", "a b"]),
                         'brain-vault vault_credentials.py get "a b"')


@unittest.skipUnless(os.name == "nt", "cmd.exe is Windows only")
class LauncherRuns(unittest.TestCase):
    def run_cmd(self, root, *words):
        return subprocess.run(["cmd", "/d", "/c", str(root / launcher.NAME), *words], capture_output=True,
                              text=True, timeout=60, stdin=subprocess.DEVNULL)

    def test_missing_interpreter_exits_2(self):
        root = fake_root(self)
        (root / "start.py").write_text("raise SystemExit(0)\n", "utf-8")
        launcher.write(root)
        result = self.run_cmd(root, "version")
        self.assertEqual(result.returncode, 2)
        self.assertIn(launcher.INCOMPLETE, result.stderr)

    def test_missing_start_exits_2_and_present_runs_the_words(self):
        root = fake_root(self, Path(sys.executable).parent)
        if not (Path(sys.executable).parent / "python.exe").is_file():
            self.skipTest("this Python is not python.exe")
        launcher.write(root)
        self.assertEqual(self.run_cmd(root).returncode, 2)
        (root / "start.py").write_text("import sys\nprint(' '.join(sys.argv[1:]))\nraise SystemExit(5)\n", "utf-8")
        result = self.run_cmd(root, "check", "--fix")
        self.assertEqual((result.returncode, result.stdout.strip()), (5, "cli brain_vault.py check --fix"))


class Forwarding(unittest.TestCase):
    def setUp(self):
        self.root = fake_root(self)
        self.python = layout.interpreter(self.root / "python" / "3.13.7")  # python.exe on Windows, bin/python3.13 else
        self.python.parent.mkdir(parents=True)
        self.python.write_bytes(b"")
        (self.root / "start.py").write_text("", "utf-8")
        for patcher in (mock.patch.object(brain_vault.sys, "platform", "win32"),
                        mock.patch.object(portable_vault, "installed_layout",
                                          return_value=SimpleNamespace(root=self.root))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_checkout_forwards_an_argument_list(self):
        with mock.patch.object(brain_vault, "_run_in_console", return_value=7) as run:
            self.assertEqual(brain_vault.main(["vault_credentials.py", "get", "a b"]), 7)
        command = run.call_args.args[0]
        self.assertIsInstance(command, list)
        self.assertEqual(command, [str(self.python), *layout.python_flags(), str(self.root / "start.py"), "cli",
                                   "brain_vault.py", "vault_credentials.py", "get", "a b"])

    def test_layout_error_exits_2_and_nothing_runs(self):
        error = portable_vault.CredentialError("layout.json cannot be read")
        with mock.patch.object(portable_vault, "installed_layout", side_effect=error), \
                mock.patch.object(brain_vault, "_run_in_console") as run, redirect_stderr(io.StringIO()) as err:
            self.assertEqual(brain_vault.main(["check"]), 2)
        run.assert_not_called()
        self.assertIn("layout.json cannot be read", err.getvalue())

    def test_missing_interpreter_exits_2(self):
        self.python.unlink()
        with mock.patch.object(brain_vault, "_run_in_console") as run, redirect_stderr(io.StringIO()) as err:
            self.assertEqual(brain_vault.main(["check"]), 2)
        run.assert_not_called()
        self.assertIn(launcher.INCOMPLETE, err.getvalue())


class Dispatch(unittest.TestCase):
    def setUp(self):
        patcher = mock.patch.object(portable_vault, "installed_layout", return_value=None)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_a_verb_not_built_exits_2(self):
        with mock.patch.dict(brain_vault.VERBS, {"later": "brain_vault_module_not_built"}), \
                redirect_stderr(io.StringIO()) as err:
            self.assertEqual(brain_vault.main(["later"]), 2)
        self.assertEqual(err.getvalue().strip(), "later is not built in this version.")

    def test_verbs_table_and_cli_command(self):
        self.assertEqual(brain_vault.VERBS, {"check": "brain_vault_check", "join": "brain_vault_join",
                                             "add-computer": "own_computer"})
        self.assertIn("brain_vault", start.CLI_COMMANDS)
        with mock.patch.object(start, "run_entry", return_value=3) as run_entry:
            self.assertEqual(brain_vault.main(["vault_credentials.py", "list"]), 3)
        run_entry.assert_called_once_with("cli", ["vault_credentials.py", "list"])


class SwitchWritesLauncher(unittest.TestCase):
    def test_install_writes_the_launcher(self):
        root = temporary(self) / "vault"
        (root / "config").mkdir(parents=True)
        (root / "config" / "layout.json").write_text("{}", "utf-8")
        folder = root / "versions" / f"{NAME}.partial"
        (folder / "skill" / "scripts" / "install").mkdir(parents=True)
        (folder / "skill" / "scripts" / "install" / "start.py").write_text("# start\n", "utf-8")
        (root / "python" / "3.13.7").mkdir(parents=True)
        (root / "python" / "3.13.7" / "MANIFEST.json").write_text("{}", "utf-8")
        manifest.write(folder, python=root / "python" / "3.13.7")
        with mock.patch.object(switch, "AUTOSTART"):
            switch.apply(root, NAME)
        self.assertIsNone(launcher.stale(root))
        self.assertIn(str(layout.interpreter(root / "python" / "3.13.7")),
                      (root / launcher.file_name()).read_bytes().decode(launcher.ENCODING))


class CheckoutRefusal(unittest.TestCase):
    def test_guard_checkout_names_brain_vault(self):
        root = fake_root(self)
        paths = SimpleNamespace(root=root)
        with mock.patch.object(portable_vault, "installed_layout", return_value=paths):
            with self.assertRaises(portable_vault.CredentialError) as raised:
                portable_vault.guard_checkout("vault_credentials.py", ["get", "X"], environ={},
                                              here=root.parent / "checkout" / "x.py")
            self.assertIn("Run: brain-vault vault_credentials.py get X", str(raised.exception))
            self.assertIn("until brain-vault exists", str(raised.exception))
            launcher.write(root)
            with self.assertRaises(portable_vault.CredentialError) as raised:
                portable_vault.guard_checkout("vault_credentials.py", ["get", "X"], environ={},
                                              here=root.parent / "checkout" / "x.py")
        self.assertNotIn("until brain-vault exists", str(raised.exception))
        self.assertIn("opens keys only from the installed copy. Run: brain-vault", str(raised.exception))


class ConsoleStdin(unittest.TestCase):
    def test_false_for_a_pipe_and_the_null_device(self):
        read, write = os.pipe()
        os.close(write)
        with os.fdopen(read) as pipe:
            self.assertFalse(console_check.console_stdin(pipe))
        with open(os.devnull) as null:
            self.assertFalse(console_check.console_stdin(null))
        self.assertTrue(console_check.NOT_A_CONSOLE.startswith("This command asks a question in the console"))


if __name__ == "__main__":
    unittest.main()
