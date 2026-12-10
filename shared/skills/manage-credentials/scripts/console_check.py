"""Whether a person can type at this process: one test shared by every command that asks a question in the
console (plan credential-one-command-join-stage1-plan.md 3; moved from vault_credentials.py). Standard library only."""

from __future__ import annotations

import os
import sys
from typing import Any

NOT_A_CONSOLE = ("This command asks a question in the console; run it in a terminal you type in, "
                 "not through a tool.")


def console_stdin(stream: Any = None) -> bool:
    """Whether stream (standard input when None) is a console, not a pipe, a file or the null device."""
    stdin = sys.stdin if stream is None else stream
    try:
        if stdin is None or not stdin.isatty():
            return False
    except (AttributeError, OSError, ValueError):
        return False
    if os.name != "nt":
        return True
    # On Windows the null device also answers isatty() with yes; only a console has a console mode.
    import ctypes
    import msvcrt

    try:
        handle = msvcrt.get_osfhandle(stdin.fileno())
    except (AttributeError, OSError, ValueError):
        return False
    mode = ctypes.c_ulong()
    return bool(ctypes.windll.kernel32.GetConsoleMode(ctypes.c_void_p(handle), ctypes.byref(mode)))
