"""The packages the installer itself needs, for a computer that has none (2.5.0).

first.py runs on the person's own Python, and from the install lock on it imports the store, which needs cryptography
and keyring. A fresh Python has neither, and nobody should have to build an environment by hand for one run: a second
Python that reads the keys is also what the macOS Keychain asks about again and again.

ensure(say) returns at once when they are there. Else it puts the skill's own pinned set into a new folder only this
person can open, adds the folder to this process's import path, and removes it when the process ends. The installed
copy never uses it: it has a Python and packages of its own (pyfetch or pycopy, and deps). Called by first.py once the
checkout is proved, its pin files included, and every file is checked against the hash of the committed lock of this
computer; without a lock nothing is fetched. Standard library only."""
from __future__ import annotations

import atexit
import importlib
import importlib.util
import os
import platform
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path
from typing import Any, Callable

NEEDED = ("cryptography", "keyring")
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # as deps.NO_WINDOW
TIMEOUT = 600


class Refused(Exception):
    """The packages could not be fetched; the message names the repair."""


def missing() -> list[str]:
    return [name for name in NEEDED if importlib.util.find_spec(name) is None]


def pins(skill: Path) -> Path:
    """The committed lock of this computer: names, versions and hashes. Refused when there is none for its chip."""
    lock = skill / ("requirements.lock" if os.name == "nt" else f"requirements-darwin-{platform.machine()}.lock")
    if not lock.is_file():
        raise Refused(f"the skill has no {lock.name}, so the packages the installer needs cannot be checked. Repair: ask "
                      "whoever publishes the skill for a version with the lock of this chip")
    return lock


def _pip(argv: list[str]) -> Any:
    """pip once: on a Mac through layout.spawn, whose environment is the safe base and the proxies (as deps._pip)."""
    if sys.platform == "darwin":
        from install import deps, layout

        proxies = {name: os.environ[name] for name in deps.PROXY_VARIABLES if os.environ.get(name)}
        return layout.spawn(argv, tools=False, env_add=proxies, capture_output=True, stdin=subprocess.DEVNULL,
                            timeout=TIMEOUT)
    return subprocess.run(argv, capture_output=True, stdin=subprocess.DEVNULL, timeout=TIMEOUT, creationflags=NO_WINDOW)


def ensure(say: Callable[[str], None], *, skill: Path | None = None, run: Callable[[list[str]], Any] = _pip) -> Path | None:
    """The folder the packages were put in, or None when nothing was missing."""
    if not missing():
        return None
    source = pins(skill or Path(__file__).resolve().parents[2])
    folder = Path(tempfile.mkdtemp(prefix="vault-install-"))
    atexit.register(shutil.rmtree, folder, ignore_errors=True)
    say("Fetching the packages the installer needs (used for this install only) ...")
    argv = [sys.executable, "-m", "pip", "install", "--isolated", "--quiet", "--disable-pip-version-check", "--no-input",
            "--no-deps", "--no-compile", "--only-binary=:all:", "--require-hashes",
            "--target", str(folder), "-r", str(source)]
    try:
        done = run(argv)
        why = done.stderr.decode("utf-8", "replace").strip()[-400:] if done.returncode else ""
    except (OSError, subprocess.SubprocessError) as error:
        why = f"{type(error).__name__}: {error}"
    if why:
        raise Refused(f"the packages of {source.name} could not be fetched: {why}. Repair: check the internet "
                      "connection, then run first.py again")
    sys.path.append(str(folder))  # last: nothing in it stands in for the standard library or the checkout
    importlib.invalidate_caches()
    if missing():
        raise Refused(f"{', '.join(missing())} still cannot be imported by {sys.executable}. Repair: run first.py with "
                      "Python 3.13 (on a Mac: brew install python@3.13)")
    return folder
