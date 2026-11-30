"""The assignment page (design team-credential-relay.md, 8.7): what it shows, what a tick changes, and
who can reach it: 127.0.0.1 only, the token, the same origin and host on every change. The team store
and the relay are stand-ins; every name is fictional."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import http.client
import json
import sys
import threading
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
        status = {"credentials": [{"name": "highlevel", "state": "serving", "ended": False, "uncertain": False}]}
        data = assign.state(store, RELAY, status, ["carol", "bob"])
        self.assertEqual([c["name"] for c in data["credentials"]], ["google-ads", "highlevel"])
        highlevel = data["credentials"][1]
        self.assertEqual((highlevel["state"], highlevel["people"], highlevel["direct"]),
                         ("serving", ["alice", "bob"], ["bob"]))
        self.assertEqual(data["credentials"][0]["state"], "not held")
        self.assertEqual([(p["login"], p["joined"]) for p in data["people"]],
                         [("alice", True), ("bob", True), ("carol", False)])
        self.assertTrue(data["people"][1]["computers"][0]["relay"])


class Ticks(unittest.TestCase):
    def setUp(self):
        self.store = team_store({"shared": [], "highlevel": ["bob"]})
        self.relay = json.loads(json.dumps(RELAY))
        self.changes = []

        def change_relay(change, message):
            change(self.relay)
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
        with mock.patch("secret_store.team.set_groups") as set_groups:
            self.assertEqual(self.assigner.person_credential("bob", "highlevel", False), "changed")
        set_groups.assert_called_once_with(self.store, "bob", [])
        with mock.patch("secret_store.team.set_groups") as set_groups:
            self.assertEqual(self.assigner.person_group("bob", "shared", False), "unchanged")
        set_groups.assert_not_called()

    def test_groups_on_a_credential_and_the_last_group_stays(self):
        self.assertEqual(self.assigner.credential_group("google-ads", "highlevel", True), "changed")
        self.assertEqual(self.relay["credentials"]["google-ads"]["groups"], ["highlevel", "shared"])
        with self.assertRaises(SecretStoreError):
            self.assigner.credential_group("highlevel", "highlevel", False)

    def test_someone_who_has_not_joined_cannot_be_ticked(self):
        with self.assertRaises(SecretStoreError):
            self.assigner.person_credential("carol", "highlevel", True)


class Access(unittest.TestCase):
    def setUp(self):
        self.acted = []
        self.page = page.Page(lambda: {"credentials": []}, lambda action: self.acted.append(action) or "changed")
        self.token = "fictional-token-55501"
        import http.server
        self.server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), page.make_handler(self.page, self.token))
        self.port = self.server.server_address[1]
        threading.Thread(target=self.server.serve_forever, daemon=True).start()
        self.addCleanup(self.server.server_close)
        self.addCleanup(self.server.shutdown)

    def request(self, method, path, headers=None, body=None):
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.request(method, path, body=body, headers=headers or {})
        answer = conn.getresponse()
        return answer.status, answer.getheaders(), answer.read()

    def good(self, **changes):
        headers = {"Cookie": f"relay_page={self.token}", "Origin": f"http://127.0.0.1:{self.port}",
                   "X-Relay-Page": self.token, "Content-Type": "application/json"}
        headers.update(changes)
        return {k: v for k, v in headers.items() if v is not None}

    def test_the_token_opens_the_page_and_sets_the_cookie(self):
        self.assertEqual(self.request("GET", "/")[0], 403)
        self.assertEqual(self.request("GET", "/?t=wrong")[0], 403)
        status, headers, _body = self.request("GET", f"/?t={self.token}")
        self.assertEqual(status, 200)
        cookie = dict(headers)["Set-Cookie"]
        self.assertIn("HttpOnly", cookie)
        self.assertIn("SameSite=Strict", cookie)
        self.assertEqual(self.request("GET", "/api/state", {"Cookie": f"relay_page={self.token}"})[0], 200)

    def test_a_change_needs_cookie_header_origin_and_host(self):
        body = json.dumps({"kind": "person-group", "login": "bob", "group": "shared", "on": True})
        self.assertEqual(self.request("POST", "/api/assign", self.good(), body)[0], 200)
        for bad in ({"Origin": "https://evil.example.net"}, {"X-Relay-Page": "wrong"}, {"Cookie": None},
                    {"Origin": None}, {"Host": "localhost"}):
            self.assertEqual(self.request("POST", "/api/assign", self.good(**bad), body)[0], 403, bad)
        self.assertEqual(len(self.acted), 1)

    def test_an_unknown_action_is_refused(self):
        body = json.dumps({"kind": "export-everything"})
        self.assertEqual(self.request("POST", "/api/assign", self.good(), body)[0], 400)


if __name__ == "__main__":
    unittest.main()
