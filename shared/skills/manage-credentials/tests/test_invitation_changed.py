"""The kept invitation when another administrator changes something between the window and the writes: see test_invitation.py."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import unittest
from unittest import mock

from test_invitation import CRM, InvitationCase, Stop
from test_secret_store_store import setUpModule, tearDownModule  # noqa: F401

from secret_store import SecretStoreError, invitation  # noqa: E402
from secret_store import team as team_ops  # noqa: E402
from team_relay import document  # noqa: E402
from team_relay import join as relay_join  # noqa: E402


class ChangedMeanwhileTest(InvitationCase):
    def other_admin(self):
        return self.member("ta", "alice", "laptop").open()

    def test_a_template_retired_while_the_window_is_open_gives_nothing(self):
        record = self.new(templates=["t-finance"])
        ask = self.allow

        def allow(*args):
            team_ops.template_retire(self.other_admin(), "t-finance")
            return ask(*args)
        self.allow = allow
        with self.assertRaises(SecretStoreError):
            self.run_it(record, self.joiner("carol", "mac", record["id"]), wait=30)
        self.assertEqual(self.has("carol", "mac"), self.NOTHING)

    def test_a_relay_login_changed_after_the_approval_is_shown_again(self):
        for answer, state in ((False, invitation.CANCELLED), (True, invitation.FINISHED)):
            person = "carol" if answer else "dave"
            record, first = self.new(person, relay=[CRM]), []

            def changed():
                if not first:
                    first.append(True)
                    store = self.other_admin()
                    document.change(self.relay.path, store.policy, store._identity().ed25519, lambda doc: doc["credentials"]
                                    ["highlevel"].update(note=f"changed for {person}"), "another change")
            self.relay.before, self.windows = changed, []
            ask = InvitationCase.allow
            self.allow = lambda body, words, note: ask(self, body, words, note) and (words is not None or answer)
            self.assertEqual(self.run_it(record, self.joiner(person, "mac", record["id"]))["state"], state)
            self.assertEqual([words is None for _body, words, _note in self.windows], [False, True])
            self.assertEqual(self.has(person, "mac")[2], answer)
            self.assertEqual(self.has(person, "mac")[4], answer)

    def test_a_computer_removed_before_the_second_write_gets_nothing_more(self):
        record = self.new()
        step = self.joiner("carol", "mac", record["id"])
        with mock.patch.object(relay_join, "waiting_key", side_effect=Stop):
            with self.assertRaises(Stop):
                self.run_it(record, step)
        team_ops.remove(self.other_admin(), "carol", "mac")
        with mock.patch.object(relay_join, "waiting_key", return_value="B" * 43 + "="):
            with self.assertRaises(SecretStoreError) as caught:
                self.run_it(record)
        self.assertIn("removed from the team", str(caught.exception))
        self.assertEqual(invitation.load(self.admin, record["id"])["state"], invitation.CANCELLED)
        self.assertEqual(self.has("carol", "mac")[2:], (False, None, False))

    def test_a_name_typed_in_another_case_ends_under_githubs_own_spelling(self):
        record = self.new("Carol")
        self.assertEqual(self.run_it(record, self.joiner("carol", "mac", record["id"]))["state"], invitation.FINISHED)
        self.assertEqual(self.has("carol", "mac"), self.ALL)
        self.assertEqual(invitation.kept(self.admin)[0]["login"], "carol")

    def test_a_commit_that_landed_though_it_reported_a_failure_is_taken_as_landed(self):
        record, real = self.new(), type(self.admin)._write

        def write(store, build, *args, **kwargs):
            real(store, build, *args, **kwargs)
            if store.config["person"] == "alice" and ("carol", "mac") in store.policy.computers and not lost:
                lost.append(True)
                raise SecretStoreError("the acknowledgement was lost")
        lost = []
        with mock.patch.object(type(self.admin), "_write", write):
            self.assertEqual(self.run_it(record, self.joiner("carol", "mac", record["id"]))["state"], invitation.FINISHED)
        self.assertEqual((lost, len(self.windows)), ([True], 1))

    def test_a_commit_that_never_landed_leaves_the_invitation_waiting(self):
        record, real, states = self.new(), type(self.admin)._write, []

        def write(store, build, *args, **kwargs):
            if store.config["person"] == "alice" and self.windows and not states:
                build()  # everything is checked and the approval saved; then the network goes
                states.append(invitation.load(self.admin, record["id"])["state"])
                raise SecretStoreError("no network")
            return real(store, build, *args, **kwargs)
        with mock.patch.object(type(self.admin), "_write", write), mock.patch.object(
                invitation.Grants, "landed", lambda grants, real=invitation.Grants.landed: (real(grants), states.append(
                    invitation.load(self.admin, record["id"])["state"]))[0]):
            self.assertEqual(self.run_it(record, self.joiner("carol", "mac", record["id"]))["state"], invitation.FINISHED)
        self.assertEqual(states[:2], [invitation.APPROVING, invitation.WAITING])
        self.assertEqual(self.has("carol", "mac"), self.ALL)

    def test_a_relay_key_removed_after_the_end_is_never_given_again(self):
        record = self.new()
        self.relay.after = mock.Mock(side_effect=Stop)  # off right after the version landed
        with self.assertRaises(Stop):
            self.run_it(record, self.joiner("carol", "mac", record["id"]))
        self.relay.after, store = None, self.other_admin()
        document.change(self.relay.path, store.policy, store._identity().ed25519,
                        lambda doc: doc["computers"].pop("carol"), "taken away")
        self.assertEqual(self.run_it(record)["state"], invitation.FINISHED)
        self.assertFalse(self.has("carol", "mac")[4])


if __name__ == "__main__":
    unittest.main()
