"""Vault H2 (design credential-admin-page.md 1.2 People, 1.9 "Enrolment"; packet 1G): the approver's
words window names the login and the computer, through invite_member and through approve_step; for a
person who already has a computer the login must be typed through confirm, and a mismatch or no
prompt enrols nothing; four words; the manual approval continues with team-admit and relay-admit
--waiting. Bare local repositories are the remotes and a fake keyring stands in for the keychain.
Every name and value is fictional."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import unittest

from test_secret_store_invite import Clock
from test_secret_store_store import setUpModule, tearDownModule  # noqa: F401
from test_secret_store_team import TeamCase, match

from secret_store import SecretStoreError, enrol, invite  # noqa: E402
from secret_store import team as team_ops  # noqa: E402


class Spy:
    """A words window that records its title and words, and a confirm that records its prompt."""

    def __init__(self, typed=None, words_match=True):
        self.titles, self.words, self.prompts, self.typed, self.words_match = [], [], [], typed, words_match

    def display(self, title, words):
        self.titles.append(title)
        self.words.append(list(words))
        return self.words_match

    def confirm(self, prompt):
        self.prompts.append(prompt)
        return self.typed


class ApproveStep(TeamCase):
    def setUp(self):
        super().setUp()
        self.admin, self.pinned = self.team_setup()

    def answered(self, person, computer, name):
        new = self.member(name, person, computer)
        rid = enrol.request(new, self.pinned)
        self.assertEqual(enrol.approve_step(self.admin, rid), "answered")
        enrol.prove(new, rid, display=match)
        return rid

    def computers(self):
        return self.admin.open().policy.computers

    def test_a_new_person_is_named_and_needs_no_typed_login(self):
        rid, spy = self.answered("bob", "desk", "bob-pc"), Spy()
        self.assertEqual(enrol.approve_step(self.admin, rid, display=spy.display, confirm=spy.confirm), "approved")
        self.assertEqual(spy.titles, ["Enrolment words: bob/desk (a new person)"])
        self.assertEqual(spy.prompts, [])
        self.assertEqual(len(spy.words[0]), 4)
        self.assertIn(("bob", "desk"), self.computers())

    def test_an_existing_person_needs_the_login_typed(self):
        self.enrol_member(self.admin, self.pinned, "bob-pc", "bob", "desk")
        team_ops.admit(self.admin.open(), "bob", ["ops"])
        rid, spy = self.answered("bob", "lap", "bob-lap"), Spy(typed="bob")
        said = []
        self.assertEqual(enrol.approve_step(self.admin, rid, display=spy.display, confirm=spy.confirm,
                                            say=said.append), "approved")
        self.assertEqual(spy.titles, ["Enrolment words: bob/lap: this gives it everything bob can read "
                                      "(bob is not an administrator)"])
        self.assertEqual(said, spy.titles)  # the terminal is told the same names
        self.assertEqual(len(spy.prompts), 1)
        self.assertIn("lap", spy.prompts[0])
        self.assertIn("Type the login bob", spy.prompts[0])
        self.assertIn(("bob", "lap"), self.computers())

    def test_an_administrators_mark_is_shown(self):
        rid, spy = self.answered("alice", "desk", "alice-desk"), Spy(typed="alice")
        enrol.approve_step(self.admin, rid, display=spy.display, confirm=spy.confirm)
        self.assertIn("(alice is an administrator)", spy.titles[0])

    def test_a_wrong_or_empty_login_enrols_nothing(self):
        self.enrol_member(self.admin, self.pinned, "bob-pc", "bob", "desk")
        rid = self.answered("bob", "lap", "bob-lap")
        for typed in ("carol", ""):
            with self.subTest(typed=typed):
                with self.assertRaisesRegex(SecretStoreError, "login typed was not bob"):
                    enrol.approve_step(self.admin, rid, display=match, confirm=Spy(typed=typed).confirm)
                self.assertNotIn(("bob", "lap"), self.computers())
        with self.assertRaisesRegex(SecretStoreError, "three mismatches"):  # None: the third ends the attempt
            enrol.approve_step(self.admin, rid, display=match, confirm=Spy(typed=None).confirm)
        try:  # the ended attempt: a new answer at most, never an approval
            self.assertNotEqual(enrol.approve_step(self.admin, rid, display=match, confirm=lambda _p: "bob"),
                                "approved")
        except SecretStoreError:
            pass
        self.assertNotIn(("bob", "lap"), self.computers())

    def test_rejected_words_enrol_nothing_and_ask_for_no_login(self):
        self.enrol_member(self.admin, self.pinned, "bob-pc", "bob", "desk")
        rid, spy = self.answered("bob", "lap", "bob-lap"), Spy(typed="bob", words_match=False)
        with self.assertRaisesRegex(SecretStoreError, "words did not match"):
            enrol.approve_step(self.admin, rid, display=spy.display, confirm=spy.confirm)
        self.assertEqual(spy.prompts, [])
        self.assertNotIn(("bob", "lap"), self.computers())

    def test_no_prompt_to_type_in_enrols_nothing(self):
        self.enrol_member(self.admin, self.pinned, "bob-pc", "bob", "desk")
        rid = self.answered("bob", "lap", "bob-lap")
        with self.assertRaisesRegex(SecretStoreError, "needs the login typed"):
            enrol.approve_step(self.admin, rid, display=match)
        self.assertNotIn(("bob", "lap"), self.computers())

    def test_four_words(self):
        self.assertEqual(enrol.WORD_COUNT, 4)


class InviteMember(TeamCase):
    def setUp(self):
        super().setUp()
        self.admin, self.pinned = self.team_setup()
        self.enrol_member(self.admin, self.pinned, "bob-pc", "bob", "desk")
        team_ops.admit(self.admin.open(), "bob", ["ops"])

    def run_invite(self, spy):
        laptop, rid = self.member("bob-lap", "bob", "lap"), {}

        def play(clock):
            if clock.ticks == 1:
                rid["id"] = enrol.request(laptop, self.pinned, clock.now)
            elif clock.ticks == 2:
                enrol.prove(laptop, rid["id"], display=match, now=clock.now)
            elif clock.ticks > 3:
                raise _Stop()

        clock, said = Clock(play), []
        try:
            return invite.invite_member(self.admin, "bob", ["ops"], spy.display, confirm=spy.confirm,
                                        say=said.append, clock=clock, sleep=clock.sleep), said
        except _Stop:
            return None, said

    def test_the_window_names_the_login_and_the_computer_and_the_login_is_typed(self):
        spy = Spy(typed="bob")
        computer, said = self.run_invite(spy)
        self.assertEqual(computer, "lap")
        self.assertTrue(spy.titles[0].startswith("Enrolment words: bob/lap: this gives it everything bob can read"))
        self.assertTrue(any("bob/lap" in line for line in said))
        self.assertEqual(len(spy.prompts), 1)
        self.assertIn(("bob", "lap"), self.admin.open().policy.computers)

    def test_a_mismatch_through_the_invitation_enrols_nothing(self):
        spy = Spy(typed="mallory")
        computer, said = self.run_invite(spy)
        self.assertIsNone(computer)
        self.assertTrue(any("Not enrolled" in line and "login typed was not bob" in line for line in said))
        self.assertNotIn(("bob", "lap"), self.admin.open().policy.computers)


class _Stop(BaseException):
    """Ends the invitation's wait once the attempt is over (a BaseException, as Cancel is)."""


class ManualContinuation(unittest.TestCase):
    def test_the_page_offers_team_admit_and_relay_admit_waiting(self):
        from admin_page import forms
        from team_relay import commands as relay_commands
        from team_relay import join
        self.assertEqual(forms.get("team-admit").argv({"login": "bob", "group": ["ops"]},
                                                      {"administrator": True}),
                         ["team-admit", "--login", "bob", "--group", "ops"])
        argv = forms.get("relay-admit-waiting").argv({"waiting": "bob/lap"}, {"administrator": True})
        self.assertEqual(argv, ["relay-admit", "--waiting", "bob/lap"])
        self.assertEqual(relay_commands.parser().parse_args(argv).waiting, "bob/lap")
        self.assertTrue(callable(join.admit_waiting))


if __name__ == "__main__":
    unittest.main()
