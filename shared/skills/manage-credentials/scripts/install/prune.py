"""Removing the copies no kept version needs (design credential-admin-stage-4.md 4 and 6, assigned to
packet 4B by the conductor).

The tray prunes (vault_tray, review round 1 finding 8), never start.py: once its agent has written its
state file, the tray reads tray-state.json in the root (tray_version: the version the tray before it
ran, written by that tray at its start), writes its own (write_tray_state), and calls prune(root,
keep=<that version>). A tray state file that is absent or malformed means the tray prunes nothing. It
keeps:

  - the current and the previous version (current.json), so a rollback always has its copy, and the
    version the old tray named (keep), which may still be running until that tray has ended;
  - an unfinished install (versions\\<name>.partial) younger than a day; one failed at its self-check
    is kept that long with its self-check.log, then removed;
  - a failing copy or Python folder a repair install moved aside (<name>.aside.<stamp>, switch.ASIDE;
    review round 3, T1) younger than fourteen days (switch.ASIDE_KEPT_DAYS), then removed; its age is
    read from the stamp in its name (the rename does not change a folder's mtime; review round 4, V6),
    and one whose stamp cannot be read is kept;
  - every Python folder a kept version names in its MANIFEST.json, and every Python folder at all
    when a kept version's manifest cannot be read (a folder is never removed on a guess);
  - everything, while switch.json exists (start.py completes or reverts it first) or while another
    process holds install.lock (an install may be making a new version or Python folder).

Every other folder in versions\\ and python\\ is removed. Links and junctions are not followed: the
removal unlinks them. Returns the removed folders, sorted by path. Nothing here reads a secret.
"""
from __future__ import annotations

import json
import os
import shutil
import stat
import sys
import time
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from install import layout, switch  # noqa: E402

PARTIAL = ".partial"
PARTIAL_KEPT_SECONDS = 24 * 3600
ASIDE = switch.ASIDE
ASIDE_KEPT_SECONDS = switch.ASIDE_KEPT_DAYS * 24 * 3600
JOURNAL = "switch.json"
LOCK = "install.lock"
MANIFEST = "MANIFEST.json"
TRAY_STATE = "tray-state.json"  # {"format": 1, "pid": <the tray's pid>, "version": <the version it runs>}
TRAY_STATE_FORMAT = 1


def _names(root: Path) -> tuple[str | None, str | None]:
    try:
        data = json.loads((root / layout.CURRENT).read_text("utf-8"))
    except (OSError, ValueError):
        return None, None
    if not isinstance(data, dict):
        return None, None
    return data.get("current"), data.get("previous")


def python_named(version: Path) -> str | None:
    """The Python folder a version's MANIFEST.json names; None when it cannot be read."""
    try:
        name = json.loads((version / MANIFEST).read_text("utf-8"))["python"]["name"]
    except (OSError, ValueError, KeyError, TypeError):
        return None
    return name if isinstance(name, str) and name and not any(c in name for c in "/\\:") else None


def _valid_name(name: object) -> str | None:
    return name if isinstance(name, str) and name and not any(c in name for c in "/\\:") and ".." not in name else None


def tray_version(root: str | os.PathLike) -> str | None:
    """The version named in root\\tray-state.json as it is now (the tray that ran before this one); None
    when the file is absent or malformed, which means: prune nothing."""
    try:
        data = json.loads((Path(root) / TRAY_STATE).read_text("utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or data.get("format") != TRAY_STATE_FORMAT:
        return None
    return _valid_name(data.get("version"))


def write_tray_state(root: str | os.PathLike, version: str, pid: int | None = None) -> Path:
    """Write root\\tray-state.json for this tray (replaced atomically); the file. Holds no secret."""
    path = Path(root) / TRAY_STATE
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps({"format": TRAY_STATE_FORMAT, "pid": os.getpid() if pid is None else pid,
                                     "version": version}, indent=2, sort_keys=True) + "\n", "utf-8", newline="\n")
    os.replace(temporary, path)
    return path


def _old(path: Path, now: float, seconds: float) -> bool:
    try:
        return now - path.stat().st_mtime > seconds
    except OSError:
        return False


def aside_stamp(name: str) -> float | None:
    """The time a folder was moved aside, from the fourteen digits after .aside. in its name (local time, as
    switch._aside_name writes them); None when the name holds no readable stamp."""
    _, found, stamp = name.rpartition(ASIDE)
    if not found or len(stamp) != 14 or not stamp.isdigit():
        return None
    try:
        return time.mktime(time.strptime(stamp, "%Y%m%d%H%M%S"))
    except (ValueError, OverflowError):
        return None


def _aside_old(path: Path, now: float) -> bool:
    """An aside folder older than ASIDE_KEPT_SECONDS by its stamp; one without a readable stamp is kept."""
    stamp = aside_stamp(path.name)
    return stamp is not None and now - stamp > ASIDE_KEPT_SECONDS


def _remove(path: Path) -> None:
    def writable(function, name, _error):
        os.chmod(name, stat.S_IWRITE)
        function(name)
    if path.is_symlink() or getattr(os.lstat(path), "st_file_attributes", 0) & 0x400:  # a link or junction
        os.rmdir(path) if path.is_dir() else os.unlink(path)
        return
    shutil.rmtree(path, onexc=writable)


def plan(root: str | os.PathLike, *, now: float | None = None, keep: str | None = None) -> list[Path]:
    """The folders prune would remove, sorted by path; [] when nothing may be removed now. keep names one
    more version to keep with its Python: the one the tray before this one ran."""
    root = Path(root)
    now = time.time() if now is None else now
    current, previous = _names(root)
    if not current or (root / JOURNAL).exists():
        return []
    versions, pythons = root / "versions", root / "python"
    kept_versions = [versions / name for name in (current, previous, _valid_name(keep)) if name]
    removed: list[Path] = []
    for folder in sorted(versions.iterdir()) if versions.is_dir() else []:
        if folder in kept_versions:
            continue
        if folder.name.endswith(PARTIAL) and not _old(folder, now, PARTIAL_KEPT_SECONDS):
            kept_versions.append(folder)
            continue
        if ASIDE in folder.name and not _aside_old(folder, now):
            continue  # a failing copy moved aside: kept for the stated time, its Python not counted
        removed.append(folder)
    named = {python_named(folder) for folder in kept_versions if folder.is_dir()}
    if None in named:
        return sorted(removed)  # a kept version's Python is unknown: every Python folder stays
    for folder in sorted(pythons.iterdir()) if pythons.is_dir() else []:
        if folder.name in named:
            continue
        if folder.name.endswith(PARTIAL) and not _old(folder, now, PARTIAL_KEPT_SECONDS):
            continue
        if ASIDE in folder.name and not _aside_old(folder, now):
            continue
        removed.append(folder)
    return sorted(removed)


def prune(root: str | os.PathLike, *, now: float | None = None, locked: bool = False,
          keep: str | None = None) -> list[Path]:
    """Remove what plan names, under install.lock (taken here unless locked; nothing is removed while
    another process holds it); the removed folders. keep as in plan."""
    root = Path(root)
    if locked:
        return _prune(root, now, keep)
    from secret_store.errors import SecretStoreError
    from secret_store.repo import repo_lock

    try:
        with repo_lock(root / LOCK, timeout=0.2):
            return _prune(root, now, keep)
    except SecretStoreError:
        return []  # an install or a rollback is running: the next tray prunes


def _prune(root: Path, now: float | None, keep: str | None) -> list[Path]:
    removed = []
    for folder in plan(root, now=now, keep=keep):
        _remove(folder)
        removed.append(folder)
    return removed
