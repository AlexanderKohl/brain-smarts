"""Stage 3 packet 3B (design credential-admin-stage-3.md, V, V1, F and T): moves between homes with
their operation record, retirement as the Stage 2 administrator transaction, the V1 conditions on every
relay mutation, and a static move's retire resumable after a crash. The stores and the relay are
stand-ins, except RealStoreRetire, which retires an entry of a real personal store. Every value is
fictional."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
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

from secret_store import SecretStoreError, delete_ops, move, request  # noqa: E402
from team_relay.client import RelayRefused  # noqa: E402

NAME, CRED, CID = "api-demo", "demo-relay", "c-fictional0002"
VALUES, KINDS = {"api_key": "fictional-key-1"}, {"api_key": "text"}


class FakePolicy:
    def __init__(self):
        self.doc, self.schema, self.repository = {"assignments": {}, "retired": {}}, 2, "r1"

    def credential_of(self, oid):
        return "c-" + oid if oid in self.doc["assignments"] else None


class FakeStore:
    """A store as move and delete_ops.retire read it: static entries by name, ids retired by _write."""

    def __init__(self, folder, team=False, admin=True, person="alice"):
        self.team, self.admin, self.person = team, admin, person
        self.config = {"checkpoint_dir": folder}
        self.policy, self.checkpoint = FakePolicy(), SimpleNamespace(objects={})
        self.names, self.values, self.fail_push, self.writes, self.counter = {}, {}, 0, 0, 0
        self.corrupt = False

    def open(self):
        return self

    def _identity(self):
        return SimpleNamespace(person=self.person, ed25519=None)

    def add(self, name, values, kind="static"):
        self.counter += 1
        oid = f"{'t' if self.team else 'p'}{self.counter}"
        self.names[name], self.values[oid] = oid, (dict(values), kind)
        self.policy.doc["assignments"][oid] = {"kind": kind}
        self.checkpoint.objects[oid] = {"revision": 1}
        return oid

    def _index(self, group=None):
        return dict(self.names)

    def get_typed(self, name, group=None):
        values, kind = self.values[self.names[name]]
        if kind != "static":
            raise SecretStoreError(f"entry {name} is not a plain entry")
        return dict(values), {k: "text" for k in values}

    def put_entry(self, name, values, field_kinds=None, group=None):
        self.writes += 1
        self.add(name, {k: v + "-x" for k, v in values.items()} if self.corrupt else values)

    def _write(self, build):
        files, _message = build()
        self.writes += 1
        if self.fail_push:
            self.fail_push -= 1
            raise SecretStoreError("push did not complete; the change is committed locally but not synced")
        self.gone(files["oid"])

    def gone(self, oid):
        del self.policy.doc["assignments"][oid]
        self.policy.doc["retired"][oid] = "h"
        self.names = {n: o for n, o in self.names.items() if o != oid}


class StubRelay:
    """Relay 0.8.0's admin surface for a static credential: rows with cid, incarnation and revision;
    advance, test and delete refused unless the condition equals the row at that moment (V1)."""

    def __init__(self, records):
        self.rows, self.grants, self.calls, self.state, self.records = {}, [], [], "ok", records
        self.refuse_advance, self.test_passes = None, True

    def admin(self, action, args):
        self.calls.append((action, json.loads(json.dumps(args))))
        row = self.rows.get(args.get("credential"))
        if action == "status":
            return {"state": self.state, "version": "0.8.0", "credentials": [dict(r) for r in self.rows.values()],
                    "grants": [dict(g) for g in self.grants]}
        if "condition" in args and (row is None or {k: row[k] for k in ("cid", "incarnation", "revision")}
                                    != args["condition"]):
            raise RelayRefused("condition-changed", "fictional")
        if action == "put":
            name = args["credential"]
            self.rows[name] = {"name": name, "cid": self.records[name]["cid"], "incarnation": 1, "revision": 1,
                               "state": "pending-revoke" if self.test_passes else "pending-test"}
            return {"test": "passed" if self.test_passes else "failed", "state": self.rows[name]["state"]}
        if action == "test":
            row["state"] = "pending-revoke"
            return {"test": "passed", "state": "pending-revoke"}
        if action == "advance":
            if self.refuse_advance:
                raise RelayRefused(self.refuse_advance, "fictional")
            row["state"], row["revision"] = args["to"], row["revision"] + 1  # a moved revision each step
            return {"state": args["to"]}
        if action == "delete":
            grants = sorted((g["person"], g["incarnation"], g["revision"]) for g in self.grants
                            if g["credential"] == args["credential"])
            if sorted((g["person"], g["incarnation"], g["revision"]) for g in args["grants"]) != grants:
                raise RelayRefused("condition-changed", "fictional")
            del self.rows[args["credential"]]
            return {"deleted": args["credential"]}
        raise AssertionError(action)


class MoveCase(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.folder = Path(tmp.name)
        self.personal = FakeStore(self.folder)
        self.team = FakeStore(self.folder / "team", team=True)
        self.records = {CRED: {"cid": CID, "provider": "static-demo"}}
        self.relay = StubRelay(self.records)
        self.homes = move.Homes(personal=self.personal, team=self.team, admin=self.relay.admin,
                                relay_public=X25519PrivateKey.generate().public_key(), records=self.records)
        for patcher in (mock.patch.object(delete_ops, "_is_admin", side_effect=lambda store: store.admin),
                        mock.patch.object(delete_ops, "build_retire",
                                          side_effect=lambda p, e, i, oid, s, o=None: ({"oid": oid}, "policy"))):
            patcher.start()
            self.addCleanup(patcher.stop)

    def ops(self):
        return self.homes.operations.all()


class VaultMoves(MoveCase):
    def test_personal_to_team_copies_verifies_and_retires(self):
        source = self.personal.add(NAME, VALUES)
        result = move.to_team(self.homes, NAME)
        self.assertEqual(result.stage, "finished")
        self.assertEqual(self.team.get_typed(NAME)[0], VALUES)
        self.assertIn(source, self.personal.policy.doc["retired"])
        (op,) = self.ops()
        self.assertEqual((op["stage"], op["source"]["id"], op["destination"]["home"]), ("finished", source, "team"))
        self.assertNotIn("fictional-key-1", self.homes.operations.path.read_text("utf-8"))  # never a value

    def test_source_survives_an_unverified_destination(self):
        source = self.personal.add(NAME, VALUES)
        self.team.corrupt = True
        result = move.to_team(self.homes, NAME)
        self.assertEqual(result.stage, "copied")
        self.assertTrue(delete_ops.live(self.personal.policy, source))
        self.assertEqual(move.drop(result.operation, self.homes).stage, "dropped")
        self.assertNotIn(NAME, self.team.names)
        self.assertTrue(delete_ops.live(self.personal.policy, source))

    def test_team_to_personal_says_others_may_hold_it_and_offers_rotation(self):
        self.team.add(NAME, VALUES)
        result = move.to_personal(self.homes, NAME)
        self.assertEqual(result.stage, "finished")
        self.assertIn(move.PRIVACY_NOTE, result.message)
        self.assertTrue(self.ops()[0]["rotate"])

    def test_a_members_retire_is_one_delete_request_until_an_administrator_approves(self):
        self.team.admin = False
        source = self.team.add(NAME, VALUES)
        made = []
        with mock.patch.object(request, "make", side_effect=lambda *a, **k: made.append(k) or "requests/"
                               "00000000000000aa.request.json"), \
                mock.patch.object(request, "_existing", side_effect=lambda store, rid: [rid] if made else []):
            first = move.to_personal(self.homes, NAME)
            self.assertEqual((first.stage, len(made)), ("retire-committed", 1))
            self.assertEqual(self.ops()[0]["request"], "00000000000000aa")
            self.assertEqual(move.resume(first.operation, self.homes).stage, "retire-committed")
            self.assertEqual(len(made), 1)  # a retry never writes a second request
            self.assertEqual(made[0]["cid"], "c-" + source)
            self.team.gone(source)  # the administrator's approval commit
            self.assertEqual(move.resume(first.operation, self.homes).stage, "finished")

    def test_static_move_killed_before_the_retire_is_pushed_resumes_until_the_source_is_gone(self):
        """Paper check 10: the destination is on GitHub, the retire's push is refused; restart retries."""
        source = self.personal.add(NAME, VALUES)
        self.personal.fail_push = 2
        result = move.to_team(self.homes, NAME)
        self.assertEqual(result.stage, "retire-committed")
        self.assertTrue(delete_ops.live(self.personal.policy, source))
        self.assertEqual([o["operation"] for o in self.homes.operations.open()], [result.operation])
        self.assertEqual(move.resume(result.operation, self.homes).stage, "retire-committed")
        done = move.resume(result.operation, self.homes)
        self.assertEqual(done.stage, "finished")
        self.assertFalse(delete_ops.live(self.personal.policy, source))
        self.assertEqual(self.homes.operations.open(), [])
        self.assertEqual(self.team.writes, 1)  # the copy was written once

    def test_a_restart_after_retire_committed_finds_the_tombstone_and_only_advances(self):
        source = self.personal.add(NAME, VALUES)
        self.personal.fail_push = 1
        result = move.to_team(self.homes, NAME)
        self.personal.gone(source)  # the push had landed; only the acknowledgement was lost
        writes = self.personal.writes
        self.assertEqual(move.resume(result.operation, self.homes).stage, "finished")
        self.assertEqual(self.personal.writes, writes)

    def test_finished_only_when_the_source_no_longer_resolves(self):
        source = self.personal.add(NAME, VALUES)
        self.personal.fail_push = 1
        record = self.homes.ready().operations.read(move.to_team(self.homes, NAME).operation)
        record = self.homes.operations.write({**record, "stage": "retire-on-GitHub"})
        self.assertEqual(move.resume(record["operation"], self.homes).stage, "retire-committed")
        self.assertTrue(delete_ops.live(self.personal.policy, source))

    def test_a_copy_lost_before_verified_is_written_again_on_resume(self):
        self.personal.add(NAME, VALUES)
        with mock.patch.object(move, "_copy", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                move.to_team(self.homes, NAME)
        (op,) = self.ops()
        self.assertEqual(op["stage"], "copied")
        self.assertEqual(move.resume(op["operation"], self.homes).stage, "finished")
        self.assertEqual(self.team.writes, 1)

    def test_refusals_change_nothing(self):
        self.personal.add(NAME, VALUES)
        self.personal.add("ghl", {"token": "x"}, kind="oauth")
        with self.assertRaisesRegex(SecretStoreError, "handed over"):
            move.to_team(self.homes, "ghl")
        self.team.add(NAME, VALUES)
        with self.assertRaisesRegex(SecretStoreError, "already holds"):
            move.to_team(self.homes, NAME)
        with self.assertRaisesRegex(SecretStoreError, "starts from"):
            move.to_team(self.homes, NAME, source="team")
        self.relay.state = "migration-incomplete"
        with self.assertRaisesRegex(SecretStoreError, "migration-incomplete"):
            move.to_personal(self.homes, "other", source="relay", values=VALUES)
        self.assertEqual(self.ops(), [])


class RelayMoves(MoveCase):
    def test_vault_to_relay_sends_conditions_read_at_each_step_then_retires(self):
        source = self.personal.add(NAME, VALUES)
        result = move.to_relay(self.homes, NAME, CRED, private=False)
        self.assertEqual(result.stage, "finished")
        self.assertEqual(self.relay.rows[CRED]["state"], "serving")
        advances = [a for action, a in self.relay.calls if action == "advance"]
        self.assertEqual([(a["to"], a["condition"]["revision"]) for a in advances],
                         [("pending-delete", 1), ("serving", 2)])  # the revision read at that step
        self.assertFalse(delete_ops.live(self.personal.policy, source))

    def test_the_source_stays_until_serving(self):
        source = self.personal.add(NAME, VALUES)
        self.relay.refuse_advance = "not-admin"
        result = move.to_relay(self.homes, NAME, CRED, private=False)
        self.assertEqual(result.stage, "verified")
        self.assertTrue(delete_ops.live(self.personal.policy, source))
        self.relay.refuse_advance = None
        self.assertEqual(move.resume(result.operation, self.homes).stage, "finished")

    def test_a_failed_test_keeps_the_source_and_a_resume_retests_with_the_condition(self):
        source = self.personal.add(NAME, VALUES)
        self.relay.test_passes = False
        result = move.to_relay(self.homes, NAME, CRED, private=False)
        self.assertEqual(result.stage, "copied")
        self.assertTrue(delete_ops.live(self.personal.policy, source))
        self.assertEqual(move.resume(result.operation, self.homes).stage, "finished")
        test = next(a for action, a in self.relay.calls if action == "test")
        self.assertEqual(test["condition"], {"cid": CID, "incarnation": 1, "revision": 1})

    def test_private_needs_a_private_record_owned_by_this_person_and_the_personal_vault(self):
        self.personal.add(NAME, VALUES)
        self.team.add(NAME, VALUES)
        with self.assertRaisesRegex(SecretStoreError, "not private"):
            move.to_relay(self.homes, NAME, CRED, private=True)
        self.records[CRED].update(private=True, owner="bob")
        with self.assertRaisesRegex(SecretStoreError, "not yours"):
            move.to_relay(self.homes, NAME, CRED, private=True)
        with self.assertRaisesRegex(SecretStoreError, "personal vault"):
            move.to_relay(self.homes, NAME, CRED, private=True, source="team")
        with self.assertRaisesRegex(SecretStoreError, "is private"):
            move.to_relay(self.homes, NAME, CRED, private=False)
        self.records[CRED]["owner"] = "alice"
        result = move.to_relay(self.homes, NAME, CRED, private=True)
        self.assertEqual(result.stage, "finished")
        self.assertTrue(self.ops()[0]["private"])

    def test_relay_to_team_is_a_fresh_credential_then_a_conditional_delete(self):
        self.relay.rows[CRED] = {"name": CRED, "cid": CID, "incarnation": 3, "revision": 5, "state": "serving"}
        self.relay.grants = [{"credential": CRED, "person": "bob", "incarnation": 1, "revision": 2}]
        with self.assertRaisesRegex(SecretStoreError, "afresh"):
            move.to_team(self.homes, CRED, source="relay")
        tested = []
        self.homes.test = lambda home, name: tested.append((home, name)) or True
        result = move.to_team(self.homes, CRED, source="relay", values=VALUES)
        self.assertEqual(result.stage, "finished")
        self.assertEqual(tested, [("team", CRED)])
        delete = next(a for action, a in self.relay.calls if action == "delete")
        self.assertEqual(delete["condition"], {"cid": CID, "incarnation": 3, "revision": 5})
        self.assertEqual(delete["grants"], [{"person": "bob", "incarnation": 1, "revision": 2}])
        self.assertNotIn(CRED, self.relay.rows)

    def test_a_failed_test_through_the_new_home_keeps_the_relay_row(self):
        self.relay.rows[CRED] = {"name": CRED, "cid": CID, "incarnation": 1, "revision": 1, "state": "serving"}
        self.homes.test = lambda home, name: False
        result = move.to_personal(self.homes, CRED, source="relay", values=VALUES)
        self.assertEqual(result.stage, "copied")
        self.assertIn(CRED, self.relay.rows)

    def test_a_shared_signin_cannot_leave_the_relay(self):
        self.relay.rows[CRED] = {"name": CRED, "cid": CID, "incarnation": 1, "revision": 1, "state": "serving"}
        self.records[CRED]["per_person"] = True
        self.homes.test = lambda home, name: True
        with self.assertRaisesRegex(SecretStoreError, "shared sign-in"):
            move.to_team(self.homes, CRED, source="relay", values=VALUES)


class HandoverRetire(MoveCase):
    def record(self, oid):
        return {"operation": "0123456789abcdef", "key": f"ghl#oauth_token_json @ r1/{oid}",
                "source": {"repository": "r1"}}

    def test_true_once_on_github_and_safe_to_call_again(self):
        grant = self.team.add("ghl", {"t": "x"}, kind="grant")
        retire = move.handover_retire(self.team, self.homes.ready().operations)
        self.assertTrue(retire(self.record(grant)))
        writes = self.team.writes
        self.assertTrue(retire(self.record(grant)))
        self.assertEqual(self.team.writes, writes)

    def test_a_members_retire_writes_one_request(self):
        self.team.admin = False
        grant = self.team.add("ghl", {"t": "x"}, kind="grant")
        retire = move.handover_retire(self.team, self.homes.ready().operations)
        made = []
        with mock.patch.object(request, "make", side_effect=lambda *a, **k: made.append(1) or
                               "requests/00000000000000bb.request.json"), \
                mock.patch.object(request, "_existing", side_effect=lambda store, rid: [rid] if made else []):
            self.assertFalse(retire(self.record(grant)))
            self.assertFalse(retire(self.record(grant)))
        self.assertEqual(len(made), 1)

    def test_another_repository_is_refused(self):
        grant = self.team.add("ghl", {"t": "x"}, kind="grant")
        retire = move.handover_retire(self.team, self.homes.ready().operations)
        with self.assertRaisesRegex(SecretStoreError, "another repository"):
            retire({**self.record(grant), "source": {"repository": "r2"}})


class OperationRecords(MoveCase):
    def test_a_malformed_file_or_record_is_refused(self):
        ops = self.homes.ready().operations
        ops.path.write_text("{not json", "utf-8")
        with self.assertRaises(SecretStoreError):
            ops.all()
        with self.assertRaises(SecretStoreError):
            move.check({"type": "move"})

    def test_open_lists_unfinished_moves_oldest_first(self):
        self.personal.add("a", VALUES)
        self.personal.add("b", VALUES)
        self.personal.fail_push = 1
        first = move.to_team(self.homes, "a")
        second = move.to_team(self.homes, "b")
        self.assertEqual((first.stage, second.stage), ("retire-committed", "finished"))
        self.assertEqual([o["operation"] for o in self.homes.operations.open()], [first.operation])


class RealStoreRetire(unittest.TestCase):
    """delete_ops.retire on a real personal store: one commit, the id retired, a second call writes
    nothing, and the other computer sees the id gone."""

    @classmethod
    def setUpClass(cls):
        import test_secret_store_broker as broker
        broker.setUpModule()
        cls.addClassCleanup(broker.tearDownModule)
        cls.broker = broker

    def test_retire_by_object_id(self):
        fixture = self.broker.StoreFixture("run")
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        a = fixture.a
        a.put_entry(NAME, VALUES)
        oid = a._index()[NAME]
        before = len(list(a.repo.commits()))
        self.assertEqual(delete_ops.retire(a, oid).state, "on-github")
        self.assertEqual(len(list(a.repo.commits())), before + 1)
        self.assertIn(oid, a.policy.doc["retired"])
        self.assertNotIn(NAME, a._index())
        self.assertEqual(delete_ops.retire(a, oid).state, "on-github")
        self.assertEqual(len(list(a.repo.commits())), before + 1)
        self.assertFalse(delete_ops.live(fixture.b.open().policy, oid))


if __name__ == "__main__":
    unittest.main()
