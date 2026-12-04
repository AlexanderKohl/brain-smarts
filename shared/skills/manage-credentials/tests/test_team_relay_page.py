"""The relay assignment (design team-credential-relay.md, 8.7): what it shows and what a tick changes,
and the tick code team_relay/page.py keeps for the credential admin page (design
credential-admin-page.md 1.8 row 1D); who can reach the ticks is tested on the admin page's listener in
tests/test_admin_page_server.py. The team store and the relay are stand-ins; every name is fictional."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import json
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from secret_store import SecretStoreError  # noqa: E402
from team_relay import assign, page  # noqa: E402


def team_store(groups, people=("alice", "bob"), admins=("alice",)):
    doc = {"groups": {g: list(m) for g, m in groups.items()}, "administrators": list(admins),
           "people": {p: {"computers": {"laptop": {}}, "disabled_refresher": []} for p in people}}
    return SimpleNamespace(policy=SimpleNamespace(doc=doc), open=lambda: None)


RELAY = {"computers": {"bob": {"laptop": "k"}},
         "credentials": {"highlevel": {"provider": "highlevel", "groups": ["highlevel"]},
                         "google-ads": {"provider": "google-ads", "groups": ["shared"]}}}


class State(unittest.TestCase):
    def test_rows_columns_and_people_not_yet_joined(self):
        store = team_store({"shared": [], "highlevel": ["bob"]})
        status = {"credentials": [{"name": "highlevel", "state": "serving", "ended": False, "uncertain": True}]}
        data = assign.state(store, RELAY, status, ["carol", "bob", "Bob"])  # GitHub logins ignore case
        self.assertEqual([c["name"] for c in data["credentials"]], ["google-ads", "highlevel"])
        highlevel = data["credentials"][1]
        self.assertEqual((highlevel["state"], highlevel["people"], highlevel["direct"]),
                         ("serving", ["bob"], ["bob"]))  # an administrator uses a credential only through a group
        self.assertEqual((highlevel["ended"], highlevel["uncertain"]), (False, True))
        self.assertEqual(data["credentials"][0]["state"], "not held")
        self.assertEqual([(p["login"], p["joined"]) for p in data["people"]],
                         [("alice", True), ("bob", True), ("carol", False)])
        self.assertTrue(data["people"][1]["computers"][0]["relay"])

    def test_who_has_connected_their_own_account(self):
        store = team_store({"mail": ["alice", "bob"]})
        accounts = {"alice": "alice@example.com", "bob": "bob@example.com"}
        relay = {"computers": {}, "credentials": {"google-workspace": {
            "provider": "google-workspace", "groups": ["mail"], "per_person": True, "accounts": accounts}}}
        status = {"credentials": [{"name": "google-workspace", "state": "serving", "ended": False, "uncertain": False}],
                  "grants": [{"credential": "google-workspace", "person": "bob", "state": "serving", "ended": False,
                              "uncertain": False, "account": "Bob@example.com"},
                             {"credential": "google-workspace", "person": "alice", "state": "serving", "ended": True,
                              "uncertain": False, "account": "alice@example.com"}]}
        row = assign.state(store, relay, status, [])["credentials"][0]
        self.assertEqual((row["per_person"], row["connected"]), (True, ["bob"]))  # an ended grant is not connected
        accounts["bob"] = "bob.new@example.com"  # a grant made for an account no longer assigned is not either
        self.assertEqual(assign.state(store, relay, status, [])["credentials"][0]["connected"], [])


class Ticks(unittest.TestCase):
    def setUp(self):
        self.store = team_store({"shared": [], "highlevel": ["bob"]})
        self.relay = json.loads(json.dumps(RELAY))
        self.changes = []

        def change_relay(change, message):  # as document.change: the change runs on the current document
            from team_relay import document
            try:
                change(self.relay)
            except document.Unchanged:
                return None
            self.changes.append(message)
            return "commit"
        self.assigner = assign.Assigner(self.store, change_relay, lambda: self.relay)

    def test_a_person_gets_a_credential_through_its_own_group(self):
        with mock.patch("secret_store.team.create_groups",
                        side_effect=lambda team, names: [team.policy.doc["groups"].setdefault(n, []) for n in names]), \
                mock.patch("secret_store.team.set_groups") as set_groups:
            self.assertEqual(self.assigner.person_credential("bob", "google-ads", True), "changed")
        self.assertIn("google-ads", self.relay["credentials"]["google-ads"]["groups"])
        set_groups.assert_called_once_with(self.store, "bob", ["google-ads", "highlevel"])

    def test_taking_it_away_leaves_other_groups(self):
        self.store.policy.doc["groups"]["shared"].append("bob")
        with mock.patch("secret_store.team.set_groups") as set_groups:
            self.assertEqual(self.assigner.person_credential("bob", "highlevel", False), "changed")
        set_groups.assert_called_once_with(self.store, "bob", ["shared"])
        self.store.policy.doc["groups"]["shared"].remove("bob")
        with mock.patch("secret_store.team.set_groups") as set_groups:
            self.assertEqual(self.assigner.person_group("bob", "shared", False), "unchanged")
        set_groups.assert_not_called()

    def test_groups_on_a_credential_and_the_last_group_stays(self):
        self.assertEqual(self.assigner.credential_group("google-ads", "highlevel", True), "changed")
        self.assertEqual(self.relay["credentials"]["google-ads"]["groups"], ["highlevel", "shared"])
        with self.assertRaises(SecretStoreError):
            self.assigner.credential_group("highlevel", "highlevel", False)

    def test_a_group_with_other_members_is_not_put_on_the_credential_by_a_person_tick(self):
        self.store.policy.doc["groups"]["google-ads"] = ["dave"]
        with mock.patch("secret_store.team.set_groups") as set_groups:
            with self.assertRaises(SecretStoreError):
                self.assigner.person_credential("bob", "google-ads", True)
        set_groups.assert_not_called()
        self.assertNotIn("google-ads", self.relay["credentials"]["google-ads"]["groups"])

    def test_a_failed_record_change_takes_the_person_out_again(self):
        def refuse(change, message):
            raise SecretStoreError("the change to relay.json could not be pushed; nothing changed")
        self.assigner.change_relay = refuse
        self.store.policy.doc["groups"]["google-ads"] = []
        with mock.patch("secret_store.team.set_groups") as set_groups:
            with self.assertRaises(SecretStoreError):
                self.assigner.person_credential("bob", "google-ads", True)
        self.assertEqual(set_groups.call_args_list, [mock.call(self.store, "bob", ["google-ads", "highlevel"]),
                                                     mock.call(self.store, "bob", ["highlevel"])])

    def test_the_last_group_is_judged_on_the_current_document(self):
        self.relay["credentials"]["google-ads"]["groups"] = ["highlevel", "shared"]
        stale = self.assigner.change_relay

        def meanwhile(change, message):  # another computer took "shared" off before this tick's change ran
            self.relay["credentials"]["google-ads"]["groups"] = ["highlevel"]
            return stale(change, message)
        self.assigner.change_relay = meanwhile
        with self.assertRaises(SecretStoreError):
            self.assigner.credential_group("google-ads", "highlevel", False)
        self.assertEqual(self.relay["credentials"]["google-ads"]["groups"], ["highlevel"])

    def test_a_group_holding_store_entries_or_on_another_credential_is_refused(self):
        self.store.policy.doc["groups"]["google-ads"] = []
        self.store.policy.doc["assignments"] = {"grant-1": {"group": "google-ads"}}
        with self.assertRaises(SecretStoreError):
            self.assigner.person_credential("bob", "google-ads", True)
        del self.store.policy.doc["assignments"]
        self.relay["credentials"]["highlevel"]["groups"].append("google-ads")
        with mock.patch("secret_store.team.set_groups") as set_groups:
            with self.assertRaises(SecretStoreError):
                self.assigner.person_credential("bob", "google-ads", True)
        set_groups.assert_not_called()

    def test_a_credential_the_relay_does_not_hold_makes_no_group(self):
        with mock.patch("secret_store.team.create_groups") as create_groups:
            with self.assertRaises(SecretStoreError):
                self.assigner.person_credential("bob", "no-such-app", True)
        create_groups.assert_not_called()

    def test_someone_who_has_not_joined_cannot_be_ticked(self):
        with self.assertRaises(SecretStoreError):
            self.assigner.person_credential("carol", "highlevel", True)


class TickCheck(unittest.TestCase):
    """What team_relay/page.py keeps (design credential-admin-page.md 1.8 row 1D): the tick check and
    dispatch the admin page's POST /api/assign reuses; its listener is tests/test_admin_page_server.py."""

    def test_only_the_three_ticks_with_good_names(self):
        self.assertEqual(page.check({"kind": "person-group", "login": "bob", "group": "shared", "on": True}),
                         {"kind": "person-group", "on": True, "login": "bob", "group": "shared"})
        for bad in ({"kind": "export-everything"}, None, [], {"kind": "person-group", "login": "bob", "group": "x"},
                    {"kind": "person-group", "login": "bob", "group": "shared", "on": "yes"},
                    {"kind": "person-group", "login": "b ob", "group": "shared", "on": True},
                    {"kind": "person-group", "login": "bob", "group": "shared", "on": True, "extra": 1},
                    {"kind": "credential-group", "login": "bob", "group": "shared", "on": True}):
            with self.assertRaises(SecretStoreError):
                page.check(bad)

    def test_act_calls_the_assigner_for_its_tick(self):
        calls = []
        fake = SimpleNamespace(**{name: (lambda *a, n=name: calls.append((n, *a)) or "changed")
                                  for name in ("credential_group", "person_credential", "person_group")})
        self.assertEqual(page.act(fake, {"kind": "credential-group", "credential": "hl", "group": "ops", "on": False}),
                         "changed")
        page.act(fake, {"kind": "person-credential", "login": "bob", "credential": "hl", "on": True})
        page.act(fake, {"kind": "person-group", "login": "bob", "group": "ops", "on": True})
        self.assertEqual(calls, [("credential_group", "hl", "ops", False), ("person_credential", "bob", "hl", True),
                                 ("person_group", "bob", "ops", True)])
        with self.assertRaises(SecretStoreError):
            page.act(fake, {"kind": "export-everything"})

    def test_only_an_administrator_gets_an_assigner(self):
        team = team_store({"shared": []})
        team._identity = lambda: SimpleNamespace(person="bob")
        with mock.patch("team_relay.client.for_this_computer", lambda admin=False: (None, (team, None, None))):
            with self.assertRaisesRegex(SecretStoreError, "only an administrator"):
                page.for_this_computer()
        team._identity = lambda: SimpleNamespace(person="alice")
        with mock.patch("team_relay.client.for_this_computer", lambda admin=False: (None, (team, None, None))):
            self.assertIsInstance(page.for_this_computer(), assign.Assigner)


if __name__ == "__main__":
    unittest.main()
