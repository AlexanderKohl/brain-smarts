"""brain-vault forwarding keeps the console (plan credential-one-command-join-stage1-plan.md 1): join and add-computer
ask in the terminal, so the checkout forwards to the installed start.py through an argument list, shell=False, no
creationflags (never child_process.run, which adds CREATE_NO_WINDOW) and inherited streams. One real run forwards
the version verb to a throwaway installed root; the child's output reaches the parent's stdout."""

from __future__ import annotations

import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import brain_vault  # noqa: E402
import child_process  # noqa: E402
import portable_vault  # noqa: E402
from install import layout, switch  # noqa: E402

NAME = "1.0.0-aaaaaaaaaaaa"
STREAMS = ("stdin", "stdout", "stderr", "capture_output", "creationflags", "startupinfo", "input")

PARENT = r"""
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import mock
sys.path.insert(0, sys.argv[1])
import brain_vault, portable_vault
from install import switch
root = Path(sys.argv[2])
with mock.patch.object(brain_vault.sys, "platform", "win32"), \
        mock.patch.object(portable_vault, "installed_layout", return_value=SimpleNamespace(root=root)), \
        mock.patch.object(switch, "current_name", return_value=sys.argv[3]), \
        mock.patch.object(switch, "python_of", return_value=Path(sys.executable).parent):
    print("parent before", flush=True)
    code = brain_vault.main(["version"])
print("parent after", code, flush=True)
raise SystemExit(code)
"""

START = "import sys\nprint('child got', ' '.join(sys.argv[1:]), flush=True)\nraise SystemExit(3)\n"


def temporary(test):
    folder = Path(tempfile.mkdtemp(prefix="vault-a-console-"))
    test.addCleanup(shutil.rmtree, folder, True)
    return folder


class ForwardKeepsTheConsole(unittest.TestCase):
    def setUp(self):
        self.root = temporary(self) / "vault"
        self.python = layout.interpreter(self.root / "python" / "3.13.7")  # python.exe on Windows, bin/python3.13 else
        self.python.parent.mkdir(parents=True)
        self.python.write_bytes(b"")
        (self.root / "start.py").write_text("", "utf-8")
        for patcher in (mock.patch.object(brain_vault.sys, "platform", "win32"),
                        mock.patch.object(portable_vault, "installed_layout",
                                          return_value=SimpleNamespace(root=self.root)),
                        mock.patch.object(switch, "current_name", return_value=NAME),
                        mock.patch.object(switch, "python_of", return_value=self.root / "python" / "3.13.7")):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_argument_list_no_shell_no_creationflags_inherited_streams(self):
        with mock.patch.object(subprocess, "run", return_value=subprocess.CompletedProcess([], 4)) as run, \
                mock.patch.object(child_process, "run", side_effect=AssertionError("adds CREATE_NO_WINDOW")):
            self.assertEqual(brain_vault.main(["join", "--team", "a b"]), 4)
        run.assert_called_once()
        argv = run.call_args.args[0]
        self.assertIsInstance(argv, list)
        self.assertEqual(argv, [str(self.python), *layout.python_flags(), str(self.root / "start.py"), "cli",
                                "brain_vault.py", "join", "--team", "a b"])
        options = run.call_args.kwargs
        self.assertIs(options.get("shell", False), False)
        for name in STREAMS:
            self.assertNotIn(name, options, f"{name}: the child keeps this console and its streams")


@unittest.skipUnless(os.name == "nt", "forwarding is Windows only (decision 6)")
class ForwardRealRun(unittest.TestCase):
    def test_version_forwarded_and_the_child_output_reaches_the_parent_stdout(self):
        if not (Path(sys.executable).parent / "python.exe").is_file():
            self.skipTest("this Python is not python.exe")
        root = temporary(self) / "vault"
        root.mkdir()
        (root / "start.py").write_text(START, "utf-8")
        done = subprocess.run([sys.executable, "-I", "-B", "-c", PARENT, str(SCRIPTS), str(root), NAME],
                              stdout=subprocess.PIPE, stderr=subprocess.PIPE, stdin=subprocess.DEVNULL, text=True,
                              timeout=60)
        self.assertEqual(done.returncode, 3, done.stderr)
        lines = done.stdout.splitlines()
        self.assertEqual(lines, ["parent before", "child got cli brain_vault.py version", "parent after 3"],
                         done.stderr)


if __name__ == "__main__":
    unittest.main()
