"""The relay document history of the Activity screen (credential skill 1.2.0, team_relay/history.py).

A local clone holds relay.json versions signed by the team administrator's key; the walk shows each
verified version with its writer and words, stops at the first that does not verify or names a policy
epoch the team history did not verify, and shows no account address. Every key, name and address is
fictional; no network."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import tempfile
import unittest
from pathlib import Path

import history_fixtures as hf
from history_fixtures import Team, commit, git, new_clone, relay_public

from secret_store.policy import Policy, object_hash  # noqa: E402
from team_relay import document, history  # noqa: E402


def setUpModule():
    hf.git_setup()


def tearDownModule():
    hf.git_teardown()


def add_mail(doc):
    doc["credentials"]["mail-api"] = {"groups": ["ops"], "accounts": {"alice": "alice@example.com"}}
    doc["computers"]["alice"] = {"laptop": "fictional-relay-key-id"}


def change_account(doc):
    doc["credentials"]["mail-api"]["accounts"]["alice"] = "other@example.com"


class Walk(unittest.TestCase):
    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.clone = new_clone(Path(self._tmp.name))
        self.team = Team()
        self.policy = Policy(self.team.root)
        first = document.first(self.policy, self.team.e, "https://relay.example.com", relay_public(), "alice")
        second = document.next_version(first, self.policy, self.team.e, add_mail)
        third = document.next_version(second, self.policy, self.team.e, change_account)
        self.versions = [first, second, third]
        self.commits = [commit(self.clone, {"relay.json": doc}, "relay", hf.TIMES[i]) for i, doc in enumerate(self.versions)]

    def rows(self, trusted=None, policies=None, **kw):
        return history.relay_rows(self.clone, trusted or object_hash(self.versions[-1]),
                                  {1: self.policy} if policies is None else policies, **kw)

    def test_three_versions_newest_first_with_writer_and_words(self):
        found = self.rows()
        rows = found["rows"]
        self.assertIsNone(found["cut"])
        self.assertEqual([r["epoch"] for r in rows], [3, 2, 1])
        self.assertEqual([r["commit"] for r in rows], list(reversed(self.commits)))
        self.assertEqual([r["time"] for r in rows], [hf.TIMES[2], hf.TIMES[1], hf.TIMES[0]])
        self.assertTrue(all(r["verified"] and (r["person"], r["computer"]) == ("alice", "laptop") for r in rows))
        self.assertTrue(all(r["repository"] == "relay" for r in rows))
        self.assertEqual(rows[0]["words"], ["credential mail-api: account of alice changed", "relay epoch 3"])
        self.assertEqual(rows[1]["words"], ["relay key of alice/laptop admitted", "credential mail-api added to the relay",
                                            "relay epoch 2"])
        self.assertEqual(rows[2]["words"], ["relay set up", "relay epoch 1"])

    def test_no_account_address_is_shown(self):
        text = repr(self.rows())
        self.assertNotIn("example.com", text)

    def test_a_policy_epoch_the_team_history_did_not_verify_is_unverified(self):
        found = self.rows(policies={})
        self.assertEqual([(r["epoch"], r["verified"], r["person"]) for r in found["rows"]], [(3, False, None)])
        self.assertEqual(found["rows"][0]["words"], ["relay epoch 3"])
        self.assertEqual(found["cut"], "history-unverified")

    def test_a_head_that_is_not_the_verified_document_is_unverified(self):
        found = self.rows(trusted="0" * 64)
        self.assertEqual([(r["epoch"], r["verified"]) for r in found["rows"]], [(3, False)])

    def test_a_tampered_version_stops_the_walk_there(self):
        clone = new_clone(Path(self._tmp.name), "tampered")
        first, second, _third = self.versions
        tampered = dict(second)
        tampered["credentials"] = {}  # changed after it was signed
        third = document.next_version(tampered, self.policy, self.team.e, lambda doc: None)
        for i, doc in enumerate((first, tampered, third)):
            commit(clone, {"relay.json": doc}, "relay", hf.TIMES[i])
        found = history.relay_rows(clone, object_hash(third), {1: self.policy})
        self.assertEqual([(r["epoch"], r["verified"]) for r in found["rows"]], [(3, True), (2, False)])
        self.assertEqual(found["cut"], "history-unverified")

    def test_the_limit_bounds_the_rows(self):
        found = self.rows(limit=2)
        self.assertEqual([(r["epoch"], r["verified"]) for r in found["rows"]], [(3, True), (2, True)])
        self.assertEqual(found["cut"], "limit")

    def test_a_missing_clone_is_unreadable(self):
        found = history.relay_rows(Path(self._tmp.name) / "absent", "0" * 64, {1: self.policy})
        self.assertEqual(found, {"rows": [], "cut": "history-unreadable"})

    def test_history_still_gives_every_version_newest_first(self):
        self.assertEqual(document.history(self.clone), list(reversed(self.versions)))
        self.assertEqual([c for c, _t, _d in document.history_commits(self.clone, 2)], list(reversed(self.commits))[:2])

    def test_on_remote_reads_the_fetched_branch_without_a_fetch(self):
        self.assertIsNone(document.on_remote(self.clone))
        git(self.clone, "update-ref", "refs/remotes/origin/main", self.commits[1])
        self.assertFalse(document.on_remote(self.clone))
        self.assertTrue(document.on_remote(self.clone, self.commits[0]))
        git(self.clone, "update-ref", "refs/remotes/origin/main", self.commits[2])
        self.assertTrue(document.on_remote(self.clone))
        self.assertIsNone(document.on_remote(Path(self._tmp.name) / "absent"))


if __name__ == "__main__":
    unittest.main()
