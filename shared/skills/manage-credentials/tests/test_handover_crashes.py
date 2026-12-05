"""Stage 3 handover crash boundaries (design credential-admin-stage-3.md, H6 and T): every row of H6 on the
brain's side, in step order, reproduced by killing the flow at that boundary (a BaseException no handler
catches) against a stand-in relay with operation rows (relay 0.8.0, H4). After each: at most one
authorised refresher, and the restart the row names. The rows that happen inside the relay (a crash before
or after `journal_answered`) are reproduced by the outcome the relay settles with. The store and the relay
are stand-ins (tests/handover_fixtures.py); every value is fictional."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import contextlib
import io
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from handover_fixtures import CREDENTIAL, ENTRY, FIELD, NEW, OLD, Crash, HandoverCase  # noqa: E402

from team_relay import commands, handover  # noqa: E402


class Crashes(HandoverCase):
    def crash(self, target, name=None):
        """Run a new handover killed where target (an object, with name, or a handover step) is reached."""
        patcher = mock.patch.object(target, name, side_effect=Crash) if name else \
            mock.patch.object(handover, target, side_effect=Crash)
        with patcher, self.assertRaises(Crash):
            handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())

    def resume(self):
        return handover.resume(self.records.read(self.key), self.hooks())

    # -- before and at step 1 ----------------------------------------------------------------------

    def test_before_set_disabled_nothing_changed_and_hand_over_is_offered_again(self):
        self.crash(self.journal, "set_disabled")
        self.assertIsNone(self.state())
        self.assert_refreshers({"source"})
        self.assertEqual(self.relay.calls[-1][0], "status")  # nothing but the step-0 read reached the relay
        self.assertEqual(handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks()).state, "finished")

    def test_after_set_disabled_before_fenced_hand_over_starts_a_new_operation(self):
        self.crash(self.records, "write")
        self.assertIsNone(self.state())
        self.assertTrue(self.journal.disabled(self.key))
        self.assert_refreshers(set())  # none, until acted on
        result = handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        self.assertEqual(result.state, "finished")
        self.assertEqual([p["operation"] for p in self.puts()], [result.operation])

    def test_after_set_disabled_an_unpublished_answer_is_published_by_the_next_step_1(self):
        self.journal.write(self.key, {"operation": "op-answered", "entry": self.key, "revision": 3,
                                      "state": "answered", "answer": {"refresh_token": NEW}})
        self.crash(self.journal, "_finish")
        self.assertEqual((self.store.published, self.state()), ([], None))
        self.assert_refreshers(set())
        self.assertEqual(handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks()).state, "finished")
        self.assertEqual(self.store.published, ["op-answered"])
        self.assertEqual(self.relay.held[CREDENTIAL]["refresh_token"], NEW)  # the new token, not the spent one

    def test_after_set_disabled_the_typed_re_enable_restores_the_source(self):
        self.crash(self.records, "write")
        with self.records.lock(self.key):
            self.records.unfence(self.key)  # nothing was sent
        self.assert_refreshers({"source"})
        self.assertEqual(self.puts(), [])

    # -- fenced and sealed -------------------------------------------------------------------------

    def test_fenced_or_sealed_with_the_flag_present_continues_at_the_next_step(self):
        for step, state in (("_seal", "fenced"), ("_send", "sealed")):
            with self.subTest(state=state):
                self.setUp()
                self.crash(step)
                operation = self.records.read(self.key)["operation"]
                self.assertEqual(self.state(), state)
                self.assert_refreshers(set())
                self.assertEqual(self.puts(), [])
                result = self.resume()
                self.assertEqual((result.state, result.operation), ("finished", operation))
                self.assertEqual(len(self.puts()), 1)

    def test_fenced_or_sealed_with_the_flag_absent_sets_it_again_and_continues(self):
        """Paper check 2: the flag is set again; the grant revision is unchanged, so the same operation goes on."""
        for step in ("_seal", "_send"):
            with self.subTest(step=step):
                self.setUp()
                self.crash(step)
                operation = self.records.read(self.key)["operation"]
                self.records.unfence(self.key)
                result = self.resume()
                self.assertEqual((result.state, result.operation), ("finished", operation))
                self.assertTrue(self.journal.disabled(self.key))

    def test_fenced_or_sealed_with_the_flag_absent_and_the_grant_moved_starts_step_1_again(self):
        for step in ("_seal", "_send"):
            with self.subTest(step=step):
                self.setUp()
                self.crash(step)
                stale = self.records.read(self.key)["operation"]
                self.records.unfence(self.key)
                self.store.publish({"refresh_token": NEW}, "op-elsewhere")  # the source refreshed meanwhile
                result = self.resume()
                self.assertEqual(result.state, "finished")
                self.assertNotEqual(result.operation, stale)
                self.assertEqual([p["operation"] for p in self.puts()], [result.operation])  # nothing was sent before
                self.assertEqual(self.relay.held[CREDENTIAL]["refresh_token"], NEW)

    # -- step 3: sent ------------------------------------------------------------------------------

    def test_sent_and_lost_before_the_relay_received_it_retries_the_same_operation(self):
        self.relay.lost_before.add("put")
        with self.assertRaises(Crash):
            handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        record = self.records.read(self.key)
        self.assertEqual((record["state"], self.relay.ops), ("sent", {}))
        self.assert_refreshers(set())
        result = self.resume()
        self.assertEqual((result.state, result.operation), ("finished", record["operation"]))
        (put,) = self.puts()
        self.assertEqual((put["digest"], put["envelope"]), (record["digest"], record["envelope"]))

    def test_sent_and_received_with_no_answer_retries_and_the_relay_counts_one(self):
        self.relay.unreachable_once.add("put")
        self.assertEqual(handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks()).state, "sent")
        self.assert_refreshers({"relay"})
        self.assertEqual(self.resume().state, "finished")
        self.assertEqual(len(self.relay.ops), 1)

    def test_sent_with_the_flag_absent_and_the_grant_unchanged_sets_it_and_retries(self):
        self.relay.lost_before.add("put")
        with self.assertRaises(Crash):
            handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        operation = self.records.read(self.key)["operation"]
        self.records.unfence(self.key)
        result = self.resume()
        self.assertEqual((result.state, result.operation), ("finished", operation))
        self.assertTrue(self.journal.disabled(self.key))

    def test_sent_with_the_flag_absent_and_the_grant_moved_goes_to_recovery(self):
        self.relay.lost_before.add("put")
        with self.assertRaises(Crash):
            handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        self.records.unfence(self.key)
        self.store.publish({"refresh_token": NEW}, "op-elsewhere")
        result = self.resume()
        self.assertEqual(result.state, "recovery")
        self.assertTrue(self.journal.disabled(self.key))
        self.assertTrue(all("operation" not in p for p in self.puts()))  # the token is never sent: client material only
        self.assertNotIn("refresh_token", self.relay.held.get(CREDENTIAL, {}))
        self.assert_refreshers(set())

    # -- inside the relay, then step 4 -------------------------------------------------------------

    def test_relay_crash_before_journal_answered_settles_uncertain_and_recovers_fenced(self):
        self.relay.mode = "uncertain"
        result = handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        self.assertEqual(result.state, "recovery")
        self.assertIn("relay-connect", result.message)
        self.assertEqual(len(self.puts()), 1)  # the token is never presented again
        self.assert_refreshers(set())

    def test_relay_crash_after_journal_answered_continues_to_settled(self):
        self.relay.unsettled_once = True
        first = handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        self.assertEqual((first.state, self.state()), ("sent", "sent"))
        self.assert_refreshers({"relay"})
        result = self.resume()
        self.assertEqual((result.state, result.operation), ("finished", first.operation))
        one, two = self.puts()
        self.assertEqual((one["operation"], one["digest"]), (two["operation"], two["digest"]))
        self.assertEqual(len(self.relay.ops), 1)

    def test_a_failed_rotated_test_keeps_the_row_and_tests_again(self):
        self.relay.mode, self.relay.retest_fails = "failed-rotated", True
        result = handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        self.assertEqual(result.state, "tested")
        self.assertIn("failed again", result.message)
        self.assertIn(CREDENTIAL, self.relay.rows)
        self.assertNotIn("delete", [action for action, _ in self.relay.calls])  # the row is never deleted
        self.assert_refreshers({"relay"})
        self.relay.retest_fails = False
        self.assertEqual(self.resume().state, "finished")
        tests = [a for action, a in self.relay.calls if action == "test"]
        self.assertEqual({a["operation"] for a in tests}, {result.operation})
        self.assertTrue(all("condition" in a for a in tests))

    def test_refused_never_stored_unfences_and_abandons(self):
        self.relay.mode = "refused"
        self.assertEqual(handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks()).state, "abandoned")
        self.assertEqual(self.state(), "abandoned")
        self.assert_refreshers({"source"})

    def test_failed_not_rotated_row_deleted_goes_to_recovery(self):
        self.relay.mode = "failed-deleted"
        self.assertEqual(handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks()).state, "recovery")
        self.assertNotIn("refresh_token", self.relay.held[CREDENTIAL])  # client material only
        self.assert_refreshers(set())

    # -- steps 5 to 7 ------------------------------------------------------------------------------

    def test_between_4_and_5_and_between_5_and_6_resume_with_conditions_read_again(self):
        for step, row_state in (("_evidence", "pending-revoke"), ("_activate", "pending-delete")):
            with self.subTest(between=step):
                self.setUp()
                self.crash(step)
                self.assertEqual((self.state(), self.relay.rows[CREDENTIAL]["state"]), ("tested", row_state))
                self.assert_refreshers({"relay"})
                self.relay.rows[CREDENTIAL]["revision"] = 9  # a refresh at the relay meanwhile
                self.assertEqual(self.resume().state, "finished")
                advances = [a for action, a in self.relay.calls if action == "advance"]
                self.assertEqual([a["to"] for a in advances], ["pending-delete", "serving"])
                self.assertEqual(advances[-1]["condition"]["revision"], 9)
                self.assertEqual(len(self.puts()), 1)

    def test_after_6_before_the_retire_resumes_step_7(self):
        self.crash("_retire")
        self.assertEqual((self.state(), self.relay.rows[CREDENTIAL]["state"]), ("activated", "serving"))
        self.assert_refreshers({"relay"})
        self.assertEqual(self.resume().state, "finished")
        self.assertEqual(len(self.retired), 1)

    def test_after_6_the_retire_not_on_github_resumes_until_it_is(self):
        self.on_github = False
        self.assertEqual(handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks()).state, "retire-committed")
        self.assert_refreshers({"relay"})
        self.assertTrue(self.journal.disabled(self.key))  # the source is stored, fenced
        self.assertEqual(self.resume().state, "retire-committed")
        self.on_github = True
        self.assertEqual(self.resume().state, "finished")
        self.assertEqual(len(self.puts()), 1)

    # -- the page cancelled, the computer lost -----------------------------------------------------

    def test_a_cancelled_page_reconciles_from_the_record_it_lists(self):
        """Cancel means reconcile (Stage 1, 1.4): whatever step was cut, the record HandoverRecord.all lists
        drives the resume to the end, with the token sent once."""
        for step in ("_seal", "_send", "_tested", "_evidence", "_activate", "_retire"):
            with self.subTest(cut=step):
                self.setUp()
                self.crash(step)
                (record,) = self.records.all()
                result = handover.resume(record, self.hooks())
                self.assertEqual((result.state, result.operation), ("finished", record["operation"]))
                self.assertLessEqual(len(self.puts()), 1 if step in ("_seal", "_send") else 2)
                self.assertEqual(len(self.relay.ops), 1)
                self.assert_refreshers({"relay"})

    def test_the_computer_lost_after_step_3_another_administrator_finishes_from_relay_status(self):
        self.crash("_evidence")
        operation = self.records.read(self.key)["operation"]
        self.records.remove(self.key)  # the record is lost with the computer
        self.assertTrue(self.journal.disabled(self.key))  # its source stays fenced until supersede
        client = SimpleNamespace(admin=self.relay.admin)
        (listed,) = client.admin("status")["operations"]
        self.assertEqual((listed["operation"], listed["outcome"], listed["rotated"]), (operation, "passed", True))
        commands._to_pending_delete(client, CREDENTIAL, listed["operation"])
        with mock.patch.object(commands, "_admin_client", return_value=client), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(commands.relay_serve(CREDENTIAL), 0)
        self.assertEqual(self.relay.rows[CREDENTIAL]["state"], "serving")
        self.assert_refreshers({"relay"})
        self.assertEqual(self.relay.held[CREDENTIAL]["refresh_token"], OLD)


if __name__ == "__main__":
    unittest.main()
