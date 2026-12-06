"""The migration from groups to templates (design credential-admin-stage-2.md, M3, M4, G5, G7, T
"Migration"; packet 2F), beside test_stage2_migrate_unit.py, which holds packet 2C's own cases (M5
through the real functions with a second administrator, publication on real stores, a moved head,
Finish after a failed relay push, failure sequence 1): epochs follow their predecessor (policy 41 to
42, relay 7 to 8 naming 42) and a skipped epoch is refused; an old client refuses a schema-2 policy;
the gate refuses an old relay, an old skill and a member; round-2 failure sequence 5 on the brain side
(after a failed relay push only Finish is offered, and a hand-made policy 43 that brings the group
indexes back is refused); and nothing anywhere offers an undo. Pure: documents built here."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import copy
import unittest
from types import SimpleNamespace
from unittest import mock

from test_stage2_migrate_unit import NEEDS, RELAY_PUBLIC, M5Team, m5

from admin_page import forms  # noqa: E402
from secret_store import migrate_templates as mt  # noqa: E402
from secret_store import policy as policy_module  # noqa: E402
from secret_store import keys, signing  # noqa: E402
from secret_store.errors import SecretStoreError  # noqa: E402
from secret_store.policy import Policy, sign_policy, validate_transition  # noqa: E402
from secret_store.store_ops import next_policy  # noqa: E402
from team_relay import document  # noqa: E402

GROUP_INDEXES = {"index-highlevel": "b" * 64, "index-shared": "c" * 64}


class Chain:
    """Policy 41 (schema 1, the M5 team), its migration policy 42, relay 7 naming 41 and relay 8."""

    def __init__(self):
        self.team = M5Team()
        self.p41, records = m5(self.team)
        self.alice = self.team.signers[("alice", "desk")]
        self.plan = mt.plan(self.p41.doc, records, [*GROUP_INDEXES, *self.p41.doc["assignments"]])
        self.doc42 = next_policy(self.p41, self.alice,
                                 lambda d: mt.convert_policy(d, self.plan, "alice", dict(GROUP_INDEXES)))
        self.p42 = validate_transition(self.p41, self.doc42)
        relay = document.first(self.p41, self.alice, "https://relay.example.com", RELAY_PUBLIC, "alice")
        relay = document.next_version(relay, self.p41, self.alice,
                                      lambda d: d["credentials"].update(copy.deepcopy(records["credentials"])))
        while relay["epoch"] < 7:
            relay = document.next_version(relay, self.p41, self.alice, lambda d: None)
        self.relay7 = relay
        self.relay8 = document.next_version(relay, self.p42, self.alice,
                                            lambda d: mt.convert_relay(d, self.plan, "alice", self.p42.doc))

    def resigned(self, doc, signer=None, **changes):
        body = {k: v for k, v in copy.deepcopy(doc).items() if k != "signature"}
        body.update(changes)
        return signing.sign(body, signer or self.alice)


class EpochTests(unittest.TestCase):
    """G7: every epoch is its predecessor's plus one."""

    @classmethod
    def setUpClass(cls):
        cls.chain = Chain()

    def test_policy_41_to_42_of_schema_2(self):
        c = self.chain
        self.assertEqual((c.p41.epoch, c.p41.schema), (41, 1))
        self.assertEqual((c.p42.epoch, c.p42.schema, c.doc42["previous"]), (42, 2, c.p41.hash))
        self.assertEqual({k: c.p42.doc["retired"][k] for k in GROUP_INDEXES}, GROUP_INDEXES)

    def test_relay_7_to_8_naming_42(self):
        c = self.chain
        self.assertEqual((c.relay7["epoch"], c.relay7["policy_epoch"], c.relay7["schema"]), (7, 41, 1))
        self.assertEqual((c.relay8["epoch"], c.relay8["policy_epoch"], c.relay8["schema"]), (8, 42, 2))
        self.assertEqual(c.relay8["previous"], mt.object_hash(c.relay7))
        view = document.verify(c.relay8, c.p42)
        self.assertEqual(view.schema, 2)

    def test_a_skipped_policy_epoch_is_refused(self):
        c = self.chain
        skipped = sign_policy({k: v for k, v in c.doc42.items() if k not in ("signature", "writer")} | {"epoch": 43},
                              c.alice)
        with self.assertRaisesRegex(SecretStoreError, "one higher"):
            validate_transition(c.p41, skipped)
        with self.assertRaisesRegex(SecretStoreError, "one higher"):
            validate_transition(c.p41, sign_policy({k: v for k, v in c.p41.doc.items()
                                                    if k not in ("signature", "writer")}, c.alice))

    def test_relay_8_is_chained_to_relay_7_and_signed_by_an_administrator(self):
        c = self.chain
        with self.assertRaisesRegex(SecretStoreError, "not signed by an administrator"):
            document.verify(c.resigned(c.relay8, c.team.signers[("bob", "laptop")],
                                       writer=keys.key_id(c.team.signers[("bob", "laptop")].public_key())), c.p42)


class OldClientTests(unittest.TestCase):
    def test_a_client_that_knows_schema_1_only_refuses_policy_42(self):
        c = Chain()
        Policy(c.doc42)
        # The skill before Stage 2 checked schema == 1 and the schema-1 fields (policy.py, M3): this code
        # with schema 2 taken away is that client.
        with mock.patch.multiple(policy_module, SCHEMAS=(policy_module.SCHEMA,), SCHEMA_2=-1):
            with self.assertRaises(SecretStoreError):
                policy_module.Policy(c.doc42)
            policy_module.Policy(c.p41.doc)


class GateTests(unittest.TestCase):
    def store(self, person, computer="laptop"):
        c = Chain()
        signer = c.team.signers[(person, computer)]
        return SimpleNamespace(policy=c.p41, _identity=lambda: SimpleNamespace(ed25519=signer))

    def test_the_gate_refuses_an_old_relay_an_old_skill_and_a_member(self):
        alice = self.store("alice", "desk")
        self.assertEqual(mt.gate(alice, {"version": "0.7.0"}, skill_version="0.9.0", needs=NEEDS), [])
        cases = {"no version (0.5.3)": ({}, "0.9.0", "0.5.3 or older"), "relay 0.6.0": ({"version": "0.6.0"}, "0.9.0",
                 "the relay runs 0.6.0"), "skill 0.8.0": ({"version": "0.7.0"}, "0.8.0", "update it to 0.9.0"),
                 "no relay": (None, "0.9.0", "could not be reached")}
        for label, (status, skill, words) in cases.items():
            with self.subTest(label):
                problems = mt.gate(alice, status, skill_version=skill, needs=NEEDS)
                self.assertEqual(len(problems), 1, problems)
                self.assertIn(words, problems[0])
        bob = self.store("bob")
        self.assertIn("only an administrator migrates the team",
                      mt.gate(bob, {"version": "0.7.0"}, skill_version="0.9.0", needs=NEEDS))


class SequenceFiveTests(unittest.TestCase):
    """Round-2 failure sequence 5 on the brain side: policy 42 landed, relay 8 did not."""

    @classmethod
    def setUpClass(cls):
        cls.chain = Chain()

    def test_after_a_failed_relay_push_only_finish_is_offered(self):
        c = self.chain
        half = mt.state(SimpleNamespace(policy=c.p42), c.relay7, {"state": "migration-incomplete"})
        self.assertEqual((half["state"], half["actions"], half["message"]), ("migration-incomplete", ["finish"],
                                                                           mt.NO_UNDO))
        status = {"policy_epoch": 42, "relay_epoch": 8, "state": "serving"}
        done = mt.state(SimpleNamespace(policy=c.p42), c.relay8, status)
        self.assertEqual((done["state"], done["actions"]), ("served", []))
        self.assertTrue(mt.served(status, 42, 8))
        self.assertFalse(mt.served({**status, "relay_epoch": 7}, 42, 8))
        self.assertTrue(mt.served({**status, "relay_epoch": 9}, 42, 8))  # a later pair holds this one
        self.assertFalse(mt.served({**status, "state": "invalid"}, 42, 8))
        self.assertFalse(mt.served(status, 42, None))
        before = mt.state(SimpleNamespace(policy=c.p41), c.relay7)
        self.assertEqual(before["actions"], ["gate", "compare", "publish"])

    def test_served_at_least_asks_only_about_the_epochs_given_and_never_guesses(self):
        status = {"policy_epoch": 42, "relay_epoch": 8, "state": "serving"}
        self.assertTrue(mt.served_at_least(status, policy_epoch=41))
        self.assertTrue(mt.served_at_least(status, relay_epoch=8))
        self.assertFalse(mt.served_at_least(status, policy_epoch=43))
        self.assertFalse(mt.served_at_least(status))  # nothing asked: never served
        for unknown in (None, {}, {"policy_epoch": "42"}, {"policy_epoch": True}, {**status, "state": "invalid"}):
            self.assertFalse(mt.served_at_least(unknown, policy_epoch=1), unknown)

    def test_a_hand_made_policy_43_bringing_the_group_indexes_back_is_refused(self):
        c = self.chain
        dropped = next_policy(c.p42, c.alice, lambda d: d["retired"].pop("index-shared"))
        with self.assertRaisesRegex(SecretStoreError, "retired id index-shared was changed or dropped"):
            validate_transition(c.p42, dropped)

        def back_to_groups(d):
            d.pop("templates"), d.pop("retired_cids"), d.pop("applied_requests")
            d["schema"], d["groups"] = 1, {"highlevel": ["bob"], "shared": ["carol"]}
            d["assignments"] = {oid: {"group": "shared", "kind": a["kind"]} for oid, a in d["assignments"].items()
                                if a["kind"] == "static"}
        with self.assertRaises(SecretStoreError):
            validate_transition(c.p42, next_policy(c.p42, c.alice, back_to_groups))

        def reuse(d):
            d["assignments"]["index-shared"] = copy.deepcopy(d["assignments"]["o-1"])
        # A group index is never an assignment again; writing the object itself under 43 is refused by
        # accept._structural (object-retired), on real stores in test_stage2_migrate_unit.py.
        with self.assertRaisesRegex(SecretStoreError, "assignment id malformed|reuses a retired id"):
            validate_transition(c.p42, next_policy(c.p42, c.alice, reuse))

    def test_nothing_offers_an_undo(self):
        words = ("undo", "rollback", "roll-back", "revert", "restore-groups")
        for name in [*forms.ACTIONS, *forms.REGISTRY, *(n for n in dir(mt) if n != "NO_UNDO")]:
            self.assertFalse(any(w in name.lower() for w in words), name)
        self.assertEqual(sorted(a for a in forms.ACTIONS if a.startswith("migration-")),
                         ["migration-compare", "migration-finish", "migration-gate", "migration-publish"])
        self.assertEqual(mt.NO_UNDO, "The migration cannot be undone. Finish it, then correct with a new change.")


if __name__ == "__main__":
    unittest.main()
