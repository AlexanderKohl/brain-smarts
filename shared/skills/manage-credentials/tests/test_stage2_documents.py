"""Stage 2 documents, pure logic (design credential-admin-stage-2.md, R1, R5, L1, M2): the schema-2
policy beside schema 1, readers and writers with the grant and refresher exceptions, transitions,
person-index content, request paths, the access functions (the schema-1 one against relay 0.6.0's
Authority.granted) and the schema-2 relay document. Every key is generated here; nothing is secret."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import copy
import itertools
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from secret_store import access, keys  # noqa: E402
from secret_store.accept_rules import RuleRefusal, check_person_index, split_files  # noqa: E402
from secret_store.errors import SecretStoreError  # noqa: E402
from secret_store.policy import Policy, public_entry, sign_policy, validate_transition  # noqa: E402
from team_relay import document  # noqa: E402

REPO = "0123456789abcdef0123456789abcdef"


def entry():
    x, e = keys.generate_key_pairs()
    return public_entry(x.public_key(), e.public_key()), e


class Team:
    """alice (administrator, desk and laptop), bob and carol (laptop each), a recovery key."""

    def __init__(self):
        self.signers = {}
        people = {}
        for person, computers in (("alice", ("desk", "laptop")), ("bob", ("laptop",)), ("carol", ("laptop",))):
            people[person] = {"computers": {}, "disabled_refresher": []}
            for computer in computers:
                public, signer = entry()
                people[person]["computers"][computer] = public
                self.signers[(person, computer)] = signer
        self.recovery, self.recovery_signer = entry()
        self.people = people

    def v1(self, groups, assignments, refreshers=None, epoch=1, previous=None):
        doc = {"schema": 1, "type": "policy", "repository": REPO, "epoch": epoch, "previous": previous,
               "people": copy.deepcopy(self.people), "recovery": self.recovery, "groups": groups,
               "assignments": assignments, "refreshers": refreshers or {}, "retired": {},
               "administrators": ["alice"], "cites": []}
        return sign_policy(doc, self.signers[("alice", "desk")])

    def v2(self, templates, assignments, refreshers=None, epoch=1, previous=None, **extra):
        doc = {"schema": 2, "type": "policy", "repository": REPO, "epoch": epoch, "previous": previous,
               "people": copy.deepcopy(self.people), "recovery": self.recovery, "templates": templates,
               "assignments": assignments, "refreshers": refreshers or {}, "retired": {}, "retired_cids": [],
               "administrators": ["alice"], "applied_requests": [], "cites": []}
        doc.update(extra)
        return sign_policy(doc, self.signers[("alice", "desk")])

    def sign_id(self, person, computer="laptop"):
        return keys.key_id(self.signers[(person, computer)].public_key())

    def enc_ids(self, policy, *people):
        return {enc for (p, _c), (enc, _s) in policy.computers.items() if p in people}


def assignment(cid, kind="static", owner="alice", co=(), people=(), templates=(), suspended=(), provider=None):
    a = {"cid": cid, "kind": kind, "owner": owner, "co_managers": list(co), "people": list(people),
         "templates": list(templates), "suspended": list(suspended)}
    if provider:
        a["provider"] = provider
    return a


T_SHARED = {"t-shared": {"name": "Shared", "people": ["carol"], "retired": False}}


class SchemaTests(unittest.TestCase):
    def setUp(self):
        self.team = Team()

    def test_schema_one_is_still_accepted_with_its_groups(self):
        policy = Policy(self.team.v1({"ops": ["bob"]}, {"o-1": {"group": "ops", "kind": "static"}}))
        self.assertEqual(policy.schema, 1)
        self.assertEqual(policy.members("ops"), {"bob", "alice"})
        readers = set(policy.readers_for("o-1"))
        self.assertEqual(readers, self.team.enc_ids(policy, "alice", "bob") | {policy.recovery[0]})

    def test_schema_two_readers_are_sources_and_administrators_minus_suspended(self):
        policy = Policy(self.team.v2(T_SHARED, {
            "o-1": assignment("c-1", templates=["t-shared"]),
            "o-2": assignment("c-2", owner="bob", people=["carol"], suspended=["carol"])}))
        self.assertEqual(policy.credential_people("c-1"), {"alice", "carol"})
        self.assertEqual(set(policy.readers_for("o-1")),
                         self.team.enc_ids(policy, "alice", "carol") | {policy.recovery[0]})
        self.assertEqual(policy.credential_people("c-2"), {"alice", "bob"})  # suspension outranks the share
        self.assertEqual(policy.reading_set("carol"), {"c-1": ["o-1"]})
        self.assertEqual(policy.reading_set("alice"), {"c-1": ["o-1"], "c-2": ["o-2"]})

    def test_person_index_readers_and_writers(self):
        policy = Policy(self.team.v2({}, {"o-1": assignment("c-1", owner="bob")}))
        oid = policy.person_index_id("bob")
        self.assertEqual(oid, "index-p-bob")
        self.assertEqual(policy.assignment(oid), ("p-bob", "index"))
        self.assertEqual(set(policy.readers_for(oid)),
                         self.team.enc_ids(policy, "alice", "bob") | {policy.recovery[0]})
        self.assertTrue(policy.may_write(self.team.sign_id("alice", "desk"), oid))
        self.assertFalse(policy.may_write(self.team.sign_id("bob"), oid))  # administrators only (L1)
        with self.assertRaises(SecretStoreError):
            policy.assignment("index-p-nobody")

    def test_writers_owner_co_manager_not_suspended_or_reader(self):
        policy = Policy(self.team.v2(T_SHARED, {
            "o-1": assignment("c-1", owner="bob", co=["carol"], templates=["t-shared"])}))
        self.assertTrue(policy.may_write(self.team.sign_id("bob"), "o-1"))
        self.assertTrue(policy.may_write(self.team.sign_id("carol"), "o-1"))
        self.assertTrue(policy.may_write(self.team.sign_id("alice", "laptop"), "o-1"))
        suspended = Policy(self.team.v2(T_SHARED, {
            "o-1": assignment("c-1", owner="bob", co=["carol"], suspended=["carol"])}))
        self.assertFalse(suspended.may_write(self.team.sign_id("carol"), "o-1"))
        reader = Policy(self.team.v2(T_SHARED, {"o-1": assignment("c-1", templates=["t-shared"])}))
        self.assertFalse(reader.may_write(self.team.sign_id("carol"), "o-1"))  # a person with access only

    def signin(self, owner="alice", refresher="bob", people=("bob",), suspended=()):
        kw = {"owner": owner, "people": people, "suspended": suspended, "provider": "highlevel"}
        return self.team.v2({}, {"o-2": assignment("c-2", kind="oauth", **kw),
                                 "o-2g": assignment("c-2", kind="grant", **kw)},
                            refreshers={"o-2g": {"person": refresher, "computer": "laptop", "oauth": "o-2"}})

    def test_grant_exception_and_refresher_publishes_only_its_refresh(self):
        policy = Policy(self.signin())
        bob = self.team.sign_id("bob")
        self.assertEqual(set(policy.readers_for("o-2g")),
                         {policy.computers[("bob", "laptop")][0], policy.recovery[0]})
        self.assertTrue(policy.may_write(bob, "o-2g"))
        self.assertFalse(policy.may_write(self.team.sign_id("alice", "desk"), "o-2g"))
        self.assertTrue(policy.may_write(bob, "o-2"))
        self.assertTrue(policy.refresher_only(bob, "o-2"))  # not a manager: its refresh and nothing else
        self.assertFalse(policy.refresher_only(self.team.sign_id("alice", "desk"), "o-2"))
        self.assertFalse(Policy(self.signin(owner="bob")).refresher_only(bob, "o-2"))

    def test_acceptance_takes_the_refreshers_operation_and_nothing_else(self):
        from secret_store.accept import accept_commit
        from secret_store.checkpoint import Checkpoint
        from secret_store.oauth_ops import seal_revision
        policy = Policy(self.signin())
        checkpoint = Checkpoint(policy.repository, policy.epoch, policy.hash, {})
        bob = self.team.signers[("bob", "laptop")]
        plain = seal_revision(policy, "o-2", "oauth", {"provider": "highlevel"}, bob, None)
        with self.assertRaisesRegex(RuleRefusal, "only its refresh operation") as caught:
            accept_commit(policy, checkpoint, {"objects/o-2.json": plain}, {})
        self.assertEqual(caught.exception.code, "object-authority")
        refresh = seal_revision(policy, "o-2", "oauth", {"provider": "highlevel"}, bob, None, "op-1")
        accepted = accept_commit(policy, checkpoint, {"objects/o-2.json": refresh}, {})
        self.assertEqual(accepted.checkpoint.objects["o-2"]["revision"], 1)
        carol = self.team.signers[("carol", "laptop")]
        with self.assertRaises(RuleRefusal):
            accept_commit(policy, checkpoint, {"objects/o-2.json": seal_revision(
                policy, "o-2", "oauth", {"provider": "highlevel"}, carol, None, "op-1")}, {})

    def test_a_refresher_without_access_is_refused(self):
        with self.assertRaisesRegex(SecretStoreError, "no access"):
            Policy(self.signin(people=()))
        with self.assertRaisesRegex(SecretStoreError, "no access"):
            Policy(self.signin(suspended=("bob",)))

    def test_shape_refusals(self):
        v2 = self.team.v2
        cases = {
            "unknown template": ({}, {"o-1": assignment("c-1", templates=["t-x"])}),
            "retired template": ({"t-x": {"name": "X", "people": [], "retired": True}},
                                 {"o-1": assignment("c-1", templates=["t-x"])}),
            "suspended administrator": ({}, {"o-1": assignment("c-1", suspended=["alice"])}),
            "unenrolled owner": ({}, {"o-1": assignment("c-1", owner="dave")}),
            "disagreeing objects": ({}, {"o-2": assignment("c-2", kind="oauth", provider="highlevel"),
                                         "o-3": assignment("c-2", kind="static", people=["bob"])}),
            "two live templates of one name": ({"t-a": {"name": "Ops", "people": [], "retired": False},
                                                "t-b": {"name": "ops", "people": [], "retired": False}}, {}),
            "group field": ({}, {"o-1": {**assignment("c-1"), "group": "ops"}}),
        }
        for label, (templates, assignments) in cases.items():
            with self.subTest(label), self.assertRaises(SecretStoreError):
                Policy(v2(templates, assignments))
        with self.assertRaises(SecretStoreError):
            Policy(v2({}, {"o-1": assignment("c-1")}, retired_cids=["c-1"]))
        with self.assertRaises(SecretStoreError):
            Policy(v2({}, {}, applied_requests=["not-hex"]))
        doc = v2({}, {})
        doc["groups"] = {}
        with self.assertRaisesRegex(SecretStoreError, "unexpected or missing fields"):
            Policy(doc)


class TransitionTests(unittest.TestCase):
    def setUp(self):
        self.team = Team()

    def chain(self, first, build_next):
        current = Policy(first)
        return current, build_next(current)

    def test_schema_one_to_two_and_never_back(self):
        one = Policy(self.team.v1({"ops": ["bob"]}, {"o-1": {"group": "ops", "kind": "static"}}))
        two_doc = self.team.v2({"t-ops": {"name": "ops", "people": ["bob"], "retired": False}},
                               {"o-1": assignment("c-1", templates=["t-ops"])}, epoch=2, previous=one.hash)
        two = validate_transition(one, two_doc)
        self.assertEqual(two.schema, 2)
        back = self.team.v1({"ops": ["bob"]}, {"o-1": {"group": "ops", "kind": "static"}}, epoch=3, previous=two.hash)
        with self.assertRaisesRegex(SecretStoreError, "never returns to schema 1"):
            validate_transition(two, back)
        kind_changed = self.team.v2({}, {"o-1": assignment("c-1", kind="oauth")}, epoch=2, previous=one.hash)
        with self.assertRaises(SecretStoreError):
            validate_transition(one, kind_changed)

    def test_schema_two_rules(self):
        t = {"t-a": {"name": "A", "people": [], "retired": False}}
        one = Policy(self.team.v2(t, {"o-1": assignment("c-1", templates=["t-a"])}))
        nxt = dict(epoch=2, previous=one.hash)
        ok = self.team.v2(t, {"o-1": assignment("c-1", owner="bob", people=["carol"], templates=["t-a"])}, **nxt)
        self.assertEqual(validate_transition(one, ok).credential_people("c-1"), {"alice", "bob", "carol"})
        refused = {
            "a template dropped": self.team.v2({}, {"o-1": assignment("c-1")}, **nxt),
            "a credential id changed": self.team.v2(t, {"o-1": assignment("c-9", templates=["t-a"])}, **nxt),
            "a credential left without retiring": self.team.v2(
                t, {}, retired={"o-1": "0" * 64}, **nxt),
        }
        for label, doc in refused.items():
            with self.subTest(label), self.assertRaises(SecretStoreError):
                validate_transition(one, doc)
        retired = self.team.v2({"t-a": {"name": "A", "people": [], "retired": True}}, {"o-1": assignment("c-1")},
                               **nxt)
        two = validate_transition(one, retired)
        revived = self.team.v2(t, {"o-1": assignment("c-1")}, epoch=3, previous=two.hash)
        with self.assertRaisesRegex(SecretStoreError, "came back"):
            validate_transition(two, revived)
        gone = self.team.v2(t, {}, retired={"o-1": "0" * 64}, retired_cids=["c-1"], **nxt)
        three = validate_transition(one, gone)
        reused = self.team.v2(t, {"o-5": assignment("c-1")}, retired={"o-1": "0" * 64}, retired_cids=[],
                              epoch=3, previous=three.hash)
        with self.assertRaises(SecretStoreError):
            validate_transition(three, reused)


class IndexAndRequestTests(unittest.TestCase):
    def test_person_index_lists_exactly_what_the_person_reads(self):
        team = Team()
        policy = Policy(team.v2(T_SHARED, {"o-1": assignment("c-1", templates=["t-shared"]),
                                           "o-2": assignment("c-2", people=["bob"])}))
        good = {"entries": {"meta-token": {"cid": "c-1", "objects": ["o-1"]}}}
        check_person_index(good, "index-p-carol", policy)
        bad = [{"entries": {}},
               {"entries": {"meta-token": {"cid": "c-2", "objects": ["o-2"]}}},
               {"entries": {"a": {"cid": "c-1", "objects": ["o-1"]}, "b": {"cid": "c-1", "objects": ["o-1"]}}},
               {"entries": {"meta-token": "o-1"}},
               {"entries": good["entries"], "extra": 1}]
        for payload in bad:
            with self.subTest(payload), self.assertRaises(RuleRefusal):
                check_person_index(payload, "index-p-carol", policy)

    def test_request_paths_of_stage_two_are_outside_the_policy(self):
        for suffix in (".request", ".accept", ".object", ".answer", ""):
            files = {f"requests/0123456789abcdef{suffix}.json": {"x": 1}, "policy.json": {"p": 1}}
            policy_doc, objects, records = split_files(files)
            self.assertEqual((policy_doc, objects, records), ({"p": 1}, {}, {}))
        with self.assertRaises(RuleRefusal):
            split_files({"requests/0123456789abcdef.other.json": {}})


# relay 0.6.0 (brain-relay 01b6a1b), relay/authority.py, Authority.granted, as written there:
#     groups = self.policy.doc["groups"]
#     return any(g in groups and person in self.policy.members(g) for g in record.groups)
def relay_060_granted(policy, person, record_groups):
    groups = policy.doc["groups"]
    return any(g in groups and person in policy.members(g) for g in record_groups)


class AccessTests(unittest.TestCase):
    def test_schema_one_granted_equals_relay_060(self):
        team = Team()
        policy = Policy(team.v1({"highlevel": ["bob"], "google": ["bob", "carol"], "shared": ["carol"],
                                 "empty": []}, {}))
        names = ["highlevel", "google", "shared", "empty", "unknown"]
        for size in range(0, 3):
            for groups in itertools.combinations(names, size):
                for person in ("alice", "bob", "carol", "dave"):
                    with self.subTest(groups=groups, person=person):
                        self.assertEqual(access.granted_v1(policy, person, {"groups": list(groups)}),
                                         relay_060_granted(policy, person, groups))
                        self.assertEqual(access.granted(policy, person, {"groups": list(groups)}),
                                         relay_060_granted(policy, person, groups))

    def test_schema_two_granted_counts_administrators_and_templates(self):
        team = Team()
        policy = Policy(team.v2({"t-google": {"name": "Google", "people": ["bob", "carol"], "retired": False},
                                 "t-old": {"name": "Old", "people": ["bob"], "retired": True}}, {}))
        record = {"cid": "c-9", "owner": "alice", "co_managers": [], "people": [], "templates": ["t-google"],
                  "suspended": []}
        self.assertEqual(access.callers(policy, record), {"alice", "bob", "carol"})
        self.assertEqual(access.callers(policy, {**record, "suspended": ["carol"]}), {"alice", "bob"})
        self.assertEqual(access.callers(policy, {**record, "templates": ["t-old"]}), {"alice"})
        self.assertTrue(access.granted(policy, "alice", {**record, "templates": []}))  # implicit administrator

    def test_account_requirement(self):
        record = {"per_person": True, "accounts": {"bob": "Bob@Example.com"}}
        self.assertEqual(access.account_requirement(record, "bob"), "bob@example.com")
        self.assertIsNone(access.account_requirement(record, "carol"))
        self.assertIsNone(access.account_requirement({"accounts": {"bob": "b@example.com"}}, "bob"))


class RelayDocumentTests(unittest.TestCase):
    def setUp(self):
        from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
        from secret_store import hpke
        import base64
        self.team = Team()
        self.relay_key = base64.b64encode(hpke.public_bytes(X25519PrivateKey.generate().public_key())).decode()
        self.p1 = Policy(self.team.v1({"ops": ["bob"]}, {}))
        self.p2 = Policy(self.team.v2(T_SHARED, {}))

    def record(self, **extra):
        base = {"provider": "highlevel", "hosts": ["services.leadconnectorhq.com"], "allow": [], "deny": [],
                "tokens": ["default"], "relayed": True}
        base.update(extra)
        return base

    def doc(self, policy, schema, credentials):
        signer = self.team.signers[("alice", "desk")]
        first = document.first(policy, signer, "https://relay.example.com", self.relay_key, "alice")
        if schema == 1:
            return document.next_version(first, policy, signer, lambda d: d["credentials"].update(credentials))

        def change(d):
            d["schema"] = 2
            d["applied_requests"] = []
            d["credentials"].update(credentials)
        return document.next_version(first, policy, signer, change)

    def test_schema_two_document_verifies_against_a_schema_two_policy(self):
        access_fields = {"cid": "c-9", "owner": "alice", "co_managers": [], "people": ["bob"],
                         "templates": ["t-shared"], "suspended": []}
        signed = self.doc(self.p2, 2, {"highlevel": self.record(**access_fields)})
        view = document.verify(signed, self.p2)
        self.assertEqual(view.schema, 2)
        self.assertFalse(view.half_published)
        self.assertEqual(signed["applied_requests"], [])
        with self.assertRaisesRegex(SecretStoreError, "schema 2 but the team policy is not"):
            document.verify(signed, self.p1)

    def test_schema_two_record_refusals(self):
        good = {"cid": "c-9", "owner": "alice", "co_managers": [], "people": [], "templates": [], "suspended": []}
        bad = {"groups": {**good, "groups": ["ops"]}, "unknown template": {**good, "templates": ["t-x"]},
               "unenrolled": {**good, "people": ["dave"]}, "suspended administrator": {**good, "suspended": ["alice"]},
               "no cid": {k: v for k, v in good.items() if k != "cid"}}
        for label, fields in bad.items():
            with self.subTest(label), self.assertRaises(SecretStoreError):
                self.doc(self.p2, 2, {"x": self.record(**fields)})
        with self.assertRaisesRegex(SecretStoreError, "repeated"):
            self.doc(self.p2, 2, {"x": self.record(**good), "y": self.record(**good)})

    def test_schema_one_document_beside_a_schema_two_policy_is_the_half_state(self):
        signed = self.doc(self.p1, 1, {"highlevel": self.record(groups=["ops"])})
        self.assertFalse(document.verify(signed, self.p1).half_published)
        self.assertTrue(document.verify(signed, self.p2).half_published)


if __name__ == "__main__":
    unittest.main()
