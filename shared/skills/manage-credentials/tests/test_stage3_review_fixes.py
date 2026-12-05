"""Stage 3 code review, round 1 (findings 1 to 6 and 8), brain side:

1. a person-wide suspension skips private relay records; the owner of a private credential is switched
   off at the relay (the person switch) instead, and on again when the suspension is cleared;
2. a resumed handover reads the refresh journal under the lock: a calling journal stops the send
   (recovery for a sent record, a refusal otherwise), an answered one is published first;
3. recover is refused for an abandoned, activated or retire-committed handover, and a recovery ends at
   the retire once relay-status shows the row serving with token_origin signin;
4. move drop withdraws the move's register request and retires only the destination id it recorded;
5. a move's retire compares the source revision first and goes back to copied when it moved;
6. the store's write passes the writer's relay document into accept_commit (team.remove sets it);
8. one key-id function for the relay key, used by the admin page and the command line.

The stores and the relay are stand-ins (the fixtures of test_stage3_handover_unit and
test_stage3_move_unit). Every person, key and value is fictional."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import contextlib
import copy
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey  # noqa: E402

import brain_secrets_relay  # noqa: E402
import test_stage3_handover_unit as hand  # noqa: E402
import test_stage3_move_unit as mv  # noqa: E402
from admin_page import operations  # noqa: E402
from secret_store import SecretStoreError, accept_rules, delete_ops, move, request  # noqa: E402
from secret_store import handover_record as hr  # noqa: E402
from secret_store import store as store_module  # noqa: E402
from secret_store import team as team_ops  # noqa: E402
from team_relay import document, handover, payload  # noqa: E402

CREDENTIAL, ENTRY, FIELD, CID = hand.CREDENTIAL, hand.ENTRY, hand.FIELD, hand.CID


# ---------------------------------------------------------------- 1: suspension (one function, an explicit marker)

def relay_record(cid, owner, private=False, people=()):
    return {"provider": "static-demo", "cid": cid, "owner": owner, "co_managers": [], "people": list(people),
            "templates": [], "suspended": [], **({"private": True} if private else {})}


class FakeRelaySide:
    """The relay as suspend_person meets it: relay.json (published versions checked by the private rule
    copies), the person switch kept as relay 0.8.0 lists it in status, and one log of every write."""

    def __init__(self, doc, log):
        self.doc, self.log, self.switches = doc, log, set()
        self.published, self.calls, self.fail_publish = [], [], 0

    def present(self):
        return True

    def document(self):
        return copy.deepcopy(self.doc)

    def change(self, store, apply, message):
        """document.change: the commit, or None when the relay document already held the change."""
        if self.fail_publish:
            self.fail_publish -= 1
            raise SecretStoreError("relay.json push refused (fictional)")
        doc = copy.deepcopy(self.doc)
        apply(doc)
        for name, record in doc["credentials"].items():
            accept_rules.check_private_record(name, record)  # the rule copies the relay applies
        if doc == self.doc:
            return None
        self.doc = doc
        self.published.append(message)
        self.log.append("publish")
        return "commit"

    def publish(self, store):
        return lambda apply, message: self.change(store, apply, message)

    def admin(self, action, args):
        if action == "status":
            return {"switches": [list(s) for s in sorted(self.switches)]}
        self.calls.append((action, dict(args)))
        self.log.append(action)
        if action in ("disable", "enable"):
            (self.switches.add if action == "disable" else self.switches.discard)((args["kind"], args["name"]))
        return {}

    def client(self):
        return SimpleNamespace(admin=self.admin)


def relay_doc():
    return {"schema": 2, "credentials": {
        "shared": relay_record("c-shared", "alice", people=["bob", "carol"]),
        "bobs": relay_record("c-bobs", "bob", private=True),
        "daves": relay_record("c-daves", "dave", private=True)}}  # dave owns only a private credential


class FakeTeam:
    """The team vault and the policy marker as team_ops writes them, with every write in the log."""

    def __init__(self, log):
        self.log, self.fail_mark = log, 0
        self.policy = SimpleNamespace(by_cid={"c-team": ["o1"]},
                                      doc={"administrators": ["alice"], "assignments": {}, "suspended_people": []})

    def open(self):
        return self

    def suspend(self, store, login, cids, on):
        self.log.append("team")

    def mark_suspended(self, store, login, on):
        if self.fail_mark:
            self.fail_mark -= 1
            raise SecretStoreError("push did not complete (fictional)")
        marked = self.policy.doc["suspended_people"]
        if (login in marked) == on:
            return False
        self.policy.doc["suspended_people"] = sorted(set(marked) | {login}) if on else [p for p in marked if p != login]
        self.log.append("mark" if on else "unmark")
        return True


class SuspendPrivate(unittest.TestCase):
    def setUp(self):
        self.log = []
        self.relay = FakeRelaySide(relay_doc(), self.log)
        self.team = FakeTeam(self.log)
        for name in ("suspend", "mark_suspended"):
            patcher = mock.patch.object(team_ops, name, getattr(self.team, name))
            patcher.start()
            self.addCleanup(patcher.stop)

    def suspend(self, login, cid=None, clear=False):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            code = brain_secrets_relay._suspend(self.team, SimpleNamespace(login=login, cid=cid, clear=clear),
                                                self.relay)
        return code, out.getvalue()

    def test_suspend_marks_first_then_switches_off_then_relay_records_then_team_vault(self):
        code, out = self.suspend("bob")
        self.assertEqual((code, self.log), (0, ["mark", "disable", "publish", "team"]))
        self.assertEqual(self.team.policy.doc["suspended_people"], ["bob"])
        records = self.relay.doc["credentials"]
        self.assertEqual((records["shared"]["suspended"], records["bobs"]["suspended"]), (["bob"], []))
        self.assertIn("the team policy marks bob as suspended person-wide", out)

    def test_clearing_writes_the_team_vault_first_the_switch_then_removes_the_marker_last(self):
        self.suspend("bob")
        del self.log[:]
        self.suspend("bob", clear=True)
        self.assertEqual(self.log, ["team", "publish", "enable", "unmark"])
        self.assertEqual((self.relay.switches, self.team.policy.doc["suspended_people"]), (set(), []))

    def test_sequence_a_a_retry_after_a_partial_clear_switches_on_and_converges(self):
        self.suspend("bob")
        del self.log[:]
        self.relay.fail_publish = 1
        with self.assertRaises(team_ops.SuspensionIncomplete) as caught:
            self.suspend("bob", clear=True)
        self.assertEqual(caught.exception.parts, ("team-vault-changed",))
        self.assertEqual(self.team.policy.doc["suspended_people"], ["bob"])  # the marker stays until the end
        self.assertIn(("person", "bob"), self.relay.switches)
        self.suspend("bob", clear=True)  # the retry: the team vault already cleared
        self.assertEqual(self.relay.switches, set())
        self.assertEqual(self.team.policy.doc["suspended_people"], [])
        del self.log[:]
        _code, out = self.suspend("bob", clear=True)  # once more: nothing left to do
        self.assertEqual(self.log, ["team"])
        self.assertNotIn("switched bob on", out)

    def test_sequence_b_an_owner_of_only_private_credentials_is_switched_on_again(self):
        self.suspend("dave")  # suspension outranks every source: the shared record gets dave too
        self.assertEqual(self.log, ["mark", "disable", "publish", "team"])
        self.suspend("dave", clear=True)
        self.assertEqual(self.relay.switches, set())
        self.assertEqual(self.log[-2:], ["enable", "unmark"])

    def test_a_suspend_retry_converges(self):
        self.relay.fail_publish = 1
        with self.assertRaises(team_ops.SuspensionIncomplete) as caught:
            self.suspend("bob")
        self.assertEqual(caught.exception.parts, ("suspension-marked", "switch-off"))
        self.assertEqual(self.log, ["mark", "disable"])  # fail closed: the team vault untouched
        self.suspend("bob")
        self.assertEqual(self.log, ["mark", "disable", "disable", "publish", "team"])  # the marker once

    def test_a_marker_that_cannot_be_written_stops_before_the_switch(self):
        self.team.fail_mark = 1
        with self.assertRaises(team_ops.SuspensionIncomplete) as caught:
            self.suspend("bob")
        self.assertEqual((caught.exception.parts, self.log), ((), []))

    def test_a_switch_turned_off_by_relay_disable_is_never_turned_on_by_a_clear(self):
        self.relay.switches.add(("person", "bob"))  # relay-disable --person bob: no marker
        self.relay.doc["credentials"]["shared"]["suspended"] = ["bob"]
        _code, out = self.suspend("bob", clear=True)
        self.assertNotIn("enable", self.log)
        self.assertIn(("person", "bob"), self.relay.switches)
        self.assertIn("no marker", out)

    def test_relay_records_are_reported_only_when_a_version_was_published(self):
        self.team.policy.doc["suspended_people"] = ["bob"]
        self.relay.switches.add(("person", "bob"))
        self.relay.doc["credentials"]["shared"]["suspended"] = ["bob"]
        self.relay.change = lambda store, apply, message: None  # the relay document already held the change
        _code, out = self.suspend("bob", clear=True)
        self.assertNotIn("relay.json changed", out)

    def test_an_unreadable_relay_refuses_a_person_wide_change(self):
        self.relay.document = mock.Mock(side_effect=SecretStoreError("git pull failed (fictional)"))
        with self.assertRaises(team_ops.RelayNotReachable) as caught:
            self.suspend("bob")
        self.assertEqual(caught.exception.code, "relay-not-reachable")
        self.relay.document = lambda: None  # a relay clone without relay.json
        with self.assertRaises(team_ops.RelayNotReachable):
            self.suspend("bob", clear=True)
        self.assertEqual(self.log, [])

    def test_a_person_without_a_private_credential_gets_no_marker_and_no_switch(self):
        self.suspend("carol")
        self.assertEqual(self.log, ["publish", "team"])
        self.assertEqual(self.team.policy.doc["suspended_people"], [])

    def test_naming_a_private_credential_is_refused_before_anything_changes(self):
        with self.assertRaisesRegex(SecretStoreError, "c-bobs is private"):
            self.suspend("bob", cid=["c-team", "c-bobs"])
        self.assertEqual(self.log, [])

    def test_an_administrator_is_refused_before_anything_changes(self):
        self.relay.doc["credentials"]["alices"] = relay_record("c-alices", "alice", private=True)
        with self.assertRaisesRegex(SecretStoreError, "never suspended"):
            self.suspend("alice")
        self.assertEqual(self.log, [])


class SuspendedPeopleInThePolicy(unittest.TestCase):
    """The marker's policy field: optional in schema 2, distinct enrolled logins, sorted, no administrator;
    team.remove drops it with the person."""

    def setUp(self):
        import test_stage2_documents as docs
        self.team = docs.Team()

    def test_the_policy_takes_the_marker_and_refuses_a_malformed_one(self):
        from secret_store.policy import Policy
        self.assertNotIn("suspended_people", Policy(self.team.v2({}, {})).doc)  # absent: no marker
        self.assertEqual(Policy(self.team.v2({}, {}, suspended_people=["bob", "carol"])).doc["suspended_people"],
                         ["bob", "carol"])
        for bad in (["carol", "bob"], ["alice"], ["erin"], ["bob", "bob"], "bob"):
            with self.subTest(bad), self.assertRaisesRegex(SecretStoreError, "suspended_people malformed|unexpected"):
                Policy(self.team.v2({}, {}, suspended_people=bad))

    def test_removing_a_person_drops_their_marker(self):
        doc = {"people": {"alice": {}, "bob": {}}, "administrators": ["alice"], "refreshers": {}, "groups": {},
               "templates": {}, "assignments": {}, "schema": 2, "suspended_people": ["bob"]}
        store = SimpleNamespace(checkpoint=SimpleNamespace(objects={}), config={"person": "alice"})
        changed = []
        with mock.patch.object(team_ops, "_ready", return_value=SimpleNamespace(
                policy=SimpleNamespace(computers={("bob", "desk"): ("enc", "sig")}, readers_for=lambda oid: []))), \
                mock.patch.object(team_ops, "_require_admin"), \
                mock.patch.object(team_ops, "entry_names", return_value={}), \
                mock.patch.object(team_ops, "_transact",
                                  side_effect=lambda s, change: (change(doc), changed.append(doc))):
            team_ops.remove(store, "bob")
        self.assertEqual(changed[0]["suspended_people"], [])


class PageSuspendIsTheCommandLines(unittest.TestCase):
    """The page's person-wide suspend and unsuspend run suspend_person, refuse an unreadable relay, and
    return every part done as registered codes."""

    def page(self):
        log = []
        relay = FakeRelaySide(relay_doc(), log)
        team = FakeTeam(log)
        page = operations.Operations.__new__(operations.Operations)
        page.team_ops = team
        page.team = lambda: team
        page.has_relay = lambda: True
        page.relay_doc = relay.document
        page.change_relay = lambda apply, message: relay.change(team, apply, message)
        page.client = relay.client
        return page, relay, team

    def run_quiet(self, page, action, values):
        with contextlib.redirect_stderr(io.StringIO()):
            return page.run(action, values, {"administrator": True})

    def test_person_wide_suspend_and_unsuspend_return_their_parts(self):
        page, relay, team = self.page()
        self.assertEqual(self.run_quiet(page, "suspend", {"home": "team", "person": "bob"}),
                         {"result": "changed", "parts": ["suspension-marked", "switch-off", "relay-records-changed",
                                                         "team-vault-changed"]})
        self.assertEqual(self.run_quiet(page, "unsuspend", {"home": "team", "person": "bob"}),
                         {"result": "changed", "parts": ["team-vault-changed", "relay-records-changed", "switch-on",
                                                         "suspension-unmarked"]})
        self.assertEqual((relay.switches, team.policy.doc["suspended_people"]), (set(), []))

    def test_a_partial_suspension_is_refused_with_the_parts_done(self):
        page, relay, team = self.page()
        relay.fail_publish = 1
        self.assertEqual(self.run_quiet(page, "suspend", {"home": "team", "person": "bob"}),
                         {"result": "refused", "code": "suspension-incomplete",
                          "parts": ["suspension-marked", "switch-off"]})
        self.assertNotIn("team", team.log)

    def test_an_unreadable_relay_is_refused_and_nothing_changes(self):
        page, relay, team = self.page()
        page.relay_doc = mock.Mock(side_effect=SecretStoreError("git pull failed (fictional)"))
        with self.assertRaises(operations.Refused) as caught:
            self.run_quiet(page, "suspend", {"home": "team", "person": "bob"})
        self.assertEqual(caught.exception.code, "relay-not-reachable")
        page.relay_doc = lambda: None
        with self.assertRaises(operations.Refused):
            self.run_quiet(page, "unsuspend", {"home": "team", "person": "bob"})
        self.assertEqual(relay.log, [])

    def test_a_suspend_of_one_credential_stays_in_the_team_vault(self):
        page, relay, team = self.page()
        page.run("suspend", {"home": "team", "person": "bob", "cid": "c-team"}, {"administrator": True})
        self.assertEqual(relay.log, ["team"])

    def test_a_failed_relay_connection_is_tried_again(self):
        page = operations.Operations.__new__(operations.Operations)
        page._relay = None
        answers = [OSError("no answer (fictional)"), ("client", (None, SimpleNamespace(), "clone"))]

        def for_this_computer(admin):
            answer = answers.pop(0)
            if isinstance(answer, Exception):
                raise answer
            return answer
        with mock.patch("team_relay.client.for_this_computer", for_this_computer), \
                contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(page.relay(), (None, None))
            self.assertEqual(page.relay(), ("clone", "client"))

    def test_the_suspension_codes_are_registered_with_their_text(self):
        from admin_page import codes
        schema = json.loads((Path(operations.__file__).parent / "schemas" / "code.json").read_text("utf-8"))
        explain = json.loads((Path(operations.__file__).parent / "static" / "explain.json").read_text("utf-8"))
        self.assertEqual(set(schema["x-groups"]["suspension"]), set(codes.SUSPENSION))
        self.assertTrue(codes.SUSPENSION <= set(explain["codes"]))
        self.assertTrue(codes.SUSPENSION <= codes.REGISTRY)
        self.assertEqual(set(brain_secrets_relay.PART_TEXT) | {"suspension-incomplete"}, set(codes.SUSPENSION))


# ---------------------------------------------------------------- 2 and 3: the handover

class HandoverFixes(hand.Base):
    def sealed(self):
        """A handover stopped at sealed (the put never made)."""
        with mock.patch.object(handover, "_send", lambda h, r: handover.Result(r["state"], "stopped", r["operation"])):
            stopped = handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        return stopped, self.records.read(self.key)

    def sent(self):
        """A handover left at sent (no answer to the put)."""
        self.relay.unreachable_once.add("put")
        first = handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        self.assertEqual(first.state, "sent")
        return first, self.records.read(self.key)

    def left_journal(self, state):
        entry = {"operation": "op-" + state, "entry": self.key, "revision": 3, "state": state}
        if state == "answered":
            entry["answer"] = {"refresh_token": hand.NEW}
        self.journal.write(self.key, entry)

    # 2
    def test_resume_of_sent_with_an_answered_journal_publishes_it_and_goes_to_recovery(self):
        self.sent()
        self.records.unfence(self.key)
        self.left_journal("answered")  # a refresh while the flag was absent, answered but not published
        result = handover.resume(self.records.read(self.key), self.hooks())
        self.assertEqual(result.state, "recovery")
        self.assertEqual(self.store.published, ["op-answered"])  # the good token is on disk
        self.assertIsNone(self.journal.read(self.key))
        self.assertEqual(len(self.puts()), 1)  # the spent token is never sent again
        self.assertTrue(self.journal.disabled(self.key))

    def test_resume_of_sealed_with_an_answered_journal_publishes_then_sends_the_new_token(self):
        stopped, record = self.sealed()
        self.records.unfence(self.key)
        self.left_journal("answered")
        result = handover.resume(record, self.hooks())
        self.assertEqual(result.state, "finished")
        self.assertNotEqual(result.operation, stopped.operation)
        self.assertEqual(self.store.published, ["op-answered"])
        self.assertEqual(self.relay.held[CREDENTIAL]["refresh_token"], hand.NEW)
        self.assertEqual([p["operation"] for p in self.puts()], [result.operation])

    def test_resume_of_sent_with_a_calling_journal_goes_to_recovery_without_sending(self):
        self.sent()
        self.left_journal("calling")
        result = handover.resume(self.records.read(self.key), self.hooks())
        self.assertEqual(result.state, "recovery")
        self.assertEqual(len(self.puts()), 1)
        self.assertEqual(self.records.read(self.key)["state"], "recovery")

    def test_resume_of_sealed_with_a_calling_journal_is_refused_and_stays_fenced(self):
        _stopped, record = self.sealed()
        self.left_journal("calling")
        with self.assertRaisesRegex(SecretStoreError, "uncertain refresh; it stays fenced"):
            handover.resume(record, self.hooks())
        self.assertEqual(self.records.read(self.key)["state"], "sealed")
        self.assertTrue(self.journal.disabled(self.key))
        self.assertEqual(self.puts(), [])

    # 3
    def test_recover_is_refused_for_an_abandoned_handover(self):
        self.relay.mode = "refused"
        handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        with self.assertRaisesRegex(SecretStoreError, "never stored the token"):
            handover.recover(self.records.read(self.key), self.hooks())
        self.assertEqual(self.records.read(self.key)["state"], "abandoned")
        self.assertFalse(self.journal.disabled(self.key))  # never refenced

    def test_recover_is_refused_for_retire_committed_and_activated(self):
        self.on_github = False
        handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        record = self.records.read(self.key)
        self.assertEqual(record["state"], "retire-committed")
        with self.assertRaisesRegex(SecretStoreError, "serves highlevel already"):
            handover.recover(record, self.hooks())
        self.assertEqual(self.records.read(self.key)["state"], "retire-committed")
        activated = self.records.write(self.key, {**record, "state": "activated"})
        with self.assertRaisesRegex(SecretStoreError, "resume the handover to retire"):
            handover.recover(activated, self.hooks())
        self.assertEqual(self.records.read(self.key)["state"], "activated")

    def test_recovery_ends_at_the_retire_once_the_relay_serves_a_fresh_sign_in(self):
        self.relay.mode = "failed-deleted"
        first = handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        self.assertEqual(first.state, "recovery")
        row = self.relay.rows[CREDENTIAL]
        row.update(state="serving")  # served, but not by a fresh sign-in: still recovery
        self.assertEqual(handover.resume(self.records.read(self.key), self.hooks()).state, "recovery")
        self.assertEqual(self.retired, [])
        row.update(token_origin="signin")  # relay-connect made at the relay
        result = handover.resume(self.records.read(self.key), self.hooks())
        self.assertEqual(result.state, "finished")
        self.assertEqual(self.retired, [first.operation])
        self.assertIsNone(self.records.read(self.key))

    def test_a_recovery_that_never_sealed_retires_too(self):
        source = {"repository": "r1", "group": "personal", "entry": ENTRY, "field": FIELD, "grant_revision": 3,
                  "shared_revision": 2}
        record = self.records.write(self.key, hr.new(self.key, "0123456789abcdef", CID, source,
                                                     {"relay": "k", "name": CREDENTIAL, "revision": 1}))
        self.relay.rows[CREDENTIAL] = {"name": CREDENTIAL, "cid": CID, "incarnation": 1, "revision": 1,
                                       "state": "serving", "token_origin": "signin"}
        self.on_github = False
        result = handover.recover(record, self.hooks())
        self.assertEqual(result.state, "retire-committed")
        self.assertIsNone(self.records.read(self.key)["digest"])
        self.on_github = True
        self.assertEqual(handover.resume(self.records.read(self.key), self.hooks()).state, "finished")

    def test_the_record_shape_still_needs_the_digest_while_sealed_sent_or_tested(self):
        source = {"repository": "r1", "group": "personal", "entry": ENTRY, "field": FIELD, "grant_revision": 3,
                  "shared_revision": 2}
        record = hr.new(self.key, "0123456789abcdef", CID, source, {"relay": "k", "name": CREDENTIAL, "revision": 1})
        for state in ("sealed", "sent", "tested"):
            with self.assertRaises(SecretStoreError):
                hr.check({**record, "state": state})
        with self.assertRaises(SecretStoreError):  # a digest without its envelope
            hr.check({**record, "state": "activated", "digest": "0" * 64})


# ---------------------------------------------------------------- 4 and 5: moves

class MoveFixes(mv.MoveCase):
    def test_drop_withdraws_the_register_request(self):
        self.team.admin = False
        self.personal.add(mv.NAME, mv.VALUES)
        rid = "00000000000000cc"
        with mock.patch.object(request, "make", return_value=f"requests/{rid}.request.json"), \
                mock.patch.object(request, "_existing", side_effect=lambda store, r: [r]), \
                mock.patch.object(request, "decline") as decline:
            first = move.to_team(self.homes, mv.NAME)
            self.assertEqual(self.ops()[0]["request"], rid)
            dropped = move.drop(first.operation, self.homes)
        self.assertEqual(dropped.stage, "dropped")
        decline.assert_called_once_with(self.team, rid)
        self.assertIsNone(self.ops()[0]["request"])

    def test_drop_retires_only_the_recorded_destination(self):
        self.personal.add(mv.NAME, mv.VALUES)
        with mock.patch.object(move, "_copy", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                move.to_team(self.homes, mv.NAME)
        (op,) = self.ops()
        self.assertIsNone(op["destination"]["id"])
        other = self.team.add(mv.NAME, {"api_key": "fictional-other-entry"})  # someone else's, same name
        self.assertEqual(move.drop(op["operation"], self.homes).stage, "dropped")
        self.assertTrue(delete_ops.live(self.team.policy, other))

    def test_drop_still_retires_its_own_unverified_copy(self):
        self.personal.add(mv.NAME, mv.VALUES)
        self.team.corrupt = True
        result = move.to_team(self.homes, mv.NAME)
        copy_id = self.ops()[0]["destination"]["id"]
        self.assertEqual(move.drop(result.operation, self.homes).stage, "dropped")
        self.assertFalse(delete_ops.live(self.team.policy, copy_id))

    def test_a_source_changed_before_the_retire_goes_back_to_copied(self):
        source = self.personal.add(mv.NAME, mv.VALUES)
        self.personal.fail_push = 1
        result = move.to_team(self.homes, mv.NAME)
        self.assertEqual(result.stage, "retire-committed")
        self.personal.checkpoint.objects[source]["revision"] = 2  # written meanwhile
        writes = self.personal.writes
        again = move.resume(result.operation, self.homes)
        self.assertEqual(again.stage, "copied")
        self.assertIn("changed in its old home", again.message)
        self.assertEqual(self.personal.writes, writes)  # nothing retired
        self.assertTrue(delete_ops.live(self.personal.policy, source))
        self.assertEqual(self.ops()[0]["source"]["revision"], 2)
        self.assertEqual(move.resume(result.operation, self.homes).stage, "finished")  # verified again
        self.assertFalse(delete_ops.live(self.personal.policy, source))

    def test_a_changed_source_withdraws_the_open_delete_request(self):
        self.team.admin = False
        source = self.team.add(mv.NAME, mv.VALUES)
        rid = "00000000000000aa"
        with mock.patch.object(request, "make", return_value=f"requests/{rid}.request.json"), \
                mock.patch.object(request, "_existing", side_effect=lambda store, r: [r]), \
                mock.patch.object(request, "decline") as decline:
            first = move.to_personal(self.homes, mv.NAME)
            self.assertEqual(first.stage, "retire-committed")
            self.team.checkpoint.objects[source]["revision"] = 2
            self.assertEqual(move.resume(first.operation, self.homes).stage, "copied")
        decline.assert_called_once_with(self.team, rid)
        self.assertIsNone(self.ops()[0]["request"])

    def test_a_relay_source_whose_row_moved_is_not_deleted(self):
        self.relay.rows[mv.CRED] = {"name": mv.CRED, "cid": mv.CID, "incarnation": 1, "revision": 1,
                                    "state": "serving"}

        def test(home, name):
            self.relay.rows[mv.CRED]["revision"] = 2  # a put at the relay meanwhile
            return True
        self.homes.test = test
        result = move.to_personal(self.homes, mv.CRED, source="relay", values=mv.VALUES, kinds=mv.KINDS)
        self.assertEqual(result.stage, "copied")
        self.assertIn(mv.CRED, self.relay.rows)
        self.assertNotIn("delete", [action for action, _a in self.relay.calls])


class MoveFixesRound2(mv.MoveCase):
    def test_a_relay_copy_of_a_changed_source_stops_with_a_code_and_never_retires(self):
        source = self.personal.add(mv.NAME, mv.VALUES)
        self.personal.fail_push = 1
        result = move.to_relay(self.homes, mv.NAME, mv.CRED, private=False)
        self.assertEqual(result.stage, "retire-committed")
        self.personal.checkpoint.objects[source]["revision"] = 2  # written meanwhile
        for _attempt in range(2):  # the resume after it refuses the old row too
            with self.assertRaises(move.SourceChanged) as caught:
                move.resume(result.operation, self.homes)
            self.assertEqual(caught.exception.code, "source-changed")
            self.assertIn("Drop the move and start it again", str(caught.exception))
            self.assertNotIn("Resume to verify", str(caught.exception))
            (op,) = self.ops()
            self.assertEqual((op["stage"], op["source"]["revision"]), ("copied", 1))
            self.assertTrue(delete_ops.live(self.personal.policy, source))
        self.assertEqual(move.drop(result.operation, self.homes).stage, "dropped")
        self.assertNotIn(mv.CRED, self.relay.rows)
        self.assertTrue(delete_ops.live(self.personal.policy, source))
        from admin_page import codes
        self.assertEqual(codes.of_exception(caught.exception), "source-changed")

    def test_the_destination_id_is_recorded_straight_after_the_put(self):
        self.personal.add(mv.NAME, mv.VALUES)
        put = self.team.put_entry

        def put_then_crash(*args, **kwargs):
            put(*args, **kwargs)
            self.team.get_typed = mock.Mock(side_effect=KeyboardInterrupt)  # killed before the verification
        self.team.put_entry = put_then_crash
        with self.assertRaises(KeyboardInterrupt):
            move.to_team(self.homes, mv.NAME)
        (op,) = self.ops()
        copy_id = self.team.names[mv.NAME]
        self.assertEqual((op["stage"], op["destination"]["id"]), ("copied", copy_id))
        self.assertEqual(move.drop(op["operation"], self.homes).stage, "dropped")
        self.assertFalse(delete_ops.live(self.team.policy, copy_id))

    def register_request(self):
        self.team.admin = False
        self.personal.add(mv.NAME, mv.VALUES)
        rid = "00000000000000dd"
        with mock.patch.object(request, "make", return_value=f"requests/{rid}.request.json"):
            first = move.to_team(self.homes, mv.NAME)
        return first, rid

    def test_drop_after_an_approved_register_request_retires_the_object_it_created(self):
        first, rid = self.register_request()
        created = self.team.add(mv.NAME, mv.VALUES)  # the administrator's approval commit
        self.team.admin = True  # an administrator drops the move, so the retire is one commit
        with mock.patch.object(request, "_existing", return_value=[]), \
                mock.patch.object(request, "team_applied", return_value={rid}):
            dropped = move.drop(first.operation, self.homes)
        self.assertEqual(dropped.stage, "dropped")
        self.assertFalse(delete_ops.live(self.team.policy, created))
        self.assertEqual(self.ops()[0]["destination"]["id"], created)

    def test_drop_says_an_entry_it_cannot_tie_to_the_move_remains(self):
        first, _rid = self.register_request()
        other = self.team.add(mv.NAME, {"api_key": "fictional-other-entry"})  # declined; someone else's entry
        with mock.patch.object(request, "_existing", return_value=[]), \
                mock.patch.object(request, "team_applied", return_value=set()):
            dropped = move.drop(first.operation, self.homes)
        self.assertEqual(dropped.stage, "dropped")
        self.assertIn("it remains", dropped.message)
        self.assertTrue(delete_ops.live(self.team.policy, other))


class MoveFixesRound3(mv.MoveCase):
    def test_a_drop_whose_retire_is_a_delete_request_says_it_waits(self):
        self.personal.add(mv.NAME, mv.VALUES)
        self.team.corrupt = True
        result = move.to_team(self.homes, mv.NAME)  # an administrator's copy that did not verify
        copy_id = self.ops()[0]["destination"]["id"]
        self.team.admin = False  # a member drops it: the retire is a delete request
        with mock.patch.object(request, "make", return_value="requests/00000000000000ee.request.json"):
            dropped = move.drop(result.operation, self.homes)
        self.assertEqual(dropped.stage, "dropped")
        self.assertIn("delete request 00000000000000ee for the team copy waits for an administrator", dropped.message)
        self.assertTrue(delete_ops.live(self.team.policy, copy_id))


# ---------------------------------------------------------------- 6: the relay document reaches accept_commit

class Stop(Exception):
    pass


class RelayDocReachesAccept(unittest.TestCase):
    def test_team_remove_hands_the_relay_document_to_its_write_and_clears_it(self):
        store = SimpleNamespace(relay_doc=None)
        seen = []
        doc = {"credentials": {}}
        with mock.patch.object(team_ops, "_ready", return_value=SimpleNamespace(
                policy=SimpleNamespace(computers={("bob", "desk"): ("enc", "sig")}, readers_for=lambda oid: []))), \
                mock.patch.object(team_ops, "_require_admin"), \
                mock.patch.object(team_ops, "entry_names", return_value={}), \
                mock.patch.object(team_ops, "_transact", side_effect=lambda s, change: seen.append(s.relay_doc)):
            store.checkpoint, store.config = SimpleNamespace(objects={}), {"person": "alice"}
            team_ops.remove(store, "bob", relay_doc=doc)
        self.assertEqual(seen, [doc])
        self.assertIsNone(store.relay_doc)

    def test_the_stores_write_passes_it_to_accept_commit(self):
        store = store_module.SecretStore.__new__(store_module.SecretStore)
        store.relay_doc = {"credentials": {"fictional": {}}}
        store.policy, store.checkpoint = object(), object()
        store._ready = lambda: None
        store._sync = lambda *a: None
        store._baseline = lambda *a, **k: {}
        store._identity = lambda: SimpleNamespace(my_keys=lambda: {})
        store.repo = SimpleNamespace(lock=contextlib.nullcontext, head=lambda: "h0")
        with mock.patch.object(store_module, "accept_commit", side_effect=Stop) as accept:
            with self.assertRaises(Stop):
                store._write(lambda: ({"policy.json": {}}, "policy"))
        self.assertEqual(accept.call_args.kwargs["relay_doc"], {"credentials": {"fictional": {}}})
        self.assertIsNone(store_module.SecretStore.relay_doc)  # a follower's sync passes none


# ---------------------------------------------------------------- 8: one key id for the relay key

class OneRelayKeyId(unittest.TestCase):
    def test_page_and_command_line_keep_the_same_relay_key_id(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        key = X25519PrivateKey.generate().public_key()
        records = {"highlevel": {"provider": "highlevel", "cid": CID}}
        client = SimpleNamespace(admin=lambda action, args=None, **_kw: {})
        store = SimpleNamespace(config={"checkpoint_dir": tmp.name})

        view = document.RelayView({"schema": 2, "relay": {"x25519": "cmVsYXkta2V5LWZpY3Rpb25hbA=="},
                                   "credentials": records}, "https://relay.example.com", key)
        side = SimpleNamespace(relay=lambda: (client, view))
        cli = brain_secrets_relay._hooks(side, store, "highlevel", None).relay_key

        page = operations.Moves.__new__(operations.Moves)
        page.ops = SimpleNamespace(relay=lambda: ("clone", client), _view=SimpleNamespace(relay_public=key,
                                                                                            records=records))
        page.move, page.handover, page.payload = move, handover, payload
        page.check = lambda c: None
        page.store = lambda home: store
        shown = page.hooks("highlevel", "personal", None).relay_key

        self.assertEqual(cli, shown)
        self.assertEqual(cli, hr.relay_key_id(key))
        self.assertRegex(cli, r"^[0-9a-f]{16}$")
        self.assertFalse(hasattr(brain_secrets_relay, "_key_id"))


if __name__ == "__main__":
    unittest.main()
