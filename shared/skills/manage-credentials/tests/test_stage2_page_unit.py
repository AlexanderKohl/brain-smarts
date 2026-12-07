"""Stage 2 page screens (design credential-admin-stage-2.md, R1 to R5, R7, M2 to M4; packet 2D), with fake
stores, a fake relay client and fake store modules, so it runs in seconds:

- codes: every Stage 2 result and relay refusal registered and named in code.json; gate problems and
  request reasons become codes, their text never reaches the page;
- actions (forms.ACTIONS): fields checked as the store checks them, who may run each, the three
  conditional relay mutations offered and relay-revoke still on the command line only;
- inventory under schema 2: rows with their access and readers through secret_store.access, templates,
  the relay condition, requests with the administrator's preview kept to names, the migration state
  offering only Finish when half published and never an undo; schemas/inventory.json holds;
- server: /api/act through Operations, an administrator's change applied at once and a member's written
  as a request, the exact conditions sent to the relay, Approve bound to the previewed hash, Publish
  bound to the accepted comparison, a member's register request run as a job with the masked window;
- the page's own texts: the delegation note and the no-undo sentence are the store's."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import copy
import json
import re
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(HERE))

import admin_page_fixtures as fx  # noqa: E402
from admin_page import codes, forms, inventory, jobs, server  # noqa: E402
from admin_page import preview  # noqa: E402
from admin_page.codes import Refused  # noqa: E402
from secret_store import migrate_templates  # noqa: E402
from secret_store.errors import SecretStoreError  # noqa: E402

PAGE = SCRIPTS / "admin_page"
EXPLAIN = json.loads((PAGE / "static" / "explain.json").read_text("utf-8"))
INVENTORY = fx.schema("inventory.json")
OTHERS = {"code.json": fx.schema("code.json")}
HOSTILE = fx.HOSTILE
SENTINEL = fx.SENTINEL
ADMIN = {"person": "alice", "computer": "laptop", "administrator": True, "member": True, "groups": ["team"]}
MEMBER = {"person": "bob", "computer": "desk", "administrator": False, "member": True, "groups": ["team"]}
OUTSIDER = {"person": "zed", "computer": "pc", "administrator": False, "member": False, "groups": []}
HASH = "a" * 64


# ---------------------------------------------------------------- fakes

def policy_doc():
    access = {"cid": "c-0000000000000001", "kind": "static", "owner": "bob", "co_managers": ["carol"],
              "people": ["dave"], "templates": ["t-sales"], "suspended": ["erin"]}
    return {"schema": 2, "administrators": ["alice"],
            "people": {p: {"computers": {"laptop": {}}} for p in ("alice", "bob", "carol", "dave", "erin", "fay")},
            "templates": {"t-sales": {"name": "Sales", "people": ["erin", "fay"], "retired": False},
                          "t-old": {"name": "Old", "people": [], "retired": True},
                          "t-adm": {"name": "Admin tools", "people": [], "retired": False}},
            "assignments": {"o-1": access}}


class Policy:
    def __init__(self, doc):
        self.doc, self.epoch, self.repository = doc, 42, "team-repo"

    def refresher(self, oid):
        return None


class Team:
    def __init__(self, folder, person="alice"):
        self.config = {"enabled": True, "person": person, "computer": "laptop", "checkpoint_dir": folder}
        self.checkpoint_path = folder / "checkpoint"
        self.checkpoint_path.write_text("x")
        self.clone = folder
        self.policy = Policy(policy_doc())
        self.team = True

    def open(self):
        return self

    def _index(self, group=None):
        return {"Stripe": "o-1"}

    def get_record(self, entry, group=None):
        return {"api_key": SENTINEL}

    def static_grant_exposures(self):
        return []

    def _package_path(self):
        return self.config["checkpoint_dir"] / "brain-secrets-alice.package"


RELAY_2 = {"schema": 2, "epoch": 9, "computers": {},
           "credentials": {"gw": {"provider": "google-workspace", "per_person": True, "cid": "c-00000000000000aa",
                                  "owner": "alice", "co_managers": [], "people": ["bob"], "templates": ["t-sales"],
                                  "suspended": [], "accounts": {"bob": "bob@example.com"}},
                           "wp": {"provider": "wordpress", "cid": "c-00000000000000bb", "owner": "bob",
                                  "co_managers": [], "people": [], "templates": [], "suspended": []}}}
STATUS_2 = {"relay_epoch": 9, "policy_epoch": 42, "version": "0.7.0",
            "credentials": [{"name": "gw", "state": "serving", "fields": [], "ended": False, "uncertain": False,
                             "cid": "c-00000000000000aa", "incarnation": 7, "revision": 2},
                            {"name": "wp", "state": "pending-test", "fields": ["password"], "ended": False,
                             "uncertain": False, "cid": "c-00000000000000bb", "incarnation": 3, "revision": 1}],
            "grants": [{"credential": "gw", "person": "carol", "account": "c@example.com", "state": "serving",
                        "ended": False, "uncertain": False, "cid": "c-00000000000000aa", "incarnation": 11,
                        "revision": 4},
                       {"credential": "gw", "person": "bob", "account": "bob@example.com", "state": "serving",
                        "ended": False, "uncertain": False, "cid": "c-00000000000000aa", "incarnation": 12,
                        "revision": 1}],
            "switches": [], "message": HOSTILE}


def listed(person="bob"):
    return [
        {"id": "0123456789abcdef", "state": "waiting", "action": "share", "cid": "c-0000000000000001", "home": "team",
         "by": f"{person}/desk", "created_at": "2026-12-05T09:12:00+10:00", "expires_at": "2026-12-12T09:12:00+10:00",
         "payload": {"template": "t-adm"}, "reason": None, "accepted": None},
        {"id": "1123456789abcdef", "state": "stale", "action": "transfer", "cid": "c-0000000000000001",
         "home": "team", "by": "carol/laptop", "created_at": "2026-12-05T09:13:00+10:00",
         "expires_at": "2026-12-12T09:13:00+10:00", "payload": {"to": "dave"},
         "reason": "the policy moved: " + HOSTILE, "accepted": False},
        {"id": "2123456789abcdef", "state": "invalid", "created_at": None},
    ]


def raw_preview(rid):
    return {"id": rid, "request_hash": HASH, "stale": None if rid.startswith("0") else "policy moved " + HOSTILE,
            "error": None, "note": preview.NOTE, "lost": [], "register": None, "delete": None,
            "rows": [{"field": "templates", "before": ["t-sales"], "after": ["t-adm", "t-sales"], "changed": True,
                      "added": ["t-adm"], "removed": []},
                     {"field": "owner", "before": "bob", "after": "bob", "changed": False, "added": [], "removed": []},
                     {"field": "people", "before": [HOSTILE], "after": [], "changed": True, "added": [], "removed": []}],
            "templates": [{"id": "t-adm", "name": "Admin tools", "people": [], "retired": False}]}


class InventoryBase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)
        (self.folder / ".git").mkdir()

    def tearDown(self):
        self.tmp.cleanup()

    def load(self, person="alice", status=STATUS_2, state=None, requests=None):
        team = Team(self.folder, person)
        return inventory.load(
            team, None, self.folder, fx.Client(copy.deepcopy(status)), [], pull=lambda clone: None,
            read=lambda clone: copy.deepcopy(RELAY_2), verify=lambda doc, policy: None,
            pending=lambda store, now: [], writes=lambda store: {}, brain_root=Path("C:/brain"),
            version=lambda: "0.9.0", now=lambda: 1000.0,
            requests=requests or (lambda t, d, c: (listed(), raw_preview)),
            migration=state or (lambda t, d, s: {"state": "served", "actions": [], "policy_epoch": 42,
                                                 "relay_epoch": 9, "message": None}))


# ---------------------------------------------------------------- codes

class Codes(unittest.TestCase):
    def test_stage2_codes_are_registered_and_in_the_schema(self):
        schema = fx.schema("code.json")
        self.assertEqual(set(schema["$defs"]["code"]["enum"]), set(codes.REGISTRY))
        self.assertEqual(set(schema["x-groups"]["stage2"]), set(codes.STAGE2))
        self.assertTrue(codes.STAGE2 <= codes.REGISTRY and codes.RELAY <= codes.REGISTRY)
        for name in ("Stopped", "MovedOn", "HalfPublished"):
            self.assertTrue(hasattr(migrate_templates, name))
            self.assertEqual(codes.of_exception(getattr(migrate_templates, name)(HOSTILE)), name)

    def test_a_register_by_a_suspended_requester_carries_its_code(self):
        # Review finding 3: the preview shows the suspension and Approve is blocked by its code.
        raw = {**raw_preview("0123456789abcdef"), "rows": [], "templates": [], "note": None,
               "register": {"name": "Mailer", "kind": "static", "fields": ["api_key"], "owner": "carol",
                            "readers": ["alice", "carol"], "suspended_on": ["c-0000000000000001"]}}
        shown = inventory._preview(raw)
        self.assertEqual(shown["register"]["suspended_on"], ["c-0000000000000001"])
        self.assertEqual(shown["code"], "requester-suspended")
        raw["register"]["suspended_on"] = []
        self.assertIsNone(inventory._preview(raw)["code"])

    def test_every_new_code_has_its_text(self):
        for code in sorted(codes.STAGE2 | codes.RELAY):
            self.assertIn(code, EXPLAIN["codes"], code)

    def test_gate_problems_become_codes(self):
        cases = {"the team already shares through templates: there is nothing to migrate": "migration-nothing",
                 "only an administrator migrates the team": "migration-not-admin",
                 "this computer runs credential skill 0.8.0; update it to 0.9.0 first": "migration-skill-old",
                 "the relay could not be reached, so its version is unknown": "migration-relay-unknown",
                 "the relay is 0.5.3 or older (it names no version); it needs 0.7.0": "migration-relay-old",
                 "the relay runs 0.6.0; it needs 0.7.0, which refuses calls": "migration-relay-old",
                 "the relay refuses every call (policy-invalid); repair that first": "migration-relay-invalid",
                 HOSTILE: "migration-gate", None: "migration-gate"}
        for text, code in cases.items():
            self.assertEqual(codes.of_gate(text), code, text)
        self.assertEqual(codes.of_request_state(None), None)
        self.assertEqual(codes.of_request_state("applied already"), "request-applied")
        self.assertEqual(codes.of_request_state("expired: make a new request"), "request-expired")
        self.assertEqual(codes.of_request_state(HOSTILE), "request-stale")


# ---------------------------------------------------------------- actions

class Actions(unittest.TestCase):
    def test_unknown_action(self):
        for bad in ("relay-revoke", "relay-move", "migration-undo", "undo", None, 3):
            with self.assertRaises(Refused) as caught:
                forms.action(bad)
            self.assertEqual(caught.exception.code, "unknown-action")
        self.assertFalse(any("undo" in a for a in forms.ACTIONS))

    def test_who_may_run_each(self):
        self.assertEqual(forms.action("template-create").check({"name": "Sales team"}, ADMIN), {"name": "Sales team"})
        for action, fields in (("template-create", {"name": "Sales"}), ("remove-access", {"home": "team", "cid": "c-1",
                               "person": "bob"}), ("request-approve", {"request": "0" * 16, "hash": HASH}),
                               ("migration-publish", {"policy_hash": HASH, "accepted": 0}),
                               ("relay-revoke-grant", {"credential": "gw", "cid": "c-1", "incarnation": 1,
                                                       "revision": 1, "person": "bob"})):
            with self.assertRaises(Refused) as caught:
                forms.action(action).check(fields, MEMBER)
            self.assertEqual(caught.exception.code, "not-allowed", action)
        share = {"home": "team", "cid": "c-1", "person": "dave"}
        self.assertEqual(forms.action("share").check(share, MEMBER), share)
        with self.assertRaises(Refused):
            forms.action("share").check(share, OUTSIDER)
        self.assertEqual(forms.action("relay-serve").check({"credential": "wp", "cid": "c-1", "incarnation": 3,
                                                            "revision": 1}, MEMBER)["incarnation"], 3)

    def test_fields_are_checked(self):
        share = forms.action("share")
        bad = [{"home": "team", "cid": "c-1"},                                   # neither person nor template
               {"home": "team", "cid": "c-1", "person": "a", "template": "t"},   # both
               {"home": "vault", "cid": "c-1", "person": "a"},
               {"home": "team", "cid": "-c", "person": "a"},
               {"home": "team", "cid": "c-1", "person": "a", "extra": "x"}]
        for fields in bad:
            with self.assertRaises(Refused) as caught:
                share.check(fields, ADMIN)
            self.assertEqual(caught.exception.code, "bad-field", fields)
        serve = forms.action("relay-serve")
        for value in (0, -1, True, "3", 10 ** 18, 1.5):
            with self.assertRaises(Refused):
                serve.check({"credential": "wp", "cid": "c-1", "incarnation": value, "revision": 1}, ADMIN)
        delete = forms.action("relay-delete")
        ok = {"credential": "gw", "cid": "c-1", "incarnation": 7, "revision": 2, "grants": ["bob:12:1", "carol:11:4"]}
        self.assertEqual(delete.check(ok, ADMIN)["grants"], ["bob:12:1", "carol:11:4"])
        self.assertEqual(delete.check({**ok, "grants": []}, ADMIN)["grants"], [])
        for grant in ("bob:0:1", "bob:1", "bob:x:1", "-b:1:1"):
            with self.assertRaises(Refused):
                delete.check({**ok, "grants": [grant]}, ADMIN)
        self.assertEqual(forms.action("migration-publish").check({"policy_hash": HASH, "accepted": 0}, ADMIN)["accepted"], 0)
        with self.assertRaises(Refused):
            forms.action("request-approve").check({"request": "0" * 16, "hash": "x"}, ADMIN)
        self.assertEqual(forms.action("template-people").check({"template": "t-1", "people": []}, ADMIN)["people"], [])
        with self.assertRaises(Refused):
            forms.action("template-rename").check({"template": "t-1", "name": "   "}, ADMIN)

    def test_relay_mutations_on_the_page_and_relay_revoke_not(self):
        for action in ("relay-serve", "relay-delete", "relay-revoke-grant"):
            self.assertIn(action, forms.ACTIONS)
            self.assertNotIn(action, forms.NOT_OFFERED)
        self.assertEqual(sorted(forms.NOT_OFFERED), ["relay-move", "relay-revoke"])
        self.assertEqual(forms.NOT_OFFERED["relay-revoke"]["comes_with"], "Stage 3")
        commands = {f.command for f in forms.REGISTRY.values()}
        self.assertFalse(commands & {"relay-serve", "relay-delete", "relay-revoke", "relay-revoke-grant", "team-groups"})

    def test_describe_holds_names_only(self):
        for a in forms.ACTIONS.values():
            described = json.loads(json.dumps(a.describe()))
            self.assertEqual(described["id"], a.id)
            for f in a.fields:
                self.assertIsNone(re.search(r"value|secret|password|token", f.name), (a.id, f.name))


# ---------------------------------------------------------------- inventory

class Inventory(InventoryBase):
    def test_matches_schema_and_holds_no_value(self):
        for person in ("alice", "bob"):
            data = self.load(person)
            self.assertEqual(fx.validate(data, INVENTORY, INVENTORY, OTHERS), [], person)
            text = json.dumps(data)
            self.assertNotIn(SENTINEL, text)
            self.assertNotIn("HOSTILE", text)
            self.assertNotIn("policy moved", text)

    def test_team_row_access_and_readers(self):
        data = self.load("bob")
        row = next(c for c in data["credentials"] if c["home"] == "team")
        self.assertEqual(row["name"], "Stripe")
        self.assertEqual(row["fields"], ["api_key"])
        # owner, co-manager, direct person, template people, the administrator; erin is suspended
        self.assertEqual(row["users"], {"people": ["alice", "bob", "carol", "dave", "fay"], "groups": []})
        self.assertEqual(row["access"], {"cid": "c-0000000000000001", "owner": "bob", "co_managers": ["carol"],
                                         "people": ["dave"], "templates": ["t-sales"], "suspended": ["erin"],
                                         "manages": True})
        self.assertFalse(next(c for c in self.load("dave")["credentials"] if c["home"] == "team")["access"]["manages"])
        self.assertEqual(data["identity"]["groups"], ["team"])
        self.assertEqual(data["schema"], 2)
        self.assertEqual(data["groups"], [])

    def test_templates_live_by_name_then_retired(self):
        data = self.load()
        self.assertEqual([(t["name"], t["retired"]) for t in data["templates"]],
                         [("Admin tools", False), ("Sales", False), ("Old", True)])
        sales = next(t for t in data["templates"] if t["id"] == "t-sales")
        self.assertEqual(sales["people"], ["erin", "fay"])
        self.assertIn("gw", sales["credentials"])
        people = {p["login"]: p for p in data["people"]}
        self.assertEqual(people["fay"]["templates"], ["t-sales"])

    def test_relay_condition_and_access(self):
        data = self.load("bob")
        gw = next(c for c in data["credentials"] if c["name"] == "gw")
        self.assertEqual(gw["relay"]["condition"], {
            "cid": "c-00000000000000aa", "incarnation": 7, "revision": 2,
            "grants": [{"person": "bob", "incarnation": 12, "revision": 1, "state": "serving"},
                       {"person": "carol", "incarnation": 11, "revision": 4, "state": "serving"}]})
        self.assertEqual(gw["users"]["people"], ["alice", "bob", "erin", "fay"])
        self.assertFalse(gw["access"]["manages"])
        wp = next(c for c in data["credentials"] if c["name"] == "wp")
        self.assertTrue(wp["access"]["manages"])
        self.assertEqual(wp["relay"]["condition"]["grants"], [])

    def test_no_condition_when_a_grant_cannot_be_named(self):
        status = copy.deepcopy(STATUS_2)
        status["grants"][0]["person"] = "not a login"
        gw = next(c for c in self.load(status=status)["credentials"] if c["name"] == "gw")
        self.assertNotIn("condition", gw["relay"])  # the complete grant set cannot be shown (G4)
        status = copy.deepcopy(STATUS_2)
        del status["credentials"][1]["incarnation"]
        wp = next(c for c in self.load(status=status)["credentials"] if c["name"] == "wp")
        self.assertNotIn("condition", wp["relay"])

    def test_requests_for_an_administrator(self):
        found = self.load()["requests"]
        self.assertEqual([r["id"] for r in found], ["0123456789abcdef", "1123456789abcdef", "2123456789abcdef"])
        first, second, third = found
        self.assertEqual(first["subject"], {"template": "t-adm"})
        self.assertEqual(first["preview"]["request_hash"], HASH)
        self.assertTrue(first["preview"]["note"])
        self.assertIsNone(first["preview"]["code"])
        self.assertEqual(first["preview"]["rows"][0]["added"], ["t-adm"])
        self.assertEqual(first["preview"]["rows"][2]["before"], [])  # a hostile item is left out
        self.assertEqual(second["code"], "request-stale")
        self.assertEqual(second["preview"]["code"], "request-stale")
        self.assertEqual((third["state"], third["code"], third["preview"]), ("invalid", "request-invalid", None))

    def test_requests_for_a_member(self):
        mine = self.load("bob")["requests"]
        self.assertEqual([(r["id"], r["mine"], r["for_me"], r["preview"]) for r in mine],
                         [("0123456789abcdef", True, False, None)])
        dave = self.load("dave")["requests"]
        self.assertEqual([(r["id"], r["for_me"]) for r in dave], [("1123456789abcdef", True)])

    def test_a_failing_request_source_shows_none(self):
        def broken(t, d, c):
            raise SecretStoreError(HOSTILE)
        data = self.load(requests=broken)
        self.assertEqual(data["requests"], [])
        self.assertNotIn("HOSTILE", json.dumps(data))

    def test_half_published_offers_only_finish(self):
        def state(team, doc, status):
            return {"state": "migration-incomplete", "actions": ["finish", "undo"], "policy_epoch": 42,
                    "relay_epoch": 8, "message": HOSTILE}
        m = self.load(state=state)["migration"]
        self.assertEqual((m["state"], m["actions"]), ("migration-incomplete", ["finish"]))
        self.assertEqual(m["required"], migrate_templates.required())
        self.assertNotIn("HOSTILE", json.dumps(m))

    def test_schema_1_is_unchanged(self):
        base = fx.Base("setUp")
        base.setUp()
        try:
            data = base.load()
            self.assertEqual(data["schema"], 1)
            self.assertEqual((data["templates"], data["requests"]), ([], []))
            self.assertEqual(data["migration"]["state"], "groups")
            self.assertEqual(data["migration"]["actions"], ["gate", "compare", "publish"])
            self.assertTrue(all("access" not in c for c in data["credentials"]))
            self.assertEqual(fx.validate(data, INVENTORY, INVENTORY, OTHERS), [])
        finally:
            base.tearDown()


# ---------------------------------------------------------------- server: /api/act and Operations

class FakeTeamOps:
    def __init__(self):
        self.calls = []

    def __getattr__(self, name):
        def call(*args, **kwargs):
            self.calls.append((name, args[1:], kwargs))
        return call


class FakeRequest:
    def __init__(self):
        self.calls, self.doc = [], {"id": "0123456789abcdef"}

    def make(self, store, action, payload, **kwargs):
        self.calls.append(("make", action, payload, kwargs))
        return "requests/0123456789abcdef.request.json"

    def read_request(self, store, rid):
        return self.doc

    def snapshot(self, store, doc, applied):
        self.calls.append(("snapshot", doc, applied))
        return "SNAP"

    def approve(self, store, rid, snap, shown, publish=None):
        self.calls.append(("approve", rid, snap, shown))
        return {"id": rid, "state": "applied-cleanup-pending"}

    def decline(self, store, rid):
        self.calls.append(("decline", rid))

    def accept_transfer(self, store, rid):
        self.calls.append(("accept", rid))

    def cleanup(self, store, applied):
        self.calls.append(("cleanup", applied))

    def relay_applied(self, versions):
        return set()

    def relay_history(self, clone):
        return []


class FakeComparison:
    def __init__(self, differences):
        self.differences = differences

    def to_dict(self):
        return {"policy_epoch": 41, "policy_hash": HASH, "relay_epoch": 7, "relay_hash": "b" * 64,
                "templates": {"t-sales": {"name": "Sales", "people": ["erin"], "retired": False}},
                "differences": copy.deepcopy(self.differences)}


class FakeMigrate:
    def __init__(self, differences=()):
        self.calls, self.differences = [], list(differences)
        self.problems = ["the relay runs 0.6.0; it needs 0.7.0 " + HOSTILE]

    def gate(self, team, status):
        self.calls.append(("gate", status))
        return list(self.problems)

    def compare(self, team, doc):
        self.calls.append(("compare", doc))
        return FakeComparison(self.differences)

    def publish(self, team, doc, accepted, clone=None, check=None):
        self.calls.append(("publish", accepted))

    def finish(self, team, clone, check):
        self.calls.append(("finish", clone))
        return "abc123"


class FakeDocument:
    class Unchanged(Exception):
        pass

    def __init__(self, relay_doc):
        self.relay_doc, self.changes = relay_doc, []

    def pull(self, clone):
        pass

    def read(self, clone):
        return copy.deepcopy(self.relay_doc)

    def verify(self, doc, policy):
        pass

    def change(self, clone, policy, signer, apply, message, check=None):
        doc = copy.deepcopy(self.relay_doc)
        try:
            apply(doc)
        except self.Unchanged:
            return None
        self.relay_doc = doc
        self.changes.append(message)
        return "commit"


class RecordingClient:
    def __init__(self):
        self.calls = []

    def admin(self, action, args=None, **_kw):
        self.calls.append((action, copy.deepcopy(args)))
        if action == "status":
            return {"version": "0.6.0"}
        return {}


def operations(differences=()):
    ops = server.Operations.__new__(server.Operations)
    ops.team_ops, ops.request, ops.migrate = FakeTeamOps(), FakeRequest(), FakeMigrate(differences)
    ops.document = FakeDocument(copy.deepcopy(RELAY_2))
    client = RecordingClient()
    ops._relay = (Path("relay-clone"), client)

    class T:
        policy = Policy(policy_doc())

        def open(self):
            return self

        def _identity(self):
            class I:
                ed25519 = "signer"
            return I()
    ops._team = T()
    return ops, client


class Operation(unittest.TestCase):
    def test_an_administrators_share_is_applied_and_a_members_is_requested(self):
        ops, _ = operations()
        self.assertEqual(ops.run("share", {"home": "team", "cid": "c-1", "template": "t-adm"}, ADMIN), {"result": "changed"})
        self.assertEqual(ops.team_ops.calls, [("share", ("c-1",), {"on": True, "template": "t-adm"})])
        self.assertEqual(ops.run("unshare", {"home": "team", "cid": "c-1", "person": "dave"}, MEMBER), {"result": "requested"})
        self.assertEqual(ops.request.calls[-1], ("make", "unshare", {"person": "dave"},
                                                 {"cid": "c-1", "home": "team", "relay_doc": None}))
        ops.run("co-manager-add", {"home": "relay", "cid": "c-00000000000000aa", "credential": "gw", "person": "carol"}, MEMBER)
        made = ops.request.calls[-1]
        self.assertEqual(made[1:3], ("co-manager", {"person": "carol", "add": True}))
        self.assertEqual(made[3]["home"], "relay")
        self.assertEqual(made[3]["relay_doc"]["epoch"], 9)
        ops.run("transfer", {"home": "team", "cid": "c-1", "to": "dave"}, MEMBER)
        self.assertEqual(ops.request.calls[-1][1:3], ("transfer", {"to": "dave"}))
        ops.run("delete-request", {"cid": "c-1"}, MEMBER)
        self.assertEqual(ops.request.calls[-1][1:3], ("delete", {}))
        ops.run("account", {"cid": "c-00000000000000aa", "credential": "gw", "person": "bob", "remove": True}, MEMBER)
        self.assertEqual(ops.request.calls[-1][1:3], ("account", {"person": "bob", "remove": True}))
        for action, fields in (("account", {"cid": "c-1", "credential": "gw", "person": "bob", "remove": True}),
                               ("delete-request", {"cid": "c-1"})):
            with self.assertRaises(Refused):
                ops.run(action, fields, ADMIN)

    def test_an_administrators_relay_change_is_bound_to_the_cid(self):
        ops, _ = operations()
        base = {"home": "relay", "cid": "c-00000000000000aa", "credential": "gw"}
        self.assertEqual(ops.run("share", {**base, "template": "t-adm"}, ADMIN), {"result": "changed"})
        self.assertEqual(ops.document.relay_doc["credentials"]["gw"]["templates"], ["t-adm", "t-sales"])
        self.assertEqual(ops.run("share", {**base, "template": "t-adm"}, ADMIN), {"result": "unchanged"})
        ops.run("transfer", {**base, "to": "bob"}, ADMIN)
        gw = ops.document.relay_doc["credentials"]["gw"]
        self.assertEqual((gw["owner"], gw["co_managers"]), ("bob", ["alice"]))
        ops.run("remove-access", {**base, "person": "carol"}, ADMIN)
        self.assertEqual(ops.document.relay_doc["credentials"]["gw"]["suspended"], ["carol"])
        with self.assertRaises(Refused) as caught:
            ops.run("remove-access", {**base, "person": "alice"}, ADMIN)  # an administrator
        self.assertEqual(caught.exception.code, "not-allowed")
        with self.assertRaises(Refused) as caught:
            ops.run("share", {**base, "cid": "c-00000000000000ff", "person": "dave"}, ADMIN)
        self.assertEqual(caught.exception.code, "request-gone")

    def test_team_administration(self):
        ops, _ = operations()
        ops.run("template-create", {"name": "Sales", "people": ["erin"]}, ADMIN)
        ops.run("template-people", {"template": "t-sales"}, ADMIN)
        ops.run("suspend", {"home": "team", "person": "bob"}, ADMIN)
        ops.run("unsuspend", {"home": "team", "person": "bob", "cid": "c-1"}, ADMIN)
        ops.run("remove-access", {"home": "team", "cid": "c-1", "person": "bob"}, ADMIN)
        self.assertEqual(ops.team_ops.calls, [
            ("template_create", ("Sales", ["erin"]), {}), ("template_people", ("t-sales", []), {}),
            ("suspend", ("bob", None), {"on": True}), ("suspend", ("bob", ["c-1"]), {"on": False}),
            ("revoke", ("bob", "c-1"), {})])

    def test_the_conditions_sent_to_the_relay(self):
        ops, client = operations()
        cond = {"credential": "gw", "cid": "c-00000000000000aa", "incarnation": 7, "revision": 2}
        ops.run("relay-serve", cond, MEMBER)
        ops.run("relay-delete", {**cond, "grants": ["bob:12:1", "carol:11:4"]}, ADMIN)
        ops.run("relay-delete", {**cond}, ADMIN)
        ops.run("relay-revoke-grant", {**cond, "person": "carol"}, ADMIN)
        condition = {"cid": "c-00000000000000aa", "incarnation": 7, "revision": 2}
        self.assertEqual(client.calls, [
            ("advance", {"credential": "gw", "to": "serving", "condition": condition}),
            ("delete", {"credential": "gw", "condition": condition,
                        "grants": [{"person": "bob", "incarnation": 12, "revision": 1},
                                   {"person": "carol", "incarnation": 11, "revision": 4}]}),
            ("delete", {"credential": "gw", "condition": condition, "grants": []}),
            ("revoke-grant", {"credential": "gw", "person": "carol", "condition": {**condition, "person": "carol"}})])

    def test_approve_is_bound_to_the_previewed_hash(self):
        from secret_store.policy import object_hash
        ops, _ = operations()
        shown = object_hash(ops.request.doc)
        with self.assertRaises(Refused) as caught:
            ops.run("request-approve", {"request": "0123456789abcdef", "hash": HASH}, ADMIN)
        self.assertEqual(caught.exception.code, "preview-changed")
        self.assertFalse([c for c in ops.request.calls if c[0] == "approve"])
        result = ops.run("request-approve", {"request": "0123456789abcdef", "hash": shown}, ADMIN)
        self.assertEqual(result, {"result": "applied-cleanup-pending"})
        self.assertEqual(ops.request.calls[-1], ("approve", "0123456789abcdef", "SNAP", shown))
        ops.run("request-decline", {"request": "0123456789abcdef"}, ADMIN)
        ops.run("transfer-accept", {"request": "0123456789abcdef"}, MEMBER)
        ops.run("request-cleanup", {}, MEMBER)
        self.assertEqual([c[0] for c in ops.request.calls[-3:]], ["decline", "accept", "cleanup"])

    def test_gate_compare_publish_finish(self):
        diffs = [{"what": "call", "credential": "meta", "who": "bob", "before": True, "after": False, "lost": True},
                 {"what": "account", "credential": "gw", "who": "carol", "before": "c@example.com", "after": None,
                  "lost": True}]
        ops, client = operations(diffs)
        gate = ops.run("migration-gate", {}, ADMIN)
        self.assertEqual(gate, {"result": "checked", "problems": ["migration-relay-old"]})
        with self.assertRaises(Refused) as caught:
            ops.run("migration-publish", {"policy_hash": HASH, "accepted": 2}, ADMIN)
        self.assertEqual(caught.exception.code, "not-compared")
        # Review finding 2 (M3): Compare runs the gate itself, whatever the browser remembers.
        with self.assertRaises(Refused) as caught:
            ops.run("migration-compare", {}, ADMIN)
        self.assertEqual(caught.exception.code, "migration-relay-old")
        self.assertFalse([c for c in ops.migrate.calls if c[0] == "compare"])
        self.assertIsNone(ops.comparison)
        ops.migrate.problems = []
        compared = ops.run("migration-compare", {}, ADMIN)
        self.assertEqual(compared["comparison"]["differences"], diffs)
        self.assertEqual(compared["comparison"]["templates"], [{"id": "t-sales", "name": "Sales", "people": ["erin"]}])
        with self.assertRaises(Refused) as caught:
            ops.run("migration-publish", {"policy_hash": HASH, "accepted": 1}, ADMIN)
        self.assertEqual(caught.exception.code, "not-accepted")
        with self.assertRaises(Refused):
            ops.run("migration-publish", {"policy_hash": "c" * 64, "accepted": 2}, ADMIN)
        self.assertEqual(ops.run("migration-publish", {"policy_hash": HASH, "accepted": 2}, ADMIN), {"result": "changed"})
        self.assertEqual(ops.migrate.calls[-1][0], "publish")
        self.assertIsInstance(ops.migrate.calls[-1][1], FakeComparison)
        with self.assertRaises(Refused):  # a comparison is published once
            ops.run("migration-publish", {"policy_hash": HASH, "accepted": 2}, ADMIN)
        self.assertEqual(ops.run("migration-finish", {}, ADMIN), {"result": "changed"})

    def test_publish_runs_the_gate_again_and_refuses_when_it_fails(self):
        # Review finding 2: a comparison made after a passing gate is not enough once the gate fails.
        diffs = [{"what": "call", "credential": "meta", "who": "bob", "before": True, "after": False, "lost": True}]
        ops, _client = operations(diffs)
        ops.migrate.problems = []
        ops.run("migration-compare", {}, ADMIN)
        ops.migrate.problems = ["the relay runs 0.6.0; it needs 0.7.0"]
        with self.assertRaises(Refused) as caught:
            ops.run("migration-publish", {"policy_hash": HASH, "accepted": 1}, ADMIN)
        self.assertEqual(caught.exception.code, "migration-relay-old")
        self.assertEqual([c[0] for c in ops.migrate.calls], ["gate", "compare", "gate"])
        self.assertIsNone(ops.comparison)  # compare again after the gate passes
        ops.migrate.problems = []
        with self.assertRaises(Refused) as caught:
            ops.run("migration-publish", {"policy_hash": HASH, "accepted": 1}, ADMIN)
        self.assertEqual(caught.exception.code, "not-compared")
        ops.run("migration-compare", {}, ADMIN)
        self.assertEqual(ops.run("migration-publish", {"policy_hash": HASH, "accepted": 1}, ADMIN), {"result": "changed"})
        self.assertEqual([c[0] for c in ops.migrate.calls][-3:], ["compare", "gate", "publish"])

    def test_a_difference_the_page_cannot_show_is_refused(self):
        ops, _ = operations([{"what": "read", "credential": HOSTILE, "who": "bob", "before": True, "after": False}])
        ops.migrate.problems = []
        with self.assertRaises(Refused) as caught:
            ops.run("migration-compare", {}, ADMIN)
        self.assertEqual(caught.exception.code, "unregistered")
        self.assertIsNone(ops.comparison)


class AppAct(unittest.TestCase):
    def setUp(self):
        class Sources(fx.StubSources):
            def __init__(self, ops, identity):
                super().__init__(identity=identity)
                self.ops = ops

            def operations(self):
                return self.ops
        self.ops, self.client = operations()
        self.host = fx.FakeHost()
        self.runner = jobs.Runner(main=server.page_main(lambda argv, **hooks: 0), host=self.host, poll=0.01)
        self.Sources = Sources

    def app(self, identity):
        return server.App(self.Sources(self.ops, identity), self.runner, "C:/brain", None)

    def test_results_and_refusals_are_codes(self):
        app = self.app(ADMIN)
        self.assertEqual(app.act({"action": "template-retire", "fields": {"template": "t-old"}}), {"result": "changed"})

        def boom(*args, **kwargs):
            raise SecretStoreError(HOSTILE)
        self.ops.team_ops.template_retire = boom
        out = app.act({"action": "template-retire", "fields": {"template": "t-old"}})
        self.assertEqual(out, {"result": "refused", "code": "SecretStoreError"})
        for body, code in (({"action": "nope"}, "unknown-action"), ({"action": "share", "x": 1}, "bad-request"),
                           ({"action": "share", "fields": {"home": "team"}}, "bad-field"), ([], "bad-request")):
            with self.assertRaises(Refused) as caught:
                app.act(body)
            self.assertEqual(caught.exception.code, code)
        self.assertIn("relay-serve", app.state()["actions"])

    def test_a_member_cannot_run_an_administrators_action(self):
        with self.assertRaises(Refused) as caught:
            self.app(MEMBER).act({"action": "template-create", "fields": {"name": "X"}})
        self.assertEqual(caught.exception.code, "not-allowed")

    def test_a_members_register_request_runs_as_a_job_with_the_masked_window(self):
        made = []

        original = server.register_main

        def register(argv, ask):
            return original(argv, ask, store_factory=lambda: self.ops._team,
                            make=lambda *a, **k: made.append((a[1:], k)) or "requests/x.request.json")
        self.runner._main = server.page_main(None)
        server.register_main = register
        try:
            app = self.app(MEMBER)
            out = app.act({"action": "register-request", "fields": {"name": "Mailer", "fields": ["api_key"]}})
            self.assertEqual(out["result"], "started")
            self.assertEqual(out["job"]["fields"], {"name": "Mailer", "fields": ["api_key"]})
            fx.wait_for(lambda: self.host.requests)
            self.host.requests[-1].resolve(({"api_key": SENTINEL}, {}))
            done = self.runner.join(out["job"]["id"], 10)
        finally:
            server.register_main = original
        self.assertEqual(done["state"], "done")
        self.assertEqual(made, [(("register", {"name": "Mailer", "kind": "static"}), {"values": {"api_key": SENTINEL}})])
        self.assertNotIn(SENTINEL, json.dumps(done))
        with self.assertRaises(Refused) as caught:
            self.app(ADMIN).act({"action": "register-request", "fields": {"name": "Mailer", "fields": ["api_key"]}})
        self.assertEqual(caught.exception.code, "not-allowed")

    def test_register_main_cancel(self):
        self.assertEqual(server.register_main(["page-register", "Mailer", "api_key"], lambda *a: None,
                                              store_factory=lambda: None, make=lambda *a, **k: 1 / 0), 1)

    def test_the_listener_serves_act(self):
        live = fx.LiveServer(sources=self.Sources(self.ops, ADMIN))
        try:
            live.open()
            status, data = live.api("POST", "/api/act", {"action": "relay-serve", "fields": {
                "credential": "wp", "cid": "c-00000000000000bb", "incarnation": 3, "revision": 1}})[:2]
            self.assertEqual((status, data), (200, {"result": "changed"}))
            self.assertEqual(self.client.calls[-1][1]["condition"], {"cid": "c-00000000000000bb", "incarnation": 3,
                                                                     "revision": 1})
            status, data = live.api("POST", "/api/act", {"action": "relay-revoke", "fields": {}})[:2]
            self.assertEqual((status, data), (400, {"code": "unknown-action"}))
            status = live.api("POST", "/api/act", {"action": "relay-serve"}, Origin="http://evil")[0]
            self.assertEqual(status, 403)
        finally:
            live.close()


# ---------------------------------------------------------------- the page's own texts

class PageTexts(unittest.TestCase):
    def test_the_texts_are_the_stores(self):
        self.assertEqual(EXPLAIN["stage2"]["no_undo"], migrate_templates.NO_UNDO)
        self.assertEqual(EXPLAIN["stage2"]["delegation"], preview.NOTE)
        self.assertEqual(EXPLAIN["stage2"]["announcement"].format(when="W", skill="S"),
                         migrate_templates.announcement("W", {"skill": "S", "relay": "R"}))

    def test_the_screens_exist_and_offer_no_undo(self):
        html = (PAGE / "page.html").read_text("utf-8")
        script = "".join((PAGE / "static" / name).read_text("utf-8") for name in ("page.js", "screens.js"))
        for screen in ("templates", "requests"):
            self.assertIn(f'data-screen="{screen}"', html)
            self.assertIn(f'id="screen-{screen}"', html)
        for screen in ("groups", "migration"):  # 1.3.4: the two screens are gone for good
            self.assertNotIn(f'data-screen="{screen}"', html)
            self.assertNotIn(f'id="screen-{screen}"', html)
        self.assertNotIn("innerHTML", script)
        self.assertIsNone(re.search(r"[Uu]ndo\"", script))
        for action in re.findall(r'act(?:Button)?\("([a-z-]+)"', script):
            self.assertIn(action, forms.ACTIONS, action)
        for text in (html, script, json.dumps(EXPLAIN)):
            self.assertNotIn("\u2014", text)
            self.assertIsNone(re.search(r"\bstaff\b", text, re.I))


if __name__ == "__main__":
    unittest.main()
