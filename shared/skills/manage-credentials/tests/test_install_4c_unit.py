"""Packet 4C of Stage 4 (design credential-admin-stage-4.md 2 steps 1, 2 and 9, decision 3a, 6 and 8):
the tray offers and installs only when the owner confirms.

The confirmation accepts only the typed version and refuses a closed window, other text and an odd
version; the watcher fetches the mirror every 15 minutes (and on Check for updates), offers a new
commit once, withdraws it, and never installs or restarts; agent_update holds no TRAY, os.getcwd(),
__file__, sys.executable, relaunch or self_check, and no read of the state file; every child starts as
the current version's Python on the root's start.py, in the root; the old tray stays until the new
agent's state file appears, and at 2 minutes (fake clock), or when the new tray ends, it ends the new tray
before it goes back and starts the previous one; the tray's menu runs install and go-back through
start.py and restarts only after a switch, vault mode only when the owner agrees."""
from __future__ import annotations

import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import ast
import json
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
SCRIPTS = SKILL / "scripts"
sys.path.insert(0, str(SCRIPTS))

import agent_update  # noqa: E402
import child_process  # noqa: E402
import install_confirm  # noqa: E402
from install import manifest  # noqa: E402

if sys.platform == "win32":
    import vault_tray  # noqa: E402
    import vault_tray_message as message  # noqa: E402

CURRENT, PREVIOUS = "1.1.0-0123456789ab", "1.0.0-ba9876543210"


def offer(version="1.1.0", commit="0123456789abcdef0123456789abcdef01234567", changed=("SKILL.md",)):
    return SimpleNamespace(version=version, commit=commit, author="Test Person", date="2026-12-05T10:00:00+10:00",
                           changed_files=tuple(changed))


def make_root(case) -> Path:
    root = Path(tempfile.mkdtemp(prefix="stage4-4c-"))
    case.addCleanup(shutil.rmtree, root, True)
    (root / "current.json").write_text(json.dumps({"current": CURRENT, "previous": PREVIOUS}), "utf-8")
    for name, python in ((CURRENT, "3.13.7"), (PREVIOUS, "3.13.7")):
        folder = root / "versions" / name
        folder.mkdir(parents=True)
        (folder / "MANIFEST.json").write_text(json.dumps({"format": manifest.FORMAT, "files": {},
                                                          "python": {"name": python}}), "utf-8")
    return root


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now

    def sleep(self, seconds):
        self.now += seconds


class ConfirmTest(unittest.TestCase):
    def test_only_the_typed_version_accepts(self):
        self.assertTrue(install_confirm.ask(offer(), window=lambda *a: "1.1.0"))
        self.assertTrue(install_confirm.ask(offer(), window=lambda *a: " 1.1.0 "))
        for typed in (None, "", "1.1", "1.1.0.", "yes", "1.0.0"):
            self.assertFalse(install_confirm.ask(offer(), window=lambda *a, t=typed: t), typed)

    def test_a_window_that_fails_or_an_odd_version_installs_nothing(self):
        def broken(*_):
            raise RuntimeError("no display")
        self.assertFalse(install_confirm.ask(offer(), window=broken))
        seen = []
        self.assertFalse(install_confirm.ask(offer(version="1.1.0\n"), window=lambda *a: seen.append(a) or "1.1.0\n"))
        self.assertFalse(install_confirm.ask(offer(version="latest"), window=lambda *a: "latest"))
        self.assertEqual(seen, [], "no window for a version that is not plain digits and dots")

    def test_the_window_shows_the_commit_and_the_first_twenty_files(self):
        shown = {}

        def window(title, text, version, verb):
            shown.update(title=title, text=text, version=version, verb=verb)
            return None
        names = [f"scripts/file{n:02}.py" for n in range(25)]
        install_confirm.ask(offer(changed=names), window=window)
        self.assertEqual((shown["title"], shown["version"], shown["verb"]),
                         ("Install credential skill 1.1.0", "1.1.0", "Install"))
        for part in ("0123456789abcdef0123456789abcdef01234567", "Test Person", "2026-12-05T10:00:00+10:00",
                     "Files changed since the installed version: 25", "scripts/file19.py", "and 5 more"):
            self.assertIn(part, shown["text"])
        self.assertNotIn("scripts/file20.py", shown["text"])

    def test_go_back_uses_its_own_verb_and_note(self):
        shown = {}
        install_confirm.ask(offer(version="1.0.0"), verb="Go back", note="Records may be refused.",
                            window=lambda *a: shown.update(args=a) or "1.0.0")
        self.assertEqual(shown["args"][0], "Go back credential skill 1.0.0")
        self.assertTrue(shown["args"][1].endswith("Records may be refused."))


class AskNowTest(unittest.TestCase):  # 2.3.0: the update window, Install now or Later
    def test_only_install_now_installs(self):
        for given, expected in (("install", "install"), ("later", "later"), (None, "none"), ("yes", "none")):
            self.assertEqual(install_confirm.ask_now(offer(), window=lambda title, text: given), expected)

    def test_no_window_is_neither_an_install_nor_a_later(self):
        def broken(title, text):
            raise RuntimeError("no display")
        self.assertEqual(install_confirm.ask_now(offer(), window=broken), "none")
        self.assertEqual(install_confirm.ask_now(offer(version="1.1"), window=lambda t, x: "install"), "none")

    def test_the_window_shows_what_would_be_installed(self):
        shown = {}
        install_confirm.ask_now(offer(), window=lambda title, text: shown.update(title=title, text=text))
        self.assertEqual(shown["title"], "Credential skill 1.1.0 is ready")
        self.assertIn(offer().commit, shown["text"])
        self.assertIn("Test Person", shown["text"])


class PreviousOfferedAgainTest(unittest.TestCase):  # 2.3.1: the version gone back from, offered and confirmed again
    def test_it_switches_back_to_the_verified_copy_instead_of_refusing(self):
        from install import layout, mirror, rollback, source
        offered = SimpleNamespace(name="2.2.1-5749079c7d98", version="2.2.1", commit="5" * 40)
        start = SimpleNamespace(_name=lambda root, which="current": {"current": "2.1.1-76e7f1527869",
                                                                     "previous": offered.name}[which],
                                build_version=mock.Mock(), Refused=RuntimeError)
        with mock.patch.object(layout, "paths"), mock.patch.object(mirror, "create"), \
                mock.patch.object(mirror, "fetch"), mock.patch.object(source, "offer", return_value=offered), \
                mock.patch.object(rollback, "rollback_locked", return_value=offered.name) as back:
            self.assertEqual(rollback.install_locked(Path("C:/root"), start, {}, commit=offered.commit,
                                                     confirm=lambda offer: True, say=lambda line: None), offered.name)
        back.assert_called_once()
        self.assertTrue(back.call_args.kwargs["confirm"](offered))
        start.build_version.assert_not_called()

    def test_a_refusal_switches_nothing(self):
        from install import layout, mirror, rollback, source
        offered = SimpleNamespace(name="2.2.1-5749079c7d98", version="2.2.1", commit="5" * 40)
        start = SimpleNamespace(_name=lambda root, which="current": offered.name, build_version=mock.Mock())
        with mock.patch.object(layout, "paths"), mock.patch.object(mirror, "create"), \
                mock.patch.object(mirror, "fetch"), mock.patch.object(source, "offer", return_value=offered), \
                mock.patch.object(rollback, "rollback_locked") as back:
            self.assertIsNone(rollback.install_locked(Path("C:/root"), start, {}, confirm=lambda offer: False,
                                                      say=lambda line: None))
        back.assert_not_called()


class OldBehaviourRemovedTest(unittest.TestCase):
    """Design 8: agent_update greps clean of relaunch on TRAY, os.getcwd() and __file__-relative paths."""

    def names(self, module):
        tree = ast.parse(Path(module.__file__).read_text("utf-8"))
        found = set()
        for node in ast.walk(tree):
            if isinstance(node, ast.Name):
                found.add(node.id)
            elif isinstance(node, ast.Attribute):
                found.add(node.attr)
            elif isinstance(node, (ast.FunctionDef, ast.ClassDef)):
                found.add(node.name)
        return found

    def test_agent_update_has_no_checkout_restart(self):
        names = self.names(agent_update)
        for gone in ("TRAY", "getcwd", "__file__", "executable", "relaunch", "self_check", "ready", "stale",
                     "read_state"):
            self.assertNotIn(gone, names)

    @unittest.skipUnless(sys.platform == "win32", "the tray is a Windows program")
    def test_the_tray_calls_no_removed_function(self):
        names = self.names(vault_tray)
        for gone in ("relaunch", "_restart_on_update", "getcwd", "executable"):
            self.assertNotIn(gone, names)


class CommandTest(unittest.TestCase):
    def setUp(self):
        self.root = make_root(self)

    def test_every_child_is_the_versions_python_on_the_roots_start_py(self):
        command = agent_update.entry_command(self.root, "tray", ["--no-prompt"], windowless=True)
        self.assertEqual(command, [str(self.root / "python" / "3.13.7" / "pythonw.exe"), "-I", "-B",
                                   str(self.root / "start.py"), "tray", "--no-prompt"])
        self.assertEqual(agent_update.entry_command(self.root, "cli")[0],
                         str(self.root / "python" / "3.13.7" / "python.exe"))

    def test_the_tray_starts_detached_in_the_root(self):
        with mock.patch.object(child_process, "popen_detached", return_value="process") as popen:
            self.assertEqual(agent_update.launch_tray(self.root, []), "process")
        self.assertEqual(popen.call_args.kwargs["cwd"], str(self.root))
        self.assertNotIn(str(SKILL), " ".join(popen.call_args.args[0]))

    def test_the_page_starts_detached_and_windowless_in_the_root(self):
        with mock.patch.object(child_process, "popen_detached", return_value="process") as popen:
            self.assertEqual(agent_update.launch_page(self.root), "process")
        self.assertEqual(popen.call_args.args[0], [str(self.root / "python" / "3.13.7" / "pythonw.exe"), "-I", "-B",
                                                   str(self.root / "start.py"), "page"])
        self.assertEqual(popen.call_args.kwargs["cwd"], str(self.root))

    def test_install_and_go_back_run_start_py(self):
        done = SimpleNamespace(returncode=0, stdout="", stderr="")
        with mock.patch.object(child_process, "run", return_value=done) as run:
            self.assertEqual(agent_update.install(self.root, offer()), (True, ""))
            self.assertEqual(run.call_args.args[0][3:], [str(self.root / "start.py"), "install", "--commit",
                                                         offer().commit])
            self.assertEqual(run.call_args.kwargs["cwd"], str(self.root))
            self.assertEqual(agent_update.go_back(self.root), (True, ""))
            self.assertEqual(run.call_args.args[0][4:], ["rollback"])
        refused = SimpleNamespace(returncode=2, stdout="", stderr="checking\nthe window was closed; nothing installed\n")
        with mock.patch.object(child_process, "run", return_value=refused):
            self.assertEqual(agent_update.install(self.root, offer()),
                             (False, "the window was closed; nothing installed"))
        with mock.patch.object(child_process, "run", side_effect=OSError("gone")):
            self.assertFalse(agent_update.install(self.root, offer())[0])

    def test_go_back_names_the_previous_version(self):
        self.assertEqual(agent_update.previous_version(self.root), "1.0.0")
        self.assertIsNone(agent_update.previous_version(None))

    def test_the_mirror_is_read_only_with_the_admitted_git(self):
        with mock.patch.object(child_process, "admitted", return_value={}):
            with self.assertRaises(agent_update.NotStarted):
                agent_update.read_offer(self.root)
        with mock.patch.object(child_process, "admitted", return_value={"git": r"C:\Git\cmd\git.exe"}), \
                mock.patch("install.source.offer", return_value="offer") as found:
            self.assertEqual(agent_update.read_offer(self.root), "offer")
        self.assertEqual(found.call_args.args, (self.root, {"PATH": r"C:\Git\cmd"}))

    def test_the_state_file_is_looked_at_by_its_times_only(self):
        state = self.root / "agent-state.json"
        with mock.patch("vault_agent_runtime.state_path", return_value=state):
            self.assertIsNone(agent_update.state_stamp())
            state.write_text("{}", "utf-8")
            self.assertEqual(agent_update.state_stamp(), (state.stat().st_mtime_ns, 2))

    def test_a_url_user_part_is_never_logged(self):
        self.assertEqual(agent_update._plain("fetch from https://someone:pw@example.com/x.git failed"),
                         "fetch from https://example.com/x.git failed")


class Process:
    def __init__(self, order, ends_with=None):
        self.order, self.ends_with = order, ends_with

    def poll(self):
        return self.ends_with

    def terminate(self):
        self.order.append("new tray ended")

    def wait(self, timeout=None):
        return 0


class HandOverTest(unittest.TestCase):
    """The old tray owns the return (design 2 step 9, M-E and R2-8)."""

    def setUp(self):
        self.root, self.clock, self.order, self.logs, self.said = Path("C:/root"), Clock(), [], [], []
        self.stamps = []

    def stamp(self):
        return self.stamps.pop(0) if len(self.stamps) > 1 else self.stamps[0]

    def run_hand_over(self, process, rollback=None):
        def launch(root, args):
            self.order.append(f"tray started {' '.join(args)}")
            return process

        def back(root):
            self.order.append("went back")
            return PREVIOUS
        return agent_update.hand_over(self.root, ["--no-prompt"], log=self.logs.append, notify=self.said.append,
                                      launch=launch, stamp=self.stamp, rollback=rollback or back, clock=self.clock,
                                      sleep=self.clock.sleep)

    def test_the_old_tray_ends_only_after_the_new_state_file_appears(self):
        self.stamps = [None] * 26 + [(5, 120)]  # appears after about five seconds
        self.assertTrue(self.run_hand_over(Process(self.order)))
        self.assertEqual(self.order, ["tray started --no-prompt"])
        self.assertLess(self.clock.now - 1000.0, 30)

    def test_an_unchanged_old_state_file_is_not_the_new_one(self):
        self.stamps = [(1, 100)]
        self.assertFalse(self.run_hand_over(Process(self.order)))
        self.assertIn("went back", self.order)

    def test_no_state_file_within_two_minutes_ends_the_new_tray_then_goes_back(self):
        self.stamps = [None]
        self.assertFalse(self.run_hand_over(Process(self.order)))
        self.assertGreaterEqual(self.clock.now - 1000.0, 30)
        self.assertEqual(self.order, ["tray started --no-prompt", "new tray ended", "went back",
                                      "tray started --no-prompt"])
        self.assertIn("went back to 1.0.0", self.said[0])
        self.assertIn("within 120 seconds", self.logs[-1])

    def test_a_new_tray_that_ends_goes_back_at_once(self):
        self.stamps = [None]
        self.assertFalse(self.run_hand_over(Process(self.order, ends_with=3)))
        self.assertLess(self.clock.now - 1000.0, 1)
        self.assertIn("exit code 3", self.said[0])
        self.assertEqual(self.order[-2:], ["went back", "tray started --no-prompt"])

    def test_a_failed_go_back_starts_nothing_and_names_the_repair(self):
        self.stamps = [None]

        def broken(root):
            raise RuntimeError("switch.json exists")
        self.assertFalse(self.run_hand_over(Process(self.order), rollback=broken))
        self.assertEqual(self.order, ["tray started --no-prompt", "new tray ended"])
        self.assertIn("Repair:", self.said[0])  # root has no current.json: the table's row for the state seen


class WatcherTest(unittest.TestCase):
    def setUp(self):
        self.clock, self.fetches, self.logs, self.said = Clock(), [], [], []
        self.found = None
        self.stop = threading.Event()
        self.watcher = agent_update.UpdateWatcher(root=Path("C:/root"), notify=self.said.append, log=self.logs.append,
                                                  stop=self.stop, fetch=lambda: self.fetches.append(self.clock.now),
                                                  find=lambda: self.found, clock=self.clock)
        patch = mock.patch.object(agent_update, "OFFERED", None)
        patch.start()
        self.addCleanup(patch.stop)

    def test_it_fetches_every_fifteen_minutes_and_on_check_for_updates(self):
        self.watcher.tick()
        self.clock.sleep(60)
        self.watcher.tick()
        self.assertEqual(len(self.fetches), 1)
        self.clock.sleep(agent_update.FETCH_SECONDS)
        self.watcher.tick()
        self.assertEqual(len(self.fetches), 2)
        self.watcher.check_now()
        self.watcher.tick()
        self.assertEqual(len(self.fetches), 3)

    def test_an_offer_is_said_once_per_commit_and_withdrawn(self):
        self.found = offer()
        with mock.patch.object(agent_update, "install") as installs, \
                mock.patch.object(agent_update, "hand_over") as hand_overs:
            self.watcher.tick()
            self.watcher.tick()
            self.assertEqual(len(self.said), 1)
            self.assertIn("1.1.0 is ready to install", self.said[0])
            self.assertEqual(agent_update.OFFERED, "1.1.0")
            self.found = offer(commit="f" * 40)
            self.watcher.tick()
            self.assertEqual(len(self.said), 2)
            self.found = None
            self.watcher.tick()
        self.assertIsNone(self.watcher.offer)
        self.assertIsNone(agent_update.OFFERED)
        self.assertIn("withdrawn", self.logs[-1])
        installs.assert_not_called()
        hand_overs.assert_not_called()

    def test_a_failed_fetch_is_logged_once_and_the_last_fetch_stands(self):
        def fail():
            raise RuntimeError("https://someone:pw@example.com unreachable")
        self.watcher._fetch, self.found = fail, offer()
        self.watcher.tick()
        self.watcher.check_now()
        self.watcher.tick()
        self.assertEqual(len([line for line in self.logs if "fetch failed" in line]), 1)
        self.assertNotIn("pw@", self.logs[0])
        self.assertIsNotNone(self.watcher.offer)

    def asking(self):
        """The watcher as the 2.3.0 tray makes it: ask instead of a balloon, Later kept in a temporary file."""
        folder = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, folder, True)
        self.wall, self.asked = [1_000_000.0], []
        return agent_update.UpdateWatcher(root=Path("C:/root"), notify=self.said.append, log=self.logs.append,
                                          stop=self.stop, fetch=lambda: None, find=lambda: self.found,
                                          clock=self.clock, ask=self.asked.append, wall=lambda: self.wall[0],
                                          reminder=folder / "update-reminder.json")

    def test_an_offer_is_asked_about_once_per_run_and_never_installed_by_the_watcher(self):
        watcher, self.found = self.asking(), offer()
        with mock.patch.object(agent_update, "install") as installs:
            watcher.tick()
            watcher.tick()
        self.assertEqual([found.commit for found in self.asked], [self.found.commit])
        self.assertEqual(self.said, [])  # the window replaces the balloon
        installs.assert_not_called()

    def test_later_asks_again_after_a_day_and_a_newer_version_at_once(self):
        watcher, self.found = self.asking(), offer()
        watcher.tick()
        watcher.later(self.found)
        self.wall[0] += agent_update.REMIND_SECONDS - 60
        watcher.tick()
        self.assertEqual(len(self.asked), 1)  # not before the day is up
        self.wall[0] += 120
        watcher.tick()
        watcher.tick()
        self.assertEqual(len(self.asked), 2)  # once the day is up, and only once
        self.found = offer(commit="f" * 40)
        watcher.tick()
        self.assertEqual(self.asked[-1].commit, "f" * 40)

    def test_later_is_kept_across_a_restart_of_the_tray(self):
        watcher, self.found = self.asking(), offer()
        watcher.tick()
        watcher.later(self.found)
        again = agent_update.UpdateWatcher(root=Path("C:/root"), notify=self.said.append, log=self.logs.append,
                                           stop=self.stop, fetch=lambda: None, find=lambda: self.found,
                                           clock=self.clock, ask=self.asked.append, wall=lambda: self.wall[0],
                                           reminder=watcher._reminder_file)
        again.tick()
        self.assertEqual(len(self.asked), 1)

    def test_ask_now_runs_the_installers_own_window(self):
        with mock.patch.object(agent_update, "_run_entry", return_value=(True, "")) as run:
            agent_update.install(Path("C:/root"), offer(), ask_now=True)
            agent_update.install(Path("C:/root"), offer())
        self.assertEqual(run.call_args_list[0].args[2], ["--commit", offer().commit, "--ask-now"])
        self.assertEqual(run.call_args_list[1].args[2], ["--commit", offer().commit])

    def test_an_offer_not_asked_now_is_asked_at_the_next_look(self):  # review 3, M2
        watcher, self.found = self.asking(), offer()
        watcher._ask = lambda found: (self.asked.append(found), False)[1]
        watcher.tick()
        watcher.tick()
        self.assertEqual(len(self.asked), 2)

    def test_a_reminder_never_waits_longer_than_a_day(self):  # review 3, L2
        watcher, self.found = self.asking(), offer()
        watcher.tick()
        watcher._reminder_file.write_text(json.dumps({"commit": self.found.commit, "remind_after": 1e18}), "utf-8")
        self.wall[0] += agent_update.REMIND_SECONDS + 1
        watcher.tick()
        self.assertEqual(len(self.asked), 2)
        fresh = agent_update.UpdateWatcher(root=Path("C:/root"), notify=self.said.append, log=self.logs.append,
                                           stop=self.stop, fetch=lambda: None, find=lambda: self.found,
                                           clock=self.clock, ask=self.asked.append, wall=lambda: self.wall[0],
                                           reminder=watcher._reminder_file)
        fresh.tick()  # a new run of the tray with the bad reminder still there asks at once
        self.assertEqual(len(self.asked), 3)

    def test_a_new_copy_gets_two_minutes_to_start(self):
        self.assertEqual(agent_update.RETURN_SECONDS, 120.0)

    def test_hint_names_the_offer(self):
        with mock.patch.object(agent_update, "LOADED", "1.0.0"):
            self.assertEqual(agent_update.hint("refused", True), "refused")
            agent_update.OFFERED = "1.1.0"
            self.assertIn("1.0.0; 1.1.0 is ready to install: choose Install update", agent_update.hint("refused", True))
            self.assertIn("asks for the unlock again", agent_update.hint("refused", False))


@unittest.skipUnless(sys.platform == "win32", "the tray is a Windows program")
class TrayTest(unittest.TestCase):
    def setUp(self):
        self.order, self.said = [], []
        app = vault_tray.VaultTrayApp.__new__(vault_tray.VaultTrayApp)
        app._stop, app._switching, app._worker = threading.Event(), threading.Lock(), None
        app._root, app.relaunch_args = Path("C:/root"), ["--no-prompt"]
        app._icon = mock.Mock()
        app._icon.stop.side_effect = lambda: self.order.append("icon stopped")
        app.agent = mock.Mock()
        app.agent._store = object()
        app.agent.shutdown.side_effect = lambda: self.order.append("agent shut down")
        app.agent._wake_accept.side_effect = lambda address: self.order.append("accept woken")
        app._watcher = SimpleNamespace(offer=offer())
        app._notify = self.said.append
        self.app = app
        for patch in (mock.patch.object(vault_tray, "log_tray"), mock.patch.object(vault_tray, "ipc_address")):
            patch.start()
            self.addCleanup(patch.stop)

    def test_install_update_runs_start_py_then_restarts(self):
        with mock.patch.object(agent_update, "install", return_value=(True, "")) as installs, \
                mock.patch.object(self.app, "_restart_on_switch") as restart:
            self.app._switch("install")
        self.assertEqual(installs.call_args.args, (Path("C:/root"), self.app._watcher.offer))
        restart.assert_called_once_with("1.1.0")

    def test_a_refused_install_changes_nothing_and_says_why(self):
        with mock.patch.object(agent_update, "install", return_value=(False, "the window was closed")), \
                mock.patch.object(self.app, "_restart_on_switch") as restart:
            self.app._switch("install")
        restart.assert_not_called()
        self.assertEqual(self.said, ["Nothing was changed: the window was closed"])

    def test_go_back_runs_start_py_rollback(self):
        with mock.patch.object(agent_update, "go_back", return_value=(True, "")) as back, \
                mock.patch.object(agent_update, "previous_version", return_value="1.0.0"), \
                mock.patch.object(self.app, "_restart_on_switch") as restart:
            self.app._switch("rollback")
        back.assert_called_once_with(Path("C:/root"))
        restart.assert_called_once_with("1.0.0")

    def test_one_switch_at_a_time(self):
        self.app._switching.acquire()
        with mock.patch.object(agent_update, "install") as installs:
            self.app._switch("install")
        installs.assert_not_called()
        self.assertIn("already running", self.said[0])

    def test_the_restart_hands_over_after_the_agent_let_go(self):
        def hand_over(root, args, **_):
            self.order.append(f"hand over {' '.join(args)}")
            return True
        with mock.patch.object(agent_update, "fence_if_idle", return_value=True), \
                mock.patch.object(agent_update, "hand_over", side_effect=hand_over):
            self.assertTrue(self.app._restart_on_switch("1.1.0"))
        self.assertEqual(self.order, ["agent shut down", "accept woken", "hand over --no-prompt", "icon stopped"])

    def test_a_busy_agent_is_left_serving(self):
        with mock.patch.object(agent_update, "fence_if_idle", return_value=False), \
                mock.patch.object(vault_tray, "FENCE_SECONDS", 0), \
                mock.patch.object(agent_update, "hand_over") as hand_over:
            self.assertFalse(self.app._restart_on_switch("1.1.0"))
        hand_over.assert_not_called()
        self.assertEqual(self.order, [])
        self.assertIn("stayed busy", self.said[0])

    def test_vault_mode_restarts_only_when_the_owner_agrees(self):
        self.app.agent._store = None
        with mock.patch.object(vault_tray, "_win_message", return_value=7), \
                mock.patch.object(agent_update, "fence_if_idle") as fence:
            self.assertFalse(self.app._restart_on_switch("1.1.0"))
        fence.assert_not_called()
        self.assertIn("next start", self.said[0])

    def watching(self):
        self.app._watcher = SimpleNamespace(offer=offer(), later=mock.Mock())
        return self.app._watcher

    def test_the_update_question_is_asked_by_the_installer(self):  # review 3, H1
        watcher = self.watching()
        with mock.patch.object(agent_update, "install", return_value=(True, "")) as installs, \
                mock.patch.object(self.app, "_restart_on_switch", return_value=True) as restart:
            self.assertTrue(self.app._ask_update(watcher.offer))
            self.app._worker.join(5)
        self.assertEqual(installs.call_args.kwargs, {"ask_now": True})
        restart.assert_called_once_with("1.1.0")
        watcher.later.assert_not_called()

    def test_later_in_the_installers_window_is_remembered(self):
        import install_confirm
        watcher = self.watching()
        with mock.patch.object(agent_update, "install", return_value=(False, install_confirm.LATER)), \
                mock.patch.object(self.app, "_restart_on_switch") as restart:
            self.app._ask_update(watcher.offer)
            self.app._worker.join(5)
        restart.assert_not_called()
        watcher.later.assert_called_once_with(watcher.offer)
        self.assertIn("asked again tomorrow", self.said[-1])

    def test_a_failed_install_is_said_and_not_asked_again_at_once(self):  # review 3, M3
        watcher = self.watching()
        with mock.patch.object(agent_update, "install", return_value=(False, "no window")):
            self.app._ask_update(watcher.offer)
            self.app._worker.join(5)
        watcher.later.assert_called_once_with(watcher.offer)
        self.assertEqual(self.said[-1], "Nothing was changed: no window")

    def test_nothing_is_asked_while_stopping_or_switching(self):  # review 3, M1, M2
        watcher = self.watching()
        self.app._stop.set()
        self.assertFalse(self.app._ask_update(watcher.offer))
        self.app._stop.clear()
        self.app._switching.acquire()
        self.assertFalse(self.app._ask_update(watcher.offer))
        self.app._switching.release()

    def test_a_copy_that_went_back_is_not_offered_again_at_once(self):  # review 3, M5
        watcher = self.watching()
        with mock.patch.object(agent_update, "install", return_value=(True, "")), \
                mock.patch.object(self.app, "_restart_on_switch", return_value=False):
            self.app._switch("install", ask_now=True)
        watcher.later.assert_called_once_with(watcher.offer)

    def test_a_go_back_is_said_in_a_window(self):
        with mock.patch.object(agent_update, "fence_if_idle", return_value=True), \
                mock.patch.object(agent_update, "hand_over", return_value=False), \
                mock.patch.object(vault_tray, "_show_error") as shown:
            self.assertFalse(self.app._restart_on_switch("1.1.0"))
        self.assertIn("did not switch to it", shown.call_args.args[0])

    def test_a_failed_start_is_shown_after_the_icon_is_gone(self):
        with mock.patch.object(agent_update, "fence_if_idle", return_value=True), \
                mock.patch.object(agent_update, "hand_over", side_effect=OSError("no python")), \
                mock.patch.object(vault_tray, "_show_error", side_effect=lambda m: self.order.append("error shown")):
            self.assertFalse(self.app._restart_on_switch("1.1.0"))
        self.assertEqual(self.order[-2:], ["icon stopped", "error shown"])

    def test_the_menu_items_follow_the_offer_and_the_previous_copy(self):
        self.app.pystray = SimpleNamespace(MenuItem=lambda text, action, **kw: SimpleNamespace(text=text, **kw))
        with mock.patch.object(agent_update, "previous_version", return_value="1.0.0"):
            install, back, check = self.app._update_items()
            self.assertTrue(install.visible(None))
            self.assertEqual(back.text(None), "Go back to 1.0.0…")
            self.assertTrue(back.visible(None) and check.visible(None))
        self.app._watcher = None
        with mock.patch.object(agent_update, "previous_version", return_value=None):
            self.assertFalse(install.visible(None) or back.visible(None) or check.visible(None))

    def test_the_page_item_opens_the_installed_page_only(self):
        self.app.pystray = SimpleNamespace(MenuItem=lambda text, action, **kw: SimpleNamespace(text=text, action=action, **kw))
        item = self.app._page_item()
        self.assertEqual(item.text, "Open the admin page…")
        self.assertTrue(item.visible(None))
        with mock.patch.object(agent_update, "launch_page") as launch:
            item.action()
        launch.assert_called_once_with(self.app._root)
        with mock.patch.object(agent_update, "launch_page", side_effect=OSError("no python")), \
                mock.patch.object(vault_tray, "_show_error") as shown:
            item.action()
        self.assertIn("could not start", shown.call_args.args[0])
        self.app._root = None
        self.assertFalse(item.visible(None))
        with mock.patch.object(agent_update, "launch_page") as launch:
            item.action()
        launch.assert_not_called()

    def test_no_watcher_without_an_installed_copy(self):
        self.app._root, self.app._watcher = None, None
        with mock.patch.object(agent_update, "UpdateWatcher") as watcher:
            self.assertIsNone(self.app._watch_updates())
        watcher.assert_not_called()

    def test_main_passes_on_only_the_parsed_options(self):
        with mock.patch.object(vault_tray, "VaultTrayApp") as app:
            app.return_value.run.return_value = 0
            self.assertEqual(vault_tray.main(["--no-prompt", "--vault", "x.vault"]), 0)
        self.assertEqual(app.return_value.relaunch_args, ["--vault", "x.vault", "--no-prompt"])


@unittest.skipUnless(sys.platform == "win32", "the tray is a Windows program")
class StatusBoxTest(unittest.TestCase):
    """RUN-20261207-130515: Status… names the running version from the root's own record, and every box
    runs on a thread of its own (a box on pystray's thread takes no click), one information box at a time."""

    def test_status_names_the_installed_copy_from_the_roots_own_record(self):
        root = make_root(self)
        text = message.status_text({"unlocked": False, "pid": 4242, "vault_path": "C:/v.vault"}, root)
        self.assertTrue(text.startswith("Vault Agent is locked.\nPID: 4242\nVault: C:/v.vault\n"), text)
        self.assertIn(f"Credential skill {CURRENT}, installed at {root}.", text)
        self.assertNotIn("checkout", text)

    def test_status_from_a_checkout_says_so_with_the_skills_version(self):
        self.assertEqual(message.running_version(None, loaded="1.3.2"), "Credential skill 1.3.2, from the checkout.")
        self.assertIn(f"Credential skill {agent_update.LOADED}, from the checkout.", message.running_version(None))

    def test_status_says_when_this_tray_still_runs_an_older_version(self):
        root = make_root(self)
        text = message.running_version(root, loaded="1.0.0")
        self.assertIn(f"Credential skill {CURRENT}", text)
        self.assertIn("This tray still runs 1.0.0; 1.1.0 runs from the next start of the tray.", text)
        self.assertNotIn("still runs", message.running_version(root, loaded="1.1.0"))
        (root / "current.json").write_text("{}", "utf-8")
        self.assertIn("names no current version", message.running_version(root, loaded="1.1.0"))

    def test_the_tray_shows_status_through_the_information_box(self):
        app = vault_tray.VaultTrayApp.__new__(vault_tray.VaultTrayApp)
        app._root = make_root(self)
        app.agent = SimpleNamespace(status=lambda: {"unlocked": True, "pid": 7, "vault_path": "C:/v.vault"})
        with mock.patch.object(vault_tray, "_show_info") as shown:
            app._do_status()
        text = shown.call_args.args[0]
        self.assertTrue(text.startswith("Vault Agent is unlocked.\nPID: 7\nVault: C:/v.vault\n"), text)
        self.assertIn(CURRENT, text)

    def test_a_box_runs_on_a_thread_of_its_own_and_a_question_waits_for_the_answer(self):
        seen = {}

        def box(text, title, flags):
            seen.update(thread=threading.current_thread(), text=text, title=title, flags=flags)
            return message._IDYES

        self.assertEqual(message._win_message("Restart?", flags=message._MB_YESNO, box=box), message._IDYES)
        self.assertIsNot(seen["thread"], threading.current_thread())
        self.assertEqual((seen["text"], seen["title"]), ("Restart?", "Portable Vault"))
        self.assertTrue(seen["flags"] & message._MB_YESNO)

    def test_one_information_box_at_a_time_and_the_caller_never_waits(self):
        release, shown = threading.Event(), []

        def box(text, title, flags):
            shown.append(text)
            release.wait(5)
            return 1

        message._info_box = None
        self.assertTrue(message._show_info("first", box=box))  # returned while the box is still open
        self.assertFalse(message._show_info("second", box=box))
        self.assertEqual(shown, ["first"])
        release.set()
        message._info_box.join(5)
        self.assertTrue(message._show_info("third", box=box))
        message._info_box.join(5)
        self.assertEqual(shown, ["first", "third"])

    def test_an_error_box_is_shown_without_waiting(self):
        release, shown = threading.Event(), []

        def box(text, title, flags):
            shown.append((text, bool(flags & message._MB_ICONERROR)))
            release.wait(5)
            return 1

        message._show_error("it failed", box=box)  # returns before the box is closed
        release.set()
        for thread in threading.enumerate():
            if thread.name == "vault-message":
                thread.join(5)
        self.assertEqual(shown, [("it failed", True)])


if __name__ == "__main__":
    unittest.main()
