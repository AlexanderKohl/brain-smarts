"""The copy's own Python on a Mac (stage 3, card C3): a python-build-standalone install_only CPython 3.13 build,
pinned by URL and SHA-256 per chip in python-pins.json beside this file. The Mac twin of pycopy.py (Windows only).

pin(machine) reads the pin; fetch(root, machine=..., archive=None, say=print) builds root/python/<version>+<tag>:
download (or take --python-archive's file), compare the SHA-256 with the pin before anything is extracted, extract
under a filter (no absolute name, no .., no hard link, no device; the leading python/ stripped), turn each chain of
symbolic links inside the archive into a copy of the regular file at its end and drop (and say) a link to a folder,
outside the archive or in a loop, set folders 0700 and files 0700 or 0600, remove site-packages' contents, the test
suite and every __pycache__, run the probe (tkinter, Tcl and a Tk window, in a child of its own through
layout.spawn), compile, write the manifest, and only then move the folder into place. Anything left on a failure
(.partial, .download) is removed. DOWNLOAD is the seam a test replaces.

Standard library only; nothing here holds a secret (the pins are hashes of public files).
"""
from __future__ import annotations

import hashlib
import json
import os
import posixpath
import re
import shutil
import sys
import tarfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from install import layout, manifest  # noqa: E402

PINS = Path(__file__).resolve().parent / "python-pins.json"
PLATFORM = "darwin"
DEFAULT_BINARY = "bin/python3.13"
DOWNLOAD_SECONDS = 600
PROBE_SECONDS = 300
LINK_LIMIT = 40
PROBE = ('import sys, ensurepip, _tkinter, tkinter; print(tkinter.Tcl().eval("info patchlevel")); '
         'root = tkinter.Tk(); root.withdraw(); root.update(); root.destroy(); print("tk ok", sys.version_info[:3])')


class Refused(Exception):
    """The Python folder cannot be made; the message names the step, the id of the error table and the repair."""


@dataclass(frozen=True)
class Pin:
    version: str
    tag: str
    url: str
    sha256: str
    binary: str

    @property
    def folder(self) -> str:
        """The folder's name: the version and the release tag (P2: a re-pinned rebuild is a new folder)."""
        return f"{self.version}+{self.tag}"


def _binary(pins: Path = PINS) -> str:
    try:
        return str(json.loads(Path(pins).read_text("utf-8")).get("binary") or DEFAULT_BINARY)
    except (OSError, ValueError, AttributeError):
        return DEFAULT_BINARY


PYTHON_BINARY = _binary()


def pin(machine: str, pins: Path = PINS) -> Pin:
    """The pin of this chip; PYF01 when python-pins.json names none (or names one without a version, a tag, an
    https URL and a SHA-256)."""
    refused = Refused(f"python-pins.json names no build for {PLATFORM} {machine}. Repair: add one, or pass "
                      "--python-archive")
    try:
        data = json.loads(Path(pins).read_text("utf-8"))
        entry = data[PLATFORM][machine]
        found = Pin(str(entry["version"]), str(entry["tag"]), str(entry["url"]), str(entry["sha256"]).lower(),
                    str(data.get("binary") or DEFAULT_BINARY))
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise refused from None
    if data.get("format") != 1 or not re.fullmatch(r"3\.13\.\d+", found.version) or not found.tag \
            or not found.url.startswith("https://") or not re.fullmatch(r"[0-9a-f]{64}", found.sha256):
        raise refused
    return found


def _download(url: str, into: str | os.PathLike) -> None:
    """The file at url into `into` (https only, DOWNLOAD_SECONDS at most)."""
    if not url.startswith("https://"):
        raise ValueError("not an https address")
    import urllib.request

    with urllib.request.urlopen(url, timeout=DOWNLOAD_SECONDS) as response, open(into, "wb") as out:  # noqa: S310
        shutil.copyfileobj(response, out)


DOWNLOAD = _download  # the seam a test replaces: DOWNLOAD(url, into) writes the file into `into`


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _members(archive: Path) -> list[tuple[str, tarfile.TarInfo]]:
    """(name without the leading python/, member) of every member; PYF03 for an absolute name, .., a hard link or a
    device, before anything is written."""
    found = []
    with tarfile.open(archive, "r:*") as tar:
        for member in tar.getmembers():
            name = member.name.replace("\\", "/")
            parts = [part for part in name.split("/") if part not in ("", ".")]
            if name.startswith("/") or re.match(r"^[A-Za-z]:", name) or ".." in parts or member.islnk() \
                    or member.isdev() or not (member.isfile() or member.isdir() or member.issym()):
                raise Refused(f"{member.name}: the archive holds an absolute name, .., a hard link or a device; nothing "
                              "is extracted. Repair: not an accepted archive")
            if parts[:1] != ["python"]:
                continue
            found.append(("/".join(parts[1:]), member))
    return found


def _chmod(path: Path, mode: int) -> None:
    os.chmod(path, mode)  # read at call time: the seam of the Mac tests records it


def _extract(archive: Path, partial: Path, say: Callable[[str], None]) -> None:
    """Folders, regular files, then each link as a copy of the regular file at the end of its chain; a link whose
    end is a folder, outside the archive or a loop is dropped and said (L14)."""
    members = _members(archive)
    kinds = {name: member for name, member in members if name}
    partial.mkdir(parents=True)
    with tarfile.open(archive, "r:*") as tar:
        for name, member in sorted(members, key=lambda item: item[0]):
            if not name or not member.isdir():
                continue
            (partial / name).mkdir(parents=True, exist_ok=True)
        for name, member in members:
            if not name or not member.isfile():
                continue
            target = partial / name
            target.parent.mkdir(parents=True, exist_ok=True)
            source = tar.extractfile(member)
            with open(target, "wb") as out:
                shutil.copyfileobj(source, out)
    for name, member in sorted(members, key=lambda item: item[0]):
        if not name or not member.issym():
            continue
        current, hops, end = name, 0, None
        while True:
            link = kinds[current]
            pointed = posixpath.normpath(posixpath.join(posixpath.dirname(current), link.linkname))
            hops += 1
            if link.linkname.startswith("/") or pointed.startswith("..") or pointed not in kinds or hops > LINK_LIMIT:
                break
            if kinds[pointed].issym():
                current = pointed
                continue
            end = kinds[pointed] if kinds[pointed].isfile() else None
            current = pointed
            break
        if end is None:
            say(f"dropped link {name} -> {member.linkname}")
            continue
        target = partial / name
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(partial / current, target)
    for folder, folders, files in os.walk(partial):
        _chmod(Path(folder), 0o700)
        for file in files:
            relative = Path(folder, file).relative_to(partial).as_posix()
            member = kinds.get(relative)
            if member is not None and member.issym():  # a copied link takes the mode of the file it ends at
                end = posixpath.normpath(posixpath.join(posixpath.dirname(relative), member.linkname))
                while end in kinds and kinds[end].issym():
                    end = posixpath.normpath(posixpath.join(posixpath.dirname(end), kinds[end].linkname))
                member = kinds.get(end, member)
            executable = member is not None and bool(member.mode & 0o111)
            _chmod(Path(folder, file), 0o700 if executable else 0o600)


def _prune(partial: Path, binary: str) -> None:
    """site-packages' contents (pip comes from ensurepip only), the test suite and every __pycache__."""
    library = partial / "lib" / Path(binary).name
    packages = library / "site-packages"
    if packages.is_dir():
        for entry in list(packages.iterdir()):
            if entry.is_dir() and not entry.is_symlink():
                shutil.rmtree(entry)
            else:
                entry.unlink()
    shutil.rmtree(library / "test", ignore_errors=True)
    for cache in sorted(partial.rglob("__pycache__"), reverse=True):
        shutil.rmtree(cache, ignore_errors=True)


def _probe(interpreter: Path, found: Pin) -> None:
    """The probe (M5) in a child of its own through layout.spawn (R1): its stdout must end with a Tcl patchlevel and
    `tk ok (3, 13, N)` for the pin's version; PYF04 otherwise."""
    want = "tk ok " + str(tuple(int(part) for part in found.version.split(".")))
    try:
        done = layout.spawn([str(interpreter), *layout.python_flags(), "-c", PROBE], tools=False, capture_output=True,
                            text=True, timeout=PROBE_SECONDS)
        code, out, err = done.returncode, done.stdout or "", done.stderr or ""
    except Exception as exc:  # noqa: BLE001 - not started or timed out: the probe failed
        code, out, err = "none", "", f"{type(exc).__name__}: {exc}"
    lines = out.strip().splitlines()
    if code == 0 and len(lines) >= 2 and lines[-1].strip() == want and re.fullmatch(r"\d+\.\d+(\.\d+)?", lines[-2].strip()):
        return
    last = (err.strip().splitlines() or [""])[-1]
    exit_text = f"exit {code}: {last}" if last else f"exit {code}"
    raise Refused(f"{interpreter}: the probe failed ({exit_text}): no tkinter, no window server, or not {found.version}. "
                  "Repair: run first.py from a signed-in desktop session; if it fails again, change python-pins.json to "
                  "a build with tkinter")


def fetch(root: str | os.PathLike, *, machine: str, archive: str | os.PathLike | None = None,
          say: Callable[[str], None] = print) -> Path:
    """root/python/<version>+<tag> made from the pinned build (or the file archive names, its hash still checked);
    the folder. An existing folder is returned when its manifest verifies, else PYF06 (first.py moves it aside)."""
    found = pin(machine)
    folder = Path(root) / "python"
    dest = folder / found.folder
    if dest.exists():
        if manifest.verify(dest):
            raise Refused(f"{dest}: it exists and fails its manifest; first.py moves it aside")
        return dest
    folder.mkdir(parents=True, exist_ok=True)
    download, partial = folder / f"{found.folder}.download", folder / f"{found.folder}.partial"
    for left in (download, partial):  # a crash's leftovers (Sequences and state)
        shutil.rmtree(left, ignore_errors=True) if left.is_dir() else left.unlink(missing_ok=True)
    try:
        if archive is not None:
            shutil.copyfile(archive, download)
        else:
            try:
                DOWNLOAD(found.url, download)
            except Exception as exc:  # noqa: BLE001 - every failure of the network is PYF05
                raise Refused(f"{found.url}: it could not be downloaded ({type(exc).__name__}: {exc}). Repair: check "
                              "the network, or pass --python-archive <file>") from None
        got = _sha256(download)
        if got != found.sha256:
            raise Refused(f"{download}: its SHA-256 is {got}, not the pinned {found.sha256}; it is removed. Repair: "
                          "download again, or correct python-pins.json after checking the release")
        say(f"Python {found.version} ({found.tag}, {machine}): SHA-256 {got}")
        _extract(download, partial, say)
        _prune(partial, found.binary)
        interpreter = layout.interpreter(partial)
        _probe(interpreter, found)
        manifest.compile(partial, interpreter)
        manifest.write(partial)
        os.replace(partial, dest)
    except BaseException:
        shutil.rmtree(partial, ignore_errors=True)
        raise
    finally:
        download.unlink(missing_ok=True)
    return dest
