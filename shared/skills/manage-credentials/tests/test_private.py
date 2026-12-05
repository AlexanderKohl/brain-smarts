"""Stage 3 private credentials on the relay (design credential-admin-stage-3.md, P, H5, F and T), beyond
packet 3C's own tests (test_stage3_private_unit.py, whose helpers this file uses): a private record with
any sharing field, a non-boolean mark or a changed owner is refused in the relay document; a new record
under a retired name, with a new cid, never reaches the old row: neither a handover, nor a move, nor the
call rule; and the owner's computers stay the only callers when a private and a shared credential sit
side by side. Every key is generated here; every value is fictional."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from handover_fixtures import CID, CREDENTIAL, ENTRY, FIELD, Crash, HandoverCase  # noqa: E402
from test_stage2_documents import T_SHARED, Team  # noqa: E402
from test_stage3_move_unit import CRED, NAME, VALUES, MoveCase  # noqa: E402
import test_stage3_private_unit as private_unit  # noqa: E402 (a module, so its tests are not loaded twice here)
from test_stage3_private_unit import private, shared  # noqa: E402

from secret_store import SecretStoreError, access, move  # noqa: E402
from secret_store.policy import Policy  # noqa: E402
from team_relay import document, handover  # noqa: E402

OLD_CID = "c-fictional-retired"


class Document(unittest.TestCase):
    """team_relay/document.py, with 3C's relay document helpers."""

    setUp = private_unit.RelayDocumentTests.setUp
    record = staticmethod(private_unit.RelayDocumentTests.record)
    first = private_unit.RelayDocumentTests.first
    then = private_unit.RelayDocumentTests.then

    def test_every_sharing_field_and_a_malformed_mark_are_refused(self):
        for extra in ({"co_managers": ["carol"]}, {"suspended": ["carol"]}, {"people": ["alice"]},
                      {"templates": ["t-shared"]}, {"per_person": True}):
            with self.subTest(extra=extra), self.assertRaisesRegex(SecretStoreError, "shares with nobody"):
                self.first({"mine": private(**extra)})
        with self.assertRaisesRegex(SecretStoreError, "malformed private mark"):
            self.first({"mine": private(private="yes")})

    def test_an_administrator_cannot_take_over_or_unmark_a_private_credential(self):
        current = self.first({"mine": private()})
        for label, fields in {"owner to the administrator": private(owner="alice"),
                              "sharing added later": private(people=["alice"]),
                              "the mark dropped": {k: v for k, v in private().items() if k != "private"}}.items():
            with self.subTest(label), self.assertRaises(SecretStoreError):
                self.then(current, {"mine": fields})
        self.assertEqual(document.verify(current, self.policy).records["mine"]["owner"], "bob")


class Callers(unittest.TestCase):
    def setUp(self):
        self.policy = Policy(Team().v2(T_SHARED, {}))

    def test_the_owners_computers_only_beside_a_shared_credential(self):
        mine, team = private(), shared()
        self.assertEqual(access.callers(self.policy, mine), {"bob"})
        self.assertEqual(access.callers(self.policy, team), {"alice", "bob", "carol"})
        self.assertFalse(access.granted(self.policy, "alice", mine))  # the administrator calls the shared one only
        self.assertTrue(access.granted(self.policy, "alice", team))

    def test_a_new_cid_under_the_old_name_is_a_new_credential_with_its_own_owner(self):
        old, new = private(cid=OLD_CID), private(owner="carol", cid="c-private-2")
        self.assertEqual(access.callers(self.policy, new), {"carol"})
        self.assertNotIn("bob", access.callers(self.policy, new))
        self.assertEqual(access.callers(self.policy, old), {"bob"})


class HandoverNeverReachesTheOldRow(HandoverCase):
    def test_a_row_under_the_name_refuses_the_handover_before_anything_is_fenced(self):
        self.relay.rows[CREDENTIAL] = {"name": CREDENTIAL, "cid": OLD_CID, "incarnation": 1, "revision": 3,
                                       "state": "serving"}
        with self.assertRaisesRegex(SecretStoreError, "already holds"):
            handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        self.assert_refreshers({"source"})
        self.assertEqual(self.puts(), [])

    def test_a_row_with_another_cid_is_never_advanced(self):
        with mock.patch.object(handover, "_evidence", side_effect=Crash), self.assertRaises(Crash):
            handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        self.relay.rows[CREDENTIAL]["cid"] = OLD_CID  # the name now names another credential
        with self.assertRaisesRegex(SecretStoreError, "another credential id"):
            handover.resume(self.records.read(self.key), self.hooks())
        self.assertNotIn("advance", [action for action, _ in self.relay.calls])
        self.assertTrue(self.journal.disabled(self.key))
        self.assertEqual(self.records.read(self.key)["cid"], CID)


class MoveNeverReachesTheOldRow(MoveCase):
    def test_a_copy_stops_at_a_row_with_another_cid(self):
        self.personal.add(NAME, VALUES)
        self.relay.test_passes = False
        result = move.to_relay(self.homes, NAME, CRED, private=False)
        self.relay.rows[CRED]["cid"] = OLD_CID
        with self.assertRaisesRegex(SecretStoreError, "another credential id"):
            move.resume(result.operation, self.homes)
        self.assertNotIn("test", [action for action, _ in self.relay.calls])

    def test_a_switch_never_advances_a_row_with_another_cid(self):
        source = self.personal.add(NAME, VALUES)
        self.relay.refuse_advance = "not-admin"
        result = move.to_relay(self.homes, NAME, CRED, private=False)
        self.relay.refuse_advance = None
        self.relay.rows[CRED]["cid"] = OLD_CID
        again = move.resume(result.operation, self.homes)
        self.assertEqual(again.stage, "verified")
        self.assertIn("no row", again.message)
        self.assertEqual(len([1 for action, _ in self.relay.calls if action == "advance"]), 1)  # the refused one
        self.assertIn(source, self.personal.policy.doc["assignments"])  # the source is kept


if __name__ == "__main__":
    unittest.main()
