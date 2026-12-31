"""Packet B of the one-command join (plan credential-one-command-join-stage1-plan.md 5): brain-vault check reads each
item as yes, no or cannot be read from a throwaway root and fake stores; --fix clones only when the clone is
absent, installs only the missing locked names with --require-hashes and rewrites a stale launcher; no fixture
key, fingerprint or token appears in the output; exit codes 0, 1 and 2. The connectors' Python is chosen by the real
code from a throwaway installed root (current.json, the version's MANIFEST.json, python.exe) with a Python on the
PATH beside it (stage 1 review, finding 2): pip runs only with the installed interpreter, the PATH one is information
only, and without an installed copy or its interpreter file the item is no and --fix runs no pip."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import io
import json
import os
import shutil
import sys
import tempfile
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import brain_vault_check as check  # noqa: E402
import setup_store  # noqa: E402
from install import deps, manifest  # noqa: E402
from secret_store import SecretStoreError  # noqa: E402

PATH_PYTHON = r"C:\Elsewhere\Python312\python.exe"  # a Python on the PATH: never looked up, started or named
VERSION_NAME = "2.2.0-0123456789ab"
SECRETS = ("ed25519-PRIVATE-fixture-key-material", "FINGERPRINT-aa11bb22cc33dd44", "ghp_fixtureTokenValue0123456789")
LOCKED = sorted(deps.locked_names(deps.LOCK))
# World is a Windows installed copy (python.exe, the user Path). Off Windows check lists a Mac's items instead, which
# read and link /usr/local/bin/brain-vault and rewrite the login item: tested behind mac_seams in test_mac_vault.py, T25.
WINDOWS_COPY = unittest.skipUnless(os.name == "nt", "a Windows installed copy: off Windows check lists the Mac's items")


class Store:
    def __init__(self, folder: Path, enrolled=True, unreadable=False, configured=True):
        self.checkpoint_path = folder / "checkpoint.json"
        if configured:
            self.checkpoint_path.write_text("{}", "utf-8")
        self.config = {"person": "alec" if configured else "", "computer": "desk",
                       "pinned": SECRETS[1], "token": SECRETS[2]}
        self.enrolled, self.unreadable = enrolled, unreadable

    def open(self):
        if self.unreadable:
            raise SecretStoreError("the clone has no policy.json")
        computers = {("alec", "desk")} if self.enrolled else {("alec", "laptop")}
        return SimpleNamespace(policy=SimpleNamespace(computers=computers, key=SECRETS[0]))


class World:
    """A throwaway root, fake stores and a fake connectors' Python; records every command run."""

    def __init__(self, test, missing=(), team=True, installed=True, path_python=True):
        self.folder = Path(tempfile.mkdtemp(prefix="vault-b-"))
        test.addCleanup(shutil.rmtree, self.folder, True)
        self.personal, self.team = Store(self.folder), Store(self.folder)
        self.missing, self.runs, self.restricted, self.clones = list(missing), [], [], []
        self.clone = self.folder / "clones" / "brain-team-relay"
        self.config = {"team_repo_url": "https://github.com/acme/brain-team"} if team else {}
        self.admitted, self.python_ok, self.config_error = True, True, False
        self.installed = self.folder / "vault" if installed else None
        self.python = self.folder / "vault" / "python" / "py313" / "python.exe"
        if installed:  # the layout switch.python_of reads: current.json, the version's manifest, the interpreter
            (self.installed / "versions" / VERSION_NAME).mkdir(parents=True)
            (self.installed / "current.json").write_text(json.dumps({"current": VERSION_NAME}), "utf-8")
            (self.installed / "versions" / VERSION_NAME / "MANIFEST.json").write_text(
                json.dumps({"format": manifest.FORMAT, "files": {}, "python": {"name": "py313"}}), "utf-8")
            self.python.parent.mkdir(parents=True)
            self.python.write_bytes(b"")
        self.path_python, self.which_calls = path_python, []
        self.user_path, self.stale = f"C:\\Tools;{self.installed}", None
        self.launcher_writes = []

    def setup(self, root, environ):
        world = self

        class FakeSetup:
            installed = world.installed

            def config(self):
                if world.config_error:
                    raise setup_store.SetupError("config.json cannot be read; fix or remove it, then run again")
                return world.config

            def stores(self, force_on=False):
                return world.personal, world.team

            def relay_clone(self):
                return world.clone

        return FakeSetup()

    def run(self, args):
        self.runs.append(list(args))
        if args[0] == PATH_PYTHON:  # a program found on the PATH is never started (round 2, finding 2)
            raise AssertionError(f"a Python from the PATH was started: {args}")
        if check.PROBE in args:
            return (0, "3.13.1\n", "") if self.python_ok else (9, "", "not found")
        if check.MISSING in args:
            return 0, json.dumps([name for name in args[args.index(check.MISSING) + 1:] if name in self.missing]), ""
        if "pip" in args:
            self.restricted.append(Path(args[args.index("-r") + 1]).read_text("utf-8"))
            self.missing = []
            return 0, "", ""
        raise AssertionError(args)

    def do_clone(self, repository, clone):
        self.clones.append(repository)
        (clone / ".git").mkdir(parents=True)

    def patches(self):
        return [mock.patch.object(check, "_setup", self.setup), mock.patch.object(check, "_run", self.run),
                mock.patch("shutil.which", self.which),  # a Python on the PATH exists; check must not look for it
                mock.patch.object(check, "_relay_public", lambda person, computer: "relay-public-text"),
                mock.patch.object(check, "_admitted", lambda *a: self.admitted),
                mock.patch.object(check, "_clone", self.do_clone),
                mock.patch.object(check, "_root", lambda environ: self.folder),
                mock.patch.object(check, "_user_path", lambda: (self.user_path, 2)),
                mock.patch.object(check, "_set_user_path", self.set_path),
                mock.patch("install.launcher.stale", lambda root: self.stale),
                mock.patch("install.launcher.write", self.write_launcher)]

    def which(self, name, *args, **kwargs):
        self.which_calls.append(name)
        return PATH_PYTHON if name in ("python", "python3", "py") else None

    def set_path(self, value, kind):
        self.user_path = value

    def write_launcher(self, root):
        self.launcher_writes.append(root)
        self.stale = None

    def main(self, test, words=()):
        for patch in self.patches():
            patch.start()
            test.addCleanup(patch.stop)
        out, err = io.StringIO(), io.StringIO()
        with redirect_stdout(out), redirect_stderr(err):
            code = check.main(list(words), environ={})
        text = out.getvalue() + err.getvalue()
        for secret in SECRETS:
            test.assertNotIn(secret, text)
        return code, text


@WINDOWS_COPY
class CheckItems(unittest.TestCase):
    def setUp(self):
        (Path(tempfile.gettempdir())).mkdir(exist_ok=True)

    def test_every_item_yes_exits_0(self):
        world = World(self)
        (world.clone / ".git").mkdir(parents=True)
        code, text = world.main(self)
        self.assertEqual(code, 0, text)
        self.assertIn(f"Python for the connectors: yes. {world.python}, 3.13.1", text)
        for name in ("Packages the connectors need", "Personal store", "Team store", "The relay knows this computer",
                     "Relay clone in the layout", "Launcher current", "Root on PATH"):
            self.assertIn(f"{name}: yes", text)
        self.assertIn(f"{check.PATH_INFO}: Connectors started with another Python need the locked packages there. "
                      "To give that Python the packages yourself, run: PYTHON -m pip install --require-hashes", text)
        self.assertNotIn(PATH_PYTHON, text)

    def test_python_runs_as_an_argument_list_with_isolation(self):
        world = World(self)
        world.main(self)
        probe = [run for run in world.runs if check.PROBE in run][0]
        self.assertEqual(probe[:3], [str(world.python), "-I", "-c"])

    def test_no_python_is_no_and_exits_1(self):
        world = World(self)
        world.python_ok = False
        code, text = world.main(self)
        self.assertEqual(code, 1)
        self.assertIn(f"Python for the connectors: no. {check.NO_INTERPRETER.format(python=world.python)}", text)
        self.assertIn("Packages the connectors need: no", text)

    def test_a_python_on_the_path_is_never_looked_up_or_started(self):
        world = World(self)
        world.python_ok = False
        code, text = world.main(self)
        self.assertEqual(code, 1)  # a PATH Python does not make the item yes
        self.assertEqual(world.which_calls, [])  # no lookup on the PATH
        self.assertEqual([run for run in world.runs if run[0] != str(world.python)], [])  # only the installed one
        self.assertIn(f"{check.PATH_INFO}: Connectors started with another Python need the locked packages there.",
                      text)
        self.assertNotIn(PATH_PYTHON, text)

    def test_store_not_enrolled_is_no_with_the_sentence(self):
        world = World(self)
        world.personal.enrolled = False
        code, text = world.main(self)
        self.assertEqual(code, 1)
        self.assertIn(f"Personal store: no. {check.NO_STORE}", text)

    def test_unreadable_store_reads_cannot_be_read_never_no(self):
        world = World(self)
        world.team.unreadable = True
        code, text = world.main(self)
        self.assertEqual(code, 1)
        self.assertIn("Team store: cannot be read: the clone has no policy.json", text)
        self.assertNotIn("Team store: no", text)

    def test_not_admitted_names_the_administrator_step(self):
        world = World(self)
        (world.clone / ".git").mkdir(parents=True)
        world.admitted = False
        code, text = world.main(self)
        self.assertEqual(code, 1)
        self.assertIn("The relay knows this computer: no. Ask an administrator for brain-vault add-computer (own) or "
                      "relay-admit --waiting alec/desk.", text)

    def test_no_team_configured_has_no_team_items(self):
        world = World(self, team=False)
        code, text = world.main(self)
        self.assertEqual(code, 0, text)
        self.assertNotIn("Team store", text)
        self.assertNotIn("relay", text)

    def test_unreadable_configuration_exits_2(self):
        world = World(self)
        world.config_error = True
        code, text = world.main(self)
        self.assertEqual(code, 2)
        self.assertIn("The configuration cannot be read", text)

    def test_unknown_words_exit_2(self):
        code, text = World(self).main(self, ["--force"])
        self.assertEqual(code, 2)


@WINDOWS_COPY
class CheckFix(unittest.TestCase):
    def test_fix_installs_only_the_missing_locked_names_by_hash(self):
        world = World(self, missing=[LOCKED[0]])
        (world.clone / ".git").mkdir(parents=True)
        code, text = world.main(self, ["--fix"])
        self.assertEqual(code, 0, text)
        pip = [run for run in world.runs if "pip" in run]
        self.assertEqual(len(pip), 1)
        self.assertEqual(pip[0][:2], [str(world.python), "-I"])
        for flag in ("--require-hashes", "--no-deps", "--only-binary=:all:"):
            self.assertIn(flag, pip[0])
        restricted = world.restricted[0]
        self.assertTrue(restricted.lower().startswith(f"{LOCKED[0]}=="), restricted)
        self.assertIn("--hash=sha256:", restricted)
        for other in LOCKED[1:]:
            self.assertNotIn(f"\n{other}==", "\n" + restricted.lower())

    def test_fix_never_installs_into_or_asks_a_python_from_the_path(self):
        world = World(self, missing=[LOCKED[0]])
        (world.clone / ".git").mkdir(parents=True)
        code, text = world.main(self, ["--fix"])
        self.assertEqual(code, 0, text)
        self.assertEqual([run[0] for run in world.runs if "pip" in run], [str(world.python)])
        self.assertEqual([run for run in world.runs if run[0] == PATH_PYTHON and check.PROBE not in run], [])

    def test_without_an_installed_copy_the_item_is_no_and_fix_runs_no_pip(self):
        world = World(self, missing=[LOCKED[0]], installed=False)
        (world.clone / ".git").mkdir(parents=True)
        code, text = world.main(self, ["--fix"])
        self.assertEqual(code, 1)
        self.assertIn(f"Python for the connectors: no. {check.NO_INSTALLED}", text)
        self.assertIn("Packages the connectors need: no", text)
        self.assertNotIn("Launcher current", text)  # no installed copy: no launcher item
        self.assertFalse([run for run in world.runs if "pip" in run])
        self.assertIn(f"{check.PATH_INFO}: Connectors started", text)

    def test_a_missing_interpreter_file_is_no_and_fix_runs_no_pip(self):
        world = World(self, missing=[LOCKED[0]])
        (world.clone / ".git").mkdir(parents=True)
        world.python.unlink()
        code, text = world.main(self, ["--fix"])
        self.assertEqual(code, 1)
        self.assertIn(f"Python for the connectors: no. {check.NO_INTERPRETER.format(python=world.python)}", text)
        self.assertFalse([run for run in world.runs if "pip" in run])
        self.assertFalse([run for run in world.runs if run[0] == str(world.python)])

    def test_no_missing_package_runs_no_pip(self):
        world = World(self)
        world.main(self, ["--fix"])
        self.assertFalse([run for run in world.runs if "pip" in run])

    def test_fix_clones_only_when_absent(self):
        world = World(self)
        code, text = world.main(self)
        self.assertIn("Relay clone in the layout: no", text)
        self.assertEqual(world.clones, [])  # check alone changes nothing
        code, text = world.main(self, ["--fix"])
        self.assertEqual(world.clones, ["acme/brain-team"])
        self.assertIn("Relay clone in the layout: yes", text)
        world.main(self, ["--fix"])
        self.assertEqual(world.clones, ["acme/brain-team"])  # present: not cloned again

    def test_fix_rewrites_a_stale_launcher_and_puts_the_root_on_path(self):
        world = World(self, installed=True)
        (world.clone / ".git").mkdir(parents=True)
        world.user_path = "C:\\Tools"
        world.stale = "C:\\x\\brain-vault.cmd does not exist."
        code, text = world.main(self)
        self.assertEqual(code, 1)
        self.assertIn("Launcher current: no.", text)
        self.assertIn("Root on PATH: no.", text)
        code, text = world.main(self, ["--fix"])
        self.assertEqual(code, 0, text)
        self.assertEqual(world.launcher_writes, [world.installed])
        self.assertTrue(world.user_path.endswith(f";{world.installed}"))
        self.assertTrue(world.user_path.startswith("C:\\Tools;"))

    def test_failed_pip_keeps_the_item_no(self):
        world = World(self, missing=[LOCKED[0]])
        (world.clone / ".git").mkdir(parents=True)
        original = world.run

        def failing(args):
            if "pip" in args:
                world.runs.append(list(args))
                return 1, "", "ERROR: hash mismatch " + "x" * 700
            return original(args)

        world.run = failing
        code, text = world.main(self, ["--fix"])
        self.assertEqual(code, 1)
        self.assertIn("Packages the connectors need: fix failed: pip could not install", text)
        self.assertIn("Packages the connectors need: no.", text)
        self.assertLess(len(text.split("fix failed:")[1].splitlines()[0]), 700)


class PlainNamesTest(unittest.TestCase):
    def test_the_old_three_names_appear_nowhere_in_scripts(self):  # card CARD-20261212-090217 T26, E27, C11
        for path in SCRIPTS.rglob("*.py"):
            text = path.read_text("utf-8")
            for old in ("Connectors' Python", "Locked packages there", "relay.json names this key"):
                self.assertNotIn(old, text, f"{path.name}: {old}")



class LockOfThisComputer(unittest.TestCase):
    def test_a_mac_is_compared_with_its_own_chips_packages(self):  # 2.5.5, found by the Mac rehearsal
        for chip in deps.MAC_MACHINES:
            with mock.patch.object(check, "sys", mock.Mock(platform="darwin")), \
                    mock.patch.object(check.platform, "machine", return_value=chip):
                lock = check._lock()
            self.assertEqual(lock.name, f"requirements-darwin-{chip}.lock")
            self.assertNotIn("pywin32-ctypes", deps.locked_names(lock))
        with mock.patch.object(check, "sys", mock.Mock(platform="win32")):
            self.assertEqual(check._lock(), deps.LOCK)


if __name__ == "__main__":
    unittest.main()
