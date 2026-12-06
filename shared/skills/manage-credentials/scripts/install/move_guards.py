"""The refusals before a migration move overwrites the root's places (design credential-admin-stage-4.md 5; the recovery
table's layout-before-data).

Moved out of install/migrate.py in review round 9 (SMART-RULE-0041, the 800-line limit), which re-exports every name
here, so callers and tests reach them as migrate.<name> as before: first_install_guard (round 7, Z1), retired_source and
retired_source_guard (round 8, AA1); and from round 9 journal_state (BB2: a migration.json that is there but does not
parse is said to be there) and replace_guard (BB3: copy_config never replaces a config\\secret-store.json that holds
another configuration). Every refusal is migrate.Refused, imported when raised (migrate imports this module), and takes
its text from the recovery table. Nothing is touched here, and no value of a configuration is shown.
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

LAUNCHED_JOURNAL = json.dumps({"steps": ["launched"]})  # the migration.json the finished variant has written by hand


def journal_state(root: Path) -> str:
    """Review round 9, BB2: why migrate.journal read no journal: migration.json "does not exist", or it is there and
    "cannot be read" (journal reads UTF-8 with or without a byte-order mark and UTF-16 with one, so this file does not
    parse or holds no list of steps)."""
    from install import migrate

    return "cannot be read" if (Path(root) / migrate.JOURNAL).exists() else "does not exist"


def first_install_guard(root: Path) -> None:
    """Review round 7, Z1: with no migration.json at all, data\\ holding files or clones\\ holding a clone refuses with
    layout-before-data whatever else exists, before anything is built: a plain first install would remove the clones and
    overwrite the vault. Nothing is touched; the row names what is held (round 8, AA4: no layout.json, no `del`)."""
    from install import layout, migrate

    if migrate.journal(root) is not None:
        return
    held = migrate.held_places(root)
    if not held:
        return
    file = Path(root) / layout.LAYOUT
    exists, variant = ("exists", None) if file.is_file() else ("does not exist either", "no-layout")
    row = migrate._repair("layout-before-data", variant=variant, path=file, **migrate.held_values(held))
    raise migrate.Refused([f"{Path(root) / migrate.JOURNAL} {journal_state(root)} ({file} {exists}) while "
                           f"{' and '.join(held)} hold files a first install would overwrite. {row}"])


def retired_source(root: Path, source: Path | None) -> bool:
    """Round 8, AA1: the Vault already ran from root: the checkout's secret-store.json (source) is exactly the retired
    {"enabled": true} (the `retired` step) while the root's config\\secret-store.json holds more keys."""
    from secret_store.store_ops import RETIRED_CONFIG

    read: list[Any] = []
    for file in (source, Path(root) / "config" / "secret-store.json"):
        try:
            read.append(json.loads(Path(file).read_text("utf-8")) if file is not None and Path(file).is_file() else None)
        except (OSError, ValueError):
            read.append(None)
    return read[0] == RETIRED_CONFIG and isinstance(read[1], dict) and bool(set(read[1]) - set(RETIRED_CONFIG))


def finished_row(root: Path) -> str:
    """layout-before-data's finished variant for root: the migration.json to write by hand, then first.py (Z1's path)."""
    from install import layout, migrate

    return migrate._repair("layout-before-data", variant="finished", path=Path(root) / layout.LAYOUT,
                           journal=Path(root) / migrate.JOURNAL, content=LAUNCHED_JOURNAL)


def retired_source_guard(root: Path, source: Path | None) -> None:
    """Round 8, AA1 (M1 of round 7): while copy_config (run until `layout` is recorded) would copy a retired checkout file
    over the root's live one (retired_source), refuse before the build with layout-before-data's finished variant: the
    migration.json to write by hand (steps holding `launched`), then first.py, which takes Z1's path. Nothing is touched."""
    from install import migrate

    if migrate.done(root, "layout") or migrate.done(root, "launched") or not retired_source(root, source):
        return
    file = Path(root) / migrate.JOURNAL
    state = journal_state(root) if migrate.journal(root) is None else "does not record config\\layout.json"
    raise migrate.Refused([f"{file} {state} while the Vault already ran from {Path(root)}: {source} is retired to enabled "
                           f"alone and {Path(root) / 'config' / 'secret-store.json'} holds the configuration a first install "
                           f"would copy the retired file over. {finished_row(root)}"])


def differing_keys(held: Any, values: dict[str, Any]) -> list[str] | None:
    """The keys whose presence or value differs between held (a file's content) and values; None when held is no object."""
    if not isinstance(held, dict):
        return None
    return sorted(key for key in set(held) | set(values) if key not in held or key not in values or held[key] != values[key])


def replace_guard(root: Path, source: Path, values: dict[str, Any]) -> None:
    """Review round 9, BB3: copy_config refuses to replace the root's config\\secret-store.json when it holds another
    configuration than values (what copy_config would write from source): a key added, removed or with another value, or
    a file that cannot be read as an object. The checkout's file is tracked, so a session copy or a second worktree holds
    an old one whole, while the root's holds what changed since the move. Both files and the differing keys are named
    (never a value); the step is layout-before-data's finished variant, as retired_source_guard's. Nothing is touched."""
    from install import layout, migrate

    target = Path(root) / "config" / "secret-store.json"
    if not target.exists():
        return
    try:
        held = json.loads(layout.json_text(target))
    except (OSError, ValueError):
        held = None
    keys = differing_keys(held, values)
    if keys == []:
        return
    differ = f"the keys {', '.join(keys)} differ" if keys else "it cannot be read as an object"
    raise migrate.Refused([f"{target} holds another configuration than the one the move would copy over it from {source} "
                           f"({differ}): the Vault may already run from {Path(root)}, and what changed there would be lost. "
                           f"{finished_row(root)}"])
