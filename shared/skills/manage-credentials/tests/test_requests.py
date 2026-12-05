"""Assignment requests (design credential-admin-stage-2.md, R2 to R4, T "Requests"; packet 2F), beside
test_stage2_requests_unit.py, which holds packet 2B's own cases (each payload, each stale base field,
register, transfer, a relay approval applied once although its cleanup fails, on real team stores):
the exact payload of each action and nothing else, the seven-day lifetime at its edge, no request for
a relay record's hosts and paths (F13), round-2 failure sequence 6 (a register request of kind oauth
or grant refused when it is made and when it is approved, G6), the relay history read from a real Git
clone of relay.json and walked on its verified chain, and the default relay publication. Every key is
generated here and every value is fictional."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import copy
import os
import subprocess
import tempfile
import unittest
from datetime import timedelta
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

from test_stage2_requests_unit import NOW, Fixture

from secret_store import canonical, request, signing  # noqa: E402
from secret_store.errors import SecretStoreError  # noqa: E402
from secret_store.policy import object_hash  # noqa: E402
from team_relay import document  # noqa: E402

RID = "00000000000000b6"


def git(folder, *args):
    environment = {**os.environ, "GIT_AUTHOR_NAME": "t", "GIT_AUTHOR_EMAIL": "t@example.com",
                   "GIT_COMMITTER_NAME": "t", "GIT_COMMITTER_EMAIL": "t@example.com"}
    subprocess.run(["git", "-C", str(folder), *args], check=True, capture_output=True, env=environment)


class PayloadTests(Fixture):
    """R2's payload table: each action takes exactly its own keys."""

    def test_each_action_takes_exactly_its_payload(self):
        refused = {
            "share": [{"person": "carol", "template": "t-ops"}, {"person": "carol", "add": True}, {}],
            "unshare": [{"template": "t-shared", "extra": 1}],
            "co-manager": [{"person": "carol"}, {"person": "carol", "add": "yes"}, {"add": True}],
            "transfer": [{"to": "carol", "from": "bob"}, {}],
            "delete": [{"cid": "c-1"}],
            "account": [{"person": "carol", "account": "carol@example.com", "remove": True},
                        {"person": "carol", "remove": False}, {"person": "carol", "account": "not-an-address"}],
        }
        for action, payloads in refused.items():
            home, cid = ("relay", "r-1") if action == "account" else ("team", "c-1")
            for payload in payloads:
                with self.subTest(action=action, payload=payload), self.assertRaises(SecretStoreError):
                    self.draft(action, payload, cid=cid, home=home)

    def test_no_request_for_a_relay_records_hosts_and_paths(self):
        for action in ("relay-record", "hosts", "template", "suspend"):
            with self.subTest(action=action), self.assertRaisesRegex(SecretStoreError, "unknown action"):
                self.draft(action, {"hosts": ["example.com"]})

    def test_the_lifetime_is_at_most_seven_days(self):
        self.draft("share", {"person": "carol"}, lifetime=timedelta(days=7))
        with self.assertRaisesRegex(SecretStoreError, "seven days"):
            self.draft("share", {"person": "carol"}, lifetime=timedelta(days=7, seconds=1))
        doc = self.draft("share", {"person": "carol"})
        self.assertIsNone(request.stale(doc, self.snap, NOW + timedelta(days=7) - timedelta(seconds=1)))
        self.assertIn("expired", request.stale(doc, self.snap, NOW + timedelta(days=7)))


class SequenceSixTests(Fixture):
    """Round-2 failure sequence 6 (G6): a register request of kind oauth or grant is refused at request
    and at approval."""

    def hand_made(self, kind):
        payload = {"name": "Carol Sign-in", "kind": kind, "fields": ["token"],
                   "staged_object": request.path_of(RID, "object"), "object_hash": "a" * 64,
                   "target_epoch": self.snap.policy.epoch + 1}
        doc = {"schema": request.SCHEMA, "type": request.TYPE, "id": RID, "repository": self.policy.repository,
               "cid": "c-new", "home": "team", "by": ["carol", "laptop"], "created_at": NOW.isoformat(),
               "expires_at": (NOW + timedelta(days=1)).isoformat(), "action": "register", "payload": payload,
               "base": request.register_base(self.snap, "c-new", "Carol Sign-in")}
        return signing.sign(doc, self.signer("carol"))

    def test_refused_when_made(self):
        for kind in ("oauth", "grant"):
            with self.subTest(kind=kind), self.assertRaisesRegex(SecretStoreError, "static"):
                self.register(name="Carol Sign-in", kind=kind)
            store = SimpleNamespace(policy=self.policy, _identity=lambda: SimpleNamespace(
                person="carol", ed25519=self.signer("carol")))
            with self.subTest(kind=kind, by="make"), self.assertRaisesRegex(SecretStoreError, "static"):
                request.make(store, "register", {"name": "Carol Sign-in", "kind": kind}, values={"token": "x"})

    def test_refused_when_approved_and_nothing_changes(self):
        for kind in ("oauth", "grant"):
            with self.subTest(kind=kind), tempfile.TemporaryDirectory() as clone:
                doc = self.hand_made(kind)
                path = Path(clone) / request.path_of(RID)
                path.parent.mkdir(parents=True)
                path.write_bytes(canonical.dumps(doc))
                admin = SimpleNamespace(policy=self.policy, clone=clone, _identity=lambda: SimpleNamespace(
                    person="alice", ed25519=self.team.signers[("alice", "desk")]),
                    _write=mock.Mock(side_effect=AssertionError("nothing may be written")))
                with self.assertRaisesRegex(SecretStoreError, "static"):
                    request.approve(admin, RID, self.snap, object_hash(doc))
                self.assertTrue(path.is_file(), "the refused request stays for its maker to see")
                admin._write.assert_not_called()


class RelayHistoryTests(Fixture):
    """relay_history reads every version of relay.json from the clone's Git history, newest first;
    relay_applied takes the request ids of the verified chain only."""

    def versions(self):
        alice = self.team.signers[("alice", "desk")]
        third = document.next_version(self.relay, self.policy, alice,
                                      lambda d: d.update(applied_requests=["00000000000000a1"]))
        fourth = document.next_version(third, self.policy, alice,
                                       lambda d: d.update(applied_requests=["00000000000000a2"]))
        return [self.relay, third, fourth]

    def clone_with(self, docs):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        clone = Path(folder.name)
        git(clone, "init", "--quiet", "--initial-branch=main")
        for doc in docs:
            (clone / "relay.json").write_bytes(canonical.dumps(doc))
            git(clone, "add", "relay.json")
            git(clone, "commit", "--quiet", "-m", f"relay.json epoch {doc['epoch']}")
        (clone / "README.md").write_text("not relay.json\n", encoding="utf-8")
        git(clone, "add", "README.md")
        git(clone, "commit", "--quiet", "-m", "another file")
        return clone

    def test_the_history_newest_first_and_the_ids_it_applied(self):
        docs = self.versions()
        history = request.relay_history(self.clone_with(docs))
        self.assertEqual([d["epoch"] for d in history], [d["epoch"] for d in reversed(docs)])
        self.assertEqual(history[0], docs[-1])
        self.assertEqual(request.relay_applied(history), {"00000000000000a1", "00000000000000a2"})

    def test_a_version_off_the_chain_is_refused(self):
        docs = self.versions()
        forged = copy.deepcopy(docs[1])
        forged["applied_requests"] = ["00000000000000ff"]  # changed after signing: not the hash fourth names
        history = request.relay_history(self.clone_with([docs[0], forged, docs[2]]))
        with self.assertRaisesRegex(SecretStoreError, "does not chain"):
            request.relay_applied(history)

    def test_a_folder_without_history_is_refused(self):
        with tempfile.TemporaryDirectory() as folder, self.assertRaisesRegex(SecretStoreError, "cannot be read"):
            request.relay_history(Path(folder) / "missing")


class DefaultPublishTests(Fixture):
    def test_the_default_publication_is_one_signed_relay_version_and_refuses_a_change_already_held(self):
        alice = self.team.signers[("alice", "desk")]
        store = SimpleNamespace(policy=self.policy, _identity=lambda: SimpleNamespace(ed25519=alice))
        clone = Path("relay-clone")
        apply = mock.Mock()
        with mock.patch.object(document, "clone_path", return_value=clone), \
                mock.patch.object(document, "change", return_value="c0ffee") as change:
            request._default_publish(store)(apply, "Request 00000000000000a1")
        change.assert_called_once_with(clone, self.policy, alice, apply, "Request 00000000000000a1")
        with mock.patch.object(document, "clone_path", return_value=clone), \
                mock.patch.object(document, "change", return_value=None):
            with self.assertRaisesRegex(SecretStoreError, "already holds"):
                request._default_publish(store)(apply, "Request 00000000000000a1")


if __name__ == "__main__":
    unittest.main()
