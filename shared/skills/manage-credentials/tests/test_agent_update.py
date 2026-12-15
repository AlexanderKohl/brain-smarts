"""The Vault Agent's side of an update (scripts/agent_update.py), as Stage 4 leaves it.

Stage 4 (design credential-admin-stage-4.md, packet 4C) took away the restart on the checkout: the
watcher no longer starts a newer skill found on disk, and relaunch, the tray's self-check run from the
checkout, ready, stale, TRAY, FAILED and AUTO are gone (tests/test_install_4c_unit.py tests the offer,
the install, the go-back and the old tray's return wait (two minutes from 2.3.0); this file checks they stay gone). What stays:
the fence is taken only with nothing in flight, no store lock held and no refresh begun; and a refusal
from an agent behind an offered version says what to do. No credential, store or agent of the user is
touched."""
from __future__ import annotations

import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import ast
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from unittest import mock

SKILL = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL / "scripts"
sys.path.insert(0, str(SCRIPTS))
import agent_update  # noqa: E402
import vault_agent  # noqa: E402
from secret_store.errors import SecretStoreError  # noqa: E402


class FakeStore:
    def __init__(self):
        self._pending = {}
        self._lock = threading.RLock()

    def get_fields(self, entry, fields):
        raise SecretStoreError("remote commit abc was refused by verification: the commit holds a path "
                               "outside the store's layout (rule commit-path)")


def make_agent(test, store):
    folder = Path(tempfile.mkdtemp())
    test.addCleanup(shutil.rmtree, folder, ignore_errors=True)
    return vault_agent.VaultAgent(folder / "example.vault", store=store)


class FenceTest(unittest.TestCase):
    def test_an_idle_agent_is_fenced(self):
        agent = make_agent(self, FakeStore())
        self.assertTrue(agent_update.fence_if_idle(agent))
        self.assertTrue(agent._fenced())
        self.assertFalse(agent._admit(), "a fenced agent admits no request")

    def test_a_held_store_lock_keeps_it_serving(self):
        store = FakeStore()
        agent = make_agent(self, store)
        held, release = threading.Event(), threading.Event()

        def timer():  # the recovery-package timer runs on a thread of its own
            with store._lock:
                held.set()
                release.wait(10)

        thread = threading.Thread(target=timer)
        thread.start()
        held.wait(10)
        try:
            self.assertFalse(agent_update.fence_if_idle(agent), "the recovery-package timer holds the store")
        finally:
            release.set()
            thread.join(10)
        self.assertFalse(agent._fenced())
        self.assertTrue(agent_update.fence_if_idle(agent), "once the timer is done, the agent is idle")

    def test_a_request_in_flight_keeps_it_serving(self):
        agent = make_agent(self, FakeStore())
        self.assertTrue(agent._admit())
        self.assertFalse(agent_update.fence_if_idle(agent))
        self.assertFalse(agent._fenced())
        agent._finish()

    def test_a_refresh_between_begin_and_end_keeps_it_serving(self):
        store = FakeStore()
        store._pending["example#oauth_token_json"] = {"operation": "op"}
        agent = make_agent(self, store)
        self.assertFalse(agent_update.fence_if_idle(agent))
        self.assertFalse(agent._fenced())


class AgentRefusalTest(unittest.TestCase):
    """A refusal from an agent behind an offered version says what to do (Stage 4: the offer, not the disk)."""

    def setUp(self):
        self.agent = make_agent(self, FakeStore())
        for patch in (mock.patch.object(vault_agent.VaultAgent, "_refuse_when_stale", lambda self, op: None),
                      mock.patch.object(agent_update, "LOADED", "1.0.0"),
                      mock.patch.object(agent_update, "OFFERED", None)):
            patch.start()
            self.addCleanup(patch.stop)

    def request(self):
        return self.agent.handle({"v": vault_agent.AGENT_PROTOCOL_VERSION, "token": self.agent._auth_token,
                                  "op": "get_fields", "entry": "example", "fields": ["api_key"], "id": 1})

    def test_an_agent_behind_an_offered_version_says_so(self):
        with mock.patch.object(agent_update, "OFFERED", "1.1.0"):
            answer = self.request()
        self.assertFalse(answer["ok"])
        self.assertIn("rule commit-path", answer["error"])
        self.assertIn("runs credential skill 1.0.0; 1.1.0 is ready to install", answer["error"])
        self.assertIn("Install update", answer["error"])

    def test_without_an_offer_it_refuses_as_before(self):
        self.assertTrue(self.request()["error"].endswith("(rule commit-path)"))
        with mock.patch.object(agent_update, "OFFERED", "1.0.0"):  # the version it runs: nothing to add
            self.assertTrue(self.request()["error"].endswith("(rule commit-path)"))


class OldBehaviourGoneTest(unittest.TestCase):
    """Stage 4 (design 8, "Old behaviour removed"): no relaunch, self-check or restart on the checkout."""

    def test_the_checkout_restart_is_gone(self):
        for name in ("TRAY", "relaunch", "self_check", "ready", "stale", "FAILED", "AUTO"):
            self.assertFalse(hasattr(agent_update, name), name)
        tree = ast.parse((SCRIPTS / "agent_update.py").read_text("utf-8"))
        names = {node.id for node in ast.walk(tree) if isinstance(node, ast.Name)}
        attributes = {node.attr for node in ast.walk(tree) if isinstance(node, ast.Attribute)}
        self.assertNotIn("__file__", names, "a path relative to agent_update.py")
        self.assertNotIn("getcwd", attributes, "the current folder")
        self.assertNotIn("executable", attributes, "sys.executable: a child on this process's Python")


if __name__ == "__main__":
    unittest.main()
