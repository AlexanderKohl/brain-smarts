"""The one-time install from the checkout (design credential-admin-stage-4.md 5, step 1; packet 4B).

  python shared\\skills\\manage-credentials\\scripts\\install\\first.py --repository <name> [--origin <url>]

The only time checkout code installs. In this order, and refusing on the first problem:

  1. Windows or macOS (stage 3: FIRST02 elsewhere; on a Mac CPython 3.13, FIRST01, and the umask 077 until the tray
     starts); the brain root is the folder above this skill holding CONTRACT.md.
  2. Before any other module of the skill is imported (admin_page.proof is standard library only):
     proof.prove over the interpreter and its folders, the skill folder and every folder and file
     under its scripts, the brain root and its .git, secret-store.json, OWNER.md, and each of the
     three clones (brain-secrets, brain-team-secrets, brain-team-relay) with its .git and .git\\config.
     A rerun of a pending migration takes the clones from the root's migration.json (the root and the
     file proved before they are read), not from the configuration, which `retired` has emptied.
     The precondition is that the lists on C:\\dev and below are closed (Users read only). On a Mac: real_paths of the
     interpreter, and the admin-group rule for it and the checkout, never for the clones (C2, H1, N6).
  3. The installed root is made with its list (acl.protect), the tools are admitted (start.admit_tools,
     whose configuration goes to root\\runtime), and each old clone is checked: its .git\\config by
     gitconfig.check_clone, then refused when it holds a change not committed or a commit no branch of
     its origin holds (nothing has moved yet).
  4. The origin URL, https://github.com/<github_account of OWNER.md>/<repository>.git or --origin, is
     shown and typed back; it is pinned in config\\layout.json.
  5. The private Python (pycopy, from this interpreter's installation; on a Mac pyfetch's pinned build, or the file
     --python-archive names), the tools' folders recorded in runtime/tool-path off Windows, the mirror (git init --bare and
     the fetch by refspec) and the offer at the mirror's origin/main (the checkout's HEAD is not
     consulted: an unpushed change is not installed).
  6. The commit, its fingerprint and the files are shown; the owner types the version. Nothing of the
     fetched commit is built or run before that (review round 1, finding 3): a wrong or empty answer
     stops with nothing installed and no partial folder. Then the export, the locked dependencies, the
     manifest and the new copy's own --self-check (start.build_version and start.check_child).
  7. The migration move (install/migrate.py, design 5 step 2): the clones, the configuration and the
     vault data are moved into the root while the running agent is fenced, verified, and only then is
     config\\layout.json written. The vault data comes from the folder PORTABLE_VAULT_PATH names while that
     variable is set (old_places says so, naming it and the default folder; review round 4, W2), else from
     the default folder; once config\\layout.json is recorded, a rerun whose clones or vault folder differ
     from the record is refused by migrate.begin with the final row move-places-differ (W1).
  8. switch.apply writes start.py, ROOT-MANIFEST.json (over layout.json) and current.json.
  9. migrate.finish: the old tray is quit and what its agent wrote since the fenced copy is carried over
     under the fence, with the clone check of step 3 run again and each old clone's head checked as an
     ancestor of the new clone's; the checkout's secret-store.json is retired, the autostart points at
     start.py tray (step 3), start.py tray is started and checked (step 4), and the closing lines say what
     the owner may relax and which old places to delete after a week (step 5).

Steps 3 to 9 run under install.lock; before anything else under it, switch.recover(root, lock_held=True)
completes or reverts a switch a crash left (one inside step 8 would leave a journal no start boots past).
Every step of the move is journaled (migration.json in the root):
first.py run again after a crash resumes it, before the switch by building the copy again and moving
what is not yet moved, after it by finishing what is left. Nothing on C:\\dev is removed. Returns 0, or 2
with each problem and its repair.

The repair install (review round 3, packet T1; narrowed in round 4): once installed, first.py runs again
whenever start.verify refuses the current copy and no previous copy verifies on its own Python, or
config\\layout.json is not the one ROOT-MANIFEST.json records (repair_needed, decided under install.lock
after switch.recover). It repairs only what a rebuild repairs: the version folder, the private Python
folder (moved aside and copied again when it fails its manifest or is missing) and the root files the
switch writes. A path outside those failing the proof of rights is the final row rights-outside, naming
the path and the icacls line, and nothing is built; a whole version folder with no current.json is the
final row current-json-absent, printing the current.json to write. The origin comes from
config\\layout.json (the pin stays) unless that file is unproven: then, as the first install did, the URL
is shown and typed back and layout.json is written again from the constant places (no URL is ever read
from the failing file), and the repair switch records it in ROOT-MANIFEST.json. The old-clone check is
skipped once the migration is finished (the checkout's configuration is retired by then); the installed
version and commit itself is allowed (source.offer(repair=True)), built and confirmed first (the typed
version, as step 6), the tray of the failing copy quits (migrate.stop_tray), then switch.repair moves the
failing folder aside to versions\\<name>.aside.<stamp> (journaled, so a crash moves it back; the tray keeps
it fourteen days), leaves previous as it was, runs start.verify on the new copy before its journal goes and
reverts unless it passes, writes the autostart marker when the autostart fails (the "Repaired" line then
names the one-time tray command), finishes a migration still pending as above and starts the tray. Every
refusal here takes its text from the recovery table (install/recovery.py with start.RECOVERY).

Review round 5 (X1 to X11) ordered the repair install: python\\ and versions\\ are created before decide_repair
classifies (both are rebuilt anyway); decide_repair answers an unreadable current.json as an absent one
(current-json-absent, or current-json-no-copy when no whole copy exists), config\\ gone whole with config-absent,
a path outside the version and Python folders failing the proof or gone with the outside rows of
install/rollback.py (rights-outside naming the trustee, rights-owner, rights-link, data-absent, clone-absent; the
rows first.py itself runs, versions-absent, python-folder-bad and start-absent, are repaired, not printed), and a
current copy that fails while previous verifies with start.py's go-back row. On an installed root whose layout is
unproven the URL is typed and config\\layout.json written before the tools are admitted, which read it. For a
first install the recorded places are compared (migrate.check_places) before the Python copy, the fetch and the
build. A repair undone by start.verify of the new copy prints the outside row or the final row
rebuilt-copy-fails. PORTABLE_VAULT_PATH naming a file other than credentials.vault is refused.

Review round 7 (Z1): once migration.json holds `launched` the migration is over. settled_places answers None (the root
and the journal proved first): no old place is read or proved, clone_problems never runs, PORTABLE_VAULT_PATH is only
named. A first install over such a root (current-json-no-copy's step) has the URL typed back, writes config\\layout.json
from it and the constant places before the fetch, builds and switches the version and runs migrate.finish(again=True);
migrate.plan, check_places and move are never called. With no migration.json at all, files in data\\ or a clone in
clones\\ refuse a first install with layout-before-data whatever else exists (migrate.first_install_guard).
"""
from __future__ import annotations

import argparse
import os
import re
import shlex
import sys
import time
from pathlib import Path
from typing import Any, Callable, Iterable

HERE = Path(os.path.abspath(__file__)).parent
SCRIPTS = HERE.parent
SKILL = SCRIPTS.parent
if __package__ in (None, ""):
    sys.path.insert(0, str(SCRIPTS))
CONFIG_RELATIVE = Path("memory") / "skills" / "manage-credentials" / "config" / "secret-store.json"
OWNER_RELATIVE = Path("memory") / "OWNER.md"
CLONE_NAMES = ("personal_clone", "relay_clone", "team_clone")
REFUSED = 2


class Refused(Exception):
    def __init__(self, problems: Iterable[str]) -> None:
        self.problems = [str(line) for line in problems]
        super().__init__("\n".join(self.problems))


def _repair(key: str, **values: Any) -> str:
    """A row of the recovery table (install/recovery.py and start.RECOVERY: both standard library only at
    import, as admin_page.proof is, so a refusal before the proof may name its row)."""
    from install import recovery, start

    return recovery.repair(key, start, **values)


# -- before any import of the skill: the standard library only -------------------------------------------
def find_brain_root(start: Path = SKILL) -> Path | None:
    for candidate in [start, *start.parents]:
        if (candidate / "CONTRACT.md").is_file():
            return candidate
    return None


def _owner_value(brain_root: Path, key: str) -> str | None:
    try:
        text = (brain_root / OWNER_RELATIVE).read_text("utf-8")
    except OSError:
        return None
    match = re.search(rf"^{re.escape(key)}:\s*(\S.*?)\s*$", text, re.M)
    return match.group(1).strip("'\"") if match else None


def old_places(brain_root: Path, say: Callable[[str], None] = print) -> dict[str, Path]:
    """The 1.0.0 places: secret-store.json and the three clones, as store_ops.load_config and
    team_relay.document.clone_path find them (the configuration's keys, else beside the project
    repositories); and, while PORTABLE_VAULT_PATH is set (review round 4, W2), vault_data: the folder of the
    vault it names, proved like the others and moved instead of the default folder (said, naming both). The
    installed copy refuses the variable (round 3, U4), so the owner removes it once the move is finished."""
    import json

    config = brain_root / CONFIG_RELATIVE
    data: Any = {}
    if config.is_file():
        try:
            data = json.loads(config.read_text("utf-8"))
        except (OSError, ValueError):
            raise Refused([f"{config}: it cannot be read as JSON. {_repair('config-unreadable')}"]) from None
        if not isinstance(data, dict):
            raise Refused([f"{config}: it is not a JSON object. {_repair('config-unreadable')}"])
    repos = Path(_owner_value(brain_root, "project_repos_root") or brain_root.parent)
    places = {"config": config,
              "personal_clone": Path(data.get("personal_clone") or repos / "brain-secrets"),
              "relay_clone": repos / "brain-team-relay",
              "team_clone": Path(data.get("team_clone") or repos / "brain-team-secrets")}
    folder = variable_vault_folder(brain_root)
    if folder is not None:
        places["vault_data"] = folder
        from install import migrate

        say(f"{migrate.VAULT_PATH_VARIABLE} is set: the vault data is moved from {folder}, not from the default "
            f"{migrate.old_vault_folder(brain_root)}. The installed copy refuses the variable; remove it once the move "
            "is finished.")
    return places


VAULT_FILE = "credentials.vault"  # the one file name the move copies from the variable's folder


def variable_vault_folder(brain_root: Path) -> Path | None:
    """The folder of the vault PORTABLE_VAULT_PATH names (relative to the working folder, as portable_vault read it
    before an install), or None when the variable is not set. brain_root is not consulted: the default folder
    (migrate.old_vault_folder) decides only then. A variable naming a file other than credentials.vault (the name
    compared case folded) is refused, naming it: only a file of that name is moved (review round 5, X5)."""
    from install import migrate, recovery

    value = os.environ.get(migrate.VAULT_PATH_VARIABLE)
    if not value:
        return None
    path = Path(os.path.abspath(value))
    if path.name.casefold() != VAULT_FILE:
        raise Refused([f"{migrate.VAULT_PATH_VARIABLE} names {path}, not a file called {VAULT_FILE}. "
                       f"{_repair('vault-variable-other-file', name=path.name, command=recovery.REMOVE_VAULT_VARIABLE)}"])
    return path.parent


def proof_paths(brain_root: Path, places: dict[str, Path] | None) -> list[Path]:
    """What step 2 proves: the interpreter, the skill and its scripts, the brain root and its .git, the
    configuration and owner files, and, when places are known, each clone with its .git and .git\\config
    (clone_paths; main proves them once the places are settled). Off Windows the interpreter's paths are their
    proof.real_paths (a Homebrew Python is a chain of links: C2)."""
    paths = [Path(sys.executable), Path(sys.executable).parent, Path(sys.base_prefix), Path(sys.base_exec_prefix)]
    if os.name != "nt":
        paths = [real for path in paths for real in load_proof().real_paths(path)]
    paths += [SKILL, SCRIPTS, *sorted(SKILL.glob("requirements*"))]  # the pins packages.py goes by, too
    for folder, folders, files in os.walk(SCRIPTS, followlinks=False):
        folders.sort()
        paths += [Path(folder) / name for name in folders]
        paths += [Path(folder) / name for name in sorted(files)]
    paths += [folder for folder in SKILL.parents if folder == brain_root or brain_root in folder.parents]
    paths += [brain_root / ".git"]
    for path in (brain_root / CONFIG_RELATIVE, brain_root / OWNER_RELATIVE):
        if path.is_file():
            paths.append(path)
    if places is not None:
        paths += clone_paths(places)
    return _unique(paths)


def clone_paths(places: dict[str, Path]) -> list[Path]:
    """Each old clone that exists, with its .git and .git\\config (and the configuration file places name); the
    vault folder and its credentials.vault when places name one (PORTABLE_VAULT_PATH: round 4, W2)."""
    paths = [places["config"]] if places["config"].is_file() else []
    for key in CLONE_NAMES:
        clone = places[key]
        if clone.exists():
            paths += [clone, clone / ".git", clone / ".git" / "config"]
    folder = places.get("vault_data")
    if folder is not None:
        paths += [path for path in (folder, folder / "credentials.vault") if path.exists()]
    return _unique(paths)


def _unique(paths: list[Path]) -> list[Path]:
    seen, unique = set(), []
    for path in paths:
        key = os.path.normcase(os.path.abspath(path))
        if key not in seen:
            seen.add(key)
            unique.append(path)
    return unique


def journal_places(file: Path) -> dict[str, Path]:
    """The old places a pending migration recorded in migration.json: migrate.journal_places (moved there in stage 3,
    so this file stays under 800 lines), its refusal raised as this module's."""
    from install import migrate

    try:
        return migrate.journal_places(file)
    except migrate.Refused as exc:
        raise Refused(exc.problems) from None


def load_proof() -> Any:
    """admin_page.proof (standard library only), imported from this checkout's scripts folder."""
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    from admin_page import proof

    return proof


# -- after the proof ----------------------------------------------------------------------------------
def clone_problems(places: dict[str, Path], git: str, env: dict) -> list[str]:
    """An old clone with a change not committed, or a commit no branch of its origin holds, refuses:
    the move (design 5 step 2) would lose it. Each clone's .git\\config is checked first."""
    import child_process
    from admin_page import gitconfig

    problems = []
    for key in CLONE_NAMES:
        clone = places[key]
        if not (clone / ".git").is_dir():
            continue
        try:
            gitconfig.check_clone(clone, git, env)
        except gitconfig.Refused as exc:
            problems.append(str(exc))
            continue

        def run(*args: str) -> tuple[int, str]:
            done = child_process.run([git, "-C", str(clone), *args], env=dict(env), capture_output=True,
                                     stdin=child_process.DEVNULL, timeout=120)
            return done.returncode, done.stdout.decode("utf-8", "replace")
        code, out = run("status", "--porcelain", "--untracked-files=all", "--ignore-submodules=none")
        if code != 0:
            problems.append(f"{clone}: git status failed. {_repair('clone-status-failed')}")
        elif out.strip():
            names = ", ".join(line[3:] for line in out.splitlines()[:5])
            problems.append(f"{clone}: it has changes not committed ({names}). {_repair('clone-dirty', clone=clone)}")
        code, out = run("rev-parse", "--verify", "--quiet", "HEAD")
        if code != 0:
            continue  # no commit yet: nothing to lose
        code, out = run("rev-list", "--count", "HEAD", "--not", "--remotes=origin")
        if code != 0 or not out.strip().isdigit():
            problems.append(f"{clone}: its commits cannot be compared with origin. {_repair('clone-compare-failed')}")
        elif int(out.strip()):
            code, log = run("log", "--format=%h %s", "-5", "HEAD", "--not", "--remotes=origin")
            problems.append(f"{clone}: {out.strip()} commit(s) are on no branch of origin "
                            f"({'; '.join(log.splitlines())}). {_repair('clone-ahead', clone=clone)}")
    return problems


def origin_url(brain_root: Path, repository: str | None, origin: str | None) -> str:
    if origin:
        return origin
    account = _owner_value(brain_root, "github_account")
    if not account or not repository:
        raise Refused([f"{brain_root / OWNER_RELATIVE}: no github_account, or no --repository given. "
                       f"{_repair('owner-no-account')}"])
    return f"https://github.com/{account}/{repository}.git"


def python_name() -> str:
    return ".".join(str(part) for part in sys.version_info[:3])


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description="Install the credential skill into its protected root, once.")
    parser.add_argument("--repository", default="brain-smarts", help="the brain's repository under OWNER.md's github_account")
    parser.add_argument("--expect", help="VERSION:FINGERPRINT an administrator's line pins; nothing is typed back then")
    parser.add_argument("--origin", help="the full origin URL instead (https, ssh or, for tests, file)")
    parser.add_argument("--fresh", action="store_true", help="a person with no vault yet (install/fresh.py); needs --commit")
    parser.add_argument("--commit", help="with --fresh: the full commit id to install, on the origin's main")
    parser.add_argument("--python-archive", help="on a Mac: the pinned Python's archive, already downloaded (C3)")
    return parser


def verify_problems(root: Path) -> list[Any]:
    """The lines start.verify refuses the current copy with ([] when it verifies, or before an install); a
    verification that cannot run at all is one line."""
    from install import layout, start

    if not layout.installed(root):
        return []
    try:
        return start.verify(root)
    except Exception as exc:  # noqa: BLE001 - a verification that cannot run at all is a failing copy
        return [f"{root}: the installed copy cannot be verified ({type(exc).__name__}: {exc})"]


def previous_verifies(root: Path) -> str | None:
    """The previous copy's name when it can run and verifies on its own Python (then start.py rollback is the way
    out), else None."""
    from install import start

    previous = start._name(root, "previous")
    if previous and start.go_back_possible(root, previous):
        try:
            if not start.verify(root, name=previous):
                return previous
        except Exception:  # noqa: BLE001 - previous cannot be verified: no way back
            pass
    return None


def repair_needed(root: Path, problems: list[Any] | None = None) -> list[Any]:
    """Why the installed copy needs the repair install (review round 3, T1; round 4, V1 and V4): the lines
    start.verify refuses the current copy with (problems, else verify_problems), when no previous copy verifies on
    its own Python either, or when config\\layout.json is unproven (a go-back would record it); [] when current
    verifies, or when previous does and the layout is proven (then start.py rollback is the way, and the table's
    row for that state says so: decide_repair prints it, round 5 X8). Called under install.lock, after
    switch.recover (V7)."""
    from install import switch

    problems = verify_problems(root) if problems is None else problems
    if not problems:
        return []
    if switch.layout_problems(root):
        return problems
    if previous_verifies(root):
        return []
    return problems


CURRENT_STATES = ("absent", "readable", "unreadable")


def current_json_state(root: Path) -> str:
    """Review round 5, X11: absent when current.json is not there; unreadable when it is there but is not JSON, not an
    object, or its current is not a version name; readable otherwise."""
    from install import layout, start

    if not (root / layout.CURRENT).exists():
        return "absent"
    return "readable" if start._name(root) else "unreadable"


def current_json_to_write(root: Path) -> str | None:
    """Review round 4, V5: the exact current.json to write by hand when the root holds a whole version folder
    (not .partial, not aside) and no readable current.json (absent, or present and unreadable: round 5, X11, the
    same answer for both); None when there is no such folder (a .partial alone lets a first install run again).
    The copy named is the newest whose recorded start.py is the root's and which verifies, when one does;
    previous is null, since nothing records it."""
    import json

    from install import manifest, start, switch

    def by_version(name: str) -> tuple:
        return tuple((0, int(part)) if part.isdigit() else (1, part) for part in name.rpartition("-")[0].split("."))
    versions = root / "versions"
    names = sorted((item.name for item in versions.iterdir() if item.is_dir() and switch.VERSION_NAME.match(item.name)),
                   key=by_version, reverse=True) if versions.is_dir() else []
    if not names or current_json_state(root) == "readable":
        return None

    def records_root_start(name: str) -> bool:
        try:
            return (root / start.START).is_file() and manifest.read(versions / name).get("start") == manifest.sha256(root / start.START)
        except (OSError, ValueError):
            return False

    def verifies(name: str) -> bool:
        try:
            return not start.verify(root, name=name)
        except Exception:  # noqa: BLE001 - a copy that cannot be verified does not verify
            return False
    candidates = [name for name in names if records_root_start(name)] or names
    chosen = next((name for name in candidates if verifies(name)), candidates[0])
    return json.dumps({"current": chosen, "previous": None})


def run(brain_root: Path, places: dict[str, Path] | None, args: argparse.Namespace, *,
        ask: Callable[[str], str] = input, say: Callable[[str], None] = print) -> int:
    """Steps 3 to 9, once the proof has passed; under install.lock from the moment the root exists. Whether
    the installed copy is repaired instead is decided under the lock, after switch.recover (install_and_move;
    review round 4, V7). places is None once the journal holds `launched` (settled_places; round 7, Z1)."""
    from install import acl, layout, start, tray_steps

    root = layout.root(os.environ)
    tray_steps.private_umask()  # off Windows (C2, L12): 077 for every write, the former restored as the tray starts
    try:
        root.mkdir(parents=True, exist_ok=True)
        try:
            acl.protect(root)
        except acl.AclError as exc:
            raise Refused([str(exc)]) from None
        with start._locked(root):  # a second first.py, install or rollback is refused at once
            return install_and_move(root, brain_root, places, args, ask=ask, say=say)
    except start.Refused as exc:
        raise Refused(exc.problems) from None
    finally:
        tray_steps.restore_umask()


def config_absent(root: Path) -> Path | None:
    """Review round 5, X1: config\\secret-store.json when it is gone from an installed root whose migration.json
    records the configuration copied and whose old configuration file still exists (retired, so it holds only
    enabled); None otherwise. The repair would otherwise succeed with an unconfigured store."""
    from install import layout, migrate

    target = root / "config" / "secret-store.json"
    if not layout.installed(root) or target.is_file() or not migrate.done(root, "config"):
        return None
    old = (migrate.journal(root) or {}).get("old") or {}
    config = old.get("config") if isinstance(old, dict) else None
    return target if isinstance(config, str) and Path(config).is_file() else None


def decide_repair(root: Path, say: Callable[[str], None]) -> list[str]:
    """Under install.lock, after recover_switch: the lines the repair install is needed for ([] for a first
    install or the finish of a move), or Refused with the row when no rebuild repairs the root: a whole version
    folder with no readable current.json (current-json-absent, V5 and X11), an unreadable current.json with no
    whole copy (current-json-no-copy, X11), config\\ gone whole (config-absent, X1), a path outside the version and
    Python folders failing the proof or gone (the outside rows, V2 and X2; an outside line wins over an inside
    one), a current copy that fails while previous verifies (start.py's go-back row, X8), or a copy that verifies
    with its migration finished (copy-installed)."""
    from install import layout, migrate, recovery, rollback, start

    content = current_json_to_write(root)
    if content is not None:
        raise Refused([f"{root / layout.CURRENT} is absent or cannot be read while versions\\ holds a whole copy. "
                       f"{_repair('current-json-absent', root=root, content=content)}"])
    if current_json_state(root) == "unreadable":
        raise Refused([f"{root / layout.CURRENT} cannot be read, and versions\\ holds no whole copy. "
                       f"{_repair('current-json-no-copy', root=root)}"])
    missing = config_absent(root)
    if missing is not None:
        raise Refused([f"{missing} is gone with config\\. {_repair('config-absent', path=missing)}"])
    problems = verify_problems(root)
    repairing = repair_needed(root, problems)
    found = rollback.outside_key_row(root, start, problems, previous_ok=previous_verifies(root) is not None)
    if found is not None and recovery.rows(start)[found[0]]["run_by"] != recovery.FIRST:  # a row first.py runs is run
        raise Refused([*rollback.outside_problems(root, start, problems), found[1]])
    if layout.installed(root) and not migrate.pending(root) and not repairing:
        if problems:  # X8: current fails and previous verifies; the go-back is the step, as start.py says
            raise Refused([*problems[:10], rollback.root_row(root, start, problems)])
        raise Refused([f"{root / layout.CURRENT} exists: the copy is installed and verifies. "
                       f"{_repair('copy-installed', root=root)}"])
    if repairing:
        say(f"The installed copy does not start, and no previous copy verifies; {root / layout.CURRENT} is repaired:")
        for line in repairing[:10]:
            say(f"  {line}")
    return repairing


RECOVERED = ("completed", "reverted")


def recover_switch(root: Path, say: Callable[[str], None]) -> None:
    """switch.recover under the install.lock this process holds: a switch a crash left is completed or
    reverted before anything is built; a journal recover will not act on refuses with its code."""
    from install import switch

    try:
        result = switch.recover(root, lock_held=True)
    except switch.SwitchError as exc:
        raise Refused([str(exc)]) from None
    if result in RECOVERED:
        say(f"A switch a former run left was {result} ({root / switch.JOURNAL}).")
    elif result is not None:
        raise Refused([f"{root / switch.JOURNAL}: the switch a former run left was not recovered ({result}). "
                       f"{_repair('journal-refused')}"])


def private_python(root: Path, say: Callable[[str], None], *, repairing: bool = False, archive: str | None = None) -> Path:
    """root\\python\\<this interpreter's version>, copied when absent. One that fails its manifest is moved
    aside (python\\<name>.aside.<stamp>, kept by the tray as a version's aside folder is) and copied again
    (review round 3, T1: a private Python failing its manifest is rebuilt, not refused). On a Mac (C3) the folder is
    python/<version>+<tag> of the pin for this chip, fetched by pyfetch (from archive when given), never copied."""
    import platform

    from install import manifest, pyfetch, switch

    try:
        python = root / "python" / (python_name() if os.name == "nt" else pyfetch.pin(platform.machine()).folder)
    except pyfetch.Refused as exc:
        raise Refused([str(exc)]) from None
    if python.exists():
        problems = manifest.verify(python)
        if not problems:
            return python
        aside = python.with_name(f"{python.name}{switch.ASIDE}{time.strftime('%Y%m%d%H%M%S')}")
        say(f"{python} fails its manifest and is moved aside to {aside.name}:")
        for line in problems[:5]:
            say(f"  {line}")
        try:
            os.rename(python, aside)
        except OSError as exc:
            raise Refused([f"{python}: it cannot be moved aside ({exc.strerror}). {_repair('tray-running')}"]) from None
    if os.name != "nt":
        try:
            return pyfetch.fetch(root, machine=platform.machine(), archive=archive, say=say)
        except pyfetch.Refused as exc:
            raise Refused([str(exc)]) from None
    from install import pycopy

    say(f"Copying Python {python_name()} from {sys.base_prefix} ...")
    try:
        pycopy.copy(sys.base_prefix, python)
    except pycopy.Refused as exc:
        raise Refused([str(exc)]) from None
    return python


def typed_url(brain_root: Path, args: argparse.Namespace, ask: Callable[[str], str], say: Callable[[str], None],
              why: str) -> str | None:
    """The origin URL (origin_url, checked), shown with why and typed back; None when it was not."""
    from install import layout

    url = origin_url(brain_root, args.repository, args.origin)
    try:
        layout.check_url(url)
    except layout.LayoutError as exc:
        raise Refused([str(exc)]) from None
    say(why.format(url=url))
    if not getattr(args, "expect", None) and ask("Type the URL back to pin it: ").strip() != url:
        say("Nothing installed.")
        return None
    return url


UNPROVEN_WHY = ("{file} is not the file ROOT-MANIFEST.json records (or is missing), so the pinned origin cannot be "
                "trusted. The repaired copy is fetched from {url}, and config\\layout.json is written again.")
LAUNCHED_WHY = ("{journal} holds `launched`: the migration is over, nothing of it runs again, and config\\layout.json is "
                "written again from the constant places. The installed copy is fetched from {url}.")


def install_and_move(root: Path, brain_root: Path, places: dict[str, Path] | None, args: argparse.Namespace, *,
                     ask: Callable[[str], str], say: Callable[[str], None]) -> int:
    """Under install.lock: a switch a crash left is completed or reverted, then decide_repair says whether
    this is a first install, the finish of a move, or the repair install of a root whose copy fails (the
    module docstring); then the tools, the old clones, and either the rest of a move a crash left after its
    switch, or the install (steps 4 to 6), the move (7), the switch (8) and the finish (9). places is None once the
    journal holds `launched` (round 7, Z1): no old place is read, and a first install then builds, switches and
    runs the finish again, with the layout written from the typed URL before the fetch."""
    from install import fresh, layout, migrate, mirror, source, start, switch, tools, tray_steps

    pins = getattr(args, "expect", None)
    recover_switch(root, say)
    for folder in ("python", "versions"):  # rebuilt anyway: created before decide_repair classifies (round 5, X2)
        (root / folder).mkdir(exist_ok=True)
    repairing = bool(decide_repair(root, say))
    launched = places is None
    if not repairing:
        try:  # round 8, AA1: a retired checkout configuration over a live one is refused first, then (round 7, Z1) held
            # data\ or clones\ with no journal, whatever else exists
            migrate.retired_source_guard(root, brain_root / CONFIG_RELATIVE)
            migrate.first_install_guard(root)
        except migrate.Refused as exc:
            raise Refused(exc.problems) from None
    unproven = repairing and bool(switch.layout_problems(root))
    relaunch = launched and not repairing and not layout.installed(root)
    url = None
    if unproven or relaunch:  # round 4, V1, and round 5, X1: on an installed root, after decide_repair's final rows and
        # before the tools are admitted (they read the layout): never a URL from the failing file; typed back as the
        # first install pins it, and config\layout.json is written again from the constant places and refspec
        why = UNPROVEN_WHY.replace("{file}", str(root / layout.LAYOUT)) if unproven else \
            LAUNCHED_WHY.replace("{journal}", str(root / migrate.JOURNAL))
        url = typed_url(brain_root, args, ask, say, why)
        if url is None:
            return REFUSED
        layout.write(root, url)  # the repair switch records it in ROOT-MANIFEST.json
    try:
        admitted = start.admit_tools(root)
    except start.Refused as exc:
        raise Refused(exc.problems) from None
    tools.record_tool_path(root, admitted["tools"])  # off Windows, once admitted (N10): the plist's PATH; nothing on Windows
    git_env = admitted["git_environment"]
    finished = migrate.journal(root) is not None and not migrate.pending(root)

    def check() -> list[str]:  # the old clones, before the install, inside the move's fence and in the finish
        if launched or (repairing and finished):  # the migration is over, or the configuration is retired
            return []
        return clone_problems(places, admitted["tools"]["git"], git_env)
    if layout.installed(root) and not repairing:  # the switch was made; the move's finish was not
        say(f"Finishing the move a former run of first.py began ({root / migrate.JOURNAL}) ...")
        try:
            migrate.finish(root, check=check, say=say, ask=ask)
        except migrate.Refused as exc:
            raise Refused(exc.problems) from None
        return 0
    if repairing:
        try:
            url = layout.paths(root).origin_url  # the pin stays (or was just written); a repair types no other URL
        except layout.LayoutError as exc:
            raise Refused([str(exc)]) from None
        if not unproven:
            say(f"The repaired copy is fetched from the pinned origin {url}.")
    problems = check()
    if problems:
        raise Refused(problems)
    move = None
    if not repairing and not launched:
        url = typed_url(brain_root, args, ask, say, "The installed copy is fetched from {url}.")
        if url is None:
            return REFUSED
        try:  # round 5, X6: the recorded places are live once `layout` is recorded, checked before anything is built and
            # (round 9, BB5) after layout_recorded, which with a journal (round 8, AA4) meets a config\layout.json it does not
            # account for; without one the self-check, tools and fetch run first and the move meets the row (round 7, Z7)
            move = migrate.plan(root, brain_root, places, url)
            if migrate.journal(root) is not None:
                migrate.layout_recorded(move)
            migrate.check_places(move)
        except migrate.Refused as exc:
            raise Refused(exc.problems) from None
    python = private_python(root, say, repairing=repairing, archive=getattr(args, "python_archive", None))
    try:  # round 8, AA2: mirror-bad's step from here ends with first.py again, since no start.py may be there yet
        mirror.create(root, git_env, ending=mirror.FIRST_AGAIN)
        say("Fetching origin into the mirror ...")
        mirror.fetch(root, url, layout.REFSPEC, git_env, ending=mirror.FIRST_AGAIN)
    except mirror.Refused as exc:  # its line carries its own row (round 5, X9)
        raise Refused([str(exc)]) from None
    try:
        offer = source.expected(fresh.offer(root, args, git_env, repair=repairing), pins)
    except source.Refused as exc:
        raise Refused([str(exc)]) from None
    if offer is None:
        raise Refused([f"origin/main of {url} holds no recorded version whose files match its ledger. "
                       f"{_repair('no-offer')}"])
    lines = start.offer_lines(offer) + [f"  fingerprint {offer.fingerprint}"]
    if not start.ask_typed(offer.version, lines, ask=(lambda _p: offer.version) if pins else ask, say=say):  # before any build
        tray_steps.remove_partial(root, offer.name)
        say("Nothing installed.")
        return REFUSED
    say(f"Building {offer.name} ...")
    try:
        partial = start.build_version(root, offer, git_env, python, None)
    except Exception as exc:  # noqa: BLE001 - the message names the step
        raise Refused([f"the install of {offer.name} stopped: {exc}"]) from None
    problems = start.check_child(partial, python)
    if problems:
        raise Refused(problems)
    if repairing:
        return repair_switch(root, offer.name, check=check, ask=ask, say=say)
    if move is not None:  # never once the journal holds `launched` (round 7, Z1)
        try:
            migrate.move(move, agreed=bool(pins), check=check, ask=ask, say=say)
        except migrate.Refused as exc:
            raise Refused(exc.problems) from None
    try:
        switch.apply(root, offer.name)
    except switch.SwitchError as exc:
        raise Refused([str(exc)]) from None
    say(f"Installed {offer.name} in {root}.")
    try:  # round 6, Y1, and round 7, Z1: over a launched journal (a reinstall) the autostart and the tray start run again
        migrate.finish(root, check=check, say=say, ask=ask, again=launched)
    except migrate.Refused as exc:
        raise Refused(exc.problems) from None
    return 0


def repair_switch(root: Path, name: str, *, check: Callable[[], list[str]], ask: Callable[[str], str],
                  say: Callable[[str], None]) -> int:
    """The end of the repair install: tray_steps.repair_switch (moved there in stage 3, the 800-line limit)."""
    from install import tray_steps

    return tray_steps.repair_switch(root, name, check=check, ask=ask, say=say)


def rebuilt_row(root: Path, name: str, problems: list[Any]) -> str:
    """Review round 5, X3: the row when the copy built again fails start.verify once switched to (or the check
    raised): the outside row when a line names a path outside versions\\<name> and its Python folder (no rebuild
    repairs that), else the final row rebuilt-copy-fails, since a rerun builds the same copy again."""
    from install import rollback, start

    return rollback.outside_row(root, start, problems, name) or _repair("rebuilt-copy-fails")


def settled_places(brain_root: Path, proof: Any, say: Callable[[str], None] = print) -> dict[str, Path] | None:
    """The old places: those a migration recorded once it holds `switched` (the root and migration.json proved
    first, then journal_places), else the configuration's (old_places; before `layout` a corrected configuration
    wins and migrate.begin drops the record, review round 3, L4; once `layout` is recorded migrate.begin refuses
    places that differ, round 4, W1). None once the journal holds `launched` (round 7, Z1): the migration is over,
    no old place is read or proved again, and PORTABLE_VAULT_PATH, when set, is only named. Called once the checkout
    is proved."""
    from install import layout, migrate, recovery

    try:
        root = layout.root(os.environ)
    except layout.LayoutError as exc:
        raise Refused([str(exc)]) from None
    file = root / migrate.JOURNAL
    if not file.is_file():
        return old_places(brain_root, say)
    problems = proof.prove([root, file])
    if problems:
        raise Refused(problems)
    if migrate.done(root, "launched"):
        if os.environ.get(migrate.VAULT_PATH_VARIABLE):
            say(f"{migrate.VAULT_PATH_VARIABLE} is set, but {file} holds `launched`: the move is over, so it is neither "
                f"followed nor refused here. The installed copy refuses it; remove it: {recovery.REMOVE_VAULT_VARIABLE}")
        return None
    if not migrate.done(root, "switched"):
        return old_places(brain_root, say)
    return journal_places(file)


def system_problem() -> None:
    """Refused with FIRST02 on a system other than Windows and macOS, else, on a Mac, FIRST01 unless this is CPython 3.13."""
    from install import start

    if (sys.platform, os.name == "nt") not in start.STARTED_ON:
        raise Refused([start.FIRST02.format(platform=sys.platform)])
    version, name = sys.version_info, sys.implementation.name
    if os.name != "nt" and (name != "cpython" or tuple(version[:2]) != (3, 13)):
        raise Refused([f"first.py runs on CPython 3.13 (this is {name} {version[0]}.{version[1]}): brew install "
                       "python@3.13, then run it with python3.13"])


def main(argv: list[str] | None = None) -> int:
    """Prove, then install; 0, or 2 with each problem and its repair."""
    args = build_parser().parse_args(list(sys.argv[1:] if argv is None else argv))
    try:
        system_problem()  # FIRST02, then FIRST01: before the proof
        brain_root = find_brain_root()
        if brain_root is None:
            raise Refused([f"{SKILL}: no CONTRACT.md above it. {_repair('checkout-not-a-brain')}"])
        proof = load_proof()
        admin = {} if os.name == "nt" else {"trust_admin_group": True}  # C2, H1: the checkout and the interpreter only
        try:
            problems = proof.prove(proof_paths(brain_root, None), **admin)  # the checkout, before any other module of it
        except getattr(proof, "Unreadable", ()) as exc:  # a dangling link or a loop on the interpreter's way (C2)
            problems = [str(exc)]
        if problems:
            raise Refused([*problems, _repair("checkout-not-proving")])
        from install import fresh, packages

        try:  # the store's own packages, for this run, on a computer whose Python has none (2.5.0)
            fresh.check(args)
            packages.ensure(print)
            places = fresh.settled(proof.prove) if args.fresh else settled_places(brain_root, proof)
        except (packages.Refused, fresh.Refused) as exc:
            raise Refused([str(exc)]) from None
        if places is not None:  # None once the journal holds `launched`: no old place is proved (round 7, Z1)
            problems = proof.prove(clone_paths(places))  # strictly: what moves into the root (N6)
            if problems:
                # the POSIX chmod line: the path in single quotes, never -R (it can be a folder above a clone; review 2.4.0, 1)
                named = {"path": shlex.quote(str(problems[0].path))} if getattr(problems[0], "path", None) else {}
                raise Refused([*problems, _repair("checkout-not-proving", **named)])
        return run(brain_root, places, args)
    except Refused as refused:
        print("The credential skill is not installed:", file=sys.stderr)
        for line in refused.problems:
            print(f"  {line}", file=sys.stderr)
        return REFUSED


if __name__ == "__main__":
    sys.exit(main())
