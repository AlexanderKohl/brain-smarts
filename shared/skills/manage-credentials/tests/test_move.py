"""Stage 3 moves (design credential-admin-stage-3.md, V, V1, F and T), beyond packet 3B's own tests
(test_stage3_move_unit.py, whose stand-ins this file uses): the source survives an unverified relay
destination, which a drop removes by its condition; a verified move cannot be dropped; a member's copy
into the team vault is one register request until an administrator approves it; retirement is the
administrator transaction keyed by the recorded object id; a team-to-personal move alone carries the
privacy note and the rotation offer; a move off the relay retires the source row by its condition read
at that step, and is finished only when no row with the source's cid is left. Every value is fictional."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_stage3_move_unit import CID, CRED, NAME, VALUES, MoveCase  # noqa: E402

from secret_store import SecretStoreError, delete_ops, move, request  # noqa: E402
from team_relay.client import RelayRefused  # noqa: E402


class Sources(MoveCase):
    def test_an_unverified_relay_destination_keeps_the_source_and_a_drop_deletes_it_by_condition(self):
        source = self.personal.add(NAME, VALUES)
        self.relay.test_passes = False
        result = move.to_relay(self.homes, NAME, CRED, private=False)
        self.assertEqual(result.stage, "copied")
        self.assertIn("the source is kept", result.message)
        self.assertTrue(delete_ops.live(self.personal.policy, source))
        self.assertEqual(move.drop(result.operation, self.homes).stage, "dropped")
        delete = next(a for action, a in self.relay.calls if action == "delete")
        self.assertEqual(delete["condition"], {"cid": CID, "incarnation": 1, "revision": 1})
        self.assertNotIn(CRED, self.relay.rows)
        self.assertTrue(delete_ops.live(self.personal.policy, source))
        self.assertEqual(self.homes.operations.open(), [])

    def test_a_verified_move_is_not_dropped(self):
        self.personal.add(NAME, VALUES)
        self.relay.refuse_advance = "not-admin"
        result = move.to_relay(self.homes, NAME, CRED, private=False)
        self.assertEqual(result.stage, "verified")
        with self.assertRaisesRegex(SecretStoreError, "only a move that never verified is dropped"):
            move.drop(result.operation, self.homes)
        self.assertIn(CRED, self.relay.rows)


class Retirement(MoveCase):
    def test_a_members_copy_to_the_team_is_one_register_request_until_approved(self):
        self.team.admin = False
        source = self.personal.add(NAME, VALUES)
        made, approved = [], []
        with mock.patch.object(request, "make", side_effect=lambda store, action, payload, **k: made.append(
                (action, payload, k["values"])) or "requests/00000000000000cc.request.json"), \
                mock.patch.object(request, "_existing", side_effect=lambda store, rid: [] if approved else [rid]):
            first = move.to_team(self.homes, NAME)
            self.assertEqual(first.stage, "copied")
            self.assertEqual(made, [("register", {"name": NAME, "kind": "static"}, VALUES)])
            self.assertEqual(move.resume(first.operation, self.homes).stage, "copied")  # waits; no second request
            self.assertEqual(len(made), 1)
            self.assertTrue(delete_ops.live(self.personal.policy, source))
            self.team.add(NAME, VALUES)  # the administrator's approval commit
            approved.append(True)
            done = move.resume(first.operation, self.homes)
        self.assertEqual(done.stage, "finished")
        self.assertFalse(delete_ops.live(self.personal.policy, source))
        self.assertEqual(self.team.writes, 0)  # the member never wrote the team vault itself

    def test_retirement_is_the_administrator_transaction_by_the_recorded_object_id(self):
        source = self.personal.add(NAME, VALUES)
        with mock.patch.object(delete_ops, "retire", wraps=delete_ops.retire) as retire:
            self.assertEqual(move.to_team(self.homes, NAME).stage, "finished")
        ((store, oid, request_id), _kw), = [(c.args, c.kwargs) for c in retire.call_args_list]
        self.assertEqual((store, oid, request_id), (self.personal, source, None))
        self.assertEqual(self.personal.writes, 1)  # one commit: the tombstone through _write

    def test_only_a_team_to_personal_move_carries_the_privacy_note(self):
        self.personal.add(NAME, VALUES)
        there = move.to_team(self.homes, NAME)
        self.team.add("shared", VALUES)
        back = move.to_personal(self.homes, "shared")
        self.assertIn(move.PRIVACY_NOTE, back.message)
        rotate = {o["operation"]: o["rotate"] for o in self.ops()}
        self.assertEqual((rotate[there.operation], rotate[back.operation]), (False, True))
        self.assertNotIn(move.PRIVACY_NOTE, there.message)


class OffTheRelay(MoveCase):
    def setUp(self):
        super().setUp()
        self.relay.rows[CRED] = {"name": CRED, "cid": CID, "incarnation": 2, "revision": 4, "state": "serving"}
        self.homes.test = lambda home, name: True
        self.refuse_delete = []
        admin = self.relay.admin

        def gated(action, args):
            if action == "delete" and self.refuse_delete:
                self.relay.calls.append((action, dict(args)))
                raise RelayRefused(self.refuse_delete.pop(), "fictional")
            return admin(action, args)
        self.homes.admin = gated

    def test_the_source_row_is_retired_by_the_condition_read_at_that_step(self):
        self.refuse_delete.append("condition-changed")
        first = move.to_personal(self.homes, CRED, source="relay", values=VALUES)
        self.assertEqual(first.stage, "retire-committed")
        self.assertIn("refused to delete", first.message)
        self.assertIn(CRED, self.relay.rows)
        self.relay.rows[CRED]["incarnation"] = 3  # the row the refusal reported, as relay-status now shows it
        self.assertEqual(move.resume(first.operation, self.homes).stage, "finished")
        deletes = [a["condition"] for action, a in self.relay.calls if action == "delete"]
        self.assertEqual(deletes, [{"cid": CID, "incarnation": 2, "revision": 4},
                                   {"cid": CID, "incarnation": 3, "revision": 4}])
        self.assertNotIn(CRED, self.relay.rows)

    def test_a_new_row_under_the_name_is_not_the_source_and_is_never_deleted(self):
        self.refuse_delete.append("condition-changed")
        first = move.to_personal(self.homes, CRED, source="relay", values=VALUES)
        new_row = {"name": CRED, "cid": "c-fictional0099", "incarnation": 1, "revision": 1, "state": "serving"}
        self.relay.rows[CRED] = dict(new_row)  # the old cid gone, a new credential recorded under the name
        self.assertEqual(move.resume(first.operation, self.homes).stage, "finished")
        self.assertEqual(self.relay.rows[CRED], new_row)
        self.assertEqual(len([1 for action, _ in self.relay.calls if action == "delete"]), 1)  # the refused one


if __name__ == "__main__":
    unittest.main()
