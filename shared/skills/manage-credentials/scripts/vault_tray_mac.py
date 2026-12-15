"""The tray on a Mac (stage 3 card C6): native dialogs through osascript, the unlock child, and the thread
discipline of R2 for VaultTrayApp (MacTray): nothing blocks pystray's main thread, and worker threads hand every
UI update back to it.

Standard library only (PyObjCTools.AppHelper.callAfter is imported when a worker hands an update to the main
thread). Every process starts through install.layout.spawn (R1: the scrubbed environment, an argument list). A
dialog runs on a worker thread, never uses System Events (`tell me to activate` activates osascript's own process
and needs no Automation consent), carries its text as arguments and never inside the script, and returns only the
button's name, read as one word of a fixed set. A dialog that could not be shown is never a silent No: it is
logged at warning and notified (TRAY01), and the caller gets its "no" answer, the safe branch. Nothing here reads,
passes or logs a credential: the unlock child sends the passphrase to the agent itself, its stdout is discarded,
and only its last stderr line is shown (UNL02)."""
from __future__ import annotations

import functools
import os
import queue
import subprocess
import threading
import time
from pathlib import Path
from typing import Any, Callable

from vault_agent_runtime import log_tray

TITLE = "Portable Vault"
OSASCRIPT = "/usr/bin/osascript"
CANCELLED = "User canceled"  # osascript's stderr for the cancel button (-128)
NOT_SHOWN = "The Vault could not show a window: {reason}; see tray.log"  # TRAY01, notified
UNLOCK_SECONDS = 600  # the unlock child is ended after ten minutes
POLL_SECONDS = 2.0  # how often vault-state asks the agent (at once after a menu callable asked for it)
STATUS_TIMEOUT = 0.5  # VaultAgent.status(timeout=): the limit of one poll (W6)
TITLES = {"check": "Check for updates", "install": "Install update", "lock": "Lock", "page": "Open the admin page",
          "quit": "Quit", "rollback": "Go back", "status": "Status", "unlock": "Unlock"}  # by name, for "already running"
_DIALOG = "display dialog (item 1 of argv) with title (item 2 of argv) "
_notifier: Callable[[str], None] | None = None


def on_mac() -> bool:
    """Off Windows (read at call time, card C16): the paths of this module."""
    return os.name != "nt"


def offloaded(name: str, work: str | None = None) -> Callable:
    """A menu callback of VaultTrayApp: on Windows as written; off Windows its work runs on vault-<name> through
    _offload and the callback returns at once (R2). work names the MacTray method that does it (given the callback's
    arguments); without one the callback's own body runs on the worker."""
    def wrap(callback: Callable) -> Callable:
        @functools.wraps(callback)
        def menu_callback(self: Any, *args: Any) -> Any:
            if not on_mac():
                return callback(self, *args)
            target = getattr(self, work) if work else functools.partial(callback, self)
            return self._offload(name, lambda: target(*args))
        return menu_callback
    return wrap


def set_notifier(function: Callable[[str], None] | None) -> None:
    """The tray's balloon (VaultTrayApp._notify), which TRAY01 uses; None: only logged."""
    global _notifier
    _notifier = function


def notify(message: str) -> None:
    try:
        if _notifier is not None:
            _notifier(message)
    except Exception:  # noqa: BLE001 - a balloon that cannot be shown is already logged
        pass


def _text(value: Any) -> str:
    return value.decode("utf-8", "replace") if isinstance(value, bytes) else (value or "")


def _tail(text: str) -> str:
    lines = [line.strip() for line in _text(text).splitlines() if line.strip()]
    return lines[-1] if lines else ""


def _run(argv: list[str]) -> tuple[int | None, str, str]:
    """(exit code, stdout, stderr) of a child started through layout.spawn with the scrubbed environment and no time
    limit (a person reads the dialog: L10 a); (None, "", the reason) when it could not start."""
    from install import layout

    try:
        done = layout.spawn(argv, tools=False, capture_output=True)
    except OSError as exc:
        return None, "", str(exc)
    return done.returncode, _text(done.stdout), _text(done.stderr)


def _not_shown(title: str, reason: str) -> None:
    log_tray(f'warning: osascript could not show "{title}": {reason}')
    notify(NOT_SHOWN.format(reason=reason))


def _dialog(arguments: list[str], display: str, words: tuple[str, ...], *, title: str,
            cancel: str | None = None) -> str | None:
    """The button pressed, one of words (cancel for the cancel button); None when no dialog was shown, said."""
    script = ["-e", "on run argv", "-e", "tell me to activate", "-e", display, "-e",
              "return button returned of result", "-e", "end run"]
    code, out, err = _run([OSASCRIPT, *script, "--", *arguments])
    answer = out.rstrip("\n")
    if code == 0 and answer in words:
        return answer
    if cancel is not None and code == 1 and CANCELLED in err:
        return cancel
    if code is None:
        reason = err or "osascript could not start"
    else:
        reason = _tail(err) or (f"exit code {code}" if code else "an answer outside its buttons")
    _not_shown(title, reason)
    return None


def show_info(message: str, *, title: str = TITLE) -> bool:
    """A dialog with one OK button; True when it was shown."""
    return _dialog([message, title], _DIALOG + 'buttons {"OK"} default button "OK" with icon note', ("OK",),
                   title=title) is not None


def show_error(message: str, *, title: str = TITLE) -> None:
    _dialog([message, title], _DIALOG + 'buttons {"OK"} default button "OK" with icon stop', ("OK",), title=title)


def ask_yes_no(message: str, *, yes: str, no: str, title: str = TITLE) -> bool:
    """Buttons {no, yes}, no the default and the cancel button; True only for yes. A dialog not shown is no."""
    display = (_DIALOG + "buttons {item 4 of argv, item 3 of argv} default button (item 4 of argv) "
               "cancel button (item 4 of argv) with icon note")
    return _dialog([message, title, yes, no], display, (yes, no), title=title, cancel=no) == yes


def prompt_passphrase(root: Path, cancelled: Callable[[], bool] | None = None) -> None:
    """The unlock child, `start.py cli vaultctl.py unlock --window` of the installed copy, started through
    layout.spawn with the tools' PATH (P1); it sends the passphrase to the agent itself, so this returns None
    always. It is waited for (cancelled looked at every 0.2 s, ten minutes at most, then ended); a non-zero exit
    shows an error dialog with the child's last stderr line (M7, UNL02); its stdout is discarded."""
    import agent_update
    from install import layout

    stopped = cancelled or (lambda: False)
    if stopped():
        return None
    try:
        command = agent_update.entry_command(Path(root), "cli", ["vaultctl.py", "unlock", "--window"])
        child = layout.spawn(command, tools=True, root=Path(root), wait=False, stdin=subprocess.DEVNULL,
                             stdout=subprocess.PIPE, stderr=subprocess.PIPE)
    except Exception as exc:  # noqa: BLE001 - said in a dialog, never raised into the tray
        show_error(f"The unlock window could not start ({type(exc).__name__}).")
        return None
    deadline = time.monotonic() + UNLOCK_SECONDS
    while True:
        try:
            _out, err = child.communicate(timeout=0.2)
            break
        except subprocess.TimeoutExpired:
            if stopped() or time.monotonic() >= deadline:
                child.terminate()
                try:
                    child.communicate(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()
                return None
    if child.returncode != 0 and not stopped():
        show_error(_tail(_text(err)) or f"The unlock window ended with exit code {child.returncode}.")
    return None


class MacTray:
    """R2 for VaultTrayApp off Windows (card C6, V3, W6). Menu callbacks hand their work to _offload and return;
    the callables pystray evaluates on the main thread read _state only, kept live by the vault-state thread;
    _refresh_icon, the balloon and icon.stop reach the main thread through _ui (AppHelper.callAfter)."""

    def _mac_setup(self) -> None:
        if not on_mac():
            return
        self._busy: dict[str, threading.Lock] = {}
        self._state: dict[str, Any] = {"unlocked": False, "offer": False, "previous": None, "switching": False}
        self._state_lock, self._generation, self._poll_failed = threading.Lock(), 0, False
        self._poll_now, self._first_poll = threading.Event(), threading.Event()
        self._ui_queue: queue.Queue = queue.Queue()
        set_notifier(self._notify)

    def _offload(self, name: str, work: Callable[[], Any]) -> None:
        """Run work on the daemon thread vault-<name> and return at once; a second call while it runs only says so."""
        busy = self._busy.setdefault(name, threading.Lock())
        if not busy.acquire(blocking=False):
            self._notify(f"{TITLES.get(name, name)} is already running.")
            return

        def run() -> None:
            try:
                work()
            except Exception as exc:  # noqa: BLE001 - logged, never raised into the tray
                log_tray(f"{name} failed: {type(exc).__name__}")
            finally:
                busy.release()
        thread = threading.Thread(target=run, name=f"vault-{name}", daemon=True)
        if name in ("install", "rollback"):
            self._worker = thread  # run waits for a switch worker before the process ends
        thread.start()

    def _ui(self, function: Callable[[], Any]) -> None:
        """Run function on the main thread: at once there (and on Windows), else queued and posted by callAfter."""
        if os.name == "nt" or threading.current_thread() is threading.main_thread():
            function()
            return
        self._ui_queue.put(function)
        try:
            from PyObjCTools import AppHelper

            AppHelper.callAfter(self._drain_ui)
        except Exception as exc:  # noqa: BLE001 - no run loop to post to: logged
            log_tray(f"the tray's main thread could not be reached: {type(exc).__name__}")

    def _drain_ui(self) -> None:
        while True:
            try:
                function = self._ui_queue.get_nowait()
            except queue.Empty:
                return
            try:
                function()
            except Exception as exc:  # noqa: BLE001 - one failed update never stops the others
                log_tray(f"tray update failed: {type(exc).__name__}")

    def _mac_note(self, message: str) -> None:
        """_notify off Windows: logged on a worker (on the main thread, by a short thread of its own), the balloon
        through _ui."""
        if threading.current_thread() is threading.main_thread():
            threading.Thread(target=log_tray, args=(message,), name="tray-note", daemon=True).start()
        else:
            log_tray(message)

        def balloon() -> None:
            try:
                if self._icon is not None:
                    self._icon.notify(message, TITLE)
            except Exception:  # noqa: BLE001 - a balloon the platform cannot show is only logged
                pass
        self._ui(balloon)

    def _shown(self, key: str) -> Any:
        """A menu callable's value: _state only, and the next poll asked for at once."""
        self._poll_now.set()
        return self._state.get(key)

    def _write_state(self, values: dict[str, Any], generation: int | None = None) -> bool:
        """Write values into _state: a worker's write (generation None) starts a new generation; a poll taken under
        an older generation is dropped (W6 c). True when a value changed."""
        with self._state_lock:
            if generation is not None and generation != self._generation:
                return False
            if generation is None:
                self._generation += 1
            changed = any(self._state.get(key) != value for key, value in values.items())
            self._state = {**self._state, **values}
            return changed

    def _poll_state(self) -> bool:
        """One poll: the agent's status (its own 0.5 s limit), the previous copy, the offer, the switch. A poll that
        fails keeps the state and is logged once until one succeeds."""
        import agent_update

        generation = self._generation
        try:
            status = self.agent.status(timeout=STATUS_TIMEOUT)
            if status is None:
                raise TimeoutError("no answer")
            values = {"unlocked": bool(status.get("unlocked")), "previous": agent_update.previous_version(self._root),
                      "offer": self._watcher is not None and self._watcher.offer is not None,
                      "switching": self._switching.locked()}
        except Exception as exc:  # noqa: BLE001 - the last state stays; the loop goes on
            if not self._poll_failed:
                log_tray(f"state poll failed: {type(exc).__name__}")
            self._poll_failed = True
            return False
        self._poll_failed = False
        return self._write_state(values, generation)

    def _state_loop(self) -> None:
        first = True
        while not self._stop.is_set():
            changed = self._poll_state()
            self._first_poll.set()
            if changed and not first:
                self._ui(self._refresh_icon)
            first = False
            self._poll_now.wait(POLL_SECONDS)
            self._poll_now.clear()

    def _start_state(self) -> None:
        """vault-state, and its first poll before the menu and the icon exist (W6 d)."""
        threading.Thread(target=self._state_loop, name="vault-state", daemon=True).start()
        self._first_poll.wait(STATUS_TIMEOUT * 4)

    def _after_action(self, **values: Any) -> None:
        """A worker's own write after its action (the agent asked once when values are not given), then one refresh."""
        if not values:
            try:
                status = self.agent.status(timeout=STATUS_TIMEOUT)
            except Exception:  # noqa: BLE001 - the next poll says it
                status = None
            values = {"unlocked": bool(status.get("unlocked"))} if status is not None else {}
        if values:
            self._write_state(values)
        self._ui(self._refresh_icon)

    def _unlock_work(self, *_menu: Any) -> None:
        """Unlock… on vault-unlock: the unlock child (prompt_passphrase), never agent.unlock here, then a refresh."""
        if self.agent._store is not None or self._state.get("unlocked"):
            if self.agent._store is None:
                show_info("Vault is already unlocked.")
            self._ui(self._refresh_icon)
            return

        def stopping() -> bool:
            return self._stop.is_set() or self.agent._fenced()
        if stopping():
            return
        if self._root is None:
            show_info("Unlock from a terminal: python vaultctl.py unlock (this tray runs without an installed copy).")
            return
        prompt_passphrase(self._root, cancelled=stopping)
        self._after_action()

    def _lock_work(self, *_menu: Any) -> None:
        self.agent.lock()
        self._after_action(unlocked=False)

    def _status_work(self, *_menu: Any) -> None:
        from vault_tray_message import status_text

        show_info(status_text(self.agent.status(), self._root))

    def _install_work(self, *_menu: Any, ask_now: bool = False) -> None:
        self._switch("install", ask_now=ask_now)

    def _rollback_work(self, *_menu: Any) -> None:
        self._switch("rollback")

    def _quit_work(self, icon: Any, *_menu: Any) -> None:
        """Quit, and SIGTERM through vault-sigterm: logged, the agent shut down, the icon stopped on the main thread."""
        log_tray("tray stopping")
        try:
            self.agent.shutdown()
        except Exception:  # noqa: BLE001 - stopping either way
            pass
        self._stop.set()
        self._ui(icon.stop)


def watch_sigterm(app: Any) -> threading.Thread:
    """vault-sigterm (M4): SIGTERM is blocked in every thread (vault_tray.main) and taken here by sigwait, then the
    tray quits as its Quit does, once its icon exists (looked for every 0.2 s)."""
    import signal

    def wait() -> None:
        signal.sigwait({signal.SIGTERM})
        log_tray("SIGTERM received")
        while app._icon is None and not app._stop.is_set():
            time.sleep(0.2)
        if app._icon is not None:
            app._do_quit(app._icon)
        else:
            app._stop.set()
    thread = threading.Thread(target=wait, name="vault-sigterm", daemon=True)
    thread.start()
    return thread
