"""The login item on a Mac (stage 3, card C5): a LaunchAgent plist in ~/Library/LaunchAgents that starts
<root>/python/<v>/bin/python3.13 -I -S -B <root>/start.py tray at the next login, rewritten by every switch and
rollback (switch.AUTOSTART dispatches here off Windows), as the Windows Startup shortcut is. The Mac twin of
install_vault_agent_login.ps1.

  plist_path(home)   home/Library/LaunchAgents/com.portableaibrain.vaultagent.plist (setup_store.LOGIN_ITEM's label)
  tool_path(root)    the PATH the plist gives the tray: layout.tool_path(root), the one line of runtime/tool-path that
                     first.py and brain-vault check --fix record (H2, N10), else /usr/bin:/bin:/usr/sbin:/sbin
  text(root, name)   the plist for versions/<name>'s Python: EnvironmentVariables holds PATH and nothing else, and the
                     tray's log is the absolute ~/.cache/PortableAIBrain/vault-agent/tray.log resolved from HOME now
                     (launchd does not expand ~)
  write(root, name)  the log folder made (0700: launchd does not make it, and a job whose log folder is missing fails
                     silently, Q9), then the plist written atomically, mode 0600; never calls launchctl, so a switch
                     never starts a second tray (the plist loads at the next login). LA01 as a SwitchError
  bootout(uid)       launchctl bootout gui/<uid>/<label> through layout.spawn (R1); (code, stderr), never raises.
                     tray_steps.stop_tray calls it before the move, which also ends a job a 2.3.x plist loaded

The module imports on Windows (nothing here runs there). Standard library only; nothing here holds a secret.
"""
from __future__ import annotations

import os
import plistlib
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from install import layout  # noqa: E402

LABEL = "com.portableaibrain.vaultagent"  # setup_store.LOGIN_ITEM: the same string
LAUNCH_AGENTS = ("Library", "LaunchAgents")
TRAY_LOG = (".cache", "PortableAIBrain", "vault-agent", "tray.log")  # vault_agent_runtime.tray_log_path on a Mac
LAUNCHCTL = "/bin/launchctl"
BOOTOUT_SECONDS = 30


def _home() -> Path:
    """The home folder at call time: HOME when it is absolute, else the user database's."""
    home = os.environ.get("HOME")
    if home and os.path.isabs(home):
        return Path(home)
    import pwd

    return Path(pwd.getpwuid(os.getuid()).pw_dir)


def plist_path(home: Path | None = None) -> Path:
    return Path(home if home is not None else _home()).joinpath(*LAUNCH_AGENTS, f"{LABEL}.plist")


def log_path(home: Path | None = None) -> Path:
    return Path(home if home is not None else _home()).joinpath(*TRAY_LOG)


def tool_path(root: Path) -> str:
    return layout.tool_path(root)


def text(root: Path, name: str) -> bytes:
    """The plist for versions/<name>'s Python (switch.python_of), the PATH tool_path(root) and the absolute log."""
    from install import switch

    root = Path(root)
    log = str(log_path())
    data = {"Label": LABEL,
            "ProgramArguments": [str(layout.interpreter(switch.python_of(root, name))), *layout.python_flags(),
                                 str(root / switch.START), "tray"],
            "WorkingDirectory": str(root), "RunAtLoad": True, "KeepAlive": False, "ProcessType": "Interactive",
            "StandardOutPath": log, "StandardErrorPath": log, "EnvironmentVariables": {"PATH": tool_path(root)}}
    return plistlib.dumps(data, fmt=plistlib.FMT_XML, sort_keys=True)


def _private_folder(folder: Path) -> None:
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    os.chmod(folder, 0o700)


def write(root: Path, name: str) -> Path:
    """The log folder, then the plist, written atomically (a .tmp beside it, mode 0600, then os.replace); the plist.
    LA01 (a SwitchError, so the switch handles it as an autostart failure) when either cannot be written."""
    from install import switch

    target = plist_path()
    content = text(root, name)  # a version without its Python folder raises its own SwitchError first
    temporary = target.with_name(target.name + ".tmp")
    try:
        _private_folder(log_path().parent)
        _private_folder(target.parent)
        descriptor = os.open(temporary, os.O_WRONLY | os.O_CREAT | os.O_TRUNC, 0o600)
        with os.fdopen(descriptor, "wb") as handle:
            handle.write(content)
        os.chmod(temporary, 0o600)
        os.replace(temporary, target)
    except OSError as exc:
        try:
            temporary.unlink(missing_ok=True)
        except OSError:
            pass
        raise switch.SwitchError(f"{target}: it could not be written ({exc.strerror or exc})") from None
    return target


def bootout(uid: int | None = None) -> tuple[int, str]:
    """launchctl bootout gui/<uid>/<LABEL> (uid: os.getuid() at call time): the job a loaded plist started ends with
    SIGTERM. (exit code, stderr); never raises (no job loaded, or no launchctl, is not an error here)."""
    uid = os.getuid() if uid is None else uid
    try:
        done = layout.spawn([LAUNCHCTL, "bootout", f"gui/{uid}/{LABEL}"], tools=False, capture_output=True,
                            text=True, timeout=BOOTOUT_SECONDS)
    except Exception as exc:  # noqa: BLE001 - never raises: the caller's wait decides
        return -1, f"{type(exc).__name__}: {exc}"
    return done.returncode, (done.stderr or "").strip()
