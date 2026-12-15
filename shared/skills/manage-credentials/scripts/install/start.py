"""The stable entry point of the installed copy (design credential-admin-stage-4.md 2 step 10, decision 4,
packet 4B; review round 1 findings 1, 2, 5, 6, 8, 11, 12).

  <root>\\python\\<v>\\pythonw.exe -I -B <root>\\start.py tray
  <root>\\python\\<v>\\python.exe  -I -B <root>\\start.py agent|page|cli <command> ...|install|rollback|status
  <python> -I -B <root>\\versions\\<name>[.partial]\\skill\\scripts\\install\\start.py --self-check
  <root>/python/<v>/bin/python3.13 -I -S -B <root>/start.py ...   (a Mac, stage 3: interpreter(), python_flags())

Every start, in this order:
  1. Windows or macOS (stage 3; FIRST02 elsewhere). On a Mac HOME must be absolute, and the umask is 077 until
     the entry runs (C2, L12).
  2. Boot: the few standard-library modules the start needs before the rest is verified (BOOT_MODULES:
     install's layout, manifest and switch, admin_page's proof) are hashed against the version's
     MANIFEST.json, compiled copies included, and only then imported from that version.
  3. The root: refused unless its own root is layout.root(os.environ), the root every reader uses.
  4. switch.recover: a switch.json a crash left is completed or reverted before anything is verified,
     under install.lock (held by another process for 30 s: refused, an install is running), after the
     proof of the root, the journal and the backup and the check of every name in the journal. The boot
     is repeated when current.json names another version than the one booted. status never recovers.
  5. sys.executable, -I and -B: the start refuses unless it runs on the current version's own Python
     with both flags and without site.
  6. verify(root): proof.prove over the root, its files, the version and Python folders with every folder
     and file in them strictly, the mirror (folder, refs, packed-refs when present, the objects folder),
     the clone folders with their .git and the data folder with its named files (proved again once when
     a fetch or an atomic write replaced a file mid-proof); every file against MANIFEST.json (version
     and Python) and ROOT-MANIFEST.json; the Python and start.py digests the version records; the skill's
     fingerprint against the version's ledger. A problem refuses before any other module of the skill is
     imported, names the path and the repair, and offers going back when the previous copy verifies.
  7. sys.path becomes the version's skill\\scripts and site-packages and the Python's own library.
  8. admit_tools(root), for every entry: the tool proof, gitconfig.write, check_clone over the mirror
     and the clones, child_process.admit; so no entry starts git or gh by a bare name.
  9. agent and install: an autostart-pending marker (an autostart a revert could not rewrite) is retried
     under install.lock (install/rollback.py, switch.retry_autostart); never by cli or page. The tray
     retries it itself once its agent runs, on a worker thread (vault_tray_autostart), so the PowerShell
     is not spent inside agent_update.hand_over's two minutes.
  10. The entry runs (runpy, as __main__, sys.argv the entry's own arguments). The start prunes nothing:
     the tray does, once its agent has written its state file (install/prune.py).

rollback (install/rollback.py) does not verify or boot the current copy, which may be the reason for going back: it
boots from previous whenever previous's boot modules match their manifest (status boots current first and previous
only when current fails), verifies previous, refuses unless this process is previous's own start.py on previous's own
Python, sets the path to previous and goes back; no tool is admitted and no autostart retried on the way. Every
refusal ends with one row of the recovery table (RECOVERY here for the rows met before any boot, install/recovery.py
for the rest; review round 3): an ordinary start whose current copy fails names the go-back command when previous
verifies and can run, else first.py from the checkout. install and rollback take install.lock
(secret_store.repo.repo_lock) first, so a second one is refused at once, then ask for the typed version in the
confirmation window (install_confirm.ask, packet 4C); each exits 0 only once the switch is made, 1 when nothing
changed and 2 when refused. Review round 4 narrowed the automation: every verify line carries its path and kind
(manifest.Problem), the row for a failing root is chosen from them by install/rollback.py root_row (rights-outside,
layout-unproven, previous-verifies, python-folder-bad, no-copy-starts), a repair's journal left with nothing booting
is the pre-boot row repair-journal-left, and the tools' admission (install/tools.py) and the locked operations
(install/rollback.py install_locked, rollback_locked) were moved out, as stage 3 moved check_interpreter's work
(switch.interpreter_problems), so this file stays under 800 lines. tray runs vault_tray.main(argv) in this very
process, so ending the start.py tray process ends the tray (agent_update.hand_over relies on it). cli takes the script
with or without .py. --self-check is the gate an install passes before the switch (install/rollback.py self_check). A
refusal goes to stderr, or under pythonw to the tray's log. Before the verification only the standard library is
imported here.
"""
from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import sys
from pathlib import Path
from typing import Any, Callable, Iterable

REFUSED = 2
UNCHANGED = 1  # install or rollback ended without a switch: nothing newer, or not confirmed
CURRENT, JOURNAL, ROOT_MANIFEST, MANIFEST = "current.json", "switch.json", "ROOT-MANIFEST.json", "MANIFEST.json"
START, START_PREVIOUS, LOCK, RUNTIME = "start.py", "start.previous.py", "install.lock", "runtime"
VERSION_START = ("skill", "scripts", "install", "start.py")
BOOT_MODULES = ("admin_page/__init__.py", "admin_page/proof.py", "install/__init__.py", "install/layout.py",
                "install/manifest.py", "install/recovery.py", "install/rollback.py", "install/switch.py")
BOOT_PACKAGES = ("admin_page", "install")
ENTRY_MODULES = {"agent": "vault_agent", "page": "admin_page.launch", "tray": "vault_tray"}
CLI_COMMANDS = ("brain_secrets", "brain_vault", "setup_store", "vault_credentials", "vaultctl")
COMMANDS = ("agent", "cli", "install", "page", "rollback", "status", "tray")
AUTOSTART_RETRIED = ("agent", "install")  # the retry runs PowerShell: never in cli or page; the tray retries itself
BOOT_FALLBACK = ("status",)  # boots from previous when current fails; rollback boots previous first (boot_version)
TRAY_LOG = (".portable-ai-brain", "vault-agent", "tray.log")  # vault_agent_runtime.tray_log_path, standard library only
TRAY_LOG_POSIX = (".cache", "PortableAIBrain", "vault-agent", "tray.log")  # the same on a Mac (C8), under HOME
MAC_BINARY, WINDOWS_FLAGS, POSIX_FLAGS = ("bin", "python3.13"), ("-I", "-B"), ("-I", "-S", "-B")  # C1, as layout's
STARTED_ON = (("win32", True), ("darwin", False))  # the systems the installed copy runs on; FIRST02 elsewhere
PRIVATE_UMASK = 0o077
# versions\<version>-<commit12>: the same pattern as switch.VERSION_NAME, before the boot modules exist
_VERSION_NAME = re.compile(r"^[0-9A-Za-z][0-9A-Za-z._+-]{0,80}-[0-9a-f]{12}$")
FIRST_PY = "scripts\\install\\first.py"


class Refused(Exception):
    """The start does not go on; problems holds one line per problem. state: whether the refusal is about
    the state of the root (the current copy fails, nothing boots), so _refuse appends the recovery table's
    row for that state; False when the lines carry their own row already."""

    def __init__(self, problems: Iterable[str], *, state: bool = True) -> None:
        # a manifest.Problem keeps its path and kind (a str subclass): the row for the state is chosen by them
        self.problems = [line if isinstance(line, str) else str(line) for line in problems]
        self.state = state
        super().__init__("\n".join(self.problems))


# -- the recovery table: the rows reachable before any boot (review round 3, packet T) -----------------------
# The rest of the table is install/recovery.py, which merges these rows with its own (recovery.rows). These
# are plain data here because nothing of a version folder can be imported when no copy boots. Alphabetical by
# key; state: the failure state; step: the one step out of it (a format string); run_by and python: whose
# hands; final: no command works and the owner acts by hand. Every step re-reads the state under install.lock.
RECOVERY: dict[str, dict] = {
    "current-json-unreadable": {
        "state": "current.json is absent, unreadable or names no version while versions\\ holds copies",
        "step": "write {root}\\current.json by hand, {{\"current\": <a folder name of versions\\ that verifies>, "
                "\"previous\": null}}, taking switch-backup\\current.json when it is there, then start again",
        "run_by": "the owner, by hand", "python": "none", "final": True},
    "install-running": {
        "state": "another process holds install.lock: an install or a rollback is running",
        "step": "wait for it to finish, then start again", "run_by": "the root's start.py",
        "python": "the current copy's python.exe", "final": False},
    "no-copy-starts": {
        "state": "the current copy fails its boot or its verification, and previous is gone, fails too, cannot "
                 "be run (its Python folder is missing) or is not named",
        "step": "{why}run {first} from the checkout, which moves the failing copy aside and installs again",
        "run_by": "the checkout's first.py", "python": "the Python the checkout runs on", "final": False},
    "no-previous": {
        "state": "a rollback is asked for, and current.json names no previous copy or previous does not verify",
        "step": "nothing to go back to; when the current copy fails, run {first} from the checkout",
        "run_by": "the checkout's first.py", "python": "the Python the checkout runs on", "final": False},
    "not-isolated": {
        "state": "a boot module was imported from outside the version folder: the start lacks -I or -B",
        "step": "start again with -I -B (the shortcut and the logon task start {root}\\start.py that way)",
        "run_by": "the root's start.py", "python": "the current copy's python.exe", "final": False},
    "not-windows": {
        "state": "the computer is not Windows (design credential-admin-stage-4.md decision 6)",
        "step": "on this computer run the skill from its checkout as before", "run_by": "the owner, by hand",
        "python": "none", "final": True},
    "previous-verifies": {
        "state": "the current copy fails its boot or its verification; previous boots, verifies and its Python "
                 "folder is present",
        "step": "go back to {previous} with: {command}", "run_by": "previous's own start.py",
        "python": "previous's own python.exe", "final": False},
    "repair-journal-left": {
        "state": "switch.json of a repair exists: the repair died after moving the failing copy aside, or its undo "
                 "failed, so no copy may boot until first.py completes or reverts it",
        "step": "run {first} from the checkout, which completes or reverts it first",
        "run_by": "the checkout's first.py", "python": "the Python the checkout runs on", "final": False},
    "versions-absent": {
        "state": "versions\\ is gone whole: every copy, previous included, so nothing boots",
        "step": "run {first} from the checkout, which builds the copy again (nothing is there to go back to)",
        "run_by": "the checkout's first.py", "python": "the Python the checkout runs on", "final": False},
}


def repair(key: str, **values: Any) -> str:
    """The repair line of a pre-boot row: 'Repair: ' and the step, 'by hand: ' before it for a final row."""
    row = RECOVERY[key]
    values.setdefault("first", FIRST_PY)
    return "Repair: " + ("by hand: " if row["final"] else "") + row["step"].format(**values)


NO_HOME = ("HOME is not set to an absolute folder. Repair: by hand: sign in normally (HOME set to your home "
           "folder), then start again")  # the no-sign-in-folder row's POSIX text (install/recovery.py), pre-boot
# -- end of the recovery table ------------------------------------------------------------------------------
# FIRST02 (stage 3, C15; first.py prints it too): stage 4's decision 6 narrowed to systems but Windows and macOS
FIRST02 = "this computer is neither Windows nor macOS ({platform}). " + repair("not-windows")




def interpreter(folder: str | os.PathLike, *, windowless: bool = False) -> Path:
    """layout.interpreter before the boot (C1): python.exe or pythonw.exe; bin/python3.13 on a Mac."""
    if os.name == "nt":
        return Path(folder) / ("pythonw.exe" if windowless else "python.exe")
    return Path(folder).joinpath(*MAC_BINARY)


def python_flags() -> tuple[str, ...]:
    """layout.python_flags before the boot (C1): -I -B on Windows, -I -S -B on a Mac."""
    return WINDOWS_FLAGS if os.name == "nt" else POSIX_FLAGS


# -- before the boot: the standard library only ---------------------------------------------------------
def locate(file: str | os.PathLike = __file__) -> tuple[Path, Path | None]:
    """(the installed root, the version folder this file belongs to or None for the root's start.py)."""
    here = Path(os.path.abspath(file)).parent
    parts = here.parts
    if len(parts) >= 6 and [p.lower() for p in parts[-3:]] == ["skill", "scripts", "install"] \
            and parts[-5].lower() == "versions":
        return here.parents[4], here.parents[2]
    return here, None


def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _read_json(path: Path) -> Any:
    try:
        return json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        return None


def _version_name(value: Any) -> str | None:
    """value when it is a version folder's name (no / \\ : or .. can pass the pattern), else None."""
    return value if isinstance(value, str) and _VERSION_NAME.match(value) and ".." not in value else None


def _name(root: Path, key: str = "current") -> str | None:
    data = _read_json(root / CURRENT)
    return _version_name(data.get(key) if isinstance(data, dict) else None)


def boot_problems(version: Path) -> list[str]:
    """The boot modules of version (and their compiled copies) against its MANIFEST.json; [] is the proof."""
    data = _read_json(version / MANIFEST)
    files = data.get("files") if isinstance(data, dict) else None
    if not isinstance(files, dict):
        return [f"{version / MANIFEST}: it cannot be read"]
    scripts = version / "skill" / "scripts"
    problems = []
    for relative in BOOT_MODULES:
        candidates = [scripts / relative]
        cache = (scripts / relative).parent / "__pycache__"
        if cache.is_dir():
            stem = Path(relative).stem + "."
            candidates += sorted(item for item in cache.iterdir() if item.name.startswith(stem))
        for path in candidates:
            key = path.relative_to(version).as_posix()
            try:
                same = key in files and _sha256(path) == files[key]
            except OSError:
                same = False
            if not same:
                problems.append(f"{path}: it is missing, changed or not in the manifest")
    return problems


def boot(version: Path) -> None:
    """Import the boot modules from version once their bytes match its manifest; Refused otherwise."""
    problems = boot_problems(version)
    if problems:
        raise Refused(problems)
    scripts = str(version / "skill" / "scripts")
    for name in [name for name in sys.modules if name.split(".")[0] in BOOT_PACKAGES]:
        del sys.modules[name]
    sys.path[:] = [scripts] + [entry for entry in sys.path if os.path.normcase(entry) != os.path.normcase(scripts)]
    from admin_page import proof  # noqa: F401
    from install import layout, manifest, recovery, rollback, switch  # noqa: F401
    for module in (proof, layout, manifest, recovery, rollback, switch):
        if not os.path.normcase(os.path.abspath(module.__file__)).startswith(os.path.normcase(scripts) + os.sep):
            raise Refused([f"{module.__file__}: it was imported from outside {scripts}. "
                           f"{repair('not-isolated', root=version.parents[1])}"], state=False)


def python_folder(root: Path, name: str) -> Path | None:
    """The Python folder versions\\<name>\\MANIFEST.json names, with the standard library only (as
    switch.python_of reads it); None when the manifest or the name cannot be read."""
    data = _read_json(root / "versions" / name / MANIFEST)
    recorded = data.get("python") if isinstance(data, dict) else None
    python = recorded.get("name") if isinstance(recorded, dict) else None
    if isinstance(python, str) and python and not any(sep in python for sep in ("/", "\\", "..")):
        return root / "python" / python
    return None


def go_back_command(root: Path, previous: str) -> str:
    """Going back when current fails: previous's own Python on previous's own start.py (the root's is
    unverified). The standard library only, so a refusal before any boot can name it (review round 2
    finding 1)."""
    folder = python_folder(root, previous) or Path("")
    return f"{interpreter(folder)} {' '.join(python_flags())} {root.joinpath('versions', previous, *VERSION_START)} rollback"


def go_back_possible(root: Path, previous: str | None) -> bool:
    """Whether the go-back command can run at all: previous's folder and its Python folder exist."""
    if not previous or not (root / "versions" / previous).is_dir():
        return False
    python = python_folder(root, previous)
    return python is not None and interpreter(python).is_file()


def lock_held(root: Path) -> bool:
    """Whether another process holds install.lock now (an install, a rollback or first.py writing the root), with the
    standard library only, so a refusal before any boot can say so (review round 5, X11): the lock is tried and
    released at once, never waited for."""
    path = root / LOCK
    if not path.exists():
        return False
    try:
        with open(path, "a+b") as handle:
            if os.name == "nt":
                import msvcrt

                handle.seek(0)
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                except OSError:
                    return True
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                import fcntl

                try:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                except OSError:
                    return True
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    except OSError:
        return False
    return False


def state_row(root: Path, previous: str | None, *, previous_ok: bool | None = None, python_missing: bool = False) -> str:
    """The recovery table's row for a root whose current copy fails (review round 3, T2): versions-absent when
    versions\\ is gone whole (round 5, X2); previous-verifies when previous boots, verifies (previous_ok, found by
    the caller) and can be run; else python-folder-bad when the current copy's Python folder or python.exe is
    missing (review round 4, V4); else no-copy-starts, saying why previous is no way back (a previous that is gone
    or cannot run counts as tried); when current.json names nothing at all, install-running while another process
    holds install.lock (a switch may be writing it: round 5, X11), else current-json-unreadable."""
    if not (root / "versions").is_dir():
        return repair("versions-absent")
    if previous and go_back_possible(root, previous) and previous_ok:
        return repair("previous-verifies", previous=previous, command=go_back_command(root, previous))
    if python_missing:
        from install import recovery

        return recovery.repair("python-folder-bad", SELF)
    if previous:
        return repair("no-copy-starts", why=f"{previous} fails too, so nothing is there to go back to; ")
    if _name(root) is None:
        if lock_held(root):
            return repair("install-running")
        return repair("current-json-unreadable", root=root)
    return repair("no-copy-starts", why="nothing is there to go back to; ")


def _no_copy_starts(root: Path, tried: list[str]) -> str:
    """The first line of the refusal when no copy boots: what was tried. The row for the state follows it
    (_refuse_main), once previous has been booted or found failing."""
    return f"{root / CURRENT}: no installed copy can be started ({', '.join(tried) or 'none named'})"


def boot_version(root: Path, *, fallback: bool = False, previous_first: bool = False) -> Path:
    """The version folder the boot modules are taken from: the current one, else the journal's from or
    to (a crash mid-switch), then for status (fallback) the previous one, whichever boots first. For
    rollback (previous_first) the previous one comes before all of them, so going back runs previous's
    own boot modules whether or not current is intact (review round 2 finding 2)."""
    names = [_name(root)]
    journal = _read_json(root / JOURNAL)
    if isinstance(journal, dict):
        names += [_version_name(journal.get("from")), _version_name(journal.get("to"))]
    previous = _name(root, "previous")
    if previous_first:
        names.insert(0, previous)
    elif fallback:
        names.append(previous)
    tried = []
    for name in dict.fromkeys(names):  # each once, in this order
        if name and (root / "versions" / name).is_dir():
            if not boot_problems(root / "versions" / name):
                return root / "versions" / name
            tried.append(name)
    raise Refused([_no_copy_starts(root, tried)])


# -- after the boot -----------------------------------------------------------------------------------
def check_interpreter(root: str | os.PathLike, name: str, *, executable: str | None = None, flags: Any = None,
                      modules: Iterable[str] | None = None, script: Path | None = None,
                      running: str | os.PathLike | None = None, args: str = "") -> list[str]:
    """[] when this process runs on version name's own Python with -I and -B (-I, -S and -B on a Mac) and without
    site, and, when script and running are both given, when the running start.py is script (review round 3, T3: a
    rollback runs on previous's own start.py, never the root's); the repair names script (default the root's
    start.py) and args (for example ' rollback'). The work is switch.interpreter_problems (moved there in stage 3,
    so this file stays under 800 lines)."""
    from install import switch

    return switch.interpreter_problems(Path(root), name, executable=executable or sys.executable,
                                       flags=flags or sys.flags, modules=sys.modules if modules is None else modules,
                                       script=script or Path(root) / START, running=running if script else None,
                                       args=args)


def _walk(folder: Path) -> list[Path]:
    paths = [folder]
    for current, folders, files in os.walk(folder, followlinks=False):
        folders.sort()
        paths += [Path(current) / item for item in folders]
        paths += [Path(current) / item for item in sorted(files)]
    return paths


def layout_paths(root: Path) -> list[Path]:
    """The mirror (its folder, everything under refs, packed-refs when present, the objects folder), each
    clone folder with its .git, the data folder with its named files; not every object. Only what exists."""
    from install import layout

    paths: list[Path] = []
    mirror = root / layout.MIRROR
    if mirror.is_dir():
        paths.append(mirror)
        if (mirror / "refs").is_dir():
            paths += _walk(mirror / "refs")
        paths += [mirror / name for name in ("packed-refs", "objects") if (mirror / name).exists()]
    try:
        places = layout.paths(root)
    except layout.LayoutError:
        return paths
    for clone in (places.personal_clone, places.team_clone, places.relay_clone):
        if clone.is_dir():
            paths += [clone] + ([clone / ".git"] if (clone / ".git").is_dir() else [])
    if places.vault_data.is_dir():
        paths.append(places.vault_data)
        paths += [places.vault_data / name for name in layout.VAULT_DATA_FILES if (places.vault_data / name).is_file()]
    return paths


def proof_paths(root: Path, version: Path, python: Path) -> list[Path]:
    """Every path the start proves strictly: the root, its own files and folders, the version folder and
    the Python folder with everything in them (a file keeps its own access list on Windows), layout_paths."""
    paths = [root, root / "versions", root / "python"]
    paths += [root / item for item in (CURRENT, START, START_PREVIOUS, ROOT_MANIFEST) if (root / item).exists()]
    if (root / "config").is_dir():
        paths += _walk(root / "config")
    return paths + layout_paths(root) + _walk(version) + _walk(python)


def verify(root: str | os.PathLike, *, name: str | None = None) -> list[Any]:
    """One manifest.Problem (a line carrying its path and kind) per problem with the installed copy named
    (default: the current one); [] is the proof. No line names a repair: the caller's row does (rollback.root_row)."""
    from install import manifest, recovery, rollback, switch

    root = Path(root)
    current = name or _name(root)
    if not current:
        return [f"{root / CURRENT}: it is missing or names no version. {recovery.repair('current-json-unreadable', root=root)}"]
    version = root / "versions" / current
    if not version.is_dir() or current.endswith(".partial"):
        return [manifest.Problem(f"{version}: it does not exist", version, manifest.ABSENT)]
    try:
        python = switch.python_of(root, current)
    except switch.SwitchError as exc:
        return [str(exc)]
    problems = rollback.proved(proof_paths(root, version, python))
    if problems:  # a fetch or an atomic write replaces a file mid-proof: proved again, once
        problems = rollback.proved(proof_paths(root, version, python))
    problems += rollback.moved_absent(root)  # data\ or a clone the move built, gone (round 5, X2)
    problems += manifest.verify(version)
    problems += manifest.verify(python)
    if name is None:
        problems += switch.verify_root(root)
    if problems:
        return problems
    recorded = manifest.read(version)
    if recorded.get("python", {}).get("manifest") != manifest.sha256(python / MANIFEST):
        problems.append(manifest.Problem(f"{python / MANIFEST}: it is not the Python {current} was installed on",
                                         python / MANIFEST, manifest.CHANGED))
    own_start = version.joinpath(*VERSION_START)
    if recorded.get("start") != manifest.sha256(own_start):
        problems.append(manifest.Problem(f"{own_start}: it is not the start.py {current} recorded", own_start, manifest.CHANGED))
    if name is None and manifest.sha256(root / START) != recorded.get("start"):
        problems.append(manifest.Problem(f"{root / START}: it is not the start.py of {current}", root / START, manifest.CHANGED))
    from install import source  # verified above with the version folder

    ledger = _read_json(version / "skill" / "VERSION-LEDGER.json")
    if not isinstance(ledger, dict) or not current.startswith(f"{ledger.get('version')}-") \
            or ledger.get("fingerprint") != source.fingerprint(version / "skill"):
        problems.append(manifest.Problem(f"{version / 'skill'}: its files do not match its VERSION-LEDGER.json",
                                         version / "skill", manifest.CHANGED))
    return problems


def set_path(version: Path, python: Path) -> None:
    """sys.path: the version's skill\\scripts and site-packages, then the Python's own entries only."""
    base = os.path.normcase(str(python))
    own = [entry for entry in sys.path if entry and (os.path.normcase(os.path.abspath(entry)) == base
                                                    or os.path.normcase(os.path.abspath(entry)).startswith(base + os.sep))]
    sys.path[:] = [str(version / "skill" / "scripts"), str(version / "site-packages"), *own]


def _exec_path(git: str, tools: dict[str, str]) -> str | None:
    from admin_page import gitconfig

    code, out = gitconfig._run(git, ["--exec-path"], {**gitconfig.base_environment(tools),
                                                      "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"})
    return out.strip() if code == 0 and out.strip() else None


def admit_tools(root: str | os.PathLike, *, environ: dict[str, str] | None = None,
                tools: dict[str, str] | None = None) -> dict:
    """Prove git, gh, ssh, their folders and Git's exec path; write the admitted configuration into
    root\\runtime (only when it differs); check the mirror (bare) and every clone; admit the tools to
    child_process. The dict: tools, git_environment, gh_environment, runtime, exec_path, checked.
    Refused with every problem otherwise, before any git or gh child of the entry. The work is
    install/tools.py's (moved out in review round 4, L13); this name stays the one callers and tests use."""
    from install import tools as module

    return module.admit(root, SELF, environ=environ, tools=tools)


def run_entry(command: str, args: list[str]) -> int:
    """Run the entry's module as __main__ with sys.argv set to its own arguments; its exit code."""
    import runpy

    if command == "cli":
        name = args[0].removesuffix(".py") if args else ""
        if name not in CLI_COMMANDS:
            from install import recovery

            raise Refused([f"cli needs one of {', '.join(CLI_COMMANDS)}. "
                           f"{recovery.repair('cli-usage', root=locate()[0])}"], state=False)
        module, args = name, args[1:]
    else:
        module = ENTRY_MODULES[command]
    sys.argv = [f"{module.rpartition('.')[2]}.py", *args]
    try:
        if command == "tray":  # in this process: ending start.py tray ends the tray
            import vault_tray

            code = vault_tray.main(list(args))
            return code if isinstance(code, int) else 0
        runpy.run_module(module, run_name="__main__", alter_sys=False)
    except SystemExit as exc:
        code = exc.code
        return code if isinstance(code, int) else (0 if code is None else 1)
    return 0


# Building and confirming a new copy is install/rollback.py's (review round 3); first.py and tests use these names.
def self_check(root: Path | None = None) -> list[str]:
    from install import rollback
    return rollback.self_check(root)


def ask_typed(version: str, lines: Iterable[str], *, ask: Callable[[str], str] = input,
              say: Callable[[str], None] = print) -> bool:
    from install import rollback
    return rollback.ask_typed(version, lines, ask=ask, say=say)


def offer_lines(offer: Any) -> list[str]:
    from install import rollback
    return rollback.offer_lines(offer)


def build_version(root: Path, offer: Any, git_env: dict, python: Path, previous: Path | None) -> Path:
    from install import rollback
    return rollback.build_version(root, offer, git_env, python, previous)


def check_child(partial: Path, python: Path) -> list[str]:
    from install import rollback
    return rollback.check_child(partial, python)


@contextlib.contextmanager
def _locked(root: Path, timeout: float = 1.0):
    from secret_store.errors import SecretStoreError
    from secret_store.repo import repo_lock

    inner = repo_lock(root / LOCK, timeout=timeout)
    try:
        inner.__enter__()
    except SecretStoreError:
        raise Refused([f"{root / LOCK}: another install or rollback is running. {repair('install-running')}"],
                      state=False) from None
    try:
        yield
    finally:
        inner.__exit__(None, None, None)


def confirm_window(offer: Any, **options: Any) -> bool:
    from install import rollback
    return rollback.confirm_window(offer, **options)


def install(root: str | os.PathLike, git_env: dict, *, commit: str | None = None,
            confirm: Callable[[Any], bool] | None = None, say: Callable[[str], None] = print) -> str | None:
    """Under install.lock (a second install or rollback is refused at once): fetch, offer, confirm (by
    default install_confirm.ask), build, self-check and switch; the new version's name, or None when
    nothing newer is offered or the owner did not confirm. Refused names the step (install/rollback.py
    install_locked, moved there in review round 4, L13)."""
    from install import rollback

    with _locked(Path(root)):
        return rollback.install_locked(Path(root), SELF, git_env, commit=commit, confirm=confirm, say=say)


def rollback(root: str | os.PathLike, *, confirm: Callable[[Any], bool] | None = None,
             say: Callable[[str], None] = print, verified: bool = False, name: str | None = None) -> str | None:
    """Under install.lock (a second install or rollback is refused at once): go back to current.json's
    previous copy once it verifies (verified=True: main did, before setting the path to it; name is the
    copy it verified, and a previous read under the lock that differs is refused, review round 3 T5) and
    the owner types its version (by default install_confirm.ask, verb Go back, with the warning about newer
    store records); its name, or None when not confirmed. The current copy is not verified; a layout.json
    that is not the recorded one refuses (review round 4, V1). install/rollback.py rollback_locked."""
    from install import rollback

    with _locked(Path(root)):
        return rollback.rollback_locked(Path(root), SELF, confirm=confirm, say=say, verified=verified, name=name)


def _say_refusal(lines: list[str]) -> None:
    """To stderr; under pythonw (no stderr) appended to the tray's log (vault_agent_runtime.tray_log_path,
    rebuilt here with the standard library), the only trace of a failed start."""
    if sys.stderr is not None:
        for line in lines:
            print(line, file=sys.stderr)
        return
    import time

    stamp = f"{time.strftime('%Y-%m-%d %H:%M:%S')} pid={os.getpid()} start.py: "
    home, parts = (os.environ.get("USERPROFILE"), TRAY_LOG) if os.name == "nt" else (os.environ.get("HOME"), TRAY_LOG_POSIX)
    log = Path(home or str(Path.home())).joinpath(*parts)  # C8: on a Mac the agent's folder, as the LaunchAgent's log
    try:
        log.parent.mkdir(parents=True, exist_ok=True)
        with log.open("a", encoding="utf-8", newline="\n") as stream:
            stream.writelines(f"{stamp}{line.strip()}\n" for line in lines)
    except OSError:
        pass


def _refuse(problems: Iterable[str], root: Path | None = None, *, row: str | None = None) -> int:
    """Print the refusal: the problems, then one row of the recovery table for the state of root (T2: the
    row alone, never a go-back that fails). row is that line when the caller chose it; else, with a root,
    rollback.root_row chooses it from what fails (review round 4): rights-outside, layout-unproven, else
    state_row's previous-verifies, python-folder-bad or no-copy-starts."""
    problems = list(problems)
    lines = ["The credential skill does not start:"] + [f"  {line}" for line in problems]
    if row is None and root is not None:
        from install import rollback

        row = rollback.root_row(root, SELF, problems)
    if row is not None and not any(row in line for line in lines):
        lines.append(f"  {row}")
    _say_refusal(lines)
    return REFUSED


def _refuse_main(refused: Refused, root: Path, booted: bool) -> int:
    """main's refusal. When nothing was booted (current fails its boot), previous is booted first, so the
    refusal can verify it and name the way back (review round 2 finding 1); when previous fails too, is
    gone or cannot run, the row that says so is printed alone (review round 3, T2), or, when the journal
    left is a repair's, the pre-boot row that names first.py (review round 4, V8; the kind read here with the
    standard library). A refusal whose lines carry their own row (state=False) gets no row for the root's state."""
    if not refused.state:
        return _refuse(refused.problems, row="")
    if not booted:
        try:
            BOOT(boot_version(root, fallback=True))
        except Refused as fallback:  # its line says which copies were tried; previous is no way back
            lines = refused.problems + [line for line in fallback.problems if line not in refused.problems]
            journal = _read_json(root / JOURNAL)
            if isinstance(journal, dict) and journal.get("kind") == "repair":
                return _refuse(lines, row=repair("repair-journal-left"))
            return _refuse(lines, row=state_row(root, _name(root, "previous"), previous_ok=False))
    return _refuse(refused.problems, root if (root / CURRENT).exists() else None)


def check_root(root: Path) -> None:
    """Refused unless root is layout.root(os.environ), the root every reader of the installed copy uses."""
    from install import layout, recovery

    try:
        expected = layout.root(os.environ)
    except layout.LayoutError as exc:
        raise Refused([str(exc)], state=False) from None
    if os.path.normcase(os.path.abspath(str(root))) != os.path.normcase(os.path.abspath(str(expected))):
        raise Refused([f"{root}: this start.py is not in the installed root of this sign-in ({expected}). "
                       f"{recovery.repair('not-the-root', expected=expected / START)}"], state=False)


def recover_switch(root: Path) -> str | None:
    """switch.recover for the start: 'completed', 'reverted' or None; Refused when another process keeps
    install.lock, the proof fails or the journal is not one the switch wrote. A warning is said."""
    from install import switch

    try:
        return switch.recover(root, warn=lambda line: _say_refusal([f"Warning: {line}"]))
    except switch.InstallRunning as exc:
        raise Refused([f"{root / LOCK}: {exc}. {repair('install-running')}"], state=False) from None
    except switch.SwitchError as exc:
        raise Refused([str(exc)], state=False) from None  # the journal's own row (recovery.py) is in the line


# CONF04 (C15): the last line of an install --ask-now whose window could not be shown; vault_tray reads it as Later
NO_WINDOW, NO_WINDOW_REASON = ("No window could be shown ({reason}); the update is offered again tomorrow.",
                               "neither the update window nor the native dialog could be shown")
BOOT: Callable[[Path], None] = boot
RUN_ENTRY: Callable[[str, list[str]], int] = run_entry
SELF = sys.modules[__name__]  # this module, for install/rollback.py: the root's start.py runs as __main__


def main(argv: list[str] | None = None, *, root: str | os.PathLike | None = None) -> int:
    """The entry point; 0 or the entry's code, 2 with each problem and its repair when refused."""
    argv = list(sys.argv[1:] if argv is None else argv)
    first = FIRST02.format(platform=sys.platform) if (sys.platform, os.name == "nt") not in STARTED_ON else None
    first = first or (NO_HOME if os.name != "nt" and not os.path.isabs(os.environ.get("HOME") or "") else None)
    if first:  # FIRST02 on another system; on a Mac with no absolute HOME, NO_HOME before anything is written (E31)
        _say_refusal([first])
        return REFUSED
    former = os.umask(PRIVATE_UMASK) if os.name != "nt" else None  # C2, L12: nothing the start writes is open
    try:
        return _main(argv, root, former)
    finally:
        if former is not None:
            os.umask(former)


def _main(argv: list[str], root: str | os.PathLike | None, former: int | None) -> int:
    """main's work under the umask 077 (off Windows); former is restored before the entry runs and when main ends."""
    located, own = locate()
    root = Path(root) if root is not None else located
    if argv[:1] == ["--self-check"]:
        try:
            BOOT(own or boot_version(root))
        except Refused as refused:
            return _refuse(refused.problems)
        from install import rollback

        return rollback.self_check_main(root, own, SELF)
    if not argv or argv[0] not in COMMANDS:
        _say_refusal([f"usage: start.py {{{'|'.join(COMMANDS)}|--self-check}} [arguments]"])
        return REFUSED
    command, args = argv[0], argv[1:]
    order = {"fallback": command in BOOT_FALLBACK, "previous_first": command == "rollback"}
    booted = None  # the version whose boot modules are imported; None until BOOT has returned
    try:
        chosen = boot_version(root, **order)
        BOOT(chosen)
        booted = chosen
        check_root(root)
        from install import rollback

        if command == "status":
            return rollback.status(root, SELF)
        recovered = recover_switch(root)
        if recovered:
            _say_refusal([f"An unfinished switch was found and {recovered}."])
        chosen = boot_version(root, **order)
        if recovered or chosen != booted:  # another version is current now (an install finished): boot from it
            booted = None
            BOOT(chosen)
            booted = chosen
        from install import switch

        if command == "rollback":
            return rollback.go_back(root, SELF)
        from install import recovery

        current = _name(root)
        if not current:
            raise Refused([f"{root / CURRENT}: it names no version. "
                           f"{recovery.repair('current-json-unreadable', root=root)}"], state=False)
        problems = check_interpreter(root, current)
        if problems:  # a missing Python folder is a state of the root (V4): its row follows; a wrong start is not
            raise Refused(problems, state=any(getattr(line, "kind", None) == "absent" for line in problems))
        problems = verify(root)
        if problems:
            return _refuse(problems, root)
        set_path(root / "versions" / current, switch.python_of(root, current))
        admitted = admit_tools(root)
        if command in AUTOSTART_RETRIED:
            rollback.retry_autostart(root, SELF)
        if command == "install":
            ask_now = args[2:] == ["--ask-now"]  # 2.3.0: the update window, Install now or Later, shown here
            commit = args[1] if args[:1] == ["--commit"] and len(args) == (3 if ask_now else 2) else None
            if args and commit is None:
                raise Refused(["install takes no argument but --commit <full commit id> [--ask-now]"], state=False)
            answers: list[str] = []

            def now(offer: Any) -> bool:  # this process's own window: no flag stands in for the owner (review 3, H1)
                import install_confirm

                answers.append(install_confirm.ask_now(offer))
                return answers[-1] == "install"
            done = install(root, admitted["git_environment"], commit=commit, confirm=now if ask_now else None)
            if not done and answers[-1:] == ["later"]:
                import install_confirm

                _say_refusal([install_confirm.LATER])  # the last line agent_update reads, as a refusal's is
            elif not done and answers[-1:] == ["none"]:  # CONF04 (stage 3, N4): a window not shown is said, never silent
                _say_refusal([NO_WINDOW.format(reason=NO_WINDOW_REASON)])
            return 0 if done else UNCHANGED  # 0 only once the switch is made
        if former is not None:  # C2, L12: the entry writes with the person's own umask (a clone `join` makes, say)
            os.umask(former)
        return RUN_ENTRY(command, args)
    except Refused as refused:
        return _refuse_main(refused, root, booted is not None)


if __name__ == "__main__":
    sys.exit(main())
