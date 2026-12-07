"""The relay document history of the Activity screen (credential skill 1.2.0, team_relay/history.py).

A local clone holds relay.json versions signed by the team administrator's key; the walk shows each
verified version with its writer and words, stops at the first that does not verify or names a policy
epoch the team history did not verify, and shows no account address. Review round 1 of 1.2.0: a
schema-2 version is verified only with the credential ids its whole chain retired; a version git cannot
show or parse stops the walk on the chain and is passed over off it; above CAP versions nothing is
verified; the chain is read once per HEAD. Every key, name and address is fictional; no network."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import base64
import stat
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import history_fixtures as hf
from history_fixtures import Team, commit, git, new_clone, relay_public

from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey  # noqa: E402

from secret_store import hpke  # noqa: E402
from secret_store.errors import SecretStoreError  # noqa: E402
from secret_store.policy import Policy, object_hash  # noqa: E402
from team_relay import document, history  # noqa: E402
from test_stage2_documents import T_SHARED  # noqa: E402
from test_stage2_documents import Team as Team2  # noqa: E402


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


def record(cid):
    return {"provider": "highlevel", "hosts": ["services.leadconnectorhq.com"], "allow": [], "deny": [],
            "tokens": ["default"], "relayed": True, "cid": cid, "owner": "alice", "co_managers": [], "people": [],
            "templates": [], "suspended": []}


def unshowable(clone: Path, at: str) -> None:
    """Remove the blob of relay.json at commit at, so git show fails there while git log still lists it."""
    blob = git(clone, "rev-parse", f"{at}:relay.json")
    path = clone / ".git" / "objects" / blob[:2] / blob[2:]
    path.chmod(stat.S_IWRITE | stat.S_IREAD)  # git writes objects read-only; Windows refuses to unlink those
    path.unlink()


def garbage(clone: Path, when: int) -> str:
    """A commit whose relay.json does not parse."""
    (clone / "relay.json").write_bytes(b"{not json")
    git(clone, "add", "--", "relay.json")
    stamp = f"{when} +1000"
    git(clone, "commit", "--quiet", "-m", "garbage", env={"GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp})
    return git(clone, "rev-parse", "HEAD")


def deep(clone: Path, when: int, depth: int = 70) -> str:
    """A commit whose relay.json parses (an object nested depth levels) but that canonical.dumps, and so
    object_hash, refuses: it nests more than 64 levels."""
    text = '{"a":' * depth + "1" + "}" * depth
    (clone / "relay.json").write_bytes(text.encode("ascii"))
    git(clone, "add", "--", "relay.json")
    stamp = f"{when} +1000"
    git(clone, "commit", "--quiet", "-m", "deep", env={"GIT_AUTHOR_DATE": stamp, "GIT_COMMITTER_DATE": stamp})
    return git(clone, "rev-parse", "HEAD")


class Chain(unittest.TestCase):
    """Schema 2 on a schema-2 policy (epoch 1 is schema 1, as document.first makes it), and schema-1
    chains with holes; each test commits the versions it needs."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.root = Path(self._tmp.name)
        self.team = Team2()
        self.policy = Policy(self.team.v2(T_SHARED, {}))
        self.signer = self.team.signers[("alice", "desk")]
        key = base64.b64encode(hpke.public_bytes(X25519PrivateKey.generate().public_key())).decode()
        self.docs = [document.first(self.policy, self.signer, "https://relay.example.com", key, "alice")]
        history.CHAIN.key = None
        self.addCleanup(setattr, history.CHAIN, "key", None)

    def add(self, credentials):
        """The next schema-2 version, judged only against the version before it (as a writer that did not
        fold the whole chain would make it)."""
        def change(doc):
            doc["schema"], doc["applied_requests"], doc["credentials"] = 2, [], credentials
        self.docs.append(document.next_version(self.docs[-1], self.policy, self.signer, change))

    def plain(self, count):
        """count schema-1 versions on a schema-1 policy (the Walk fixture's team)."""
        team = Team()
        self.policy, self.signer = Policy(team.root), team.e
        self.docs = [document.first(self.policy, team.e, "https://relay.example.com", relay_public(), "alice")]
        for i in range(1, count):
            self.docs.append(document.next_version(
                self.docs[-1], self.policy, team.e, lambda doc, i=i: doc["computers"].update({f"p{i}": {}})))

    def commit_all(self, name="clone", skip=()):
        clone = new_clone(self.root, name)
        commits = [commit(clone, {"relay.json": doc}, "relay", 1_755_501_000 + 60 * i) if i not in skip
                   else garbage(clone, 1_755_501_000 + 60 * i) for i, doc in enumerate(self.docs)]
        return clone, commits

    def rows(self, clone):
        found = history.relay_rows(clone, object_hash(self.docs[-1]), {1: self.policy})
        return [(r["epoch"], r["verified"]) for r in found["rows"]], found["cut"]

    def test_a_cid_retired_two_versions_back_and_reused_is_unverified(self):
        self.add({"mail": record("c-1")})
        self.add({})  # mail leaves: c-1 is retired for good
        self.add({"mail": record("c-1")})  # made without the whole chain: only the link from version 3 judged
        clone, _commits = self.commit_all()
        self.assertEqual(self.rows(clone), ([(4, False)], "history-unverified"))
        retired = document.retired_along(document.history(clone)[1:])  # what document.change would fold
        self.assertEqual(retired, {"c-1": "mail"})
        with self.assertRaisesRegex(SecretStoreError, "reuses a retired credential id"):
            document.verify(self.docs[3], self.policy, previous=self.docs[2], retired=retired)

    def test_a_fresh_cid_after_a_retirement_is_verified(self):
        self.add({"mail": record("c-1")})
        self.add({})
        self.add({"mail": record("c-9")})
        clone, _commits = self.commit_all()
        self.assertEqual(self.rows(clone), ([(4, True), (3, True), (2, True), (1, True)], None))

    def test_a_cid_retired_in_a_version_git_cannot_show_then_reused_is_unverified(self):
        self.add({"mail": record("c-1")})
        self.add({})
        self.add({"mail": record("c-1")})
        clone, commits = self.commit_all()
        unshowable(clone, commits[2])
        self.assertEqual(self.rows(clone), ([(4, False)], "history-unreadable"))

    def test_a_cid_retired_in_a_version_that_does_not_parse_then_reused_is_unverified(self):
        self.add({"mail": record("c-1")})
        self.add({})
        self.add({"mail": record("c-1")})
        clone, _commits = self.commit_all(skip={2})
        self.assertEqual(self.rows(clone), ([(4, False)], "history-unreadable"))

    def test_a_hole_on_the_schema_2_chain_leaves_no_relay_row_verified(self):
        self.add({"x": record("c-1")})
        self.add({"x": record("c-1"), "y": record("c-2")})
        self.add({"x": record("c-1"), "y": record("c-2"), "z": record("c-3")})
        self.add({"x": record("c-1")})
        clone, commits = self.commit_all()
        unshowable(clone, commits[2])
        self.assertEqual(self.rows(clone), ([(5, False)], "history-unreadable"))

    def test_a_version_git_cannot_show_stops_the_walk_and_keeps_the_newer_rows(self):
        self.plain(5)
        clone, commits = self.commit_all()
        unshowable(clone, commits[1])
        self.assertEqual(self.rows(clone), ([(5, True), (4, True), (3, False)], "history-unreadable"))

    def test_an_older_version_that_does_not_parse_keeps_the_newer_verified_rows(self):
        self.plain(5)
        clone, _commits = self.commit_all(skip={1})
        self.assertEqual(self.rows(clone), ([(5, True), (4, True), (3, False)], "history-unreadable"))

    def test_a_hole_off_the_chain_keeps_every_row_verified(self):
        self.plain(4)
        clone = new_clone(self.root, "off")
        for i, doc in enumerate(self.docs):
            if i == 2:  # between versions 2 and 3, off the chain: one that does not parse, one git cannot show
                garbage(clone, 1_755_501_000 + 60 * i - 20)
                lost = commit(clone, {"relay.json": {"lost": "fictional"}}, "lost", 1_755_501_000 + 60 * i - 10)
            commit(clone, {"relay.json": doc}, "relay", 1_755_501_000 + 60 * i)
        unshowable(clone, lost)
        self.assertEqual(self.rows(clone), ([(4, True), (3, True), (2, True), (1, True)], None))

    def test_above_the_cap_no_relay_row_is_verified(self):
        self.plain(3)
        clone, _commits = self.commit_all()
        with mock.patch.object(history, "CAP", 2):
            self.assertEqual(self.rows(clone), ([(3, False)], "history-unreadable"))

    def test_the_chain_is_read_once_per_head(self):
        self.plain(2)
        clone, _commits = self.commit_all()
        shows = []
        real = document._git

        def counting(path, *args, **kw):
            if args and args[0] == "show":
                shows.append(args)
            return real(path, *args, **kw)
        with mock.patch.object(document, "_git", counting):
            first = history.read_chain(clone)
            self.assertIs(history.read_chain(clone), first)
            self.assertEqual(len(shows), 2)
            self.docs.append(document.next_version(self.docs[-1], self.policy, self.signer, lambda doc: None))
            commit(clone, {"relay.json": self.docs[-1]}, "relay", 1_755_501_500)
            self.assertEqual(len(history.read_chain(clone)["links"]), 3)
            self.assertEqual(len(shows), 5)

    def test_document_change_still_refuses_a_missing_middle_version(self):
        """history() leaves a version git cannot show out and raises on one that does not parse, as
        before: retired_along, which document.change calls, refuses either way."""
        self.add({"mail": record("c-1")})
        self.add({})
        clone, commits = self.commit_all("shown")
        unshowable(clone, commits[1])
        self.assertEqual(len(document.history(clone)), 2)
        with self.assertRaisesRegex(SecretStoreError, "does not chain"):
            document.retired_along(document.history(clone))
        broken, _commits = self.commit_all("parsed", skip={1})
        with self.assertRaises(SecretStoreError):
            document.history(broken)

    def test_an_older_version_too_deep_to_hash_keeps_the_newer_verified_rows(self):
        """Review round 2 of 1.2.0, finding 1: a version canonical.loads accepts but object_hash refuses
        is an unreadable version on the walk, never an exception out of read_chain."""
        self.plain(5)
        clone = new_clone(self.root, "deep")
        for i, doc in enumerate(self.docs):
            if i == 1:
                deep(clone, 1_755_501_000 + 60 * i)
            else:
                commit(clone, {"relay.json": doc}, "relay", 1_755_501_000 + 60 * i)
        with self.assertRaises(SecretStoreError):
            object_hash(document.history_commits(clone)[3][2])  # it parses, and does not hash
        self.assertEqual(self.rows(clone), ([(5, True), (4, True), (3, False)], "history-unreadable"))

    def test_a_null_version_is_kept_by_history_as_before(self):
        """Review round 2 of 1.2.0, finding 2: history() keeps a relay.json that parses to null, so
        retired_along (document.change) accepts and refuses as at 2893e25. Off the chain between two
        chained schema-2 versions it refuses; as the parent a version names it ends the walk."""
        self.add({"mail": record("c-1")})
        self.add({"mail": record("c-1")})
        clone = new_clone(self.root, "between")
        for i, doc in enumerate(self.docs):
            if i == 2:
                commit(clone, {"relay.json": None}, "null", 1_755_501_000 + 60 * i - 10)
            commit(clone, {"relay.json": doc}, "relay", 1_755_501_000 + 60 * i)
        self.assertEqual(document.history(clone), [self.docs[2], None, self.docs[1], self.docs[0]])
        with self.assertRaisesRegex(SecretStoreError, "does not chain"):
            document.retired_along(document.history(clone))

        parent = new_clone(self.root, "parent")
        named = dict(self.docs[2], previous=object_hash(None))  # names the null version as its parent
        commit(parent, {"relay.json": self.docs[0]}, "relay", 1_755_501_000)
        commit(parent, {"relay.json": None}, "null", 1_755_501_060)
        commit(parent, {"relay.json": named}, "relay", 1_755_501_120)
        self.assertEqual(document.history(parent), [named, None, self.docs[0]])
        self.assertEqual(document.retired_along(document.history(parent)), {})


if __name__ == "__main__":
    unittest.main()
