"""Stage 3 packet 3A (design credential-admin-stage-3.md, H1 to H6): the handover record under the
journal's lock, the payload with the put-field check, envelope.seal bound to the cid, and
team_relay.handover's run, resume and recover against a stand-in relay that keeps operation rows as relay
0.8.0 does (H4). The store is a stand-in too: oauth_ops' reads are replaced, the journal and the handover
record are real files sealed to a throwaway key. Every value is fictional."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey  # noqa: E402

from secret_store import SecretStoreError, oauth_ops  # noqa: E402
from secret_store import handover_record as hr  # noqa: E402
from secret_store.journal import Journal  # noqa: E402
from team_relay import envelope, handover, payload  # noqa: E402
from team_relay.client import RelayRefused, RelayUnreachable  # noqa: E402

ENTRY, FIELD, CREDENTIAL, CID = "ghl-agency-oauth", oauth_ops.DEFAULT_FIELD, "highlevel", "c-fictional0001"
OLD, NEW = "fictional-refresh-old-71", "fictional-refresh-new-72"
OPEN = (None, "passed", "failed-rotated")  # the operations relay-status lists while not serving


class FakeStore:
    """The store as handover reads it: one HighLevel sign-in this computer refreshes."""

    def __init__(self, folder):
        self.config = {"checkpoint_dir": folder}
        self.x25519 = X25519PrivateKey.generate()
        self.grant = {"token": {"refresh_token": OLD}, "fields": {"client_secret": "fictional-secret-9"}}
        self.shared = {"company_id": "fictional-company-3", "scope": "contacts.readonly", "provider": "gohighlevel"}
        self.static = {"client_id": "fictional-client-4"}
        self.checkpoint = SimpleNamespace(objects={"g1": {"revision": 3}, "o1": {"revision": 2}})
        self.present, self.published = True, []

    def _identity(self):
        return SimpleNamespace(x25519=self.x25519)

    def open(self):
        return self

    def get_record(self, entry, group=None):
        return dict(self.static)

    def signin(self):
        return oauth_ops.SignIn(ENTRY, FIELD, "o1", "g1", ("alice", "laptop"), True, "gohighlevel", "personal", "r1") \
            if self.present else None

    def publish(self, answer, operation):
        self.grant = {**self.grant, "token": {"refresh_token": answer["refresh_token"]}}
        self.checkpoint.objects["g1"]["revision"] += 1
        self.published.append(operation)


class StubRelay:
    """Relay 0.8.0's handover surface (H4, V1): operation rows, idempotent put, rotation-gated advance."""

    def __init__(self, mode="passed"):
        self.key = X25519PrivateKey.generate()
        self.mode, self.rows, self.ops, self.calls, self.state = mode, {}, {}, [], "ok"
        self.held, self.unreachable_once = {}, set()

    def admin(self, action, args):
        self.calls.append((action, dict(args)))
        if action in self.unreachable_once:
            self.unreachable_once.discard(action)
            self._do(action, args)
            raise RelayUnreachable("no answer (fictional)")
        return self._do(action, args)

    def _do(self, action, args):
        if action == "status":
            return {"state": self.state, "version": "0.8.0", "credentials": [dict(r) for r in self.rows.values()],
                    "operations": [dict(o) for o in self.ops.values() if o["outcome"] in OPEN
                                   and (self.rows.get(o["credential"]) or {}).get("state") != "serving"]}
        if action == "put":
            return self._put(args)
        row = self.rows.get(args["credential"])
        if action == "advance":
            if args["condition"] != {k: row[k] for k in ("cid", "incarnation", "revision")}:
                raise RelayRefused("condition-changed", "fictional")
            if args["to"] == "pending-delete":
                op = self.ops.get(args.get("operation"))
                if op is None or (op["outcome"], op["rotated"]) != ("passed", True):
                    raise RelayRefused("not-rotated", "fictional")
            row["state"] = args["to"]
            return {"state": args["to"]}
        if action == "test":
            op = self.ops[args["operation"]]
            op["outcome"], row["state"] = "passed", "pending-revoke"
            return {"test": "passed", "state": "pending-revoke"}
        raise AssertionError(action)

    def _put(self, args):
        name = args["credential"]
        if "operation" not in args:  # a recovery's client material
            fields = envelope.open_(self.key, name, 1, args["envelope"], CID)
            self.held[name] = fields
            self.rows[name] = {"name": name, "cid": CID, "incarnation": 1, "revision": 1, "state": "pending-test"}
            return {"test": "not run: fields missing", "state": "pending-test"}
        op = self.ops.get(args["operation"])
        if op is not None:
            if op["digest"] != args["digest"]:
                raise RelayRefused("operation-conflict", "fictional")
            return dict(op)
        op = {"operation": args["operation"], "credential": name, "cid": args["cid"], "digest": args["digest"],
              "stage": "settled", "rotated": False, "rotated_revision": None, "code": None, "incarnation": 1,
              "outcome": None, "state": None}
        self.ops[args["operation"]] = op
        if self.mode == "refused" or name in self.rows:
            op.update(outcome="refused", code="credential-held")
            return dict(op)
        self.held[name] = envelope.open_(self.key, name, 1, args["envelope"], args["cid"])
        if self.mode == "failed-deleted":
            op["outcome"] = "failed-deleted"
            return dict(op)
        self.rows[name] = {"name": name, "cid": args["cid"], "incarnation": 1, "revision": 2, "state": "pending-test"}
        rotated = self.mode in ("passed", "failed-rotated")
        op.update(rotated=rotated, rotated_revision=2 if rotated else None, outcome=self.mode)
        if self.mode == "passed":
            self.rows[name]["state"] = "pending-revoke"
        op["state"] = self.rows[name]["state"]
        return dict(op)


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.store = FakeStore(self.tmp.name)
        self.relay = StubRelay()
        self.retired, self.on_github = [], True
        self.journal = Journal(self.tmp.name, self.store.x25519)
        self.records = hr.HandoverRecord(self.tmp.name, self.store.x25519, self.journal)
        store = self.store
        for name, fake in (("find", lambda s, e, f, g=None: store.signin()),
                           ("read_shared", lambda s, si: dict(store.shared)),
                           ("read_grant", lambda s, si: dict(store.grant)),
                           ("publish", lambda s, si, answer, op: store.publish(answer, op)),
                           ("is_published", lambda s, si, op, answer: op in store.published)):
            patcher = mock.patch.object(oauth_ops, name, fake)
            patcher.start()
            self.addCleanup(patcher.stop)

    def hooks(self, provider="highlevel"):
        def retire(record):
            self.retired.append(record["operation"])
            return self.on_github
        return handover.Hooks(store=self.store, admin=self.relay.admin, relay_public=self.relay.key.public_key(),
                              relay_key="relay-key-1", cid=CID, provider=provider, retire=retire,
                              journal=self.journal, records=self.records)

    @property
    def key(self):
        return self.store.signin().journal_key

    def puts(self):
        return [a for action, a in self.relay.calls if action == "put"]


class PayloadTests(Base):
    def test_the_highlevel_payload_is_what_relay_move_built(self):
        fields = payload.build(self.store, self.store.signin(), "highlevel")
        self.assertEqual(fields, {"client_id": "fictional-client-4", "client_secret": "fictional-secret-9",
                                  "refresh_token": OLD, "company_id": "fictional-company-3",
                                  "scope": "contacts.readonly", "redirect_uri": payload.DEFAULT_REDIRECT})
        self.assertEqual(payload.digest(fields), payload.digest(dict(reversed(list(fields.items())))))
        self.assertRegex(payload.digest(fields), r"^[0-9a-f]{64}$")
        self.assertNotIn("refresh_token", payload.client_fields(fields))

    def test_a_missing_or_disallowed_field_is_named_and_nothing_is_fenced(self):
        self.store.shared.pop("company_id")
        with self.assertRaisesRegex(SecretStoreError, "lacks company_id"):
            handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        self.assertFalse(self.journal.disabled(self.key))
        self.assertIsNone(self.records.read(self.key))
        self.assertEqual(self.puts(), [])
        with self.assertRaisesRegex(SecretStoreError, "does not take the field user_token"):
            payload.check_put("highlevel", {"client_id": "a", "client_secret": "b", "refresh_token": "c",
                                            "company_id": "d", "user_token": "e"})

    def test_a_provider_that_keeps_its_refresh_token_is_refused_at_step_0(self):
        for provider in ("google-ads", "google-workspace"):
            with self.assertRaises(SecretStoreError) as caught:
                handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks(provider))
            self.assertEqual(str(caught.exception), payload.KEEPS_TOKEN)
        self.assertFalse(self.journal.disabled(self.key))
        self.assertEqual(self.relay.calls, [])

    def test_an_envelope_bound_to_one_cid_opens_under_no_other(self):
        sealed = envelope.seal(self.relay.key.public_key(), CREDENTIAL, 1, {"a": "b"}, CID)
        self.assertEqual(envelope.open_(self.relay.key, CREDENTIAL, 1, sealed, CID), {"a": "b"})
        for other in ("c-fictional0002", None):
            with self.assertRaises(Exception):
                envelope.open_(self.relay.key, CREDENTIAL, 1, sealed, other)


class RecordTests(Base):
    def record(self):
        source = {"repository": "r1", "group": "personal", "entry": ENTRY, "field": FIELD, "grant_revision": 3,
                  "shared_revision": 2}
        return hr.new(self.key, "0123456789abcdef", CID, source, {"relay": "k", "name": CREDENTIAL, "revision": 1})

    def test_a_record_is_sealed_to_this_computer_and_reads_back(self):
        written = self.records.write(self.key, self.record())
        self.assertEqual(self.records.read(self.key), written)
        self.assertNotIn(CID, self.records.path(self.key).read_text("utf-8"))
        self.assertEqual([r["operation"] for r in self.records.all()], ["0123456789abcdef"])
        with self.assertRaises(SecretStoreError):
            hr.HandoverRecord(self.tmp.name, X25519PrivateKey.generate()).read(self.key)

    def test_a_malformed_record_is_refused(self):
        for bad in ({"state": "half"}, {"operation": "xyz"}, {"state": "sealed"}, {"extra": 1}):
            with self.assertRaises(SecretStoreError):
                hr.check({**self.record(), **bad})

    def test_the_record_shares_the_journal_lock(self):
        self.journal.lock_timeout = 0.2
        with self.records.lock(self.key):
            with self.assertRaisesRegex(SecretStoreError, "holds its lock"):
                with self.journal.lock(self.key):
                    pass


class RunTests(Base):
    def test_a_handover_runs_to_the_end_with_one_refresher(self):
        result = handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        self.assertEqual(result.state, "finished")
        self.assertEqual(self.relay.rows[CREDENTIAL]["state"], "serving")
        self.assertTrue(self.journal.disabled(self.key))
        self.assertIsNone(self.records.read(self.key))
        self.assertEqual(self.relay.held[CREDENTIAL]["refresh_token"], OLD)
        (put,) = self.puts()
        self.assertEqual((put["operation"], put["cid"], put["source_revision"]), (result.operation, CID, 3))
        self.assertEqual(self.retired, [result.operation])
        advances = [a for action, a in self.relay.calls if action == "advance"]
        self.assertEqual([(a["to"], "operation" in a) for a in advances],
                         [("pending-delete", True), ("serving", False)])

    def test_an_answered_journal_is_published_before_the_seal(self):
        self.journal.write(self.key, {"operation": "op-answered", "entry": self.key, "revision": 3,
                                      "state": "answered", "answer": {"refresh_token": NEW}})
        handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        self.assertEqual(self.store.published, ["op-answered"])
        self.assertEqual(self.relay.held[CREDENTIAL]["refresh_token"], NEW)
        self.assertEqual(self.puts()[0]["source_revision"], 4)

    def test_a_calling_journal_refuses_and_nothing_is_fenced(self):
        self.journal.write(self.key, {"operation": "op-calling", "entry": self.key, "revision": 3, "state": "calling"})
        with self.assertRaisesRegex(SecretStoreError, "uncertain refresh; run replace-signin or wait"):
            handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        self.assertFalse(self.journal.disabled(self.key))
        self.assertIsNone(self.records.read(self.key))

    def test_a_relay_not_ok_disables_every_step(self):
        self.relay.state = "migration-incomplete"
        with self.assertRaisesRegex(SecretStoreError, "migration-incomplete"):
            handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        self.assertFalse(self.journal.disabled(self.key))

    def test_an_open_handover_refuses_a_second(self):
        self.relay.unreachable_once.add("put")
        handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        with self.assertRaisesRegex(SecretStoreError, "is open \\(sent"):
            handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())

    def test_never_stored_unfences_and_abandons(self):
        self.relay.mode = "refused"
        result = handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        self.assertEqual(result.state, "abandoned")
        self.assertFalse(self.journal.disabled(self.key))
        self.assertEqual(self.records.read(self.key)["state"], "abandoned")


class ResumeTests(Base):
    def test_no_answer_then_resume_retries_the_same_operation_and_digest(self):
        self.relay.unreachable_once.add("put")
        first = handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        self.assertEqual(first.state, "sent")
        record = self.records.read(self.key)
        result = handover.resume(record, self.hooks())
        self.assertEqual(result.state, "finished")
        one, two = self.puts()
        same = ("operation", "digest", "envelope")
        self.assertEqual([one[k] for k in same], [two[k] for k in same])
        self.assertEqual(len(self.relay.ops), 1)

    def test_resume_of_sealed_with_the_flag_cleared_and_the_grant_moved_starts_again(self):
        hooks = self.hooks()
        with mock.patch.object(handover, "_send", lambda h, r: handover.Result(r["state"], "stopped", r["operation"])):
            stopped = handover.run(CREDENTIAL, ENTRY, FIELD, hooks)
        record = self.records.read(self.key)
        self.assertEqual(record["state"], "sealed")
        self.records.unfence(self.key)
        self.store.publish({"refresh_token": NEW}, "op-elsewhere")  # the source refreshed meanwhile
        result = handover.resume(record, hooks)
        self.assertEqual(result.state, "finished")
        self.assertNotEqual(result.operation, stopped.operation)
        self.assertEqual([p["operation"] for p in self.puts()], [result.operation])
        self.assertEqual(self.relay.held[CREDENTIAL]["refresh_token"], NEW)
        self.assertTrue(self.journal.disabled(self.key))

    def test_resume_of_sent_with_the_grant_moved_goes_to_recovery_without_sending(self):
        self.relay.unreachable_once.add("put")
        handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        self.records.unfence(self.key)
        self.store.publish({"refresh_token": NEW}, "op-elsewhere")
        result = handover.resume(self.records.read(self.key), self.hooks())
        self.assertEqual(result.state, "recovery")
        self.assertEqual(len(self.puts()), 1)
        self.assertTrue(self.journal.disabled(self.key))

    def test_uncertain_goes_to_recovery_with_the_source_fenced(self):
        self.relay.mode = "uncertain"
        result = handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        self.assertEqual(result.state, "recovery")
        self.assertIn("relay-connect", result.message)
        self.assertTrue(self.journal.disabled(self.key))
        self.assertEqual(len(self.puts()), 1)  # the row is kept: nothing restaged, the token never sent again

    def test_failed_deleted_restages_the_client_material_only(self):
        self.relay.mode = "failed-deleted"
        result = handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        self.assertEqual(result.state, "recovery")
        self.assertNotIn("refresh_token", self.relay.held[CREDENTIAL])
        self.assertEqual(self.relay.held[CREDENTIAL]["client_id"], "fictional-client-4")
        self.assertNotIn("operation", self.puts()[-1])
        again = handover.resume(self.records.read(self.key), self.hooks())
        self.assertEqual((again.state, len(self.puts())), ("recovery", 2))

    def test_a_failed_rotated_test_is_retested_and_the_handover_finishes(self):
        self.relay.mode = "failed-rotated"
        result = handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        self.assertEqual(result.state, "finished")
        tests = [a for action, a in self.relay.calls if action == "test"]
        self.assertEqual(tests[0]["operation"], result.operation)
        self.assertEqual(self.relay.rows[CREDENTIAL]["state"], "serving")

    def test_a_retire_not_on_github_is_resumed_until_it_is(self):
        self.on_github = False
        result = handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        self.assertEqual(result.state, "retire-committed")
        self.on_github = True
        again = handover.resume(self.records.read(self.key), self.hooks())
        self.assertEqual(again.state, "finished")
        self.assertEqual(len(self.puts()), 1)
        self.assertEqual(self.retired, [result.operation] * 2)
        self.assertIsNone(self.records.read(self.key))


if __name__ == "__main__":
    unittest.main()
