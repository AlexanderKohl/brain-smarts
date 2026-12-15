"""Stage 2 assignment requests and their preview (design credential-admin-stage-2.md, R2 to R4, T
"Requests"; packet 2B): every payload accepted and every other field refused, expiry, a stale base on
each field, a delete stale when only its grant moved, register limited to static credentials and
refused on an existing id or name, a transfer approvable only with its acceptance, a relay approval
applied once although its cleanup fails, and the preview of each action. The first classes are pure
(documents built here); the last runs real team stores on bare local repositories with a fake
keyring. Every key is generated here and every value is fictional."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import base64
import copy
import unittest
from datetime import datetime, timedelta, timezone
from unittest import mock

from test_secret_store_store import OTHER, VALUE, setUpModule, tearDownModule  # noqa: F401
from test_stage2_documents import T_SHARED, Team, assignment
from test_stage2_documents_access import THIRD, Stage2TeamCase

from admin_page import preview  # noqa: E402
from secret_store import request, signing  # noqa: E402
from secret_store import team as team_ops  # noqa: E402
from secret_store.errors import SecretStoreError  # noqa: E402
from secret_store.policy import Policy, object_hash  # noqa: E402
from team_relay import document  # noqa: E402

NOW = datetime(2026, 12, 5, 9, 12, tzinfo=timezone(timedelta(hours=10)))
TEMPLATES = {**T_SHARED, "t-ops": {"name": "Ops", "people": ["bob"], "retired": False}}


def relay_key():
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
    from secret_store import hpke
    return base64.b64encode(hpke.public_bytes(X25519PrivateKey.generate().public_key())).decode()


def relay_doc(policy, signer, records):
    first = document.first(policy, signer, "https://relay.example.com", relay_key(), "alice")

    def change(d):
        d["schema"], d["applied_requests"] = 2, []
        d["credentials"].update(copy.deepcopy(records))
    return document.next_version(first, policy, signer, change)


def relay_record(cid="r-1", owner="bob", **extra):
    record = {"provider": "google-workspace", "hosts": ["www.googleapis.com"], "allow": [], "deny": [],
              "tokens": ["default"], "relayed": True, "per_person": True, "accounts": {}, "cid": cid,
              "owner": owner, "co_managers": [], "people": [], "templates": [], "suspended": []}
    record.update(extra)
    return record


def resign(doc, signer, **changes):
    body = {k: v for k, v in doc.items() if k != "signature"}
    body.update(changes)
    return signing.sign(body, signer)


class Fixture(unittest.TestCase):
    """alice (administrator), bob owns c-1 (static, on t-shared: carol) and c-3 (a sign-in bob
    refreshes); alice owns c-2; a relay record r-1 (per-person) owned by bob."""

    def setUp(self):
        self.team = Team()
        kw = {"owner": "bob", "provider": "highlevel"}
        self.policy = Policy(self.team.v2(TEMPLATES, {
            "o-1": assignment("c-1", owner="bob", templates=["t-shared"]),
            "o-2": assignment("c-2"),
            "o-3": assignment("c-3", kind="oauth", **kw), "o-3g": assignment("c-3", kind="grant", **kw)},
            refreshers={"o-3g": {"person": "bob", "computer": "laptop", "oauth": "o-3"}}))
        self.objects = {oid: {"revision": 1, "hash": str(i) * 64} for i, oid in enumerate(
            ["o-1", "o-2", "o-3", "o-3g", "index-p-alice", "index-p-bob", "index-p-carol"], start=1)}
        self.relay = relay_doc(self.policy, self.team.signers[("alice", "desk")], {"workspace": relay_record()})
        self.snap = self.snapshot()

    def snapshot(self, policy=None, objects=None, relay="same", applied=()):
        return request.Snapshot(policy or self.policy, objects or self.objects,
                                {"Ops API": "c-1", "Finance API": "c-2", "ghl": "c-3"},
                                self.relay if relay == "same" else relay, frozenset(applied))

    def signer(self, person):
        return self.team.signers[(person, "laptop")]

    def draft(self, action, payload, cid="c-1", home="team", person="bob", snap=None, **kw):
        return request.draft(snap or self.snap, (person, "laptop"), self.signer(person), action, payload, cid, home,
                             NOW, **kw)

    def register(self, name="Carol API", kind="static", person="carol", snap=None):
        snap = snap or self.snap
        rid = "00000000000000aa"
        staged = request._staged(snap, person, "c-new", {"token": THIRD}, None, self.signer(person))
        payload = {"name": name, "kind": kind, "fields": ["token"], "staged_object": request.path_of(rid, "object"),
                   "object_hash": object_hash(staged), "target_epoch": snap.policy.epoch + 1}
        return self.draft("register", payload, cid="c-new", person=person, snap=snap, rid=rid), staged


class SchemaTests(Fixture):
    def cases(self):
        return {
            "share person": ("share", {"person": "carol"}, "c-1", "team"),
            "share template": ("share", {"template": "t-ops"}, "c-1", "team"),
            "unshare template": ("unshare", {"template": "t-shared"}, "c-1", "team"),
            "co-manager": ("co-manager", {"person": "carol", "add": True}, "c-1", "team"),
            "transfer": ("transfer", {"to": "carol"}, "c-1", "team"),
            "delete": ("delete", {}, "c-1", "team"),
            "account": ("account", {"person": "carol", "account": "carol@example.com"}, "r-1", "relay"),
            "relay share": ("share", {"person": "carol"}, "r-1", "relay"),
        }

    def test_each_payload_is_accepted(self):
        for label, (action, payload, cid, home) in self.cases().items():
            with self.subTest(label):
                doc = self.draft(action, payload, cid, home)
                self.assertEqual(request.check_request(doc, self.policy), doc)
                self.assertIsNone(request.stale(doc, self.snap, NOW))
                self.assertEqual(doc["expires_at"], (NOW + timedelta(days=7)).isoformat())
        doc, _staged = self.register()
        self.assertEqual(doc["base"], {"policy_epoch": 1, "policy_hash": self.policy.hash,
                                       "absent": {"cid": "c-new", "name": "Carol API"}})
        self.assertIsNone(request.stale(doc, self.snap, NOW))
        removal = self.draft("account", {"person": "carol", "remove": True}, "r-1", "relay",
                             snap=self.snapshot(relay=relay_doc(self.policy, self.team.signers[("alice", "desk")], {
                                 "workspace": relay_record(accounts={"carol": "carol@example.com"})})))
        self.assertEqual(removal["payload"], {"person": "carol", "remove": True})

    def test_every_other_field_is_refused(self):
        bob = self.signer("bob")
        for label, (action, payload, cid, home) in self.cases().items():
            doc = self.draft(action, payload, cid, home)
            with self.subTest(label, where="top level"), self.assertRaises(SecretStoreError):
                request.check_request(resign(doc, bob, extra=1), self.policy)
            with self.subTest(label, where="payload"), self.assertRaises(SecretStoreError):
                request.check_request(resign(doc, bob, payload={**doc["payload"], "extra": 1}), self.policy)
            with self.subTest(label, where="base"), self.assertRaises(SecretStoreError):
                request.check_request(resign(doc, bob, base={**doc["base"], "extra": 1}), self.policy)
        doc = self.draft("share", {"person": "carol"})
        refused = {"unsigned": {k: v for k, v in doc.items() if k != "signature"} | {"signature": "AA=="},
                   "signed by another": resign(doc, self.signer("carol")),
                   "another repository": resign(doc, bob, repository="f" * 32),
                   "account at the team home": resign(self.draft("account", {"person": "carol", "account": "c@example.com"},
                                                                 "r-1", "relay"), bob, home="team"),
                   "delete at the relay home": resign(doc, bob, action="delete", payload={}, home="relay"),
                   "unknown action": resign(doc, bob, action="rename")}
        for label, bad in refused.items():
            with self.subTest(label), self.assertRaises(SecretStoreError):
                request.check_request(bad, self.policy)
        with self.assertRaisesRegex(SecretStoreError, "share payload"):
            self.draft("share", {"person": "carol", "template": "t-ops"})

    def test_expiry_and_lifetime(self):
        doc = self.draft("share", {"person": "carol"})
        self.assertIsNone(request.stale(doc, self.snap, NOW + timedelta(days=6)))
        self.assertTrue(request.stale(doc, self.snap, NOW + timedelta(days=7)).startswith("expired"))
        with self.assertRaisesRegex(SecretStoreError, "seven days"):
            self.draft("share", {"person": "carol"}, lifetime=timedelta(days=7, seconds=1))
        bad = resign(doc, self.signer("bob"), expires_at=doc["created_at"])
        with self.assertRaisesRegex(SecretStoreError, "seven days"):
            request.check_request(bad, self.policy)
        with self.assertRaisesRegex(SecretStoreError, "offset"):
            request.check_request(resign(doc, self.signer("bob"), created_at="2026-12-05T09:12:00"), self.policy)

    def test_applied_id_is_never_applied_again(self):
        doc = self.draft("share", {"person": "carol"})
        self.assertEqual(request.stale(doc, self.snapshot(applied=[doc["id"]]), NOW), "applied already")

    def test_register_is_static_only(self):
        with self.assertRaisesRegex(SecretStoreError, "G6"):
            self.register(kind="oauth")
        doc, _staged = self.register()
        forged = resign(doc, self.signer("carol"), payload={**doc["payload"], "kind": "grant"})
        with self.assertRaisesRegex(SecretStoreError, "G6"):  # the approval reads it through check_request
            request.check_request(forged, self.policy)


class AuthorityTests(Fixture):
    def test_owner_or_co_manager_not_suspended(self):
        with self.assertRaisesRegex(SecretStoreError, "not an owner or co-manager"):
            self.draft("share", {"person": "carol"}, person="carol")  # a reader through t-shared
        with self.assertRaisesRegex(SecretStoreError, "not an owner or co-manager"):
            self.draft("share", {"person": "carol"}, person="alice")  # an administrator, not c-1's manager
        suspended = Policy(self.team.v2(TEMPLATES, {
            "o-1": assignment("c-1", owner="bob", co=["carol"], suspended=["carol"])}))
        snap = self.snapshot(policy=suspended, relay=None)
        with self.assertRaisesRegex(SecretStoreError, "suspended"):
            self.draft("share", {"person": "alice"}, person="carol", snap=snap)
        self.assertEqual(self.draft("co-manager", {"person": "carol", "add": False}, snap=snap)["action"],
                         "co-manager")

    def test_a_register_by_a_person_suspended_anywhere_is_refused(self):
        # Review finding 3 (R1, R2): suspension lives on each credential; any one of them refuses a register.
        doc, _staged = self.register()
        suspended = Policy(self.team.v2(TEMPLATES, {
            "o-1": assignment("c-1", owner="bob", templates=["t-shared"], suspended=["carol"]),
            "o-2": assignment("c-2")}))
        snap = self.snapshot(policy=suspended, relay=None)
        with self.assertRaisesRegex(SecretStoreError, "carol is suspended on credential c-1"):
            self.register(snap=snap)
        with self.assertRaisesRegex(SecretStoreError, "suspended on credential c-1"):
            request.authority(doc, snap)
        shown = preview.diff(doc, snap)
        self.assertEqual(shown["register"]["suspended_on"], ["c-1"])
        # A relay record's suspended list counts as well.
        relay = copy.deepcopy(self.relay)
        next(iter(relay["credentials"].values()))["suspended"] = ["carol"]
        with self.assertRaisesRegex(SecretStoreError, "carol is suspended"):
            request.authority(doc, self.snapshot(relay=relay))
        self.assertEqual(preview.diff(doc, self.snap)["register"]["suspended_on"], [])

    def test_changes_the_documents_would_refuse(self):
        cases = {"nothing changes": ("unshare", {"person": "carol"}, "c-1"),
                 "a retired template": ("share", {"template": "t-x"}, "c-1"),
                 "an unenrolled person": ("share", {"person": "dave"}, "c-1"),
                 "the owner as co-manager": ("co-manager", {"person": "bob", "add": True}, "c-1"),
                 "an unknown credential": ("share", {"person": "carol"}, "c-9")}
        for label, (action, payload, cid) in cases.items():
            with self.subTest(label), self.assertRaises(SecretStoreError):
                self.draft(action, payload, cid)
        taken = self.snapshot(relay=relay_doc(self.policy, self.team.signers[("alice", "desk")], {
            "workspace": relay_record(accounts={"bob": "shared@example.com"})}))
        with self.assertRaisesRegex(SecretStoreError, "already bob's account"):
            self.draft("account", {"person": "carol", "account": "Shared@example.com"}, "r-1", "relay", snap=taken)


class StaleTests(Fixture):
    def test_stale_on_each_base_field(self):
        bob = self.signer("bob")
        team = self.draft("share", {"person": "carol"})
        relay = self.draft("share", {"person": "carol"}, "r-1", "relay")
        for doc, fields in ((team, ("policy_epoch", "policy_hash", "assignment_hash", "targets", "indexes")),
                            (relay, ("policy_epoch", "policy_hash", "relay_epoch", "relay_hash", "assignment_hash"))):
            for name in fields:
                value = doc["base"][name]
                moved = (value + 1 if isinstance(value, int) else "f" * 64 if isinstance(value, str)
                         else [{"id": value[0]["id"], "hash": "f" * 64}])
                changed = resign(doc, bob, base={**doc["base"], name: moved})
                with self.subTest(doc["home"], field=name):
                    request.check_request(changed, self.policy)
                    self.assertIsNotNone(request.stale(changed, self.snap, NOW))

    def test_stale_when_the_state_moves(self):
        doc = self.draft("share", {"person": "carol"})
        later = Policy(self.team.v2(TEMPLATES, self.policy.doc["assignments"], self.policy.doc["refreshers"],
                                    epoch=2, previous=self.policy.hash))
        self.assertIn("policy changed", request.stale(doc, self.snapshot(policy=later), NOW))
        moved = {**self.objects, "o-1": {"revision": 2, "hash": "e" * 64}}
        self.assertIn("object o-1", request.stale(doc, self.snapshot(objects=moved), NOW))
        index = {**self.objects, "index-p-carol": {"revision": 2, "hash": "e" * 64}}
        self.assertIn("index index-p-carol", request.stale(doc, self.snapshot(objects=index), NOW))
        relay = self.draft("account", {"person": "carol", "account": "carol@example.com"}, "r-1", "relay")
        newer = document.next_version(self.relay, self.policy, self.team.signers[("alice", "desk")],
                                      lambda d: d["credentials"]["workspace"].update(hosts=["example.com"]))
        self.assertIn("relay document changed", request.stale(relay, self.snapshot(relay=newer), NOW))

    def test_a_delete_is_stale_when_only_its_grant_moved(self):
        doc = self.draft("delete", {}, cid="c-3")
        self.assertEqual([t["id"] for t in doc["base"]["targets"]], ["o-3", "o-3g"])
        self.assertEqual([i["id"] for i in doc["base"]["indexes"]], ["index-p-alice", "index-p-bob"])
        grant_moved = {**self.objects, "o-3g": {"revision": 2, "hash": "e" * 64}}  # set_grant_fields
        self.assertEqual(request.stale(doc, self.snapshot(objects=grant_moved), NOW),
                         "object o-3g changed since the request was made")

    def test_register_stale_on_any_policy_commit_and_refused_on_an_existing_id_or_name(self):
        doc, _staged = self.register()
        later = Policy(self.team.v2(TEMPLATES, self.policy.doc["assignments"], self.policy.doc["refreshers"],
                                    epoch=2, previous=self.policy.hash))
        self.assertIn("policy changed", request.stale(doc, self.snapshot(policy=later), NOW))
        with self.assertRaisesRegex(SecretStoreError, "named Ops API exists"):
            self.register(name="Ops API")
        named = request.Snapshot(self.policy, self.objects, {"Carol API": "c-1"}, None)
        self.assertEqual(request.stale(doc, named, NOW), "a credential named Carol API exists")
        taken = resign(doc, self.signer("carol"), cid="c-1",
                       base={**doc["base"], "absent": {"cid": "c-1", "name": "Carol API"}})
        self.assertEqual(request.stale(taken, self.snap, NOW), "credential id c-1 exists")

    def test_relay_applied_walks_the_verified_chain(self):
        signer = self.team.signers[("alice", "desk")]
        v2 = document.next_version(self.relay, self.policy, signer,
                                   lambda d: d.update(applied_requests=["00000000000000a1"]))
        v3 = document.next_version(v2, self.policy, signer, lambda d: d.update(applied_requests=["00000000000000a2"]))
        self.assertEqual(request.relay_applied([v3, v2, self.relay]), {"00000000000000a1", "00000000000000a2"})
        with self.assertRaisesRegex(SecretStoreError, "does not chain"):
            request.relay_applied([v3, self.relay])


class AcceptanceTests(Fixture):
    def test_a_transfer_needs_its_new_owners_acceptance(self):
        doc = self.draft("transfer", {"to": "carol"})
        accept = {"type": "transfer-accept", "request": doc["id"], "request_hash": object_hash(doc),
                  "by": ["carol", "laptop"]}
        request.check_acceptance(doc, signing.sign(accept, self.signer("carol")), self.policy)
        refused = {"missing": None,
                   "signed by bob": signing.sign({**accept, "by": ["bob", "laptop"]}, self.signer("bob")),
                   "wrong key": signing.sign(accept, self.signer("bob")),
                   "another request": signing.sign({**accept, "request_hash": "0" * 64}, self.signer("carol")),
                   "extra field": signing.sign({**accept, "extra": 1}, self.signer("carol"))}
        for label, bad in refused.items():
            with self.subTest(label), self.assertRaises(SecretStoreError):
                request.check_acceptance(doc, bad, self.policy)


class PreviewTests(Fixture):
    def setUp(self):
        super().setUp()
        # the drafts are made at the fixture's NOW and expire seven days later: read them at NOW, not today
        patcher = mock.patch.object(request, "_now", lambda now=None: (now or NOW).replace(microsecond=0))
        patcher.start()
        self.addCleanup(patcher.stop)

    def rows(self, view):
        return {r["field"]: r for r in view["rows"]}

    def test_share_person_and_template(self):
        view = preview.diff(self.draft("share", {"template": "t-ops"}), self.snap)
        rows = self.rows(view)
        self.assertEqual([r["field"] for r in view["rows"]],
                         ["owner", "co_managers", "people", "templates", "suspended", "readers"])
        self.assertEqual(rows["templates"]["added"], ["t-ops"])
        self.assertFalse(rows["owner"]["changed"])
        self.assertEqual(view["note"], preview.NOTE)
        self.assertEqual([t["name"] for t in view["templates"]], ["Ops", "Shared"])
        self.assertEqual(view["templates"][0]["people"], ["bob"])
        self.assertEqual((view["name"], view["by"], view["stale"], view["error"]), ("Ops API", "bob/laptop", None, None))
        person = preview.diff(self.draft("share", {"person": "carol"}, cid="c-3"), self.snap)
        self.assertEqual(self.rows(person)["readers"]["added"], ["carol"])
        self.assertIsNone(person["note"])

    def test_unshare_flags_the_lost_reader_and_transfer_moves_the_owner(self):
        view = preview.diff(self.draft("unshare", {"template": "t-shared"}), self.snap)
        self.assertEqual(view["lost"], ["carol"])
        self.assertEqual(self.rows(view)["readers"]["removed"], ["carol"])
        moved = self.rows(preview.diff(self.draft("transfer", {"to": "carol"}), self.snap))
        self.assertEqual((moved["owner"]["before"], moved["owner"]["after"]), ("bob", "carol"))
        self.assertEqual(moved["co_managers"]["added"], ["bob"])

    def test_delete_register_and_relay_account(self):
        deleted = preview.diff(self.draft("delete", {}, cid="c-3"), self.snap)
        self.assertEqual(deleted["delete"], {"objects": [{"id": "o-3", "kind": "oauth"}, {"id": "o-3g", "kind": "grant"}],
                                             "indexes": ["index-p-alice", "index-p-bob"], "retire": "c-3", "move": None})
        self.assertEqual(deleted["lost"], ["alice", "bob"])
        doc, _staged = self.register()
        registered = preview.diff(doc, self.snap)
        self.assertEqual(registered["register"], {"name": "Carol API", "kind": "static", "fields": ["token"],
                                                  "owner": "carol", "readers": ["alice", "carol"],
                                                  "suspended_on": []})
        self.assertNotIn(THIRD, repr(registered))
        account = preview.diff(self.draft("account", {"person": "carol", "account": "carol@example.com"}, "r-1",
                                          "relay"), self.snap)
        rows = self.rows(account)
        self.assertEqual(rows["accounts"]["added"], ["carol: carol@example.com"])
        self.assertFalse(rows["callers"]["changed"])
        self.assertEqual(rows["callers"]["after"], ["alice", "bob"])
        self.assertEqual(account["name"], "workspace")

    def test_a_stale_request_shows_why(self):
        doc = self.draft("share", {"person": "carol"})
        gone = Policy(self.team.v2(TEMPLATES, {"o-2": assignment("c-2")}))
        view = preview.diff(doc, self.snapshot(policy=gone, relay=None))
        self.assertIn("policy changed", view["stale"])
        self.assertIn("no credential c-1", view["error"])
        self.assertEqual(view["rows"], [])
        with self.assertRaises(SecretStoreError):
            preview.diff(resign(doc, self.signer("carol")), self.snap)


class StoreRequestTests(Stage2TeamCase):
    """Real stores: alice administers, bob owns Ops API, carol reads nothing yet."""

    def ready(self):
        admin, bob, carol = self.migrated()
        ops = self.cid(admin, "Ops API")
        team_ops.transfer(admin, ops, "bob")
        return admin, bob.open(), carol.open(), ops

    @staticmethod
    def rid(path):
        return path.split("/")[1][:16]

    def approve(self, admin, rid, **kw):
        admin.open()
        snap = request.snapshot(admin, **kw)
        view = preview.diff(request.read_request(admin, rid), snap)
        return request.approve(admin, rid, snap, view["request_hash"]), view

    def test_share_request_is_approved_once(self):
        admin, bob, carol, ops = self.ready()
        rid = self.rid(request.make(bob, "share", {"person": "carol"}, cid=ops))
        with self.assertRaisesRegex(SecretStoreError, "applied at once"):
            request.make(admin, "share", {"person": "carol"}, cid=ops)
        listed = request.list(admin.open())
        self.assertEqual([(r["id"], r["state"], r["by"]) for r in listed], [(rid, "waiting", "bob/laptop")])
        result, view = self.approve(admin, rid)
        self.assertEqual(result, {"id": rid, "state": "applied"})
        self.assertEqual(view["lost"], [])
        self.assertEqual(admin.policy.doc["applied_requests"], [rid])
        self.assertEqual(carol.open().get_fields("Ops API", ["api_key"]), {"api_key": VALUE})
        self.assertEqual(list((admin.clone / "requests").glob(f"{rid}*")), [])
        with self.assertRaisesRegex(SecretStoreError, f"no request {rid}"):
            request.approve(admin, rid, request.snapshot(admin), view["request_hash"])

    def test_a_reused_request_file_is_refused(self):
        admin, bob, _carol, ops = self.ready()
        path = request.make(bob, "share", {"person": "carol"}, cid=ops)
        rid = self.rid(path)
        from secret_store import canonical
        kept = canonical.loads((bob.clone / path).read_bytes())
        self.approve(admin, rid)
        bob.open()
        bob._write(lambda: ({path: kept}, "update"))
        admin.open()
        self.assertEqual([r["state"] for r in request.list(admin)], ["applied"])
        snap = request.snapshot(admin)
        with self.assertRaisesRegex(SecretStoreError, "applied already"):
            request.approve(admin, rid, snap, object_hash(kept))
        self.assertEqual(request.cleanup(admin), [rid])
        self.assertEqual(request.cleanup(admin), [])

    def test_a_commit_landing_after_the_preview_refuses_the_approval(self):
        admin, bob, _carol, ops = self.ready()
        rid = self.rid(request.make(bob, "share", {"person": "carol"}, cid=ops))
        admin.open()
        snap = request.snapshot(admin)
        shown = object_hash(request.read_request(admin, rid))
        team_ops.template_create(admin, "Later")
        with self.assertRaisesRegex(SecretStoreError, "policy changed"):
            request.approve(admin, rid, snap, shown)  # the snapshot holds, the live state does not
        with self.assertRaisesRegex(SecretStoreError, "policy changed"):
            request.approve(admin, rid, request.snapshot(admin), shown)
        self.assertEqual([r["state"] for r in request.list(admin)], ["stale"])

    def test_register_end_to_end_and_its_refusals(self):
        admin, _bob, carol, _ops = self.ready()
        rid = self.rid(request.make(carol, "register", {"name": "Carol API", "kind": "static"},
                                    values={"token": THIRD}))
        with self.assertRaisesRegex(SecretStoreError, "G6"):
            request.make(carol, "register", {"name": "Other", "kind": "oauth"}, values={"token": THIRD})
        result, view = self.approve(admin, rid)
        self.assertEqual(result["state"], "applied")
        self.assertEqual(view["register"]["readers"], ["alice", "carol"])
        self.assertEqual(carol.open().get_fields("Carol API", ["token"]), {"token": THIRD})
        a = admin.open().policy.doc["assignments"][admin._index()["Carol API"]]
        self.assertEqual((a["owner"], a["kind"]), ("carol", "static"))
        # A name carol cannot see is refused at approval; a commit landing first makes a register stale.
        taken = self.rid(request.make(carol, "register", {"name": "Finance API", "kind": "static"},
                                      values={"token": THIRD}))
        admin.open()
        self.assertEqual(request.stale(request.read_request(admin, taken), request.snapshot(admin)),
                         "a credential named Finance API exists")
        late = self.rid(request.make(carol, "register", {"name": "Late API", "kind": "static"},
                                     values={"token": THIRD}))
        team_ops.template_create(admin, "Later")
        with self.assertRaisesRegex(SecretStoreError, "policy changed"):
            self.approve(admin, late)

    def test_a_suspended_person_registers_nothing_at_make_or_approval(self):
        # Review finding 3: refused at make, shown in the preview and refused again at approval.
        admin, _bob, carol, ops = self.ready()
        team_ops.suspend(admin, "carol", [ops])
        carol.open()
        with self.assertRaisesRegex(SecretStoreError, f"carol is suspended on credential {ops}"):
            request.make(carol, "register", {"name": "Carol API", "kind": "static"}, values={"token": THIRD})
        self.assertEqual(request.list(admin.open()), [])
        # A request written without the make-time check (an older client): the approval refuses it.
        with mock.patch.object(request, "authority", lambda doc, snap: None):
            rid = self.rid(request.make(carol, "register", {"name": "Carol API", "kind": "static"},
                                        values={"token": THIRD}))
        admin.open()
        snap = request.snapshot(admin)
        view = preview.diff(request.read_request(admin, rid), snap)
        self.assertEqual(view["register"]["suspended_on"], [ops])
        self.assertIsNone(view["stale"])
        epoch = admin.policy.epoch
        with self.assertRaisesRegex(SecretStoreError, f"carol is suspended on credential {ops}"):
            request.approve(admin, rid, snap, view["request_hash"])
        self.assertEqual(admin.open().policy.epoch, epoch)
        self.assertNotIn("Carol API", admin._index())

    def test_delete_and_a_delete_stale_after_a_value_change(self):
        admin, bob, _carol, ops = self.ready()
        rid = self.rid(request.make(bob, "delete", {}, cid=ops))
        admin.open().put_entry("Ops API", {"api_key": OTHER})  # the object moves; the policy does not
        with self.assertRaisesRegex(SecretStoreError, "changed since the request"):
            self.approve(admin, rid)
        request.decline(admin, rid)
        rid = self.rid(request.make(bob.open(), "delete", {}, cid=ops))
        result, view = self.approve(admin, rid)
        self.assertEqual(result["state"], "applied")
        self.assertEqual(view["delete"]["retire"], ops)
        self.assertIn(ops, admin.policy.doc["retired_cids"])
        self.assertEqual(bob.open().list_entries(), [])

    def test_transfer_needs_acceptance_and_decline(self):
        admin, bob, carol, ops = self.ready()
        rid = self.rid(request.make(bob, "transfer", {"to": "carol"}, cid=ops))
        admin.open()
        self.assertEqual(request.list(admin)[0]["accepted"], False)
        with self.assertRaisesRegex(SecretStoreError, "acceptance"):
            self.approve(admin, rid)
        with self.assertRaisesRegex(SecretStoreError, "only the person a transfer names"):
            request.accept_transfer(bob, rid)
        request.accept_transfer(carol.open(), rid)
        self.assertEqual(request.list(admin.open())[0]["accepted"], True)
        self.assertEqual(self.approve(admin, rid)[0]["state"], "applied")
        a = admin.policy.doc["assignments"][admin._index()["Ops API"]]
        self.assertEqual((a["owner"], a["co_managers"]), ("carol", ["alice", "bob"]))  # alice since ready()
        self.assertEqual(list((admin.clone / "requests").glob(f"{rid}*")), [])
        other = self.rid(request.make(carol.open(), "co-manager", {"person": "bob", "add": False}, cid=ops))
        with self.assertRaisesRegex(SecretStoreError, "only an administrator or the requester"):
            request.decline(bob.open(), other)
        request.decline(carol.open(), other)  # the requester withdraws it
        self.assertEqual(request.list(admin.open()), [])

    def test_a_relay_approval_is_applied_once_although_cleanup_fails(self):
        admin, bob, _carol, _ops = self.ready()
        signer = admin._identity().ed25519
        first = relay_doc(admin.policy, signer, {"workspace": relay_record(cid="r-ws")})
        rid = self.rid(request.make(bob, "account", {"person": "bob", "account": "bob@example.com"}, cid="r-ws",
                                    home="relay", relay_doc=first))
        held = {"doc": first}

        def publish(apply, _message):  # the relay repository: each version built from the one it holds
            held["doc"] = document.next_version(held["doc"], admin.policy, signer, apply)
        admin.open()
        snap = request.snapshot(admin, first)
        shown = object_hash(request.read_request(admin, rid))
        with mock.patch.object(request, "_remove", side_effect=SecretStoreError("GitHub is not reachable")):
            result = request.approve(admin, rid, snap, shown, publish=publish)
        self.assertEqual(result, {"id": rid, "state": "applied-cleanup-pending"})
        published = held["doc"]
        self.assertEqual(published["applied_requests"], [rid])
        self.assertEqual(published["credentials"]["workspace"]["accounts"], {"bob": "bob@example.com"})
        applied = request.relay_applied([published, first])
        later = request.snapshot(admin, published, applied)
        self.assertEqual([r["state"] for r in request.list(admin, later)], ["applied"])
        with self.assertRaisesRegex(SecretStoreError, "applied already"):
            request.approve(admin, rid, later, shown, publish=publish)
        with self.assertRaisesRegex(SecretStoreError, "relay document changed"):
            request.approve(admin, rid, snap, shown, publish=publish)  # the old snapshot: the relay moved on
        self.assertEqual(held["doc"], published)
        self.assertEqual(request.cleanup(admin, applied), [rid])
        self.assertEqual(request.cleanup(admin, applied), [])


if __name__ == "__main__":
    unittest.main()
