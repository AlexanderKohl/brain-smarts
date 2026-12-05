"""Stage 2 packet 2C, the migration from groups to templates (design credential-admin-stage-2.md, M1 to
M5, T): the rules, the comparison through the real functions (M5 with a second administrator), the
version gate, publication policy first, a moved head, and round-2 failure sequences 1 and 5 with
Finish. Bare local repositories are the remotes; a fake keyring stands in for the keychain. Every
person, key and value is fictional; nothing here is secret."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import base64
import copy
import subprocess
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey  # noqa: E402

from test_secret_store_store import setUpModule, tearDownModule  # noqa: E402,F401
from test_secret_store_team import TeamCase  # noqa: E402

from secret_store import access, keys  # noqa: E402
from secret_store import migrate_templates as mt  # noqa: E402
from secret_store import team as team_ops  # noqa: E402
from secret_store.accept import accept_commit  # noqa: E402
from secret_store.accept_rules import RuleRefusal  # noqa: E402
from secret_store.errors import SecretStoreError  # noqa: E402
from secret_store.policy import Policy, public_entry, sign_policy, validate_transition  # noqa: E402
from secret_store.store_ops import next_policy, seal_object  # noqa: E402
from team_relay import document  # noqa: E402

REPO = "0123456789abcdef0123456789abcdef"
RELAY_PUBLIC = base64.b64encode(X25519PrivateKey.generate().public_key().public_bytes_raw()).decode("ascii")
NEEDS = {"skill": "0.9.0", "relay": "0.7.0"}


class M5Team:
    """M5: alice and dave administrators (alice desk and laptop), bob and carol laptop each."""

    def __init__(self):
        self.signers, self.people = {}, {}
        for person, computers in (("alice", ("desk", "laptop")), ("bob", ("laptop",)), ("carol", ("laptop",)),
                                  ("dave", ("laptop",))):
            self.people[person] = {"computers": {}, "disabled_refresher": []}
            for computer in computers:
                x, e = keys.generate_key_pairs()
                self.people[person]["computers"][computer] = public_entry(x.public_key(), e.public_key())
                self.signers[(person, computer)] = e
        x, e = keys.generate_key_pairs()
        self.recovery = public_entry(x.public_key(), e.public_key())

    def v1(self, groups, assignments, refreshers=None, administrators=("alice", "dave")):
        doc = {"schema": 1, "type": "policy", "repository": REPO, "epoch": 41, "previous": "a" * 64,
               "people": copy.deepcopy(self.people), "recovery": self.recovery, "groups": groups,
               "assignments": assignments, "refreshers": refreshers or {}, "retired": {},
               "administrators": list(administrators), "cites": []}
        return Policy(sign_policy(doc, self.signers[("alice", "desk")]))


def m5(team):
    policy = team.v1({"highlevel": ["bob"], "google": ["bob", "carol"], "shared": ["carol"], "meta": ["bob"]},
                     {"o-1": {"group": "shared", "kind": "static"},
                      "o-2": {"group": "highlevel", "kind": "oauth", "provider": "highlevel"},
                      "o-2g": {"group": "highlevel", "kind": "grant", "provider": "highlevel"}},
                     {"o-2g": {"person": "bob", "computer": "laptop", "oauth": "o-2"}})
    relay = {"schema": 1, "type": "relay", "team_repository": REPO, "epoch": 7, "policy_epoch": 41,
             "credentials": {"highlevel": {"provider": "highlevel", "groups": ["highlevel"]},
                             "google-workspace": {"provider": "google", "per_person": True, "groups": ["google"],
                                                  "accounts": {"bob": "bob@example.com", "carol": "carol@example.com"}},
                             "meta": {"provider": "meta", "groups": ["shared", "meta"]}}}
    return policy, relay


def migrate_in_memory(policy, relay, owner="alice"):
    p = mt.plan(policy.doc, relay, ["index-highlevel", "index-shared", *policy.doc["assignments"]])
    new = mt._unsigned_next(policy, lambda d: mt.convert_policy(d, p, owner, {}), mt.UNSIGNED)
    relay_new = copy.deepcopy(relay)
    mt.convert_relay(relay_new, p, owner)
    return p, new, relay_new


class RulesAndComparisonTests(unittest.TestCase):
    def test_m5_has_no_difference_with_a_second_administrator(self):
        team = M5Team()
        policy, relay = m5(team)
        p, new, relay_new = migrate_in_memory(policy, relay)
        self.assertEqual(p.templates, {"t-google": {"name": "Google", "people": ["bob", "carol"], "retired": False},
                                       "t-highlevel": {"name": "HighLevel", "people": ["bob"], "retired": False},
                                       "t-shared": {"name": "Shared", "people": ["carol"], "retired": False}})
        self.assertEqual(p.own_groups, {"meta": ["bob"]})  # the person tick: direct people, no template
        self.assertEqual(p.group_indexes, ["index-highlevel", "index-shared"])
        self.assertEqual(new.schema, 2)
        a = new.doc["assignments"]
        self.assertEqual((a["o-1"]["owner"], a["o-1"]["templates"]), ("alice", ["t-shared"]))
        self.assertEqual(a["o-2"]["cid"], a["o-2g"]["cid"])
        self.assertEqual(new.refresher("o-2g"), ("bob", "laptop"))  # refresher unchanged (R6)
        self.assertEqual(new.readers_for("o-2g"), policy.readers_for("o-2g"))  # the grant is never re-keyed
        meta = relay_new["credentials"]["meta"]
        self.assertEqual((meta["owner"], meta["people"], meta["templates"]), ("alice", ["bob"], ["t-shared"]))
        self.assertEqual(relay_new["credentials"]["google-workspace"]["accounts"],
                         relay["credentials"]["google-workspace"]["accounts"])
        document.check_records_2(relay_new, new.doc)
        for name, record in relay_new["credentials"].items():
            self.assertIn("dave", access.callers(new, record), name)  # implicit administrators kept (F14)
        self.assertEqual(access.callers(policy, relay["credentials"]["highlevel"]), {"alice", "bob", "dave"})
        self.assertEqual(mt.compare_documents(policy, new, relay, relay_new, {"o-1": "meta-token"}), [])

    def test_a_lost_call_or_account_is_listed_and_flagged(self):
        policy, relay = m5(M5Team())
        _p, new, relay_new = migrate_in_memory(policy, relay)
        relay_new["credentials"]["meta"]["templates"] = []
        relay_new["credentials"]["google-workspace"]["accounts"]["bob"] = "other@example.com"
        rows = mt.compare_documents(policy, new, relay, relay_new, {})
        self.assertEqual([(r["credential"], r["what"], r["who"], r["lost"]) for r in rows],
                         [("google-workspace", "account", "bob", True), ("meta", "call", "carol", True)])

    def test_derived_ids_are_the_same_on_every_run(self):
        policy, relay = m5(M5Team())
        first, again = mt.plan(policy.doc, relay), mt.plan(policy.doc, relay)
        self.assertEqual((first.cids, first.record_cids), (again.cids, again.record_cids))
        self.assertEqual(len(set(first.cids.values()) | set(first.record_cids.values())), 2 + 3)

    def test_what_the_rules_do_not_classify_stops_the_run(self):
        team = M5Team()
        cases = {
            "two groups one template name": (team.v1({"Shared": [], "shared": []}, {}), None, []),
            "a person-index name": (team.v1({"p-bob": []}, {}), None, []),
            "an oauth object without its grant": (
                team.v1({"g": []}, {"o-9": {"group": "g", "kind": "oauth", "provider": "highlevel"}}), None, []),
            "an unknown object": (team.v1({"g": []}, {}), None, ["stray"]),
            "a record without groups": (team.v1({"g": []}, {}), {"credentials": {"x": {"provider": "x"}}}, []),
        }
        for label, (policy, relay, objects) in cases.items():
            with self.subTest(label), self.assertRaisesRegex(mt.Stopped, "migration stopped"):
                mt.plan(policy.doc, relay, objects)


class GateTests(unittest.TestCase):
    def stub(self, person="alice", schema_two=False):
        team = M5Team()
        policy = team.v1({"g": []}, {})
        if schema_two:
            doc = dict(copy.deepcopy(policy.doc), schema=2, templates={}, retired_cids=[], applied_requests=[])
            doc.pop("groups")
            policy = Policy(sign_policy({k: v for k, v in doc.items() if k != "signature"},
                                        team.signers[("alice", "desk")]))
        signer = team.signers[(person, "laptop")]
        return SimpleNamespace(policy=policy, config={"person": person},
                               _identity=lambda: SimpleNamespace(ed25519=signer))

    def test_the_gate_passes_only_with_both_versions_and_an_administrator(self):
        ok = {"version": "0.7.0", "commit": "abc", "state": "serving"}
        self.assertEqual(mt.gate(self.stub(), ok, "0.9.0", NEEDS), [])
        self.assertEqual(mt.gate(self.stub(), dict(ok, version="0.7.1"), "0.10.0", NEEDS), [])
        refusals = {
            "old skill": (self.stub(), ok, "0.8.0", "update it to 0.9.0"),
            "old relay": (self.stub(), dict(ok, version="0.6.0"), "0.9.0", "the relay runs 0.6.0"),
            "relay names no version": (self.stub(), {"state": "serving"}, "0.9.0", "0.5.3 or older"),
            "relay unreachable": (self.stub(), None, "0.9.0", "could not be reached"),
            "relay invalid": (self.stub(), dict(ok, state="invalid"), "0.9.0", "policy-invalid"),
            "not an administrator": (self.stub("bob"), ok, "0.9.0", "only an administrator"),
            "already templates": (self.stub(schema_two=True), ok, "0.9.0", "nothing to migrate"),
        }
        for label, (store, status, version, words) in refusals.items():
            with self.subTest(label):
                problems = mt.gate(store, status, version, NEEDS)
                self.assertEqual(len(problems), 1, problems)
                self.assertIn(words, problems[0])

    def test_required_versions_and_the_announcement(self):
        needs = mt.required()
        self.assertTrue(mt._version(needs["skill"]) and mt._version(needs["relay"]))
        text = mt.announcement("Friday 18:00", NEEDS)
        self.assertIn("0.9.0", text)
        self.assertIn("change nothing", text)


def git(*args, cwd):
    subprocess.run(["git", *args], cwd=str(cwd), check=True, capture_output=True)


class MigrationCase(TeamCase):
    """alice administrator; bob in ops and in meta, the own group of relay record meta."""

    def team_and_relay(self):
        admin, pinned = self.team_setup()  # "Ops API" in ops, "Finance API" in finance
        bob = self.enrol_member(admin, pinned, "tb", "bob", "laptop")
        team_ops.admit(admin, "bob", ["ops"])
        team_ops.create_groups(admin, ["meta"])
        team_ops.set_groups(admin, "bob", ["meta", "ops"])
        self.relay_bare = self.root / "relay.git"
        git("init", "--quiet", "--bare", "--initial-branch=main", str(self.relay_bare), cwd=self.root)
        clone = self.relay_clone("relay")
        signer = admin._identity().ed25519
        first = document.first(admin.policy, signer, "https://relay.example.com", RELAY_PUBLIC, "alice")
        document.write(clone, first, "first")
        records = {"ops-relay": {"provider": "highlevel", "groups": ["ops"]},
                   "meta": {"provider": "meta", "groups": ["finance", "meta"]}}
        document.write(clone, document.next_version(first, admin.policy, signer,
                                                    lambda d: d["credentials"].update(records)), "records")
        return admin, bob, clone

    def relay_clone(self, name):
        clone = self.root / name
        git("clone", "--quiet", str(self.relay_bare), str(clone), cwd=self.root)
        return clone

    def break_relay_push(self, clone, broken=True):
        target = self.root / "missing.git" if broken else self.relay_bare
        git("remote", "set-url", "--push", "origin", str(target), cwd=clone)


class PublishTests(MigrationCase):
    def test_publish_policy_then_relay_and_lookup_through_person_indexes(self):
        admin, bob, clone = self.team_and_relay()
        doc, policy_epoch = document.read(clone), admin.policy.epoch
        comparison = mt.compare(admin, doc)
        self.assertEqual(list(comparison), [])
        self.assertEqual(sorted(comparison.templates), ["t-finance", "t-ops"])
        result = mt.publish(admin, doc, comparison, clone=clone)
        policy = admin.policy
        self.assertEqual((policy.schema, policy.epoch), (2, policy_epoch + 1))  # 41 to 42 (G7)
        new = document.read(clone)
        self.assertEqual((new["schema"], new["epoch"], new["policy_epoch"]), (2, doc["epoch"] + 1, policy.epoch))
        self.assertEqual(result["relay_epoch"], new["epoch"])
        self.assertTrue({"index-ops", "index-finance"} <= set(policy.doc["retired"]))
        held = sorted(p.name for p in (admin.clone / "objects").glob("index-p-*.json"))
        self.assertEqual(held, ["index-p-alice.json", "index-p-bob.json"])
        meta = new["credentials"]["meta"]
        self.assertEqual((meta["owner"], meta["people"], meta["templates"]), ("alice", ["bob"], ["t-finance"]))
        self.assertEqual(bob.open().list_entries(), ["Ops API"])
        status = {"policy_epoch": policy.epoch, "relay_epoch": new["epoch"], "state": "serving"}
        self.assertEqual(mt.state(admin, new, status)["state"], "served")
        self.assertIsNone(mt.finish(admin, clone=clone))  # nothing to finish

    def test_a_moved_head_restarts_at_compare(self):
        admin, _bob, clone = self.team_and_relay()
        doc = document.read(clone)
        comparison = mt.compare(admin, doc)
        team_ops.create_groups(admin, ["later"])  # the team head moves
        with self.assertRaisesRegex(mt.MovedOn, "compare again"):
            mt.publish(admin, doc, comparison, clone=clone)
        self.assertEqual(admin.open().policy.schema, 1)
        doc, comparison = document.read(clone), mt.compare(admin, document.read(clone))
        signer = admin._identity().ed25519
        document.write(clone, document.next_version(doc, admin.policy, signer,
                                                    lambda d: d["credentials"].pop("ops-relay")), "moved")
        with self.assertRaisesRegex(mt.MovedOn, "compare again"):  # the relay head moved
            mt.publish(admin, doc, comparison, clone=clone)
        self.assertEqual(admin.open().policy.schema, 1)
        self.assertEqual(document.read(clone)["schema"], 1)


class FailureSequenceTests(MigrationCase):
    def test_sequence_5_a_failed_relay_push_leaves_only_finish(self):
        admin, _bob, clone = self.team_and_relay()
        doc = document.read(clone)
        comparison = mt.compare(admin, doc)
        self.break_relay_push(clone)
        with self.assertRaisesRegex(mt.HalfPublished, "cannot be undone"):
            mt.publish(admin, doc, comparison, clone=clone)
        self.assertEqual(admin.policy.schema, 2)
        self.assertEqual(document.read(clone), doc)  # relay.json is as GitHub holds it: schema 1
        view = mt.state(admin, doc)
        self.assertEqual((view["state"], view["actions"], view["message"]),
                         ("migration-incomplete", ["finish"], mt.NO_UNDO))
        self.assertFalse(any("undo" in name for name in dir(mt)))  # the page has nothing to offer but Finish
        # A hand-made policy 43 restoring groups is refused: schema 1 never returns, and the group
        # index's id is retired for good (accept._structural).
        old, _migration = mt.migration_base(admin)
        signer = admin._identity().ed25519
        back = copy.deepcopy(old.doc)
        back.pop("signature")
        back.update(epoch=admin.policy.epoch + 1, previous=admin.policy.hash)
        with self.assertRaisesRegex(SecretStoreError, "retired id index-"):  # the group indexes' tombstones dropped
            validate_transition(admin.policy, sign_policy(back, signer))
        back["retired"] = copy.deepcopy(admin.policy.doc["retired"])
        with self.assertRaisesRegex(SecretStoreError, "never returns to schema 1"):
            validate_transition(admin.policy, sign_policy(back, signer))
        policy_43 = next_policy(admin.policy, signer, lambda d: None)
        index = seal_object(old, "index-ops", "index", {"entries": {}}, signer,
                            admin.checkpoint.objects["index-ops"], epoch=admin.policy.epoch + 1)
        with self.assertRaisesRegex(RuleRefusal, "retired") as caught:
            accept_commit(admin.policy, admin.checkpoint, {"policy.json": policy_43,
                                                           "objects/index-ops.json": index}, {})
        self.assertEqual(caught.exception.code, "object-retired")
        self.break_relay_push(clone, broken=False)
        commit = mt.finish(admin, clone=clone)
        self.assertTrue(commit)
        new = document.read(clone)
        self.assertEqual((new["schema"], new["epoch"], new["policy_epoch"]),
                         (2, doc["epoch"] + 1, admin.policy.epoch))
        self.assertEqual(new["credentials"]["meta"]["people"], ["bob"])
        status = {"policy_epoch": admin.policy.epoch, "relay_epoch": new["epoch"], "state": "serving"}
        self.assertEqual(mt.state(admin, new, status)["actions"], [])
        self.assertIsNone(mt.finish(admin, clone=clone))

    def test_sequence_1_a_removed_person_never_returns_through_the_half_state(self):
        admin, _bob, clone = self.team_and_relay()
        relay_7 = document.read(clone)
        named = relay_7["policy_epoch"]
        team_ops.remove(admin, "bob")  # policy 41 removes bob; relay 7 still names policy 40
        self.assertGreater(admin.policy.epoch, named)
        comparison = mt.compare(admin, relay_7)
        self.assertNotIn("bob", {r["who"] for r in comparison})  # bob is gone on both sides
        self.break_relay_push(clone)
        with self.assertRaises(mt.HalfPublished):
            mt.publish(admin, relay_7, comparison, clone=clone)
        migrated = admin.policy.epoch
        # After a restart and on a fresh clone the state is the same: only Finish.
        again = self.member("ta", "alice", "laptop").open()
        fresh = self.relay_clone("relay-fresh")
        self.assertEqual(mt.state(again, document.read(fresh))["actions"], ["finish"])
        self.assertEqual(document.read(fresh), relay_7)
        mt.finish(again, clone=fresh)
        new = document.read(fresh)
        self.assertEqual((new["schema"], new["epoch"], new["policy_epoch"]), (2, relay_7["epoch"] + 1, migrated))
        for name, record in new["credentials"].items():
            self.assertNotIn("bob", access.callers(again.policy, record), name)
            self.assertNotIn("bob", record["people"])


if __name__ == "__main__":
    unittest.main()
