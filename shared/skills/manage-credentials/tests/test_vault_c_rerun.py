"""Packet C fix-up (plan credential-one-command-join-stage1-plan.md, section 8): brain-vault add-computer run again
without a continuation record once the new computer is already in the personal store, and the mixed-version sentence
of brain-vault join. The rerun skips the personal step, says so, and runs the team step through the key filter
(enrol_expected: login, computer, keys from the signed personal policy, the team pin) with the words window in
addition, never the words window alone (stage 1 review, finding 1): another computer's request for the same login,
with other keys, is never enrolled. Several such computers are listed and chosen by number. A join whose
request ends unanswered or whose wait runs out names the older Vault version on the other computer. Real throwaway
stores for the rerun (test_vault_c_own_computer.py's case); every name and value is fictional, and no window is
shown."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import contextlib
import io
import unittest
from unittest import mock

from test_secret_store_store import setUpModule, tearDownModule  # noqa: F401
from test_secret_store_team import match
from test_secret_store_invite import Clock
from test_vault_c_own_computer import ALLOWED, NEW, PERSON, OwnComputerCase

import brain_vault_join  # noqa: E402 (scripts on the path through test_vault_c_own_computer)
import console_check  # noqa: E402
import own_computer  # noqa: E402
from secret_store import SecretStoreError, enrol, invite  # noqa: E402


class RerunWithoutRecordTest(OwnComputerCase):
    def team_only(self, intruder=False):
        """The new computer, already in the personal store: its team request, then its proof with the words. With
        intruder, a request for the same login from another computer with other keys comes first."""
        def step(_clock):
            if intruder and "lap" not in self.rids:
                self.lap = self.member("c", PERSON, "lap")
                self.rids["lap"] = enrol.request(self.lap, self.team_pin, root=True)
                return
            if intruder and "lap-proved" not in self.rids:
                try:  # it answers back if it is ever answered, so a wrong choice would be enrolled
                    enrol.prove(self.lap, self.rids["lap"], display=match)
                    self.rids["lap-proved"] = True
                except SecretStoreError:
                    pass
            if "team" not in self.rids:
                self.rids["team"] = enrol.request(self.new_team, self.team_pin, root=True)
            elif "team-proved" not in self.rids:
                try:
                    enrol.prove(self.new_team, self.rids["team"], display=match)
                except SecretStoreError:
                    return  # no answer yet
                self.rids["team-proved"] = True
        return step

    def test_the_personal_step_is_skipped_and_the_team_step_shows_words(self):
        self.enrol(self.personal, self.new_personal, self.pinned)
        self.assertIsNone(self.record())
        with mock.patch.object(invite, "enrol_expected", wraps=invite.enrol_expected) as by_key, \
                mock.patch.object(invite, "invite_member", side_effect=AssertionError("the words window alone")):
            self.assertEqual(self.add(Clock(self.team_only(intruder=True))), 1)  # 1: no relay document here
        expected = by_key.call_args.args[2]
        self.assertEqual((expected.computer, expected.keys, expected.root),
                         (NEW, self.keys_of(self.personal), self.team_pin))
        self.assertIsNotNone(by_key.call_args.kwargs["display"])  # the words window, in addition to the filter
        self.assertEqual(len(self.windows), 0)  # the words are in the Allow window (card CARD-20261212-090217 E15)
        self.assertEqual(len(ALLOWED), 1)  # one Allow window, for the team step only
        self.assertEqual(len(ALLOWED[0][1]), enrol.WORD_COUNT)  # it carries the four words
        self.assertIn((PERSON, NEW), self.team.open().policy.computers)
        self.assertNotIn((PERSON, "lap"), self.team.open().policy.computers)  # same login, other computer and keys
        self.assertFalse((self.team.clone / "requests" / f"{self.rids['lap']}.answer.json").exists())
        self.assertIn(invite.OWN_TEAM_CHECK, self.said)
        command = next(line for line in self.said if "brain-vault join" in line)
        self.assertIn("--team-words", command)  # the new computer shows the words too
        skipped = [line for line in self.said if "already in your personal store" in line]
        self.assertEqual(len(skipped), 1)
        self.assertIn("words window too", skipped[0])
        self.assertEqual(self.record()["steps"], ["personal", "team"])

    def test_the_relay_step_follows_in_the_same_call(self):
        self.enrol(self.personal, self.new_personal, self.pinned)
        with mock.patch.object(own_computer, "_relay_here", return_value=self.root), \
                mock.patch.object(own_computer, "_relay_admin", return_value=True), \
                mock.patch.object(own_computer, "_relay_admitted", return_value=True), \
                mock.patch("team_relay.join.admit_waiting") as admit:
            self.assertEqual(self.add(Clock(self.team_only())), 0)
        self.assertEqual(admit.call_args.args[1:3], (PERSON, NEW))
        self.assertIsNone(self.record())

    def test_a_computer_in_both_stores_is_not_taken_up(self):
        self.assertEqual(own_computer._personal_not_team(self.personal.open(), self.team.open()), [])

    def test_several_are_listed_and_chosen_by_number(self):
        said = []
        self.assertEqual(own_computer._pick(["desk", "lap"], PERSON, lambda _p: "2", said.append), "lap")
        self.assertIn(f"  1. {PERSON}/desk", said)
        self.assertIn(f"  2. {PERSON}/lap", said)
        for answer in ("", "3", "lap"):
            with self.assertRaisesRegex(SecretStoreError, "by its number"):
                own_computer._pick(["desk", "lap"], PERSON, lambda _p, _a=answer: _a, said.append)
        self.assertEqual(own_computer._pick(["desk"], PERSON, None, said.append), "desk")


class OlderVersionTest(unittest.TestCase):
    def run_main(self, join_own, extra=()):
        setup = mock.MagicMock()
        setup.tray = False
        setup.own_store_ready.return_value = True
        setup.config.return_value = {}
        lines = []
        setup.say = lines.append
        setup.join_own.side_effect = lambda *a, **k: join_own(setup)
        err = io.StringIO()
        with mock.patch.object(console_check, "console_stdin", return_value=True), contextlib.redirect_stderr(err):
            code = brain_vault_join.main(["--team", "https://example.invalid/team.git", "--team-fingerprint",
                                          "b" * 64, *extra], setup=setup)
        return code, lines, err.getvalue()

    def need(self, *names):
        """invite's ending and answered sentences (card C4), as an assertion naming the contract item."""
        for name in names:
            self.assertTrue(hasattr(invite, name), f"invite.{name} is missing (card C4)")
        return [getattr(invite, name) for name in names]

    def test_a_request_ended_by_the_approver_names_the_older_version_once(self):
        ended_unanswered, = self.need("ENDED_UNANSWERED")

        def join_own(setup):
            for _ in range(2):
                setup.say("    " + ended_unanswered)
            return ["ops"]
        code, lines, _err = self.run_main(join_own)
        self.assertEqual(code, 0)
        self.assertEqual(sum(brain_vault_join.OLDER_VERSION in line for line in lines), 1)

    def test_a_wait_that_runs_out_names_it_in_the_stop_message(self):
        def join_own(_setup):
            raise SecretStoreError("the team enrolment did not finish within 120 minutes; run the setup again")
        code, _lines, err = self.run_main(join_own)
        self.assertEqual(code, 1)
        self.assertIn("Join stopped:", err)
        self.assertIn(brain_vault_join.OLDER_VERSION, err)
        self.assertEqual(brain_vault_join.OLDER_VERSION, "If the approving computer runs an older Vault version, update "
                         "it there first (the tray offers the update), then run this again.")

    def test_older_version_only_when_never_answered(self):  # T7 (card E10, E11, X12, X13)
        answered, ended_answered, ended_unanswered = self.need("ANSWERED", "ENDED_ANSWERED", "ENDED_UNANSWERED")
        self.assertEqual(brain_vault_join.ENDED, "ended before any computer answered it")
        timed_out = SecretStoreError("the team enrolment did not finish within 120 minutes; run the setup again")

        def saying(*said):
            def join_own(setup):
                for line in said:
                    setup.say("    " + line)
                raise timed_out
            return join_own
        for said in ((answered,), (ended_answered,), (answered, ended_answered)):  # X13: an answer came
            code, lines, err = self.run_main(saying(*said))
            self.assertEqual(code, 1)
            self.assertIn("Join stopped:", err)
            self.assertNotIn(brain_vault_join.OLDER_VERSION, err, said)
            self.assertFalse(any(brain_vault_join.OLDER_VERSION in line for line in lines), said)
        code, lines, err = self.run_main(saying(ended_unanswered))  # X12: never answered
        self.assertEqual(code, 1)
        self.assertEqual(sum(brain_vault_join.OLDER_VERSION in line for line in lines), 1)
        self.assertIn(brain_vault_join.OLDER_VERSION, err)
        _code, lines, err = self.run_main(saying(ended_unanswered), ["--team-words"])  # stage 2a C8: --team-words
        self.assertIn(brain_vault_join.OLDER_VERSION, err)  # carries root too, so an older approver never answers
        self.assertEqual(sum(brain_vault_join.OLDER_VERSION in line for line in lines), 1)

    def test_a_words_window_join_does_not_name_it(self):  # finding 3: its request has the 2.1.x shape
        ended_unanswered, = self.need("ENDED_UNANSWERED")

        def join_own(setup):
            setup.say("    " + ended_unanswered + " It will show new words.")
            raise SecretStoreError("the team enrolment did not finish within 120 minutes; run the setup again")
        _code, lines, err = self.run_main(join_own, ["--team-words"])  # stage 2a C8: a --team request carries root
        self.assertIn(brain_vault_join.OLDER_VERSION, err)
        self.assertEqual(sum(brain_vault_join.OLDER_VERSION in line for line in lines), 1)

    def test_another_stop_does_not_name_it(self):
        def join_own(_setup):
            raise SecretStoreError("three mismatches: the enrolment has ended; start a new request")
        _code, _lines, err = self.run_main(join_own)
        self.assertNotIn(brain_vault_join.OLDER_VERSION, err)


if __name__ == "__main__":
    unittest.main()
