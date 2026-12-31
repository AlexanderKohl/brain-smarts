"""The persistent migration marker beside the old vault: the sign-ins migrate_to_store.py moved to the secrets
store, whose old-vault copies are refused (round-8 review). Moved whole out of portable_vault.py, which
re-exports every name here (SMART-RULE-0041, the 800-line limit); behaviour unchanged. Names only: entries
and fields, never a value. The age of the newest migration backup beside the vault is read here too, for
the Vault Agent's status (moved whole out of vault_agent.py for the same limit)."""

from __future__ import annotations

import json
import os
import time
from pathlib import Path

MIGRATED_MESSAGE = ("{entry}#{field} was moved to the secrets store and the old vault's copy is retired; switch "
                    "the store on, or run migrate_to_store.py rollback")


def _refused(message: str) -> Exception:
    from portable_vault import CredentialError  # at call time: portable_vault imports this module

    return CredentialError(message)


def migration_marker_path(vault_path: Path | str) -> Path:
    """The persistent migration marker beside the vault: the sign-ins migrate_to_store.py moved."""
    path = Path(vault_path)
    return path.with_name(path.name + ".migrated.json")


def migrated_signins(vault_path: Path | str) -> dict[str, list[str]]:
    """Entry -> sign-in fields the marker names; {} without a marker. An unreadable marker fails
    closed: it raises, so no legacy path uses the old vault's sign-ins."""
    path = migration_marker_path(vault_path)
    if not path.exists():
        return {}
    try:
        entries = json.loads(path.read_text("utf-8"))["entries"]
        return {str(e): [str(f) for f in fields] for e, fields in entries.items() if isinstance(fields, list)}
    except (OSError, ValueError, KeyError, TypeError, AttributeError):
        raise _refused(f"the migration marker {path} cannot be read; the old vault's sign-ins are refused") \
            from None


def write_migration_marker(vault_path: Path | str, entries: dict[str, list[str]]) -> None:
    """Replace the marker atomically; with no entries left it is removed."""
    path = migration_marker_path(vault_path)
    entries = {e: sorted(set(f)) for e, f in entries.items() if f}
    if not entries:
        path.unlink(missing_ok=True)
        return
    temporary = path.with_name(path.name + ".tmp")
    temporary.write_text(json.dumps({"entries": entries}, indent=2, sort_keys=True) + "\n", "utf-8")
    os.replace(temporary, path)


def refuse_migrated(vault_path: Path | str, entry: str, field: str) -> None:
    """Round-8 review: a legacy OAuth load, save or refresh of a migrated sign-in is refused,
    whether or not the store is switched on."""
    if field in migrated_signins(vault_path).get(entry, []):
        raise _refused(MIGRATED_MESSAGE.format(entry=entry, field=field))


def migration_backup_age(vault_path: Path | str) -> str | None:
    """The age of the newest backup in migration-backups beside the vault, or None (row M8)."""
    path = Path(vault_path)
    try:
        times = [p.stat().st_mtime for p in (path.parent / "migration-backups").glob("*" + (path.suffix or ".vault"))
                 if p.is_file()]
    except OSError:
        return None
    if not times:
        return None
    return f"{max(0.0, time.time() - max(times)) / 86400:.1f} days"
