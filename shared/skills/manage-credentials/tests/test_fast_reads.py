"""A credential read does not wait for the secrets repository when the agent holds a verified copy:
the state checks never fetch, one run reads its fields once, a plain field comes from a copy the
agent keeps current in the background, and a sign-in or an unknown field still pulls first.
Fictional data only."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import portable_vault  # noqa: E402
import vault_broker_client  # noqa: E402
import vault_credentials  # noqa: E402
import vaultctl  # noqa: E402
from secret_store import broker_backend  # noqa: E402
from secret_store.errors import SecretStoreError  # noqa: E402
from secret_store.repo import SecretRepo  # noqa: E402
from test_secret_store_broker import FIELD, StoreFixture, agent_request, setUpModule, tearDownModule  # noqa: E402,F401
from vault_agent import VaultAgent  # noqa: E402

RUN = ["--entry", "demo", "--map", "DEMO_ID=client_id", "--", sys.executable, "-c", "pass"]


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


class FastReads(unittest.TestCase):
    """The two computers of StoreFixture, built once: making and enrolling them takes seconds."""

    @classmethod
    def setUpClass(cls):
        cls.stores = StoreFixture()
        cls.addClassCleanup(cls.stores.doCleanups)
        cls.stores.setUp()
        cls.ba, cls.bare = cls.stores.ba, cls.stores.bare

    def setUp(self):
        self.ba.set_text("demo", "client_id", "first-id")
        self.clock = Clock()
        clock = mock.patch.object(broker_backend, "time", SimpleNamespace(monotonic=self.clock))  # that module's clock only
        clock.start()
        self.addCleanup(clock.stop)
        self.backend = broker_backend.StoreBackend(self.stores.b)
        self.request = agent_request(VaultAgent(self.stores.root / "none.vault", store=self.backend))
        self.backend.get_fields("demo", ["client_id"])
        self.fetches = 0
        real = SecretRepo._fetch

        def counted(repo):
            self.fetches += 1
            return real(repo)
        fetch = mock.patch.object(SecretRepo, "_fetch", counted)
        fetch.start()
        self.addCleanup(fetch.stop)

    def test_a_brief_status_never_fetches_and_the_full_one_still_does(self):
        brief = self.request("status", brief=True)
        self.assertEqual((brief["backend"], brief["unlocked"], self.fetches), ("store", True, 0))
        self.assertIn("store", self.request("status"))
        self.assertGreater(self.fetches, 0)

    def test_a_run_reads_its_fields_once_and_fetches_nothing(self):
        for tool in ("vault_credentials", "vaultctl"):
            sent = []

            def request(operation, **payload):
                sent.append(operation)
                return self.request(operation, **payload)
            with self.subTest(tool), mock.patch.object(vault_broker_client, "broker_request", request), \
                    mock.patch.object(vaultctl, "broker_request", request), \
                    mock.patch.object(portable_vault, "secret_store_enabled", return_value=True), \
                    mock.patch.object(portable_vault, "guard_checkout"), \
                    mock.patch.object(sys, "argv", ["tool", "run", *RUN]):
                self.assertEqual({"vault_credentials": vault_credentials, "vaultctl": vaultctl}[tool].main(), 0)
                self.assertEqual((sent.count("get_fields"), self.fetches), (1, 0))

    def test_a_plain_field_waits_for_no_pull_until_the_copy_is_old(self):
        self.ba.set_text("demo", "client_id", "second-id")
        self.fetches = 0
        self.clock.now += broker_backend.STATIC_SYNC_SECONDS - 1
        self.assertEqual(self.backend.get_fields("demo", ["client_id"]), {"client_id": "first-id"})
        self.assertEqual(self.fetches, 0)
        self.clock.now += 2
        self.assertEqual(self.backend.get_fields("demo", ["client_id"]), {"client_id": "second-id"})

    def test_a_field_the_copy_lacks_pulls_first(self):
        self.ba.set_text("demo", "new_field", "new")
        self.ba.set_text("other", "client_id", "other-id")
        self.clock.now += broker_backend.SYNC_SECONDS + 1
        self.assertEqual(self.backend.get_fields("demo", ["client_id", "new_field"]), {"client_id": "first-id", "new_field": "new"})
        self.clock.now += broker_backend.SYNC_SECONDS + 1
        self.assertEqual(self.backend.get_fields("other", ["client_id"]), {"client_id": "other-id"})

    def test_a_sign_in_keeps_the_strict_limit(self):
        self.stores.sign_in(self.ba, "xero-demo", self.stores.token())
        self.backend._pull_all(tolerate=False)
        self.fetches = 0
        self.clock.now += broker_backend.SYNC_SECONDS + 1
        self.backend.get_json("xero-demo", FIELD)
        self.assertGreater(self.fetches, 0)

    def test_a_grant_field_keeps_the_strict_limit(self):
        self.stores.sign_in(self.ba, "grant-demo", self.stores.token())
        self.ba.set_text("grant-demo", "client_secret", "demo-secret")
        self.backend._pull_all(tolerate=False)
        self.fetches = 0
        self.clock.now += broker_backend.SYNC_SECONDS + 1
        try:
            self.backend.get_fields("grant-demo", ["client_secret"])
        except SecretStoreError:
            pass  # only the computer that refreshes the sign-in may read it; the pull came first either way
        self.assertGreater(self.fetches, 0)

    def test_a_value_changed_on_this_computer_is_read_at_once(self):
        self.backend.set_text("own", "api_key", "one")
        self.assertEqual(self.backend.get_fields("own", ["api_key"]), {"api_key": "one"})
        self.backend.set_text("own", "api_key", "two")
        self.assertEqual(self.backend.get_fields("own", ["api_key"]), {"api_key": "two"})

    def test_an_unexpected_background_failure_is_named_and_the_timer_goes_on(self):
        waits = []
        timer = broker_backend.PackageTimer(self.backend, clock=self.clock)
        timer.last = self.clock.now  # the recovery package is not due
        with mock.patch.object(self.backend, "keep_current", side_effect=RuntimeError("demo failure")):
            timer.run(stopped=lambda: len(waits) == 2, wait=waits.append)
        self.assertEqual(len(waits), 2)
        status = self.backend.status()
        self.assertIn("demo failure", status["store_sync"])
        self.assertNotIn("package_timer", status)

    def test_the_timer_keeps_the_copy_current(self):
        self.ba.set_text("demo", "client_id", "second-id")
        self.fetches = 0
        timer = broker_backend.PackageTimer(self.backend, clock=self.clock)
        timer.last = self.clock.now  # the recovery package is not due
        waits = []

        def wait(seconds):
            waits.append(seconds)
            self.clock.now += seconds
        timer.run(stopped=lambda: len(waits) * broker_backend.PACKAGE_TIMER_POLL > broker_backend.KEEP_CURRENT_SECONDS, wait=wait)
        self.assertGreater(self.fetches, 0)
        self.assertEqual(self.backend.get_fields("demo", ["client_id"]), {"client_id": "second-id"})
        self.assertLess(broker_backend.KEEP_CURRENT_SECONDS + broker_backend.PACKAGE_TIMER_POLL, broker_backend.STATIC_SYNC_SECONDS)

    def test_an_unreachable_repository_is_kept_for_status_and_the_copy_still_serves(self):
        gone = self.stores.root / "gone.git"
        self.bare.rename(gone)
        self.addCleanup(gone.rename, self.bare)
        self.clock.now += broker_backend.KEEP_CURRENT_SECONDS + 1
        self.backend.keep_current()
        self.assertIsNotNone(self.backend.sync_error)
        self.assertEqual(self.backend.get_fields("demo", ["client_id"]), {"client_id": "first-id"})


if __name__ == "__main__":
    unittest.main()
