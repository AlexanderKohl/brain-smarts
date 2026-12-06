"""Review round 2, packet M (FIXES-round2.md M1 to M6 as changed by PAPER-CHECK-round2.md).

M1: a rerun of the move before the switch applies resync_data's rule against the journal's two-sided record
instead of copying the old data over the new, and of the new places fences only the new vault lock, around
the data step. M2: both sides (old_hashes, new_hashes) are written by note straight after the data step, so a
carried write followed by a new write is no conflict, and a refusal from the clone checks leaves no old
record. M3: finish pulls, checks the heads, then runs the caller's check; clone_problems' repairs name the
push and the commit by hand. M4: only the relay's checkpoint may read back at the old head. M5: a rerun
takes the old places from migration.json, proved before it is read. M6: the old data lock, pull_clones'
default and stop_tray have tests.

The fixture is test_r1_c_migrate.Fixture (test_install_migrate_unit.Move's remotes, clones, configuration and
vault folder), imported as a base class so its tests do not run here again.
"""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import json
import os
import sys
import tempfile
import shutil
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))

import test_r1_c_migrate as r1c  # noqa: E402
from install import first, layout, migrate, switch  # noqa: E402
from secret_store import fileio  # noqa: E402
from secret_store.errors import SecretStoreError  # noqa: E402
from secret_store.repo import repo_lock  # noqa: E402

GIT, NAME, git, sha = r1c.GIT, r1c.NAME, r1c.git, r1c.sha
OLD, NEW, BOTH = b"the old agent wrote this", b"the new agent wrote this", b"written on both sides"


def lock_state(path: Path) -> str:
    """fenced when another handle holds the lock file at path, free otherwise."""
    try:
        with fileio.locked(path, 0.1, lambda: SecretStoreError("busy")):
            return "free"
    except SecretStoreError:
        return "fenced"


def clone_lock_state(clone: Path, name: str = "secret-store.lock") -> str:
    try:
        with repo_lock(clone / ".git" / name, timeout=0.1):
            return "free"
    except SecretStoreError:
        return "fenced"


@unittest.skipUnless(GIT, "git is needed")
class Fixture(r1c.Fixture):
    @property
    def old_vault_file(self) -> Path:
        return self.vault / "credentials.vault"

    @property
    def new_vault_file(self) -> Path:
        return self.new_data / "credentials.vault"

    def move_asking(self, answer: str, **options) -> None:
        """The move with yes to the confirmation and answer to a conflict question; the prompts asked."""
        self.prompts = []

        def ask(prompt):
            self.prompts.append(prompt)
            return "yes" if "Type yes" in prompt else answer
        self.opened = []
        options.setdefault("opener", self.opener)
        migrate.move(self.plan(), check=options.pop("check", lambda: []), ask=ask, say=self.lines.append, seconds=0.2,
                     **options)

    def finish_with(self, autostart=None, **options) -> None:
        """finish with an AUTOSTART of the test's choosing (the default records nothing and succeeds)."""
        current = self.root / "current.json"
        if not current.exists():
            current.write_text(json.dumps({"current": NAME}), "utf-8")
        self.restarts = getattr(self, "restarts", [])
        options.setdefault("ask", lambda prompt: "")
        options.setdefault("check", lambda: [])
        options.setdefault("pull", lambda root, say: None)
        options.setdefault("stop", lambda root, say, ask: None)
        options.setdefault("restart", lambda root, say, ask: self.restarts.append(root) or "ok")
        with mock.patch.object(switch, "AUTOSTART", autostart or (lambda root, name: None)):
            migrate.finish(self.root, say=self.lines.append, seconds=0.2, **options)

    def finish_failing_at_autostart(self, **options) -> None:
        def autostart(root, name):
            raise switch.SwitchError("the Startup shortcut could not be written")
        with self.assertRaises(migrate.Refused) as refused:
            self.finish_with(autostart=autostart, **options)
        self.assertIn("run first.py again", refused.exception.problems[0])

    def recorded(self) -> tuple[dict, dict]:
        data = migrate.journal(self.root)
        return data["old_hashes"], data["new_hashes"]


# -- M1: a rerun of the move before the switch ----------------------------------------------------------
class MoveRerun(Fixture):
    def test_the_first_move_records_both_sides(self):
        self.move()
        old_hashes, new_hashes = self.recorded()
        self.assertEqual(old_hashes, new_hashes)
        self.assertEqual(old_hashes["credentials.vault"], sha(self.old_vault_file))
        self.assertEqual(old_hashes["token-relay-computer-id"], migrate.ABSENT)
        self.assertNotIn("data_hashes", migrate.journal(self.root))

    def test_a_rerun_keeps_what_the_new_copy_wrote(self):
        self.move()
        self.new_vault_file.write_bytes(NEW)  # a tray started from the checkout followed layout.json
        self.move()
        self.assertEqual(self.new_vault_file.read_bytes(), NEW)
        self.assertEqual(self.steps(), list(migrate.BEFORE))
        self.assertEqual(self.recorded()[1]["credentials.vault"], sha(self.new_vault_file))

    def test_a_rerun_carries_what_the_old_agent_wrote(self):
        self.move()
        self.old_vault_file.write_bytes(OLD)
        self.move()
        self.assertEqual(self.new_vault_file.read_bytes(), OLD)
        self.assertIn("  credentials.vault: carried", self.lines)
        self.assertEqual(self.recorded(), (migrate.data_hashes(self.vault), migrate.data_hashes(self.new_data)))

    def test_a_rerun_with_both_sides_changed_refuses_then_asks(self):
        self.move()
        self.old_vault_file.write_bytes(OLD)
        self.new_vault_file.write_bytes(NEW)
        with self.assertRaises(migrate.Refused) as refused:
            self.move()
        self.assertIn("both changed", refused.exception.problems[0])
        self.assertEqual(migrate.journal(self.root)["data_conflict"], ["credentials.vault"])
        self.assertEqual(self.new_vault_file.read_bytes(), NEW)
        self.assertIn("data", self.steps())  # the first move's step stays recorded; the rerun resyncs
        self.move_asking("new")
        self.assertEqual([prompt for prompt in self.prompts if "Type yes" not in prompt][0][:18], "credentials.vault:")
        self.assertEqual(self.new_vault_file.read_bytes(), NEW)
        self.assertEqual(migrate.journal(self.root)["data_conflict"], [])
        self.assertEqual(self.recorded(), (migrate.data_hashes(self.vault), migrate.data_hashes(self.new_data)))

    def test_the_rerun_holds_the_new_vault_lock_only_around_the_data_step(self):
        self.move()
        self.old_vault_file.write_bytes(OLD)
        self.new_vault_file.write_bytes(NEW)
        with self.assertRaises(migrate.Refused):
            self.move()
        seen = {}
        new_lock = self.new_data / migrate.VAULT_LOCK

        def check():
            seen["new vault before the data step"] = lock_state(new_lock)
            return []

        def answer(prompt):
            if "Type yes" in prompt:
                return "yes"
            seen["new vault in the data step"] = lock_state(new_lock)
            seen["new clone in the data step"] = clone_lock_state(self.root / "clones" / "brain-secrets")
            seen["old vault in the data step"] = lock_state(self.vault / migrate.VAULT_LOCK)
            return "old"
        migrate.move(self.plan(), check=check, ask=answer, say=self.lines.append, seconds=0.2, opener=self.opener)
        self.assertEqual(seen, {"new vault before the data step": "free", "new vault in the data step": "fenced",
                                "new clone in the data step": "free", "old vault in the data step": "fenced"})
        self.assertEqual(lock_state(new_lock), "free")
        self.assertEqual(self.new_vault_file.read_bytes(), OLD)

    def test_a_busy_new_vault_refuses_the_data_step(self):
        self.move()
        with fileio.locked(self.new_data / migrate.VAULT_LOCK, 0.1, lambda: AssertionError("free")):
            with self.assertRaises(migrate.Refused) as refused:
                self.move()
        self.assertIn("busy", refused.exception.problems[0])
        self.assertIn(str(self.new_vault_file), refused.exception.problems[0])


# -- M2: the two-sided record, written straight after the data step -------------------------------------
class Record(Fixture):
    def test_a_carried_write_then_a_new_write_is_no_conflict(self):
        self.move()
        self.old_vault_file.write_bytes(OLD)
        self.finish_failing_at_autostart()  # the resync carried the old write; "run first.py again"
        self.assertEqual(self.new_vault_file.read_bytes(), OLD)
        self.assertIn("resynced", self.steps())
        self.new_vault_file.write_bytes(NEW)  # the new copy written before the rerun
        self.finish_with()
        self.assertEqual(self.new_vault_file.read_bytes(), NEW)
        self.assertEqual(self.lines.count("  credentials.vault: carried"), 1)
        self.assertFalse(migrate.pending(self.root))

    def test_only_the_new_side_changed_then_resync_again_keeps_the_new_write(self):
        self.move()
        self.new_vault_file.write_bytes(NEW)
        self.finish_failing_at_autostart()
        self.assertEqual(self.recorded()[1]["credentials.vault"], sha(self.new_vault_file))
        self.assertEqual(self.recorded()[0]["credentials.vault"], sha(self.old_vault_file))
        self.finish_with()
        self.assertEqual(self.new_vault_file.read_bytes(), NEW)
        self.assertEqual(self.old_vault_file.read_bytes(), b"ciphertext, never read here")
        self.assertNotIn("  credentials.vault: carried", self.lines)

    def test_an_answer_of_new_is_recorded_and_not_asked_again(self):
        self.move()
        self.old_vault_file.write_bytes(OLD)
        self.new_vault_file.write_bytes(NEW)
        with self.assertRaises(migrate.Refused):
            self.finish_with()
        prompts = []
        self.finish_failing_at_autostart(ask=lambda prompt: prompts.append(prompt) or "new")
        self.assertEqual(len(prompts), 1)
        self.finish_with(ask=lambda prompt: prompts.append(prompt) or "")
        self.assertEqual(len(prompts), 1)
        self.assertEqual(self.new_vault_file.read_bytes(), NEW)
        self.assertFalse(migrate.pending(self.root))

    def test_the_record_is_written_before_the_clone_checks_refuse(self):
        self.move()
        self.old_vault_file.write_bytes(OLD)
        with self.assertRaises(migrate.Refused) as refused:
            self.finish_with(check=lambda: [f"{self.places['personal_clone']}: it has changes not committed (x)"])
        self.assertIn("not committed", refused.exception.problems[0])
        self.assertNotIn("resynced", self.steps())
        self.assertEqual(self.new_vault_file.read_bytes(), OLD)
        old_hashes, new_hashes = self.recorded()
        self.assertEqual((old_hashes["credentials.vault"], new_hashes["credentials.vault"]), (sha(self.old_vault_file),) * 2)
        self.new_vault_file.write_bytes(NEW)
        self.finish_with()
        self.assertEqual(self.new_vault_file.read_bytes(), NEW)

    def test_a_conflict_leaves_the_record_as_it_was(self):
        self.move()
        before = self.recorded()
        self.old_vault_file.write_bytes(OLD)
        self.new_vault_file.write_bytes(NEW)
        with self.assertRaises(migrate.Refused):
            self.finish_with()
        self.assertEqual(self.recorded(), before)


# -- M3: pull, the heads, then the check; the repairs by hand ---------------------------------------------
class Order(Fixture):
    def test_finish_pulls_then_checks_the_heads_then_runs_the_check(self):
        self.move()
        pushed = self.push_commit("brain-secrets", "after-the-fence")
        git("pull", "-q", cwd=self.places["personal_clone"])  # the old clone is on origin, ahead of the new one
        order = []

        def pull(root, say):
            order.append("pull")
            self.pull_new(root, say)

        def check():
            order.append("check")
            return []
        self.finish_with(pull=pull, check=check)  # a head check before the pull would say "not pushed"
        self.assertEqual(order, ["pull", "check"])
        self.assertEqual(git("rev-parse", "HEAD", cwd=self.root / "clones" / "brain-secrets"), pushed)

    def test_a_head_problem_refuses_before_the_check_runs(self):
        self.move()
        self.local_commit(self.places["personal_clone"], "never-pushed")
        checks = []
        with self.assertRaises(migrate.Refused) as refused:
            self.finish_with(pull=self.pull_new, check=lambda: checks.append(1) or [])
        self.assertIn("not pushed", refused.exception.problems[0])
        self.assertEqual(checks, [])

    def test_clone_problems_name_the_push_and_the_commit_by_hand(self):
        base = self.base
        clones = {key: self.places[key] for key in first.CLONE_NAMES}
        env = {"PATH": os.path.dirname(GIT), "GIT_CONFIG_NOSYSTEM": "1", "HOME": str(base),
               "GIT_CONFIG_GLOBAL": os.environ["GIT_CONFIG_GLOBAL"],
               **{k: os.environ[k] for k in ("SYSTEMROOT", "TEMP", "TMP") if k in os.environ}}
        places = {"config": base / "none.json", **clones}
        self.assertEqual(first.clone_problems(places, GIT, env), [])
        self.local_commit(self.places["personal_clone"], "never-pushed")
        (self.places["relay_clone"] / "c.txt").write_text("c\n", "utf-8")
        problems = first.clone_problems(places, GIT, env)
        self.assertEqual(len(problems), 2, problems)
        self.assertIn(f'git -C "{self.places["personal_clone"]}" push', problems[0].split("Repair:")[1])
        self.assertIn("by hand", problems[1].split("Repair:")[1])
        self.assertIn(f'git -C "{self.places["relay_clone"]}" status', problems[1])
        for line in problems:
            self.assertNotIn("agent", line)
            self.assertIn("run first.py again", line)


# -- M4: the checkpoint at the old head is the relay's alone ------------------------------------------------
class Checkpoint(Fixture):
    def test_a_store_checkpoint_at_the_old_head_is_refused_when_origin_is_ahead(self):
        self.push_commit("brain-secrets", "origin-ahead")
        old_head = git("rev-parse", "HEAD", cwd=self.places["personal_clone"])

        def opener(step, overrides):
            head, _ = self.opener(step, overrides)
            self.assertNotEqual(head, old_head)
            return head, old_head
        with self.assertRaises(migrate.Refused) as refused:
            self.move(opener=opener)
        self.assertIn("checkpoint does not read back", refused.exception.problems[0])
        self.assertFalse((self.root / layout.LAYOUT).exists())

    def test_the_relay_checkpoint_at_the_old_head_still_passes(self):
        self.push_commit("brain-team-relay", "relay-ahead")
        self.move()
        self.assertEqual(self.steps(), list(migrate.BEFORE))


# -- M5: the old places of a rerun come from the proved journal -------------------------------------------
class Places(unittest.TestCase):
    def setUp(self):
        self.base = Path(tempfile.mkdtemp(prefix="r2m-places-"))
        self.addCleanup(shutil.rmtree, self.base, True)
        self.brain = self.base / "brain"
        config = self.brain / first.CONFIG_RELATIVE
        config.parent.mkdir(parents=True)
        config.write_text('{"enabled": true}\n', "utf-8")  # retired: the clone keys are gone
        patcher = mock.patch.dict(os.environ, {"USERPROFILE": str(self.base / "profile")})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.root = layout.root(os.environ)
        self.root.mkdir(parents=True)
        self.moved = {"config": str(config), "personal_clone": str(self.base / "elsewhere" / "brain-secrets"),
                      "relay_clone": str(self.base / "elsewhere" / "brain-team-relay"),
                      "team_clone": str(self.base / "elsewhere" / "brain-team-secrets"), "vault_data": str(self.base / "v")}
        for key in first.CLONE_NAMES:
            (Path(self.moved[key]) / ".git").mkdir(parents=True)
        self.proved = []
        self.problems = {}  # a path whose proof fails -> the problem line

        def prove(paths):
            paths = [Path(p) for p in paths]
            self.proved.append(paths)
            return [line for p in paths for key, line in self.problems.items() if Path(key) == p]
        self.proof = types.SimpleNamespace(prove=prove)
        self.runs = []
        for patcher in (mock.patch.object(first, "find_brain_root", return_value=self.brain),
                        mock.patch.object(first, "load_proof", return_value=self.proof),
                        mock.patch.object(first, "run", side_effect=lambda brain, places, args: self.runs.append(places) or 0),
                        mock.patch("sys.stderr")):
            patcher.start()
            self.addCleanup(patcher.stop)

    def journal(self, old=None):
        (self.root / migrate.JOURNAL).write_text(json.dumps({"steps": ["layout", "switched", "retired"],
                                                             "old": self.moved if old is None else old}), "utf-8")

    def normalised(self, paths):
        return {os.path.normcase(os.path.abspath(p)) for p in paths}

    def test_a_rerun_after_retired_takes_the_old_places_from_the_journal(self):
        self.journal()
        self.assertEqual(first.main(["--repository", "brain"]), 0)
        self.assertEqual(self.runs, [{key: Path(self.moved[key]) for key in ("config", *first.CLONE_NAMES)}])
        proved = self.normalised(p for paths in self.proved for p in paths)
        for key in first.CLONE_NAMES:
            self.assertIn(os.path.normcase(str(Path(self.moved[key]) / ".git" / "config")), proved, key)
        self.assertNotIn(os.path.normcase(str(self.brain.parent / "brain-secrets")), proved)  # not the default

    def test_the_root_and_the_journal_are_proved_before_the_journal_is_read_and_the_clones_after(self):
        self.journal()
        self.assertEqual(first.main(["--repository", "brain"]), 0)
        root_proof = next(i for i, paths in enumerate(self.proved) if self.root / migrate.JOURNAL in paths)
        clones_proof = next(i for i, paths in enumerate(self.proved) if Path(self.moved["personal_clone"]) in paths)
        self.assertLess(root_proof, clones_proof)
        self.assertIn(self.root, self.proved[root_proof])
        scripts = os.path.normcase(os.path.abspath(first.SCRIPTS))
        self.assertTrue(all(scripts not in self.normalised(paths) or i < root_proof
                            for i, paths in enumerate(self.proved)))  # the checkout first

    def test_a_root_whose_proof_fails_refuses_before_the_journal_is_read(self):
        (self.root / migrate.JOURNAL).write_text("not json", "utf-8")
        self.problems[str(self.root)] = f"{self.root}: Modify for Authenticated Users. Repair: x"
        self.assertEqual(first.main(["--repository", "brain"]), first.REFUSED)
        self.assertEqual(self.runs, [])

    def test_a_journal_with_a_relative_or_missing_old_path_refuses(self):
        for old in ({**self.moved, "personal_clone": "clones/brain-secrets"}, {**self.moved, "relay_clone": None},
                    {k: v for k, v in self.moved.items() if k != "team_clone"}):
            self.journal(old)
            self.assertEqual(first.main(["--repository", "brain"]), first.REFUSED, old)
        self.assertEqual(self.runs, [])
        with self.assertRaises(first.Refused) as refused:
            first.journal_places(self.root / migrate.JOURNAL)
        self.assertIn("old.team_clone is not an absolute path", refused.exception.problems[0])

    def test_without_a_journal_the_configuration_decides(self):
        self.assertEqual(first.main(["--repository", "brain"]), 0)
        self.assertEqual(self.runs, [first.old_places(self.brain)])
        self.assertNotIn(self.root, [p for paths in self.proved for p in paths])


# -- M6: the tests the round 1 names promised -----------------------------------------------------------
class DataLock(Fixture):
    def test_the_old_data_lock_is_held_while_the_resync_copies(self):
        self.move()
        self.old_vault_file.write_bytes(OLD)
        self.new_vault_file.write_bytes(NEW)
        with self.assertRaises(migrate.Refused):
            self.finish_with()
        seen = {}

        def answer(prompt):
            seen["old vault"] = lock_state(self.vault / migrate.VAULT_LOCK)
            seen["new vault"] = lock_state(self.new_data / migrate.VAULT_LOCK)
            seen["old clone"] = clone_lock_state(self.places["personal_clone"])
            return "old"
        self.finish_with(ask=answer)
        self.assertEqual(seen, {"old vault": "fenced", "new vault": "fenced", "old clone": "fenced"})
        self.assertEqual(lock_state(self.vault / migrate.VAULT_LOCK), "free")
        self.assertEqual(self.new_vault_file.read_bytes(), OLD)


class PullClones(Fixture):
    def test_each_new_clone_is_pulled_by_its_own_pull(self):
        self.move()
        pulls = []
        with mock.patch.object(migrate, "open_store", side_effect=lambda kind, values: pulls.append((kind, values)) or (None, None)), \
                mock.patch("team_relay.document.pull", side_effect=lambda clone: pulls.append(("relay", clone))):
            migrate.pull_clones(self.root, self.lines.append)
        self.assertEqual([kind for kind, _ in pulls], ["personal", "relay"])  # alphabetical by key; no team clone
        values = pulls[0][1]
        self.assertEqual(values["personal_clone"], self.root / "clones" / "brain-secrets")
        self.assertEqual(values["personal_repo_url"], self.personal_url)
        self.assertNotIn("personal_clone", json.loads((self.root / "config" / "secret-store.json").read_text("utf-8")))
        self.assertEqual(pulls[1][1], self.root / "clones" / "brain-team-relay")
        self.assertEqual(self.lines[-2:], ["  brain-secrets: pulled", "  brain-team-relay: pulled"])

    def test_a_store_clone_without_an_origin_refuses(self):
        self.move()
        config = self.root / "config" / "secret-store.json"
        values = json.loads(config.read_text("utf-8"))
        values.pop("personal_repo_url")
        config.write_text(json.dumps(values), "utf-8")
        git("remote", "remove", "origin", cwd=self.root / "clones" / "brain-secrets")
        with mock.patch.object(migrate, "open_store") as opened, self.assertRaises(migrate.Refused) as refused:
            migrate.pull_clones(self.root, self.lines.append)
        self.assertIn("names no origin", refused.exception.problems[0])
        opened.assert_not_called()


class StopTray(unittest.TestCase):
    def setUp(self):
        self.now = [0.0]
        self.said, self.asked = [], []

    def stop(self, answers, **options):
        return migrate.stop_tray(Path("C:/root"), say=self.said.append, ask=lambda prompt: self.asked.append(prompt) or "",
                                 running=lambda: answers.pop(0) if len(answers) > 1 else answers[0],
                                 clock=lambda: self.now[0], sleep=lambda seconds: self.now.__setitem__(0, self.now[0] + seconds),
                                 **options)

    def test_no_running_agent_returns_without_a_question(self):
        self.stop([False])
        self.assertEqual((self.said, self.asked), ([], []))

    def test_the_owner_quits_the_tray_and_the_agent_stops_answering(self):
        self.stop([True, True, True, False])
        self.assertEqual(len(self.asked), 1)
        self.assertIn("Quit the Vault tray", self.said[0])
        self.assertGreater(self.now[0], 0.0)

    def test_an_agent_still_answering_after_the_wait_refuses(self):
        with self.assertRaises(migrate.Refused) as refused:
            self.stop([True])
        self.assertIn("still answers", refused.exception.problems[0])
        self.assertGreaterEqual(self.now[0], migrate.QUIT_SECONDS)


if __name__ == "__main__":
    unittest.main()
