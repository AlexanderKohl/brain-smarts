"""Per-login Vault Agent tray app: broker + unlock prompt + grey/red status icon. On a Mac (stage 3 card C6)
the Win32 names are not bound, the dialogs are vault_tray_mac's and nothing blocks pystray's main thread (R2)."""

from __future__ import annotations

import argparse
import ctypes
import os
import signal
import threading
import time
from pathlib import Path
from typing import Any

import agent_update
import vault_tray_autostart
from portable_vault import CredentialError, default_vault_path
from secret_store.errors import SecretStoreError
from vault_agent import AgentAlreadyRunning, VaultAgent, build_agent
from vault_agent_runtime import NotPrivate, ipc_address, log_tray, prepare_runtime_dir
from vault_broker_client import broker_available
from vault_tray_mac import MacTray, offloaded, on_mac as _mac, watch_sigterm
# The message boxes run on threads of their own (vault_tray_message says why); the names stay bound
# here because the tray calls them and its tests patch them here.
from vault_tray_message import (  # noqa: F401
    _IDYES, _MB_ICONQUESTION, _MB_YESNO, _ask_unlock_now, _show_error, _show_info, _win_message, status_text, stop_icon,
)

if os.name == "nt":  # a module-level if: the module imports on a Mac (card C6)
    from ctypes import wintypes

    user32 = ctypes.windll.user32
    kernel32 = ctypes.windll.kernel32

# Win32 dialog constants
_WM_DESTROY = 0x0002
_WM_CLOSE = 0x0010
_WM_COMMAND = 0x0111
_WM_SETFOCUS = 0x0007
_BS_DEFPUSHBUTTON = 0x00000001
_BS_PUSHBUTTON = 0x00000000
_ES_PASSWORD = 0x0020
_ES_AUTOHSCROLL = 0x0080
_ES_LEFT = 0x0000
_WS_CHILD = 0x40000000
_WS_VISIBLE = 0x10000000
_WS_TABSTOP = 0x00010000
_WS_CAPTION = 0x00C00000
_WS_SYSMENU = 0x00080000
_WS_POPUP = 0x80000000
_WS_BORDER = 0x00800000
_DS_MODALFRAME = 0x00000080
_WS_EX_DLGMODALFRAME = 0x00000001
_WS_EX_TOPMOST = 0x00000008
_SWP_SHOWWINDOW = 0x0040
_SW_SHOW = 5
_SPI_GETWORKAREA = 0x0030
_WHITE_BRUSH = 0
_IDC_EDIT = 1001
_IDC_OK = 1002
_IDC_CANCEL = 1003

FENCE_SECONDS = 300  # how long a restart after a switch waits for the agent to be idle
WORKER_JOIN_SECONDS = 600  # how long the end of the tray waits for a switch worker showing an error

if os.name == "nt":
    _LRESULT = ctypes.c_ssize_t
    _WNDPROC = ctypes.WINFUNCTYPE(
        _LRESULT, wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM
    )
    # Without these, ctypes passes a 64-bit LPARAM (a pointer, for example during window creation) as a
    # 32-bit int, and the call fails with "OverflowError: int too long to convert".
    user32.DefWindowProcW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.DefWindowProcW.restype = _LRESULT
    user32.SendMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.SendMessageW.restype = _LRESULT
    user32.PostMessageW.argtypes = [wintypes.HWND, wintypes.UINT, wintypes.WPARAM, wintypes.LPARAM]
    user32.PostMessageW.restype = wintypes.BOOL

    class _RECT(ctypes.Structure):
        _fields_ = [
            ("left", wintypes.LONG),
            ("top", wintypes.LONG),
            ("right", wintypes.LONG),
            ("bottom", wintypes.LONG),
        ]

    class _WNDCLASSW(ctypes.Structure):
        _fields_ = [
            ("style", wintypes.UINT),
            ("lpfnWndProc", _WNDPROC),
            ("cbClsExtra", ctypes.c_int),
            ("cbWndExtra", ctypes.c_int),
            ("hInstance", wintypes.HINSTANCE),
            ("hIcon", wintypes.HICON),
            ("hCursor", wintypes.HANDLE),
            ("hbrBackground", wintypes.HBRUSH),
            ("lpszMenuName", wintypes.LPCWSTR),
            ("lpszClassName", wintypes.LPCWSTR),
        ]


def _require_tray_deps() -> tuple[Any, Any, Any]:
    try:
        import pystray
        from PIL import Image, ImageDraw
    except ImportError as exc:
        raise SystemExit(
            "Missing tray dependencies. From the repo root run:\n"
            "  cd <brain root>   (the folder holding CONTRACT.md)\n"
            "  python -m pip install -r shared/skills/manage-credentials/requirements.txt"
        ) from exc
    return pystray, Image, ImageDraw


def _work_area() -> _RECT:
    rect = _RECT()
    user32.SystemParametersInfoW(_SPI_GETWORKAREA, 0, ctypes.byref(rect), 0)
    return rect


def _position_near_tray(width: int, height: int, margin: int = 12) -> tuple[int, int]:
    area = _work_area()
    x = int(area.right - width - margin)
    y = int(area.bottom - height - margin)
    return max(int(area.left), x), max(int(area.top), y)


def _make_icon(unlocked: bool, Image: Any, ImageDraw: Any) -> Any:
    colour = (200, 40, 40, 255) if unlocked else (140, 140, 140, 255)
    image = Image.new("RGBA", (64, 64), (0, 0, 0, 0))
    draw = ImageDraw.Draw(image)
    draw.ellipse((4, 4, 60, 60), fill=colour)
    draw.rectangle((22, 30, 42, 50), fill=(255, 255, 255, 230))
    draw.arc((24, 16, 40, 36), start=0, end=180, fill=(255, 255, 255, 230), width=4)
    return image


def _prompt_passphrase(title: str = "Unlock Portable Vault", cancelled: Any = None) -> str | None:
    """Modal Win32 password dialog anchored near the system tray (closes on OK/Cancel).

    `cancelled` (plan R22): when it returns True the window is not made, or closes itself while open
    (it is looked at every 0.2 seconds), and nothing is returned; it is looked at again after the
    window has returned. The window also closes itself after ten minutes."""
    stopped = cancelled or (lambda: False)
    if stopped():
        return None
    result: dict[str, str | None] = {"value": None}
    window: dict[str, Any] = {"hwnd": None, "cancelled": False}
    done = threading.Event()

    def ui() -> None:
        try:
            result["value"] = _win_password_dialog(title, window)
        finally:
            done.set()

    thread = threading.Thread(target=ui, name="vault-passphrase-ui", daemon=True)
    thread.start()
    deadline = time.monotonic() + 600
    while not done.wait(timeout=0.2):
        if stopped() or time.monotonic() >= deadline:
            window["cancelled"] = True  # a window not yet made closes as soon as it is
            if window["hwnd"]:
                user32.PostMessageW(window["hwnd"], _WM_CLOSE, 0, 0)
            return None
    if stopped():
        return None
    value = result["value"]
    if value is None:
        return None
    value = value.strip()
    return value or None


_WM_KEYDOWN = 0x0100
_VK_RETURN = 0x0D
_VK_ESCAPE = 0x1B
_DIALOG_CLIENT_HEIGHT = 132  # the buttons end at 116; 16 below them, as at the sides


def _dialog_key_command(message: int, key: int) -> int | None:
    """The button a key press stands for: Enter is OK, Esc is Cancel, anything else none."""
    if message != _WM_KEYDOWN:
        return None
    return {_VK_RETURN: _IDC_OK, _VK_ESCAPE: _IDC_CANCEL}.get(int(key))


def _outer_size(client_width: int, client_height: int, style: int, ex_style: int) -> tuple[int, int]:
    """Window size whose inside is the given size, so the title bar never eats the buttons."""
    rect = _RECT(0, 0, client_width, client_height)
    if not user32.AdjustWindowRectEx(ctypes.byref(rect), style, False, ex_style):
        return client_width + 16, client_height + 48
    return rect.right - rect.left, rect.bottom - rect.top


def _win_password_dialog(title: str, window: dict[str, Any] | None = None) -> str | None:
    style = _WS_POPUP | _WS_CAPTION | _WS_SYSMENU | _DS_MODALFRAME
    ex_style = _WS_EX_DLGMODALFRAME | _WS_EX_TOPMOST
    width, height = _outer_size(372, _DIALOG_CLIENT_HEIGHT, style, ex_style)
    x, y = _position_near_tray(width, height, margin=16)
    hinstance = kernel32.GetModuleHandleW(None)
    class_name = "PortableVaultUnlockDialog"
    state: dict[str, Any] = {
        "hwnd": None,
        "edit": None,
        "result": None,
        "finished": False,
    }

    @_WNDPROC
    def wndproc(hwnd, msg, wparam, lparam):  # type: ignore[no-untyped-def]
        if msg == _WM_SETFOCUS and state["edit"]:
            user32.SetFocus(state["edit"])
            return 0
        if msg == _WM_COMMAND:
            control_id = int(wparam & 0xFFFF)
            if control_id == _IDC_OK:
                length = user32.GetWindowTextLengthW(state["edit"]) + 1
                buf = ctypes.create_unicode_buffer(length)
                user32.GetWindowTextW(state["edit"], buf, length)
                state["result"] = buf.value
                state["finished"] = True
                user32.DestroyWindow(hwnd)
                return 0
            if control_id == _IDC_CANCEL:
                state["result"] = None
                state["finished"] = True
                user32.DestroyWindow(hwnd)
                return 0
        if msg == _WM_CLOSE:
            state["result"] = None
            state["finished"] = True
            user32.DestroyWindow(hwnd)
            return 0
        if msg == _WM_DESTROY:
            user32.PostQuitMessage(0)
            return 0
        return user32.DefWindowProcW(hwnd, msg, wparam, lparam)

    # Keep callback alive for the class lifetime.
    state["wndproc"] = wndproc

    wc = _WNDCLASSW()
    wc.lpfnWndProc = wndproc
    wc.hInstance = hinstance
    wc.hCursor = user32.LoadCursorW(None, 32512)  # IDC_ARROW
    wc.hbrBackground = ctypes.c_void_p(6)  # COLOR_WINDOW + 1
    wc.lpszClassName = class_name
    user32.RegisterClassW(ctypes.byref(wc))  # fails harmlessly if already registered

    hwnd = user32.CreateWindowExW(
        ex_style,
        class_name,
        title,
        style,
        x,
        y,
        width,
        height,
        None,
        None,
        hinstance,
        None,
    )
    if not hwnd:
        return None
    state["hwnd"] = hwnd

    user32.CreateWindowExW(
        0,
        "STATIC",
        "Vault recovery passphrase:",
        _WS_CHILD | _WS_VISIBLE,
        16,
        16,
        340,
        20,
        hwnd,
        None,
        hinstance,
        None,
    )
    edit = user32.CreateWindowExW(
        0,
        "EDIT",
        "",
        _WS_CHILD | _WS_VISIBLE | _WS_TABSTOP | _WS_BORDER | _ES_LEFT | _ES_PASSWORD | _ES_AUTOHSCROLL,
        16,
        44,
        340,
        26,
        hwnd,
        _IDC_EDIT,
        hinstance,
        None,
    )
    state["edit"] = edit
    if window is not None:
        # Published before the cancel flag is read; the waiting side sets the flag before it reads
        # the handle, so either this sees the flag or that side posts WM_CLOSE (plan R22).
        window["hwnd"] = hwnd
        if window.get("cancelled"):
            user32.DestroyWindow(hwnd)
            return None
    user32.CreateWindowExW(
        0,
        "BUTTON",
        "OK",
        _WS_CHILD | _WS_VISIBLE | _WS_TABSTOP | _BS_DEFPUSHBUTTON,
        180,
        88,
        80,
        28,
        hwnd,
        _IDC_OK,
        hinstance,
        None,
    )
    user32.CreateWindowExW(
        0,
        "BUTTON",
        "Cancel",
        _WS_CHILD | _WS_VISIBLE | _WS_TABSTOP | _BS_PUSHBUTTON,
        276,
        88,
        80,
        28,
        hwnd,
        _IDC_CANCEL,
        hinstance,
        None,
    )

    user32.SetWindowPos(hwnd, None, x, y, width, height, _SWP_SHOWWINDOW)
    user32.ShowWindow(hwnd, _SW_SHOW)
    user32.UpdateWindow(hwnd)
    user32.SetForegroundWindow(hwnd)
    user32.SetFocus(edit)

    msg = wintypes.MSG()
    while user32.GetMessageW(ctypes.byref(msg), None, 0, 0) != 0:
        # This window is not a dialog class, so Enter and Esc reach no default button on
        # their own: turn them into the button's command here. A focused button keeps Enter.
        command = _dialog_key_command(msg.message, msg.wParam)
        if command == _IDC_OK and msg.hWnd != edit:
            command = None
        if command is not None:
            user32.SendMessageW(hwnd, _WM_COMMAND, command, 0)
        elif not user32.IsDialogMessageW(hwnd, ctypes.byref(msg)):
            user32.TranslateMessage(ctypes.byref(msg))
            user32.DispatchMessageW(ctypes.byref(msg))
        if state["finished"]:
            break

    return state["result"]


class VaultTrayApp(MacTray):
    def __init__(self, vault_path: str | None = None) -> None:
        self.pystray, self.Image, self.ImageDraw = _require_tray_deps()
        self._vault_file = Path(vault_path or default_vault_path())
        self.agent = build_agent(self._vault_file)  # raises for a malformed configuration
        self._serve_thread: threading.Thread | None = None
        self._icon: Any = None
        self._stop = threading.Event()
        self._another_agent = False
        self.relaunch_args: list[str] = []  # main sets them: a restart on another copy passes them on
        self._root = agent_update.installed_root()  # None: not installed, so no offer and no switch
        self._watcher: Any = None
        self._switching = threading.Lock()  # one install or go-back at a time from this tray
        self._worker: threading.Thread | None = None
        self._autostart_thread: threading.Thread | None = None
        self._mac_setup()  # off Windows the R2 machinery of MacTray (vault_tray_mac)

    def _vault_there(self) -> bool:  # 2.5.0: a new person has none, and could only guess at a passphrase
        return self._vault_file.is_file()

    def _unlocked(self, poll: bool = False) -> bool:
        if _mac():  # memory only on pystray's main thread (V3); a menu callable asks for the next poll
            return bool(self._shown("unlocked") if poll else self._state.get("unlocked"))
        return bool(self.agent.status().get("unlocked"))

    def _title(self) -> str:
        state = "unlocked (red)" if self._unlocked() else "locked (grey)"
        return f"Portable Vault — {state}"

    def _refresh_icon(self) -> None:
        if self._icon is None:
            return
        self._icon.icon = _make_icon(self._unlocked(), self.Image, self.ImageDraw)
        self._icon.title = self._title()
        if _mac():
            self._icon.update_menu()

    def _start_broker(self) -> None:
        def run() -> None:
            try:
                self.agent.serve_forever()
            except AgentAlreadyRunning as exc:
                # run() decides whether this is worth a dialog: a healthy agent needs none.
                log_tray(f"lock held by another agent: {exc}")
                self._another_agent = True
                self._stop.set()
            except Exception as exc:  # noqa: BLE001
                # Shut down and stop before anything is logged or shown (plan R21): a dialog must
                # never stand in front of an agent that still serves, or of a tray that stays up.
                self._give_up_start()
                self._stop.set()
                if self._icon is not None:
                    self._ui(lambda icon=self._icon: stop_icon(icon))
                if isinstance(exc, CredentialError):
                    log_tray(f"agent stopped: {exc}")
                    _show_error(str(exc))
                else:
                    log_tray(f"agent stopped unexpectedly: {exc!r}")
                    _show_error(f"Vault Agent stopped unexpectedly: {exc}")

        self._serve_thread = threading.Thread(target=run, name="vault-agent", daemon=True)
        self._serve_thread.start()
        # The agent may wait for a busy lock before it starts, so the window covers that wait.
        window = VaultAgent.LOCK_WAIT_SECONDS + 5
        deadline = time.time() + window
        while time.time() < deadline:
            if self._stop.is_set():
                self._give_up_start()
                raise CredentialError("Vault Agent failed to start.")
            try:
                import os

                from vault_agent_runtime import read_state

                state = read_state()
                if state and int(state.get("pid") or 0) == os.getpid():
                    return
            except Exception:
                pass
            time.sleep(0.1)
        self._give_up_start()
        raise CredentialError(
            f"Vault Agent did not start within {window:.0f} seconds: its state file was not written."
        )

    def _icon_ready(self, icon: Any) -> None:
        """pystray's setup, once the icon's loop runs: shown, or stopped at once when the agent stopped
        between the check in run and the icon's existence (plan R21)."""
        # through _ui, as every other icon call: pystray runs setup on a thread of its own (review 2.4.0, 3)
        self._ui(lambda: setattr(icon, "visible", True))
        if self._stop.is_set():
            self._ui(lambda: stop_icon(icon))

    def _give_up_start(self) -> None:
        """A start the tray gives up on may already have its listener: it is shut down before the
        failure is reported (plan R20, amendments)."""
        try:
            self.agent.shutdown()
        except Exception:  # noqa: BLE001
            pass

    @offloaded("unlock", "_unlock_work")  # every menu callback off Windows: its work on vault-<name> (R2)
    def _do_unlock(self, _icon: Any = None, _item: Any = None) -> None:
        if self.agent._store is not None:  # store mode: no unlock window (round-9 plan, M2)
            self._refresh_icon()
            return
        if self._unlocked():
            _show_info("Vault is already unlocked.")
            self._refresh_icon()
            return
        def stopping() -> bool:
            return self._stop.is_set() or self.agent._fenced()

        if stopping():
            # A stopping agent takes no passphrase: no window asks for one (plan R21, rule 6).
            return
        passphrase = _prompt_passphrase(cancelled=stopping)
        if passphrase is None or stopping():  # looked at again before the value is handed over (R22)
            return
        try:
            self.agent.unlock(passphrase)
        except CredentialError as exc:
            _show_error(str(exc))
            return
        self._refresh_icon()

    @offloaded("lock", "_lock_work")
    def _do_lock(self, _icon: Any = None, _item: Any = None) -> None:
        self.agent.lock()
        self._refresh_icon()

    @offloaded("status", "_status_work")
    def _do_status(self, _icon: Any = None, _item: Any = None) -> None:
        """State, pid, vault path and the running version (vault_tray_message.status_text); one box at a time."""
        _show_info(status_text(self.agent.status(), self._root))

    @offloaded("quit", "_quit_work")
    def _do_quit(self, icon: Any, _item: Any = None) -> None:
        # shutdown directly: it takes the passphrase away itself, and lock() would take _lock before
        # the fence (plan R20, amendments).
        try:
            self.agent.shutdown()
        except Exception:
            pass
        self._stop.set()
        icon.stop()

    def _after_start(self) -> None:
        """Once this tray's agent has written its state file (stage 4, finding 8): the tray state file, the
        prune and the retry of an autostart a revert could not rewrite (vault_tray_autostart)."""
        if self._root is None:
            return
        self._autostart_thread = vault_tray_autostart.after_start(self._root, log=log_tray, notify=self._notify)

    def _notify(self, message: str) -> None:
        """A tray balloon, never a blocking dialog: the update watcher runs on its own thread."""
        if _mac():
            return self._mac_note(message)
        log_tray(message)
        try:
            if self._icon is not None:
                self._icon.notify(message, "Portable Vault")
        except Exception:  # noqa: BLE001 - a balloon the platform cannot show is only logged
            pass

    def _restart_on_switch(self, version: str) -> bool:
        """After start.py made `version` current (stage 4, 2 step 9): vault mode restarts only once the
        owner agrees, because the typed unlock goes; then the agent is fenced when idle (waited for up
        to FENCE_SECONDS), stops, and its waiting accept is woken, so this process holds no lock or pipe
        instance; then agent_update.hand_over starts start.py tray from the root and this tray stays
        until the new agent's state file appears, or ends the new tray and goes back at 2 minutes (a window says so); then the
        icon stops, which lets the main thread end (run waits for this thread). A failure is shown
        last, after the icon is gone (plan R21)."""
        later = f"Credential skill {version} is installed; it runs from the next start of the Vault tray."
        if self.agent._store is None and _win_message(
                f"Credential skill {version} is installed. Restart the Vault Agent on it now? The vault locks "
                "and asks for the unlock again.", flags=_MB_YESNO | _MB_ICONQUESTION) != _IDYES:
            self._notify(later)
            return False
        deadline = time.monotonic() + FENCE_SECONDS
        while not agent_update.fence_if_idle(self.agent):
            if self._stop.is_set() or time.monotonic() >= deadline:
                self._notify(f"{later} The Vault Agent stayed busy, so it was not restarted now.")
                return False
            time.sleep(1.0)
        failure, started = None, True
        try:
            try:
                self.agent.shutdown()
                self.agent._wake_accept(ipc_address())
            except Exception as exc:  # noqa: BLE001 - the agent is fenced either way; the new tray starts
                log_tray(f"stopping for credential skill {version}: {type(exc).__name__}")
            try:
                started = agent_update.hand_over(self._root, self.relaunch_args, log=log_tray, notify=self._notify)
            except Exception as exc:  # noqa: BLE001
                failure = exc
        finally:
            self._stop.set()
            if self._icon is not None:
                self._ui(lambda icon=self._icon: stop_icon(icon))
        if failure is not None:
            log_tray(f"restart on credential skill {version} failed: {failure}")
            _show_error(f"The Vault Agent stopped to load credential skill {version}, but the new one did "
                        f"not start ({failure}). Start the Portable Vault tray again.")
            return False
        if not started:  # 2.3.0: a go-back is said in a window, not only in a balloon that is easily missed
            _show_error(f"Credential skill {version} did not start within {agent_update.RETURN_SECONDS / 60:.0f} "
                        "minutes, so the Vault did not switch to it. tray.log says what happened and, if anything "
                        "is left to do, what. The update is offered again tomorrow.")
            return False
        return True

    def _ask_update(self, offer: Any) -> bool:
        """2.3.0: start.py install --ask-now, whose own window asks Install now or Later (review 3, H1: the
        installer shows it, so no caller can stand in for the owner). Later asks again in a day. False when
        nothing was asked now (an install or a go-back is already running, or the tray is stopping)."""
        if self._stop.is_set() or self._switching.locked():
            return False
        if _mac():
            self._offload("install", lambda: self._install_work(ask_now=True))
            return True
        self._start_switch("install", ask_now=True)
        return True

    def _switch(self, entry: str, ask_now: bool = False) -> None:
        """Install update… (entry install) or Go back to X… (entry rollback), on a worker thread:
        start.py asks for the typed version and switches; this tray then restarts on that copy. Off Windows a
        switch already running is waited for (the menu disables both items meanwhile); CONF04 is said (N4)."""
        if not self._switching.acquire(blocking=_mac()):
            self._notify("An install or a go-back is already running.")
            return
        try:
            if self._stop.is_set():
                return
            if entry == "install":
                offer = self._watcher.offer if self._watcher is not None else None
                if offer is None:
                    self._notify("No credential skill update is offered.")
                    return
                version, (ok, why) = offer.version, agent_update.install(self._root, offer, ask_now=ask_now)
                if not ok and ask_now and self._watcher is not None:
                    import install_confirm

                    self._watcher.later(offer)  # Later, or a failure: asked again tomorrow, not every minute
                    if why == install_confirm.LATER:
                        self._notify(f"Credential skill {version} waits; you are asked again tomorrow.")
                        return
                    if why.startswith(install_confirm.NOT_SHOWN_START):
                        log_tray(f"warning: the update window could not be shown: {why}")
                        self._notify("The update window could not be shown; see tray.log")
                        return
            else:
                version, (ok, why) = agent_update.previous_version(self._root), agent_update.go_back(self._root)
            if not ok:
                log_tray(f"start.py {entry} changed nothing: {why}")
                self._notify(f"Nothing was changed: {why}")
                return
            if not self._restart_on_switch(version or "the previous copy") and entry == "install" \
                    and self._watcher is not None and self._watcher.offer is not None:
                self._watcher.later(self._watcher.offer)  # a copy that went back is not offered again at once (M5)
        finally:
            self._switching.release()

    def _start_switch(self, entry: str, ask_now: bool = False) -> None:
        self._worker = threading.Thread(target=self._switch, args=(entry, ask_now), name=f"vault-{entry}",
                                        daemon=True)
        self._worker.start()

    @offloaded("install", "_install_work")
    def _do_install(self, _icon: Any = None, _item: Any = None) -> None:
        self._start_switch("install")

    @offloaded("rollback", "_rollback_work")
    def _do_go_back(self, _icon: Any = None, _item: Any = None) -> None:
        self._start_switch("rollback")

    @offloaded("page")
    def _do_open_page(self, _icon: Any = None, _item: Any = None) -> None:
        """The installed start.py page, which opens the browser at a new one-time address; never raises."""
        try:
            if self._root is not None: agent_update.launch_page(self._root)  # noqa: E701
        except Exception as exc:  # noqa: BLE001 - shown, never raised into the menu loop
            _show_error(f"The admin page could not start ({type(exc).__name__}).")

    def _page_item(self) -> Any:  # shown only from an installed copy
        return self.pystray.MenuItem("Open the admin page…", self._do_open_page, visible=lambda _i: self._root is not None)

    @offloaded("check")
    def _do_check(self, _icon: Any = None, _item: Any = None) -> None:
        if self._watcher is not None:
            self._watcher.check_now()

    def _watch_updates(self) -> Any:
        """The watcher fetches and offers from the installed root's mirror only; none without one."""
        if self._root is None:
            log_tray("no installed copy: this tray neither offers nor installs updates")
            return None
        self._watcher = agent_update.UpdateWatcher(root=self._root, notify=self._notify, log=log_tray,
                                                   stop=self._stop, ask=self._ask_update)
        return self._watcher.start()

    def _update_items(self) -> tuple[Any, ...]:
        """Install update…, Go back to X… and Check for updates, shown only from an installed copy."""
        item, idle = self.pystray.MenuItem, (lambda _item: not self._switching.locked())
        offered = lambda: self._watcher is not None and self._watcher.offer is not None  # noqa: E731
        previous = lambda: agent_update.previous_version(self._root)  # noqa: E731 - the disk: Windows only
        if _mac():  # memory only on the main thread: _state, kept live by vault-state (V3)
            offered, previous = (lambda: self._shown("offer")), (lambda: self._shown("previous"))
        return (
            item("Install update…", self._do_install, enabled=idle, visible=lambda _item: offered()),
            item(lambda _item: f"Go back to {previous()}…", self._do_go_back,
                 enabled=idle, visible=lambda _item: previous() is not None),
            item("Check for updates", self._do_check, visible=lambda _item: self._watcher is not None),
        )

    def _menu(self) -> Any:
        return self.pystray.Menu(
            self.pystray.MenuItem(
                "Unlock…",
                self._do_unlock,
                enabled=lambda _item: not self._unlocked(poll=True),
            ),
            self.pystray.MenuItem(
                "Lock",
                self._do_lock,
                enabled=lambda _item: self._unlocked(poll=True),
            ),
            self.pystray.MenuItem("Status…", self._do_status),
            self._page_item(),
            self.pystray.Menu.SEPARATOR,
            *self._update_items(),
            self.pystray.Menu.SEPARATOR,
            self.pystray.MenuItem("Quit", self._do_quit),
        )

    def run(self, *, prompt_on_start: bool = True) -> int:
        log_tray("tray starting")
        try:
            # A runtime folder that cannot be proved private is a failed start like any other.
            prepare_runtime_dir()
            self._start_broker()
        except (CredentialError, NotPrivate) as exc:
            if self._another_agent and broker_available():
                # A healthy agent already serves this login, so there is nothing to start or report.
                log_tray("a healthy agent is already running; this start ends quietly")
                return 0
            log_tray(f"start failed: {exc}")
            _show_error(
                f"{exc}\n\n"
                "If another Vault Agent is still running, quit it from the tray "
                "(or close the old PowerShell serve window), then start again."
            )
            return 2
        self._after_start()  # the agent's state file exists: the tray state is written and old copies pruned

        if prompt_on_start and self.agent._store is None and self._vault_there() and not self._unlocked():
            if _ask_unlock_now():
                self._do_unlock()

        if self._stop.is_set():
            # The agent stopped before the icon existed (plan R21): its loop is never entered.
            self._give_up_start()
            return 2
        if _mac():
            self._start_state()  # its first poll comes before the menu and the icon (W6 d)
        self._icon = self.pystray.Icon(
            "PortableAIBrainVault",
            _make_icon(self._unlocked(), self.Image, self.ImageDraw),
            self._title(),
            self._menu(),
        )
        watcher = self._watch_updates()
        self._icon.run(setup=self._icon_ready)
        # The switch worker may be the thread that stopped the icon, still showing a failed restart:
        # the process ends only after it. The watcher's loop ends on _stop; both waits are bounded.
        self._stop.set()
        if watcher is not None:
            watcher.join(timeout=5)
        if self._worker is not None:
            self._worker.join(timeout=WORKER_JOIN_SECONDS)
        try:
            if not self.agent._stopping:  # a restart on another copy has already shut it down
                self.agent.shutdown()  # directly, as in _do_quit
        except Exception:
            pass
        return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--vault", help="Override the portable vault path")
    parser.add_argument(
        "--no-prompt",
        action="store_true",
        help="Start locked without asking to unlock",
    )
    parser.add_argument(
        "--self-check",
        action="store_true",
        help="Check that this code and the store configuration load, then exit; reads no credential",
    )
    return parser


def self_check(vault: str | None) -> int:
    """What a new copy must pass before it is made current (start.py --self-check runs it): the
    modules import, also those the store imports only when used, the tray's dependencies load, and
    the agent is built as a start builds it, from the same arguments. Building reads the store's
    configuration and constructs objects in memory; no keychain, repository, lock, pipe or
    credential is opened."""
    import importlib

    for module in ("migration_lock", "secret_store.replace_ops", "secret_store.team", "secret_store.typed_write"):
        importlib.import_module(module)
    _require_tray_deps()
    build_agent(vault or default_vault_path())
    return 0


def main(argv: list[str] | None = None) -> int:
    """The tray; start.py tray calls it (argv: the arguments after the entry name)."""
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.self_check:
        return self_check(args.vault)
    if _mac():  # SIGTERM blocked before any thread starts (every later thread inherits it), taken by sigwait (M4)
        signal.pthread_sigmask(signal.SIG_BLOCK, {signal.SIGTERM})
    try:
        app = VaultTrayApp(args.vault)
    except SecretStoreError as exc:  # a malformed configuration: the tray does not start
        log_tray(f"start refused: {exc}")
        _show_error(f"The Vault Agent cannot start: the secrets-store configuration is not usable: {exc}")
        return 2
    if _mac():
        watch_sigterm(app)
    # Passed to start.py tray on a restart: only the options parsed here, never the raw command line.
    app.relaunch_args = (["--vault", args.vault] if args.vault else []) + (["--no-prompt"] if args.no_prompt else [])
    return app.run(prompt_on_start=not args.no_prompt)


if __name__ == "__main__":
    raise SystemExit(main())
