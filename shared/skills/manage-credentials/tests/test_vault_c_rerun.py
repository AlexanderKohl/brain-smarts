"""Packet C fix-up (plan credential-one-command-join-stage1-plan.md, section 8): brain-vault add-computer run again
without a continuation record once the new computer is already in the personal store, and the mixed-version sentence
of brain-vault join. The rerun skips the personal step, says so, and runs the team step as the ordinary invitation
with its words window, never the silent path; several such computers are listed and chosen by number. A join whose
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
from test_vault_c_own_computer import NEW, PERSON, OwnComputerCase

import brain_vault_join  # noqa: E402 (scripts on the path through test_vault_c_own_computer)
import console_check  # noqa: E402
import own_computer  # noqa: E402
from secret_store import SecretStoreError, enrol, invite  # noqa: E402


class RerunWithoutRecordTest(OwnComputerCase):
    def team_only(self):
        """The new computer, already in the personal store: its team request, then its proof with the words."""
        def step(_clock):
            if "team" not in self.rids:
                self.rids["team"] = enrol.request(self.new_team, self.team_pin)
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
        with mock.patch.object(invite, "enrol_expected", side_effect=AssertionError("the silent path")) as silent:
            self.assertEqual(self.add(Clock(self.team_only())), 1)  # 1: no relay document here
        silent.assert_not_called()
        self.assertEqual(len(self.windows), 1)  # the team step's ordinary words window, and no personal one
        self.assertIn((PERSON, NEW), self.team.open().policy.computers)
        command = next(line for line in self.said if "brain-vault join" in line)
        self.assertIn("--team-words", command)  # the new computer shows the words too
        skipped = [line for line in self.said if "already in your personal store" in line]
        self.assertEqual(len(skipped), 1)
        self.assertIn("ordinary invitation", skipped[0])
        self.assertEqual(self.record()["steps"], ["personal", "team"])

    def test_the_relay_step_follows_in_the_same_call(self):
        self.enrol(self.personal, self.new_personal, self.pinned)
        with mock.patch.object(own_computer, "_relay_here", return_value=self.root), \
                mock.patch.object(own_computer, "_relay_admin", return_value=True), \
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
    def run_main(self, join_own):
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
                                          "b" * 64], setup=setup)
        return code, lines, err.getvalue()

    def test_a_request_ended_by_the_approver_names_the_older_version_once(self):
        def join_own(setup):
            for _ in range(2):
                setup.say("    The enrolment request ended without enrolling this computer; making a new one "
                          "(new words).")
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
        self.assertEqual(brain_vault_join.OLDER_VERSION, "If the other computer runs an older Vault version, update "
                         "it there first (the tray offers the update), then run this again.")

    def test_another_stop_does_not_name_it(self):
        def join_own(_setup):
            raise SecretStoreError("three mismatches: the enrolment has ended; start a new request")
        _code, _lines, err = self.run_main(join_own)
        self.assertNotIn(brain_vault_join.OLDER_VERSION, err)


if __name__ == "__main__":
    unittest.main()
