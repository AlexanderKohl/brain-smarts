"""MANIFEST.json: the SHA-256 of every file of a folder (design credential-admin-stage-4.md 2 step 6, 3.4).

write(folder) lists every file below folder but MANIFEST.json itself, by its path relative to the folder
(forward slashes), and refuses a link or junction anywhere (ManifestError); keyword-only extras record
the version, the commit, the Python folder the version runs on (its name and the digest of its
MANIFEST.json) and the digest of the start.py the version carries. verify(folder) returns one Problem per
difference: a missing, changed or extra file, a link or junction, an unreadable manifest; [] is the
proof. A Problem is the line (a str) that also carries the path and the kind it is about, so a caller
decides by them and never by the text (review round 4, V2); no line here names a repair: the caller
(start.py, first.py) appends the recovery table's row for the state (review round 4, V10). compile(folder,
python) precompiles a tree with python -I -B -m compileall (-I -S -B on macOS) before its manifest is written, so
nothing writes bytecode into a folder after its manifest exists.

Standard library only: start.py verifies with it before any import of the skill.
"""
from __future__ import annotations

import hashlib
import json
import os
import stat
import subprocess
import sys
from pathlib import Path

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # as child_process.NO_WINDOW; the standard library only here
NAME = "MANIFEST.json"
KEPT_VARIABLES = ("SYSTEMROOT", "TEMP", "TMP")  # the compile child's environment on Windows
FORMAT = 1
REPARSE_POINT = 0x400  # FILE_ATTRIBUTE_REPARSE_POINT
# The kinds of a Problem. A rebuild of the folder repairs each of them; RIGHTS (the proof of the access
# list, given by start.verify) it repairs only inside a version or Python folder.
ABSENT, CHANGED, EXTRA, LINK, MISSING = "absent", "changed", "extra", "link", "missing"
MANIFEST_UNREADABLE, UNREADABLE, RIGHTS = "manifest-unreadable", "unreadable", "rights"
OWNER = "owner"  # the proof's owner line (admin_page.proof.OWNER), carried by install/rollback.py proved


class Problem(str):
    """One line of verify: the text a person reads, with the path it is about and its kind as data."""

    path: Path
    kind: str

    def __new__(cls, text: str, path: str | os.PathLike, kind: str) -> "Problem":
        self = super().__new__(cls, text)
        self.path, self.kind = Path(path), kind
        return self


class ManifestError(Exception):
    """The folder cannot be recorded; the message names the path."""


def sha256(path: str | os.PathLike) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _is_link(info: os.stat_result) -> bool:
    return stat.S_ISLNK(info.st_mode) or bool(getattr(info, "st_file_attributes", 0) & REPARSE_POINT)


def _walk(folder: Path) -> tuple[dict[str, Path], list[str]]:
    """relative path -> file, and the links found (relative); links are not followed."""
    files, links, pending = {}, [], [folder]
    while pending:
        current = pending.pop()
        with os.scandir(current) as entries:
            for entry in entries:
                path = Path(entry.path)
                relative = path.relative_to(folder).as_posix()
                info = entry.stat(follow_symlinks=False)
                if _is_link(info):
                    links.append(relative)
                elif stat.S_ISDIR(info.st_mode):
                    pending.append(path)
                elif relative != NAME:
                    files[relative] = path
    return files, links


def write(folder: str | os.PathLike, *, version: str | None = None, commit: str | None = None,
          python: str | os.PathLike | None = None, start: str | os.PathLike | None = None,
          name: str = NAME) -> Path:
    """Record every file of folder in folder\\MANIFEST.json (written atomically); its path. python: the
    Python folder the version runs on (its MANIFEST.json must exist); start: the version's start.py."""
    base = Path(folder)
    files, links = _walk(base)
    if links:
        raise ManifestError(f"{base / links[0]} is a link or junction; no link is installed, so it is not recorded")
    data: dict = {"format": FORMAT, "files": {relative: sha256(files[relative]) for relative in sorted(files)
                                              if relative != name}}
    if version is not None:
        data["version"] = version
    if commit is not None:
        data["commit"] = commit
    if python is not None:
        python = Path(python)
        data["python"] = {"name": python.name, "manifest": sha256(python / NAME)}
    if start is not None:
        data["start"] = sha256(start)
    target = base / name
    temporary = base / f"{name}.tmp"
    temporary.write_text(json.dumps(data, indent=1, sort_keys=True) + "\n", "utf-8", newline="\n")
    os.replace(temporary, target)
    return target


def read(folder: str | os.PathLike, name: str = NAME) -> dict:
    data = json.loads((Path(folder) / name).read_text("utf-8"))
    if not isinstance(data, dict) or data.get("format") != FORMAT or not isinstance(data.get("files"), dict):
        raise ValueError("not a manifest of format 1")
    return data


def verify(folder: str | os.PathLike, *, name: str = NAME) -> list[Problem]:
    """One Problem per difference between folder and its manifest; [] is the proof."""
    base = Path(folder)
    try:
        info = os.lstat(base)
    except OSError:
        return [Problem(f"{base}: it does not exist", base, ABSENT)]
    if _is_link(info):
        return [Problem(f"{base}: it is a link or junction", base, LINK)]
    try:
        recorded = read(base, name)["files"]
    except (OSError, ValueError) as exc:
        return [Problem(f"{base / name}: it cannot be read ({exc})", base / name, MANIFEST_UNREADABLE)]
    try:
        files, links = _walk(base)
    except OSError as exc:
        return [Problem(f"{base}: it cannot be read ({exc})", base, UNREADABLE)]
    files.pop(name, None)
    problems = [Problem(f"{base / relative}: it is a link or junction", base / relative, LINK) for relative in sorted(links)]
    for relative in sorted(set(recorded) | set(files)):
        path = base / relative
        if relative not in files:
            problems.append(Problem(f"{path}: it is missing", path, MISSING))
        elif relative not in recorded:
            problems.append(Problem(f"{path}: it is not in the manifest", path, EXTRA))
        else:
            try:
                if sha256(files[relative]) != recorded[relative]:
                    problems.append(Problem(f"{path}: it has changed", path, CHANGED))
            except OSError as exc:
                problems.append(Problem(f"{path}: it cannot be read ({exc.strerror})", path, UNREADABLE))
    return problems


def compile(folder: str | os.PathLike, python: str | os.PathLike | None = None) -> None:  # noqa: A001
    """python <layout.python_flags()> -m compileall -q -j 0 folder (python defaults to this interpreter; -I -B on
    Windows, -I -S -B on macOS, N8); ManifestError when a file does not compile. On macOS the child starts through
    layout.spawn (R1: the safe base, HOME and TMPDIR kept); on Windows as before."""
    from install import layout

    argv = [str(python or sys.executable), *layout.python_flags(), "-m", "compileall", "-q", "-j", "0", str(folder)]
    if sys.platform == "darwin":
        done = layout.spawn(argv, tools=False, capture_output=True, stdin=subprocess.DEVNULL, timeout=1800)
    else:
        done = subprocess.run(argv, capture_output=True, stdin=subprocess.DEVNULL, timeout=1800, creationflags=NO_WINDOW,
                              env={k: v for k, v in os.environ.items() if k.upper() in KEPT_VARIABLES
                                   or (os.name != "nt" and k in ("HOME", "TMPDIR"))})
    if done.returncode != 0:
        raise ManifestError(f"compileall failed in {folder}: {done.stdout.decode('utf-8', 'replace')[-600:]}")
