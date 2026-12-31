"""first.py --fresh (design: one line from nothing to a working login): the install of a person who has no vault yet, from a
temporary checkout of the original at one commit.

It needs --origin, --commit (the full id) and --expect, and CPython 3.13. It looks for no earlier vault or store: the old
places of the move are a folder that is never made (NOTHING, inside the installed root), so the move that first.py shares with
an ordinary install finds nothing to prove, copy, fence or retire, and what an earlier version left on this computer stays
where it is, unread. PORTABLE_VAULT_PATH, which names such a vault and which the installed copy refuses, stops the install.
The commit must be on the origin's main: a commit on another branch is refused, although the mirror holds it.
"""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import Any, Callable

NOTHING = "no-earlier-vault"
CLONES = ("personal_clone", "relay_clone", "team_clone")


class Refused(Exception):
    """A fresh install cannot run like this; the message says what to do."""


def check(args: Any, *, version: tuple = tuple(sys.version_info[:2]), environ: Any = None) -> None:
    """The arguments, the interpreter and the variable, before anything is read or written. An ordinary install only has
    to come without --commit."""
    from install import migrate, recovery

    if not args.fresh:
        if args.commit:
            raise Refused("--commit is for --fresh only: an ordinary install takes the origin's main. Repair: leave it out")
        return
    if not (args.origin and args.expect and re.fullmatch(r"[0-9a-f]{40}", args.commit or "")):
        raise Refused("--fresh needs --origin, --expect and --commit with the full commit id. Repair: paste the whole "
                      "line you were sent, or ask for a new one")
    if version != (3, 13):
        raise Refused(f"--fresh runs on CPython 3.13 (this is {version[0]}.{version[1]}). Repair: paste the line you were "
                      "sent, which brings its own")
    if (os.environ if environ is None else environ).get(migrate.VAULT_PATH_VARIABLE):
        remove = recovery.REMOVE_VAULT_VARIABLE if os.name == "nt" else recovery.REMOVE_VAULT_VARIABLE_POSIX
        raise Refused(f"{migrate.VAULT_PATH_VARIABLE} names an earlier vault, and the installed copy refuses it. Repair: "
                      f"remove the variable, then paste the line again: {remove}")


def places(root: Path) -> dict[str, Path]:
    """first.old_places for a person without any: names inside NOTHING, which is never made."""
    nothing = Path(root) / NOTHING
    return {"config": nothing / "secret-store.json", **{name: nothing / name for name in CLONES},
            "vault_data": nothing / "vault"}


def settled(prove: Callable[[list[Path]], list[Any]], root: Path | None = None) -> dict[str, Path] | None:
    """first.settled_places for a fresh install: None once the move is over. An installed root that a former version was
    moved into is refused: its journal names real old places, and first.py without --fresh finishes it."""
    from install import layout, migrate

    try:
        root = Path(root if root is not None else layout.root(os.environ))
    except layout.LayoutError as exc:
        raise Refused(str(exc)) from None
    file = root / migrate.JOURNAL
    if file.is_file():
        problems = prove([root, file])
        if problems:
            raise Refused("; ".join(str(problem) for problem in problems))
        old = (migrate.journal(root) or {}).get("old") or {}
        if any(Path(value) != places(root).get(key) for key, value in old.items()):
            raise Refused(f"{file} records the move of an earlier vault. Repair: finish that install first (first.py "
                          "without --fresh, from the brain folder), then paste the line again")
        if migrate.done(root, "launched"):
            return None
    return places(root)


def offer(root: Path, args: Any, git_env: Any, *, repair: bool) -> Any:
    """source.offer: for an ordinary install at the origin's main, for a fresh one at --commit, which must be in the
    history of that main (source.Refused otherwise)."""
    from install import mirror, source

    commit = args.commit if getattr(args, "fresh", False) else None
    if commit is not None:
        code, _out, _err = mirror.run(mirror.check(root, git_env), ["merge-base", "--is-ancestor", commit, source.MAIN],
                                      git_env)
        if code != 0:
            raise source.Refused(f"{commit[:12]} is not on the original's main branch, so it is not installed. Repair: "
                                 "ask for a new line")
    return source.offer(root, git_env, commit=commit, repair=repair)


def restart(args: Any) -> Callable[..., str]:
    """migrate.finish's last step. After a fresh install the tray is not started: the join that follows starts it once this
    computer has a store, so nobody has to quit a Vault Agent that has none. It starts at every sign-in from now on."""
    from install import migrate

    if not getattr(args, "fresh", False):
        return migrate.restart_tray
    return lambda _root, **_hooks: "not started yet; the join starts it"
