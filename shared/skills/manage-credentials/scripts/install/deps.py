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

On a Mac (stage 3, card C4; M6, N1, N2, N9) no lock is written on Windows: requirements-darwin.txt pins the Mac's
whole set, each name ==version, and the lock of a chip (lock_name: requirements-darwin-<machine>.lock) is either
exported with the skill (reviewed and committed after the first Mac of that chip: installed exactly as on Windows),
or copied from the previous copy when its requirements-darwin.txt is the same, or resolved once on the Mac against
the index (resolve_on_mac, never a wheelhouse) into the version folder, refused unless the resolved set is the
pinned set (DEP04). Every install is --require-hashes; a wheelhouse only supplies files for the install step. pip
runs through layout.spawn there (the proxies and PYTHONIOENCODING only) and with --no-cache-dir off Windows.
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

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # as child_process.NO_WINDOW; the standard library only here
SKILL = Path(__file__).resolve().parent.parent.parent
REQUIREMENTS = SKILL / "requirements.txt"
LOCK = SKILL / "requirements.lock"
REQUIREMENTS_DARWIN = "requirements-darwin.txt"  # the Mac's whole set, each pinned exactly (N1)
MAC_MACHINES = ("arm64", "x86_64")
PROXY_VARIABLES = ("HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "https_proxy", "http_proxy", "no_proxy")
PIP_TIMEOUT = 900
WHEELHOUSE_VARIABLE = "CREDENTIAL_WHEELHOUSE"  # a folder of the locked wheels, read instead of the index (round 6, Y3)
KEPT_VARIABLES = ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "USERPROFILE", "LOCALAPPDATA", "APPDATA", "HTTPS_PROXY",
                  "HTTP_PROXY", "NO_PROXY")
KEPT_POSIX = ("HOME", "TMPDIR", "PATH")  # also kept off Windows (a pip child outside macOS's spawn)
HEADER = ("# requirements.lock: written by scripts/install/deps.py lock from requirements.txt; do not edit.\n"
          "# The fully resolved set, transitive packages included, each with the SHA-256 of its wheel for\n"
          "# {platform}. Installed with --require-hashes --no-deps --only-binary=:all: (design\n"
          "# credential-admin-stage-4.md, step 5).\n")


class Refused(Exception):
    """The lock or the install failed; the message names the step and the repair."""


def pip_wheel(python: str | os.PathLike) -> Path:
    """The pip wheel bundled with the interpreter at python: Lib\\ensurepip\\_bundled\\pip-*.whl beside python.exe,
    or lib/python3.*/ensurepip/_bundled/pip-*.whl of the folder holding bin/python3.13."""
    base = Path(python).resolve().parent
    found = sorted((base / "Lib" / "ensurepip" / "_bundled").glob("pip-*.whl"))
    found = found or sorted(base.parent.glob("lib/python3.*/ensurepip/_bundled/pip-*.whl"))
    if not found:
        if os.name == "nt":
            raise Refused(f"no bundled pip wheel beside {python}. Repair: copy Python again with Lib\\ensurepip")
        raise Refused(f"no bundled pip wheel under {base.parent}. Repair: the Python folder lacks ensurepip; fetch it "
                      "again")
    return found[-1]


def _environment() -> dict[str, str]:
    kept = KEPT_VARIABLES + (KEPT_POSIX if os.name != "nt" else ())
    env = {name: os.environ[name] for name in kept if os.environ.get(name)}
    env["PYTHONIOENCODING"] = "utf-8"
    return env


def _pip(python: str | os.PathLike, args: list[str]) -> subprocess.CompletedProcess:
    """python's bundled pip with args. On macOS through layout.spawn (R1, Q2): the safe base, the proxy variables
    present and PYTHONIOENCODING, nothing else of the caller's environment. Off Windows every call carries
    --no-cache-dir (L13), so nothing is written under ~/Library/Caches; on Windows the argv is today's (N9)."""
    cache = ["--no-cache-dir"] if os.name != "nt" and "--no-cache-dir" not in args else []
    argv = [str(python), "-I", "-S", "-B", str(pip_wheel(python)) + "/pip", *args, *cache, "--isolated",
            "--disable-pip-version-check", "--no-input"]
    if sys.platform == "darwin":
        from install import layout

        add = {name: os.environ[name] for name in PROXY_VARIABLES if os.environ.get(name)}
        add["PYTHONIOENCODING"] = "utf-8"
        return layout.spawn(argv, tools=False, env_add=add, capture_output=True, stdin=subprocess.DEVNULL,
                            timeout=PIP_TIMEOUT)
    return subprocess.run(argv, capture_output=True, env=_environment(), timeout=PIP_TIMEOUT,
                          stdin=subprocess.DEVNULL, creationflags=NO_WINDOW)


def _requirement_line(item: dict, repair: str = "run lock again") -> str:
    metadata = item.get("metadata", {})
    name, version = metadata.get("name"), metadata.get("version")
    archive = item.get("download_info", {}).get("archive_info", {})
    hashes = archive.get("hashes") or {}
    sha = hashes.get("sha256") or (archive.get("hash", "").partition("sha256=")[2])
    if not name or not version or not re.fullmatch(r"[0-9a-f]{64}", sha or ""):
        raise Refused(f"pip's report has no wheel hash for {name or item}. Repair: {repair}")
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
    if lock.name != LOCK.name:  # a Mac lock name (lock_name): its three branches (C4)
        return _install_mac(lock, Path(dest), previous, python or sys.executable, wheelhouse)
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


# -- the Mac (stage 3, card C4) --------------------------------------------------------------------------------------
def lock_name(platform: str, machine: str) -> str:
    """The lock file of a system and chip: requirements.lock on Windows, requirements-darwin-<machine>.lock on a Mac
    (arm64, or x86_64, also under Rosetta); DEP01 otherwise."""
    if platform == "win32":
        return LOCK.name
    if platform == "darwin" and machine in MAC_MACHINES:
        return f"requirements-darwin-{machine}.lock"
    raise Refused(f"no lock file for {platform} {machine}. Repair: write one with deps.lock --platform")


def _canonical(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


def pinned(requirements: str | os.PathLike) -> dict[str, str]:
    """name -> version of requirements-darwin.txt, each line name==version (comments and blank lines skipped)."""
    found = {}
    for line in Path(requirements).read_text("utf-8").splitlines():
        line = line.split("#", 1)[0].strip()
        if line:
            name, _, version = line.partition("==")
            found[_canonical(name.strip())] = version.strip()
    return found


def resolve_on_mac(python: str | os.PathLike, requirements: str | os.PathLike, lock: str | os.PathLike) -> Path:
    """On the Mac, by the copy's own Python: pip resolves requirements-darwin.txt against the index (never a
    wheelhouse, N2) and the lock is written from its report, each line name==version with the SHA-256 of the wheel
    pip chose; DEP03 when a hash is missing, DEP04 when the resolved set is not exactly the pinned set."""
    lock = Path(lock)
    with tempfile.TemporaryDirectory(prefix="credential-lock-") as folder:
        report = Path(folder) / "report.json"
        done = _pip(python, ["install", "--dry-run", "--ignore-installed", "--only-binary=:all:", "--quiet",
                             "--report", str(report), "-r", str(requirements)])
        if done.returncode != 0:
            raise Refused(f"pip could not resolve {Path(requirements).name}: "
                          f"{(done.stderr or b'').decode('utf-8', 'replace')[-600:]}. Repair: check the network, or "
                          f"{WHEELHOUSE_VARIABLE}")
        data = json.loads(report.read_text("utf-8"))
    items = data.get("install", [])
    resolved = {_canonical(str(item.get("metadata", {}).get("name", ""))): str(item.get("metadata", {}).get("version"))
                for item in items}
    wanted = pinned(requirements)
    missing = sorted(set(wanted) - set(resolved))
    extra = sorted(set(resolved) - set(wanted))
    moved = sorted(f"{name} resolved to {resolved[name]}, not {wanted[name]}" for name in set(wanted) & set(resolved)
                   if resolved[name] != wanted[name])
    if missing or extra or moved:
        parts = [f"{label}: {', '.join(names)}" for label, names in (("missing", missing), ("extra", extra),
                                                                       ("moved", moved)) if names]
        raise Refused(f"the resolved set is not the pinned set of requirements-darwin.txt ({'; '.join(parts)}). Repair: "
                      "not an accepted resolution; nothing is installed")
    repair = f"check the network, or {WHEELHOUSE_VARIABLE}"
    lines = sorted((_requirement_line(item, repair) for item in items), key=str.lower)
    environment = data.get("environment", {})
    platform = f"darwin {environment.get('platform_machine', '?')}, cpython {environment.get('python_full_version', '?')}"
    header = HEADER.replace("requirements.lock", lock.name).replace("from requirements.txt", f"from {REQUIREMENTS_DARWIN}")
    lock.write_text(header.format(platform=platform) + "\n".join(lines) + "\n", "utf-8", newline="\n")
    return lock


def _install_mac(lock: Path, dest: Path, previous: str | os.PathLike | None, python: str | os.PathLike,
                 wheelhouse: list[str]) -> Path:
    """The Mac branch of install (C4): (a) the exported skill carries the reviewed lock: today's rule; (b) else the
    previous copy's lock and site-packages when its requirements-darwin.txt is the same, no network; (c) else
    resolve_on_mac into dest, then pip from that lock. Always --require-hashes; the wheelhouse for the install only."""
    target, own_lock = dest / "site-packages", dest / lock.name
    requirements = lock.parent / REQUIREMENTS_DARWIN
    old = Path(previous) if previous is not None else None

    def copy_previous() -> Path:
        shutil.copytree(old / "site-packages", target, symlinks=True,
                        ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
        return target
    if lock.is_file():
        if old is not None and (old / "site-packages").is_dir() and any(
                candidate.is_file() and candidate.read_bytes() == lock.read_bytes()
                for candidate in (old / "skill" / lock.name, old / lock.name)):
            return copy_previous()
        chosen = lock
    else:
        old_lock = next((candidate for candidate in ((old / lock.name), (old / "skill" / lock.name))
                         if candidate.is_file()), None) if old is not None else None
        old_requirements = old / "skill" / REQUIREMENTS_DARWIN if old is not None else None
        if old_lock is not None and (old / "site-packages").is_dir() and old_requirements.is_file() \
                and requirements.is_file() and old_requirements.read_bytes() == requirements.read_bytes():
            shutil.copyfile(old_lock, own_lock)
            return copy_previous()
        chosen = resolve_on_mac(python, requirements, own_lock)
        print(f"{own_lock.name} (resolved on this Mac): "
              + ", ".join(f"{name}=={version}" for name, version in sorted(locked_names(own_lock).items())))
    done = _pip(python, ["install", "--require-hashes", "--no-deps", "--only-binary=:all:", "--no-compile",
                         "--no-cache-dir", "--quiet", *wheelhouse, "-r", str(chosen), "--target", str(target)])
    if done.returncode != 0:
        shutil.rmtree(target, ignore_errors=True)
        raise Refused(f"the locked dependencies of {chosen.name} could not be installed: "
                      f"{(done.stderr or b'').decode('utf-8', 'replace').strip()[-600:]}. Repair: {install_repair()}")
    return target
