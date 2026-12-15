"""The brain-vault launcher of the installed copy (plan credential-one-command-join-stage1-plan.md 1 and 3):
<root>\\brain-vault.cmd runs the current version's Python, by absolute path, on <root>\\start.py cli brain_vault.py,
so one short command works in any terminal once the root is on PATH. Written at the end of every switch
(install/switch.py) and by brain-vault check --fix when stale. Standard library only.

On macOS (stage 3, card C9, Q8, V7) the launcher is <root>/brain-vault, a POSIX sh script, mode 0700, that execs the
copy's Python with -I -S -B under an explicit environment (env -i): HOME, TMPDIR, LANG, LC_ALL, LC_CTYPE, TERM,
SSH_AUTH_SOCK and PATH = the tool path baked in at write time (<root>/runtime/tool-path), so the terminal's
TCL_LIBRARY, DYLD_*, PYTHON* and a PATH with another git first never reach the copy. The platform is read at call
time, never at import."""

from __future__ import annotations

import os
import re
from pathlib import Path

NAME = "brain-vault.cmd"  # the Windows launcher; file_name() gives this system's
POSIX_NAME = "brain-vault"
INCOMPLETE = "The installed Vault copy is incomplete; run start.py status from the checkout."
ENCODING = "oem" if os.name == "nt" else "utf-8"  # cmd reads a batch file in the console code page
_SH_PLAIN = re.compile(r"[A-Za-z0-9_.:=/@%+,-]+")


def file_name() -> str:
    """brain-vault.cmd on Windows, brain-vault elsewhere (read now)."""
    return NAME if os.name == "nt" else POSIX_NAME


def _encoding() -> str:
    return "oem" if os.name == "nt" else "utf-8"


def _python(root: Path) -> Path:
    from install import layout, switch

    return layout.interpreter(switch.python_of(root, switch.current_name(root, required=True)))


def _batch(path: Path) -> str:
    return str(path).replace("%", "%%")


def _sh(word: object) -> str:
    """One word for sh, in single quotes, a single quote inside written as '\\''."""
    return "'" + str(word).replace("'", "'\\''") + "'"


def _posix_text(root: Path) -> str:
    from install import layout

    python, start = _python(root), root / "start.py"
    flags = " ".join(layout.python_flags())
    lines = ["#!/bin/sh",
             "# brain-vault: written by the installed Vault copy (install/launcher.py); rewritten at every switch.",
             f"python={_sh(python)}",
             f"start={_sh(start)}",
             f"toolpath={_sh(layout.tool_path(root))}",
             'if [ ! -x "$python" ] || [ ! -f "$start" ]; then',
             f"  echo {_sh(INCOMPLETE)} 1>&2",
             "  exit 2",
             "fi",
             'exec /usr/bin/env -i HOME="$HOME" TMPDIR="${TMPDIR:-/tmp}" LANG="${LANG:-en_US.UTF-8}" '
             'LC_ALL="${LC_ALL:-}" LC_CTYPE="${LC_CTYPE:-}" TERM="${TERM:-xterm}" SSH_AUTH_SOCK="${SSH_AUTH_SOCK:-}" '
             'PATH="$toolpath" \\',
             f'  "$python" {flags} "$start" cli brain_vault.py "$@"',
             ""]
    return "\n".join(lines)


def text(root: str | os.PathLike) -> str:
    """The launcher's contents for the current version: absolute interpreter and start.py, never a bare python."""
    root = Path(root)
    if os.name != "nt":
        return _posix_text(root)
    python, start = _python(root), root / "start.py"
    lines = ["@echo off",
             "rem brain-vault: written by the installed Vault copy (install/launcher.py); rewritten at every switch.",
             f'if not exist "{_batch(python)}" goto incomplete',
             f'if not exist "{_batch(start)}" goto incomplete',
             f'"{_batch(python)}" -I -B "{_batch(start)}" cli brain_vault.py %*',
             "exit /b %ERRORLEVEL%",
             ":incomplete",
             f"echo {INCOMPLETE} 1>&2",
             "exit /b 2",
             ""]
    return "\r\n".join(lines)


def write(root: str | os.PathLike) -> Path:
    """Write the launcher atomically (mode 0700 off Windows); its path. SwitchError when current.json or the manifest
    names no Python. A failure is LCH01: stale() then names it as '<root>/brain-vault cannot be written: <reason>'."""
    root = Path(root)
    name = file_name()
    path, data = root / name, text(root).encode(_encoding())
    partial = path.with_name(name + ".partial")
    partial.write_bytes(data)
    if os.name != "nt":
        os.chmod(partial, 0o700)
    os.replace(partial, path)
    return path


def stale(root: str | os.PathLike) -> str | None:
    """One sentence when the launcher is missing or names another interpreter or start.py than the current copy;
    None when it is current."""
    from install import switch

    root = Path(root)
    path = root / file_name()
    try:
        wanted = text(root).encode(_encoding())
    except (switch.SwitchError, OSError, UnicodeError) as exc:
        return f"{path} cannot be written: {exc}"
    try:
        held = path.read_bytes()
    except FileNotFoundError:
        return f"{path} does not exist."
    except OSError as exc:
        return f"{path} cannot be read: {exc.strerror}"
    return None if held == wanted else f"{path} names another interpreter or start.py than the current copy."


def command(root: str | os.PathLike, words: list[str]) -> str:
    """The line a person types: brain-vault <words>. On Windows a word with a space or a quote in double quotes;
    elsewhere a word with anything but plain characters in single quotes for sh."""
    if os.name != "nt":
        return " ".join(["brain-vault", *(word if word and _SH_PLAIN.fullmatch(word) else _sh(word)
                                          for word in (str(word) for word in words))])
    quoted = [word if word and not re.search(r'[\s"&|<>^%]', word) else '"' + word.replace('"', '""') + '"'
              for word in (str(word) for word in words)]
    return " ".join(["brain-vault", *quoted])
