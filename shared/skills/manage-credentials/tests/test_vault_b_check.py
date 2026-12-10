"""Packet B of the one-command join (plan credential-one-command-join-stage1-plan.md 5): brain-vault check reads each
item as yes, no or cannot be read from a throwaway root and fake stores; --fix clones only when the clone is
absent, installs only the missing locked names with --require-hashes and rewrites a stale launcher; no fixture
key, fingerprint or token appears in the output; exit codes 0, 1 and 2."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import io
import json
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
from install import deps  # noqa: E402
from secret_store import SecretStoreError  # noqa: E402

PYTHON = r"C:\Fixture\Python313\python.exe"
SECRETS = ("ed25519-PRIVATE-fixture-key-material", "FINGERPRINT-aa11bb22cc33dd44", "ghp_fixtureTokenValue0123456789")
LOCKED = sorted(deps.locked_names(deps.LOCK))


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

    def __init__(self, test, missing=(), team=True, installed=False):
        self.folder = Path(tempfile.mkdtemp(prefix="vault-b-"))
        test.addCleanup(shutil.rmtree, self.folder, True)
        self.personal, self.team = Store(self.folder), Store(self.folder)
        self.missing, self.runs, self.restricted, self.clones = list(missing), [], [], []
        self.clone = self.folder / "clones" / "brain-team-relay"
        self.config = {"team_repo_url": "https://github.com/acme/brain-team"} if team else {}
        self.admitted, self.python_ok, self.config_error = True, True, False
        self.installed = self.folder / "vault" if installed else None
        self.user_path, self.stale = "C:\\Tools", None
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
        if check.PROBE in args:
            return (0, f"{PYTHON}\n3.13.1\n", "") if self.python_ok else (9, "", "not found")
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
                mock.patch.object(check, "_candidates", lambda: [[PYTHON]]),
                mock.patch.object(check, "_relay_public", lambda person, computer: "relay-public-text"),
                mock.patch.object(check, "_admitted", lambda *a: self.admitted),
                mock.patch.object(check, "_clone", self.do_clone),
                mock.patch.object(check, "_root", lambda environ: self.folder),
                mock.patch.object(check, "_user_path", lambda: (self.user_path, 2)),
                mock.patch.object(check, "_set_user_path", self.set_path),
                mock.patch("install.launcher.stale", lambda root: self.stale),
                mock.patch("install.launcher.write", self.write_launcher)]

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


class CheckItems(unittest.TestCase):
    def setUp(self):
        (Path(tempfile.gettempdir())).mkdir(exist_ok=True)

    def test_every_item_yes_exits_0(self):
        world = World(self)
        (world.clone / ".git").mkdir(parents=True)
        code, text = world.main(self)
        self.assertEqual(code, 0, text)
        self.assertIn(f"Connectors' Python: yes. {PYTHON}, 3.13.1", text)
        for name in ("Locked packages there", "Personal store", "Team store", "relay.json names this key",
                     "Relay clone in the layout"):
            self.assertIn(f"{name}: yes", text)
        self.assertNotIn("Launcher current", text)  # no installed copy: no launcher item

    def test_python_runs_as_an_argument_list_with_isolation(self):
        world = World(self)
        world.main(self)
        probe = [run for run in world.runs if check.PROBE in run][0]
        self.assertEqual(probe[:3], [PYTHON, "-I", "-c"])

    def test_no_python_is_no_and_exits_1(self):
        world = World(self)
        world.python_ok = False
        code, text = world.main(self)
        self.assertEqual(code, 1)
        self.assertIn("Connectors' Python: no. No Python answered", text)
        self.assertIn("Locked packages there: no", text)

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
        self.assertIn("relay.json names this key: no. Ask an administrator for brain-vault add-computer (own) or "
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


class CheckFix(unittest.TestCase):
    def test_fix_installs_only_the_missing_locked_names_by_hash(self):
        world = World(self, missing=[LOCKED[0]])
        (world.clone / ".git").mkdir(parents=True)
        code, text = world.main(self, ["--fix"])
        self.assertEqual(code, 0, text)
        pip = [run for run in world.runs if "pip" in run]
        self.assertEqual(len(pip), 1)
        self.assertEqual(pip[0][:2], [PYTHON, "-I"])
        for flag in ("--require-hashes", "--no-deps", "--only-binary=:all:"):
            self.assertIn(flag, pip[0])
        restricted = world.restricted[0]
        self.assertTrue(restricted.lower().startswith(f"{LOCKED[0]}=="), restricted)
        self.assertIn("--hash=sha256:", restricted)
        for other in LOCKED[1:]:
            self.assertNotIn(f"\n{other}==", "\n" + restricted.lower())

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
        self.assertIn("Locked packages there: fix failed: pip could not install", text)
        self.assertIn("Locked packages there: no.", text)
        self.assertLess(len(text.split("fix failed:")[1].splitlines()[0]), 700)


if __name__ == "__main__":
    unittest.main()
