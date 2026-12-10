"""Packet 4E of Stage 4 (design credential-admin-stage-4.md 7): the page, the configuration, the guard and
the layout readers.

Before an install every reader keeps its 1.0.0 place; once current.json exists store_ops.load_config,
project_repos_root, portable_vault.secret_store_enabled and default_vault_path, token_relay.config_candidates
and team_relay document.clone_path read install.layout (config\\, data\\, clones\\) and never the checkout,
and a broken layout raises instead of falling back; portable_vault.find_brain_root has no fixed-depth
fallback; the checkout's old secret-store.json is retired to {"enabled": true}; the launcher proves the
installed root (its files, the clones of the layout, the bare mirror) and refuses a checkout start on an
installed computer unless BRAIN_VAULT_FROM_CHECKOUT=1; the guard of decision 9 refuses brain_secrets and
vaultctl from the checkout, names the start.py command, allows the development variable with a warning and
lets the installed copy through; the Install update job runs the installed start.py install with -I -B and
refuses at once while install.lock is held; the offer carries the first 20 changed files; the keyring
allowlist accepts the Windows backend by class name only; inventory names the vault data in data\\."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
SCRIPTS = SKILL / "scripts"
sys.path.insert(0, str(SCRIPTS))

import brain_secrets  # noqa: E402
import portable_vault  # noqa: E402
import token_relay  # noqa: E402
import vaultctl  # noqa: E402
from admin_page import inventory, launch  # noqa: E402
from install import layout  # noqa: E402
from secret_store import store_ops  # noqa: E402
from secret_store.errors import SecretStoreError  # noqa: E402
from secret_store.repo import repo_lock  # noqa: E402
from team_relay import document  # noqa: E402

URL = "https://github.com/example/brain.git"
NAME = "1.1.0-0123456789ab"
WINDOWS = sys.platform == "win32"


def temporary(case, prefix):
    folder = Path(tempfile.mkdtemp(prefix=prefix))
    case.addCleanup(shutil.rmtree, folder, True)
    return folder


class Installed(unittest.TestCase):
    """A home folder whose installed root has layout.json and current.json, set as USERPROFILE."""

    install = True

    def setUp(self):
        self.home = temporary(self, "home-4e-")
        patcher = mock.patch.dict(os.environ, {"USERPROFILE": str(self.home), "HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)
        os.environ.pop(portable_vault.FROM_CHECKOUT, None)
        self.root = layout.root(os.environ)
        self.brain = temporary(self, "brain-4e-")
        (self.brain / "CONTRACT.md").write_text("contract\n", "utf-8")
        if self.install:
            self.make_installed()

    def make_installed(self):
        self.root.mkdir(parents=True, exist_ok=True)
        layout.write(self.root, URL)
        (self.root / "current.json").write_text(json.dumps({"current": NAME, "previous": None}), "utf-8")
        version = self.root / "versions" / NAME
        version.mkdir(parents=True)
        (version / "MANIFEST.json").write_text(json.dumps({"format": 1, "files": {}, "python": {"name": "3.13.7"}}),
                                               "utf-8")
        self.paths = layout.paths(self.root)

    def write_config(self, folder, data):
        folder.mkdir(parents=True, exist_ok=True)
        (folder / "secret-store.json").write_text(json.dumps(data), "utf-8")


@unittest.skipUnless(WINDOWS, "Stage 4 is Windows only (decision 6)")
class BeforeAnInstall(Installed):
    install = False

    def test_every_reader_keeps_its_checkout_place(self):
        self.assertIsNone(portable_vault.installed_layout())
        self.assertIsNone(store_ops.installed_layout())
        self.write_config(self.brain / store_ops.CONFIG_RELATIVE.parent, {"enabled": True, "person": "alec"})
        self.assertTrue(portable_vault.secret_store_enabled(self.brain))
        config = store_ops.load_config(brain_root=self.brain)
        self.assertEqual(config["personal_clone"], self.brain.parent / "brain-secrets")
        self.assertEqual(document.clone_path(self.brain), self.brain.parent / "brain-team-relay")
        self.assertEqual(store_ops.project_repos_root(self.brain), self.brain.parent)

    def test_the_guard_lets_the_checkout_through(self):
        portable_vault.guard_checkout("brain_secrets.py", ["status"], here=self.brain / "x.py")

    def test_install_update_needs_an_installed_copy(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr):
            self.assertEqual(brain_secrets.main(["install-update"]), 2)
        self.assertIn("no installed copy", stderr.getvalue())


@unittest.skipUnless(WINDOWS, "Stage 4 is Windows only (decision 6)")
class LayoutReaders(Installed):
    def test_the_store_configuration_is_read_from_config_with_the_layout_clones(self):
        self.write_config(self.brain / store_ops.CONFIG_RELATIVE.parent, {"enabled": False})
        self.write_config(self.paths.config, {"enabled": True, "person": "alec",
                                              "personal_clone": str(self.brain.parent / "old-clone")})
        config = store_ops.load_config(brain_root=self.brain)
        self.assertTrue(config["enabled"])
        self.assertEqual(config["person"], "alec")
        self.assertEqual(config["personal_clone"], self.paths.personal_clone)
        self.assertEqual(config["team_clone"], self.paths.team_clone)
        self.assertEqual(store_ops.config_path(self.brain), self.paths.config / "secret-store.json")
        self.assertEqual(store_ops.project_repos_root(self.brain), self.root / "clones")
        overridden = store_ops.load_config(False, self.brain, personal_clone=str(self.home / "test-clone"))
        self.assertEqual(overridden["personal_clone"], self.home / "test-clone")

    def test_without_the_installed_file_the_store_is_off_and_the_checkout_file_is_not_read(self):
        self.write_config(self.brain / store_ops.CONFIG_RELATIVE.parent, {"enabled": True, "person": "alec"})
        self.assertFalse(store_ops.load_config(brain_root=self.brain)["enabled"])
        self.assertFalse(portable_vault.secret_store_enabled(self.brain))

    def test_secret_store_enabled_and_the_vault_read_the_layout(self):
        self.write_config(self.paths.config, {"enabled": True})
        self.assertTrue(portable_vault.secret_store_enabled(self.brain))
        self.assertEqual(portable_vault.secret_store_config(self.brain), self.paths.config / "secret-store.json")
        self.assertEqual(portable_vault.default_vault_path(), self.root / "data" / "credentials.vault")

    def test_the_relay_clone_is_the_layouts(self):
        self.assertEqual(document.clone_path(self.brain), self.root / "clones" / "brain-team-relay")
        self.assertEqual(document.clone_path(), self.paths.relay_clone)

    def test_token_relay_looks_only_beside_the_installed_vault(self):
        with mock.patch.dict(os.environ, {"PORTABLE_VAULT_PATH": ""}), \
                mock.patch.object(portable_vault, "find_brain_root", side_effect=AssertionError("checkout read")):
            os.environ.pop("PORTABLE_VAULT_PATH")
            found = token_relay.config_candidates(use_agent=False)
        self.assertEqual(found, [self.root / "data" / "token-relay.json"])

    def test_a_broken_layout_raises_instead_of_falling_back(self):
        (self.root / "config" / "layout.json").unlink()
        with self.assertRaises(SecretStoreError):
            store_ops.load_config(brain_root=self.brain)
        with self.assertRaises(SecretStoreError):
            document.clone_path(self.brain)
        with self.assertRaises(portable_vault.CredentialError):
            portable_vault.default_vault_path()
        with self.assertRaises(portable_vault.CredentialError):
            portable_vault.secret_store_enabled(self.brain)
        with self.assertRaises(launch.LaunchRefused):
            launch.store_places(self.brain)

    def test_inventory_names_the_vault_data_in_data(self):
        self.assertEqual(inventory.vault_data(), {name: str(self.root / "data" / name)
                                                  for name in layout.VAULT_DATA_FILES})

    def test_inventory_commands_go_through_the_installed_start(self):
        line = launch.command_line(["status"], self.root)
        python = self.root / "python" / "3.13.7" / "python.exe"
        self.assertEqual(line, f"& '{python}' -I -B '{self.root / 'start.py'}' cli brain_secrets.py status")
        self.assertTrue(launch.command_line(["status"], self.brain).startswith("cd "))


class FindBrainRoot(unittest.TestCase):
    def test_no_fixed_depth_fallback(self):
        folder = temporary(self, "nobrain-4e-")
        with self.assertRaises(portable_vault.CredentialError):
            portable_vault.find_brain_root(folder / "a" / "b" / "c" / "d" / "e.py")
        self.assertNotIn("parents[4]", (SCRIPTS / "portable_vault.py").read_text("utf-8"))

    def test_the_old_configuration_is_retired_to_enabled_true(self):
        brain = temporary(self, "brain-4e-")
        (brain / store_ops.CONFIG_RELATIVE).parent.mkdir(parents=True)
        (brain / store_ops.CONFIG_RELATIVE).write_text(json.dumps({"enabled": True, "person": "alec"}), "utf-8")
        path = store_ops.retire_checkout_config(brain)
        self.assertEqual(json.loads(path.read_text("utf-8")), {"enabled": True})


@unittest.skipUnless(WINDOWS, "Stage 4 is Windows only (decision 6)")
class Guard(Installed):
    def test_the_checkout_is_refused_naming_the_installed_command(self):
        with self.assertRaises(portable_vault.CredentialError) as caught:
            portable_vault.guard_checkout("brain_secrets.py", ["status"], here=self.brain / "brain_secrets.py")
        text = str(caught.exception)
        self.assertIn("Run: brain-vault brain_secrets.py status", text)
        self.assertIn(f"'{self.root / 'start.py'}' cli brain_secrets.py status", text, "no brain-vault.cmd yet")
        self.assertIn("BRAIN_VAULT_FROM_CHECKOUT=1", text)

    def test_launcher_exists_short_brain_vault_line(self):
        (self.root / "brain-vault.cmd").write_text("rem launcher", "utf-8")
        with self.assertRaises(portable_vault.CredentialError) as caught:
            portable_vault.guard_checkout("brain_secrets.py", ["status"], here=self.brain / "brain_secrets.py")
        text = str(caught.exception)
        self.assertIn("Run: brain-vault brain_secrets.py status", text)
        self.assertNotIn("start.py' cli", text, "brain-vault.cmd exists: the short line alone")
        self.assertIn("BRAIN_VAULT_FROM_CHECKOUT=1", text)

    def test_the_development_variable_allows_it_with_a_warning(self):
        lines = []
        environ = {**os.environ, "BRAIN_VAULT_FROM_CHECKOUT": "1"}
        portable_vault.guard_checkout("vaultctl.py", ["unlock"], environ=environ, here=self.brain / "vaultctl.py",
                                      warn=lines.append)
        self.assertEqual(len(lines), 1)
        self.assertIn("warning: vaultctl.py runs from the checkout", lines[0])

    def test_the_installed_copy_passes(self):
        here = self.root / "versions" / NAME / "skill" / "scripts" / "portable_vault.py"
        portable_vault.guard_checkout("brain_secrets.py", ["status"], here=here)

    def test_brain_secrets_refuses_before_any_store_is_opened(self):
        stderr = io.StringIO()
        opened = []
        with contextlib.redirect_stderr(stderr):
            code = brain_secrets.main(["status"], store_factory=lambda: opened.append(1))
        self.assertEqual(code, 2)
        self.assertEqual(opened, [])
        self.assertIn("opens keys only from the installed copy", stderr.getvalue())
        with contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(brain_secrets.main(["--version"]), 0)

    def test_vaultctl_refuses_a_key_and_not_status(self):
        stderr = io.StringIO()
        with contextlib.redirect_stderr(stderr), \
                mock.patch.object(vaultctl, "broker_request", side_effect=AssertionError("agent asked")):
            self.assertEqual(vaultctl.main(["access-token", "--entry", "x"]), 2)
        self.assertIn("opens keys only from the installed copy", stderr.getvalue())
        with contextlib.redirect_stdout(io.StringIO()), \
                mock.patch.object(vaultctl, "broker_status", return_value={"unlocked": False, "pid": 1}):
            self.assertEqual(vaultctl.main(["status"]), 0)

    def test_the_launcher_refuses_a_checkout_start(self):
        with mock.patch.object(launch, "interpreter_paths", return_value=[]), \
                mock.patch.object(launch, "skill_paths", return_value=[]), \
                self.assertRaises(launch.LaunchRefused) as caught:
            launch.prepare(brain_root=self.brain)
        self.assertIn("decision 9", caught.exception.problems[0])


@unittest.skipUnless(WINDOWS, "Stage 4 is Windows only (decision 6)")
class Launcher(Installed):
    def test_the_installed_root_is_told_from_the_path(self):
        skill = self.root / "versions" / NAME / "skill"
        self.assertEqual(launch.installed_root(skill), self.root)
        self.assertIsNone(launch.installed_root(SKILL))
        (self.root / "current.json").unlink()
        self.assertIsNone(launch.installed_root(skill))

    def test_the_proof_covers_the_installed_root(self):
        skill = self.root / "versions" / NAME / "skill"
        for name in ("start.py", "ROOT-MANIFEST.json"):
            (self.root / name).write_text("x", "utf-8")
        self.write_config(self.paths.config, {"enabled": True})
        with mock.patch.object(launch, "SKILL", skill), mock.patch.object(launch, "SCRIPTS", SCRIPTS):
            listed = {os.path.normcase(str(p)) for p in launch.skill_paths(self.root)}
        for path in (self.root, self.root / "versions", skill, self.root / "current.json", self.root / "start.py",
                     self.root / "ROOT-MANIFEST.json", self.paths.config / "layout.json",
                     self.paths.config / "secret-store.json"):
            self.assertIn(os.path.normcase(str(path)), listed, path)
        self.assertNotIn(os.path.normcase(str(self.root / "memory" / "OWNER.md")), listed)

    def test_the_clones_are_the_three_of_the_layout(self):
        self.write_config(self.paths.config, {"checkpoint_dir": str(self.home / "cp"),
                                              "personal_clone": str(self.brain / "old")})
        clones, checkpoint = launch.store_places(self.brain)
        self.assertEqual(clones, [self.paths.personal_clone, self.paths.team_clone, self.paths.relay_clone])
        self.assertEqual(checkpoint, self.home / "cp")

    def test_the_mirror_is_proved_and_checked_bare(self):
        self.paths.mirror.mkdir(parents=True)
        (self.paths.mirror / "config").write_text("[core]\n\tbare = true\n", "utf-8")
        proved, checked = [], []

        def prove(paths):
            proved.extend(paths)
            return []
        gc = SimpleNamespace(resolve_tools=lambda: {"git": "git", "gh": "gh", "ssh": "ssh"}, Refused=Exception,
                             follow=lambda name, path: (path, []), write=lambda *a, **k: {}, gh_environment=lambda *a: {},
                             check_clone=lambda clone, git, env, bare=False: checked.append((clone, bare)))
        with mock.patch.dict(os.environ, {launch.FROM_CHECKOUT: "1"}), \
                mock.patch.object(launch, "interpreter_paths", return_value=[]), \
                mock.patch.object(launch, "skill_paths", return_value=[]), \
                mock.patch.object(launch.proof, "prove", side_effect=prove), \
                mock.patch.object(launch, "gitconfig", gc), \
                mock.patch.object(launch, "_exec_path", return_value=str(self.home)), \
                mock.patch.dict(sys.modules, {"child_process": SimpleNamespace(admit=lambda *a: None)}), \
                contextlib.redirect_stderr(io.StringIO()) as stderr:
            launch.prepare(brain_root=self.brain, runtime=self.home / "rt", tools={"git": "git", "gh": "gh"})
        self.assertIn(self.paths.mirror, proved)
        self.assertIn(self.paths.mirror / "config", proved)
        self.assertIn(self.paths.config / "layout.json", proved)
        self.assertEqual(checked, [(self.paths.mirror, True)])
        self.assertIn("warning: the admin page runs from the checkout", stderr.getvalue())


@unittest.skipUnless(WINDOWS, "Stage 4 is Windows only (decision 6)")
class InstallUpdate(Installed):
    def test_the_job_runs_the_installed_start_install(self):
        calls, lines = [], []

        def run(argv, **kwargs):
            calls.append((argv, kwargs))
            return SimpleNamespace(returncode=0, stdout="Installed 1.1.0\n", stderr="")
        self.assertEqual(launch.install_update(self.root, run=run, say=lines.append), 0)
        argv, kwargs = calls[0]
        self.assertEqual(argv, [str(self.root / "python" / "3.13.7" / "python.exe"), "-I", "-B",
                                str(self.root / "start.py"), "install"])
        self.assertEqual(kwargs["cwd"], str(self.root))
        self.assertEqual(lines, ["Installed 1.1.0"])

    def test_a_held_install_lock_is_refused_at_once(self):
        held, release = threading.Event(), threading.Event()

        def hold():
            with repo_lock(self.root / launch.INSTALL_LOCK):
                held.set()
                release.wait(10)
        thread = threading.Thread(target=hold)
        thread.start()
        held.wait(10)
        try:
            lines = []
            run = mock.Mock(side_effect=AssertionError("started"))
            self.assertEqual(launch.install_update(self.root, run=run, say=lines.append), 1)
            self.assertIn("An install is already running", lines[0])
        finally:
            release.set()
            thread.join(10)
        self.assertTrue(launch.install_lock_free(self.root))

    def test_brain_secrets_install_update_reaches_the_job(self):
        with mock.patch.object(launch, "install_update", return_value=0) as job:
            self.assertEqual(brain_secrets.main(["install-update"]), 0)
        self.assertEqual(job.call_args.args[0], self.root)
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(brain_secrets.main(["install-update", "--now"]), 2)

    def test_the_offer_shows_twenty_files(self):
        files = tuple(f"f{i}.py" for i in range(25))
        found = SimpleNamespace(version="1.1.0", commit="a" * 40, author="A", date="2026-12-05", changed_files=files)
        offer = launch.update_offer(self.root, {}, offer=lambda root, env: found)
        self.assertEqual(offer["changed"], 25)
        self.assertEqual(offer["files"], list(files[:20]))
        self.assertIsNone(launch.update_offer(self.root, {}, offer=lambda root, env: None))


class KeyringAllowlist(unittest.TestCase):
    def test_the_windows_backend_by_class_name_only(self):
        WinVaultKeyring = type("WinVaultKeyring", (), {"__module__": "keyring.backends.Windows"})
        Plain = type("Keyring", (), {"__module__": "keyrings.alt.file"})
        self.assertEqual(inventory.keyring_backend(lambda: WinVaultKeyring()),
                         "keyring.backends.Windows.WinVaultKeyring")
        with self.assertRaises(ValueError):
            inventory.keyring_backend(lambda: Plain())
        from secret_store import keys
        self.assertTrue(inventory.KEYRING_BACKENDS <= keys.ALLOWED_BACKENDS)


if __name__ == "__main__":
    unittest.main()
