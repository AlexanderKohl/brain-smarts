"""Stage 3, slice S3 (card CARD-20261215-110006, the Mac installed copy): the tray, its dialogs and the update window on
a Mac, tested on Windows behind tests/mac_seams.py with a fake pystray and a fake AppHelper.callAfter. T2 (E1,
agent_update's part); T15 (E14) the imports and the eight items; T16 (E15, E16) native dialogs without System Events;
T17 (E17) the unlock child; T18 (E18) no osascript on Windows; T19 (E19, E20) the update window's Tk child and native
fallback, CONF04; T20 (E30) SIGTERM through sigwait; T30 (E35) nothing blocks the main thread; T31 (E36) the live
state; T29 (E34, vaultctl's part) the person's own command with the mapped environment. Every value is invented; every
test failed on the code before the build."""
from __future__ import annotations

import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import builtins
import contextlib
import ctypes
import importlib
import io
import json
import os
import pathlib
import queue
import select
import socket
import subprocess
import sys
import threading
import time
import types
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(HERE))
import mac_seams  # noqa: E402
from mac_seams import BASE_KEYS, TOOL_LINE, WINDOWS_BRANCH, as_mac, key  # noqa: E402
for _name in ("agent_update", "child_process", "install_confirm", "portable_vault", "secret_store.errors", "secret_window",
              "vault_agent", "vault_agent_runtime", "vault_broker_client", "vault_tray_autostart", "vaultctl",
              "vault_credentials"):
    importlib.import_module(_name)  # on Windows first: only the tray's own modules are imported fresh as a Mac
import agent_update  # noqa: E402
import install_confirm  # noqa: E402
import vault_agent_runtime  # noqa: E402
import vault_tray_autostart  # noqa: E402
import vaultctl  # noqa: E402
from install import start, switch  # noqa: E402

MAIN = threading.main_thread()
TITLES = ["Unlock…", "Lock", "Status…", "Open the admin page…", "Install update…", "Go back to", "Check for updates", "Quit"]
PREVIOUS = "2.3.9-aaaaaaaaaaaa"
NO_WINDOW_LINE = "No window could be shown ("


# -- the fakes: pystray, PIL, the main loop, the agent ------------------------------------------------------------------
class Loop:
    """AppHelper.callAfter: a worker hands a callable to the main thread, which runs it in drain()."""

    def __init__(self) -> None:
        self.queue: queue.Queue = queue.Queue()
        self.handed: list[tuple[Any, str]] = []

    def call_after(self, function, *args, **kwargs) -> None:
        self.handed.append((function, threading.current_thread().name))
        self.queue.put(lambda: function(*args, **kwargs))

    def drain(self) -> None:
        while True:
            try:
                self.queue.get_nowait()()
            except queue.Empty:
                return



class Item:
    def __init__(self, text, action=None, enabled=None, visible=None, **_options):
        self.text, self.action, self.enabled, self.visible = text, action, enabled, visible

    def title(self) -> str:
        return self.text(self) if callable(self.text) else self.text


class Menu:
    SEPARATOR = object()

    def __init__(self, *items):
        self.items = [item for item in items if item is not Menu.SEPARATOR]


class Icon:
    """pystray.Icon: every setter and method records the thread it ran on; run() runs the test's scenario."""

    scenario = None

    def __init__(self, name, icon=None, title=None, menu=None):
        object.__setattr__(self, "calls", [])
        object.__setattr__(self, "menu", menu)
        object.__setattr__(self, "stopped", threading.Event())
        object.__setattr__(self, "seen_visible", [])
        self.__dict__.update(name=name, icon=icon, title=title, visible=False)

    def __setattr__(self, name, value):
        self.calls.append((name, threading.current_thread()))
        if name == "visible" and value and Icon.app is not None:
            self.seen_visible.append(dict(getattr(Icon.app, "_state", {}) or {}))
        object.__setattr__(self, name, value)

    def update_menu(self):
        self.calls.append(("update_menu", threading.current_thread()))

    def notify(self, message, title=None):
        self.calls.append(("notify", threading.current_thread()))

    def stop(self):
        self.calls.append(("stop", threading.current_thread()))
        self.stopped.set()

    def run(self, setup=None):
        Icon.scenario(self, setup)

    app = None


pystray = SimpleNamespace(Icon=Icon, Menu=Menu, MenuItem=Item)
Image = SimpleNamespace(new=lambda *a, **k: object())
ImageDraw = SimpleNamespace(Draw=lambda image: SimpleNamespace(ellipse=lambda *a, **k: None,
                                                                 rectangle=lambda *a, **k: None, arc=lambda *a, **k: None))


class Agent:
    """The agent: every public method refuses the main thread and waits for gate (status with a timeout returns None
    when the gate stays shut past it, as VaultAgent.status(timeout=) does)."""

    def __init__(self, gate: threading.Event | None = None, store: Any = None, unlocked: bool = False):
        self.gate, self._store, self.unlocked, self._stopping = gate, store, unlocked, False
        self.calls: list[tuple[str, str]] = []
        self.status_error: Exception | None = None
        self.hold: threading.Event | None = None  # a status call waits here (E36, the stale poll)
        self.held = threading.Event()

    def _enter(self, name: str) -> None:
        self.calls.append((name, threading.current_thread().name))
        if threading.current_thread() is MAIN:
            raise AssertionError(f"agent.{name} ran on the main thread")

    def status(self, timeout=None):
        self._enter("status")
        answer = {"unlocked": self.unlocked, "pid": 4242, "vault_path": "v"}
        if self.hold is not None:
            self.held.set()
            self.hold.wait(10)
        if self.gate is not None and not self.gate.wait(10 if timeout is None else timeout):
            return None
        if self.status_error is not None:
            raise self.status_error
        return answer

    def _blocking(self, name):
        self._enter(name)
        if self.gate is not None:
            self.gate.wait(10)

    def lock(self):
        self._blocking("lock")
        self.unlocked = False

    def unlock(self, passphrase):
        self._blocking("unlock")

    def shutdown(self):
        self._blocking("shutdown")

    def _fenced(self):
        return False

    def _wake_accept(self, address):
        return None


class Watcher:
    def __init__(self, gate=None):
        self.gate, self.checked, self.later_offers = gate, [], []
        self.offer = SimpleNamespace(version="2.4.1", commit="b" * 40, name="2.4.1-bbbbbbbbbbbb")

    def start(self):
        return SimpleNamespace(join=lambda timeout=None: None)

    def check_now(self):
        self.checked.append(threading.current_thread().name)
        if self.gate is not None:
            self.gate.wait(10)

    def later(self, offer):
        self.later_offers.append(offer)


@contextlib.contextmanager
def mac_tray(home, environ=None):
    """A Mac: vault_tray, vault_tray_message and vault_tray_mac imported fresh with ctypes.windll absent, and a fake
    PyObjCTools.AppHelper whose callAfter hands to Loop."""
    loop = Loop()
    helper = types.ModuleType("PyObjCTools.AppHelper")
    helper.callAfter = loop.call_after
    package = types.ModuleType("PyObjCTools")
    package.AppHelper = helper
    windll = getattr(ctypes, "windll", None)  # present on Windows only: elsewhere there is nothing to take away
    with as_mac(home, environ=environ) as mac, mock.patch.dict(sys.modules, {"PyObjCTools": package,
                                                                            "PyObjCTools.AppHelper": helper}):
        for name in ("vault_tray", "vault_tray_message", "vault_tray_mac"):
            sys.modules.pop(name, None)
        if windll is not None:
            del ctypes.windll
        try:
            tray, message = importlib.import_module("vault_tray"), importlib.import_module("vault_tray_message")
            yield SimpleNamespace(mac=mac, loop=loop, tray=tray, message=message,
                                  dialogs=importlib.import_module("vault_tray_mac"))
        finally:
            if windll is not None:
                ctypes.windll = windll


@contextlib.contextmanager
def built(h, agent, root, watcher=None, logs=None):
    """VaultTrayApp as its __init__ builds it, with the fakes."""
    logs = logs if logs is not None else []
    with mock.patch.object(h.tray, "_require_tray_deps", lambda: (pystray, Image, ImageDraw)), \
            mock.patch.object(h.tray, "build_agent", lambda path: agent), \
            mock.patch.object(h.tray, "default_vault_path", lambda: "v"), \
            mock.patch.object(agent_update, "installed_root", lambda: root), \
            mock.patch.object(h.tray, "prepare_runtime_dir", lambda: None), \
            mock.patch.object(h.tray.VaultTrayApp, "_start_broker", lambda self: None), \
            mock.patch.object(vault_tray_autostart, "after_start", lambda *a, **k: None), \
            mock.patch.object(agent_update, "UpdateWatcher", lambda **k: watcher or Watcher()), \
            mock.patch.object(h.tray, "log_tray", logs.append), \
            mock.patch.object(h.dialogs, "log_tray", logs.append, create=True), \
            mock.patch.object(vault_agent_runtime, "log_tray", logs.append):
        app = h.tray.VaultTrayApp()
        Icon.app = app
        try:
            yield app
        finally:
            Icon.app = None


@contextlib.contextmanager
def main_thread_forbidden():
    """time.sleep, sockets, select and the disk raise AssertionError on the main thread (by thread identity; V6)."""
    patchers = []
    for target, name in ((time, "sleep"), (socket, "socket"), (select, "select"), (io, "open"), (builtins, "open"),
                         (os, "stat"), (os, "lstat"), (os, "scandir"), (os, "listdir"), (os.path, "exists"),
                         (pathlib.Path, "read_text")):
        original = getattr(target, name)

        def guarded(*args, __original=original, __name=name, **kwargs):
            if threading.current_thread() is MAIN:
                raise AssertionError(f"{__name} on the main thread")
            return __original(*args, **kwargs)
        patchers.append(mock.patch.object(target, name, guarded))
    with contextlib.ExitStack() as stack:
        for patcher in patchers:
            stack.enter_context(patcher)
        yield


def wait_main(condition, seconds: float, loop: Loop | None = None) -> bool:
    """Wait on the main thread without sleeping there, draining the loop."""
    pause, deadline = threading.Event(), time.monotonic() + seconds
    while time.monotonic() < deadline:
        if loop is not None:
            loop.drain()
        if condition():
            return True
        pause.wait(0.01)
    return condition()


def osascripts(children) -> list:
    return [child for child in children.started if child.argv[:1] == ["/usr/bin/osascript"]]


def after_dashes(argv) -> list[str]:
    return list(argv[argv.index("--") + 1:])


# -- T2 (agent_update's part), T15 ----------------------------------------------------------------------------------
class Commands(unittest.TestCase):
    @WINDOWS_BRANCH
    def test_t2_e1_the_entry_command_on_windows(self):
        _home, root, _name = mac_seams.installed_mac_root(self)
        python = root / "python" / mac_seams.PYTHON
        windows = agent_update.entry_command(root, "tray", [], windowless=True)
        self.assertEqual([Path(windows[0]), *windows[1:3], Path(windows[3]), *windows[4:]],
                         [python / "pythonw.exe", "-I", "-B", root / "start.py", "tray"])

    def test_t2_e1_the_entry_command_on_a_mac(self):
        home, root, _name = mac_seams.installed_mac_root(self)
        python = root / "python" / mac_seams.PYTHON
        with as_mac(home):
            mac = agent_update.entry_command(root, "tray", [], windowless=True)
        self.assertEqual([Path(mac[0]), *mac[1:4], Path(mac[4]), *mac[5:]],
                         [python / "bin" / "python3.13", "-I", "-S", "-B", root / "start.py", "tray"])

    def test_t15_e14_both_modules_import_on_a_mac_and_the_menu_has_eight_items(self):
        home, root, _name = mac_seams.installed_mac_root(self)
        with mac_tray(home) as h, built(h, Agent(store=object()), root, Watcher()) as app:
            self.assertFalse(hasattr(h.tray, "user32"))
            titles = [item.title() for item in app._menu().items]
        self.assertEqual(titles[:5] + titles[6:], TITLES[:5] + TITLES[6:])
        self.assertTrue(titles[5].startswith("Go back to ") and titles[5].endswith("…"), titles[5])


# -- T16: the native dialogs -------------------------------------------------------------------------------------------
class Dialogs(unittest.TestCase):
    MESSAGE = "Credential skill 2.4.1 is installed. Restart the Vault Agent on it now? The vault locks."

    def ask(self, answer):
        home = mac_seams.temporary(self, "dialog-")
        children, logs, notified = mac_seams.Children(answer), [], []
        with mac_tray(home, environ={"DYLD_LIBRARY_PATH": "/evil"}) as h, children.active(), \
                mock.patch.object(h.dialogs, "log_tray", logs.append, create=True), \
                mock.patch.object(h.dialogs, "notify", notified.append, create=True):
            result = h.message._win_message(self.MESSAGE, flags=h.message._MB_YESNO | h.message._MB_ICONQUESTION)
            from install import layout

            base = layout.child_environment()
            return result, children, logs, notified, h.message, base

    def test_t16_e15_a_yes_no_question_through_osascript_without_system_events(self):
        result, children, _logs, notified, message, base = self.ask(lambda argv, options: (0, "Restart now\n", ""))
        self.assertEqual(result, message._IDYES)
        argv = osascripts(children)[0].argv
        self.assertEqual(argv[:5], ["/usr/bin/osascript", "-e", "on run argv", "-e", "tell me to activate"])
        self.assertNotIn("System Events", " ".join(argv))
        self.assertEqual(after_dashes(argv), [self.MESSAGE, "Portable Vault", "Restart now", "Later"])
        scripts = [argv[index + 1] for index, word in enumerate(argv[:argv.index("--")]) if word == "-e"]
        self.assertFalse([script for script in scripts if "Restart the Vault Agent" in script], scripts)
        env = osascripts(children)[0].env
        self.assertEqual(env, base)
        self.assertNotIn("DYLD_LIBRARY_PATH", env)
        self.assertEqual(notified, [])

    def test_t16_e16_cancel_is_no_and_a_window_not_shown_is_said(self):
        result, _children, logs, notified, message, _base = self.ask(
            lambda argv, options: (1, "", "execution error: User canceled. (-128)"))
        self.assertEqual(result, message._IDNO)
        self.assertEqual(notified, [])
        self.assertFalse([line for line in logs if "osascript could not show" in line], logs)
        refused = "execution error: Not authorized to send Apple events. (-1743)"

        def missing(argv, options):
            raise FileNotFoundError(2, "No such file or directory", "/usr/bin/osascript")
        for answer in (lambda argv, options: (1, "", refused), missing):
            with self.subTest(answer):
                result, _children, logs, notified, message, _base = self.ask(answer)
                self.assertEqual(result, message._IDNO)
                self.assertEqual(len([line for line in logs if 'osascript could not show "Portable Vault"' in line]), 1, logs)
                self.assertEqual(len(notified), 1, notified)
                self.assertTrue(notified[0].startswith("The Vault could not show a window: "), notified)
                self.assertTrue(notified[0].endswith("; see tray.log"), notified)
                if answer is not missing:
                    self.assertIn(refused, "\n".join(logs))


# -- T17: the unlock child -----------------------------------------------------------------------------------------
class Unlock(unittest.TestCase):
    def setUp(self):
        self.home, self.root, self.name = mac_seams.installed_mac_root(self)

    def unlock(self, code=0, stderr=b""):
        children = mac_seams.Children(lambda argv, options: (
            mac_seams.FakePopen(argv, options, (code, b"secret-free output\n", stderr), delay=0.3)
            if "vaultctl.py" in argv else (0, "OK\n", "")))
        notified, agent = [], Agent()
        environ = {"PATH": "/usr/bin:/bin", "SSH_AUTH_SOCK": "/private/tmp/agent.sock", "TCL_LIBRARY": "/evil"}
        with mac_tray(self.home, environ=environ) as h, children.active(), mac_seams.spawn_recorder() as calls, \
                built(h, agent, self.root) as app, mock.patch.object(h.dialogs, "notify", lambda m: None, create=True):
            refreshed = []
            app._refresh_icon = lambda: refreshed.append(threading.current_thread().name)
            app._notify = notified.append
            began = time.monotonic()
            app._do_unlock()
            elapsed = time.monotonic() - began
            names = [thread.name for thread in threading.enumerate()]
            app._do_unlock()
            for thread in threading.enumerate():
                if thread.name == "vault-unlock":
                    thread.join(5)
            h.loop.drain()
        return SimpleNamespace(elapsed=elapsed, names=names, notified=notified, calls=calls, children=children,
                               agent=agent, refreshed=refreshed)

    def test_t17_e17_the_unlock_child_starts_on_a_worker_with_the_tool_path(self):
        run = self.unlock()
        self.assertLess(run.elapsed, 0.05)
        self.assertIn("vault-unlock", run.names)
        self.assertIn("Unlock is already running.", run.notified)
        unlocks = [call for call in run.calls if "vaultctl.py" in call.argv]
        self.assertEqual(len(unlocks), 1)
        call = unlocks[0]
        python = self.root / "python" / mac_seams.PYTHON / "bin" / "python3.13"
        self.assertEqual([Path(call.argv[0]), *call.argv[1:4], Path(call.argv[4]), *call.argv[5:]],
                         [python, "-I", "-S", "-B", self.root / "start.py", "cli", "vaultctl.py", "unlock", "--window"])
        self.assertIs(call.options.get("tools"), True)
        self.assertIs(call.options.get("wait"), False)
        self.assertEqual((call.options.get("stdout"), call.options.get("stderr")), (subprocess.PIPE, subprocess.PIPE))
        env = [child for child in run.children.started if "vaultctl.py" in child.argv][0].env
        self.assertEqual(env["PATH"], TOOL_LINE)
        self.assertLessEqual(set(env), BASE_KEYS | {"SSH_AUTH_SOCK"})
        self.assertEqual(env["SSH_AUTH_SOCK"], "/private/tmp/agent.sock")
        self.assertNotIn("unlock", [name for name, _thread in run.agent.calls])
        self.assertEqual(osascripts(run.children), [])
        self.assertEqual(len(run.refreshed), 1)

    def test_t17_e17_a_failing_child_shows_its_last_stderr_line_and_nothing_of_stdout(self):
        from secret_window import NO_WINDOW

        for tail in ("Vault Agent: wrong passphrase", NO_WINDOW):
            with self.subTest(tail):
                run = self.unlock(1, f"Traceback line\n{tail}\n".encode())
                dialogs = osascripts(run.children)
                self.assertEqual(len(dialogs), 1)
                self.assertEqual(after_dashes(dialogs[0].argv)[0], tail)
                self.assertNotIn("secret-free output", " ".join(dialogs[0].argv))

    def test_t17_unlock_window_unl01_and_activate_by_tk_calls_only(self):
        import secret_window

        err = io.StringIO()
        refused = mock.Mock(side_effect=vaultctl.CredentialError(secret_window.NO_WINDOW))
        with mock.patch("portable_vault.guard_checkout", lambda *a, **k: None), mock.patch.object(sys, "stderr", err), \
                mock.patch.object(vaultctl, "broker_unlocked", lambda: False), \
                mock.patch.object(secret_window, "_tk", refused), mock.patch.object(vaultctl, "broker_request") as sent:
            self.assertEqual(vaultctl.main(["unlock", "--window"]), 1)
        self.assertEqual(err.getvalue().strip().splitlines()[-1], secret_window.NO_WINDOW)
        sent.assert_not_called()
        root, entry = mock.Mock(), mock.Mock()
        with as_mac(self.home), children_forbidden():
            secret_window.activate(root, entry)
        called = [name for name, _args, _kwargs in root.mock_calls]
        self.assertEqual(called[:4], ["lift", "attributes", "tk.call", "after"])
        self.assertEqual(root.tk.call.call_args.args[:1], ("::tk::unsupported::MacWindowStyle",))
        root.after.call_args.args[1]()
        entry.focus_set.assert_called_once_with()


@contextlib.contextmanager
def children_forbidden():
    """No child process may start (activate uses Tk calls only: no osascript, N4)."""
    with mock.patch.object(subprocess, "Popen", mock.Mock(side_effect=AssertionError("a child started"))):
        yield


# -- T18, T19: the update window ----------------------------------------------------------------------------------
OFFER = SimpleNamespace(version="2.4.1", commit="c" * 40, author="A Person", date="2026-12-15",
                        changed_files=['scripts/a "quoted" name.py', "scripts/it's.py"])


class UpdateWindow(unittest.TestCase):
    def test_t18_e18_no_osascript_and_no_child_window_on_windows(self):
        children = mac_seams.Children()
        with children.active(), mac_seams.spawn_recorder() as calls:
            self.assertEqual(install_confirm.ask_now(OFFER, window=lambda title, text: "later"), "later")
        self.assertEqual((calls, children.started), ([], []))

    def window(self, *answers, function="ask_now", environ=None):
        home = mac_seams.temporary(self, "window-")
        replies = list(answers)

        def answer(argv, options):
            reply = replies.pop(0)
            if isinstance(reply, BaseException):
                raise reply
            return reply
        children = mac_seams.Children(answer)
        with as_mac(home, environ=environ), children.active(), mac_seams.spawn_recorder() as calls:
            result = getattr(install_confirm, function)(OFFER)
        return result, calls, children

    def test_t19_e19_the_tk_child_first_then_the_native_dialog(self):
        result, calls, children = self.window((3, "", "no Tk window could be made: TclError"), (0, "Install now\n", ""),
                                              environ={"TCL_LIBRARY": "/tmp/evil", "DYLD_INSERT_LIBRARIES": "x"})
        self.assertEqual(result, "install")
        first, second = calls
        self.assertEqual(first.argv[:4], [sys.executable, "-I", "-S", "-B"])
        self.assertEqual(key(first.argv[4]), key(install_confirm.__file__))
        self.assertEqual(first.argv[5:], ["--window", "now", "Credential skill 2.4.1 is ready", "2.4.1", "Install"])
        self.assertEqual(mac_seams.text_of(first.options.get("input")), install_confirm.summary(OFFER))
        for child in children.started:
            self.assertNotIn("TCL_LIBRARY", child.env)
            self.assertNotIn("DYLD_INSERT_LIBRARIES", child.env)
            self.assertLessEqual(set(child.env), BASE_KEYS)
        native = second.argv
        self.assertEqual(native[0], "/usr/bin/osascript")
        script = " ".join(native[:native.index("--")])
        for part in ("tell me to activate", 'buttons {"Later", "Install now"}', 'default button "Later"',
                     "return button returned of result"):
            self.assertIn(part, script)
        self.assertNotIn("System Events", script)
        self.assertEqual(after_dashes(native)[:2], [install_confirm.summary(OFFER), "Credential skill 2.4.1 is ready"])

    def test_t19_e19_a_word_outside_the_set_or_an_abort_falls_back(self):
        result, calls, _children = self.window((0, "later\n", ""))
        self.assertEqual((result, len(calls)), ("later", 1))
        for first in ((0, "install; rm -rf\n", ""), (134, "", "Abort trap: 6")):
            with self.subTest(first):
                _result, calls, _children = self.window(first, (0, "Later\n", ""))
                self.assertEqual(calls[-1].argv[0], "/usr/bin/osascript")

    def test_t19_e20_quotes_travel_as_arguments_and_none_is_said(self):
        cancel = (1, "", "execution error: User canceled. (-128)")
        result, calls, _children = self.window((3, "", "no Tk"), cancel)
        self.assertEqual(result, "later")
        self.assertEqual(after_dashes(calls[-1].argv)[0], install_confirm.summary(OFFER))
        missing = FileNotFoundError(2, "No such file or directory", "/usr/bin/osascript")
        result, _calls, _children = self.window((3, "", "no Tk"), missing)
        self.assertEqual(result, "none")
        self.assertIs(self.window((3, "", "no Tk"), (0, "2.4.1\n", ""), function="ask")[0], True)
        self.assertIs(self.window((3, "", "no Tk"), (0, "2.4.1, text returned:2.4.1\n", ""), function="ask")[0], False)

    @unittest.skipUnless((sys.platform, os.name == "nt") in start.STARTED_ON,
                         "start.py runs on Windows and macOS only (FIRST02 elsewhere)")
    def test_t19_e20_start_py_prints_conf04_last_and_the_tray_reads_it_as_later(self):
        _home, root, _name = mac_seams.installed_mac_root(self)

        def install(root_, git_env, *, commit=None, confirm=None):
            return bool(confirm(OFFER))
        err = io.StringIO()
        with mock.patch.object(start, "BOOT", lambda version: None), mock.patch.object(start, "check_root", lambda r: None), \
                mock.patch.object(switch, "recover", lambda root, **_: None), \
                mock.patch.object(start, "check_interpreter", lambda root, name: []), \
                mock.patch.object(start, "verify", lambda root, name=None: []), \
                mock.patch.object(start, "set_path", lambda *a: None), \
                mock.patch.object(start, "admit_tools", lambda root: {"git_environment": {}}), \
                mock.patch("install.rollback.retry_autostart", lambda *a: None), mock.patch.object(start, "install", install), \
                mock.patch.object(install_confirm, "ask_now", lambda offer, **k: "none"), mock.patch.object(sys, "stderr", err):
            code = start.main(["install", "--commit", "c" * 40, "--ask-now"], root=root)
        self.assertEqual(code, 1)
        lines = [line for line in err.getvalue().splitlines() if line.strip()]
        self.assertTrue(lines, "start.py install --ask-now printed nothing for a window not shown")
        last = lines[-1]
        self.assertTrue(last.startswith(NO_WINDOW_LINE), err.getvalue())
        self.assertTrue(last.endswith("); the update is offered again tomorrow."), last)
        import vault_tray

        app = vault_tray.VaultTrayApp.__new__(vault_tray.VaultTrayApp)
        app._stop, app._switching, app._worker, app._root = threading.Event(), threading.Lock(), None, root
        app._watcher, said, logged = Watcher(), [], []
        app._notify = said.append
        with mock.patch.object(agent_update, "install", lambda *a, **k: (False, last)), \
                mock.patch.object(vault_tray, "log_tray", logged.append):
            app._switch("install", ask_now=True)
        self.assertEqual(app._watcher.later_offers, [app._watcher.offer])
        self.assertIn("The update window could not be shown; see tray.log", said)
        self.assertTrue([line for line in logged if "could not be shown" in line], logged)


# -- T20, T30, T31: the tray's threads ---------------------------------------------------------------------------------
class Threads(unittest.TestCase):
    def setUp(self):
        self.home, self.root, self.name = mac_seams.installed_mac_root(self)
        previous = mac_seams.make_mac_partial(self.root, "2.3.9", "a" * 40)
        os.rename(self.root / "versions" / f"{previous}.partial", self.root / "versions" / previous)
        (self.root / "current.json").write_text(json.dumps({"current": self.name, "previous": previous}), "utf-8")

    def test_t20_e30_sigterm_quits_through_the_sigwait_thread(self):
        fired, order, agent, logs = threading.Event(), [], Agent(store=object()), []
        handlers = []

        def sigmask(how, mask):
            order.append(("mask", how, set(mask), threading.current_thread() is MAIN))
            return set()

        def sigwait(wanted):
            order.append(("sigwait", set(wanted), threading.current_thread().name))
            fired.wait(10)
            import signal
            return signal.SIGTERM

        def scenario(icon, setup):
            setup(icon)
            threading.Timer(0.2, fired.set).start()
            wait_main(icon.stopped.is_set, 10, loop)
        with mac_tray(self.home) as h, built(h, agent, self.root, logs=logs), \
                mock.patch("signal.pthread_sigmask", sigmask, create=True), mock.patch("signal.sigwait", sigwait, create=True), \
                mock.patch("signal.signal", lambda number, handler: handlers.append(number)), \
                mock.patch.object(h.tray.VaultTrayApp, "_start_broker", lambda self: order.append(("broker",))), \
                mock.patch.object(Icon, "scenario", staticmethod(scenario)):
            loop = h.loop
            code = h.tray.main([])
            import signal
            block = signal.SIG_BLOCK  # read under the seam: Windows has no SIG_BLOCK
        self.assertEqual(code, 0)
        masks = [entry for entry in order if entry[0] == "mask"]
        self.assertEqual(masks[0][1:], (block, {signal.SIGTERM}, True))
        self.assertLess(order.index(masks[0]), order.index(("broker",)))
        self.assertIn(("sigwait", {signal.SIGTERM}, "vault-sigterm"), order)
        self.assertIn("tray stopping", logs)
        self.assertIn("shutdown", [name for name, _thread in agent.calls])
        self.assertNotIn(signal.SIGTERM, handlers)

    def test_t30_e35_no_menu_callback_or_callable_blocks_the_main_thread(self):
        gate, findings = threading.Event(), {}
        agent, watcher = Agent(gate=gate), Watcher(gate=gate)
        children = mac_seams.Children(lambda argv, options: (1, "", "refused") if "install" in argv else (0, "OK\n", ""))

        def blocked(call):
            if threading.current_thread() is MAIN:
                raise AssertionError(f"SPAWN on the main thread: {call.argv}")
            gate.wait(10)

        def scenario(icon, setup):
            began = time.monotonic()
            setup(icon)
            findings["setup"] = time.monotonic() - began
            started, notes = [], []
            real_start = threading.Thread.start

            def start_(thread):
                started.append(thread.name)
                return real_start(thread)
            app._notify = lambda message, _real=app._notify: (notes.append(message), _real(message))[-1]
            with main_thread_forbidden(), mock.patch.object(threading.Thread, "start", start_):
                for item in icon.menu.items:
                    for check in (item.enabled, item.visible, item.text):
                        if callable(check):
                            began = time.monotonic()
                            check(item)
                            findings.setdefault("callables", []).append(time.monotonic() - began)
                    began = time.monotonic()
                    app._refresh_icon()
                    findings.setdefault("refresh", []).append(time.monotonic() - began)
                    before, began = len(started), time.monotonic()
                    item.action(icon, item)
                    findings.setdefault("clicks", []).append((item.title(), time.monotonic() - began,
                                                              started[before:], gate.is_set()))
                    before, noted = len(started), len(notes)
                    item.action(icon, item)
                    findings.setdefault("again", []).append((item.title(), started[before:], notes[noted:]))
            gate.set()
            findings["done"] = wait_main(lambda: icon.stopped.is_set() and not [
                thread for thread in threading.enumerate() if thread.name.startswith("vault-")
                and thread.name not in ("vault-state", "vault-sigterm")], 15, h.loop)
        with mac_tray(self.home) as h, children.active(), mac_seams.spawn_recorder(blocked) as calls, \
                built(h, agent, self.root, watcher) as app, mock.patch.object(Icon, "scenario", staticmethod(scenario)):
            app.run(prompt_on_start=False)
            icon = app._icon
        self.assertLess(findings["setup"], 0.005)
        self.assertLess(max(findings["callables"]), 0.005)
        self.assertLess(max(findings["refresh"]), 0.005)
        for title, seconds, threads, opened in findings["clicks"]:
            self.assertLess(seconds, 0.05, title)
            self.assertFalse(opened, title)
            self.assertTrue([name for name in threads if name.startswith("vault-")], (title, threads))
        for title, threads, notes in findings["again"]:
            self.assertEqual([name for name in threads if name.startswith("vault-")], [], title)
            self.assertTrue([note for note in notes if "already running" in note], (title, notes))
        self.assertTrue(findings["done"])
        commands = [call for call in calls]
        self.assertTrue([call for call in commands if call.argv[0] == "/usr/bin/osascript" and call.options.get("tools") is False])
        page = [call for call in commands if "page" in call.argv]
        self.assertTrue(page and all(page[0].options.get(name) == subprocess.DEVNULL for name in ("stdin", "stdout", "stderr")))
        self.assertTrue([call for call in commands if "install" in call.argv and call.options.get("tools") is True])
        self.assertTrue([call for call in commands if "vaultctl.py" in call.argv and "--window" in call.argv])
        self.assertTrue(watcher.checked)
        names = [name for name, _thread in agent.calls]
        self.assertIn("lock", names)
        self.assertIn("shutdown", names)
        self.assertTrue(icon.stopped.is_set())
        self.assertEqual([(name, thread.name) for name, thread in icon.calls if thread is not MAIN], [])

    def live(self, agent, scenario):
        logs = []
        with mac_tray(self.home) as h, built(h, agent, self.root, Watcher(), logs=logs) as app, \
                mock.patch.object(Icon, "scenario", staticmethod(lambda icon, setup: scenario(h, app, icon, setup))):
            refreshed = []
            real = app._refresh_icon
            app._refresh_icon = lambda: (refreshed.append(threading.current_thread() is MAIN), real())
            app.run(prompt_on_start=False)
        return app, logs, refreshed

    def test_t31_e36_the_menu_follows_the_agent_within_one_poll(self):
        agent, seen = Agent(unlocked=False), {}

        def scenario(h, app, icon, setup):
            setup(icon)
            items = {item.title(): item for item in icon.menu.items}
            unlock, lock = items["Unlock…"], items["Lock"]
            before = len(seen.setdefault("refreshed", []))
            agent.unlocked = True
            unlock.enabled(unlock)
            seen["followed"] = wait_main(lambda: app._state.get("unlocked") is True, 2.5, h.loop)
            seen["menu"] = (lock.enabled(lock), unlock.enabled(unlock))
            h.loop.drain()
            seen["handed"] = len(h.loop.handed)
            agent.hold = threading.Event()
            unlock.enabled(unlock)
            wait_main(agent.held.is_set, 3, h.loop)
            lock.action(icon, lock)
            wait_main(lambda: app._state.get("unlocked") is False, 3, h.loop)
            agent.hold.set()
            agent.hold = None
            wait_main(lambda: False, 0.3, h.loop)
            seen["stale dropped"] = app._state.get("unlocked")
            agent.status_error = OSError("refused")
            for _poll in range(3):
                count = len(agent.calls)
                unlock.enabled(unlock)
                wait_main(lambda: len(agent.calls) > count, 3, h.loop)
            seen["after errors"] = dict(app._state)
            agent.status_error, agent.unlocked = None, True
            unlock.enabled(unlock)
            seen["recovered"] = wait_main(lambda: app._state.get("unlocked") is True, 3, h.loop)
            began = time.monotonic()
            unlock.enabled(unlock)
            seen["callable"] = time.monotonic() - began
            seen["alive"] = [thread.name for thread in threading.enumerate() if thread.name == "vault-state"]
            icon.stop()
        app, logs, refreshed = self.live(agent, scenario)
        self.assertTrue(seen["followed"])
        self.assertEqual(seen["menu"], (True, False))
        self.assertTrue(refreshed and not [main for main in refreshed if not main], refreshed)
        self.assertGreaterEqual(seen["handed"], 1)
        self.assertNotIn("MainThread", [thread for name, thread in agent.calls if name == "status"])
        self.assertIs(seen["stale dropped"], False, "a poll older than the worker's write is dropped (W6 c)")
        self.assertIs(seen["after errors"].get("unlocked"), False)
        self.assertEqual(len([line for line in logs if line == "state poll failed: OSError"]), 1, logs)
        self.assertTrue(seen["recovered"])
        self.assertTrue(seen["alive"])
        self.assertLess(seen["callable"], 0.005)

    def test_t31_e36_the_first_poll_comes_before_the_icon(self):
        agent = Agent(unlocked=True)

        def scenario(h, app, icon, setup):
            setup(icon)
            icon.stop()
        app, _logs, _refreshed = self.live(agent, scenario)
        self.assertEqual(app._icon.seen_visible[0].get("unlocked"), True)

    @WINDOWS_BRANCH
    def test_t15_t30_t31_windows_is_unchanged_after_a_mac_import(self):
        with mac_tray(self.home):
            pass
        import vault_tray  # as Windows imports it: user32 bound, status and the state read on the calling thread

        self.assertTrue(hasattr(vault_tray, "user32"), "on Windows the same import binds user32")
        windows = vault_tray.VaultTrayApp.__new__(vault_tray.VaultTrayApp)
        windows._root, windows.agent, shown = None, SimpleNamespace(status=lambda: {"unlocked": False}), []
        with mock.patch.object(vault_tray, "_show_info", lambda text: shown.append(threading.current_thread())):
            windows._do_status()
        self.assertEqual(shown, [threading.current_thread()])
        windows.agent = mock.Mock()
        windows.agent.status.return_value = {"unlocked": True}
        self.assertTrue(windows._unlocked())
        windows.agent.status.assert_called_once_with()


# -- T29 (vaultctl's part): the person's own command -------------------------------------------------------------------
class PersonsCommand(unittest.TestCase):
    def test_t29_e34_vaultctl_run_keeps_the_persons_environment_with_the_mapped_secret(self):
        home = mac_seams.temporary(self, "run-")
        children, logs = mac_seams.Children(), mac_seams.Logs()
        environ = {"TCL_LIBRARY": "/tmp/person", "PATH": "/usr/local/bin:/usr/bin"}
        with as_mac(home, environ=environ), children.active(), mac_seams.spawn_recorder() as calls, logs.active(), \
                mock.patch("portable_vault.guard_checkout", lambda *a, **k: None), \
                mock.patch("portable_vault.secret_store_enabled", lambda *a, **k: False), \
                mock.patch.object(vaultctl, "broker_unlocked", lambda: True), \
                mock.patch.object(vaultctl, "_mapped_environment",
                                  lambda entry, maps: {**os.environ, "API_KEY": "secret-value"}):
            mapped = {**os.environ, "API_KEY": "secret-value"}
            code = vaultctl.main(["run", "--entry", "e", "--map", "API_KEY=field", "--", "/usr/bin/env"])
        self.assertEqual(code, 0)
        self.assertEqual(len(calls), 1)
        options = calls[0].options
        self.assertIs(options.get("allow_scrubbed"), True)
        self.assertIs(options.get("tools"), False)
        self.assertIs(options.get("new_session"), False)
        self.assertEqual((options.get("stdin"), options.get("stdout"), options.get("stderr")), (None, None, None))
        self.assertEqual(children.started[0].env, mapped)
        self.assertIn("API_KEY=<redacted>", calls[0].log())
        self.assertNotIn("secret-value", logs.text())

    def test_t29_e34_the_persons_command_sites(self):
        sites, wrong = mac_seams.scan_tree(only={"vaultctl.py", "vault_credentials.py"})
        self.assertEqual(wrong, [])
        self.assertEqual(set(sites), {("vaultctl.py", "main"), ("vault_credentials.py", "main")})
        files = [SCRIPTS / "vaultctl.py", SCRIPTS / "vault_credentials.py"]
        self.assertEqual(mac_seams.scrubbed_files(files), {"vaultctl.py", "vault_credentials.py"})


if __name__ == "__main__":
    unittest.main()
