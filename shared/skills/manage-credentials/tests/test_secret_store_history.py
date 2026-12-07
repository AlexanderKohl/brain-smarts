"""The team policy history of the Activity screen (credential skill 1.2.0, secret_store/history.py).

A local clone holds policy.json versions signed with fresh keys, with an object commit between them;
the walk shows each verified version with its writer and words, stops at the first version that does
not verify (shown unverified, no person), reads no object, and says why it stopped. Every key and
name is fictional; no network."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import subprocess
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import history_fixtures as hf
from history_fixtures import Team, add_group, admit_bob, commit, git, new_clone

from secret_store import history, policy  # noqa: E402
from secret_store.repo import SecretRepo  # noqa: E402


def setUpModule():
    hf.git_setup()


def tearDownModule():
    hf.git_teardown()


class Walk(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.clone = new_clone(Path(self._tmp.name))
        self.team = Team()
        self.commits = [commit(self.clone, {"policy.json": self.team.root}, "policy", hf.TIMES[0])]
        commit(self.clone, {"objects/abc.json": {"sealed": "fictional"}}, "update", hf.TIMES[1])
        self.commits.append(commit(self.clone, {"policy.json": self.team.next(admit_bob)}, "policy", hf.TIMES[2]))
        self.commits.append(commit(self.clone, {"policy.json": self.team.next(add_group)}, "policy", hf.TIMES[3]))
        self.repo = SecretRepo(self.clone, "https://example.com/fictional.git")

    def trusted(self):
        return policy.object_hash(self.team.versions[-1])

    def test_three_versions_newest_first_with_writer_words_and_git_time(self):
        found = history.policy_rows(self.repo, self.trusted())
        rows = found["rows"]
        self.assertIsNone(found["cut"])
        self.assertEqual([r["epoch"] for r in rows], [3, 2, 1])
        self.assertEqual([r["commit"] for r in rows], list(reversed(self.commits)))
        self.assertEqual([r["time"] for r in rows], [hf.TIMES[3], hf.TIMES[2], hf.TIMES[0]])
        self.assertTrue(all(r["verified"] and r["person"] == "alice" and r["computer"] == "laptop" for r in rows))
        self.assertTrue(all(r["repository"] == "team" and r["time_source"] == "git" for r in rows))
        self.assertEqual(rows[0]["words"], ["group sales created", "policy epoch 3"])
        self.assertEqual(rows[1]["words"], ["bob admitted", "computer bob/desk admitted", "bob added to group ops",
                                            "policy epoch 2"])
        self.assertEqual(rows[2]["words"], ["team store created", "policy epoch 1"])
        self.assertEqual(sorted(found["policies"]), [1, 2, 3])

    def test_one_version_gives_one_row(self):
        clone = new_clone(Path(self._tmp.name), "single")
        commit(clone, {"policy.json": self.team.root}, "policy", hf.TIMES[0])
        found = history.policy_rows(SecretRepo(clone, "x"), policy.object_hash(self.team.root))
        self.assertEqual([(r["epoch"], r["verified"]) for r in found["rows"]], [(1, True)])
        self.assertIsNone(found["cut"])

    def test_an_empty_clone_gives_no_row(self):
        clone = new_clone(Path(self._tmp.name), "empty")
        self.assertEqual(history.policy_rows(SecretRepo(clone, "x"), None), {"rows": [], "cut": None, "policies": {}})

    def test_a_head_that_is_not_the_verified_policy_is_unverified_and_stops(self):
        found = history.policy_rows(self.repo, "0" * 64)
        self.assertEqual(found["cut"], "history-unverified")
        self.assertEqual(len(found["rows"]), 1)
        row = found["rows"][0]
        self.assertFalse(row["verified"])
        self.assertIsNone(row["person"])
        self.assertIsNone(row["computer"])
        self.assertEqual(row["words"], ["policy epoch 3"])
        self.assertEqual(found["policies"], {})

    def test_a_tampered_version_stops_the_walk_there(self):
        clone = new_clone(Path(self._tmp.name), "tampered")
        team = Team()
        commit(clone, {"policy.json": team.root}, "policy", hf.TIMES[0])
        tampered = dict(team.next(admit_bob))
        tampered["groups"] = {"ops": ["alice"]}  # changed after it was signed
        team.versions[-1] = tampered
        commit(clone, {"policy.json": tampered}, "policy", hf.TIMES[1])
        newest = team.next(add_group)
        commit(clone, {"policy.json": newest}, "policy", hf.TIMES[2])
        found = history.policy_rows(SecretRepo(clone, "x"), policy.object_hash(newest))
        self.assertEqual([(r["epoch"], r["verified"]) for r in found["rows"]], [(3, True), (2, False)])
        self.assertEqual(found["cut"], "history-unverified")
        self.assertIsNone(found["rows"][1]["person"])

    def test_a_writer_the_version_before_does_not_name_is_unverified(self):
        clone = new_clone(Path(self._tmp.name), "stranger")
        team = Team()
        commit(clone, {"policy.json": team.root}, "policy", hf.TIMES[0])
        stranger = Team()  # a key the trust root does not name
        foreign = team.next(admit_bob, signer=stranger.e)
        commit(clone, {"policy.json": foreign}, "policy", hf.TIMES[1])
        found = history.policy_rows(SecretRepo(clone, "x"), policy.object_hash(foreign))
        self.assertEqual([(r["epoch"], r["verified"], r["person"]) for r in found["rows"]], [(2, False, None)])
        self.assertEqual(found["cut"], "history-unverified")

    def test_the_limit_bounds_the_rows_and_says_so(self):
        found = history.policy_rows(self.repo, self.trusted(), limit=2)
        self.assertEqual([(r["epoch"], r["verified"]) for r in found["rows"]], [(3, True), (2, True)])
        self.assertEqual(found["cut"], "limit")

    def test_an_unreadable_history_is_said_and_nothing_else(self):
        class Broken:
            def commits(self, name=None):
                raise RuntimeError("fictional failure text")
        self.assertEqual(history.policy_rows(Broken(), None), {"rows": [], "cut": "history-unreadable", "policies": {}})

    def test_no_object_is_read(self):
        seen = []
        real = self.repo._git

        def recording(*args, **kwargs):
            seen.append(args)
            return real(*args, **kwargs)
        self.repo._git = recording
        history.policy_rows(self.repo, self.trusted())
        reads = [a for a in seen if a and a[0] in ("cat-file", "show")]
        self.assertTrue(reads)
        self.assertTrue(all(a[-1].endswith(":policy.json") for a in reads), reads)

    def test_on_remote_reads_the_fetched_branch_without_a_fetch(self):
        self.assertIsNone(self.repo.on_remote(self.commits[-1]))
        git(self.clone, "update-ref", "refs/remotes/origin/main", self.commits[1])
        self.assertTrue(self.repo.on_remote(self.commits[1]))
        self.assertTrue(self.repo.on_remote(self.commits[0]))
        self.assertFalse(self.repo.on_remote(self.commits[2]))

    def test_an_ancestry_check_git_cannot_answer_is_unknown_not_false(self):
        """Review round 1 of 1.2.0, finding 4: merge-base exiting 128 (a missing object, a locked
        repository) is not "not on GitHub"."""
        git(self.clone, "update-ref", "refs/remotes/origin/main", self.commits[1])
        self.assertIsNone(self.repo.on_remote("0" * 40))  # an object git does not hold: merge-base exits 128
        real = self.repo._git

        def locked(*args, **kw):
            if args and args[0] == "merge-base":
                return subprocess.CompletedProcess(["git", *args], 128, b"", b"")
            return real(*args, **kw)
        with mock.patch.object(self.repo, "_git", locked):
            self.assertIsNone(self.repo.on_remote(self.commits[1]))
            self.assertIsNone(self.repo.on_remote(self.commits[2]))
        self.assertTrue(self.repo.on_remote(self.commits[1]))
        self.assertFalse(self.repo.on_remote(self.commits[2]))

    def test_commits_by_name_leave_out_object_commits(self):
        self.assertEqual(self.repo.commits("policy.json"), list(reversed(self.commits)))
        self.assertEqual(len(self.repo.commits()), 4)


class Words(unittest.TestCase):
    """Schema 2: templates and credentials by name, access changes per field; names only."""

    OLD = {"schema": 2, "epoch": 4, "people": {"alice": {}, "bob": {}}, "administrators": ["alice"],
           "templates": {"t1": {"name": "Sales team", "people": ["alice"], "retired": False}},
           "assignments": {"o1": {"cid": "c1", "kind": "static", "owner": "alice", "co_managers": [], "people": [],
                                  "templates": [], "suspended": []},
                           "o2": {"cid": "c2", "kind": "static", "owner": "alice", "co_managers": [], "people": [],
                                  "templates": [], "suspended": []}},
           "applied_requests": []}

    def test_templates_credentials_and_requests(self):
        new = {**self.OLD, "epoch": 5,
               "templates": {"t1": {"name": "Sales", "people": ["alice", "bob"], "retired": False},
                             "t2": {"name": "Ops", "people": [], "retired": False}},
               "assignments": {"o1": {**self.OLD["assignments"]["o1"], "people": ["bob"], "templates": ["t1"],
                                      "co_managers": ["bob"]},
                               "o3": {"cid": "c3", "kind": "static", "owner": "bob", "co_managers": [], "people": [],
                                      "templates": [], "suspended": []}},
               "applied_requests": ["0123456789abcdef"]}
        found = history.words(self.OLD, new, {"c1": "mail-api", "c3": "billing"})
        self.assertEqual(found, ["template Ops created", "template Sales team renamed Sales",
                                 "template Sales: people changed", "credential billing added",
                                 "credential c2 deleted", "credential mail-api: co-manager bob added",
                                 "credential mail-api: shared with bob", "credential mail-api: template Sales added",
                                 "request 0123456789abcdef approved", "policy epoch 5"])

    def test_a_name_that_is_not_plain_is_shown_as_its_id(self):
        new = {**self.OLD, "epoch": 5, "assignments": {}}
        found = history.words(self.OLD, new, {"c1": "line\nbreak"})
        self.assertIn("credential c1 deleted", found)

    def test_many_changes_are_cut_with_a_count(self):
        old = {"schema": 1, "epoch": 1, "people": {}, "administrators": [], "groups": {}, "assignments": {}}
        new = {**old, "epoch": 2, "people": {f"p{n:02}": {} for n in range(50)}}
        found = history.words(old, new)
        self.assertEqual(len(found), history.WORDS_LIMIT + 2)
        self.assertEqual(found[-2:], ["and 10 more", "policy epoch 2"])


if __name__ == "__main__":
    unittest.main()
