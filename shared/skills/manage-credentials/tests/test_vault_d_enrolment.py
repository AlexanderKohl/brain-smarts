"""Packet D of the one-command join (plan credential-one-command-join-stage1-plan.md, sections 2, 3 and 5):
the administrator follows the newer request of the same login and the same computer and ends the old one,
ignores another computer's request, never lets an open words window approve a request other than its own
(enrol.approve replaced, secret_window.show_words still_open), the three console commands refuse a stdin
that is not a console before any store opens, and the next-step lines after an enrolment. Throwaway stores
and a fake tkinter; every name and value is fictional, and no window is shown."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import contextlib
import io
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

from test_secret_store_store import setUpModule, tearDownModule  # noqa: F401
from test_secret_store_team import match
from test_secret_store_invite import Clock, InviteCase

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import brain_secrets  # noqa: E402
import console_check  # noqa: E402
import secret_window  # noqa: E402
from secret_store import SecretStoreError, enrol, invite  # noqa: E402

SWITCHED = "A newer request from bob/desk replaced the one being followed; following the new one."


def answered(store, rid):
    return (store.clone / "requests" / f"{rid}.answer.json").exists()


class RequestSwitchTest(InviteCase):
    def test_the_newer_request_of_the_same_computer_is_followed_and_the_old_one_ended(self):
        member, rid = self.member("bob-pc", "bob", "desk"), {}

        def play(clock):
            if clock.ticks == 1:
                rid["old"] = enrol.request(member, self.pinned, clock.now)
            elif clock.ticks == 2:
                rid["new"] = enrol.request(member, self.pinned, clock.now)  # the same computer asks again
            elif clock.ticks == 3:
                enrol.prove(member, rid["new"], display=match, now=clock.now)

        clock = Clock(play)
        computer = invite.invite_member(self.admin, "bob", ["ops"], match, say=self.said.append,
                                        clock=clock, sleep=clock.sleep)
        self.assertEqual(computer, "desk")
        self.assertIn(SWITCHED, self.said)
        self.assertIsNone(enrol._load_pending(self.admin, rid["old"]))  # the old attempt is ended here
        self.assertIn(("bob", "desk"), self.admin.open().policy.computers)

    def test_another_computers_request_is_ignored(self):
        desk, lap, rid = self.member("bob-pc", "bob", "desk"), self.member("bob-lap", "bob", "lap"), {}

        def play(clock):
            if clock.ticks == 1:
                rid["desk"] = enrol.request(desk, self.pinned, clock.now)
            elif clock.ticks == 2:
                rid["lap"] = enrol.request(lap, self.pinned, clock.now)  # newer, but another computer
            elif clock.ticks == 3:
                enrol.prove(desk, rid["desk"], display=match, now=clock.now)

        clock = Clock(play)
        computer = invite.invite_member(self.admin, "bob", ["ops"], match, say=self.said.append,
                                        clock=clock, sleep=clock.sleep)
        self.assertEqual(computer, "desk")
        self.assertFalse(any("replaced" in line for line in self.said))
        self.assertFalse(answered(self.admin, rid["lap"]))
        self.assertNotIn(("bob", "lap"), self.admin.open().policy.computers)

    def test_a_window_closed_by_a_newer_request_is_no_mismatch_and_a_fresh_window_follows(self):
        member, rid, windows = self.member("bob-pc", "bob", "desk"), {}, []

        def play(clock):
            if clock.ticks == 1:
                rid["old"] = enrol.request(member, self.pinned, clock.now)
            elif clock.ticks == 2:
                enrol.prove(member, rid["old"], display=match, now=clock.now)
            elif clock.ticks == 3 and "new" in rid:
                enrol.prove(member, rid["new"], display=match, now=clock.now)

        clock = Clock(play)

        def window(title, words):
            windows.append(list(words))
            if len(windows) == 1:  # while it is open the same computer asks again; still_open closes it
                clock.now += invite.POLL
                rid["new"] = enrol.request(member, self.pinned, clock.now)
                return False
            return True

        computer = invite.invite_member(self.admin, "bob", ["ops"], window, say=self.said.append,
                                        clock=clock, sleep=clock.sleep)
        self.assertEqual(computer, "desk")
        self.assertEqual(len(windows), 2)
        self.assertNotEqual(windows[0], windows[1])  # a fresh window for the new request
        self.assertIn(SWITCHED, self.said)
        self.assertFalse(any("did not match" in line for line in self.said))
        self.assertIn(("bob", "desk"), self.admin.open().policy.computers)


class ApproveReplacedTest(InviteCase):
    def test_approve_ends_without_a_mismatch_when_replaced(self):
        member = self.member("bob-pc", "bob", "desk")
        rid = enrol.request(member, self.pinned)
        enrol.answer(self.admin, rid)
        enrol.prove(member, rid, display=match)
        shown = []
        with self.assertRaises(enrol.Replaced) as caught:
            enrol.approve(self.admin, rid, lambda t, w: shown.append(w) or True, replaced=lambda: True)
        self.assertIsInstance(caught.exception, SecretStoreError)
        self.assertNotIn("mismatch", str(caught.exception))
        self.assertEqual(shown, [])  # no window for a request already replaced
        self.assertIsNone(enrol._load_pending(self.admin, rid))
        self.assertNotIn(("bob", "desk"), self.admin.open().policy.computers)


class FakeRoot:
    def __init__(self):
        self.timers, self.destroyed = [], False

    def after(self, ms, callback):
        self.timers.append((ms, callback))

    def destroy(self):
        self.destroyed = True

    def mainloop(self):
        while self.timers and not self.destroyed:
            _ms, callback = self.timers.pop(0)
            callback()

    def __getattr__(self, name):
        return lambda *a, **k: None


class FakeWidget:
    made = []

    def __init__(self, *args, **kwargs):
        self.kwargs = kwargs
        FakeWidget.made.append(self)

    def pack(self, *args, **kwargs):
        return None


def fake_tkinter():
    module = types.ModuleType("tkinter")
    module.TclError = type("TclError", (Exception,), {})
    module.Tk, module.Frame, module.Label, module.Button = FakeRoot, FakeWidget, FakeWidget, FakeWidget
    return module


class StillOpenTest(unittest.TestCase):
    def setUp(self):
        FakeWidget.made = []
        patcher = mock.patch.dict(sys.modules, {"tkinter": fake_tkinter()})
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_window_closes_with_false_once_still_open_says_false(self):
        asked = []
        result = secret_window.show_words("Enrolment words: bob/desk", ["w"] * 4,
                                          still_open=lambda: asked.append(1) and False)
        self.assertIs(result, False)
        self.assertEqual(len(asked), 1)

    def test_polled_every_two_seconds_and_a_match_while_open_is_true(self):
        polls = []

        def still_open():
            polls.append(1)
            if len(polls) == 2:  # the person presses "They match" between two polls
                next(b for b in FakeWidget.made if b.kwargs.get("text") == "They match").kwargs["command"]()
            return True

        self.assertIs(secret_window.show_words("t", ["w"] * 4, still_open=still_open), True)
        self.assertEqual(secret_window.STILL_OPEN_POLL_MS, 2000)


class ConsoleTest(unittest.TestCase):
    def run_main(self, argv, **hooks):
        out, err = io.StringIO(), io.StringIO()
        with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = brain_secrets.main(argv, **hooks)
        return code, out.getvalue(), err.getvalue()

    def test_the_three_commands_refuse_a_stdin_that_is_not_a_console_before_any_store_opens(self):
        def no_store():
            raise AssertionError("a store was made before the console check")

        with mock.patch.object(console_check, "console_stdin", return_value=False):
            for argv in (["enrol-approve", "--request", "0" * 16], ["enrol-approve", "--team", "--request", "0" * 16],
                         ["invite", "--login", "bob", "--group", "ops"], ["add-computer"]):
                code, out, err = self.run_main(argv, store_factory=no_store, team_factory=no_store)
                self.assertEqual(code, 2, argv)
                self.assertIn(console_check.NOT_A_CONSOLE, err)

    def test_next_step_lines_after_the_computer_is_enrolled(self):
        store = mock.Mock()
        with mock.patch.object(console_check, "console_stdin", return_value=True), \
                mock.patch.object(enrol, "approve_step", return_value="approved"):
            _code, personal, _e = self.run_main(["enrol-approve", "--request", "0" * 16], store_factory=lambda: store)
            _code, team, _e = self.run_main(["enrol-approve", "--team", "--request", "0" * 16],
                                            team_factory=lambda: store)
        self.assertEqual(personal.splitlines(), ["The computer is enrolled.",
                                                 "Next: nothing; the new computer finishes by itself."])
        self.assertEqual(team.splitlines(), [
            "The computer is enrolled.",
            "Next: when the team has a relay, run brain_secrets.py relay-admit --waiting LOGIN/COMPUTER here, or "
            "brain-vault add-computer next time, which does both."])


if __name__ == "__main__":
    unittest.main()
