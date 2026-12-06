"""The inventory of the credential admin page (design credential-admin-page.md 1.2, 1.3, 1.7 and 1.9;
packet 1G): loaded on demand under one lock, the relay document verified before it is shown, field
names only and never a value, a home that fails carries a registered code and the terminal command
while the others load, and the shape is schemas/inventory.json. Stub stores and a stub relay carry
sentinel values and hostile texts; nothing real is opened."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import json
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(HERE))

from admin_page_fixtures import SENTINEL, STATUS, Base, Client, Store, validate  # noqa: E402
from admin_page import codes, health, inventory  # noqa: E402
from secret_store.errors import SecretStoreError  # noqa: E402

INVENTORY = json.loads((SCRIPTS / "admin_page" / "schemas" / "inventory.json").read_text("utf-8"))
OTHERS = {"code.json": json.loads((SCRIPTS / "admin_page" / "schemas" / "code.json").read_text("utf-8"))}


class InventoryTests(Base):
    def test_matches_schema(self):
        data = self.load()
        self.assertEqual(validate(data, INVENTORY, INVENTORY, OTHERS), [])

    def test_no_value_and_no_foreign_text(self):
        text = json.dumps(self.load())
        self.assertNotIn(SENTINEL, text)
        self.assertNotIn("does not open", text)

    def test_document_verified_before_shown(self):
        self.load()
        self.assertEqual(self.verified, [12])

    def test_verify_failure_is_a_code_and_others_load(self):
        def bad(doc, policy):
            raise SecretStoreError("forged " + SENTINEL)
        data = self.load(verify=bad)
        self.assertEqual(data["homes"]["relay"]["state"], "failed")
        self.assertEqual(data["homes"]["relay"]["code"], "verify-failed")
        self.assertIn("relay-status", data["homes"]["relay"]["command"])
        self.assertFalse([c for c in data["credentials"] if c["home"] == "relay"])
        self.assertTrue([c for c in data["credentials"] if c["home"] == "team"])
        self.assertNotIn(SENTINEL, json.dumps(data))
        self.assertEqual(validate(data, INVENTORY, INVENTORY, OTHERS), [])

    def test_pull_failure(self):
        def bad(clone):
            raise SecretStoreError("git " + SENTINEL)
        data = self.load(pull=bad)
        self.assertEqual(data["homes"]["relay"]["code"], "clone-unavailable")
        self.assertEqual(validate(data, INVENTORY, INVENTORY, OTHERS), [])

    def test_team_failure_is_a_code(self):
        data = self.load(team_fail=SecretStoreError("boom " + SENTINEL))
        self.assertEqual(data["homes"]["team"], {"state": "failed", "code": "store-unavailable",
                                                 "command": data["homes"]["team"]["command"]})
        self.assertEqual(data["homes"]["personal"]["state"], "loaded")
        self.assertEqual(data["homes"]["relay"]["state"], "not-configured")
        self.assertNotIn(SENTINEL, json.dumps(data))
        self.assertEqual(validate(data, INVENTORY, INVENTORY, OTHERS), [])

    def test_a_home_carries_structured_fields_only_and_status_is_never_called(self):
        """store.status() is free text and opens a hand-over file to name it: the page never calls
        it; a home is its state, a registered code, the terminal command, the epoch and (1.2.0) whether its
        newest commit is on GitHub."""
        calls = []

        def status(store):
            calls.append(store)
            return "Hand-over file " + SENTINEL
        original = Store.status
        Store.status = status
        try:
            data = self.load()
            failed = self.load(team_fail=SecretStoreError("boom"))
        finally:
            Store.status = original
        self.assertEqual(calls, [])
        for loaded in (data, failed):
            for home in loaded["homes"].values():
                self.assertLessEqual(set(home), {"state", "code", "command", "epoch", "on_github"})
            self.assertNotIn(SENTINEL, json.dumps(loaded))
            self.assertEqual(validate(loaded, INVENTORY, INVENTORY, OTHERS), [])
        self.assertNotIn("status", INVENTORY["$defs"]["home"]["properties"])

    def test_publication_fields_of_the_latest_change(self):
        """1.2.0: the policy epoch the relay serves, and whether each loaded home's newest commit is on
        GitHub; unknown (null) when that cannot be told, never a guess."""
        data = self.load(published=lambda team, clone: (True, False))
        self.assertEqual(data["relay"]["served_policy_epoch"], STATUS["policy_epoch"])
        self.assertEqual((data["homes"]["team"]["on_github"], data["homes"]["relay"]["on_github"]), (True, False))
        self.assertNotIn("on_github", data["homes"]["personal"])
        self.assertEqual(validate(data, INVENTORY, INVENTORY, OTHERS), [])
        for published in (None, lambda team, clone: (_ for _ in ()).throw(RuntimeError(SENTINEL)),
                          lambda team, clone: ("yes", 1)):
            data = self.load(published=published)
            self.assertEqual((data["homes"]["team"]["on_github"], data["homes"]["relay"]["on_github"]), (None, None))
            self.assertNotIn(SENTINEL, json.dumps(data))
        down = self.load(client=Client(error=type("RelayUnreachable", (Exception,), {})(SENTINEL)))
        self.assertNotIn("served_policy_epoch", {k: v for k, v in down["relay"].items() if v is not None})
        self.assertEqual(validate(down, INVENTORY, INVENTORY, OTHERS), [])

    def test_relay_unreachable(self):
        data = self.load(client=Client(error=type("RelayUnreachable", (Exception,), {})(SENTINEL)))
        self.assertEqual(data["relay"]["state"], "not reachable")
        self.assertEqual(data["relay"]["code"], "relay-not-reachable")
        relay = [c for c in data["credentials"] if c["home"] == "relay"]
        self.assertEqual({c["health"] for c in relay}, {"unknown"})
        self.assertNotIn(SENTINEL, json.dumps(data))
        self.assertEqual(validate(data, INVENTORY, INVENTORY, OTHERS), [])

    def test_not_configured(self):
        data = self.load(team=False, personal=False)
        self.assertEqual(data["homes"]["team"]["state"], "not-configured")
        self.assertEqual(data["homes"]["team"]["code"], "store-not-configured")
        self.assertEqual(data["credentials"], [])
        self.assertEqual(validate(data, INVENTORY, INVENTORY, OTHERS), [])

    def test_rows(self):
        data = self.load()
        rows = {(c["home"], c["name"]): c for c in data["credentials"]}
        self.assertEqual(rows[("team", "Stripe")]["fields"], ["account", "api_key"])
        self.assertEqual(rows[("team", "Stripe")]["kind"], "static")
        self.assertEqual(rows[("team", "Stripe")]["users"], {"people": ["alice", "bob"], "groups": ["ops"]})
        hl = rows[("team", "HighLevel")]
        self.assertEqual((hl["kind"], hl["refresher"], hl["health"]), ("shared-signin", "alice/laptop", "serving"))
        self.assertEqual(hl["fields"], ["oauth_token_json"])
        self.assertEqual(rows[("team", "Remote")]["health"], "unknown")  # another computer refreshes it
        self.assertEqual(rows[("personal", "Gmail")]["health"], "disabled on this computer")
        self.assertNotIn(("team", "Secret"), rows)  # a group this computer cannot read
        self.assertEqual(rows[("relay", "hl")]["health"], "uncertain")
        self.assertEqual(rows[("relay", "hl")]["refresher"], "the relay")
        self.assertEqual(rows[("relay", "hl")]["fields"], ["refresh_token"])
        self.assertEqual(rows[("relay", "gw")]["kind"], "per-person-signin")
        self.assertEqual(rows[("relay", "gw")]["health"], "unknown")
        self.assertEqual(rows[("relay", "wp")]["kind"], "static")
        self.assertIsNone(rows[("relay", "wp")]["refresher"])
        self.assertTrue(rows[("relay", "wp")]["relay"]["disabled"])
        self.assertEqual(rows[("relay", "wp")]["users"]["groups"], ["ops"])  # "ghost" is no team group
        self.assertEqual({c["last_refresh"] for c in data["credentials"]}, {"unknown"})
        names = [c["name"].lower() for c in data["credentials"]]
        self.assertEqual(names, sorted(names))

    def test_people_groups_waiting(self):
        data = self.load()
        people = {p["login"]: p for p in data["people"]}
        self.assertEqual([p["login"] for p in data["people"]], ["alice", "bob", "carol", "dave", "erin"])
        self.assertTrue(people["erin"]["invited"])  # "Bob" is joined: GitHub logins ignore case
        self.assertEqual(people["bob"]["computers"], [{"name": "desk", "state": "relay-key"},
                                                      {"name": "home", "state": "approved"},
                                                      {"name": "new", "state": "waiting"}])
        self.assertEqual(people["carol"]["signins"], ["gw"])
        self.assertEqual(data["waiting"], [{"request": "0123456789abcdef", "login": "bob", "computer": "new",
                                            "home": "team", "expires": 1060.0}])
        groups = {g["name"]: g for g in data["groups"]}
        self.assertEqual(groups["ops"]["entries"], ["HighLevel", "Remote", "Stripe"])
        self.assertEqual(groups["ops"]["relay_credentials"], ["hl", "wp"])
        self.assertEqual(groups["secret"]["entries"], [])
        self.assertEqual(data["identity"], {"person": "alice", "computer": "laptop", "administrator": True,
                                            "member": True, "groups": [], "mode": "administrator"})
        self.assertEqual(data["computer"]["unfinished"], [{"id": "fedcba9876543210", "home": "personal",
                                                           "entry": "Bank", "time": 5}])
        self.assertEqual(data["relay"], {"state": "reachable", "document_epoch": 12, "relay_epoch": 12,
                                         "served_policy_epoch": 7, "version": "0.7.1"})

    def test_every_code_registered(self):
        for kwargs in ({}, {"verify": lambda d, p: (_ for _ in ()).throw(ValueError())},
                       {"client": Client(error=RuntimeError("x"))}, {"team_fail": OSError("x")}):
            data = self.load(**kwargs)
            found = re.findall(r'"code": "([^"]+)"', json.dumps(data))
            self.assertTrue(all(c in codes.REGISTRY and c != "unregistered" for c in found), found)

    def test_lock_is_held(self):
        seen = []

        def pull(clone):
            seen.append(inventory.LOCK._is_owned())
        self.load(pull=pull)
        self.assertEqual(seen, [True])



if __name__ == "__main__":
    unittest.main()
