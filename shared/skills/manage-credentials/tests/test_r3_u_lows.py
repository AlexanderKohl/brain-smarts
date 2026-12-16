"""Review round 3, packet U (FIXES-round3.md U1 to U4 as changed by its section 'After the paper check' and
PAPER-CHECK-round3.md).

U1 (L4): before `switched`, when the places a rerun is given differ from the journal's old, migrate.begin drops
the recorded steps and hashes and says so; with the same places, or after `switched`, the record stays.
U2 (L5): a rerun of the move skips copy_config once `layout` is recorded (not merely `config`: build_clone's
refusal asks for a corrected secret-store.json after `config` is recorded).
U3 (L6): stop_tray counts the old agent as stopped only when its singleton lock is free as well, in the early
return too; a held lock with a silent pipe refuses naming the process to end.
U4 (L9): once installed, PORTABLE_VAULT_PATH is refused with a message, not followed; an explicit path
argument is still honoured.
"""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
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
sys.path.insert(0, str(HERE.parent / "scripts"))

import portable_vault  # noqa: E402
import vault_agent_runtime  # noqa: E402
from install import migrate, move_guards, recovery, start  # noqa: E402
from portable_vault import CredentialError, PortableVault  # noqa: E402

HOLDER = r"""
import os, sys
path = sys.argv[1]
handle = open(path, "a+b")
handle.seek(0, os.SEEK_END)
if handle.tell() == 0:
    handle.write(b"0")
    handle.flush()
handle.seek(0)
if os.name == "nt":
    import msvcrt
    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
else:
    import fcntl
    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
handle.seek(0)
handle.truncate()
handle.write(str(os.getpid()).encode("ascii"))
handle.flush()
print("held", flush=True)
sys.stdin.readline()
"""


class Base(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="r3u-"))
        self.addCleanup(shutil.rmtree, self.base, True)
        self.root = self.base / "root"
        self.root.mkdir()
        self.lines = []

    def plan(self, where: str = "old") -> migrate.Plan:
        folder = self.base / where
        old = {"config": folder / "secret-store.json", "vault_data": folder / "data",
               **{key: folder / name for key, name in migrate.CLONE_FOLDERS.items()}}
        new = {key: self.root / "clones" / name for key, name in migrate.CLONE_FOLDERS.items()}
        new["vault_data"] = self.root / "data"
        config = {}
        if old["config"].is_file():
            config = json.loads(old["config"].read_text("utf-8"))
        return migrate.Plan(root=self.root, brain_root=self.base / "brain", origin_url=(self.base / "o.git").as_uri(),
                            old=old, new=new, urls={}, config=config)

    def write_journal(self, plan_: migrate.Plan, steps, **values) -> None:
        data = {"steps": list(steps), "old": {key: str(path) for key, path in plan_.old.items()},
                "new": {key: str(path) for key, path in plan_.new.items()}, "old_hashes": {"credentials.vault": "a"},
                "new_hashes": {"credentials.vault": "b"}, "data": ["credentials.vault"], "data_conflict": []}
        data.update(values)
        (self.root / migrate.JOURNAL).write_text(json.dumps(data), "utf-8")


# -- U1 ------------------------------------------------------------------------------------------------------
class OldPlaces(Base):
    def test_other_places_before_the_switch_drop_the_recorded_steps_and_hashes_and_say_so(self):
        self.write_journal(self.plan("first"), migrate.BEFORE[:6])
        now = self.plan("corrected")
        migrate.begin(now, say=self.lines.append)
        data = migrate.journal(self.root)
        self.assertEqual(data["steps"], [])
        for name in ("data", "data_conflict", "new_hashes", "old_hashes"):
            self.assertNotIn(name, data)
        self.assertEqual(data["old"], {key: str(path) for key, path in now.old.items()})
        self.assertEqual(len(self.lines), 1)
        self.assertIn("differ", self.lines[0])
        self.assertIn(str(self.root / migrate.JOURNAL), self.lines[0])

    def test_the_same_places_keep_the_record(self):
        self.write_journal(self.plan(), migrate.BEFORE[:6])
        migrate.begin(self.plan(), say=self.lines.append)
        data = migrate.journal(self.root)
        self.assertEqual(data["steps"], list(migrate.BEFORE[:6]))
        self.assertEqual(data["old_hashes"], {"credentials.vault": "a"})
        self.assertEqual(self.lines, [])

    def test_after_the_switch_the_record_stays(self):
        self.write_journal(self.plan("first"), (*migrate.BEFORE, "switched"))
        with self.assertRaises(migrate.Refused):  # round 4, W1: other places after `layout` refuse, the record stays whole
            migrate.begin(self.plan("corrected"), say=self.lines.append)
        self.assertEqual(migrate.journal(self.root)["steps"], [*migrate.BEFORE, "switched"])
        self.assertEqual(self.lines, [])

    def test_a_rerun_with_other_places_copies_the_data_afresh(self):
        first = self.plan("first")
        self.write_journal(first, migrate.BEFORE[:7])  # before `layout`: from there on (round 4, W1) other places refuse
        now = self.plan("corrected")
        now.old["vault_data"].mkdir(parents=True)
        (now.old["vault_data"] / "credentials.vault").write_bytes(b"from the corrected place")
        migrate.move(now, check=lambda: [], ask=lambda prompt: "yes", say=self.lines.append, seconds=0.2)
        self.assertEqual((self.root / "data" / "credentials.vault").read_bytes(), b"from the corrected place")
        self.assertEqual(migrate.journal(self.root)["steps"], list(migrate.BEFORE))


# -- U2 ------------------------------------------------------------------------------------------------------
class CopyConfig(Base):
    def setUp(self):
        super().setUp()
        (self.base / "old").mkdir()
        (self.base / "old" / "secret-store.json").write_text(json.dumps({"enabled": True, "person": "p"}), "utf-8")
        self.live = self.root / "config" / "secret-store.json"
        self.live.parent.mkdir()
        self.live.write_text(json.dumps({"enabled": True, "person": "p", "team_repo_url": "joined"}), "utf-8")

    def rerun(self, steps) -> None:
        plan_ = self.plan()
        self.write_journal(plan_, steps)
        migrate.move(plan_, check=lambda: [], ask=lambda prompt: "yes", say=self.lines.append, seconds=0.2)

    def test_a_rerun_after_layout_leaves_the_live_configuration(self):
        self.rerun(migrate.BEFORE)
        self.assertEqual(json.loads(self.live.read_text("utf-8"))["team_repo_url"], "joined")

    def test_a_rerun_with_config_but_not_layout_recorded_refuses_and_leaves_the_live_file(self):
        # since review round 9 (BB3) replace_guard refuses to replace a file that holds another configuration
        before = self.live.read_bytes()
        with self.assertRaises(migrate.Refused) as refused:
            self.rerun(migrate.BEFORE[:3])
        message = str(refused.exception)
        self.assertIn(str(self.live), message)
        self.assertIn(str(self.base / "old" / "secret-store.json"), message)
        self.assertIn("team_repo_url", message)
        self.assertIn(move_guards.finished_row(self.root), message)
        self.assertEqual(self.live.read_bytes(), before)


# -- U3 ------------------------------------------------------------------------------------------------------
# Off Windows stop_tray asks nothing: it boots the login item out and signals the agent (tests/test_mac_start.py, T13).
WINDOWS_QUIT = "the owner quits the tray from its icon on Windows only"


class StopTray(unittest.TestCase):
    def setUp(self):
        self.now = [0.0]
        self.said, self.asked = [], []

    def stop(self, answering, holders, **options):
        return migrate.stop_tray(Path("C:/root"), say=self.said.append,
                                 ask=lambda prompt: self.asked.append(prompt) or "",
                                 running=lambda: answering.pop(0) if len(answering) > 1 else answering[0],
                                 held=lambda: holders.pop(0) if len(holders) > 1 else holders[0],
                                 clock=lambda: self.now[0],
                                 sleep=lambda seconds: self.now.__setitem__(0, self.now[0] + seconds), **options)

    @unittest.skipUnless(os.name == "nt", WINDOWS_QUIT)
    def test_a_held_lock_with_a_silent_pipe_is_not_stopped(self):
        self.stop([False], ["process 42, which holds x", "process 42, which holds x", None])
        self.assertEqual(len(self.asked), 1)
        self.assertIn("Quit the Vault tray", self.said[0])

    def test_a_lock_held_after_the_wait_refuses_naming_the_process(self):
        with self.assertRaises(migrate.Refused) as refused:
            self.stop([False], ["process 42, which holds x"])
        self.assertIn("process 42", refused.exception.problems[0])
        self.assertIn(recovery.repair("old-agent-holds-lock", start, holder="process 42, which holds x"),
                      refused.exception.problems[0])
        self.assertGreaterEqual(self.now[0], migrate.QUIT_SECONDS)

    def test_silent_pipe_and_free_lock_return_without_a_question(self):
        self.stop([False], [None])
        self.assertEqual((self.said, self.asked), ([], []))


class SingletonHolder(unittest.TestCase):
    def setUp(self):
        folder = Path(tempfile.mkdtemp(prefix="r3u-lock-"))
        self.addCleanup(shutil.rmtree, folder, True)
        self.path = folder / "agent.singleton"
        patcher = mock.patch.object(vault_agent_runtime, "singleton_lock_path", return_value=self.path)
        patcher.start()
        self.addCleanup(patcher.stop)

    def hold(self) -> subprocess.Popen:
        child = subprocess.Popen([sys.executable, "-I", "-c", HOLDER, str(self.path)], stdin=subprocess.PIPE,
                                 stdout=subprocess.PIPE, text=True)
        self.addCleanup(child.wait, 30)
        self.addCleanup(child.stdin.close)
        self.assertEqual(child.stdout.readline().strip(), "held")
        return child

    def test_no_file_and_a_free_lock_are_free(self):
        self.assertIsNone(migrate.singleton_holder())
        self.path.write_bytes(b"123")
        self.assertIsNone(migrate.singleton_holder())
        self.assertEqual(self.path.read_bytes(), b"123")  # tried, never written

    def test_a_held_lock_names_its_holder(self):
        self.hold()
        holder = migrate.singleton_holder()
        self.assertIsNotNone(holder)
        self.assertIn(str(self.path), holder)

    @unittest.skipUnless(os.name == "nt", WINDOWS_QUIT)
    def test_stop_tray_by_default_waits_for_the_real_lock(self):
        self.hold()
        now, said = [0.0], []
        with self.assertRaises(migrate.Refused) as refused:
            migrate.stop_tray(Path("C:/root"), say=said.append, ask=lambda prompt: "", running=lambda: False,
                              clock=lambda: now[0], sleep=lambda seconds: now.__setitem__(0, now[0] + seconds))
        self.assertIn("Quit the Vault tray", said[0])
        self.assertIn(str(self.path), refused.exception.problems[0])


# -- U4 ------------------------------------------------------------------------------------------------------
class VaultPathVariable(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="r3u-vault-"))
        self.addCleanup(shutil.rmtree, self.base, True)
        self.variable = self.base / "elsewhere" / "credentials.vault"
        self.layout = types.SimpleNamespace(vault_file=lambda name: self.base / "root" / "data" / name)
        patcher = mock.patch.dict(os.environ, {"PORTABLE_VAULT_PATH": str(self.variable)})
        patcher.start()
        self.addCleanup(patcher.stop)

    def installed(self, paths):
        return mock.patch.object(portable_vault, "installed_layout", return_value=paths)

    def test_once_installed_the_variable_is_refused_with_a_message(self):
        with self.installed(self.layout), self.assertRaises(CredentialError) as refused:
            PortableVault()
        message = str(refused.exception)
        self.assertIn("PORTABLE_VAULT_PATH", message)
        self.assertIn(str(self.base / "root" / "data" / "credentials.vault"), message)
        self.assertIn("Repair: remove", message)

    def test_once_installed_an_explicit_path_is_still_honoured(self):
        explicit = self.base / "named" / "credentials.vault"
        with self.installed(self.layout):
            self.assertEqual(PortableVault(explicit).path, explicit)

    def test_before_an_install_the_variable_is_followed(self):
        with self.installed(None):
            self.assertEqual(PortableVault().path, self.variable)


class TokenRelayVault(unittest.TestCase):
    """token_relay --vault passes the path on as an argument, never through PORTABLE_VAULT_PATH (which an
    installed copy refuses)."""

    def test_vault_is_passed_as_the_path_and_not_through_the_variable(self):
        import token_relay

        base = Path(tempfile.mkdtemp(prefix="r3u-relay-"))
        self.addCleanup(shutil.rmtree, base, True)
        named = base / "named" / "credentials.vault"
        layout_ = types.SimpleNamespace(vault_file=lambda name: base / "root" / "data" / name)
        seen = []

        def status(vault, out):
            seen.append((vault, os.environ.get("PORTABLE_VAULT_PATH"), PortableVault(vault).path, PortableVault().path))
            return 0
        environ = {key: value for key, value in os.environ.items() if key.upper() != "PORTABLE_VAULT_PATH"}
        with mock.patch.dict(os.environ, environ, clear=True), \
                mock.patch.object(portable_vault, "installed_layout", return_value=layout_), \
                mock.patch.object(portable_vault, "secret_store_enabled", return_value=False), \
                mock.patch.object(token_relay, "_agent_unlocked", return_value=False), \
                mock.patch.object(token_relay, "_status", side_effect=status):
            self.assertEqual(token_relay.main(["--vault", str(named), "status"]), 0)
            self.assertNotIn("PORTABLE_VAULT_PATH", os.environ)
        self.assertEqual(seen, [(str(named), None, named, base / "root" / "data" / "credentials.vault")])


# -- U1 in first.py: the configuration's places decide before `switched` ------------------------------------
class SettledPlaces(unittest.TestCase):
    def setUp(self):
        from install import first, layout

        self.first = first
        self.base = Path(tempfile.mkdtemp(prefix="r3u-settled-"))
        self.addCleanup(shutil.rmtree, self.base, True)
        self.brain = self.base / "brain"
        config = self.brain / first.CONFIG_RELATIVE
        config.parent.mkdir(parents=True)
        config.write_text('{"enabled": true}\n', "utf-8")
        patcher = mock.patch.dict(os.environ, {"USERPROFILE": str(self.base / "profile"),
                                               "HOME": str(self.base / "profile")})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.root = layout.root(os.environ)
        self.root.mkdir(parents=True)
        self.recorded = {key: str(self.base / "first-run" / key) for key in ("config", *first.CLONE_NAMES)}
        self.proved = []
        self.proof = types.SimpleNamespace(prove=lambda paths: self.proved.append(list(paths)) or [])

    def journal(self, steps) -> None:
        (self.root / migrate.JOURNAL).write_text(json.dumps({"steps": list(steps), "old": self.recorded}), "utf-8")

    def test_before_the_switch_the_configuration_decides(self):
        self.journal(migrate.BEFORE[:5])
        self.assertEqual(self.first.settled_places(self.brain, self.proof), self.first.old_places(self.brain))
        self.assertIn(self.root / migrate.JOURNAL, self.proved[0])  # still proved before it is read

    def test_after_the_switch_the_journal_decides(self):
        self.journal((*migrate.BEFORE, "switched"))
        self.assertEqual(self.first.settled_places(self.brain, self.proof),
                         {key: Path(value) for key, value in self.recorded.items()})


if __name__ == "__main__":
    unittest.main()
