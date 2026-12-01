"""A running Vault Agent picks up a newer credential skill (scripts/agent_update.py).

What is shown: the watcher acts only on a newer version seen twice in a row and recorded complete
in VERSION-LEDGER.json; in store mode it restarts only after the new code's self-check passes and
only while the agent is idle (a busy agent is tried again at a later look); a failing self-check
leaves the agent running and is retried only when the files change; in vault mode it only says so.
The fence is taken only with nothing in flight and no refresh begun. A SKILL.md with no version is
no version, not an exit. A refusal from an agent behind the skill says what will really happen.
The tray's restart fences first, stops the icon before the new tray starts and shows a failure last.
Two runs use real processes: the tray's --self-check on a copy of the skill passes and fails as the
copy does, and the detached relaunch starts. No credential, store or agent of the user is touched."""
from __future__ import annotations

import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import shutil
import sys
import tempfile
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

SKILL = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL / "scripts"
sys.path.insert(0, str(SCRIPTS))
import agent_update  # noqa: E402
import skill_version  # noqa: E402
import vault_agent  # noqa: E402
from secret_store.errors import SecretStoreError  # noqa: E402

if sys.platform == "win32":
    import vault_tray  # noqa: E402


class Watcher:
    def __init__(self, versions, restarts=True, checks=None, files=None, restart_answers=None):
        self.versions = list(versions)
        self.files = list(files) if files is not None else None
        self.check_answers = list(checks) if checks is not None else None
        self.restart_answers = list(restart_answers) if restart_answers is not None else None
        self.restarted, self.notes, self.logs, self.checked = [], [], [], 0
        self.stop = threading.Event()

        def check():
            self.checked += 1
            return self.check_answers.pop(0) if self.check_answers else (True, "")

        def restart(version):
            self.restarted.append(version)
            return self.restart_answers.pop(0) if self.restart_answers else True

        def complete(_version):
            return self.files.pop(0) if self.files is not None else "fp"

        self.watcher = agent_update.UpdateWatcher(
            restarts=lambda: restarts, restart=restart, notify=self.notes.append, log=self.logs.append,
            stop=self.stop, check=check, newer=lambda: self.versions.pop(0), complete=complete)

    def ticks(self, n):
        for _ in range(n):
            self.watcher.tick()
        return self


class UpdateWatcherTest(unittest.TestCase):
    def setUp(self):
        for name, value in (("FAILED", None), ("AUTO", False)):
            patch = mock.patch.object(agent_update, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_one_sighting_is_not_enough(self):
        run = Watcher(["9.9.9"]).ticks(1)
        self.assertEqual((run.restarted, run.checked), ([], 0))

    def test_store_mode_restarts_after_two_sightings_and_a_passing_check(self):
        run = Watcher(["9.9.9", "9.9.9"]).ticks(2)
        self.assertEqual((run.restarted, run.checked), (["9.9.9"], 1))

    def test_a_version_that_changes_between_looks_waits(self):
        self.assertEqual(Watcher(["9.9.8", "9.9.9", "9.9.9"]).ticks(3).restarted, ["9.9.9"])

    def test_no_newer_version_resets_the_sighting(self):
        self.assertEqual(Watcher(["9.9.9", None, "9.9.9"]).ticks(3).restarted, [])

    def test_an_incomplete_checkout_is_not_started_until_its_ledger_matches(self):
        run = Watcher(["9.9.9"] * 3, files=[None, "fp"]).ticks(3)
        self.assertEqual((run.restarted, run.checked), (["9.9.9"], 1))

    def test_files_not_matching_their_ledger_are_logged_once(self):
        run = Watcher(["9.9.9"] * 4, files=[None, None, None]).ticks(4)
        self.assertEqual((run.restarted, run.checked), ([], 0))
        self.assertEqual(len([line for line in run.logs if "VERSION-LEDGER.json" in line]), 1)

    def test_a_busy_agent_is_tried_again_at_the_next_look(self):
        run = Watcher(["9.9.9"] * 3, restart_answers=[False, True]).ticks(3)
        self.assertEqual(run.restarted, ["9.9.9", "9.9.9"])

    def test_a_failing_self_check_keeps_the_agent_and_says_why_once(self):
        run = Watcher(["9.9.9"] * 4, checks=[(False, "ImportError: broken")]).ticks(4)
        self.assertEqual((run.restarted, run.checked, len(run.notes)), ([], 1, 1))
        self.assertIn("does not start", run.notes[0])
        self.assertIn("ImportError: broken", run.notes[0])
        self.assertEqual(agent_update.FAILED, "9.9.9")

    def test_a_fixed_tree_under_the_same_version_is_tried_again(self):
        run = Watcher(["9.9.9"] * 3, checks=[(False, "broken"), (True, "")], files=["fp1", "fp2"]).ticks(3)
        self.assertEqual((run.restarted, run.checked), (["9.9.9"], 2))
        self.assertIsNone(agent_update.FAILED)

    def test_vault_mode_only_says_so_once(self):
        run = Watcher(["9.9.9"] * 4, restarts=False).ticks(4)
        self.assertEqual((run.restarted, run.checked, len(run.notes)), ([], 0, 1))
        self.assertIn("unlock it", run.notes[0])

    def test_a_stopping_tray_does_not_restart(self):
        run = Watcher(["9.9.9", "9.9.9"])
        run.stop.set()
        self.assertEqual(run.ticks(2).restarted, [])

    def test_a_look_that_raises_system_exit_does_not_end_the_watcher(self):
        stop = threading.Event()
        logs = []

        def newer():
            stop.set()
            raise SystemExit("SKILL.md states no metadata.version")

        watcher = agent_update.UpdateWatcher(restarts=lambda: True, restart=lambda v: True, notify=logs.append,
                                             log=logs.append, stop=stop, newer=newer)
        with mock.patch.object(agent_update.UpdateWatcher, "CHECK_SECONDS", 0.01):
            watcher.run()
        self.assertEqual(logs, ["update check failed: SystemExit"])


class StaleReadyAndHintTest(unittest.TestCase):
    def setUp(self):
        for name, value in (("FAILED", None), ("AUTO", False), ("LOADED", "1.0.0")):
            patch = mock.patch.object(agent_update, name, value)
            patch.start()
            self.addCleanup(patch.stop)

    def test_equal_or_unknown_versions_are_not_stale(self):
        with mock.patch.object(agent_update, "_read", return_value="1.0.0"):
            self.assertIsNone(agent_update.stale())
        with mock.patch.object(agent_update, "_read", return_value=None):
            self.assertIsNone(agent_update.stale())

    def test_a_skill_md_with_no_version_reads_as_none(self):
        with mock.patch.object(skill_version, "version", side_effect=SystemExit("no version")):
            self.assertIsNone(agent_update._read())

    def test_ready_needs_the_ledger_to_record_these_files(self):
        with mock.patch.object(skill_version, "recorded", return_value={"version": "1.1.0", "fingerprint": "a"}), \
                mock.patch.object(skill_version, "fingerprint", return_value="a"):
            self.assertEqual(agent_update.ready("1.1.0"), "a")
            self.assertIsNone(agent_update.ready("1.2.0"))
        with mock.patch.object(skill_version, "recorded", return_value={"version": "1.1.0", "fingerprint": "a"}), \
                mock.patch.object(skill_version, "fingerprint", return_value="b"):
            self.assertIsNone(agent_update.ready("1.1.0"))

    def hint(self, store_mode, ready="fp"):
        with mock.patch.object(agent_update, "_read", return_value="1.1.0"),                 mock.patch.object(agent_update, "ready", return_value=ready):
            return agent_update.hint("refused", store_mode)

    def test_a_ledger_that_is_not_an_object_is_not_ready(self):
        with mock.patch.object(skill_version, "recorded", return_value=[]):
            self.assertIsNone(agent_update.ready("1.1.0"))

    def test_files_not_matching_their_ledger_promise_no_restart_yet(self):
        with mock.patch.object(agent_update, "AUTO", True):
            text = self.hint(True, ready=None)
        self.assertNotIn("within a few minutes", text)
        self.assertIn("VERSION-LEDGER.json", text)

    def test_a_restarting_tray_promises_the_restart(self):
        with mock.patch.object(agent_update, "AUTO", True):
            text = self.hint(True)
        self.assertTrue(text.startswith("refused (this Vault Agent runs credential skill 1.0.0, the skill on disk is 1.1.0"))
        self.assertIn("restarts itself", text)

    def test_no_watcher_promises_nothing(self):
        self.assertIn("restart the Vault Agent", self.hint(True))
        self.assertIn("start it again and unlock it", self.hint(False))
        self.assertNotIn("restarts itself", self.hint(True))

    def test_a_version_that_failed_says_so(self):
        with mock.patch.object(agent_update, "AUTO", True), mock.patch.object(agent_update, "FAILED", "1.1.0"):
            text = self.hint(True)
        self.assertIn("does not start", text)
        self.assertNotIn("restarts itself", text)

    def test_a_current_agent_leaves_the_message_alone(self):
        with mock.patch.object(agent_update, "_read", return_value="1.0.0"):
            self.assertEqual(agent_update.hint("refused", True), "refused")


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
    def setUp(self):
        self.agent = make_agent(self, FakeStore())
        for patch in (mock.patch.object(vault_agent.VaultAgent, "_refuse_when_stale", lambda self, op: None),
                      mock.patch.object(agent_update, "LOADED", "1.0.0"), mock.patch.object(agent_update, "AUTO", True),
                      mock.patch.object(agent_update, "FAILED", None)):
            patch.start()
            self.addCleanup(patch.stop)

    def request(self):
        return self.agent.handle({"v": vault_agent.AGENT_PROTOCOL_VERSION, "token": self.agent._auth_token,
                                  "op": "get_fields", "entry": "example", "fields": ["api_key"], "id": 1})

    def test_an_agent_behind_the_skill_says_so(self):
        with mock.patch.object(agent_update, "_read", return_value="1.1.0"):
            answer = self.request()
        self.assertFalse(answer["ok"])
        self.assertIn("rule commit-path", answer["error"])
        self.assertIn("credential skill 1.0.0, the skill on disk is 1.1.0", answer["error"])

    def test_a_current_agent_refuses_as_before(self):
        with mock.patch.object(agent_update, "_read", return_value="1.0.0"):
            self.assertTrue(self.request()["error"].endswith("(rule commit-path)"))


@unittest.skipUnless(sys.platform == "win32", "the tray is a Windows program")
class TrayRestartTest(unittest.TestCase):
    def setUp(self):
        self.order = []
        self.app = vault_tray.VaultTrayApp.__new__(vault_tray.VaultTrayApp)
        self.app._stop = threading.Event()
        self.app._icon = mock.Mock()
        self.app._icon.stop.side_effect = lambda: self.order.append("icon stopped")
        self.app.agent = mock.Mock()
        self.app.agent.shutdown.side_effect = lambda: self.order.append("agent shut down")
        self.app.agent._wake_accept.side_effect = lambda address: self.order.append("accept woken")
        self.app.relaunch_args = ["--no-prompt"]
        self.app._relaunched = None
        for patch in (mock.patch.object(vault_tray, "log_tray"), mock.patch.object(vault_tray, "ipc_address")):
            patch.start()
            self.addCleanup(patch.stop)

    def test_a_busy_agent_is_left_serving(self):
        with mock.patch.object(agent_update, "fence_if_idle", return_value=False), \
                mock.patch.object(agent_update, "relaunch") as relaunch:
            self.assertFalse(self.app._restart_on_update("9.9.9"))
        relaunch.assert_not_called()
        self.assertEqual(self.order, [])
        self.assertFalse(self.app._stop.is_set())

    def test_the_new_tray_starts_after_the_old_one_let_go(self):
        def relaunch(args):
            self.order.append(f"relaunched {' '.join(args)}")
            return "process"

        with mock.patch.object(agent_update, "fence_if_idle", return_value=True), \
                mock.patch.object(agent_update, "relaunch", side_effect=relaunch):
            self.assertTrue(self.app._restart_on_update("9.9.9"))
        self.assertEqual(self.order, ["agent shut down", "accept woken", "relaunched --no-prompt", "icon stopped"])
        self.assertEqual(self.app._relaunched, "process")

    def test_a_failed_start_is_shown_after_the_icon_is_gone(self):
        def error(message):
            self.order.append("error shown")

        with mock.patch.object(agent_update, "fence_if_idle", return_value=True), \
                mock.patch.object(agent_update, "relaunch", side_effect=ValueError("no python")), \
                mock.patch.object(vault_tray, "_show_error", side_effect=error):
            self.assertFalse(self.app._restart_on_update("9.9.9"))
        self.assertEqual(self.order[-2:], ["icon stopped", "error shown"])


@unittest.skipUnless(sys.platform == "win32", "the tray is a Windows program")
class RealProcessTest(unittest.TestCase):
    """SMART-RULE-0022: the self-check and the relaunch as real child processes, on a throwaway copy
    of the skill inside a brain with no secrets-store configuration."""

    def setUp(self):
        self.parent = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.parent, ignore_errors=True)
        (self.parent / "CONTRACT.md").write_text("---\ncontract: /CONTRACT.md\n---\n", "utf-8")
        skill = self.parent / "shared" / "skills" / "manage-credentials"
        shutil.copytree(SCRIPTS, skill / "scripts", ignore=shutil.ignore_patterns("__pycache__"))
        for name in ("SKILL.md", "VERSION-LEDGER.json"):
            shutil.copy2(SKILL / name, skill / name)
        self.copy = skill / "scripts"

    def test_the_self_check_passes_and_fails_with_the_code(self):
        with mock.patch.object(agent_update, "TRAY", self.copy / "vault_tray.py"):
            self.assertEqual(agent_update.self_check(["--vault", str(self.parent / "example.vault")]), (True, ""))
            (self.copy / "secret_store" / "team.py").write_text("raise ImportError('broken on purpose')\n", "utf-8")
            ok, why = agent_update.self_check()
        self.assertFalse(ok, "a module the store imports only when used is checked too")
        self.assertIn("broken on purpose", why)

    def test_relaunch_starts_a_detached_process(self):
        marker = self.parent / "started.txt"
        script = self.parent / "fake_tray.py"
        script.write_text(f"import sys, pathlib\npathlib.Path({str(marker)!r}).write_text(' '.join(sys.argv[1:]))\n",
                          "utf-8")
        with mock.patch.object(agent_update, "TRAY", script):
            process = agent_update.relaunch(["--no-prompt"])
        deadline = time.monotonic() + 20
        while not marker.exists() and time.monotonic() < deadline:
            time.sleep(0.1)
        process.wait(timeout=20)
        self.assertEqual(marker.read_text("utf-8"), "--no-prompt")


if __name__ == "__main__":
    unittest.main()
