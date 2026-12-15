"""The start's commands that do not run the current copy, the building and confirming of a new copy, and
the autostart retry (design credential-admin-stage-4.md 2 steps 4 to 7 and 4 "Rollback"; review round 1
findings 2 and 6, round 2 findings M2, L6 and L8, round 3 T3 and T5). Moved out of start.py in review rounds
2 and 3, which keep the boot, the verification, the install's order and the switch there (start.py stays
under 800 lines; the moved names are reached through start.py as before).

  self_check(), self_check_main(root, own, start)   what a version must pass before the switch, and
                                the --self-check entry of a version's own start.py
  ask_typed, offer_lines, confirm_window, Previous, GO_BACK_NOTE   the typed confirmation (packet 4C)
  build_version, check_child    the export, dependencies, compile and manifest of versions\\<name>.partial,
                                and the new copy's own --self-check as a child

  go_back(root, start)          start.py rollback: previous verified, this process on previous's own Python
                                and previous's own start.py (the root's start.py is the current copy's and is
                                refused, naming the command; round 3 L3), the current copy not looked at (it
                                may be the reason for going back), no tool admitted (going back runs no git;
                                round 2 L8) and no autostart retried (the switch rewrites it; round 2 L6);
                                then start.rollback with the verified name, which reads previous again under
                                install.lock and refuses when it differs (round 3 L8), asks for the typed
                                version and switches.
  status(root, start)           start.py status: every copy in versions\\ and whether it verifies; recovers
                                nothing, a journal or a marker is named.
  retry_autostart(root, start)  an autostart a revert could not rewrite (the autostart-pending marker),
                                retried under install.lock by the agent and install entries; skipped while
                                another process holds the lock. The tray retries it itself, once its agent
                                runs (vault_tray_autostart); cli and page never do.
  install_locked, rollback_locked   start.install and start.rollback under the lock start._locked takes
                                (moved here in review round 4, L13): fetch, offer, confirm, build, self-check
                                and switch; and the go-back once previous verifies and the owner typed it.
  proved, outside_rights, rights_command, rights_row, root_row   the proof's lines as manifest.Problem
                                objects carrying their path, the ones outside the version and Python
                                folders (what no rebuild repairs), the icacls line that puts one right, and
                                the one row start._refuse prints for a root whose copy fails (round 4, V2).

`start` is the module of the running start.py: the root's start.py runs as __main__, so it cannot be
imported by name, and its verify, check_interpreter, set_path, confirm_window, build_version, check_child
and rollback are the ones a test replaces. Every refusal here takes its repair from the recovery table
(start.RECOVERY, install/recovery.py). This file is one of start.BOOT_MODULES: its bytes are checked
against the version's MANIFEST.json before it is imported, because rollback and status import it before
anything else is verified.
"""
from __future__ import annotations

import json
import os
import shlex
from pathlib import Path
from types import ModuleType
from typing import Any, Callable, Iterable

SELF_CHECK_SECONDS = 300
GO_BACK_NOTE = "A newer version may have written store records this one refuses; the agent then says so for each."
ABOVE = " (a folder above a required path):"  # admin_page.proof's marker on a line about an ancestor


# -- the proof's lines, and the row for a root whose copy fails (review round 4) -----------------------------
# The proof's kinds (admin_page.proof) as manifest kinds; a plain string (a test's stand-in) counts as RIGHTS.
PROOF_KINDS = {"absent": "absent", "link": "link", "owner": "owner", "list": "rights"}
OUTSIDE_KINDS = ("rights", "owner", "link", "absent", "missing")  # what no rebuild repairs when the path is outside


def proved(paths: list[Path]) -> list[Any]:
    """proof.prove over paths, each line as a manifest.Problem carrying the proved path it names and the kind the
    proof gives it (review round 5, X2: absent, link, owner or list, the last as RIGHTS), with the trustee of a list
    line (X10). The path is the line's own; for a plain string the path is matched to the paths given (exact,
    case folded), never decided from the text; a line about a folder above the proved paths (none was given)
    carries that folder, cut before proof's marker."""
    from admin_page import proof
    from install import manifest

    known = {os.path.normcase(str(path)): path for path in paths}
    problems = []
    for line in proof.prove(paths):
        path = getattr(line, "path", None)
        if path is None:
            head = line.split(ABOVE, 1)[0] if ABOVE in line else line.split(": ", 1)[0]
            path = known.get(os.path.normcase(os.path.abspath(head)), Path(head))
        kind = PROOF_KINDS.get(getattr(line, "kind", None), manifest.RIGHTS)
        problem = manifest.Problem(line, path, kind)
        problem.trustee = getattr(line, "trustee", None)
        problem.inherited_from = getattr(line, "inherited_from", None)  # Y7: the folder an inherited entry comes from
        problems.append(problem)
    return problems


def _journal_old(root: Path) -> dict[str, Path]:
    """The old places migration.json records, with the standard library only (migrate.py is not a boot module), read as
    migrate.journal reads it (layout.json_text: a byte-order mark or UTF-16 allowed; review round 9, BB2)."""
    from install import layout

    try:
        data = json.loads(layout.json_text(root / "migration.json"))
    except (OSError, ValueError):
        return {}
    old = data.get("old") if isinstance(data, dict) else None
    return {key: Path(value) for key, value in old.items() if isinstance(value, str) and value} if isinstance(old, dict) else {}


def moved_absent(root: Path) -> list[Any]:
    """Review round 5, X2: a Problem of kind ABSENT for data\\ when migration.json records vault data copied into it
    and the folder config\\layout.json names is gone, and for each clone whose step is recorded, whose old place
    still holds a clone, and whose new folder is gone; [] otherwise, or when the layout cannot be read (its row
    comes from elsewhere)."""
    from install import layout, manifest

    try:
        data = json.loads(layout.json_text(root / "migration.json"))  # as migrate.journal reads it (round 9, BB2)
        places = layout.paths(root)
    except (OSError, ValueError, layout.LayoutError):
        return []
    if not isinstance(data, dict) or not isinstance(data.get("steps"), list):
        return []
    old = _journal_old(root)
    problems = []
    if data.get("data") and not places.vault_data.is_dir():
        problems.append(manifest.Problem(f"{places.vault_data}: it does not exist, while migration.json records the vault "
                                         f"data copied into it", places.vault_data, manifest.ABSENT))
    # Review round 6, Y4, and round 7, Z3: the clones the move built (begin writes the key as []; a journal without it
    # reads as []), so an old clone without a commit, for which nothing was built, is never named.
    built = data.get("built") if isinstance(data.get("built"), list) else []
    for key in ("personal_clone", "relay_clone", "team_clone"):
        clone = getattr(places, key)
        if key in built and key in old and (old[key] / ".git").is_dir() and not clone.is_dir():
            problems.append(manifest.Problem(f"{clone}: it does not exist, while migration.json records it built from "
                                             f"{old[key]}", clone, manifest.ABSENT))
    return problems


def _inside_bases(root: Path, start: ModuleType, name: str | None) -> list[str]:
    name = name or start._name(root)
    inside = [root / "versions" / name] if name else []
    python = start.python_folder(root, name) if name else None
    if python is not None:
        inside.append(python)
    return [os.path.normcase(str(base)) for base in inside]


def _outside(problem: Any, bases: list[str], kinds: tuple[str, ...]) -> bool:
    if getattr(problem, "kind", None) not in kinds:
        return False
    key = os.path.normcase(str(problem.path))
    return not any(key == base or key.startswith(base + os.sep) for base in bases)


def outside_rights(root: Path, start: ModuleType, problems: Iterable[Any], name: str | None = None) -> list[Any]:
    """The problems of kind RIGHTS (the proof's list lines) whose path is outside versions\\<name> (the current copy
    by default) and its Python folder: what no rebuild repairs, decided by each problem's path and kind. A line
    that carries neither counts as inside: it is the rebuild's."""
    from install import manifest

    bases = _inside_bases(root, start, name)
    return [problem for problem in problems if _outside(problem, bases, (manifest.RIGHTS,))]


def outside_problems(root: Path, start: ModuleType, problems: Iterable[Any], name: str | None = None) -> list[Any]:
    """Review round 5, X2: every problem outside the version and Python folders that no rebuild repairs, by kind:
    the proof's list (RIGHTS), owner and link lines, and a path that is absent or missing; list, owner and link
    lines first (an outside rights line wins), then the absent ones, each group in the order given."""
    bases = _inside_bases(root, start, name)
    outside = [problem for problem in problems if _outside(problem, bases, OUTSIDE_KINDS)]
    return sorted(outside, key=lambda problem: problem.kind in ("absent", "missing"))


def _inside_root(path: Path, root: Path) -> bool:
    base, key = os.path.normcase(str(root)), os.path.normcase(str(path))
    return key == base or key.startswith(base + os.sep)


def outside_root(path: Path, root: Path) -> bool:
    """Card C11, H3 (POSIX; the twin of above_profile): whether path is neither the root nor below it, so no repair
    command of the Vault names it (the person's own folder excepted: the plain chmod, N12)."""
    return not _inside_root(Path(path), Path(root))


def _owned_by_me(path: Path) -> bool:
    try:
        return os.lstat(path).st_uid == os.geteuid()
    except (OSError, AttributeError):
        return False


def _owner_name(path: Path) -> str:
    try:
        uid = os.lstat(path).st_uid
    except OSError:
        return "another account"
    try:
        import pwd

        return pwd.getpwuid(uid).pw_name
    except (ImportError, KeyError, OSError):
        return f"user id {uid}"


def rights_command(path: Path, root: Path, trustee: str | None = None, *, inherited: bool = False) -> str:
    """Off Windows (C11, H3): inside the root chmod go-w on a file, chmod -R go-w on a folder; outside the root the
    plain chmod go-w for a path this user owns (N12), never sudo or -R; outside and another account's, no command:
    the sentence that the Vault changes nothing outside its root. On Windows: the icacls line that puts path right, by hand, for the rights-outside row. Inside the root: /reset,
    which drops every entry of its own and gives it the list it inherits from the root (acl.protect's: the
    owner, SYSTEM and Administrators alone), the tree below it too for a folder. A folder above the root
    (the profile folder) keeps its own list: the entry the proof objects to is removed from it, named by the
    trustee the line carries (review round 5, X10: never the owner's own account). An entry the path inherits
    (review round 6, Y7) is first made its own with /inheritance:d, then removed from the path itself: removing it
    from the folder it comes from (C:\\Users, a drive root) would change everything below that folder."""
    if os.name != "nt":
        if not outside_root(path, root):
            # single quotes: a path the proof names is pasted into the owner's shell (whole-build review 2.4.0, 1)
            return f'chmod -R go-w {shlex.quote(str(path))}' if path.is_dir() else f'chmod go-w {shlex.quote(str(path))}'
        if _owned_by_me(path):
            return f'chmod go-w {shlex.quote(str(path))}'
        return (f'"{path}" is writable by group or others; the Vault changes nothing outside its root: this Mac\'s '
                "administrator makes it not writable by others (o-w)")
    if _inside_root(path, root):
        return f'icacls "{path}" /reset' + (" /t" if path.is_dir() else "")
    remove = f'icacls "{path}" /remove:g {trustee or "<the account the line above names>"}'
    return f'icacls "{path}" /inheritance:d, then {remove}' if inherited else remove


def above_profile(path: Path, root: Path | None) -> bool:
    """Review round 7, Z5: whether path is a folder above the profile folder root lies in (C:\\Users, a drive root), a
    folder shared with other accounts; False without a root, for the profile folder itself and for everything below it."""
    from install import layout

    if root is None:
        return False
    profile = Path(root).parents[len(layout.ROOT_PARTS) - 1]
    key = os.path.normcase(str(path))
    return any(os.path.normcase(str(parent)) == key for parent in profile.parents)  # a drive root included


def owner_command(path: Path, root: Path | None = None, *, sid: str | None = None, reset: bool | None = None) -> str:
    """The lines that take path over, for the rights-owner and root-acl-failed rows (review round 6, Y2, Y6 and
    Y8): two lines from an elevated prompt, takeown /F "<path>" /A (Administrators become the owner, which no
    ordinary prompt can do, so a run under a separate administrator account does not make that account the owner),
    then icacls "<path>" /grant *<the owner's own SID>:(OI)(CI)F (:F alone for a file), which gives the owner's own
    account its rights back (measured in round 5, X10: a change of owner turns the old owner's entry into an
    inherit-only OWNER RIGHTS entry, so the owner is locked out until an entry of its own is written). Then, for the
    root and the paths below it only (reset, decided from root) and from an ordinary prompt, icacls "<path>" /reset,
    which gives the path the list it inherits from the root again. Above the root nothing is reset: /reset on the
    profile folder gave it the list of C:\\Users and took the owner's full control away (round 6, M2). Above the
    profile folder (above_profile; round 7, Z5) the takeown line stands alone: the grant would give the owner
    inheritable full control of other accounts' folders. The root itself takes reset=False: first.py's acl.protect
    sets its list. The one path only, never /R or /t: the proof names each failing path below it on a line of its own."""
    from admin_page import proof

    if os.name != "nt":  # C11, H3: the root alone, the copy's own folders below it, nothing outside
        if root is not None and os.path.normcase(str(path)) == os.path.normcase(str(root)):
            return f'sudo chown "$(id -un)" {shlex.quote(str(path))}'
        if root is not None and not outside_root(path, root):
            return f'sudo chown -R "$(id -un)" {shlex.quote(str(path))}'
        return (f'"{path}" is owned by {_owner_name(path)}; the Vault changes nothing outside its root: this Mac\'s '
                "administrator puts it right")
    lines = f'from an elevated prompt: takeown /F "{path}" /A'
    if above_profile(path, root):
        return lines
    sid = sid or proof.current_user_sid()
    rights = "F" if path.is_file() else "(OI)(CI)F"
    lines += f', then icacls "{path}" /grant *{sid}:{rights}'
    if reset is None:
        reset = root is not None and _inside_root(path, root)
    if reset:
        lines += f'; then, from an ordinary prompt: icacls "{path}" /reset'
    return lines


def link_command(path: Path, root: Path | None = None) -> str:
    """The line that removes a link at path without touching what it points to: rmdir for a folder link, del for a
    file link (review round 5, X2: rmdir, never rd /s). Off Windows (C11, H3): rm inside the root (or without a
    root), and outside it no command, the sentence that the Vault changes nothing outside its root."""
    if os.name != "nt":
        if root is None or not outside_root(path, root):
            return f'rm {shlex.quote(str(path))}'
        return (f'"{path}" is a symbolic link; the Vault changes nothing outside its root: this Mac\'s administrator '
                "puts it right")
    return f'rmdir "{path}"' if path.is_dir() else f'del "{path}"'


def outside_key_row(root: Path, start: ModuleType, problems: Iterable[Any], name: str | None = None, *,
                    previous_ok: bool = False) -> tuple[str, str] | None:
    """(key, row) for the first problem outside_problems finds, or None: rights-outside, rights-owner or rights-link
    for the proof's lines; for an absent path, by the path: versions-absent, python-folder-bad (unless previous
    verifies on a Python of its own), start-absent (unless previous verifies: then the go-back is the step),
    data-absent and clone-absent with the old place migration.json records. An absent path of another kind is
    the rebuild's, and None is returned."""
    from install import layout, manifest, recovery

    def row(key: str, **values: Any) -> tuple[str, str]:
        return key, recovery.repair(key, start, **values)
    for problem in outside_problems(root, start, problems, name):
        path = Path(problem.path)
        if problem.kind == manifest.RIGHTS:
            source = getattr(problem, "inherited_from", None)  # Y7: named for information; the step acts on the path
            return row("rights-outside", path=path, source=f" (the entry is inherited from {source})" if source else "",
                       command=rights_command(path, root, getattr(problem, "trustee", None), inherited=source is not None))
        if problem.kind == manifest.OWNER:
            return row("rights-owner", path=path, command=owner_command(path, root))
        if problem.kind == manifest.LINK:
            return row("rights-link", path=path, command=link_command(path, root))
        key = os.path.normcase(str(path))
        if key == os.path.normcase(str(root / "versions")):
            return row("versions-absent")
        if key == os.path.normcase(str(root / "python")) and not previous_ok:
            return row("python-folder-bad")
        if key == os.path.normcase(str(root / start.START)) and not previous_ok:
            return row("start-absent")
        old = _journal_old(root)
        try:
            places = layout.paths(root)
        except layout.LayoutError:
            continue
        if key == os.path.normcase(str(places.vault_data)):
            return row("data-absent", path=path, old=old.get("vault_data", "the old vault folder"))
        for clone_key in layout.CLONE_KEYS:
            if key == os.path.normcase(str(getattr(places, clone_key))):
                return row("clone-absent", path=path, old=old.get(clone_key, "the old clone"))
    return None


def outside_row(root: Path, start: ModuleType, problems: Iterable[Any], name: str | None = None, *,
                previous_ok: bool = False) -> str | None:
    """The row of outside_key_row, or None."""
    found = outside_key_row(root, start, problems, name, previous_ok=previous_ok)
    return found[1] if found else None


def rights_row(root: Path, start: ModuleType, problems: Iterable[Any], name: str | None = None) -> str | None:
    """The row for the first problem outside the version and Python folders (outside_row), or None."""
    return outside_row(root, start, problems, name)


def root_row(root: Path, start: ModuleType, problems: Iterable[Any]) -> str:
    """The row for a booted root whose current copy fails, from what fails: an outside row when a path outside
    the version and Python folders fails the proof or is gone (no rebuild repairs it; outside_row), layout-unproven
    when config\\layout.json is not the recorded one (a go-back would record the changed file), else
    start.state_row: previous-verifies, python-folder-bad (the Python folder missing) or no-copy-starts."""
    from install import manifest, recovery, switch

    problems = list(problems)
    previous = start._name(root, "previous")
    try:
        previous_ok = bool(previous) and start.go_back_possible(root, previous) and not start.verify(root, name=previous)
    except Exception:  # noqa: BLE001 - previous cannot be verified at all: it is no way back
        previous_ok = False
    row = outside_row(root, start, problems, previous_ok=previous_ok)
    if row is not None:
        return row
    if switch.layout_problems(root):
        return recovery.repair("layout-unproven", start)
    current = start._name(root)
    python = start.python_folder(root, current) if current else None
    missing = python is not None and any(getattr(line, "kind", None) == manifest.ABSENT
                                         and os.path.normcase(str(line.path)) == os.path.normcase(str(python))
                                         for line in problems)
    return start.state_row(root, previous, previous_ok=previous_ok, python_missing=missing)


# -- the operations under install.lock (start._locked holds it) ---------------------------------------------
def install_locked(root: Path, start: ModuleType, git_env: dict, *, commit: str | None = None,
                   confirm: Callable[[Any], bool] | None = None, say: Callable[[str], None] = print) -> str | None:
    """start.install's work: fetch, offer, confirm (by default start.confirm_window), build, self-check and
    switch; the new version's name, or None when nothing newer is offered or the owner did not confirm."""
    from install import layout, mirror, recovery, source, switch

    try:
        places = layout.paths(root)
    except layout.LayoutError as exc:
        raise start.Refused([str(exc)], state=False) from None
    try:
        mirror.create(root, git_env)  # review round 7, Z2: a mirror that is gone (mirror-bad's step) is made again
        mirror.fetch(root, places.origin_url, places.refspec, git_env)
    except mirror.Refused as exc:  # its line carries its own row (review round 5, X9)
        raise start.Refused([str(exc)], state=False) from None
    try:
        offer = source.offer(root, git_env, commit=commit)
    except source.Refused as exc:
        raise start.Refused([str(exc)], state=False) from None
    if offer is None:
        say("Nothing newer to install.")
        return None
    if not (confirm or start.confirm_window)(offer):
        say("Nothing installed.")
        return None
    if offer.name == start._name(root, "previous"):  # 2.3.1: installed, gone back from, offered again (12 Dec)
        # the owner has just confirmed this version: switch back to the verified copy instead of refusing
        return rollback_locked(root, start, confirm=lambda _offer: True, say=say)
    current = start._name(root)
    previous = root / "versions" / current if current else None
    python = switch.python_of(root, current)
    try:
        partial = start.build_version(root, offer, git_env, python, previous)
    except Exception as exc:  # noqa: BLE001 - deps, export or manifest: the message names it
        raise start.Refused([f"the install of {offer.name} stopped: {exc}"], state=False) from None
    problems = start.check_child(partial, python)
    if problems:
        raise start.Refused(problems, state=False)
    try:
        switch.apply(root, offer.name)
    except switch.SwitchError as exc:
        raise start.Refused([str(exc)], state=False) from None
    say(f"Installed {offer.name}; restart the tray to run it.")
    return offer.name


def rollback_locked(root: Path, start: ModuleType, *, confirm: Callable[[Any], bool] | None = None,
                    say: Callable[[str], None] = print, verified: bool = False, name: str | None = None) -> str | None:
    """start.rollback's work: previous read again under the lock (changed-under-lock when it differs from
    the name verified, T5), a layout.json that is not the recorded one refused (V1: going back would record
    it), previous verified unless the caller did, the typed confirmation, the switch; the name now current."""
    from install import recovery, switch

    previous = start._name(root, "previous")
    if not previous:
        raise start.Refused([f"{root / start.CURRENT} names no previous copy. {start.repair('no-previous')}"], state=False)
    problems = switch.layout_problems(root)
    if problems:
        raise start.Refused([*problems, recovery.repair("layout-unproven", start)], state=False)
    if name is not None and previous != name:
        raise start.Refused([f"{root / start.CURRENT} names {previous} as previous now, not {name}, which was verified. "
                             f"{recovery.repair('changed-under-lock', start)}"], state=False)
    problems = [] if verified else start.verify(root, name=previous)
    if problems:
        raise start.Refused([f"{previous} does not verify, so it is never started:", *problems, start.repair("no-previous")],
                            state=False)
    shown = Previous(root, previous)
    if not (confirm or (lambda o: start.confirm_window(o, verb="Go back", note=GO_BACK_NOTE)))(shown):
        say("Nothing changed.")
        return None
    try:
        name = switch.rollback(root)
    except switch.SwitchError as exc:
        raise start.Refused([str(exc)], state=False) from None
    say(f"{name} is current; restart the tray to run it.")
    return name


# -- building and confirming a new copy -----------------------------------------------------------------------
def self_check_vault(root: Path | None) -> str | None:
    """The vault the self-check builds its agent on: with no current.json (a first install, whose move writes the
    layout after this check) the constant place data\\credentials.vault, whatever config\\layout.json holds
    (layout.paths raises NotInstalled then; review round 7, Z7: an unreadable layout.json left in a root not installed
    looped on layout-unproven otherwise); once installed the root's layout, or None when it is unproven
    (default_vault_path refuses with that row); None with no root. Found by the real-process fixture of round 6 (Y3):
    the first install never passed its own self-check before, since nothing named a vault outside a brain checkout."""
    from install import layout

    if root is None:
        return None
    try:
        return str(layout.paths(root).vault_file("credentials.vault"))
    except layout.NotInstalled:
        return str(Path(root) / "data" / "credentials.vault")
    except layout.LayoutError:
        return None


def self_check(root: Path | None = None) -> list[str]:
    """What a version must pass before the switch: the keyring backend class secret_store.keys resolves is
    on its allowlist (asserted by class name; no secret is read) and the tray's own --self-check passes
    (every module imports; no keychain, repository, lock, pipe or credential is opened) on the vault
    self_check_vault names."""
    from install import recovery

    vault = self_check_vault(root)
    try:
        from secret_store import keys
        from secret_store.errors import SecretStoreError

        try:
            backend = keys._backend()
        except SecretStoreError as exc:
            return [f"the keyring: {exc}. {recovery.repair('keyring')}"]
        from admin_page import inventory

        try:
            inventory.keyring_backend(lambda: backend)  # the same backend, by class name; no secret is read
        except ValueError as exc:
            return [f"the keyring: {exc}. {recovery.repair('keyring')}"]
        import vault_tray

        code = vault_tray.self_check(vault)
    except Exception as exc:  # noqa: BLE001 - any failure to load is the answer
        return [f"the self-check failed: {type(exc).__name__}: {exc}"]
    return [] if code == 0 else [f"the tray's self-check returned {code}"]


def self_check_main(root: Path, own: Path | None, start: ModuleType) -> int:
    """--self-check of the version this start.py belongs to (the current one for the root's start.py):
    its manifest, its Python's manifest and the interpreter, then self_check()."""
    from install import manifest, switch

    version = own or root / "versions" / (start._name(root) or "")
    problems = manifest.verify(version)
    if not problems:
        try:
            python = switch.python_of(root, version.name)
        except switch.SwitchError as exc:
            return start._refuse([str(exc)])
        problems = manifest.verify(python) + start.check_interpreter(root, version.name)
    if problems:
        return start._refuse(problems)
    name = version.name.removesuffix(".partial")
    start.set_path(version, python)
    problems = start.self_check(root)
    if problems:
        return start._refuse(problems)
    print(f"self-check of {name} passed")
    return 0


def ask_typed(version: str, lines: Iterable[str], *, ask: Callable[[str], str] = input,
              say: Callable[[str], None] = print) -> bool:
    """Show lines, then ask for the version number typed back; True only for exactly that text."""
    for line in lines:
        say(line)
    try:
        typed = ask(f"Type {version} to go on, anything else to stop: ")
    except EOFError:
        return False
    return typed.strip() == version


def offer_lines(offer: Any) -> list[str]:
    shown = list(offer.changed_files[:20])
    return [f"Credential skill {offer.version}", f"  commit  {offer.commit}", f"  author  {offer.author}",
            f"  date    {offer.date}", f"  {len(offer.changed_files)} files changed"
            + (f", the first {len(shown)}:" if shown else ""), *[f"    {name}" for name in shown]]


def confirm_window(offer: Any, **options: Any) -> bool:
    """install_confirm.ask (packet 4C): the typed version in the installed code's own window."""
    import install_confirm

    return install_confirm.ask(offer, **options)


class Previous:
    """What the go-back window shows of current.json's previous copy (its MANIFEST.json)."""

    def __init__(self, root: Path, name: str) -> None:
        try:
            recorded = json.loads((root / "versions" / name / "MANIFEST.json").read_text("utf-8"))
        except (OSError, ValueError):
            recorded = None
        recorded = recorded if isinstance(recorded, dict) else {}
        self.name, self.version = name, name.partition("-")[0]
        self.commit = str(recorded.get("commit") or "")
        self.author, self.date, self.changed_files = "", "", []


def build_version(root: Path, offer: Any, git_env: dict, python: Path, previous: Path | None) -> Path:
    """Export, dependencies, compile, manifest: versions\\<name>.partial, ready for the self-check. The
    partial folder is removed when any of these fails."""
    import shutil

    import platform
    import sys

    from install import deps, layout, manifest, source, switch

    partial = root / "versions" / f"{offer.name}.partial"
    if partial.exists():
        shutil.rmtree(partial)
    partial.mkdir(parents=True)
    try:
        skill = source.export(offer, partial, git_env)
        interpreter = layout.interpreter(python)  # C1: python.exe on Windows, bin/python3.13 on macOS
        deps.install(skill / deps.lock_name(sys.platform, platform.machine()), partial, previous, python=interpreter)
        manifest.compile(partial, interpreter)
        manifest.write(partial, version=offer.version, commit=offer.commit, python=python,
                       start=partial / switch.VERSION_START)
    except BaseException:
        shutil.rmtree(partial, ignore_errors=True)
        raise
    return partial


def check_child(partial: Path, python: Path) -> list[str]:
    """The new copy's own start.py --self-check, run by the private Python; on failure self-check.log is
    left in the partial folder (prune removes it after a day)."""
    import child_process
    from install import layout, switch

    try:
        done = child_process.run([str(layout.interpreter(python)), *layout.python_flags(),
                                  str(partial / switch.VERSION_START), "--self-check"], capture_output=True, stdin=child_process.DEVNULL,
                                 timeout=SELF_CHECK_SECONDS, cwd=str(partial))
    except Exception as exc:  # noqa: BLE001 - not started or timed out
        text, code = f"the self-check could not run: {type(exc).__name__}", -1
    else:
        text, code = (done.stdout + done.stderr).decode("utf-8", "replace"), done.returncode
    if code == 0:
        return []
    (partial / "self-check.log").write_text(text, "utf-8")
    return [f"{partial}: the new copy does not start ({text.strip().splitlines()[-1:] or code}). It is kept "
            "for a day with self-check.log; the running copy stays"]


# -- the start's commands ------------------------------------------------------------------------------------
def go_back(root: Path, start: ModuleType) -> int:
    """rollback: previous verified, this process on previous's own Python and start.py, the current copy
    not looked at."""
    from install import recovery, switch

    previous = start._name(root, "previous")
    if not previous:
        raise start.Refused([f"{root / start.CURRENT} names no previous copy. {start.repair('no-previous')}"],
                            state=False)
    problems = switch.layout_problems(root)
    if problems:  # round 4, V1: a go-back records layout.json in ROOT-MANIFEST.json, and this one is unproven
        raise start.Refused([*problems, recovery.repair("layout-unproven", start)], state=False)
    problems = start.verify(root, name=previous)
    if problems:
        raise start.Refused([f"{previous} does not verify, so it is never started:", *problems,
                             start.repair("no-previous")], state=False)
    own = root.joinpath("versions", previous, *start.VERSION_START)
    problems = start.check_interpreter(root, previous, script=own, running=getattr(start, "__file__", None),
                                       args=" rollback")
    if problems:
        raise start.Refused(problems, state=False)
    start.set_path(root / "versions" / previous, switch.python_of(root, previous))
    return 0 if start.rollback(root, verified=True, name=previous) else start.UNCHANGED


def status(root: Path, start: ModuleType, say: Callable[[str], None] = print) -> int:
    """Every copy in versions\\ and whether it verifies; recovers nothing, a journal or a marker is named."""
    from install import recovery, switch

    current, previous = start._name(root), start._name(root, "previous")
    say(f"Installed root: {root}")
    say(f"current: {current or '(none)'}; previous: {previous or '(none)'}")
    if (root / start.JOURNAL).exists():  # a repair's journal names first.py (review round 5, X4)
        say(f"{root / start.JOURNAL} exists: an unfinished switch. {switch.journal_row(root)}")
    elif (root / switch.BACKUP).exists():
        say(f"{root / switch.BACKUP} exists without a journal. {recovery.repair('switch-backup-alone', start)}")
    if switch.autostart_pending(root):
        say(f"{root / switch.AUTOSTART_PENDING} exists. {recovery.repair('autostart-pending', start, root=root)}")
    folder = root / "versions"
    names = sorted(item.name for item in folder.iterdir() if item.is_dir()) if folder.is_dir() else []
    for name in names:
        if name.endswith(".partial"):
            say(f"  {name}: an unfinished install. {recovery.repair('partial-left', start)}")
            continue
        if switch.ASIDE in name:
            say(f"  {name}: a failing copy a repair moved aside (removed after {switch.ASIDE_KEPT_DAYS} days)")
            continue
        problems = start.verify(root, name=None if name == current else name)
        say(f"  {name}: {'verifies' if not problems else 'does not verify'}")
        for line in problems[:5]:
            say(f"    {line}")
    return 0


def retry_autostart(root: Path, start: ModuleType) -> None:
    """The autostart-pending marker, retried under install.lock (skipped while another process holds it)."""
    from install import switch

    try:
        with start._locked(root, timeout=0.2):
            result = switch.retry_autostart(root) if switch.autostart_pending(root) else None
    except start.Refused:
        return  # an install or a rollback is running: the next start retries
    if result and result != "retried":
        start._say_refusal([f"Warning: {result}"])
