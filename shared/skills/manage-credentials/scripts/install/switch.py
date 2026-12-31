"""The switch: the one journaled step that makes a version current (design credential-admin-stage-4.md 2
step 8, 4 and R2-7; review round 1 findings 1, 5 and 6).

apply(root, name) makes versions\\<name>.partial current; rollback(root) makes current.json's previous
current again; recover(root), which start.py runs first, completes or reverts a switch a crash left.
Every switch writes switch.json first (format, from, to, kind, steps, files) and removes it last. Each
step is recorded in the journal before it is taken, and every undo is idempotent, so a crash at any
point is undone whole by the steps recorded:

  backup         start.py, start.previous.py, ROOT-MANIFEST.json and current.json copied to switch-backup\\;
                 before the first file is moved the journal records, for each of them, "backed_up" with
                 the SHA-256 of its copy, or "absent" when it did not exist
  renamed        versions\\<name>.partial renamed to versions\\<name> (apply only)
  start          the root's start.py copied to start.previous.py, the version's
                 skill\\scripts\\install\\start.py copied to the root's start.py
  autostart      the Startup shortcut and the logon task rewritten to the version's pythonw.exe
                 (AUTOSTART); skipped when nothing was current (first.py rewrites it in its own step). On a
                 Mac the LaunchAgent plist is written instead (install/autostart_mac.py, stage 3 card C5)
  root-manifest  ROOT-MANIFEST.json over start.py, start.previous.py and config\\layout.json
  current        current.json replaced atomically: current the new name, previous the old current

recover completes a journal whose current step is recorded and whose current.json names the new
version (only the clean-up was left), and reverts any other in reverse order. It acts only under
install.lock, taken here (lock_held=False) when switch.json or switch-backup exists, or already held by
the caller (lock_held=True: start.install, start.rollback, first.py); a lock another process holds past
RECOVER_WAIT_SECONDS raises InstallRunning and nothing is reverted. Under the lock the root, the journal
and the backup folder are proved (admin_page.proof: owner and rights) and the journal is read again and
checked (journal_problems: format 1, known steps, version names of the versions\\ pattern without / \\ :
or .., file names from BACKED_UP only) before anything is acted on; a journal that fails is left as it
is, with the repair named. A revert restores every backed_up file only once every copy in switch-backup
matches its recorded digest (all or nothing), unlinks only the files recorded absent, and finishes by
removing the journal first and the backup after it; a backup folder without a journal is a finished
switch and is removed. A clean-up that fails once current.json is written leaves the switch made: apply
and rollback return, and the next start's recover completes it (review round 2 finding 10). During a
revert the version's install_vault_agent_login.ps1 runs only when it and the version's MANIFEST.json pass
the proof and the script's digest is the recorded one (autostart_problems; review round 2 finding 6); a
script that fails that, or a failure re-registering the autostart, does not stop the restores: the
version is written to the root's autostart-pending marker, which every agent and install start, and the
tray once its agent runs, retries (retry_autostart) and the tray reports; a switch whose autostart step
succeeds removes the marker. No link or junction is made anywhere. For a rollback the caller has
verified the previous copy as a start would (start.verify); a copy that fails verification is never made
current.
"""
from __future__ import annotations

import contextlib
import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Callable, Iterable, Iterator

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from install import layout, manifest  # noqa: E402

JOURNAL = "switch.json"
BACKUP = "switch-backup"
LOCK = "install.lock"
AUTOSTART_PENDING = "autostart-pending"
ROOT_MANIFEST = "ROOT-MANIFEST.json"
START, START_PREVIOUS = "start.py", "start.previous.py"
BACKED_UP = (START, START_PREVIOUS, ROOT_MANIFEST, layout.CURRENT)
ROOT_COVERED = (START, START_PREVIOUS, layout.LAYOUT.as_posix())
VERSION_START = Path("skill") / "scripts" / "install" / "start.py"
STEPS = ("backup", "aside", "renamed", "start", "autostart", "root-manifest", "current")
KINDS = ("install", "repair", "rollback")
FORMAT = 1
RECOVER_WAIT_SECONDS = 30.0
AUTOSTART_SCRIPT = Path("skill") / "scripts" / "install_vault_agent_login.ps1"  # inside a version folder
NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # as child_process.NO_WINDOW; the standard library only here
# versions\<version>-<commit12>: the one shape of a version folder's name (start.py keeps the same pattern)
VERSION_NAME = re.compile(r"^[0-9A-Za-z][0-9A-Za-z._+-]{0,80}-[0-9a-f]{12}$")
# A failing copy a repair moved aside: versions\<name>.aside.<stamp>, outside VERSION_NAME (no name ends in
# "-" and twelve hex digits after the stamp), so no start boots it; the tray keeps it ASIDE_KEPT_DAYS days.
ASIDE = ".aside."
ASIDE_NAME = re.compile(r"^[0-9A-Za-z][0-9A-Za-z._+-]{0,80}-[0-9a-f]{12}\.aside\.[0-9]{14}$")
ASIDE_KEPT_DAYS = 14


def _repair(key: str, **values: object) -> str:
    """The repair line of a row of the recovery table (install/recovery.py; a boot module like this one)."""
    from install import recovery

    return recovery.repair(key, **values)


def manual_repair() -> str:
    return _repair("journal-refused")


class SwitchError(Exception):
    """The switch cannot be made; the message names the step and the repair. Nothing is left half done."""


class InstallRunning(SwitchError):
    """Another process holds install.lock: an install or a rollback is running; recover does not act."""


class CheckFailed(SwitchError):
    """The check run once current.json was written refused the copy switched to, or raised: the switch was undone
    whole by the journal. problems holds the check's lines (or the exception, as one line), so the caller chooses
    the row for them (review round 5, X3)."""

    def __init__(self, to: str, problems: list, *, raised: bool = False) -> None:
        self.problems = list(problems)
        self.raised = raised
        why = "its check raised" if raised else "the copy switched to does not verify"
        super().__init__(f"the switch to {to} is undone: {why}: {'; '.join(str(line) for line in self.problems[:5])}")


def _autostart(root: Path, name: str) -> None:
    """Rewrite the Startup shortcut and the logon task to <the version's Python>\\pythonw.exe -I -B
    root\\start.py tray, by the version's own install_vault_agent_login.ps1 (packet 4D) with -PythonExe
    and -Root. On a Mac (stage 3, C5) the LaunchAgent plist is written by autostart_mac.write and nothing else:
    no child, no launchctl (the plist loads at the next login); its failure is LA01, a SwitchError."""
    if sys.platform == "darwin":
        from install import autostart_mac

        autostart_mac.write(root, name)
        return
    python = python_of(root, name)
    script = root / "versions" / name / "skill" / "scripts" / "install_vault_agent_login.ps1"
    system = Path(os.environ.get("SYSTEMROOT", r"C:\Windows"))
    powershell = system / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"
    done = subprocess.run([str(powershell), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass", "-File",
                           str(script), "-PythonExe", str(python / "pythonw.exe"), "-Root", str(root)],
                          capture_output=True, stdin=subprocess.DEVNULL, timeout=120, cwd=str(root),
                          creationflags=NO_WINDOW)  # under pythonw a child opens a console of its own otherwise
    if done.returncode != 0:
        raise SwitchError(f"the autostart could not be rewritten: {done.stderr.decode('utf-8', 'replace')[-400:]}")


# The autostart rewrite: replaced in tests; called with the root and the version name to start from.
AUTOSTART: Callable[[Path, str], None] = _autostart


def _write_json(path: Path, data: dict) -> None:
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", "utf-8", newline="\n")
    os.replace(temporary, path)


def _copy_atomic(source: Path, target: Path) -> None:
    temporary = target.with_name(target.name + ".tmp")
    shutil.copyfile(source, temporary)
    os.replace(temporary, target)


def current_name(root: str | os.PathLike, required: bool = False) -> str | None:
    try:
        data = json.loads((Path(root) / layout.CURRENT).read_text("utf-8"))
        value = data.get("current") if isinstance(data, dict) else None
    except (OSError, ValueError):
        value = None
    if required and not value:
        raise SwitchError(f"{Path(root) / layout.CURRENT} names no current version. "
                          f"{_repair('current-json-unreadable', root=Path(root))}")
    return value


def previous_name(root: str | os.PathLike) -> str | None:
    try:
        data = json.loads((Path(root) / layout.CURRENT).read_text("utf-8"))
        return data.get("previous") if isinstance(data, dict) else None
    except (OSError, ValueError):
        return None


def python_of(root: Path, name: str) -> Path:
    """The Python folder a version names in its MANIFEST.json."""
    try:
        python = manifest.read(root / "versions" / name).get("python", {}).get("name")
    except (OSError, ValueError, AttributeError):
        python = None
    if not python or any(sep in python for sep in ("/", "\\", "..")):
        raise SwitchError(f"versions\\{name}\\MANIFEST.json names no Python folder. {_repair('no-python-named', name=name)}")
    return root / "python" / python


def write_root_manifest(root: Path) -> Path:
    files = {relative: manifest.sha256(root / relative) for relative in ROOT_COVERED if (root / relative).is_file()}
    target = root / ROOT_MANIFEST
    _write_json(target, {"files": files, "format": manifest.FORMAT})
    return target


def verify_root(root: str | os.PathLike) -> list[manifest.Problem]:
    """ROOT-MANIFEST.json against start.py, start.previous.py and config\\layout.json; [] is the proof. Each
    Problem carries its path and kind (manifest.Problem); none names a repair, the caller's row does."""
    root = Path(root)
    try:
        recorded = json.loads((root / ROOT_MANIFEST).read_text("utf-8"))["files"]
    except (OSError, ValueError, KeyError, TypeError) as exc:
        return [manifest.Problem(f"{root / ROOT_MANIFEST}: it cannot be read ({exc})", root / ROOT_MANIFEST,
                                 manifest.MANIFEST_UNREADABLE)]
    problems = []
    for relative in ROOT_COVERED:
        path = root / relative
        if path.is_file() != (relative in recorded):
            kind = manifest.EXTRA if path.is_file() else manifest.MISSING
            problems.append(manifest.Problem(f"{path}: it is {'not in the manifest' if path.is_file() else 'missing'}",
                                             path, kind))
        elif path.is_file() and manifest.sha256(path) != recorded[relative]:
            problems.append(manifest.Problem(f"{path}: it has changed", path, manifest.CHANGED))
    return problems


def layout_problems(root: str | os.PathLike) -> list[manifest.Problem]:
    """The lines of verify_root about config\\layout.json (missing, changed, not recorded) or about
    ROOT-MANIFEST.json itself being unreadable: while one stands the pinned origin in layout.json is unproven
    and no URL is read from it (review round 4, V1: the layout-unproven row; first.py writes it again from a
    typed URL). Decided by each problem's path and kind, never by its text."""
    root = Path(root)
    layout_file = os.path.normcase(str(root / layout.LAYOUT))
    return [problem for problem in verify_root(root)
            if problem.kind == manifest.MANIFEST_UNREADABLE or os.path.normcase(str(problem.path)) == layout_file]


def journal_kind(root: str | os.PathLike) -> str | None:
    """The kind of the switch.json left in root (install, repair or rollback), or None; nothing is checked."""
    try:
        data = json.loads((Path(root) / JOURNAL).read_text("utf-8"))
    except (OSError, ValueError):
        return None
    kind = data.get("kind") if isinstance(data, dict) else None
    return kind if kind in KINDS else None


def go_back_command(root: Path, previous: str) -> str:
    """previous's own python.exe -I -B (bin/python3.13 -I -S -B on a Mac, C1) on previous's own start.py, rollback:
    the one command that goes back."""
    python = layout.interpreter(python_of(root, previous))
    return f"{python} {' '.join(layout.python_flags())} {root / 'versions' / previous / VERSION_START} rollback"


def interpreter_problems(root: Path, name: str, *, executable: str, flags: object, modules: Iterable[str],
                         script: Path, running: str | os.PathLike | None, args: str) -> list:
    """start.check_interpreter's work (stage 3 moved it here, start.py's line limit): [] when executable is version
    name's own Python (layout.interpreter, either form), flags hold -I and -B (and -S on a Mac: C1, so no .pth runs
    before the manifest is checked), running (when given) is script, and site is not among modules."""
    from install import recovery

    try:
        python = python_of(root, name)
    except SwitchError as exc:
        return [str(exc)]
    own = layout.interpreter(python)
    if not own.is_file():  # review round 4, V4: no python.exe to name; the state's row follows
        return [manifest.Problem(f"{python}: the Python folder of {name} is missing or has no {own.name}", python,
                                 manifest.ABSENT)]
    executable = os.path.normcase(os.path.abspath(executable))
    allowed = {os.path.normcase(str(layout.interpreter(python, windowless=w))) for w in (False, True)}
    line = recovery.repair("wrong-interpreter", python=own, script=script, args=args)
    problems = []
    if executable not in allowed:
        problems.append(f"{executable} is not the Python of {name} ({python}). {line}")
    if os.name == "nt" and (not flags.isolated or not flags.dont_write_bytecode):
        problems.append(f"this start lacks -I or -B. {line}")
    elif os.name != "nt" and (not flags.isolated or not flags.dont_write_bytecode or not flags.no_site):
        problems.append(f"this start lacks -I, -S or -B. {line}")
    if running is not None and os.path.normcase(os.path.abspath(running)) != os.path.normcase(os.path.abspath(script)):
        problems.append(f"{os.path.abspath(running)} is not the start.py of {name}. {line}")
    if "site" in set(modules):
        problems.append(f"site was imported at start, so a .pth file may have run: {python} has changed. "
                        f"{recovery.repair('python-folder-bad')}")
    return problems


# -- the lock -----------------------------------------------------------------------------------------
@contextlib.contextmanager
def hold_lock(root: Path, timeout: float) -> Iterator[None]:
    """install.lock, the same byte secret_store.repo.repo_lock locks, with the standard library only (the
    start runs this before anything but the boot modules is verified). InstallRunning when another
    process holds it past timeout."""
    path = root / LOCK
    handle = open(path, "a+b")
    deadline = time.monotonic() + timeout
    try:
        if os.name == "nt":
            import msvcrt

            while True:
                handle.seek(0)
                try:
                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                    break
                except OSError:
                    if time.monotonic() > deadline:
                        raise InstallRunning("an install is running; start again when it finishes") from None
                    time.sleep(0.05)
            try:
                yield
            finally:
                handle.seek(0)
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
        else:
            import fcntl

            while True:
                try:
                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError:
                    if time.monotonic() > deadline:
                        raise InstallRunning("an install is running; start again when it finishes") from None
                    time.sleep(0.05)
            try:
                yield
            finally:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)
    finally:
        handle.close()


# -- the journal --------------------------------------------------------------------------------------
def _record(root: Path, journal: dict, step: str) -> None:
    journal["steps"].append(step)
    _write_json(root / JOURNAL, journal)


def pending(root: str | os.PathLike) -> bool:
    """True when switch.json or switch-backup exists: a switch was left, finished or not."""
    return (Path(root) / JOURNAL).exists() or (Path(root) / BACKUP).exists()


def journal_problems(journal: object) -> list[str]:
    """One line per way the journal is not one this code wrote; [] when it may be acted on."""
    if not isinstance(journal, dict):
        return ["the journal is not an object"]
    problems = []
    if journal.get("format") != FORMAT:
        problems.append(f"its format is {journal.get('format')!r}, not {FORMAT}")
    if journal.get("kind") not in KINDS:
        problems.append(f"its kind is {journal.get('kind')!r}")
    steps = journal.get("steps")
    if not isinstance(steps, list) or any(step not in STEPS for step in steps):
        problems.append("its steps are not the steps of a switch")
    for key in ("from", "to"):
        name = journal.get(key)
        if key == "from" and name is None:
            continue
        if not isinstance(name, str) or not VERSION_NAME.match(name) or ".." in name:
            problems.append(f"its {key} is not a version name")
    aside = journal.get("aside")
    if aside is not None and (not isinstance(aside, str) or not ASIDE_NAME.match(aside) or ".." in aside):
        problems.append("its aside is not the name of a folder moved aside")
    files = journal.get("files")
    if not isinstance(files, dict):
        problems.append("its files are not an object")
    else:
        for name, entry in files.items():
            if name not in BACKED_UP:
                problems.append(f"{name!r} is not a root file the switch writes")
            elif not isinstance(entry, dict) or entry.get("state") not in ("absent", "backed_up"):
                problems.append(f"the state of {name} is not absent or backed_up")
            elif entry["state"] == "backed_up" and not re.fullmatch(r"[0-9a-f]{64}", str(entry.get("sha256"))):
                problems.append(f"{name} has no SHA-256")
    return problems


def _read_journal(root: Path) -> dict | None:
    """The journal as a dict ready to act on; None when there is none; SwitchError when it cannot be."""
    try:
        journal = json.loads((root / JOURNAL).read_text("utf-8"))
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as exc:
        raise SwitchError(f"{root / JOURNAL} cannot be read ({exc}). {manual_repair()}") from None
    problems = journal_problems(journal)
    if problems:
        raise SwitchError(f"{root / JOURNAL} is not acted on: {'; '.join(problems)}. {manual_repair()}")
    return journal


def _backup(root: Path, journal: dict) -> None:
    """Copy every root file the switch writes into switch-backup and record each as backed_up (with the
    copy's digest) or absent, before anything is moved."""
    backup = root / BACKUP
    shutil.rmtree(backup, ignore_errors=True)
    backup.mkdir()
    files = {}
    for name in BACKED_UP:
        if (root / name).is_file():
            shutil.copy2(root / name, backup / name)
            files[name] = {"sha256": manifest.sha256(backup / name), "state": "backed_up"}
        else:
            files[name] = {"state": "absent"}
    journal["files"] = files
    _write_json(root / JOURNAL, journal)


def _aside_name(root: Path, to: str) -> str:
    """versions\\<to>.aside.<stamp>, the stamp this second in local time; a second repair of the same copy
    within the same second (seen by tests/test_r4_v_recovery.py) takes the next free second, so the name is
    always one that does not exist yet and keeps the shape ASIDE_NAME and prune.aside_stamp read."""
    stamp = int(time.time())
    while True:
        name = f"{to}{ASIDE}{time.strftime('%Y%m%d%H%M%S', time.localtime(stamp))}"
        if not (root / "versions" / name).exists():
            return name
        stamp += 1


def _journal_left(root: Path, kind: str | None) -> str:
    """The row for a journal left behind: journal-left, or for a repair's journal (nothing may boot after the
    failing copy was moved aside) the pre-boot row that names first.py (review round 4, V8)."""
    return _repair("repair-journal-left" if kind == "repair" else "journal-left", root=root)


def journal_row(root: str | os.PathLike) -> str:
    """The row for the switch.json left in root, by its kind (status prints it; review round 5, X4)."""
    return _journal_left(Path(root), journal_kind(root))


def _switch(root: Path, to: str, kind: str, check: Callable[[], list[str]] | None = None) -> None:
    """The journaled switch. install: versions\\<to>.partial becomes current. rollback: versions\\<to>, the
    previous copy, becomes current again; its autostart script runs only when autostart_problems lets it,
    else the marker is written and the switch goes on (review round 3, T4). repair: like install, but a
    versions\\<to> that exists (the failing copy of the same name) is first moved aside to
    versions\\<to>.aside.<stamp>, recorded in the journal so a crash moves it back, and previous stays what
    it was, never the failing copy (review round 3, T1); an autostart that fails writes the marker and the
    switch goes on, as a rollback's does (review round 4, V9); check, when given, runs once current.json is
    written and before the journal is removed, and a problem it returns reverts the whole switch by the
    journal (review round 4, V2: start.verify of the new copy)."""
    if (root / JOURNAL).exists():
        raise SwitchError(f"{root / JOURNAL} exists: a switch was left unfinished. {_journal_left(root, journal_kind(root))}")
    if not VERSION_NAME.match(to):
        raise SwitchError(f"{to} is not a version name. {_repair('not-a-version', root=root)}")
    final = root / "versions" / to
    source = root / "versions" / f"{to}.partial" if kind in ("install", "repair") else final
    if not source.is_dir():
        raise SwitchError(f"{source} does not exist. {_repair('not-a-version', root=root)}")
    if kind == "install" and final.exists():
        if to == previous_name(root):  # installed, gone back from, installed again: go back to it (round 4, V5)
            raise SwitchError(f"{final} exists already and is the previous copy. "
                              f"{_repair('version-exists-previous', root=root, name=to, command=go_back_command(root, to))}")
        raise SwitchError(f"{final} exists already. {_repair('version-exists', root=root, name=to)}")
    if not (source / VERSION_START).is_file():
        raise SwitchError(f"{source / VERSION_START} does not exist. {_repair('not-a-version', root=root)}")
    old = current_name(root)
    journal = {"files": {}, "format": FORMAT, "from": old, "kind": kind, "steps": [], "to": to}
    aside = _aside_name(root, to) if kind == "repair" and final.exists() else None
    if aside:
        journal["aside"] = aside
    if kind == "repair":
        kept = previous_name(root)
        previous = kept if isinstance(kept, str) and kept and kept != to and VERSION_NAME.match(kept) else None
    else:
        previous = old
    _write_json(root / JOURNAL, journal)
    try:
        _record(root, journal, "backup")
        _backup(root, journal)
        if aside:
            _record(root, journal, "aside")
            try:
                os.rename(final, root / "versions" / aside)
            except PermissionError as exc:
                raise SwitchError(f"{final} cannot be moved aside ({exc.strerror}). {_repair('tray-running')}") from None
        if kind in ("install", "repair"):
            _record(root, journal, "renamed")
            os.rename(source, final)
        _record(root, journal, "start")
        if (root / START).is_file():
            _copy_atomic(root / START, root / START_PREVIOUS)
        _copy_atomic(final / VERSION_START, root / START)
        if old or kind == "repair":
            _record(root, journal, "autostart")
            python_of(root, to)
            problems = autostart_problems(root, to) if kind == "rollback" else []
            if problems:  # a previous nobody verified since: the marker, retried later; the switch goes on
                mark_autostart_pending(root, to, "; ".join(problems))
            else:
                _autostart_or_mark(root, to, kind)
        _record(root, journal, "root-manifest")
        write_root_manifest(root)
        _record(root, journal, "current")
        _write_json(root / layout.CURRENT, {"current": to, "previous": previous})
        if check is not None:
            try:
                problems = check()
            except Exception as exc:  # noqa: BLE001 - a check that raises undoes the switch as a failing one does (X3)
                raise CheckFailed(to, [f"{type(exc).__name__}: {exc}"], raised=True) from exc
            if problems:
                raise CheckFailed(to, problems)
    except BaseException as exc:
        try:
            _revert(root, journal)
        except Exception as undo:  # the journal stays; the next start reverts it
            row = _repair("repair-journal-left", root=root) if kind == "repair" else _repair("switch-undo-failed", root=root)
            raise SwitchError(f"the switch to {to} failed ({exc}) and could not be undone ({undo}). {row}") from exc
        if isinstance(exc, SwitchError):
            raise
        if isinstance(exc, Exception):
            raise SwitchError(f"the switch to {to} failed at {journal['steps'][-1]} ({exc}); nothing changed") from exc
        raise
    try:
        _finish(root)
    except OSError:
        pass  # the switch is made (current.json is written): the next start's recover completes the clean-up
    _write_launcher(root)


def _write_launcher(root: Path) -> None:
    """brain-vault.cmd for the copy now current (plan credential-one-command-join-stage1-plan.md 1). The switch is
    made already: a launcher that cannot be written leaves it stale, and brain-vault check --fix writes it."""
    from install import launcher

    try:
        launcher.write(root)
    except (SwitchError, OSError, UnicodeError):
        pass


def _autostart_or_mark(root: Path, to: str, kind: str) -> None:
    """AUTOSTART for the version switched to; an install's failure undoes the install (raised), a repair's
    writes the marker and the switch goes on (review round 4, V9), as a rollback's failing script does."""
    try:
        AUTOSTART(root, to)
    except Exception as exc:  # noqa: BLE001 - the marker names it; the next start or the tray retries
        if kind != "repair":
            raise
        mark_autostart_pending(root, to, f"{type(exc).__name__}: {exc}")
        return
    (root / AUTOSTART_PENDING).unlink(missing_ok=True)  # the autostart is right now: no retry owed


def _finish(root: Path) -> None:
    """The journal first, then the backup: a backup without a journal is a finished switch, never a reason
    to restore anything."""
    (root / JOURNAL).unlink(missing_ok=True)
    shutil.rmtree(root / BACKUP, ignore_errors=True)


def _backup_problems(root: Path, files: dict) -> list[str]:
    """Every backed_up file whose copy is missing from switch-backup or differs from its recorded digest."""
    problems = []
    for name, entry in files.items():
        if entry.get("state") != "backed_up":
            continue
        copy = root / BACKUP / name
        if not copy.is_file():
            problems.append(f"{copy} is missing, so {root / name} is left as it is")
        elif manifest.sha256(copy) != entry["sha256"]:
            problems.append(f"{copy} does not match the digest the journal recorded, so {root / name} is left as it is")
    return problems


def _revert(root: Path, journal: dict) -> list[str]:
    """Undo every recorded step in reverse order; each undo is idempotent. Restores all or nothing: a
    backup copy that is missing or changed stops the revert before the first restore (SwitchError, the
    journal kept). The warnings returned name an autostart that could not be re-registered."""
    backup = root / BACKUP
    to, old, steps = journal.get("to"), journal.get("from"), list(journal.get("steps", []))
    files = journal.get("files") or {}
    problems = _backup_problems(root, files)
    if problems:
        raise SwitchError(f"the switch to {to} cannot be undone: {'; '.join(problems)}. {manual_repair()}")
    warnings = []

    def restore(name: str) -> None:
        state = files.get(name, {}).get("state")
        if state == "backed_up":
            _copy_atomic(backup / name, root / name)
        elif state == "absent" and (root / name).exists():
            (root / name).unlink()
    for step in reversed(steps):
        if step == "current":
            restore(layout.CURRENT)
        elif step == "root-manifest":
            restore(ROOT_MANIFEST)
        elif step == "autostart" and old:
            (root / AUTOSTART_PENDING).unlink(missing_ok=True)  # a marker the step wrote for `to` is void now
            try:
                problems = autostart_problems(root, old)
                if problems:
                    raise SwitchError("; ".join(problems))
                AUTOSTART(root, old)
            except Exception as exc:  # noqa: BLE001 - the restores go on; the next start retries it
                warnings.append(mark_autostart_pending(root, old, f"{type(exc).__name__}: {exc}"))
        elif step == "start":
            restore(START_PREVIOUS)
            restore(START)
        elif step == "renamed" and to:
            final, partial = root / "versions" / to, root / "versions" / f"{to}.partial"
            if final.is_dir() and not partial.exists():
                os.rename(final, partial)
        elif step == "aside" and to and journal.get("aside"):  # after renamed is undone: the folder is free again
            final, aside = root / "versions" / to, root / "versions" / journal["aside"]
            if aside.is_dir() and not final.exists():
                os.rename(aside, final)
    _finish(root)
    return warnings


# -- the autostart marker ---------------------------------------------------------------------------
def autostart_problems(root: Path, name: str) -> list[str]:
    """Why versions\\<name>'s install_vault_agent_login.ps1 may not run yet: the script or the version's
    MANIFEST.json fails the proof (owner and rights), or the script's digest is not the one the manifest
    records. A revert runs the script of a version nobody has verified (review round 2 finding 6), so
    this check stands in for the verification; [] lets it run. [] off Windows: no script of the version runs there
    (the plist is written from the version's MANIFEST.json alone, stage 3 C5)."""
    if os.name != "nt":
        return []
    from admin_page import proof

    version = root / "versions" / name
    script = version / AUTOSTART_SCRIPT
    missing = [f"{script}: it is missing, changed or not in the manifest, so it does not run"]
    try:
        recorded = manifest.read(version)["files"].get(AUTOSTART_SCRIPT.as_posix())
    except (OSError, ValueError):
        return missing
    if recorded is None or not script.is_file():
        return missing
    problems = proof.prove([script, version / manifest.NAME])
    if problems:
        return problems
    return [] if manifest.sha256(script) == recorded else missing


def mark_autostart_pending(root: Path, name: str, why: str) -> str:
    """Write the root's autostart-pending marker (the version whose autostart failed and why); the warning."""
    _write_json(root / AUTOSTART_PENDING, {"version": name, "why": why[:400]})
    return (f"the autostart could not be re-registered for {name} ({why[:200]}); the next start of the tray, "
            f"the agent or an install retries it ({root / AUTOSTART_PENDING})")


def autostart_pending(root: str | os.PathLike) -> bool:
    return (Path(root) / AUTOSTART_PENDING).is_file()


def retry_autostart(root: str | os.PathLike) -> str | None:
    """Under install.lock, held by the caller: when the marker exists, register the autostart for the
    current version and remove the marker; 'retried' on success, a warning line on failure, None
    when there was nothing to do."""
    root = Path(root)
    if not autostart_pending(root):
        return None
    name = current_name(root)
    if not name:
        return f"{root / AUTOSTART_PENDING} stays: current.json names no version"
    try:
        python_of(root, name)
        AUTOSTART(root, name)
    except Exception as exc:  # noqa: BLE001 - reported, retried at the next start
        return mark_autostart_pending(root, name, f"{type(exc).__name__}: {exc}")
    (root / AUTOSTART_PENDING).unlink(missing_ok=True)
    return "retried"


# -- the published operations ------------------------------------------------------------------------
def apply(root: str | os.PathLike, name: str) -> None:
    """Make versions\\<name>.partial the current version (SwitchError, nothing changed, on failure)."""
    _switch(Path(root), name, "install")


def repair(root: str | os.PathLike, name: str, *, check: Callable[[], list[str]] | None = None) -> str | None:
    """Make versions\\<name>.partial current in place of a failing copy (review round 3, T1): a
    versions\\<name> that exists is moved aside (journaled, so a crash moves it back), previous stays what
    it was; check (start.verify of the root, first.py's) runs before the journal is removed and a problem
    reverts the switch whole (review round 4, V2). The aside folder's name, or None when nothing was in the way."""
    root = Path(root)
    _switch(root, name, "repair", check)
    folders = sorted(item.name for item in (root / "versions").iterdir() if item.name.startswith(f"{name}{ASIDE}"))
    return folders[-1] if folders else None


def rollback(root: str | os.PathLike) -> str:
    """Make current.json's previous current again and the current its previous; the name now current."""
    root = Path(root)
    previous = previous_name(root)
    if not previous:
        raise SwitchError(f"current.json names no previous version. {_repair('no-previous')}")
    _switch(root, previous, "rollback")
    return previous


def _prove(root: Path) -> None:
    """The root, the journal and the backup folder proved (owner and rights) before the journal is read."""
    from admin_page import proof

    paths = [root] + [root / name for name in (JOURNAL, BACKUP) if (root / name).exists()]
    problems = proof.prove(paths)
    if problems:
        raise SwitchError(f"{root / JOURNAL} is not acted on: " + "; ".join(problems) + f". {manual_repair()}")


def recover(root: str | os.PathLike, *, lock_held: bool = False,
            warn: Callable[[str], None] | None = None) -> str | None:
    """Complete or revert a switch a crash left: 'completed', 'reverted', or None when there was none.
    Under install.lock (taken here unless lock_held; InstallRunning when another process keeps it past
    RECOVER_WAIT_SECONDS), after the proof and the journal check; warn receives each warning (the
    autostart that could not be re-registered)."""
    root = Path(root)
    if not pending(root):
        return None
    with (contextlib.nullcontext() if lock_held else hold_lock(root, RECOVER_WAIT_SECONDS)):
        _prove(root)
        journal = _read_journal(root)  # read again, under the lock
        if journal is None:
            shutil.rmtree(root / BACKUP, ignore_errors=True)  # a finished switch left its backup
            return None
        if journal["steps"] and journal["steps"][-1] == "current" and current_name(root) == journal.get("to"):
            _write_launcher(root)  # the crash may have come before it
            try:
                _finish(root)
            except OSError as exc:  # the switch stands; the clean-up is tried again at the next start
                if warn is not None:
                    warn(f"the finished switch's {JOURNAL} could not be removed ({exc}); the next start removes it")
            return "completed"
        for warning in _revert(root, journal):
            if warn is not None:
                warn(warning)
        return "reverted"
