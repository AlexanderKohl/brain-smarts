"""SMART-RULE-0022: the restart on a newer skill, end to end, with real processes.

A real tray (vault_tray.py) runs from a throwaway copy of the skill, with stand-in pystray and PIL
modules beside it (no icon, no desktop), the test's own runtime folder and pipe (tests/hermetic.py),
and an empty vault it never unlocks. The copy's watcher looks every half second and restarts in vault
mode too (the store would need a keychain and a repository; what is proved here is the handover).
The copy's version is then raised and recorded, and the test waits for: the old process to end, a new
agent with another process id in the state file, and that agent answering a status request through
the broker. Nothing of the user's is touched; every process the test started is ended."""
from __future__ import annotations

import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import os
import shutil
import signal
import sys
import tempfile
import time
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
import child_process  # noqa: E402
import vault_agent_runtime  # noqa: E402
import vault_broker_client  # noqa: E402

PYSTRAY = '''"""Stand-in for pystray in a test: no icon, run waits until stop."""
import threading


class Menu:
    SEPARATOR = object()

    def __init__(self, *items):
        self.items = items


class MenuItem:
    def __init__(self, text, action, enabled=None):
        self.text, self.action, self.enabled = text, action, enabled


class Icon:
    def __init__(self, name, icon=None, title=None, menu=None):
        self.icon, self.title, self.menu, self.visible = icon, title, menu, False
        self._stopped = threading.Event()

    def run(self, setup=None):
        if setup is not None:
            setup(self)
        self._stopped.wait()

    def stop(self):
        self._stopped.set()

    def notify(self, message, title=None):
        pass
'''
PIL_INIT = '"""Stand-in for Pillow in a test."""\n'
PIL_IMAGE = 'def new(mode, size, colour=None):\n    return object()\n'
PIL_DRAW = '''class Draw:
    def __init__(self, image):
        pass

    def __getattr__(self, name):
        return lambda *args, **kwargs: None
'''


def wait_for(condition, seconds):
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        value = condition()
        if value:
            return value
        time.sleep(0.2)
    return None


@unittest.skipUnless(sys.platform == "win32", "the tray is a Windows program")
class HandoverTest(unittest.TestCase):
    def setUp(self):
        self.parent = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.parent, ignore_errors=True)
        (self.parent / "CONTRACT.md").write_text("---\ncontract: /CONTRACT.md\n---\n", "utf-8")
        self.skill = self.parent / "shared" / "skills" / "manage-credentials"
        scripts = self.skill / "scripts"
        shutil.copytree(SKILL / "scripts", scripts, ignore=shutil.ignore_patterns("__pycache__"))
        shutil.copy2(SKILL / "SKILL.md", self.skill / "SKILL.md")
        (scripts / "pystray.py").write_text(PYSTRAY, "utf-8")
        (scripts / "PIL").mkdir()
        (scripts / "PIL" / "__init__.py").write_text(PIL_INIT, "utf-8")
        (scripts / "PIL" / "Image.py").write_text(PIL_IMAGE, "utf-8")
        (scripts / "PIL" / "ImageDraw.py").write_text(PIL_DRAW, "utf-8")
        self.edit(scripts / "agent_update.py", "    CHECK_SECONDS = 60.0", "    CHECK_SECONDS = 0.5")
        self.edit(scripts / "vault_tray.py", "restarts=lambda: self.agent._store is not None,", "restarts=lambda: True,")
        self.record()
        self.scripts = scripts
        self.pids: list[int] = []
        self.addCleanup(self.end_all)

    @staticmethod
    def edit(path, old, new):
        text = path.read_text("utf-8")
        assert old in text, f"{path.name} no longer holds {old!r}"
        path.write_text(text.replace(old, new), "utf-8")

    def record(self):
        done = child_process.run([sys.executable, str(self.skill / "scripts" / "skill_version.py"), "--record"],
                                 capture_output=True, text=True, timeout=60)
        self.assertEqual(done.returncode, 0, done.stderr)

    def end_all(self):
        state = vault_agent_runtime.read_state()
        if state and isinstance(state.get("pid"), int):
            self.pids.append(state["pid"])
        for pid in set(self.pids):
            try:
                os.kill(pid, signal.SIGTERM)
            except OSError:
                pass

    def agent_pid(self):
        state = vault_agent_runtime.read_state()
        return state.get("pid") if state else None

    def test_a_newer_recorded_version_hands_over_to_a_new_tray(self):
        vault = self.parent / "example.vault"
        first = child_process.popen([sys.executable, str(self.scripts / "vault_tray.py"), "--no-prompt",
                                     "--vault", str(vault)], cwd=str(self.parent))
        self.pids.append(first.pid)
        self.assertEqual(wait_for(lambda: self.agent_pid() == first.pid, 30), True, "the first tray never served")
        self.assertEqual(vault_broker_client.broker_status().get("pid"), first.pid)

        version_line = next(line for line in (self.skill / "SKILL.md").read_text("utf-8").splitlines()
                            if line.strip().startswith("version:"))
        self.edit(self.skill / "SKILL.md", version_line, "  version: 99.0.0")
        self.record()

        self.assertIsNotNone(wait_for(lambda: first.poll() is not None, 90), "the old tray did not end")
        second = wait_for(lambda: (pid := self.agent_pid()) not in (None, first.pid) and pid, 60)
        self.assertTrue(second, "no new agent took over")
        self.pids.append(second)
        status = wait_for(lambda: self._status(), 30)
        self.assertTrue(status, "the new agent does not answer")
        self.assertEqual(status.get("pid"), second)
        self.assertEqual(first.returncode, 0, "the old tray ended with an error")
        self.assertEqual(Path(status.get("vault_path")), vault.resolve(), "the new tray lost its --vault argument")
        log = vault_agent_runtime.tray_log_path().read_text("utf-8")
        self.assertIn("restarted on credential skill 99.0.0", log)

    @staticmethod
    def _status():
        try:
            return vault_broker_client.broker_status()
        except Exception:  # noqa: BLE001 - not up yet
            return None


if __name__ == "__main__":
    unittest.main()
