"""Stage 3 private credentials on the relay, pure logic (design credential-admin-stage-3.md, P, F, T 9):
the private call rule of secret_store/access.py (the owner's computers only, administrators refused,
a suspended or removed owner calls nothing), the private invariants of secret_store/accept_rules.py
(no sharing for ever, `private` and `owner` immutable under a cid, removal of the owner blocked) and
their use in team_relay/document.py. Every key is generated here; nothing is secret."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import base64
import copy
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from test_stage2_documents import T_SHARED, Team  # noqa: E402

from secret_store import access, accept_rules  # noqa: E402
from secret_store.accept_rules import RuleRefusal  # noqa: E402
from secret_store.errors import SecretStoreError  # noqa: E402
from secret_store.policy import Policy  # noqa: E402
from team_relay import document  # noqa: E402


def private(owner="bob", cid="c-private", **extra):
    record = {"cid": cid, "owner": owner, "co_managers": [], "people": [], "templates": [], "suspended": [],
              "private": True}
    record.update(extra)
    return record


def shared(owner="alice", cid="c-shared", **extra):
    record = {"cid": cid, "owner": owner, "co_managers": [], "people": ["bob"], "templates": ["t-shared"],
              "suspended": []}
    record.update(extra)
    return record


class CallRuleTests(unittest.TestCase):
    """access.readers_v2 and granted: the one rule the page and relay 0.8.0 run."""

    def setUp(self):
        self.team = Team()
        self.policy = Policy(self.team.v2(T_SHARED, {}))

    def test_owner_only_administrators_refused(self):
        record = private()
        self.assertEqual(access.readers_v2(self.policy.doc, record), {"bob"})
        self.assertEqual(access.callers(self.policy, record), {"bob"})
        self.assertTrue(access.granted(self.policy, "bob", record))
        self.assertFalse(access.granted(self.policy, "alice", record))  # the administrator
        self.assertFalse(access.granted(self.policy, "carol", record))

    def test_a_shared_record_still_counts_administrators_and_templates(self):
        self.assertEqual(access.callers(self.policy, shared()), {"alice", "bob", "carol"})
        self.assertEqual(access.callers(self.policy, shared(private=False)), {"alice", "bob", "carol"})

    def test_suspended_or_removed_owner_calls_nothing_and_nobody_gains(self):
        self.assertEqual(access.callers(self.policy, private(suspended=["bob"])), set())
        doc = copy.deepcopy(self.policy.doc)
        del doc["people"]["bob"]
        self.assertEqual(access.readers_v2(doc, private()), set())
        self.assertEqual(access.readers_v2(self.policy.doc, private(owner=None)), set())

    def test_only_true_marks_private(self):
        for mark in (False, "true", 1, None):
            with self.subTest(mark=mark):
                self.assertIn("alice", access.readers_v2(self.policy.doc, private(private=mark)))


class InvariantTests(unittest.TestCase):
    """accept_rules: the store side of the relay's private refusals."""

    def test_a_private_record_shares_with_nobody(self):
        accept_rules.check_private_record("x", private())
        accept_rules.check_private_record("x", shared())
        bad = {"co-manager": {"co_managers": ["carol"]}, "person": {"people": ["carol"]},
               "template": {"templates": ["t-shared"]}, "suspended": {"suspended": ["carol"]},
               "per-person": {"per_person": True}}
        for label, extra in bad.items():
            with self.subTest(label), self.assertRaisesRegex(RuleRefusal, "shares with nobody") as caught:
                accept_rules.check_private_record("x", private(**extra))
            self.assertEqual(caught.exception.code, "object-assignment")
        with self.assertRaisesRegex(RuleRefusal, "malformed private mark"):
            accept_rules.check_private_record("x", private(private="yes"))

    def test_private_and_owner_are_immutable_under_a_cid(self):
        accept_rules.check_private_link("x", None, private())
        accept_rules.check_private_link("x", private(), private())
        accept_rules.check_private_link("x", shared(), shared(owner="bob"))  # a shared owner may change
        no_mark = {k: v for k, v in private().items() if k != "private"}
        bad = {"missing private": (private(), no_mark), "private false": (private(), private(private=False)),
               "owner change": (private(), private(owner="carol")),
               "shared made private": (shared(cid="c-private"), private())}
        for label, (earlier, later) in bad.items():
            with self.subTest(label), self.assertRaisesRegex(RuleRefusal, "private mark"):
                accept_rules.check_private_link("x", earlier, later)

    def test_removing_the_owner_is_refused_until_retired(self):
        team = Team()
        doc = team.v2(T_SHARED, {})
        relay = {"credentials": {"b-ads": private(cid="c-1"), "a-crm": private(cid="c-2"), "s": shared()}}
        accept_rules.check_private_owners(doc, relay)
        removed = copy.deepcopy(doc)
        del removed["people"]["bob"]
        with self.assertRaisesRegex(RuleRefusal, "bob owns the private credentials a-crm, b-ads; retire") as caught:
            accept_rules.check_private_owners(removed, relay)
        self.assertEqual(caught.exception.code, "policy-transition")
        accept_rules.check_private_owners(removed, {"credentials": {"s": shared()}})  # retired: allowed
        accept_rules.check_private_owners(removed, None)
        self.assertEqual(accept_rules.private_owned(relay, "bob"), ["a-crm", "b-ads"])


class RelayDocumentTests(unittest.TestCase):
    """team_relay/document.py refuses what relay 0.8.0 refuses (records.py, authority.py)."""

    def setUp(self):
        from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
        from secret_store import hpke
        self.team = Team()
        self.signer = self.team.signers[("alice", "desk")]
        self.relay_key = base64.b64encode(hpke.public_bytes(X25519PrivateKey.generate().public_key())).decode()
        self.policy = Policy(self.team.v2(T_SHARED, {}))

    @staticmethod
    def record(access_fields):
        return {"provider": "highlevel", "hosts": ["services.leadconnectorhq.com"], "allow": [], "deny": [],
                "tokens": ["default"], "relayed": True, **access_fields}

    def first(self, credentials):
        start = document.first(self.policy, self.signer, "https://relay.example.com", self.relay_key, "alice")

        def change(d):
            d["schema"] = 2
            d["applied_requests"] = []
            d["credentials"].update({n: self.record(f) for n, f in credentials.items()})
        return document.next_version(start, self.policy, self.signer, change)

    def then(self, current, credentials):
        def change(d):
            d["credentials"] = {n: self.record(f) for n, f in credentials.items()}
        return document.next_version(current, self.policy, self.signer, change)

    def test_a_private_record_verifies_and_refuses_sharing(self):
        signed = self.first({"mine": private()})
        self.assertTrue(document.verify(signed, self.policy).records["mine"]["private"])
        for extra in ({"people": ["carol"]}, {"templates": ["t-shared"]}, {"per_person": True}):
            with self.subTest(extra=extra), self.assertRaisesRegex(SecretStoreError, "shares with nobody"):
                self.first({"mine": private(**extra)})

    def test_later_versions_keep_private_and_owner(self):
        current = self.first({"mine": private(), "team": shared()})
        self.then(current, {"mine": private(), "team": shared(people=[])})  # an unrelated change passes
        no_mark = {k: v for k, v in private().items() if k != "private"}
        bad = {"missing private": no_mark, "private false": private(private=False),
               "owner change": private(owner="carol")}
        for label, fields in bad.items():
            with self.subTest(label), self.assertRaisesRegex(SecretStoreError, "private mark"):
                self.then(current, {"mine": fields, "team": shared()})
        with self.assertRaisesRegex(SecretStoreError, "private mark"):
            self.then(current, {"mine": private(), "team": shared(people=[], templates=[], private=True)})

    def test_a_retired_private_cid_never_returns_and_a_new_cid_is_a_new_credential(self):
        current = self.first({"mine": private()})
        gone = self.then(current, {})
        with self.assertRaisesRegex(SecretStoreError, "retired credential id"):
            document.verify(self.then(gone, {"mine": private()}), self.policy, previous=gone,
                            retired=document.check_link(current, gone, {}))
        fresh = self.then(gone, {"mine": private(cid="c-private-2", owner="carol")})
        self.assertEqual(document.verify(fresh, self.policy).records["mine"]["owner"], "carol")

    def test_an_owner_outside_the_policy_does_not_verify(self):
        signed = self.first({"mine": private()})
        doc = copy.deepcopy(self.policy.doc)
        del doc["people"]["bob"]
        with self.assertRaisesRegex(RuleRefusal, "retire them before removing them"):
            accept_rules.check_private_owners(doc, signed)


if __name__ == "__main__":
    unittest.main()
