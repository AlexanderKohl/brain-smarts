"""Stage 4 wiring (design credential-admin-stage-4.md 2, 4, 5 and decision 9): start.py's install and
rollback, its tray, cli and self-check; the migration move of install/migrate.py and first.py's use of
it; setup_store.py's guard and its add-computer hint.

start.py install and rollback hold install.lock before anything else and refuse a second one, ask through
install_confirm.ask, and exit 0 only once the switch is made; tray runs vault_tray.main in this process; cli
takes brain_secrets.py; the self-check asks inventory.keyring_backend. The move is shown and confirmed,
fences the old clones and the old vault by the locks the agent's own writes take, refuses a dirty or
ahead clone inside the fence, builds each clone afresh, compares heads and the checkpoint, copies the
configuration and the vault data, writes the layout last, leaves every old place as it was, and resumes
after a crash without building again what it recorded; finish retires the old configuration, rewrites
the autostart and restarts the tray once each. setup_store.py refuses from the checkout once installed."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import hashlib
import io
import json
import os
import shutil
import subprocess
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
SCRIPTS = SKILL / "scripts"
sys.path.insert(0, str(SCRIPTS))

import child_process  # noqa: E402
import install_confirm  # noqa: E402
import setup_store  # noqa: E402
from install import first, layout, migrate, mirror, source, start, switch  # noqa: E402
from secret_store.errors import SecretStoreError  # noqa: E402
from secret_store.repo import SecretRepo, repo_lock  # noqa: E402

GIT = shutil.which("git")
IDENTITY = ["-c", "user.name=Test Person", "-c", "user.email=test.person@example.com"]
ORIGIN = "https://example.com/owner/brain.git"
NAME = "1.0.0-aaaaaaaaaaaa"


def temporary(case, prefix):
    folder = Path(tempfile.mkdtemp(prefix=prefix))
    case.addCleanup(shutil.rmtree, folder, True)
    return folder


def git(*args, cwd=None):
    done = subprocess.run([GIT, *IDENTITY, *args], cwd=cwd, capture_output=True)
    if done.returncode != 0:
        raise AssertionError(f"git {args} failed: {done.stderr.decode()}")
    return done.stdout.decode().strip()


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def remote_with_clone(base: Path, name: str, message: str = "update") -> tuple[str, Path]:
    """A bare remote with one commit on main, and an old clone of it; (the remote's file URL, the clone)."""
    bare = base / "remotes" / f"{name}.git"
    git("init", "--bare", "-q", "-b", "main", str(bare))
    work = base / "work" / name
    git("init", "-q", "-b", "main", str(work))
    (work / "policy.json").write_text("{}", "utf-8")
    git("add", "policy.json", cwd=work)
    git("commit", "-q", "-m", message, cwd=work)
    url = bare.as_uri()
    git("push", "-q", url, "main", cwd=work)
    clone = base / "dev" / name
    git("clone", "-q", url, str(clone))
    return url, clone


# -- start.py -------------------------------------------------------------------------------------------
class Entries(unittest.TestCase):
    def setUp(self):
        saved = list(sys.argv)
        self.addCleanup(setattr, sys, "argv", saved)

    def test_cli_takes_the_script_with_or_without_py(self):
        seen = []
        with mock.patch("runpy.run_module", lambda module, run_name, alter_sys: seen.append((module, list(sys.argv)))):
            self.assertEqual(start.run_entry("cli", ["brain_secrets.py", "list", "--json"]), 0)
            self.assertEqual(start.run_entry("cli", ["vaultctl", "status"]), 0)
        self.assertEqual(seen, [("brain_secrets", ["brain_secrets.py", "list", "--json"]),
                                ("vaultctl", ["vaultctl.py", "status"])])
        with self.assertRaises(start.Refused):
            start.run_entry("cli", ["migrate_to_store.py"])

    def test_tray_runs_vault_tray_main_in_this_process(self):
        calls = []
        tray = types.ModuleType("vault_tray")
        tray.main = lambda argv: calls.append(argv) or 4
        with mock.patch.dict(sys.modules, {"vault_tray": tray}), mock.patch("runpy.run_module") as run_module:
            self.assertEqual(start.run_entry("tray", ["--no-prompt"]), 4)
        self.assertEqual(calls, [["--no-prompt"]])
        run_module.assert_not_called()

    def test_the_self_check_asks_the_inventory_allowlist(self):
        tray = types.ModuleType("vault_tray")
        tray.self_check = lambda vault: 0
        with mock.patch("secret_store.keys._backend", return_value=object()), \
                mock.patch("admin_page.inventory.keyring_backend", side_effect=ValueError("off the allowlist")), \
                mock.patch.dict(sys.modules, {"vault_tray": tray}):
            problems = start.self_check()
        self.assertEqual(len(problems), 1)
        self.assertIn("off the allowlist", problems[0])
        backend = object()
        with mock.patch("secret_store.keys._backend", return_value=backend), \
                mock.patch("admin_page.inventory.keyring_backend", return_value="x") as asked, \
                mock.patch.dict(sys.modules, {"vault_tray": tray}):
            self.assertEqual(start.self_check(), [])
        asked.assert_called_once()
        self.assertIs(asked.call_args.args[0](), backend)  # the backend keys resolved, checked once more

    def test_the_real_allowlist_refuses_another_backend_class(self):
        class Planted:
            pass
        tray = types.ModuleType("vault_tray")
        tray.self_check = lambda vault: 0
        with mock.patch("secret_store.keys._backend", return_value=Planted()), \
                mock.patch.dict(sys.modules, {"vault_tray": tray}):
            problems = start.self_check()
        self.assertEqual(len(problems), 1)
        self.assertIn("not on the allowlist of admin_page/inventory.py", problems[0])


class Offer:
    version, commit, author, date, changed_files = "1.1.0", "b" * 40, "Someone", "2026-12-05", ["SKILL.md"]
    name = "1.1.0-bbbbbbbbbbbb"


class InstallAndRollback(unittest.TestCase):
    def setUp(self):
        self.root = temporary(self, "wire-root-")
        (self.root / "current.json").write_text(json.dumps({"current": NAME, "previous": "0.9.0-cccccccccccc"}),
                                                "utf-8")

    def hold_lock(self):
        held = repo_lock(self.root / start.LOCK, timeout=1.0)
        held.__enter__()
        self.addCleanup(held.__exit__, None, None, None)

    def test_a_second_install_is_refused_before_anything_is_read(self):
        self.hold_lock()
        with mock.patch.object(layout, "paths") as paths, self.assertRaises(start.Refused) as refused:
            start.install(self.root, {}, say=lambda line: None)
        paths.assert_not_called()
        self.assertIn("another install or rollback is running", refused.exception.problems[0])

    def test_install_asks_through_install_confirm_and_builds_nothing_when_declined(self):
        places = types.SimpleNamespace(origin_url=ORIGIN, refspec=layout.REFSPEC)
        with mock.patch.object(layout, "paths", return_value=places), mock.patch.object(mirror, "fetch"), \
                mock.patch.object(mirror, "create"), mock.patch.object(source, "offer", return_value=Offer()), \
                mock.patch.object(install_confirm, "ask", return_value=False) as ask, \
                mock.patch.object(start, "build_version") as build:
            self.assertIsNone(start.install(self.root, {}, say=lambda line: None))
        ask.assert_called_once()
        self.assertEqual(ask.call_args.args[0].version, "1.1.0")
        build.assert_not_called()

    def test_a_second_rollback_is_refused_and_one_declined_changes_nothing(self):
        with mock.patch.object(start, "verify", return_value=[]), \
                mock.patch.object(switch, "layout_problems", return_value=[]), \
                mock.patch.object(install_confirm, "ask", return_value=False) as ask, \
                mock.patch.object(switch, "rollback") as rollback:
            self.assertIsNone(start.rollback(self.root, say=lambda line: None))
        self.assertEqual(ask.call_args.kwargs["verb"], "Go back")
        self.assertEqual(ask.call_args.args[0].version, "0.9.0")
        rollback.assert_not_called()
        self.hold_lock()
        with mock.patch.object(start, "verify", return_value=[]) as verify, \
                mock.patch.object(switch, "layout_problems", return_value=[]), self.assertRaises(start.Refused):
            start.rollback(self.root, say=lambda line: None)
        verify.assert_not_called()


class ExitCodes(unittest.TestCase):
    """start.py install and rollback exit 0 only once the switch is made (agent_update._run_entry)."""

    def run_main(self, argv, **results):
        home = temporary(self, "wire-main-")
        patcher = mock.patch.dict(os.environ, {"USERPROFILE": str(home), "HOME": str(home)})
        patcher.start()
        self.addCleanup(patcher.stop)
        root = layout.root(os.environ)
        root.mkdir(parents=True)
        (root / "current.json").write_text(json.dumps({"current": NAME, "previous": "0.9.0-cccccccccccc"}), "utf-8")
        patches = [mock.patch.object(start, "BOOT", lambda version: None),
                   mock.patch.object(start, "boot_version", return_value=root),
                   mock.patch.object(switch, "recover", return_value=None),
                   mock.patch.object(switch, "python_of", return_value=root / "python"),
                   mock.patch.object(switch, "layout_problems", return_value=[]),  # round 4, V1: not what this test proves
                   mock.patch.object(start, "check_interpreter", return_value=[]),
                   mock.patch.object(start, "verify", return_value=[]),
                   mock.patch.object(start, "set_path"),
                   mock.patch.object(start, "admit_tools", return_value={"git_environment": {}}),
                   mock.patch.object(start, "install", **({"side_effect": results["install"]} if callable(
                       results.get("install")) else {"return_value": results.get("install")})),
                   mock.patch.object(start, "rollback", return_value=results.get("rollback"))]
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)
        with mock.patch("sys.stderr", io.StringIO()):
            return start.main(argv, root=root)

    def test_zero_only_once_switched(self):
        self.assertEqual(self.run_main(["install"], install="1.1.0-bbbbbbbbbbbb"), 0)
        self.assertEqual(self.run_main(["install", "--commit", "b" * 40], install=None), start.UNCHANGED)
        self.assertEqual(self.run_main(["rollback"], rollback="0.9.0-cccccccccccc"), 0)
        self.assertEqual(self.run_main(["rollback"], rollback=None), start.UNCHANGED)
        self.assertNotEqual(start.UNCHANGED, 0)

    def test_ask_now_is_the_installers_own_window(self):  # 2.3.0, review 3 H1: no flag stands in for the owner
        import install_confirm
        offered = types.SimpleNamespace(version="1.1.0", commit="b" * 40, author="A", date="d", changed_files=())
        seen = {}

        def install(root, env, commit=None, confirm=None, say=print):
            seen["commit"], seen["answer"] = commit, confirm(offered)
            return "1.1.0-bbbbbbbbbbbb" if seen["answer"] else None
        for answer, code in (("install", 0), ("later", start.UNCHANGED), ("none", start.UNCHANGED)):
            with self.subTest(answer=answer), \
                    mock.patch.object(install_confirm, "ask_now", return_value=answer) as window, \
                    mock.patch.object(start, "_say_refusal") as said:
                self.assertEqual(self.run_main(["install", "--commit", "b" * 40, "--ask-now"], install=install), code)
                window.assert_called_once_with(offered)
                self.assertEqual(seen["commit"], "b" * 40)
                self.assertEqual([install_confirm.LATER] in [c.args[0] for c in said.call_args_list], answer == "later")

    def test_there_is_no_flag_that_skips_the_question(self):
        for extra in (["--confirmed"], ["--yes"], ["--ask-now", "--ask-now"]):
            self.assertNotEqual(self.run_main(["install", "--commit", "b" * 40, *extra], install="1.1.0-bbbbbbbbbbbb"), 0)


# -- the move -------------------------------------------------------------------------------------------
@unittest.skipUnless(GIT, "git is needed")
class Move(unittest.TestCase):
    def setUp(self):
        child_process.admit({}, {})
        base = temporary(self, "wire-move-")
        identity = base / "gitconfig"
        identity.write_text("[user]\n\tname = Test Person\n\temail = test.person@example.com\n", "utf-8")
        patcher = mock.patch.dict(os.environ, {"GIT_CONFIG_GLOBAL": str(identity), "GIT_CONFIG_NOSYSTEM": "1"})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.brain = base / "brain"
        self.root = base / "profile" / ".portable-ai-brain" / "vault"
        self.root.mkdir(parents=True)
        self.personal_url, personal = remote_with_clone(base, "brain-secrets")
        self.relay_url, relay = remote_with_clone(base, "brain-team-relay", message="relay version 1")
        config = self.brain / first.CONFIG_RELATIVE
        config.parent.mkdir(parents=True)
        self.config = {"enabled": True, "person": "tester", "computer": "pc", "personal_repo_url": self.personal_url,
                       "personal_clone": str(personal)}
        config.write_text(json.dumps(self.config), "utf-8")
        self.vault = self.brain / migrate.VAULT_FOLDER
        self.vault.mkdir(parents=True)
        (self.vault / "credentials.vault").write_bytes(b"ciphertext, never read here")
        (self.vault / "token-relay.json").write_text("{}", "utf-8")
        (self.vault / "unrelated.txt").write_text("stays", "utf-8")
        self.places = {"config": config, "personal_clone": personal, "relay_clone": relay,
                       "team_clone": base / "dev" / "brain-team-secrets"}
        self.lines = []

    def plan(self):
        return migrate.plan(self.root, self.brain, self.places, ORIGIN)

    def opener(self, step, overrides):
        """The store's part without keys: SecretRepo.clone_or_open and a pull accepting every commit."""
        self.opened.append((step, dict(overrides)))
        repo = SecretRepo(overrides["personal_clone"], overrides["personal_repo_url"]).clone_or_open()
        repo.pull(lambda commit, files: True)
        return repo.head(), repo.head()

    def move(self, check=lambda: [], answer="yes", **options):
        self.opened = []
        options.setdefault("opener", self.opener)
        migrate.move(self.plan(), check=check, ask=lambda prompt: answer, say=self.lines.append, seconds=0.2,
                     **options)

    def assert_old_layout_untouched(self):
        self.assertEqual(json.loads(self.places["config"].read_text("utf-8")), self.config)
        self.assertTrue((self.places["personal_clone"] / "policy.json").is_file())
        self.assertTrue((self.vault / "credentials.vault").is_file())

    def test_the_move_builds_verifies_copies_and_writes_the_layout_last(self):
        self.move()
        new = self.root / "clones"
        self.assertEqual(git("rev-parse", "HEAD", cwd=new / "brain-secrets"),
                         git("rev-parse", "HEAD", cwd=self.places["personal_clone"]))
        self.assertEqual(git("rev-parse", "HEAD", cwd=new / "brain-team-relay"),
                         git("rev-parse", "HEAD", cwd=self.places["relay_clone"]))
        self.assertEqual(git("remote", "get-url", "origin", cwd=new / "brain-team-relay"), self.relay_url)
        self.assertEqual(git("config", "--local", "user.name", cwd=new / "brain-secrets"), "Test Person")
        self.assertFalse((new / "brain-team-secrets").exists())
        moved = json.loads((self.root / "config" / "secret-store.json").read_text("utf-8"))
        self.assertNotIn("personal_clone", moved)
        self.assertEqual(moved["person"], "tester")
        self.assertEqual(self.opened[0][1]["personal_clone"], new / "brain-secrets")
        self.assertTrue(self.opened[0][1]["enabled"])
        for name in ("credentials.vault", "token-relay.json"):
            self.assertEqual(sha(self.root / "data" / name), sha(self.vault / name))
        self.assertFalse((self.root / "data" / "unrelated.txt").exists())
        paths = layout.paths(self.root)
        self.assertEqual((paths.personal_clone, paths.relay_clone, paths.vault_data, paths.origin_url),
                         (new / "brain-secrets", new / "brain-team-relay", self.root / "data", ORIGIN))
        self.assertEqual(migrate.journal(self.root)["steps"], list(migrate.BEFORE))
        self.assertTrue(migrate.pending(self.root))
        self.assert_old_layout_untouched()

    def test_the_new_clones_hold_no_hard_link_and_borrow_no_object(self):
        # design 8 "Migration" (M-F): nothing of the new clones is shared with the old places in C:\dev
        self.move()
        for clone in ("brain-secrets", "brain-team-relay"):
            folder = self.root / "clones" / clone
            files = [path for path in folder.rglob("*") if path.is_file()]
            self.assertTrue(files, clone)
            self.assertEqual([str(path) for path in files if os.stat(path).st_nlink != 1], [], clone)
            self.assertFalse((folder / ".git" / "objects" / "info" / "alternates").exists(), clone)

    def test_nothing_moves_unless_confirmed(self):
        with self.assertRaises(migrate.Refused):
            self.move(answer="no")
        self.assertFalse((self.root / "config").exists())
        self.assertFalse((self.root / "clones").exists())

    def test_the_check_runs_inside_the_fence_and_a_dirty_clone_refuses_before_anything_moves(self):
        seen = {}

        def check():
            for key, name in (("personal_clone", "secret-store.lock"), ("relay_clone", "relay-change.lock")):
                try:
                    with repo_lock(self.places[key] / ".git" / name, timeout=0.1):
                        seen[key] = "free"
                except SecretStoreError:
                    seen[key] = "fenced"
            return [f"{self.places['personal_clone']}: it has changes not committed (x)"]
        with self.assertRaises(migrate.Refused) as refused:
            self.move(check=check)
        self.assertEqual(seen, {"personal_clone": "fenced", "relay_clone": "fenced"})
        self.assertIn("not committed", refused.exception.problems[0])
        self.assertFalse((self.root / "config" / "secret-store.json").exists())
        self.assertFalse((self.root / "clones").exists())
        self.assertFalse((self.root / layout.LAYOUT).exists())
        with repo_lock(self.places["personal_clone"] / ".git" / "secret-store.lock", timeout=0.1):
            pass  # unfenced after the refusal
        self.assert_old_layout_untouched()

    def test_a_busy_agent_refuses_the_fence(self):
        with repo_lock(self.places["relay_clone"] / ".git" / "relay-change.lock", timeout=0.1):
            with self.assertRaises(migrate.Refused) as refused:
                self.move()
        self.assertIn("busy", refused.exception.problems[0])
        self.assertFalse((self.root / "clones").exists())

    def test_a_head_or_checkpoint_that_does_not_match_refuses_without_a_layout(self):
        for result in (("f" * 40, "f" * 40), (None, None)):
            def opener(step, overrides, result=result):
                head, _ = self.opener(step, overrides)
                return (result[0], result[1]) if result[0] else (head, None)
            with self.assertRaises(migrate.Refused) as refused:
                self.move(opener=opener)
            self.assertTrue("is not the old clone's" in refused.exception.problems[0]
                            or "checkpoint does not read back" in refused.exception.problems[0]
                            or "not pushed" in refused.exception.problems[0])
            self.assertFalse((self.root / layout.LAYOUT).exists())
        self.assert_old_layout_untouched()

    def test_a_crash_is_resumed_without_building_again_what_was_recorded(self):
        def broken_relay(clone, url):
            clone.mkdir(parents=True)
            (clone / "half").write_text("left by a crash", "utf-8")
            raise SecretStoreError("the network went away")
        with self.assertRaises(migrate.Refused):
            self.move(relay=broken_relay)
        steps = migrate.journal(self.root)["steps"]
        self.assertIn("personal", steps)
        self.assertNotIn("relay", steps)
        marker = self.root / "clones" / "brain-secrets" / ".git" / "kept-marker"
        marker.write_text("x", "utf-8")
        self.move()
        self.assertTrue(marker.is_file())  # opened and pulled again, not rebuilt
        self.assertFalse((self.root / "clones" / "brain-team-relay" / "half").exists())  # rebuilt
        self.assertEqual(migrate.journal(self.root)["steps"], list(migrate.BEFORE))

    def test_finish_retires_rewrites_the_autostart_and_restarts_once_each(self):
        self.move()
        (self.root / "current.json").write_text(json.dumps({"current": NAME}), "utf-8")
        autostart, restarts = [], []
        with mock.patch.object(switch, "AUTOSTART", lambda root, name: autostart.append(name)):
            migrate.finish(self.root, say=self.lines.append, ask=lambda prompt: "",
                           check=lambda: [], pull=lambda root, say: None,
                           restart=lambda root, say, ask: restarts.append(root) or "Vault Agent unlocked (pid 1)")
            migrate.finish(self.root, say=self.lines.append, ask=lambda prompt: "",
                           check=lambda: [], pull=lambda root, say: None,
                           restart=lambda root, say, ask: restarts.append(root) or "again")
        self.assertEqual(json.loads(self.places["config"].read_text("utf-8")), {"enabled": True})
        self.assertEqual((autostart, len(restarts)), ([NAME], 1))
        self.assertFalse(migrate.pending(self.root))
        text = "\n".join(self.lines)
        self.assertIn(str(self.places["personal_clone"]), text)
        self.assertIn(str(self.vault / "credentials.vault"), text)
        self.assertNotIn(str(self.vault / "unrelated.txt"), text)
        self.assertTrue((self.vault / "credentials.vault").is_file())


class Restart(unittest.TestCase):
    def setUp(self):
        self.now = [0.0]

    def sleep(self, seconds):
        self.now[0] += seconds

    def test_the_old_tray_quits_then_the_new_one_starts_and_answers(self):
        answers, stamps, launched = [True, True, False], [None, None, (1, 2)], []
        line = migrate.restart_tray(Path("C:/root"), say=lambda text: None, ask=lambda prompt: "",
                                    running=lambda: answers.pop(0), launch=lambda root, args: launched.append(args),
                                    stamp=lambda: stamps.pop(0) if stamps else (1, 2),
                                    status=lambda root: (0, "Vault Agent unlocked (pid 7)"),
                                    clock=lambda: self.now[0], sleep=self.sleep)
        self.assertEqual((line, launched), ("Vault Agent unlocked (pid 7)", [[]]))

    def test_no_state_file_refuses_naming_the_repair(self):
        with self.assertRaises(migrate.Refused) as refused:
            migrate.restart_tray(Path("C:/root"), say=lambda text: None, ask=lambda prompt: "",
                                 running=lambda: False, launch=lambda root, args: None, stamp=lambda: None,
                                 status=lambda root: (0, ""), clock=lambda: self.now[0], sleep=self.sleep, seconds=5)
        self.assertIn("no state file", refused.exception.problems[0])


class FirstResumes(unittest.TestCase):
    def setUp(self):
        profile = temporary(self, "wire-first-")
        patcher = mock.patch.dict(os.environ, {"USERPROFILE": str(profile)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.root = layout.root(os.environ)
        self.root.mkdir(parents=True)
        (self.root / "current.json").write_text(json.dumps({"current": NAME}), "utf-8")
        layout.write(self.root, "https://example.com/t.git")  # an installed root always has config\layout.json
        for patcher in (mock.patch("install.acl.protect"),
                        mock.patch.object(start, "admit_tools", return_value={"git_environment": {}, "tools": {}}),
                        mock.patch.object(first, "repair_needed", return_value=[])):  # the copy verifies
            patcher.start()
            self.addCleanup(patcher.stop)
        self.args = first.build_parser().parse_args([])

    def test_installed_and_finished_refuses(self):
        with self.assertRaises(first.Refused):
            first.run(Path("C:/brain"), {}, self.args, say=lambda line: None)

    def test_installed_with_an_unfinished_move_only_finishes_it(self):
        migrate.record(self.root, "layout")
        with mock.patch.object(migrate, "finish") as finish, mock.patch.object(start, "build_version") as build:
            self.assertEqual(first.run(Path("C:/brain"), {}, self.args, say=lambda line: None), 0)
        finish.assert_called_once()
        build.assert_not_called()

    def test_a_held_install_lock_refuses(self):
        migrate.record(self.root, "layout")
        held = repo_lock(self.root / start.LOCK, timeout=1.0)
        held.__enter__()
        self.addCleanup(held.__exit__, None, None, None)
        with mock.patch.object(migrate, "finish") as finish, self.assertRaises(first.Refused) as refused:
            first.run(Path("C:/brain"), {}, self.args, say=lambda line: None)
        self.assertIn("another install", refused.exception.problems[0])
        finish.assert_not_called()


# -- setup_store.py -------------------------------------------------------------------------------------
class SetupGuard(unittest.TestCase):
    def setUp(self):
        self.root = temporary(self, "wire-setup-") / "vault"
        self.root.mkdir()

    def test_the_checkout_is_refused_once_installed_naming_the_installed_command(self):
        refusal = setup_store.guard_checkout(self.root, False, ["--join", "https://example.com/t.git"], environ={})
        self.assertIn("decision 9", refusal)
        self.assertIn(f"'{self.root / 'start.py'}' cli setup_store.py --join https://example.com/t.git", refusal)
        self.assertIsNone(setup_store.guard_checkout(self.root, True, [], environ={}))
        self.assertIsNone(setup_store.guard_checkout(None, False, [], environ={}))
        warnings = []
        self.assertIsNone(setup_store.guard_checkout(self.root, False, [], environ={setup_store.FROM_CHECKOUT: "1"},
                                                     warn=warnings.append))
        self.assertEqual(len(warnings), 1)

    def test_main_refuses_before_any_step(self):
        setup = mock.MagicMock()
        with mock.patch.object(setup_store, "_installed_root", return_value=self.root), \
                mock.patch.dict(os.environ, {setup_store.FROM_CHECKOUT: ""}), \
                mock.patch("sys.stderr", io.StringIO()) as err:
            self.assertEqual(setup_store.main(["--no-sync"], setup=setup), 2)
        self.assertIn("cli setup_store.py --no-sync", err.getvalue())
        self.assertEqual(setup.method_calls, [])

    def test_the_add_computer_hint_names_the_installed_command(self):
        installed = "\n".join(setup_store.add_computer_hint(self.root))
        self.assertIn("cli brain_secrets.py add-computer", installed)
        self.assertIn(str(self.root / "start.py"), installed)
        checkout = "\n".join(setup_store.add_computer_hint(None))
        self.assertIn("brain_secrets.py add-computer", checkout)
        self.assertNotIn("start.py", checkout)


if __name__ == "__main__":
    unittest.main()
