"""Stage 3 dispatch (design credential-admin-stage-3.md, K, packet 3E): brain_secrets.py handover start,
resume and recover and move start and resume reach team_relay/handover.py and secret_store/move.py with
the right hooks; relay-move is an alias of handover start; relay-put carries operation, cid and digest for
a rotating sign-in's token; the advance to pending-delete carries the V1 condition read at that step; and
removing the owner of a private relay credential is refused in team.remove (a real team store) and in
accept.py. Every key and value is generated or fictional; nothing is secret."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import contextlib
import io
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey  # noqa: E402
from test_secret_store_team import TeamCase, setUpModule, tearDownModule  # noqa: E402,F401

import brain_secrets  # noqa: E402
import brain_secrets_relay  # noqa: E402
from secret_store import accept, accept_rules  # noqa: E402
from secret_store import move as move_ops  # noqa: E402
from secret_store import team as team_ops  # noqa: E402
from secret_store.accept_rules import RuleRefusal  # noqa: E402
from secret_store.errors import SecretStoreError  # noqa: E402
from team_relay import commands, document, envelope, handover, payload  # noqa: E402

VALUE = "stage3-dispatch-fictional-value"
OP = "0123456789abcdef"
CID = "c-highlevel"


class FakeClient:
    def __init__(self, status=None, answers=None):
        self.status = status or {"credentials": [], "grants": []}
        self.answers = answers or {}
        self.calls = []
        self.url = "https://relay.example.com"

    def admin(self, action, args=None, timeout=None):
        self.calls.append((action, args))
        if action == "status":
            return self.status
        return self.answers.get(action, {})


def view(key, provider="highlevel", cid=CID, schema=2):
    doc = {"schema": schema, "relay": {"x25519": "cmVsYXkta2V5LWZpY3Rpb25hbA=="},
           "credentials": {"hl": {"provider": provider, **({"cid": cid} if cid else {})}}}
    return document.RelayView(doc, "https://relay.example.com", key.public_key())


class Side(brain_secrets_relay.Stage3Side):
    """Stage3Side with a fake store, client and relay document."""

    def __init__(self, folder, client, relay_view, records=(), homes=None):
        self.client, self.view, self.homes_ = client, relay_view, homes
        self.fake_store = SimpleNamespace(config={"checkpoint_dir": folder})
        self.fake_records = SimpleNamespace(all=lambda: list(records))
        self.groups = []

    def store(self, group):
        self.groups.append(group)
        return self.fake_store

    def relay(self):
        return self.client, self.view

    def records(self, store):
        return self.fake_records

    def homes(self):
        return self.homes_


def run_main(argv, **hooks):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = brain_secrets.main(argv, **hooks)
    return code, out.getvalue(), err.getvalue()


class HandoverDispatchTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.key = X25519PrivateKey.generate()
        self.client = FakeClient()

    def side(self, provider="highlevel", records=()):
        return Side(self.tmp.name, self.client, view(self.key, provider), records)

    def test_start_builds_the_hooks_and_runs_the_handover(self):
        side = self.side()
        done = handover.Result("finished", "handed over", OP)
        with mock.patch.object(handover, "run", return_value=done) as run:
            code, out, _err = run_main(["handover", "start", "--credential", "hl", "--entry", "ghl", "--group", "ops"],
                                       stage3=side, confirm=lambda _p: "hl")
        self.assertEqual(code, 0)
        credential, entry, field, hooks = run.call_args.args
        self.assertEqual((credential, entry, field), ("hl", "ghl", "oauth_token_json"))
        self.assertEqual((hooks.cid, hooks.provider, hooks.group, hooks.store),
                         (CID, "highlevel", "ops", side.fake_store))
        self.assertRegex(hooks.relay_key, r"^[0-9a-f]{16}$")
        self.assertTrue(callable(hooks.retire))
        self.assertIn(f"Operation {OP}: finished.", out)

    def test_a_provider_that_keeps_its_token_is_refused_before_any_prompt(self):
        side = self.side(provider="google-ads")
        with mock.patch.object(handover, "run") as run:
            code, _out, err = run_main(["handover", "start", "--credential", "hl", "--entry", "ads"], stage3=side,
                                       confirm=lambda _p: self.fail("asked before the refusal"))
        self.assertEqual(code, 1)
        self.assertIn(payload.KEEPS_TOKEN, err)
        run.assert_not_called()

    def test_start_without_the_typed_name_changes_nothing(self):
        with mock.patch.object(handover, "run") as run:
            code, out, _err = run_main(["handover", "start", "--credential", "hl", "--entry", "ghl"],
                                       stage3=self.side(), confirm=lambda _p: "no")
        self.assertEqual((code, "Nothing was handed over." in out), (1, True))
        run.assert_not_called()

    def test_relay_move_is_an_alias_of_handover_start(self):
        with mock.patch.object(brain_secrets_relay, "handover_start", return_value=0) as start:
            code = commands.main(["relay-move", "--credential", "hl", "--entry", "ghl", "--group", "ops"],
                                 confirm=str)
        self.assertEqual(code, 0)
        start.assert_called_once_with("hl", "ghl", "oauth_token_json", "ops", str, None)
        self.assertEqual(commands.NOT_OFFERED, {})

    def test_resume_and_recover_find_the_record_by_operation(self):
        record = {"operation": OP, "target": {"name": "hl"}, "source": {"entry": "ghl"}}
        side = self.side(records=[{"operation": "f" * 16, "target": {"name": "x"}}, record])
        with mock.patch.object(handover, "resume", return_value=handover.Result("activated", "go on", OP)) as resume:
            code, _out, _err = run_main(["handover", "resume", "--operation", OP], stage3=side)
        self.assertEqual(code, 1)  # not finished yet
        self.assertIs(resume.call_args.args[0], record)
        self.assertEqual(resume.call_args.args[1].cid, CID)
        with mock.patch.object(handover, "recover", return_value=handover.Result("recovery", "sign in", OP)) as rec:
            self.assertEqual(run_main(["handover", "recover", "--operation", OP], stage3=side,
                                      confirm=lambda _p: "no")[0], 1)
            rec.assert_not_called()
            self.assertEqual(run_main(["handover", "recover", "--operation", OP], stage3=side,
                                      confirm=lambda _p: OP)[0], 0)
            self.assertIs(rec.call_args.args[0], record)

    def test_an_unknown_operation_is_refused(self):
        code, _out, err = run_main(["handover", "resume", "--operation", OP], stage3=self.side())
        self.assertEqual(code, 1)
        self.assertIn(f"there is no handover {OP}", err)


class MoveDispatchTests(unittest.TestCase):
    def setUp(self):
        self.homes = SimpleNamespace(test=None)
        self.side = Side(".", None, None, homes=self.homes)

    def run_move(self, argv, name="Ops API", **hooks):
        done = move_ops.Result("finished", "moved", OP)
        patches = {f: mock.patch.object(move_ops, f, return_value=done) for f in ("resume", "to_personal", "to_relay",
                                                                               "to_team")}
        with contextlib.ExitStack() as stack:
            mocks = {f: stack.enter_context(p) for f, p in patches.items()}
            code, out, err = run_main(["move", *argv], stage3=self.side,
                                      **{"confirm": lambda _p: name, **hooks})
        return code, mocks, out + err

    def test_start_reaches_the_move_of_its_destination(self):
        code, mocks, _text = self.run_move(["start", "--name", "Ops API", "--to", "relay", "--private"])
        self.assertEqual(code, 0)
        mocks["to_relay"].assert_called_once_with(self.homes, "Ops API", "Ops API", True, "personal", None)
        code, mocks, _text = self.run_move(["start", "--name", "Ops API", "--to", "personal", "--group", "ops"])
        mocks["to_personal"].assert_called_once_with(self.homes, "Ops API", "team", "ops", None, None)
        code, mocks, _text = self.run_move(["start", "--name", "Ops API", "--to", "team"])
        mocks["to_team"].assert_called_once_with(self.homes, "Ops API", "personal", None, None, None)

    def test_a_move_off_the_relay_types_the_values_afresh_and_tests_by_hand(self):
        ask = mock.Mock(return_value=({"api_key": VALUE},))
        code, mocks, text = self.run_move(["start", "--name", "Ops API", "--to", "team", "--from", "relay",
                                           "--secret", "api_key"], ask=ask)
        self.assertEqual(code, 0)
        mocks["to_team"].assert_called_once_with(self.homes, "Ops API", "relay", None, {"api_key": VALUE},
                                                 {"api_key": "text"})
        self.assertTrue(self.homes.test("team", "Ops API"))  # the typed name is the test's pass
        self.assertNotIn(VALUE, text)
        code, mocks, text = self.run_move(["start", "--name", "Ops API", "--to", "team", "--from", "relay"])
        self.assertEqual(code, 1)
        self.assertIn("--secret FIELD", text)

    def test_resume_refusals_and_an_unmatched_name(self):
        code, mocks, _text = self.run_move(["resume", "--operation", OP])
        mocks["resume"].assert_called_once_with(OP, self.homes)
        code, mocks, text = self.run_move(["start", "--name", "Ops API", "--to", "team", "--private"])
        self.assertEqual(code, 1)
        self.assertIn("--private is for a move to the relay", text)
        code, mocks, text = self.run_move(["start", "--name", "Ops API", "--to", "team"], name="other")
        self.assertEqual((code, "Nothing was moved." in text), (1, True))
        mocks["to_team"].assert_not_called()


class RelayPutTests(unittest.TestCase):
    def setUp(self):
        self.key = X25519PrivateKey.generate()

    def put(self, values, provider="highlevel", operation=None, answer=None):
        client = FakeClient(answers={"put": answer or {"stage": "settled", "outcome": "passed", "rotated": True,
                                                       "state": "pending-revoke", "test": "passed"}})
        with mock.patch("team_relay.client.for_this_computer",
                        return_value=(client, (None, view(self.key, provider), None))), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            code = commands.relay_put("hl", sorted(values), lambda _t, _f: (dict(values),), operation)
        return code, next(a for action, a in client.calls if action == "put"), out.getvalue()

    def test_a_rotating_token_goes_as_an_operation_with_cid_and_digest(self):
        values = {"client_id": "app", "refresh_token": VALUE}
        code, sent, out = self.put(values)
        self.assertEqual(code, 0)
        self.assertRegex(sent["operation"], r"^[0-9a-f]{16}$")
        self.assertEqual((sent["cid"], sent["digest"], sent["revision"]), (CID, payload.digest(values), 1))
        self.assertEqual(envelope.open_(self.key, "hl", 1, sent["envelope"], CID), values)
        self.assertIn(f"--no-old-secret --operation {sent['operation']}", out)
        self.assertNotIn(VALUE, out)

    def test_a_retry_names_its_operation_and_a_static_put_goes_by_revision(self):
        _code, sent, _out = self.put({"api_key": VALUE}, provider="google-ads", operation=OP,
                                     answer={"stage": "stored"})
        self.assertEqual(sent["operation"], OP)
        code, sent, _out = self.put({"api_key": VALUE}, provider="google-ads", answer={"test": "passed", "state": "x"})
        self.assertEqual(code, 0)
        self.assertFalse({"operation", "cid", "digest"} & set(sent))
        with self.assertRaisesRegex(SecretStoreError, "not an operation id"):
            self.put({"api_key": VALUE}, operation="nope")


ROW = {"name": "hl", "state": "pending-revoke", "revision": 3, "cid": CID, "incarnation": 2}


class ConditionTests(unittest.TestCase):
    def revoke(self, client, *args):
        with mock.patch.object(commands, "_admin_client", return_value=client), \
                contextlib.redirect_stdout(io.StringIO()):
            return commands.relay_revoke("hl", None, "oauth_token_json", None, True, None, *args)

    def test_the_advance_to_pending_delete_carries_the_condition_and_operation(self):
        client = FakeClient({"credentials": [dict(ROW)], "grants": []})
        self.assertEqual(self.revoke(client, OP), 0)
        self.assertEqual(client.calls[-1], ("advance", {"credential": "hl", "to": "pending-delete", "operation": OP,
                                                        "condition": {"cid": CID, "incarnation": 2, "revision": 3}}))
        client = FakeClient({"credentials": [dict(ROW)], "grants": []})
        self.revoke(client)
        self.assertNotIn("operation", client.calls[-1][1])
        self.assertEqual(client.calls[-1][1]["condition"]["incarnation"], 2)

    def test_an_operation_needs_a_condition_and_a_valid_id(self):
        legacy = {"credentials": [{"name": "hl", "state": "pending-revoke", "revision": 3}], "grants": []}
        with self.assertRaisesRegex(SecretStoreError, "no cid or incarnation"):
            self.revoke(FakeClient(legacy), OP)
        with self.assertRaisesRegex(SecretStoreError, "not an operation id"):
            self.revoke(FakeClient({"credentials": [dict(ROW)], "grants": []}), "x")
        client = FakeClient(legacy)
        self.revoke(client)
        self.assertEqual(client.calls[-1], ("advance", {"credential": "hl", "to": "pending-delete"}))


def private_doc(owner="bob"):
    return {"credentials": {"bob-mail": {"cid": "c-p", "owner": owner, "co_managers": [], "people": [],
                                         "templates": [], "suspended": [], "private": True}}}


class PrivateOwnerRemovalTests(TeamCase):
    def test_team_remove_is_refused_until_the_private_credential_is_retired(self):
        admin, pinned = self.team_setup()
        self.enrol_member(admin, pinned, "tb", "bob", "desk")
        team_ops.admit(admin, "bob", ["ops"])
        with self.assertRaisesRegex(SecretStoreError, "bob owns the private credentials bob-mail; retire them"):
            team_ops.remove(admin, "bob", relay_doc=private_doc())
        self.assertIn("bob", admin.open().policy.doc["people"])  # nothing was committed
        self.assertEqual(team_ops.remove(admin, "bob", relay_doc={"credentials": {}}), ["Ops API"])
        self.assertNotIn("bob", admin.open().policy.doc["people"])

    def test_the_command_passes_the_relay_document(self):
        relay = SimpleNamespace(document=lambda: private_doc())
        store = mock.Mock()
        with mock.patch.object(team_ops, "remove", return_value=[]) as remove:
            run_main(["team-remove", "--login", "bob"], team_factory=lambda: store, relay=relay)
            self.assertEqual(remove.call_args.kwargs["relay_doc"], private_doc())
            run_main(["team-remove", "--login", "bob", "--computer", "desk"], team_factory=lambda: store, relay=relay)
            self.assertIsNone(remove.call_args.kwargs["relay_doc"])


class AcceptRefusesTests(unittest.TestCase):
    def accept(self, relay_doc, people):
        current = SimpleNamespace(hash="h", epoch=1, repository="r")
        checkpoint = SimpleNamespace(policy_hash="h", policy_epoch=1, repository="r", objects={})
        result = SimpleNamespace(doc={"people": people, "refreshers": {}})
        with mock.patch.object(accept, "split_files", return_value=({"people": people}, {}, {})), \
                mock.patch.object(accept, "validate_transition", return_value=result), \
                mock.patch.object(accept, "check_private_owners", wraps=accept_rules.check_private_owners) as check:
            try:
                accept.accept_commit(current, checkpoint, {}, {}, relay_doc=relay_doc)
            except RuleRefusal as refusal:
                if refusal.code == "policy-transition":
                    raise
            except (AttributeError, KeyError, TypeError):
                pass  # past the check: the rest of the fake policy is not built
        return check

    def test_a_policy_without_the_private_owner_is_refused(self):
        with self.assertRaises(RuleRefusal) as caught:
            self.accept(private_doc(), {"alice": {}})
        self.assertEqual(caught.exception.code, "policy-transition")
        self.assertIn("bob-mail", str(caught.exception))
        self.assertEqual(self.accept(private_doc(), {"alice": {}, "bob": {}}).call_count, 1)
        self.assertEqual(self.accept(None, {"alice": {}}).call_count, 0)


if __name__ == "__main__":
    unittest.main()
