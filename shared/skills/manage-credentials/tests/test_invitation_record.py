"""The kept invitation's record, its GitHub access, the notice and the switch: see test_invitation.py."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import unittest
from unittest import mock

from test_invitation import ADDRESS, CRM, GOOGLE, GitHub, InvitationCase
from test_secret_store_store import setUpModule, tearDownModule  # noqa: F401

from secret_store import SecretStoreError, invitation  # noqa: E402
from secret_store import team as team_ops  # noqa: E402


class TheRecordTest(InvitationCase):
    def test_what_cannot_be_given_is_refused_before_anything_is_sent(self):
        team_ops.share(self.admin, self.meta, person="bob")
        for what, why in (({"templates": ["t-none"]}, "no template"), ({"team": ["c-none"]}, "no login"),
                          ({"relay": ["c-none"]}, "no credential"), ({}, "at least one"),
                          ({"relay": [CRM], "accounts": {GOOGLE: ADDRESS}}, "does not give"),
                          ({"relay": [CRM], "accounts": {CRM: ADDRESS}}, "no account of a person"),
                          ({"templates": ["t-ops"], "accounts": {GOOGLE: "nobody"}}, "not an e-mail")):
            with self.assertRaises(SecretStoreError) as caught:
                invitation.new(self.admin.open(), self.relay.document(), "carol", **what)
            self.assertIn(why, str(caught.exception))
        self.assertEqual(invitation.kept(self.admin), [])

    def test_a_suspended_login_is_not_given_silently(self):
        team_ops.change_access(self.admin, self.meta, lambda access, _doc: access["suspended"].append("bob"))
        with self.assertRaises(SecretStoreError) as caught:
            self.new("bob", team=[self.meta])
        self.assertIn("suspended", str(caught.exception))

    def test_one_open_invitation_for_each_person(self):
        self.new()
        with self.assertRaises(SecretStoreError):
            self.new("Carol")

    def test_only_an_unapproved_invitation_runs_out(self):
        waiting = self.new()
        later = waiting["expires"] + 1
        approved = invitation.save(self.admin, {**waiting, "id": "a" * 16, "login": "dave"}, state=invitation.RELAY)
        states = {r["id"]: r["state"] for r in invitation.kept(self.admin, later)}
        self.assertEqual(states, {waiting["id"]: invitation.EXPIRED, approved["id"]: invitation.RELAY})

    def test_a_run_that_is_at_work_is_never_expired_under_its_window(self):
        record = self.new()
        with invitation._alone(self.admin, record):
            self.assertEqual(invitation.kept(self.admin, record["expires"] + 1)[0]["state"], invitation.WAITING)
        self.assertEqual(invitation.kept(self.admin, record["expires"] + 1)[0]["state"], invitation.EXPIRED)

    def test_an_approval_that_never_landed_runs_out_like_any_waiting_invitation(self):
        record = self.new()
        invitation.save(self.admin, record, state=invitation.APPROVING, approval={"computer": "mac"})
        self.assertEqual(self.run_it(record, later=invitation.VALID + 60)["state"], invitation.EXPIRED)
        self.assertEqual(self.windows, [])

    def test_an_expired_invitation_is_seen_as_expired_before_its_line_is_shown_again(self):
        record = self.new()
        self.assertEqual(invitation.look(self.admin, record["id"], self.relay)["state"], invitation.WAITING)
        self.assertEqual(invitation.look(self.admin, record["id"], self.relay, record["expires"] + 1)["state"], invitation.EXPIRED)

    def test_nothing_is_sent_for_an_invitation_cancelled_meanwhile(self):
        github, record = GitHub(), self.new()
        old = dict(record)
        invitation.cancel(self.admin, record, self.relay, github, self.said.append)
        with self.assertRaises(SecretStoreError):
            invitation.open_doors(self.admin, old, github, [("org/team", "push")])
        self.assertEqual((github.calls, invitation.kept(self.admin)[0]["state"]), ([], invitation.CANCELLED))

    def test_a_record_of_another_shape_is_named_and_never_run(self):
        record = self.new()
        path = invitation._path(self.admin, record["id"])
        path.write_text(path.read_text("utf-8").replace('"waiting"', '"given"'), "utf-8")
        self.assertEqual(invitation.kept(self.admin)[0]["state"], "unreadable")
        with self.assertRaises(SecretStoreError):
            self.run_it(record)

    def test_one_window_at_a_time_works_on_an_invitation(self):
        record = self.new()
        with invitation._alone(self.admin, record):
            with self.assertRaises(SecretStoreError) as caught:
                self.run_it(record)
        self.assertEqual(str(caught.exception), invitation.BUSY)


class GitHubAccessTest(InvitationCase):
    def test_cancelling_takes_back_only_what_this_invitation_gave_and_tries_again(self):
        github, record = GitHub([("org/relay", "carol")]), self.new()
        invitation.open_doors(self.admin, record, github, [("org/team", "push"), ("org/relay", "pull")])
        self.assertEqual(record["github"], ["org/team"])
        github.broken = {"org/team"}
        invitation.cancel(self.admin, record, self.relay, github, self.said.append)
        self.assertEqual((record["state"], record["github"]), (invitation.CANCELLED, ["org/team"]))
        github.broken = set()
        self.assertTrue(invitation.take_back(self.admin, record, github))
        self.assertEqual(github.members, {("org/relay", "carol")})

    def test_nothing_is_taken_back_from_a_person_in_the_team(self):
        github, record = GitHub(), self.new("bob", relay=[CRM])
        invitation.open_doors(self.admin, record, github, [("org/team", "push")])
        invitation.cancel(self.admin, record, self.relay, github, self.said.append)
        self.assertEqual(github.members, {("org/team", "bob")})


class NoticeTest(InvitationCase):
    def test_without_a_page_the_notice_comes_before_the_window_and_decides_nothing(self):
        import secret_window
        order = []
        with mock.patch.object(secret_window, "show_notice", lambda text, _open: order.append(text)), \
                mock.patch.object(secret_window, "show_allow", lambda body, *_rest: order.append("allow") or False):
            self.assertFalse(invitation._noticed(self.admin, "carol")(["body"], ["one"], None))
        self.assertEqual(order[1:], ["allow"])
        self.assertIn("carol's computer is ready to join", order[0])
        self.assertIn("on laptop", order[0])


class SwitchTest(unittest.TestCase):
    def test_it_is_off_until_the_trial_has_passed(self):
        self.assertFalse(invitation.offered({}))
        self.assertTrue(invitation.offered({invitation.SWITCH: "1"}))


if __name__ == "__main__":
    unittest.main()
