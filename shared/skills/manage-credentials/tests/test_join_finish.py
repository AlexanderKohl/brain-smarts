"""The end of the one-line join: each login that needs the person's own account is offered, and every login is read once. The
relay is a stand-in; what the person may use is decided by the real access rules. Every name is fictional."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import join_finish  # noqa: E402
import secret_window  # noqa: E402
from team_relay import commands  # noqa: E402
from team_relay.client import RelayRefused, RelayUnreachable  # noqa: E402

POLICY = {"schema": 2, "administrators": ["ann"], "templates": {"t-one": {"name": "One", "people": ["bob"], "retired": False}},
          "people": {"ann": {"computers": {}}, "bob": {"computers": {}}}, "suspended_people": []}


def record(provider, people=("bob",), **more):
    return {"provider": provider, "owner": "ann", "co_managers": [], "people": list(people), "templates": [],
            "suspended": [], "hosts": [f"{provider}.example.com"], "allow": [], **more}


GOOGLE = record("google-workspace", per_person=True, accounts={"bob": "bob@example.com"})


class Relay:
    def __init__(self, states=None, status=200, error=None):
        self.states, self.status, self.error, self.calls = dict(states or {}), status, error, []

    def signin_status(self, name):
        return {"state": self.states.get(name, "not-connected"), "account": "bob@example.com"}

    def _read(self, *what):
        self.calls.append(what)
        if self.error:
            raise self.error
        return types.SimpleNamespace(status=self.status)

    def call(self, name, method, url):
        return self._read(name, method, url)

    def locations(self, name):
        return self._read(name, "locations")


class Finish(unittest.TestCase):
    def finish(self, relay, records, connect=None, signin=None):
        self.said = []
        view = types.SimpleNamespace(records=records)
        return join_finish.finish(relay, view, POLICY, "bob", connect=connect or mock.Mock(return_value=False),
                                  signin=signin or mock.Mock(return_value=0), say=self.said.append)

    def test_connects_what_needs_it_reads_each_login_and_says_works(self):
        relay = Relay()
        connect, signin = mock.Mock(return_value=True), mock.Mock(return_value=0)
        left = self.finish(relay, {"highlevel": record("highlevel"), "google-workspace": GOOGLE}, connect, signin)
        self.assertEqual((left, self.said), ([], ["Google: works.", "HighLevel: works."]))
        connect.assert_called_once_with("Google", "bob@example.com")
        signin.assert_called_once_with(relay, "google-workspace")
        self.assertTrue(all(call[1] in ("GET", "locations") for call in relay.calls))

    def test_not_now_asks_nothing_of_the_relay_and_leaves_the_join_open(self):
        relay, signin = Relay(), mock.Mock()
        self.assertEqual(self.finish(relay, {"google-workspace": GOOGLE}, signin=signin), ["google-workspace"])
        signin.assert_not_called()
        self.assertEqual(relay.calls, [])
        self.assertIn("not connected yet", self.said[0])

    def test_a_connected_login_is_not_asked_for_again(self):
        connect = mock.Mock()
        self.assertEqual(self.finish(Relay({"google-workspace": "serving"}), {"google-workspace": GOOGLE}, connect), [])
        connect.assert_not_called()

    def test_a_login_the_person_may_not_use_is_never_touched(self):
        relay = Relay()
        records = {"google-workspace": {**GOOGLE, "people": []}, "highlevel": {**record("highlevel"), "suspended": ["bob"]}}
        self.assertEqual(self.finish(relay, records), [])
        self.assertEqual((relay.calls, self.said), ([], ["You have no login at the relay yet."]))

    def test_no_account_named_is_the_administrators_to_mend(self):
        connect = mock.Mock()
        self.assertEqual(self.finish(Relay(), {"google-workspace": {**GOOGLE, "accounts": {}}}, connect), ["google-workspace"])
        connect.assert_not_called()
        self.assertIn("administrator", self.said[0])

    def test_a_read_that_fails_is_named_and_the_others_go_on(self):
        for relay, why in ((Relay(status=403), "403"), (Relay(error=RelayRefused("not-granted", "x")), "not-granted"),
                           (Relay(error=RelayUnreachable("x")), "did not answer")):
            left = self.finish(relay, {"highlevel": record("highlevel"), "xero": record("xero", test="/connections")})
            if why == "403":  # HighLevel's catalogue answers without a provider status
                self.assertEqual(left, ["xero"])
            else:
                self.assertEqual(left, ["highlevel", "xero"])
            self.assertIn(why, self.said[-1])

    def test_a_login_with_no_known_read_is_not_called_broken(self):
        relay = Relay()
        self.assertEqual(self.finish(relay, {"other": record("other")}), [])
        self.assertEqual((relay.calls, len(self.said)), ([], 1))

    def test_a_sign_in_not_finished_is_not_works(self):
        left = self.finish(Relay(), {"google-workspace": GOOGLE}, mock.Mock(return_value=True), mock.Mock(return_value=1))
        self.assertEqual(left, ["google-workspace"])


class Window(unittest.TestCase):
    def test_connect_uses_the_approvals_own_window_and_says_what_it_means(self):
        with mock.patch.object(secret_window, "show_allow", return_value=True) as shown:
            self.assertTrue(secret_window.show_connect("Google", "bob@example.com", commands.DISCLOSURE))
        body, words, note = shown.call_args.args
        self.assertIn(commands.DISCLOSURE, body)
        self.assertIn("Your account: bob@example.com", body)
        self.assertIsNone(words)
        self.assertEqual(shown.call_args.kwargs["texts"][2:], ("Not now", "Connect"))


if __name__ == "__main__":
    unittest.main()
