"""Vault H2 (design credential-admin-page.md 1.2 People, 1.9 "Enrolment"; packet 1G), as card
CARD-20261212-090217 (C1-C3) left it: the approver's window names the login and the computer, through
invite_member and through approve_step; for a person who already has a computer the one window is the
Allow window, which names the person, their computers, the new computer and the reach and carries the
words, and a Refuse enrols nothing and counts no mismatch; four words; the manual approval continues with
team-admit and relay-admit --waiting. Bare local repositories are the remotes and a fake keyring stands in
for the keychain. Every name and value is fictional."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import builtins
import unittest
from unittest import mock

from test_secret_store_invite import Clock
from test_secret_store_store import setUpModule, tearDownModule  # noqa: F401
from test_secret_store_team import TeamCase, match

from secret_store import SecretStoreError, enrol, invite  # noqa: E402
from secret_store import team as team_ops  # noqa: E402


class Spy:
    """A words window that records its title and words, and an Allow window that records its body, words and note."""

    def __init__(self, allowed=True, words_match=True):
        self.titles, self.words, self.allows, self.allowed, self.words_match = [], [], [], allowed, words_match

    def display(self, title, words):
        self.titles.append(title)
        self.words.append(list(words))
        return self.words_match

    def allow(self, body, words, note):
        self.allows.append((list(body), None if words is None else list(words), note))
        return self.allowed


def no_input(*_args, **_kwargs):
    raise AssertionError("input() was reached from an enrolment path")


class ApproveStep(TeamCase):
    def setUp(self):
        super().setUp()
        self.admin, self.pinned = self.team_setup()
        patcher = mock.patch.object(builtins, "input", no_input)
        patcher.start()
        self.addCleanup(patcher.stop)

    def answered(self, person, computer, name):
        new = self.member(name, person, computer)
        rid = enrol.request(new, self.pinned)
        self.assertEqual(enrol.approve_step(self.admin, rid), "answered")
        enrol.prove(new, rid, display=match)
        return rid

    def computers(self):
        return self.admin.open().policy.computers

    def test_a_new_person_is_named_and_gets_the_words_window_only(self):
        rid, spy = self.answered("bob", "desk", "bob-pc"), Spy()
        self.assertEqual(enrol.approve_step(self.admin, rid, display=spy.display, allow=spy.allow), "approved")
        self.assertEqual(spy.titles, ["Enrolment words: bob/desk (a new person)"])
        self.assertEqual(spy.allows, [])
        self.assertEqual(len(spy.words[0]), 4)
        self.assertIn(("bob", "desk"), self.computers())

    def test_an_existing_person_gets_one_allow_window_with_the_words(self):
        self.enrol_member(self.admin, self.pinned, "bob-pc", "bob", "desk")
        team_ops.admit(self.admin.open(), "bob", ["ops"])
        rid, spy = self.answered("bob", "lap", "bob-lap"), Spy()
        said = []
        self.assertEqual(enrol.approve_step(self.admin, rid, display=spy.display, allow=spy.allow,
                                            say=said.append), "approved")
        self.assertEqual(spy.titles, [])  # the words are in the Allow window, not in a second one
        self.assertEqual(said, ["Enrolment words: bob/lap: this gives it everything bob can read "
                                "(bob is not an administrator)"])  # the terminal is told the names
        self.assertEqual(len(spy.allows), 1)
        body, words, note = spy.allows[0]
        self.assertEqual(body[:3], ["Person: bob (not an administrator)", "Their computers in the team store now: desk",
                                    "New computer: lap"])
        self.assertEqual(len(words), 4)
        self.assertIsNone(note)
        self.assertIn(("bob", "lap"), self.computers())

    def test_an_administrators_mark_is_shown(self):
        rid, spy = self.answered("alice", "desk", "alice-desk"), Spy()
        said = []
        enrol.approve_step(self.admin, rid, display=spy.display, allow=spy.allow, say=said.append)
        self.assertIn("(alice is an administrator)", said[0])
        self.assertEqual(spy.allows[0][0][0], "Person: alice (an administrator of the team store)")

    def test_a_refusal_enrols_nothing_and_counts_no_mismatch(self):
        self.enrol_member(self.admin, self.pinned, "bob-pc", "bob", "desk")
        rid = self.answered("bob", "lap", "bob-lap")
        with self.assertRaises(SecretStoreError) as caught:
            enrol.approve_step(self.admin, rid, display=match, allow=Spy(allowed=False).allow)
        self.assertEqual(str(caught.exception), enrol.REFUSED)
        self.assertIsNone(enrol._load_pending(self.admin, rid))  # the attempt ended; no "1 of 3"
        try:  # the ended attempt: never an approval
            self.assertNotEqual(enrol.approve_step(self.admin, rid, display=match, allow=Spy().allow), "approved")
        except SecretStoreError:
            pass
        self.assertNotIn(("bob", "lap"), self.computers())

    def test_rejected_words_of_a_new_person_enrol_nothing_and_open_no_allow(self):
        rid, spy = self.answered("bob", "desk", "bob-pc"), Spy(words_match=False)
        with self.assertRaisesRegex(SecretStoreError, "words did not match"):
            enrol.approve_step(self.admin, rid, display=spy.display, allow=spy.allow)
        self.assertEqual(spy.allows, [])
        self.assertNotIn(("bob", "desk"), self.computers())

    def test_without_an_allow_hook_the_allow_window_of_this_computer_is_used(self):
        self.enrol_member(self.admin, self.pinned, "bob-pc", "bob", "desk")
        rid = self.answered("bob", "lap", "bob-lap")
        with mock.patch("secret_window.show_allow", return_value=False) as shown:
            with self.assertRaisesRegex(SecretStoreError, "refused in the Allow window"):
                enrol.approve_step(self.admin, rid, display=match)
        self.assertEqual(shown.call_count, 1)
        self.assertNotIn(("bob", "lap"), self.computers())

    def test_one_person_under_two_spellings_is_refused(self):  # review 2, N1
        self.enrol_member(self.admin, self.pinned, "bob-pc", "Bob", "desk")
        rid, spy = self.answered("bob", "lap", "bob-lap"), Spy()
        with self.assertRaises(SecretStoreError) as caught:
            enrol.approve_step(self.admin, rid, display=spy.display, allow=spy.allow)
        self.assertEqual(str(caught.exception), enrol.SPELLED.format(known="Bob", login="bob"))
        self.assertEqual((spy.titles, spy.allows), ([], []))  # no window opened
        self.assertNotIn(("bob", "lap"), self.computers())
        self.assertNotIn("bob", self.admin.open().policy.doc["people"])

    def test_a_person_who_became_existing_in_the_words_window_is_not_added_to(self):  # review 2, N2
        rid = self.answered("bob", "lap", "bob-lap")

        def display(title, words):  # while the window is open, bob's other computer is enrolled
            self.enrol_member(self.admin, self.pinned, "bob-pc", "bob", "desk")
            return True
        with self.assertRaises(SecretStoreError) as caught:
            enrol.approve_step(self.admin, rid, display=display, allow=Spy().allow)
        self.assertEqual(str(caught.exception), enrol.CHANGED)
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
            return invite.invite_member(self.admin, "bob", ["ops"], spy.display, allow=spy.allow,
                                        say=said.append, clock=clock, sleep=clock.sleep), said
        except _Stop:
            return None, said

    def test_the_allow_window_names_the_login_and_the_computer(self):
        spy = Spy()
        computer, said = self.run_invite(spy)
        self.assertEqual(computer, "lap")
        self.assertEqual(spy.titles, [])
        self.assertEqual(spy.allows[0][0][2], "New computer: lap")
        self.assertTrue(any(line.startswith("Enrolment words: bob/lap: this gives it everything bob can read")
                            for line in said))
        self.assertEqual(len(spy.allows), 1)
        self.assertIn(("bob", "lap"), self.admin.open().policy.computers)

    def test_a_hook_that_names_still_open_gets_it(self):  # review L6
        class Watching(Spy):
            def allow(self, body, words, note, still_open=None):
                self.still_open = still_open
                self.standing = None if still_open is None else still_open()
                return super().allow(body, words, note)
        spy = Watching()
        computer, _said = self.run_invite(spy)
        self.assertEqual(computer, "lap")
        self.assertTrue(callable(spy.still_open))  # invite_member follows replacement: the page's window can close
        self.assertIs(spy.standing, True)  # a three-argument hook (Spy.allow, above) is called as before

    def test_a_refusal_through_the_invitation_enrols_nothing(self):
        spy = Spy(allowed=False)
        computer, said = self.run_invite(spy)
        self.assertIsNone(computer)
        self.assertTrue(any("Not enrolled" in line and enrol.REFUSED in line for line in said))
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
