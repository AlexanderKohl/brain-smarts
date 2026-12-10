"""The brain-vault launcher of the installed copy (plan credential-one-command-join-stage1-plan.md 1 and 3):
<root>\\brain-vault.cmd runs the current version's Python, by absolute path, on <root>\\start.py cli brain_vault.py,
so one short command works in any terminal once the root is on PATH. Written at the end of every switch
(install/switch.py) and by brain-vault check --fix when stale. Standard library only."""

from __future__ import annotations

import os
import re
from pathlib import Path

NAME = "brain-vault.cmd"
INCOMPLETE = "The installed Vault copy is incomplete; run start.py status from the checkout."
ENCODING = "oem" if os.name == "nt" else "utf-8"  # cmd reads a batch file in the console code page


def _python(root: Path) -> Path:
    from install import switch

    return switch.python_of(root, switch.current_name(root, required=True)) / "python.exe"


def _batch(path: Path) -> str:
    return str(path).replace("%", "%%")


def text(root: str | os.PathLike) -> str:
    """The launcher's contents for the current version: absolute interpreter and start.py, never a bare python."""
    root = Path(root)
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
    """Write <root>\\brain-vault.cmd atomically; its path. SwitchError when current.json or the manifest names no Python."""
    root = Path(root)
    path, data = root / NAME, text(root).encode(ENCODING)
    partial = path.with_name(NAME + ".partial")
    partial.write_bytes(data)
    os.replace(partial, path)
    return path


def stale(root: str | os.PathLike) -> str | None:
    """One sentence when the launcher is missing or names another interpreter or start.py than the current copy;
    None when it is current."""
    from install import switch

    root = Path(root)
    path = root / NAME
    try:
        wanted = text(root).encode(ENCODING)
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
    """The line a person types: brain-vault <words>, a word with a space or a quote in double quotes."""
    quoted = [word if word and not re.search(r'[\s"&|<>^%]', word) else '"' + word.replace('"', '""') + '"'
              for word in (str(word) for word in words)]
    return " ".join(["brain-vault", *quoted])
