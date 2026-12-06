"""Review round 1, packet C (FIXES-round1.md C1 and C2 as amended by the paper check's second check).

C1: after the old agent quit, migrate.finish takes the fence again and carries over what the agent wrote
after the fenced copy: a data file whose old hash changed since the copy while the new one did not is
copied old over new; a file changed on both sides refuses, naming both files, and the rerun asks which
to keep (typed old or new); a file absent at the copy and created since is copied; one recorded and now
absent, with the new one unchanged, is removed from the new copy, and only while the old folder exists;
nothing is resynced once `launched` is recorded. The caller's check runs again, the new clones are pulled,
and each old clone's head must be an ancestor of the new one's.

C2: the head check of the move refuses only when the old clone's head is not an ancestor of the new head
(origin ahead of the old clone is accepted, for the store clones and the relay whose checkpoint is the old
head); a diverged clone is refused; a commit the new clone does not hold (git exits 128) is reported as
not pushed.

The fixture is the one of test_install_migrate_unit.Move (imported as functions, so its tests do not run
here again): two bare remotes with an old clone each, a configuration and a vault folder.
"""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))

import test_install_migrate_unit as wiring  # noqa: E402
from install import migrate, switch  # noqa: E402

GIT, NAME, git, sha = wiring.GIT, wiring.NAME, wiring.git, wiring.sha


@unittest.skipUnless(GIT, "git is needed")
class Fixture(unittest.TestCase):
    setUp, plan, opener, move = wiring.Move.setUp, wiring.Move.plan, wiring.Move.opener, wiring.Move.move

    @property
    def base(self) -> Path:
        return self.root.parents[2]

    @property
    def new_data(self) -> Path:
        return self.root / "data"

    def push_commit(self, name: str, label: str, branch: str = "main") -> str:
        """One more commit in the remote of name, made in its work folder (subject "update": the store's
        pull verifies the commit shape); the commit."""
        work = self.base / "work" / name
        (work / f"{label}.json").write_text(json.dumps({"label": label}), "utf-8")  # the pull reads JSON
        git("add", ".", cwd=work)
        git("commit", "-q", "-m", "update", cwd=work)
        git("push", "-q", (self.base / "remotes" / f"{name}.git").as_uri(), f"HEAD:refs/heads/{branch}", cwd=work)
        return git("rev-parse", "HEAD", cwd=work)

    def local_commit(self, clone: Path, label: str) -> str:
        (clone / f"{label}.json").write_text(json.dumps({"label": label}), "utf-8")
        git("add", ".", cwd=clone)
        git("commit", "-q", "-m", "update", cwd=clone)
        return git("rev-parse", "HEAD", cwd=clone)

    def pull_new(self, root: Path, say) -> None:
        """The test's pull of the new clones (the store's own needs keys): fetch and move main."""
        for name in ("brain-secrets", "brain-team-relay"):
            clone = root / "clones" / name
            if (clone / ".git").is_dir():
                git("fetch", "-q", "origin", cwd=clone)
                git("update-ref", "refs/heads/main", "refs/remotes/origin/main", cwd=clone)

    def finish(self, ask=lambda prompt: "", check=lambda: [], pull=None, restart=None, stop=None):
        current = self.root / "current.json"
        if not current.exists():
            current.write_text(json.dumps({"current": NAME}), "utf-8")
        self.restarts = []
        with mock.patch.object(switch, "AUTOSTART", lambda root, name: None):
            migrate.finish(self.root, check=check, say=self.lines.append, ask=ask,
                           stop=stop or (lambda root, say, ask: None), pull=pull or (lambda root, say: None),
                           restart=restart or (lambda root, say, ask: self.restarts.append(root) or "ok"),
                           seconds=0.2)

    def steps(self) -> list[str]:
        return migrate.journal(self.root)["steps"]


# -- C1: the resync in finish ---------------------------------------------------------------------------
class Resync(Fixture):
    def test_a_write_after_the_fence_is_carried_over(self):
        self.move()
        recorded = migrate.journal(self.root)["new_hashes"]
        self.assertEqual(recorded["credentials.vault"], sha(self.vault / "credentials.vault"))
        self.assertEqual(recorded["token-relay-computer-id"], migrate.ABSENT)
        (self.vault / "credentials.vault").write_bytes(b"rotated after the fence")
        self.finish()
        self.assertEqual((self.new_data / "credentials.vault").read_bytes(), b"rotated after the fence")
        self.assertEqual(sha(self.new_data / "token-relay.json"), sha(self.vault / "token-relay.json"))
        steps = self.steps()
        self.assertLess(steps.index("resynced"), steps.index("retired"))
        self.assertLess(steps.index("retired"), steps.index("launched"))
        self.assertLess(steps.index("launched"), steps.index("restarted"))
        self.assertEqual(len(self.restarts), 1)
        self.assertIn("  credentials.vault: carried", self.lines)

    def test_the_old_data_lock_is_held_while_the_resync_copies(self):
        self.move()
        (self.vault / "credentials.vault").write_bytes(b"later")
        seen = {}

        def check():
            from secret_store.errors import SecretStoreError
            from secret_store.repo import repo_lock
            try:
                with repo_lock(self.places["personal_clone"] / ".git" / "secret-store.lock", timeout=0.1):
                    seen["personal"] = "free"
            except SecretStoreError:
                seen["personal"] = "fenced"
            return []
        self.finish(check=check)
        self.assertEqual(seen, {"personal": "fenced"})

    def test_both_sides_changed_refuses_naming_both_files_and_launches_nothing(self):
        self.move()
        (self.vault / "token-relay.json").write_text('{"old": 1}', "utf-8")
        (self.new_data / "token-relay.json").write_text('{"new": 1}', "utf-8")
        with self.assertRaises(migrate.Refused) as refused:
            self.finish()
        line = refused.exception.problems[0]
        self.assertIn(str(self.vault / "token-relay.json"), line)
        self.assertIn(str(self.new_data / "token-relay.json"), line)
        self.assertIn("old or new", line)
        self.assertEqual((self.new_data / "token-relay.json").read_text("utf-8"), '{"new": 1}')
        self.assertEqual(self.restarts, [])
        self.assertNotIn("resynced", self.steps())
        self.assertNotIn("launched", self.steps())
        self.assertEqual(migrate.journal(self.root)["data_conflict"], ["token-relay.json"])
        self.assertEqual(json.loads(self.places["config"].read_text("utf-8")), self.config)  # not retired

    def test_the_rerun_asks_which_to_keep(self):
        self.move()
        (self.vault / "token-relay.json").write_text('{"old": 1}', "utf-8")
        (self.new_data / "token-relay.json").write_text('{"new": 1}', "utf-8")
        with self.assertRaises(migrate.Refused):
            self.finish()
        prompts = []

        def answer(prompt):
            prompts.append(prompt)
            return "wrong"
        with self.assertRaises(migrate.Refused) as refused:  # the rerun asks; a wrong answer refuses again
            self.finish(ask=answer)
        self.assertEqual(len(prompts), 1)
        self.assertIn("neither old nor new", refused.exception.problems[0])
        self.assertEqual((self.new_data / "token-relay.json").read_text("utf-8"), '{"new": 1}')
        self.finish(ask=lambda prompt: " OLD ")
        self.assertEqual((self.new_data / "token-relay.json").read_text("utf-8"), '{"old": 1}')
        self.assertEqual(migrate.journal(self.root)["data_conflict"], [])
        self.assertFalse(migrate.pending(self.root))

    def test_the_rerun_can_keep_the_new_side(self):
        self.move()
        (self.vault / "credentials.vault").write_bytes(b"old side")
        (self.new_data / "credentials.vault").write_bytes(b"new side")
        with self.assertRaises(migrate.Refused):
            self.finish()
        self.finish(ask=lambda prompt: "new")
        self.assertEqual((self.new_data / "credentials.vault").read_bytes(), b"new side")
        self.assertEqual((self.vault / "credentials.vault").read_bytes(), b"old side")  # the old place untouched
        self.assertIn("  credentials.vault: kept", self.lines)

    def test_only_the_new_side_changed_stands(self):
        self.move()
        (self.new_data / "credentials.vault").write_bytes(b"the new agent wrote this")
        self.finish()
        self.assertEqual((self.new_data / "credentials.vault").read_bytes(), b"the new agent wrote this")

    def test_a_file_created_after_the_fence_is_copied(self):
        self.move()
        self.assertFalse((self.new_data / "token-relay-computer-id").exists())
        (self.vault / "token-relay-computer-id").write_text("pc-1", "utf-8")
        self.finish()
        self.assertEqual((self.new_data / "token-relay-computer-id").read_text("utf-8"), "pc-1")
        self.assertIn("token-relay-computer-id", migrate.journal(self.root)["data"])
        self.assertIn(str(self.vault / "token-relay-computer-id"), "\n".join(self.lines))  # a closing line

    def test_a_recorded_file_the_old_folder_no_longer_holds_is_removed_from_the_new_copy(self):
        self.move()
        (self.vault / "token-relay.json").unlink()
        self.finish()
        self.assertFalse((self.new_data / "token-relay.json").exists())
        self.assertTrue((self.new_data / "credentials.vault").is_file())
        self.assertIn("  token-relay.json: removed", self.lines)

    def test_a_recorded_file_absent_on_both_sides_after_a_new_side_change_is_not_removed(self):
        self.move()
        (self.vault / "token-relay.json").unlink()
        (self.new_data / "token-relay.json").write_text('{"new": 1}', "utf-8")  # both sides changed
        with self.assertRaises(migrate.Refused):
            self.finish()
        self.assertTrue((self.new_data / "token-relay.json").is_file())
        with self.assertRaises(migrate.Refused) as refused:  # old cannot be kept: there is no old
            self.finish(ask=lambda prompt: "old")
        self.assertIn("no longer holds it", refused.exception.problems[0])
        self.assertTrue((self.new_data / "token-relay.json").is_file())

    def test_an_unreachable_old_folder_removes_nothing(self):
        self.move()
        self.vault.rename(self.vault.with_name("gone"))
        self.finish()
        for name in ("credentials.vault", "token-relay.json"):
            self.assertTrue((self.new_data / name).is_file(), name)
        self.assertEqual(len(self.restarts), 1)

    def test_no_resync_after_launched(self):
        self.move()
        migrate.record(self.root, "launched")
        (self.vault / "credentials.vault").write_bytes(b"written by an old tray started again")
        stops = []
        self.finish(stop=lambda root, say, ask: stops.append(root), check=lambda: ["must not run"])
        self.assertEqual(sha(self.new_data / "credentials.vault"),
                         migrate.journal(self.root)["new_hashes"]["credentials.vault"])
        self.assertEqual(stops, [])
        self.assertNotIn("resynced", self.steps())
        self.assertFalse(migrate.pending(self.root))

    def test_the_check_refuses_before_retiring_and_the_resync_is_tried_again(self):
        self.move()
        with self.assertRaises(migrate.Refused) as refused:
            self.finish(check=lambda: [f"{self.places['personal_clone']}: it has changes not committed (x)"])
        self.assertIn("not committed", refused.exception.problems[0])
        self.assertEqual(json.loads(self.places["config"].read_text("utf-8")), self.config)
        self.assertNotIn("resynced", self.steps())
        self.finish()
        self.assertIn("resynced", self.steps())

    def test_a_commit_pushed_after_the_fence_passes_once_the_new_clone_is_pulled(self):
        self.move()
        pushed = self.push_commit("brain-secrets", "after-the-fence")
        git("pull", "-q", cwd=self.places["personal_clone"])  # the old clone is on origin, ahead of the new one
        with self.assertRaises(migrate.Refused) as refused:
            self.finish()  # no pull: the new clone does not hold the old head
        self.assertIn("not pushed", refused.exception.problems[0])
        self.assertIn(str(self.places["personal_clone"]), refused.exception.problems[0])
        self.assertNotIn("resynced", self.steps())
        self.finish(pull=self.pull_new)
        self.assertEqual(git("rev-parse", "HEAD", cwd=self.root / "clones" / "brain-secrets"), pushed)
        self.assertIn("resynced", self.steps())

    def test_an_old_clone_ahead_of_origin_after_the_fence_is_refused_as_not_pushed(self):
        self.move()
        self.local_commit(self.places["personal_clone"], "never-pushed")
        with self.assertRaises(migrate.Refused) as refused:
            self.finish(pull=self.pull_new)
        self.assertIn("not pushed", refused.exception.problems[0])
        self.assertIn("push", refused.exception.problems[0].split("Repair:")[1])
        self.assertEqual(self.restarts, [])

    def test_the_journal_names_the_new_places(self):
        self.move()
        self.assertEqual(Path(migrate.journal(self.root)["new"]["vault_data"]), self.new_data)


# -- C2: the ancestor check of the move ---------------------------------------------------------------
class Ancestry(Fixture):
    def test_an_ancestor_clone_is_accepted_with_the_relay_checkpoint_at_the_old_head(self):
        personal = self.push_commit("brain-secrets", "origin-ahead")
        relay = self.push_commit("brain-team-relay", "relay-ahead")
        old_personal = git("rev-parse", "HEAD", cwd=self.places["personal_clone"])
        self.assertNotEqual(old_personal, personal)
        self.move()
        self.assertEqual(git("rev-parse", "HEAD", cwd=self.root / "clones" / "brain-secrets"), personal)
        self.assertEqual(git("rev-parse", "HEAD", cwd=self.root / "clones" / "brain-team-relay"), relay)
        self.assertEqual(self.steps(), list(migrate.BEFORE))

    def test_a_diverged_clone_is_refused(self):
        self.push_commit("brain-secrets", "origin-ahead")
        git("fetch", "-q", "origin", cwd=self.places["personal_clone"])
        diverged = self.local_commit(self.places["personal_clone"], "another-line")
        # pushed to another branch: the new clone holds the commit, and it is not in main's history
        git("push", "-q", "origin", f"{diverged}:refs/heads/other", cwd=self.places["personal_clone"])
        with self.assertRaises(migrate.Refused) as refused:
            self.move()
        self.assertIn("diverged", refused.exception.problems[0])
        self.assertIn(str(self.places["personal_clone"]), refused.exception.problems[0])
        self.assertFalse((self.root / "config" / "layout.json").exists())

    def test_an_unknown_commit_is_reported_as_not_pushed(self):
        self.local_commit(self.places["personal_clone"], "never-pushed")
        with self.assertRaises(migrate.Refused) as refused:
            self.move()
        self.assertIn("not pushed", refused.exception.problems[0])
        self.assertIn("push", refused.exception.problems[0].split("Repair:")[1])
        self.assertFalse((self.root / "config" / "layout.json").exists())

    def test_ancestry_states(self):
        clone = self.places["personal_clone"]
        head = git("rev-parse", "HEAD", cwd=clone)
        self.assertEqual(migrate.ancestry(clone, head, head), "ancestor")
        self.assertEqual(migrate.ancestry(clone, "f" * 40, head), "unknown")
        later = self.local_commit(clone, "later")
        self.assertEqual(migrate.ancestry(clone, head, later), "ancestor")
        self.assertEqual(migrate.ancestry(clone, later, head), "diverged")

    def test_a_checkpoint_at_neither_head_still_refuses(self):
        def opener(step, overrides):
            head, _ = self.opener(step, overrides)
            return head, "e" * 40
        with self.assertRaises(migrate.Refused) as refused:
            self.move(opener=opener)
        self.assertIn("checkpoint does not read back", refused.exception.problems[0])


if __name__ == "__main__":
    unittest.main()
