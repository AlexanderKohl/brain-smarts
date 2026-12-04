"""Health as the credential admin page shows it (design credential-admin-page.md S1, 1.2 and 1.9; packet
1G): a relay row by its state, ended and uncertain flags; a store sign-in from this computer's own
journal and policy only, unknown when another computer refreshes it; last refresh always unknown."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(HERE))

from admin_page_fixtures import SENTINEL, Base, Store  # noqa: E402
from admin_page import health  # noqa: E402
from secret_store.journal import Journal  # noqa: E402
from secret_store.oauth_ops import SignIn  # noqa: E402
from secret_store.errors import SecretStoreError  # noqa: E402



class HealthTests(Base):
    def test_relay_rows(self):
        self.assertEqual(health.of_relay_row({"state": "serving", "ended": False, "uncertain": False}), "serving")
        self.assertEqual(health.of_relay_row({"state": "serving", "ended": True, "uncertain": True}), "ended")
        self.assertEqual(health.of_relay_row({"state": "serving", "ended": False, "uncertain": True}), "uncertain")
        self.assertEqual(health.of_relay_row({"state": "pending-test", "ended": False}), "unknown")
        self.assertEqual(health.of_relay_row(None), "unknown")
        self.assertEqual(health.of_relay_row("serving"), "unknown")

    def _store(self):
        store = Store(self.folder, True)
        journal = Journal(store.config["checkpoint_dir"], store.key)
        key = SignIn("HighLevel", "oauth_token_json", "o2", "o3", ("alice", "laptop"), True, "highlevel", "ops",
                     "team-repo").journal_key
        return store, journal, key

    def test_store_signin_states(self):
        store, journal, key = self._store()
        self.assertEqual(health.of_store_signin(store, "HighLevel", "oauth_token_json", "ops", journal), "serving")
        journal.write(key, {"operation": "a" * 32, "entry": key, "revision": 1, "state": "calling"})
        self.assertEqual(health.of_store_signin(store, "HighLevel", "oauth_token_json", "ops", journal), "uncertain")
        journal.write(key, {"operation": "a" * 32, "entry": key, "revision": 1, "state": "answered",
                            "answer": {"access_token": SENTINEL}})
        self.assertEqual(health.of_store_signin(store, "HighLevel", "oauth_token_json", "ops", journal), "serving")
        journal.path(key).write_text("not json")
        self.assertEqual(health.of_store_signin(store, "HighLevel", "oauth_token_json", "ops", journal), "uncertain")
        journal.set_disabled(key)
        self.assertEqual(health.of_store_signin(store, "HighLevel", "oauth_token_json", "ops", journal),
                         "disabled on this computer")
        self.assertEqual(health.of_store_signin(store, "Remote", "tok", "ops", journal), "unknown")
        self.assertEqual(health.of_store_signin(store, "Nothing", "tok", "ops", journal), "unknown")
        self.assertEqual(health.of_store_signin(store, "HighLevel", "oauth_token_json", "secret", journal), "unknown")

    def test_worst(self):
        self.assertEqual(health.worst(["serving", "uncertain", "unknown"]), "uncertain")
        self.assertEqual(health.worst([]), "unknown")
        self.assertTrue(set(health.SEVERITY) == set(health.STATES))


    def test_last_refresh_is_unknown_in_stage_1(self):
        self.assertEqual(health.LAST_REFRESH, "unknown")

if __name__ == "__main__":
    unittest.main()
