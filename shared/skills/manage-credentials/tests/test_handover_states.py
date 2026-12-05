"""Stage 3 handover states (design credential-admin-stage-3.md, H3, H4, H6 and T): the record walks the
states of H3 in step order with at most one authorised refresher at every write; one operation and digest
is one operation at the relay however often it is sent, and a different digest is refused; nothing
re-enables the source except the never-stored outcome or the typed administrator step; an advance to
pending-delete needs a recorded rotation (paper check 7); every advance carries the condition read at that
step (paper check 8); two sign-ins keep separate records and locks (paper check 6, the brain's side). The
store and the relay are stand-ins (tests/handover_fixtures.py); every value is fictional."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from handover_fixtures import CID, CREDENTIAL, ENTRY, FIELD, NEW, Crash, HandoverCase  # noqa: E402

from secret_store import SecretStoreError  # noqa: E402
from secret_store import handover_record as hr  # noqa: E402
from team_relay import handover  # noqa: E402

FRESH_MODES = ("failed-deleted", "failed-rotated", "passed", "passed-unrotated", "refused", "uncertain")


class Walk(HandoverCase):
    def test_the_record_walks_the_states_of_h3_with_one_refresher_at_each(self):
        seen, write = [], self.records.write

        def watched(key, record):
            seen.append((record["state"], frozenset(self.refreshers())))
            return write(key, record)
        self.assert_refreshers({"source"})
        with mock.patch.object(self.records, "write", watched):
            result = handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        self.assertEqual(result.state, "finished")
        self.assertEqual([state for state, _ in seen],
                         ["fenced", "sealed", "sent", "tested", "activated", "retired"])
        # fenced before anything leaves; the relay is the refresher only once it holds the rotated token
        self.assertEqual([set(who) for _, who in seen], [set(), set(), set(), {"relay"}, {"relay"}, {"relay"}])
        self.assertIsNone(self.records.read(self.key))
        self.assert_refreshers({"relay"})

    def test_an_abandoned_handover_may_start_again_as_a_new_operation(self):
        self.relay.mode = "refused"
        first = handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        self.assertEqual(first.state, "abandoned")
        self.assert_refreshers({"source"})
        self.relay.mode = "passed"
        again = handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        self.assertEqual(again.state, "finished")
        self.assertNotEqual(again.operation, first.operation)
        self.assert_refreshers({"relay"})


class OneOperation(HandoverCase):
    def test_one_operation_and_digest_is_one_operation_however_often_it_is_sent(self):
        self.relay.unreachable_once.add("put")
        self.assertEqual(handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks()).state, "sent")
        self.relay.unreachable_once.add("put")
        self.assertEqual(handover.resume(self.records.read(self.key), self.hooks()).state, "sent")
        self.assertEqual(handover.resume(self.records.read(self.key), self.hooks()).state, "finished")
        puts = self.puts()
        self.assertEqual(len(puts), 3)
        same = ("operation", "digest", "envelope")  # equal content (the record keeps the envelope as read back)
        self.assertTrue(all([p[k] for k in same] == [puts[0][k] for k in same] for p in puts))
        self.assertEqual((len(self.relay.ops), list(self.relay.rows)), (1, [CREDENTIAL]))

    def test_a_different_digest_under_the_operation_is_refused_and_the_source_stays_fenced(self):
        self.relay.unreachable_once.add("put")
        handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        record = self.records.read(self.key)
        self.records.write(self.key, {**record, "digest": "f" * 64})
        result = handover.resume(self.records.read(self.key), self.hooks())
        self.assertEqual(result.state, "sent")
        self.assertIn("operation-conflict", result.message)
        (op,) = self.relay.ops.values()
        self.assertEqual(op["digest"], record["digest"])  # the stored token is never replaced
        self.assertTrue(self.journal.disabled(self.key))
        self.assert_refreshers({"relay"})


class NothingReEnables(HandoverCase):
    def test_only_never_stored_unfences_and_otherwise_the_typed_step(self):
        for mode in FRESH_MODES:
            with self.subTest(mode=mode):
                self.setUp()
                self.relay.mode = mode
                result = handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
                self.assertEqual(self.journal.disabled(self.key), mode != "refused", result.state)
                self.assertLessEqual(len(self.refreshers()), 1)
                again = handover.resume(self.records.read(self.key), self.hooks()) \
                    if self.records.read(self.key) is not None else result
                self.assertEqual(self.journal.disabled(self.key), mode != "refused", again.state)
        # the typed administrator step is HandoverRecord.unfence: after an uncertain settlement both
        # tokens may be dead, and only that step lets this computer refresh again
        self.setUp()
        self.relay.mode = "uncertain"
        handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        self.assert_refreshers(set())
        with self.records.lock(self.key):
            self.records.unfence(self.key)
        self.assert_refreshers({"source"})

    def test_recovery_is_forward_only(self):
        self.relay.mode = "uncertain"
        self.assertEqual(handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks()).state, "recovery")
        for _ in range(2):
            self.assertEqual(handover.resume(self.records.read(self.key), self.hooks()).state, "recovery")
        self.assertEqual(len(self.puts()), 1)  # the token is never presented again
        self.assertEqual(self.state(), "recovery")
        self.assertTrue(self.journal.disabled(self.key))


class Advances(HandoverCase):
    def advances(self):
        return [a for action, a in self.relay.calls if action == "advance"]

    def test_no_recorded_rotation_is_never_advanced_to_pending_delete(self):
        """Paper check 7: a passed test without a rotation stops at tested, fenced, with no advance."""
        self.relay.mode = "passed-unrotated"
        result = handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        self.assertEqual(result.state, "tested")
        self.assertIn("without a recorded rotation", result.message)
        self.assertEqual(handover.resume(self.records.read(self.key), self.hooks()).state, "tested")
        self.assertEqual(self.advances(), [])
        self.assertEqual(self.relay.rows[CREDENTIAL]["state"], "pending-revoke")
        self.assertTrue(self.journal.disabled(self.key))

    def test_each_advance_carries_the_condition_read_at_that_step(self):
        """Paper check 8: a refresh at the relay moves the revision between steps 5 and 6; the serve
        carries the new one, never the one read at step 5."""
        with mock.patch.object(handover, "_activate", side_effect=Crash):
            with self.assertRaises(Crash):
                handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        self.relay.rows[CREDENTIAL]["revision"] = 7
        self.assertEqual(handover.resume(self.records.read(self.key), self.hooks()).state, "finished")
        self.assertEqual([(a["to"], a["condition"]) for a in self.advances()],
                         [("pending-delete", {"cid": CID, "incarnation": 1, "revision": 2}),
                          ("serving", {"cid": CID, "incarnation": 1, "revision": 7})])

    def test_a_refused_condition_stops_before_the_provider_and_a_resume_finishes(self):
        self.relay.refuse_once["advance"] = "condition-changed"
        result = handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        self.assertEqual(result.state, "tested")
        self.assertIn("condition-changed", result.message)
        self.assertEqual(self.relay.rows[CREDENTIAL]["state"], "pending-revoke")
        self.assert_refreshers({"relay"})
        self.assertEqual(handover.resume(self.records.read(self.key), self.hooks()).state, "finished")
        self.assertEqual([a["to"] for a in self.advances()], ["pending-delete", "pending-delete", "serving"])
        self.assertEqual(len(self.puts()), 1)  # a retry of 5 to 7 never sends the token again


class TwoSignIns(HandoverCase):
    """Paper check 6, the brain's side: two sign-ins under one relay credential keep separate records and
    locks (the relay's grant rows, journals and envelopes are the relay packet's)."""

    def record(self, key, entry):
        source = {"repository": "r1", "group": "personal", "entry": entry, "field": FIELD, "grant_revision": 1,
                  "shared_revision": 1}
        return hr.new(key, "0123456789abcde" + entry[-1], CID, source, {"relay": "k", "name": CREDENTIAL,
                                                                        "revision": 1})

    def test_separate_records_and_locks(self):
        one, two = "ghl-a#oauth_token_json @ r1/g1", "ghl-b#oauth_token_json @ r1/g2"
        self.records.write(one, self.record(one, "ghl-a"))
        self.records.write(two, self.record(two, "ghl-b"))
        self.assertNotEqual(self.records.path(one), self.records.path(two))
        self.assertEqual([r["source"]["entry"] for r in self.records.all()], ["ghl-a", "ghl-b"])
        self.journal.lock_timeout = 0.2
        with self.records.lock(one):
            with self.records.lock(two):  # the other sign-in's lock is free
                pass
            with self.assertRaisesRegex(SecretStoreError, "holds its lock"):
                with self.journal.lock(one):
                    pass
        self.records.remove(one)
        self.assertEqual([r["source"]["entry"] for r in self.records.all()], ["ghl-b"])

    def test_a_second_handover_of_one_sign_in_is_refused_while_the_first_is_open(self):
        with mock.patch.object(handover, "_send", side_effect=Crash):
            with self.assertRaises(Crash):
                handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        with self.assertRaisesRegex(SecretStoreError, "is open \\(sealed"):
            handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        self.store.publish({"refresh_token": NEW}, "op-x")  # still refused: the record, not the grant, decides
        with self.assertRaisesRegex(SecretStoreError, "is open"):
            handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        self.assertEqual(self.puts(), [])


if __name__ == "__main__":
    unittest.main()
