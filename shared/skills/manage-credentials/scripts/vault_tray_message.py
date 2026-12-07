"""The tray's message boxes, each on a short thread of its own, and the text of Status….

Why a thread of its own: pystray runs a menu callback on its own thread, inside the window
procedure of its hidden tray window, right after it made that hidden window the foreground window
and ran TrackPopupMenuEx. A MessageBoxW opened on that thread – owned or not, MB_SETFOREGROUND or
not, inside the callback or posted for later – is never the active window: it paints, but a click on
OK or on the X does nothing (RUN-20261207-130515: the box only closes to a WM_CLOSE sent to it). On
a thread of its own the box is the foreground window and closes with OK, with the X and with Esc.

An information or error box returns at once, so the tray's menu is never held by a box; one
information box is open at a time (a second Status… while one is open shows nothing new). A
question waits for the answer. Nothing here reads, passes or logs a credential: the text is the
caller's, and the version comes from the installed root's current.json or the skill's SKILL.md."""
from __future__ import annotations

import ctypes
import threading
from pathlib import Path
from typing import Any, Callable

import agent_update

user32 = ctypes.windll.user32

# Win32 MessageBox constants
_MB_OK = 0x00000000
_MB_YESNO = 0x00000004
_MB_ICONERROR = 0x00000010
_MB_ICONQUESTION = 0x00000020
_MB_ICONINFORMATION = 0x00000040
_MB_SETFOREGROUND = 0x00010000
_MB_TOPMOST = 0x00040000
_IDYES = 6

TITLE = "Portable Vault"
Box = Callable[[str, str, int], int]  # (text, title, flags) -> the button pressed

_open = threading.Lock()
_info_box: threading.Thread | None = None  # the one information box open now


def _message_box(text: str, title: str, flags: int) -> int:
    """The one Win32 call: no owner (an owner near the tray never moved the box: it is centred on the
    screen either way), on top, in the foreground."""
    return int(user32.MessageBoxW(None, str(text), title, flags | _MB_TOPMOST | _MB_SETFOREGROUND))


def _win_message(text: str, *, title: str = TITLE, flags: int, wait: bool = True, box: Box = _message_box,
                 daemon: bool = False) -> int | None:
    """Show a box on a thread of its own. With wait, the button pressed; without, None at once, and
    the box stays until it is closed (a non-daemon thread holds the process for an error shown before
    the exit; an information box goes with the tray)."""
    answer: dict[str, int] = {}

    def ui() -> None:
        answer["value"] = box(text, title, flags)

    thread = threading.Thread(target=ui, name="vault-message", daemon=daemon)
    thread.start()
    if not wait:
        return None
    thread.join()
    return answer.get("value")


def _show_info(message: str, *, box: Box = _message_box) -> bool:
    """One information box at a time, without waiting: False when one is open already."""
    global _info_box
    with _open:
        if _info_box is not None and _info_box.is_alive():
            return False
        answer: dict[str, int] = {}

        def ui() -> None:
            answer["value"] = box(message, TITLE, _MB_OK | _MB_ICONINFORMATION)

        _info_box = threading.Thread(target=ui, name="vault-message", daemon=True)
        _info_box.start()
    return True


def _show_error(message: str, *, box: Box = _message_box) -> None:
    """Shown without waiting; the box stays until it is closed, also past the tray's end."""
    _win_message(message, flags=_MB_OK | _MB_ICONERROR, wait=False, box=box)


def _ask_unlock_now() -> bool:
    return (
        _win_message(
            "Unlock the portable credential vault for this Windows login?",
            flags=_MB_YESNO | _MB_ICONQUESTION,
        )
        == _IDYES
    )


def running_version(root: Path | None, loaded: str | None = agent_update.LOADED) -> str:
    """What Status… names as the running copy. Installed: the root's own record, current.json's name
    as start.py status prints it (<version>-<commit>), and, when this tray still runs an older version
    (the skill's SKILL.md beside this file), that too. A checkout: the skill's version, said so."""
    if root is None:
        return f"Credential skill {loaded or '(no version)'}, from the checkout."
    from install import switch

    current = switch.current_name(root)
    if not current:
        return f"Credential skill {loaded or '(no version)'}: {Path(root) / switch.layout.CURRENT} names no current version."
    line = f"Credential skill {current}, installed at {root}."
    if loaded and current.split("-", 1)[0] != loaded:
        line += f"\nThis tray still runs {loaded}; {current.split('-', 1)[0]} runs from the next start of the tray."
    return line


def status_text(status: dict[str, Any], root: Path | None) -> str:
    """The Status… box: the agent's state, pid and vault path, then the running version."""
    state = "unlocked" if status.get("unlocked") else "locked"
    return (f"Vault Agent is {state}.\n"
            f"PID: {status.get('pid')}\n"
            f"Vault: {status.get('vault_path')}\n"
            f"{running_version(root)}")
