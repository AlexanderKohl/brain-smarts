"""Stage 3 page (design credential-admin-stage-3.md V, V1, H, P, F; packet 3D), with fake stores, a fake
relay and fake move and handover modules, so it runs in seconds:

- codes: the Stage 3 results and the relay 0.8.0 refusals registered, in code.json and with their text;
  a move's and a handover's stage pass only from their closed lists;
- actions: move-start, move-resume, move-drop, handover-start, handover-resume, handover-recover, their
  fields checked and who may run each; relay-move stays an unknown action;
- health: a relay row's last_refresh from relay 0.8.0 status, unknown otherwise;
- the Move screen's state: open moves and handovers of this computer (real operations file and handover
  records), open relay operations, the gate of every relay step; names only, inventory.json holds;
- Moves: each step through move.py and handover.py, the message to the terminal and "progressed" with
  the stage to the page; a provider that keeps its refresh token refused before anything is fenced;
  migration-incomplete and an older relay refuse; a move off the relay is a job with the masked window;
- the page: the Move screen, its next-step buttons only of registered actions, the refusal text of V and
  the trade-off text of P are the code's and the design's own."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import io
import contextlib
import json
import re
import sys
import tempfile
import types
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(HERE))

from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey  # noqa: E402

import admin_page_fixtures as fx  # noqa: E402
from admin_page import codes, forms, health, inventory, jobs, operations, server  # noqa: E402
from admin_page.codes import Refused  # noqa: E402
from secret_store import handover_record, move  # noqa: E402
from secret_store.errors import SecretStoreError  # noqa: E402
from team_relay import payload  # noqa: E402

PAGE = SCRIPTS / "admin_page"
EXPLAIN = json.loads((PAGE / "static" / "explain.json").read_text("utf-8"))
INVENTORY = fx.schema("inventory.json")
OTHERS = {"code.json": fx.schema("code.json")}
HOSTILE, SENTINEL = fx.HOSTILE, fx.SENTINEL
ADMIN = {"person": "alice", "computer": "laptop", "administrator": True, "member": True, "groups": ["team"]}
MEMBER = {"person": "bob", "computer": "desk", "administrator": False, "member": True, "groups": ["team"]}
OP = "0123456789abcdef"
STAGE3 = {"$ref": "#/$defs/stage3"}


def status(version="0.8.0", **extra):
    return {"version": version, "credentials": [], "grants": [], "operations": [], **extra}


# ---------------------------------------------------------------- codes and actions

class Codes(unittest.TestCase):
    def test_registered_in_the_schema_with_their_text(self):
        schema = fx.schema("code.json")
        self.assertEqual(set(schema["$defs"]["code"]["enum"]), set(codes.REGISTRY))
        self.assertEqual(set(schema["x-groups"]["stage3"]), set(codes.STAGE3))
        self.assertEqual(set(schema["x-groups"]["relay"]), set(codes.RELAY))
        for code in ("credential-held", "handover-operation-required", "not-rotated", "not-rotating", "operation-conflict"):
            self.assertIn(code, codes.RELAY)
        for code in sorted(codes.STAGE3 | codes.RELAY):
            self.assertIn(code, EXPLAIN["codes"], code)

    def test_stages_pass_only_from_their_lists(self):
        self.assertEqual(tuple(s for s in codes.MOVE_STAGES if s in move.STAGES), move.STAGES)
        self.assertEqual(set(codes.MOVE_STAGES), set(move.STAGES) | set(move.LEGACY_STAGES) | set(move.ENDS))
        self.assertEqual(set(codes.HANDOVER_STATES), set(handover_record.STATES) | {"finished"})
        self.assertEqual(codes.stage("retire-on-GitHub", "move"), "retire-on-GitHub")
        self.assertEqual(codes.stage("fenced", "handover"), "fenced")
        for value, kind in (("fenced", "move"), ("copied", "handover"), (HOSTILE, "move"), (None, "handover"),
                            ("copied", None)):
            self.assertEqual(codes.stage(value, kind), "unregistered")

    def test_every_stage_has_its_text(self):
        self.assertEqual(set(EXPLAIN["stage3"]["move_stages"]), set(codes.MOVE_STAGES))
        self.assertEqual(set(EXPLAIN["stage3"]["handover_states"]), set(codes.HANDOVER_STATES))


class Actions(unittest.TestCase):
    def test_who_and_fields(self):
        self.assertEqual(forms.STAGE3_ACTIONS, ("move-start", "move-resume", "move-drop", "handover-start",
                                                "handover-resume", "handover-recover"))
        for action in forms.STAGE3_ACTIONS:
            self.assertIn(action, forms.ACTIONS)
        start = {"kind": "to-relay", "name": "Mailer", "source": "personal", "credential": "mailer", "private": True}
        self.assertEqual(forms.action("move-start").check(start, MEMBER), start)
        self.assertEqual(forms.action("move-resume").check({"operation": OP}, MEMBER), {"operation": OP})
        hand = {"credential": "highlevel", "entry": "ghl", "field": "oauth_token_json", "home": "team"}
        self.assertEqual(forms.action("handover-start").check(hand, ADMIN), hand)
        for action, fields, who in (("handover-start", hand, MEMBER), ("handover-resume", {"operation": OP}, MEMBER),
                                    ("handover-recover", {"operation": OP}, MEMBER)):
            with self.assertRaises(Refused) as caught:
                forms.action(action).check(fields, who)
            self.assertEqual(caught.exception.code, "not-allowed")
        for action, fields in (("move-start", {**start, "kind": "to-moon"}), ("move-start", {**start, "source": "-x"}),
                               ("move-start", {**start, "private": "yes"}), ("move-resume", {"operation": "abc"}),
                               ("move-resume", {"operation": OP, "extra": 1}), ("handover-start", {**hand, "home": "relay"}),
                               ("handover-start", {**hand, "field": HOSTILE})):
            with self.assertRaises(Refused) as caught:
                forms.action(action).check(fields, ADMIN)
            self.assertEqual(caught.exception.code, "bad-field", (action, fields))
        with self.assertRaises(Refused) as caught:
            forms.action("relay-move")
        self.assertEqual(caught.exception.code, "unknown-action")


# ---------------------------------------------------------------- health and the Move screen's state

class LastRefresh(unittest.TestCase):
    def test_from_relay_status_where_it_exists(self):
        self.assertEqual(health.last_refresh({"last_refresh": "2026-12-05T01:02:03.123456+00:00"}),
                         "2026-12-05T01:02:03.123456+00:00")
        for row in (None, {}, {"last_refresh": None}, {"last_refresh": HOSTILE}, {"last_refresh": 5}):
            self.assertEqual(health.last_refresh(row), "unknown")
        doc = {"schema": 1, "credentials": {"wp": {"provider": "generic"}, "ghl": {"provider": "highlevel"}}}
        rows = inventory._relay_credentials(doc, status(credentials=[
            {"name": "ghl", "state": "serving", "last_refresh": "2026-12-05T01:02:03+00:00"},
            {"name": "wp", "state": "serving", "last_refresh": None}]), {})
        self.assertEqual({r["name"]: r["last_refresh"] for r in rows}, {"ghl": "2026-12-05T01:02:03+00:00", "wp": "unknown"})
        schema = INVENTORY["$defs"]["credential"]["properties"]["last_refresh"]
        for row in rows:
            self.assertEqual(fx.validate(row["last_refresh"], schema, INVENTORY, OTHERS), [])


class Store:
    def __init__(self, folder):
        self.config = {"checkpoint_dir": str(folder)}
        self.key = X25519PrivateKey.generate()

    def _identity(self):
        return types.SimpleNamespace(x25519=self.key)


def handover(state="fenced", operation=OP, entry="ghl"):
    source = {"repository": "team-repo", "group": "ops", "entry": entry, "field": "oauth_token_json",
              "grant_revision": 3, "shared_revision": 1}
    record = handover_record.new(f"{entry}/oauth_token_json/g-1", operation, "c-00000000000000aa", source,
                                 {"relay": "relay-key-1", "name": "highlevel", "revision": 1})
    if state != "fenced":
        record.update(state=state, digest="d" * 64, envelope={"sealed": SENTINEL},
                      relay_outcome={"outcome": "passed", "rotated": True, "stage": "settled"})
    return record


class State(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.store = Store(self.tmp.name)
        ops = move.Operations(self.tmp.name)
        side = lambda home, name, oid: {"home": home, "name": name, "group": None, "id": oid, "cid": "c-1",  # noqa: E731
                                        "revision": 1}
        self.moved = move._new("to-personal", side("team", "Stripe", "o-" + SENTINEL), side("personal", "Stripe", None))
        ops.write({**self.moved, "stage": "retire-committed", "request": "f" * 16})
        ops.write({**move._new("to-team", side("personal", "Done", "o-2"), side("team", "Done", None)), "stage": "finished"})
        records = handover_record.HandoverRecord(self.tmp.name, self.store.key)
        sent = handover("sent")
        records.write(sent["key"], sent)
        gone = handover("abandoned", "fedcba9876543210", "old")
        records.write(gone["key"], gone)

    def tearDown(self):
        self.tmp.cleanup()

    def state(self, stat, relay=None, migration=None):
        doc = {"credentials": {"highlevel": {"provider": "highlevel", "cid": "c-00000000000000aa"},
                               "mine": {"provider": "generic", "private": True, "owner": "alice"},
                               HOSTILE: {"provider": "generic"}}}
        return operations.stage3_state(self.store, None, doc, stat, relay or {"state": "reachable"}, migration, "alice")

    def test_names_and_stages_only_and_the_schema_holds(self):
        stat = status(credentials=[{"name": "highlevel"}], operations=[
            {"operation": OP, "credential": "highlevel", "stage": "settled", "outcome": "passed", "rotated": True,
             "digest": "e" * 64, "code": None, "updated": "2026-12-05T01:02:03+00:00"},
            {"operation": "1111111111111111", "credential": "highlevel", "stage": "stored", "outcome": None,
             "code": HOSTILE}, {"operation": HOSTILE, "credential": "x"}])
        out = self.state(stat)
        self.assertEqual(fx.validate(out, STAGE3, INVENTORY, OTHERS), [])
        self.assertIsNone(out["gate"])
        self.assertEqual([m["stage"] for m in out["moves"]], ["retire-committed"])  # finished is not open
        self.assertTrue(out["moves"][0]["rotate"] and out["moves"][0]["requested"])
        self.assertEqual([(h["entry"], h["state"], h["outcome"]) for h in out["handovers"]], [("ghl", "sent", "passed")])
        self.assertEqual([(o["operation"], o["here"]) for o in out["relay_operations"]], [(OP, True), ("1" * 16, False)])
        self.assertEqual(out["relay_operations"][1]["code"], "unregistered")
        self.assertEqual([(r["name"], r["held"], r["private"], r["mine"]) for r in out["relay_records"]],
                         [("highlevel", True, False, False), ("mine", False, True, True)])
        self.assertEqual(out["rotating"], ["highlevel", "xero"])
        self.assertEqual(out["keeps_token"], ["google-ads", "google-workspace"])
        text = json.dumps(out)
        for hidden in (SENTINEL, "HOSTILE", "e" * 64, "d" * 64, "g-1", "c-00000000000000aa"):
            self.assertNotIn(hidden, text)

    def test_the_gate(self):
        self.assertEqual(self.state(None)["gate"], "relay-not-reachable")
        self.assertEqual(self.state(status("0.7.0"))["gate"], "stage3-relay-old")
        self.assertEqual(self.state(status(version=None))["gate"], "stage3-relay-old")
        self.assertEqual(self.state(status(state="migration-incomplete"))["gate"], "migration-incomplete")
        self.assertEqual(self.state(status(), migration={"state": "migration-incomplete"})["gate"], "migration-incomplete")
        self.assertEqual(self.state(status(state="invalid"))["gate"], "policy-invalid")
        self.assertEqual(self.state(status("0.10.0"))["gate"], None)
        out = self.state(None, relay={"state": "not configured"})
        self.assertEqual((out["gate"], out["vault_gate"]), ("relay-not-reachable", None))
        self.assertEqual(self.state(None)["vault_gate"], "relay-not-reachable")

    def test_an_unreadable_record_gives_a_code_and_the_rest(self):
        (Path(self.tmp.name) / "handover" / "broken.handover").write_text(HOSTILE)
        out = self.state(status())
        self.assertEqual(out["code"], "SecretStoreError")
        self.assertNotIn("HOSTILE", json.dumps(out))
        self.assertEqual(fx.validate(out, STAGE3, INVENTORY, OTHERS), [])


# ---------------------------------------------------------------- Moves: the steps

Result = types.SimpleNamespace


class FakeMove:
    STAGES, ENDS, Operations = move.STAGES, move.ENDS, move.Operations

    def __init__(self):
        self.calls, self.records = [], {OP: {"source": {"home": "team"}, "destination": {"home": "personal"}}}

    class Homes:
        def __init__(self, **kw):
            self.__dict__.update(kw)
            self.operations = types.SimpleNamespace(read=lambda op: FAKE.records.get(op))

        def ready(self):
            return self

    def _step(self, name):
        def call(*args, **kwargs):
            self.calls.append((name, args[1:], kwargs))
            if name in ("to_personal", "to_team") and kwargs.get("source") == "relay":
                verified = args[0].test("personal", args[1])
                return Result(stage="finished" if verified else "copied", message=HOSTILE, operation=OP)
            return Result(stage="finished", message=HOSTILE + " " + SENTINEL, operation=OP)
        return call

    def __getattr__(self, name):
        if name in ("to_team", "to_personal", "to_relay", "resume", "drop"):
            return self._step(name)
        raise AttributeError(name)

    def handover_retire(self, store, ops):
        return "RETIRE"


FAKE = FakeMove()


class FakeHandover:
    def __init__(self):
        self.calls = []

    class Hooks:
        def __init__(self, **kw):
            self.__dict__.update(kw)

    def run(self, credential, entry, field, hooks):
        self.calls.append(("run", credential, entry, field, hooks.provider, hooks.cid))
        return Result(state="sent", message=HOSTILE, operation=OP)

    def resume(self, record, hooks):
        self.calls.append(("resume", record["operation"]))
        return Result(state="finished", message=HOSTILE, operation=OP)

    def recover(self, record, hooks):
        self.calls.append(("recover", record["operation"]))
        return Result(state="recovery", message=HOSTILE, operation=OP)


class Client:
    def __init__(self, stat):
        self.stat, self.calls = stat, []

    def admin(self, action, args=None, **_kw):
        self.calls.append(action)
        return dict(self.stat)


def moves(stat=None, records=None, tmp="."):
    global FAKE
    FAKE = FakeMove()
    client = Client(stat or status())
    key = X25519PrivateKey.generate()
    view = types.SimpleNamespace(relay_public=key.public_key(), records=records if records is not None else {
        "highlevel": {"provider": "highlevel", "cid": "c-1"}, "ads": {"provider": "google-ads", "cid": "c-2"},
        "wp": {"provider": "generic", "cid": "c-3"}, "old": {"provider": "highlevel"}})
    ops = types.SimpleNamespace(relay=lambda: ("clone", client), _view=view, team=lambda: Store(tmp))
    m = operations.Moves.__new__(operations.Moves)
    m.ops, m.move, m.handover, m.payload, m._personal = ops, FAKE, FakeHandover(), payload, None
    m.records = types.SimpleNamespace(HandoverRecord=lambda folder, key: types.SimpleNamespace(
        all=lambda: [handover("tested")]))
    m.store = lambda home: Store(tmp)
    return m, client


class Steps(unittest.TestCase):
    def run_quiet(self, m, action, values, who=ADMIN):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            out = m.run(action, values, who)
        return out, err.getvalue()

    def test_each_step_answers_progressed_and_the_terminal_the_words(self):
        m, client = moves()
        out, said = self.run_quiet(m, "move-start", {"kind": "to-relay", "name": "Mailer", "source": "personal",
                                                     "credential": "wp", "private": True})
        self.assertEqual(out, {"result": "progressed", "kind": "move", "stage": "finished", "operation": OP})
        self.assertIn(HOSTILE, said)
        self.assertEqual(FAKE.calls[-1], ("to_relay", ("Mailer", "wp", True), {"source": "personal", "group": None}))
        self.assertIn("status", client.calls)  # the gate is read before the step
        self.run_quiet(m, "move-start", {"kind": "to-personal", "name": "Stripe", "source": "team", "group": "ops"})
        self.assertEqual(FAKE.calls[-1], ("to_personal", ("Stripe",), {"source": "team", "group": "ops"}))
        for action in ("move-resume", "move-drop"):
            self.assertEqual(self.run_quiet(m, action, {"operation": OP})[0]["stage"], "finished")
        self.assertEqual([c[0] for c in FAKE.calls[-2:]], ["resume", "drop"])
        out, _ = self.run_quiet(m, "handover-start", {"credential": "highlevel", "entry": "ghl", "field": "oauth_token_json",
                                                      "home": "team"})
        self.assertEqual(out, {"result": "progressed", "kind": "handover", "stage": "sent", "operation": OP})
        self.assertEqual(m.handover.calls[-1], ("run", "highlevel", "ghl", "oauth_token_json", "highlevel", "c-1"))
        self.assertEqual(self.run_quiet(m, "handover-resume", {"operation": OP})[0]["stage"], "finished")
        self.assertEqual(self.run_quiet(m, "handover-recover", {"operation": OP})[0]["stage"], "recovery")
        self.assertNotIn(SENTINEL, json.dumps(out))

    def test_refusals_before_anything_is_fenced(self):
        m, client = moves()
        hand = {"entry": "ghl", "field": "oauth_token_json", "home": "personal"}
        for credential, code in (("ads", "not-rotating"), ("wp", "no-handover"), ("old", "no-cid"),
                                 ("nothing", "unknown-credential")):
            with self.assertRaises(Refused) as caught:
                m.run("handover-start", {**hand, "credential": credential}, ADMIN)
            self.assertEqual(caught.exception.code, code, credential)
        self.assertEqual(m.handover.calls, [])
        self.assertEqual(EXPLAIN["codes"]["not-rotating"], payload.KEEPS_TOKEN)
        for values in ({"kind": "to-team", "name": "x", "source": "relay", "fields": ["k"]},
                       {"kind": "to-team", "name": "x", "source": "personal", "private": True},
                       {"kind": "to-relay", "name": "x", "source": "personal"}):
            with self.assertRaises(Refused) as caught:
                self.run_quiet(m, "move-start", values)
            self.assertEqual(caught.exception.code, "bad-field", values)
        for action in ("move-resume", "handover-resume"):
            with self.assertRaises(Refused) as caught:
                m.run(action, {"operation": "f" * 16}, ADMIN)
            self.assertEqual(caught.exception.code, "no-operation")

    def test_the_gate_refuses_every_relay_step(self):
        for stat, code in ((status("0.7.0"), "stage3-relay-old"), (status(state="migration-incomplete"), "migration-incomplete")):
            m, _ = moves(stat)
            for action, values in (("handover-start", {"credential": "highlevel", "entry": "ghl", "field": "f", "home": "team"}),
                                   ("move-start", {"kind": "to-relay", "name": "x", "source": "team", "credential": "wp"}),
                                   ("move-start", {"kind": "to-personal", "name": "x", "source": "team"}),
                                   ("move-resume", {"operation": OP})):
                with self.assertRaises(Refused) as caught:
                    m.run(action, values, ADMIN)
                self.assertEqual(caught.exception.code, code, action)
            self.assertEqual(FAKE.calls, [])

    def test_no_relay(self):
        m, _ = moves()
        m.ops = types.SimpleNamespace(relay=lambda: (None, None), _view=None)
        with self.assertRaises(Refused) as caught:
            m.run("move-start", {"kind": "to-relay", "name": "x", "source": "team", "credential": "wp"}, ADMIN)
        self.assertEqual(caught.exception.code, "relay-not-reachable")
        self.assertEqual(self.run_quiet(m, "move-resume", {"operation": OP})[0]["stage"], "finished")  # vault to vault
        FAKE.records["f" * 16] = {"source": {"home": "relay"}, "destination": {"home": "team"}}
        with self.assertRaises(Refused) as caught:
            m.run("move-resume", {"operation": "f" * 16}, ADMIN)
        self.assertEqual(caught.exception.code, "relay-not-reachable")


# ---------------------------------------------------------------- the server: /api/act and the job

class AppAct(unittest.TestCase):
    def setUp(self):
        self.moves, _ = moves()
        test = self

        class Sources(fx.StubSources):
            def operations(self):
                return types.SimpleNamespace()

            def moves(self, ops):
                return test.moves
        self.host = fx.FakeHost()
        self.runner = jobs.Runner(main=server.page_main(lambda argv, **hooks: 0), host=self.host, poll=0.01)
        self.app = server.App(Sources(identity=dict(ADMIN, mode="administrator")), self.runner, "C:/brain", None)

    def test_a_step_through_act(self):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            out = self.app.act({"action": "move-resume", "fields": {"operation": OP}})
        self.assertEqual(out, {"result": "progressed", "kind": "move", "stage": "finished", "operation": OP})
        self.moves.move = types.SimpleNamespace(resume=lambda *a: (_ for _ in ()).throw(SecretStoreError(HOSTILE)),
                                                Homes=FakeMove.Homes)
        with contextlib.redirect_stderr(err):
            out = self.app.act({"action": "move-resume", "fields": {"operation": OP}})
        self.assertEqual(out, {"result": "refused", "code": "SecretStoreError"})
        with self.assertRaises(Refused) as caught:
            self.app.act({"action": "handover-start", "fields": {"credential": "ads", "entry": "e", "field": "f",
                                                                 "home": "team"}})
        self.assertEqual(caught.exception.code, "not-rotating")

    def test_a_move_off_the_relay_is_a_job_with_the_masked_window(self):
        original = operations.move_main
        operations.move_main = lambda argv, ask, confirm: original(argv, ask, confirm, moves=self.moves)
        self.runner._main = server.page_main(None)
        try:
            out = self.app.act({"action": "move-start", "fields": {"kind": "to-personal", "name": "wp", "source": "relay",
                                                                   "fields": ["api_key"]}})
            self.assertEqual(out["result"], "started")
            self.assertEqual(out["job"]["fields"], {"kind": "to-personal", "name": "wp", "fields": ["api_key"]})
            fx.wait_for(lambda: self.host.requests)
            self.host.requests[-1].resolve(({"api_key": SENTINEL}, {}))
            fx.wait_for(lambda: self.runner.get(out["job"]["id"])["state"] == "needs-input")
            job = self.runner.get(out["job"]["id"])
            self.assertIn("personal vault", job["prompt"]["text"])
            self.runner.answer(job["id"], job["prompt"]["id"], "yes")
            done = self.runner.join(job["id"], 10)
        finally:
            operations.move_main = original
        self.assertEqual((done["state"], done["exit_code"]), ("done", 0))
        call = FAKE.calls[-1]
        self.assertEqual(call[0], "to_personal")
        self.assertEqual(call[2]["values"], {"api_key": SENTINEL})
        self.assertNotIn(SENTINEL, json.dumps(done))
        with self.assertRaises(Refused) as caught:
            self.app.act({"action": "move-start", "fields": {"kind": "to-relay", "name": "wp", "source": "relay", "fields": ["k"]}})
        self.assertEqual(caught.exception.code, "bad-field")

    def test_move_main_cancel_and_a_call_that_did_not_work(self):
        self.assertEqual(operations.move_main(["page-move", "to-team", "wp", "", "k"], lambda *a: None, lambda t: "",
                                              moves=self.moves), 1)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = operations.move_main(["page-move", "to-team", "wp", "", "k"], lambda *a: ({"k": SENTINEL}, {}),
                                        lambda t: "no", moves=self.moves)
        self.assertEqual(code, 1)  # stays copied: the source at the relay is kept
        self.assertEqual(operations.move_main(["page-move", "to-relay", "wp", ""], lambda *a: None, lambda t: "",
                                              moves=self.moves), 2)


# ---------------------------------------------------------------- the page

class Page(unittest.TestCase):
    def test_the_move_screen_and_its_buttons(self):
        html = (PAGE / "page.html").read_text("utf-8")
        script = (PAGE / "static" / "moves.js").read_text("utf-8")
        self.assertIn('data-screen="moves"', html)
        self.assertIn('id="screen-moves"', html)
        self.assertIn('src="/static/moves.js"', html)
        self.assertEqual(server.STATIC["/static/moves.js"], ("moves.js", "text/javascript; charset=utf-8"))
        self.assertNotIn("innerHTML", script)
        used = set(re.findall(r'(?:stepButton|act|actButton)\("([a-z-]+)"', script))
        self.assertTrue({"move-resume", "move-drop", "move-start", "handover-start", "handover-resume", "handover-recover"} <= used)
        for action in used:
            self.assertIn(action, forms.ACTIONS, action)
        for form in re.findall(r'action\("([a-z-]+)"', script):
            self.assertIn(form, forms.REGISTRY, form)

    def test_the_texts_are_the_codes_and_the_designs(self):
        s3 = EXPLAIN["stage3"]
        self.assertEqual(s3["keeps_token"], payload.KEEPS_TOKEN)
        self.assertEqual(s3["privacy_note"], move.PRIVACY_NOTE)
        # P: the trade-off beside the choice, in the design's words
        self.assertEqual(s3["private_relay"], "The relay's operator can read it; it refreshes centrally; every one of "
                                              "your computers can use it without holding it.")
        self.assertEqual(s3["private_vault"], "Only your computers ever hold it.")
        screens = (PAGE / "static" / "screens.js").read_text("utf-8")
        self.assertIn("function privateChoice(", screens)
        self.assertIn("S.explain.stage3.private_relay", screens)
        self.assertIn("private: true, owner: identity().person", screens)
        for path in [PAGE / "page.html", *(PAGE / "static").iterdir(), *(PAGE / "schemas").iterdir()]:
            text = path.read_text("utf-8")
            self.assertNotIn("\u2014", text, path.name)
            self.assertIsNone(re.search(r"\bstaff\b", text, re.I), path.name)

    def test_every_page_file_stays_under_800_lines(self):
        for path in [*PAGE.glob("*.py"), *(PAGE / "static").iterdir(), PAGE / "page.html", Path(__file__)]:
            self.assertLess(len(path.read_text("utf-8").splitlines()), 800, path.name)


if __name__ == "__main__":
    unittest.main()
