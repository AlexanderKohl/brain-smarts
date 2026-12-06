"""The skill's dependencies in an installed version (design credential-admin-stage-4.md 2 step 5, R2-5).

lock(python) is the one-time step that writes the skill's requirements.lock: the fully resolved set of
requirements.txt, transitive packages included, each pinned with ==, its environment marker kept, and
the SHA-256 of the wheel pip chose (pip install --dry-run --ignore-installed --report, binary wheels
only, for the interpreter that runs it: Windows, CPython 3.13 on amd64 in Stage 4). It is then kept in
the skill and changed only by running lock again.

install(lock, dest, previous) puts the locked set into dest\\site-packages. When previous (a version
folder) carries the same lock, byte for byte, its site-packages is copied and nothing touches the
network. Otherwise the private Python runs its own bundled pip wheel:

  python.exe -I -S -B <Lib\\ensurepip\\_bundled\\pip-*.whl>/pip install --isolated --require-hashes
      --no-deps --only-binary=:all: --no-compile --disable-pip-version-check -r requirements.lock
      --target dest\\site-packages

with an environment of the system folders only (no PIP_*, PYTHON* or proxy-free changes beyond the
caller's HTTPS_PROXY). No pip.exe, no user or system site. The tree is compiled later, with the rest of
the version (manifest.compile).

A computer without the network installs from a wheelhouse (review round 6, Y3): when CREDENTIAL_WHEELHOUSE
names a folder, pip reads no index (--no-index --find-links <folder>) and takes the wheels from there, each
still checked against the hash the lock records. A value naming a folder that is not there refuses the install,
naming both; an empty value counts as unset (review round 8, AA5).
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # as child_process.NO_WINDOW; the standard library only here
SKILL = Path(__file__).resolve().parent.parent.parent
REQUIREMENTS = SKILL / "requirements.txt"
LOCK = SKILL / "requirements.lock"
PIP_TIMEOUT = 900
WHEELHOUSE_VARIABLE = "CREDENTIAL_WHEELHOUSE"  # a folder of the locked wheels, read instead of the index (round 6, Y3)
KEPT_VARIABLES = ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "HTTPS_PROXY",
                  "HTTP_PROXY", "NO_PROXY")
HEADER = ("# requirements.lock: written by scripts/install/deps.py lock from requirements.txt; do not edit.\n"
          "# The fully resolved set, transitive packages included, each with the SHA-256 of its wheel for\n"
          "# {platform}. Installed with --require-hashes --no-deps --only-binary=:all: (design\n"
          "# credential-admin-stage-4.md, step 5).\n")


class Refused(Exception):
    """The lock or the install failed; the message names the step and the repair."""


def pip_wheel(python: str | os.PathLike) -> Path:
    """The pip wheel bundled with the interpreter at python (Lib\\ensurepip\\_bundled\\pip-*.whl)."""
    base = Path(python).resolve().parent
    found = sorted((base / "Lib" / "ensurepip" / "_bundled").glob("pip-*.whl"))
    if not found:
        raise Refused(f"no bundled pip wheel beside {python}. Repair: copy Python again with Lib\\ensurepip")
    return found[-1]


def _environment() -> dict[str, str]:
    env = {name: os.environ[name] for name in KEPT_VARIABLES if os.environ.get(name)}
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _pip(python: str | os.PathLike, args: list[str]) -> subprocess.CompletedProcess:
    argv = [str(python), "-I", "-S", "-B", str(pip_wheel(python)) + "/pip", *args, "--isolated",
            "--disable-pip-version-check", "--no-input"]
    return subprocess.run(argv, capture_output=True, env=_environment(), timeout=PIP_TIMEOUT,
                          stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)


def _requirement_line(item: dict) -> str:
    metadata = item.get("metadata", {})
    name, version = metadata.get("name"), metadata.get("version")
    archive = item.get("download_info", {}).get("archive_info", {})
    hashes = archive.get("hashes") or {}
    sha = hashes.get("sha256") or (archive.get("hash", "").partition("sha256=")[2])
    if not name or not version or not re.fullmatch(r"[0-9a-f]{64}", sha or ""):
        raise Refused(f"pip's report has no wheel hash for {name or item}. Repair: run lock again")
    return f"{name.lower()}=={version} \\\n    --hash=sha256:{sha}"


def lock(python: str | os.PathLike) -> Path:
    """Resolve requirements.txt fully with python's bundled pip and write requirements.lock; its path."""
    with tempfile.TemporaryDirectory(prefix="credential-lock-") as folder:
        report = Path(folder) / "report.json"
        done = _pip(python, ["install", "--dry-run", "--ignore-installed", "--only-binary=:all:", "--quiet",
                             "--report", str(report), "-r", str(REQUIREMENTS)])
        if done.returncode != 0:
            raise Refused(f"pip could not resolve requirements.txt: {done.stderr.decode('utf-8', 'replace')[-600:]}. "
                          "Repair: check the network and requirements.txt")
        data = json.loads(report.read_text("utf-8"))
    items = data.get("install", [])
    if not items:
        raise Refused("pip resolved no package. Repair: check requirements.txt")
    environment = data.get("environment", {})
    platform = (f"{environment.get('sys_platform', '?')} {environment.get('platform_machine', '?')}, "
                f"{environment.get('implementation_name', '?')} {environment.get('python_full_version', '?')}")
    lines = sorted((_requirement_line(item) for item in items), key=str.lower)
    LOCK.write_text(HEADER.format(platform=platform) + "\n".join(lines) + "\n", "utf-8", newline="\n")
    return LOCK


def locked_names(lock_file: str | os.PathLike) -> dict[str, str]:
    """name -> version of every pinned line of a lock file."""
    found = re.findall(r"^([A-Za-z0-9_.-]+)==([^\s\\;]+)", Path(lock_file).read_text("utf-8"), re.MULTILINE)
    return {name.lower(): version for name, version in found}


def install(lock: str | os.PathLike, dest: str | os.PathLike, previous: str | os.PathLike | None, *,
            python: str | os.PathLike | None = None) -> Path:
    """The locked set in dest\\site-packages: copied from previous when its lock is the same, else installed
    by python's bundled pip (python defaults to this interpreter, the private Python); the folder."""
    lock, target = Path(lock), Path(dest) / "site-packages"
    if target.exists():
        raise Refused(f"{target} exists. Repair: remove the partial folder and install again")
    wheelhouse = wheelhouse_arguments()  # round 8, AA5: a folder named but not there refuses here, before any copy
    if previous is not None:
        old_lock, old_packages = Path(previous) / "skill" / "requirements.lock", Path(previous) / "site-packages"
        if old_lock.is_file() and old_packages.is_dir() and old_lock.read_bytes() == lock.read_bytes():
            shutil.copytree(old_packages, target, symlinks=True,
                            ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
            return target
    done = _pip(python or sys.executable, ["install", "--require-hashes", "--no-deps", "--only-binary=:all:",
                                           "--no-compile", "--quiet", *wheelhouse, "-r", str(lock),
                                           "--target", str(target)])
    if done.returncode != 0:
        shutil.rmtree(target, ignore_errors=True)
        raise Refused(f"the locked dependencies could not be installed: "
                      f"{done.stderr.decode('utf-8', 'replace').strip()[-600:]}. Repair: {install_repair()}")
    return target


def install_repair(environ: dict | None = None) -> str:
    """The repair of a failed install: the network and the index, or, while CREDENTIAL_WHEELHOUSE names a folder, that
    folder by the variable's name (review round 7, Z9: a stale wheelhouse failed as "check the network")."""
    folder = wheelhouse_folder(environ)
    if folder is not None:
        return (f"{WHEELHOUSE_VARIABLE} is set, so pip read {folder} and no index: put every wheel of requirements.lock "
                f"there, or remove the variable; a hash mismatch means the lock or a wheel there changed")
    return "check the network; a hash mismatch means the lock or the package index changed"


def wheelhouse_folder(environ: dict | None = None) -> str | None:
    """The folder CREDENTIAL_WHEELHOUSE names; None when the variable is unset or empty (an empty value counts as
    unset). Review round 8, AA5: a value naming a folder that is not there is Refused, naming both, instead of being
    read as no wheelhouse and failing later as "check the network"."""
    folder = (os.environ if environ is None else environ).get(WHEELHOUSE_VARIABLE)
    if not folder:
        return None
    if not os.path.isdir(folder):
        raise Refused(f"{WHEELHOUSE_VARIABLE} names {folder}, which is not a folder. Repair: put the locked wheels there "
                      "(pip download -r requirements.lock), or remove the variable")
    return folder


def wheelhouse_arguments(environ: dict | None = None) -> list[str]:
    """pip's --no-index --find-links <folder> when CREDENTIAL_WHEELHOUSE names a folder that exists; [] otherwise."""
    folder = wheelhouse_folder(environ)
    return ["--no-index", "--find-links", folder] if folder is not None else []
