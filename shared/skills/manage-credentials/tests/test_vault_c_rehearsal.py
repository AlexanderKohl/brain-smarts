"""The rehearsal of stage 1 of the one-command join (two real processes, throwaway stores) found four defects; one
test each, on real throwaway stores (test_vault_c_own_computer.py's case). 1: the join line add-computer prints is
pasted into a shell as it is (PowerShell 5.1 and zsh split it on spaces), so each fingerprint is one word, and
brain-vault join takes a fingerprint with or without spaces or quotes. 3: an administrator in no group approves
the own second computer by key and says Done; the new computer finishes too, once its computer is in the policy.
4: no words title is said where no words window is shown. Defect 2 (the relay enrolment left twice) is in
test_team_relay_join.py. Also: the new computer's lines say what to do on that computer. Every name and value is
fictional, and no window is shown."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import shlex
import unittest

from test_secret_store_store import setUpModule, tearDownModule  # noqa: F401
from test_secret_store_team import match
from test_secret_store_invite import Clock
from test_vault_c_own_computer import NEW, PERSON, OwnComputerCase, allowed

import brain_vault_join  # noqa: E402 (scripts on the path through test_vault_c_own_computer)
from secret_store import enrol, invite  # noqa: E402
from secret_store import team as team_ops  # noqa: E402


class PastedLineTest(OwnComputerCase):
    def test_the_printed_line_pasted_into_a_shell_is_accepted(self):
        self.add(Clock(self.play()))
        command = next(line for line in self.said if "brain-vault join" in line).strip()
        # The fixture's team address is a local folder; a real one is an https address, as here.
        command = command.replace(self.team.open()._remote_url(), "https://github.com/example-org/brain-team-secrets.git")
        words = shlex.split(command)  # zsh
        self.assertEqual(words, command.split())  # PowerShell 5.1: the same words, nothing quoted
        self.assertFalse(any(mark in command for mark in "\"'`$;&|"))
        self.assertEqual(words[:2], ["brain-vault", "join"])
        args = brain_vault_join.parse(words[2:])
        self.assertIsNotNone(args)
        self.assertEqual(args["--personal-fingerprint"], enrol.root_of(self.pinned))
        self.assertEqual(args["--team-fingerprint"], enrol.root_of(self.team_pin))

    def test_a_fingerprint_with_spaces_or_quotes_is_the_same_fingerprint(self):
        spaced = "AB12 cd34 ef56"
        for given in (spaced.split(), [spaced], [f'"{spaced}"'], ["'ab12cd34ef56'"], ['"AB12', "cd34", 'ef56"']):
            args = brain_vault_join.parse(["--personal-fingerprint", *given, "--team", "https://example.invalid/t.git",
                                           "--team-fingerprint", *given])
            self.assertEqual((args["--personal-fingerprint"], args["--team-fingerprint"]), ("ab12cd34ef56",) * 2, given)
        for words in (["--personal-fingerprint"], ["--personal-fingerprint", '""'], ["--team-fingerprint", "x"]):
            self.assertIsNone(brain_vault_join.parse(words), words)


class NoGroupTest(OwnComputerCase):
    def test_the_new_computer_finishes_when_its_administrator_is_in_no_group(self):
        team_ops.set_groups(self.team, PERSON, [])
        self.enrol(self.personal, self.new_personal, self.pinned)
        expected = enrol.Expected(NEW, self.keys_of(self.personal), self.team_pin)
        rid = enrol.request(self.new_team, self.team_pin, root=True)
        self.assertEqual(enrol.approve_step(self.team, rid), "answered")
        enrol.prove(self.new_team, rid, display=match)
        enrol.approve(self.team, rid, allow=allowed, expected=expected)  # the approver's side: done, no group
        clock = Clock()
        groups = invite.join_team(self.new_team, self.team_pin, lambda _t, _w: True, root=True, say=self.said.append,
                                  wait=invite.POLL * 5, clock=clock, sleep=clock.sleep)
        self.assertEqual(groups, [])
        self.assertIn((PERSON, NEW), self.new_team.policy.computers)
        self.assertFalse(any("group" in line for line in self.said))

    def test_a_new_person_still_waits_for_their_first_group(self):
        bob = self.member("c", "bob", "desk")
        rid = enrol.request(bob, self.team_pin)
        self.assertEqual(enrol.approve_step(self.team, rid), "answered")
        enrol.prove(bob, rid, display=match)
        self.assertEqual(enrol.approve_step(self.team, rid, display=match), "approved")
        clock = Clock()
        with self.assertRaisesRegex(Exception, "finish"):  # no group comes: it waits, then gives up
            invite.join_team(bob, self.team_pin, match, say=self.said.append, wait=invite.POLL * 3, clock=clock,
                             sleep=clock.sleep)
        self.assertTrue(any("adds you to a group" in line for line in self.said))


class SilentTitleTest(OwnComputerCase):
    def test_no_words_title_without_a_window_and_the_title_with_one(self):
        self.enrol(self.personal, self.new_personal, self.pinned)
        expected = enrol.Expected(NEW, self.keys_of(self.personal), self.team_pin)
        rid = enrol.request(self.new_team, self.team_pin, root=True)
        enrol.answer(self.team, rid)
        enrol.prove(self.new_team, rid, display=match)
        said = []
        enrol.approve(self.team, rid, allow=allowed, expected=expected, say=said.append)
        self.assertFalse(any(line.startswith("Enrolment words") for line in said), said)
        self.assertIn((PERSON, NEW), self.team.open().policy.computers)
        lap = self.member("c", PERSON, "lap")
        rid = enrol.request(lap, self.team_pin)
        enrol.answer(self.team, rid)
        enrol.prove(lap, rid, display=match)
        enrol.approve(self.team, rid, match, allow=allowed, say=said.append)
        self.assertTrue(any(line.startswith(f"Enrolment words: {PERSON}/lap") for line in said), said)


class NewComputerLinesTest(OwnComputerCase):
    def test_no_window_means_no_line_about_sending_words(self):
        self.enrol(self.personal, self.new_personal, self.pinned)
        expected = enrol.Expected(NEW, self.keys_of(self.personal), self.team_pin)

        def approver(_clock):
            chosen = invite.open_request(self.team.open(), PERSON, _clock(), expected=expected)
            if chosen and not (self.team.clone / "requests" / f"{chosen[0]}.answer.json").exists():
                enrol.answer(self.team, chosen[0])
            for path in (self.team.clone / "requests").glob("*.proof.json"):
                enrol.approve(self.team, path.name[:-len(".proof.json")], allow=allowed, expected=expected)
        clock = Clock(approver)
        invite.join_team(self.new_team, self.team_pin, lambda _t, _w: True, root=True, say=self.said.append,
                         after_words=None, clock=clock, sleep=clock.sleep)
        self.assertIn((PERSON, NEW), self.new_team.policy.computers)
        self.assertFalse(any("administrator" in line or "four words" in line for line in self.said), self.said)
        self.assertIn(invite.REQUESTED, self.said)


if __name__ == "__main__":
    unittest.main()
