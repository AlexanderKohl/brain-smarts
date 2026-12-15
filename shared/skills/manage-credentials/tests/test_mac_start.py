"""Stage 3, slice S2 (card CARD-20261215-110006, the Mac installed copy): the start, the switch, the login item and the
first install on a Mac, tested on Windows behind tests/mac_seams.py. T2 (E1, start's pre-boot twins), T10 (E2, E3) the
refusal narrowed to systems other than Windows and macOS, umask and check_interpreter's -S; T11 (E8) the LaunchAgent
plist and runtime/tool-path; T12 (E9) LA01 undoing an install's switch; T13 (E21, E22) stop_tray off Windows; T14 (E24)
FIRST02 and FIRST01 before the proof; T8 (E27, first.py's part) the clones proved strictly; T28 (E31, start's part) HOME.
Every value is invented; every test failed on the code before the build."""
from __future__ import annotations

import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import contextlib
import io
import json
import os
import shlex
import plistlib
import signal
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(HERE))
import mac_seams  # noqa: E402
from mac_seams import DEFAULT_PATH, TOOL_LINE, as_mac, key, users  # noqa: E402
import vault_agent_runtime  # noqa: E402
import vault_broker_client  # noqa: E402
from install import first, layout, migrate, start, switch, tools, tray_steps  # noqa: E402

LABEL = "com.portableaibrain.vaultagent"
NOT_WINDOWS = "Repair: by hand: on this computer run the skill from its checkout as before"


class Version(tuple):
    """sys.version_info of another interpreter: the tuple, with major and minor."""

    major = property(lambda self: self[0])
    minor = property(lambda self: self[1])


def flags(**values):
    """sys.flags of another start: the real fields (the import system reads ignore_environment while one is patched
    in), with -I, -B and -S set unless values say otherwise."""
    real = {name: getattr(sys.flags, name) for name in dir(sys.flags) if not name.startswith(("_", "n_"))
            and isinstance(getattr(sys.flags, name), (int, bool))}
    base = {**real, "isolated": 1, "dont_write_bytecode": 1, "no_site": 1}
    return SimpleNamespace(**{**base, **values})


@contextlib.contextmanager
def captured():
    out, err = io.StringIO(), io.StringIO()
    with mock.patch.object(sys, "stdout", out), mock.patch.object(sys, "stderr", err):
        yield out, err


# -- T2 (start's part), T10, T28 (start's part) ----------------------------------------------------------------------
class Start(unittest.TestCase):
    def setUp(self):
        self.home, self.root, self.name = mac_seams.installed_mac_root(self)
        self.python = self.root / "python" / mac_seams.PYTHON
        self.entries: list = []
        for patcher in (mock.patch.object(start, "BOOT", lambda version: None),
                        mock.patch.object(switch, "recover", lambda root, **_: None),
                        mock.patch.object(start, "RUN_ENTRY", lambda command, args: self.entries.append(command) or 0)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_t2_e1_the_pre_boot_twins_agree_with_layout(self):
        folder = self.python
        for mac in (False, True):
            with as_mac(self.home) if mac else contextlib.nullcontext():
                for windowless in (False, True):
                    self.assertEqual(start.interpreter(folder, windowless=windowless),
                                     layout.interpreter(folder, windowless=windowless))
                self.assertEqual(start.python_flags(), layout.python_flags())
        with as_mac(self.home):
            self.assertEqual(start.interpreter(folder), folder / "bin" / "python3.13")
            self.assertIn("-I -S -B", start.go_back_command(self.root, self.name))
            self.assertIn(str(folder / "bin" / "python3.13"), start.go_back_command(self.root, self.name))

    def test_t10_e2_a_start_without_dash_s_refuses_before_any_entry(self):
        interpreter = self.python / "bin" / "python3.13"
        with as_mac(self.home):
            problems = start.check_interpreter(self.root, self.name, executable=str(interpreter), flags=flags(no_site=0),
                                               modules=["os"])
            passing = start.check_interpreter(self.root, self.name, executable=str(interpreter), flags=flags(),
                                              modules=["os"])
            with mock.patch.object(sys, "executable", str(interpreter)), mock.patch.object(sys, "flags", flags(no_site=0)), \
                    captured() as (_out, err):
                code = start.main(["tray"], root=self.root)
        self.assertEqual(passing, [])
        text = "\n".join(problems)
        self.assertIn("this start lacks -I, -S or -B", text)
        self.assertIn(f"{interpreter} -I -S -B {self.root / 'start.py'}", text)
        self.assertEqual(code, 2)
        self.assertIn("this start lacks -I, -S or -B", err.getvalue())
        self.assertEqual(self.entries, [])

    def test_t10_e3_status_runs_on_a_mac_with_the_umask_set_and_restored(self):
        with as_mac(self.home) as mac, captured() as (out, err):
            code = start.main(["status"], root=self.root)
        self.assertEqual(code, 0, err.getvalue())
        self.assertNotIn("decision 6", err.getvalue())
        self.assertNotIn(NOT_WINDOWS, err.getvalue())
        self.assertIn(self.name, out.getvalue())
        self.assertEqual(mac.umasks[:1], [0o077], mac.umasks)
        self.assertEqual(mac.umasks[-1], 0o022, "the former umask restored")
        self.assertEqual(start.RECOVERY["not-windows"]["step"], "on this computer run the skill from its checkout as before")

    def test_t10_e3_the_umask_is_restored_before_the_entry_runs(self):
        seen = []
        with as_mac(self.home) as mac, mock.patch.object(start, "check_interpreter", lambda root, name: []), \
                mock.patch.object(start, "verify", lambda root, name=None: []), \
                mock.patch.object(start, "admit_tools", lambda root: {}), mock.patch.object(start, "set_path", lambda *a: None), \
                mock.patch.object(start, "RUN_ENTRY", lambda command, args: seen.append(list(mac.umasks)) or 0), captured():
            code = start.main(["tray"], root=self.root)
        self.assertEqual(code, 0)
        self.assertEqual(seen, [[0o077, 0o022]])

    def test_t10_e3_another_system_prints_first02_with_the_unchanged_row(self):
        with as_mac(self.home), mock.patch.object(sys, "platform", "linux"), captured() as (_out, err):
            code = start.main(["status"], root=self.root)
        self.assertEqual(code, 2)
        self.assertIn(f"this computer is neither Windows nor macOS (linux). {NOT_WINDOWS}", err.getvalue())

    def test_t28_e31_no_home_refuses_before_anything_is_written(self):
        fresh = self.home / "elsewhere" / ".portable-ai-brain" / "vault"
        for environ in ({"HOME": None}, {"HOME": "relative/folder"}):
            with self.subTest(environ), as_mac(self.home, environ=environ) as mac, captured() as (_out, err):
                code = start.main(["tray"], root=fresh)
            self.assertEqual(code, 2)
            self.assertIn("HOME is not set to an absolute folder", err.getvalue())
            self.assertIn("sign in normally (HOME set to your home folder)", err.getvalue())
            self.assertFalse(fresh.exists())
            self.assertFalse((self.home / ".cache").exists(), "no tray.log written")
            self.assertEqual(mac.chmods, [])
            self.assertEqual(self.entries, [])


# -- T11, T12: the login item -------------------------------------------------------------------------------------------
class LoginItem(unittest.TestCase):
    def setUp(self):
        self.home, self.root, self.name = mac_seams.installed_mac_root(self)
        self.plist = self.home / "Library" / "LaunchAgents" / f"{LABEL}.plist"

    def write(self):
        children = mac_seams.Children()
        with as_mac(self.home) as mac, children.active(), mac_seams.spawn_recorder() as calls:
            switch.AUTOSTART(self.root, self.name)
        return mac, children, calls

    def test_t11_e8_the_plist_names_the_versions_python_and_the_tool_path(self):
        mac, children, calls = self.write()
        data = plistlib.loads(self.plist.read_bytes())
        arguments = data["ProgramArguments"]
        self.assertEqual(Path(arguments[0]), self.root / "python" / mac_seams.PYTHON / "bin" / "python3.13")
        self.assertEqual(arguments[1:4], ["-I", "-S", "-B"])
        self.assertEqual(Path(arguments[4]), self.root / "start.py")
        self.assertEqual(arguments[5:], ["tray"])
        self.assertEqual(data["Label"], LABEL)
        self.assertEqual(data["WorkingDirectory"], str(self.root))
        self.assertIs(data["RunAtLoad"], True)
        self.assertIs(data["KeepAlive"], False)
        self.assertEqual(data["EnvironmentVariables"], {"PATH": TOOL_LINE})
        log = self.home / ".cache" / "PortableAIBrain" / "vault-agent" / "tray.log"
        self.assertEqual(data["StandardOutPath"], str(log))
        self.assertEqual(data["StandardErrorPath"], str(log))
        self.assertNotIn("~", data["StandardOutPath"])
        self.assertTrue(log.parent.is_dir())
        self.assertTrue(mac.private(log.parent, 0o700), (mac.chmods, mac.mkdirs))
        self.assertTrue(mac.private(self.plist, 0o600) or 0o600 in [m for _p, m in mac.chmods], mac.chmods)
        self.assertEqual(calls, [], "a switch never calls launchctl")
        self.assertEqual(children.started, [])
        (self.root / "runtime" / "tool-path").unlink()
        self.write()
        self.assertEqual(plistlib.loads(self.plist.read_bytes())["EnvironmentVariables"], {"PATH": DEFAULT_PATH})

    def test_t11_e8_record_tool_path_is_the_one_writer_and_admit_only_proves_it(self):
        line = "/opt/homebrew/bin:/opt/homebrew/Cellar/gh/2.80.0/bin:/usr/bin:/bin:/usr/sbin:/sbin"
        found = {"git": "/opt/homebrew/bin/git", "gh": "/opt/homebrew/Cellar/gh/2.80.0/bin/gh", "ssh": "/usr/bin/ssh"}
        file = self.root / "runtime" / "tool-path"
        file.unlink()
        with as_mac(self.home, environ={"PATH": "/opt/homebrew/bin:/usr/bin"}) as mac:
            for folder in ("/opt/homebrew", "/opt/homebrew/bin", "/opt/homebrew/Cellar/gh/2.80.0/bin", "/usr/bin"):
                mac.folder(folder, 0o775, 501, 80)
            for tool in ("/opt/homebrew/bin/git", "/opt/homebrew/Cellar/gh/2.80.0/bin/gh", "/usr/bin/ssh"):
                mac.file(tool, 0o755)
            mac.link("/opt/homebrew/bin/gh", "../Cellar/gh/2.80.0/bin/gh")
            tools.record_tool_path(self.root, found)
        self.assertEqual(file.read_text("utf-8").strip().replace("\\", "/"), line)
        before = file.read_bytes()
        proved = []
        fake_start = SimpleNamespace(RUNTIME=start.RUNTIME, Refused=start.Refused,
                                     _exec_path=lambda git, found: "/opt/homebrew/libexec/git-core")
        from admin_page import gitconfig, proof
        with as_mac(self.home, environ={"PATH": users("n", "bin") + ":/usr/bin"}), \
                mock.patch.object(proof, "prove", lambda paths, **options: proved.append((list(paths), options)) or []), \
                mock.patch.object(gitconfig, "write", lambda runtime, found, source=None: {}), \
                mock.patch.object(gitconfig, "check_clone", lambda *a, **k: None), \
                mock.patch.object(gitconfig, "gh_environment", lambda *a, **k: {}), \
                mock.patch("child_process.admit", lambda *a, **k: None):
            tools.admit(self.root, fake_start, tools={**found, "git": users("n", "bin", "git")})
        self.assertEqual(file.read_bytes(), before, "an ordinary start never writes runtime/tool-path")
        runtime = [(paths, options) for paths, options in proved if key(self.root / "runtime" / "gitconfig") in map(key, paths)]
        self.assertEqual(len(runtime), 1, proved)
        self.assertIn(key(file), map(key, runtime[0][0]))
        self.assertFalse(runtime[0][1].get("trust_admin_group", False), "the runtime proof stays strict")
        self.assertIs(proved[0][1].get("trust_admin_group"), True, "the tools and their folders: the admin-group rule")

    def test_t12_e9_an_unwritable_plist_undoes_the_install_whole(self):
        second = mac_seams.make_mac_partial(self.root, "2.4.1", "b" * 40)
        (self.home / "Library").mkdir()
        (self.home / "Library" / "LaunchAgents").write_text("a file where the folder goes\n", "utf-8")
        before = (self.root / "current.json").read_bytes()
        children = mac_seams.Children()
        with as_mac(self.home), children.active(), self.assertRaises(switch.SwitchError) as caught:
            switch.apply(self.root, second)
        self.assertIn(f"{self.plist}: it could not be written", str(caught.exception))
        self.assertEqual((self.root / "current.json").read_bytes(), before)
        self.assertTrue((self.root / "versions" / f"{second}.partial").is_dir())
        self.assertFalse((self.root / switch.JOURNAL).exists())


# -- T13: stop_tray off Windows ---------------------------------------------------------------------------------------
class StopTray(unittest.TestCase):
    TRAY = "python3.13 -I -S -B " + users("n", ".portable-ai-brain", "vault", "start.py") + " tray"

    def stop(self, command: str, running, clock=None):
        home = mac_seams.temporary(self, "stop-")
        kills, said = [], []

        def answer(argv, options):
            return (0, command + "\n", "") if argv[:1] == ["/bin/ps"] else (0, "", "")
        children, logs = mac_seams.Children(answer), mac_seams.Logs()

        def ask(prompt):
            raise AssertionError(f"stop_tray asked off Windows: {prompt}")
        with as_mac(home), children.active(), mac_seams.spawn_recorder() as calls, logs.active(), \
                mock.patch.object(tray_steps, "KILL", lambda pid, number: kills.append((pid, number))), \
                mock.patch.object(vault_broker_client, "broker_status", lambda *a, **k: {"pid": 4242, "unlocked": False}), \
                mock.patch.object(vault_agent_runtime, "read_state", lambda: {"pid": 4242}):
            try:
                tray_steps.stop_tray(Path(home), say=said.append, ask=ask, running=running, held=lambda: None,
                                     clock=clock or (lambda: 0.0), sleep=lambda seconds: None)
                error = None
            except migrate.Refused as refused:
                error = refused
        return calls, kills, said, logs, error

    def test_t13_e21_bootout_then_the_checked_pid_gets_one_sigterm(self):
        answers = iter([True, False, False, False])
        calls, kills, said, _logs, error = self.stop(self.TRAY, lambda: next(answers))
        self.assertIsNone(error)
        self.assertEqual(calls[0].argv, ["/bin/launchctl", "bootout", f"gui/501/{LABEL}"])
        self.assertEqual(calls[1].argv, ["/bin/ps", "-o", "command=", "-p", "4242"])
        self.assertEqual(kills, [(4242, signal.SIGTERM)])
        self.assertFalse([line for line in said if "right-click" in line], said)

    def test_t13_e21_a_reused_pid_is_not_signalled(self):
        answers = iter([True, False, False, False])
        _calls, kills, said, logs, error = self.stop("/usr/bin/vim notes.txt", lambda: next(answers))
        self.assertIsNone(error)
        self.assertEqual(kills, [])
        self.assertIn("pid 4242 is not the Vault Agent (/usr/bin/vim notes.txt); not signalled",
                      "\n".join([*said, logs.text()]))

    def test_t13_e22_a_tray_that_keeps_answering_refuses_with_the_menu_bar_step(self):
        ticks = iter([0.0] + [tray_steps.QUIT_SECONDS + 1.0] * 50)
        _calls, kills, _said, _logs, error = self.stop(self.TRAY, lambda: True, clock=lambda: next(ticks))
        self.assertIsNotNone(error)
        text = str(error)
        self.assertIn("quit the Vault tray from its menu-bar icon", text)
        self.assertNotIn("right-click", text)
        self.assertEqual(kills, [(4242, signal.SIGTERM)])


# -- T14, T8 (first.py's part) -----------------------------------------------------------------------------------------
class First(unittest.TestCase):
    def setUp(self):
        self.home = mac_seams.temporary(self, "first-")
        self.brain = self.home / "brain"
        self.brain.mkdir()
        (self.brain / "CONTRACT.md").write_text("---\ncontract: /CONTRACT.md\n---\n", "utf-8")
        (self.brain / ".git").mkdir()
        self.ran: list = []

    def test_t14_e24_cpython_3_12_refuses_before_the_proof(self):
        refusing = SimpleNamespace(prove=lambda *a, **k: self.fail("the proof ran before FIRST01"))
        with as_mac(self.home), mock.patch.object(sys, "version_info", Version((3, 12, 8, "final", 0))), \
                mock.patch.object(first, "load_proof", lambda: refusing), captured() as (_out, err):
            code = first.main(["--repository", "https://example.com/owner/brain.git"])
        self.assertEqual(code, 2)
        self.assertIn("The credential skill is not installed:", err.getvalue())
        self.assertIn("first.py runs on CPython 3.13 (this is cpython 3.12): brew install python@3.13, then run it with "
                      "python3.13", err.getvalue())

    def test_t14_e24_another_system_prints_first02_before_first01(self):
        refusing = SimpleNamespace(prove=lambda *a, **k: self.fail("the proof ran before FIRST02"))
        with as_mac(self.home), mock.patch.object(sys, "platform", "linux"), \
                mock.patch.object(sys, "version_info", Version((3, 12, 8, "final", 0))), \
                mock.patch.object(first, "load_proof", lambda: refusing), captured() as (_out, err):
            code = first.main(["--repository", "https://example.com/owner/brain.git"])
        self.assertEqual(code, 2)
        self.assertIn(f"this computer is neither Windows nor macOS (linux). {NOT_WINDOWS}", err.getvalue())
        self.assertNotIn("first.py runs on CPython 3.13", err.getvalue())

    def test_t8_e27_an_old_clone_writable_by_the_admin_group_refuses_before_anything_moves(self):
        clone = self.home / "clones" / "brain-secrets"
        (clone / ".git").mkdir(parents=True)
        (clone / ".git" / "config").write_text("[core]\n", "utf-8")
        places = {"config": self.home / "absent.json", "personal_clone": clone, "relay_clone": self.home / "no-relay",
                  "team_clone": self.home / "no-team"}
        for mode, refused in ((0o775, True), (0o755, False)):
            self.ran.clear()
            with self.subTest(mode=oct(mode)), as_mac(self.home) as mac, \
                    mock.patch.object(first, "find_brain_root", lambda *a, **k: self.brain), \
                    mock.patch.object(first, "settled_places", lambda *a, **k: places), \
                    mock.patch.object(first, "run", lambda *a, **k: self.ran.append(a) or 0), captured() as (_out, err):
                mac.mode(clone, mode, 501, 80)
                code = first.main(["--repository", "https://example.com/owner/brain.git"])
                if refused:
                    self.assertEqual(code, 2)
                    self.assertEqual(self.ran, [])
                    self.assertIn(f'chmod go-w {shlex.quote(str(clone))}', err.getvalue())
                    self.assertNotIn("sudo", err.getvalue())
                    self.assertNotIn("powershell", err.getvalue().lower())
                else:
                    self.assertEqual(code, 0, err.getvalue())
                    self.assertEqual(len(self.ran), 1)


if __name__ == "__main__":
    unittest.main()
