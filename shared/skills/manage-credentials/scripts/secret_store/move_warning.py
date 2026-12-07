"""The other-copy warning of an ordinary delete (design credential-move-fix.md, skill 2.0.0).

  prompt(homes, home, name, group=None) -> str | None
      before a person deletes the copy <home>/<name>: when this computer's operations.json holds a move,
      open or finished (any stage but dropped), whose source or destination is that copy, and the move's
      other copy does not serve now, the prompt that replaces the usual one; None otherwise
  local_homes(admin=None) -> move.Homes
      this computer's personal and team stores (either may be missing) for prompt
  CONFIRM = "DELETE ANYWAY"

A vault copy serves when its recorded object resolves (delete_ops.live), the name still names it and its
value opens; a relay copy when relay-status has a row with the recorded cid in state serving. The
destination of a move still at copied never serves: its copy is not verified. A copy that cannot be checked
(no store here, the relay not reachable) counts as not serving, so the warning errs towards asking. With no
record on this computer there is no warning: it is a net on the computer that ran the move, not a guarantee.
"""

from __future__ import annotations

from typing import Any, Callable

from . import delete_ops, move
from .errors import SecretStoreError

CONFIRM = "DELETE ANYWAY"


def _same(side: dict, home: str, name: str, group: str | None) -> bool:
    if side["home"] != home or side["name"] != name:
        return False
    return home == "relay" or side["group"] is None or group is None or side["group"] == group


def _serves(homes: move.Homes, record: dict, side: dict) -> bool:
    if side is record["destination"] and record["stage"] == "copied":
        return False
    try:
        if side["home"] == "relay":
            if homes.admin is None:
                return False
            status = homes.admin("status", {})
            return any(r.get("cid") == side["cid"] and r.get("state") == "serving"
                       for r in status.get("credentials") or ())
        store = homes.store(side["home"])
        if side["id"] is None or not delete_ops.live(store.policy, side["id"]):
            return False
        if move._object(store, side["name"], side["group"]) != side["id"]:
            return False
        move._values(store, side["name"], side["group"])
        return True
    except Exception:  # noqa: BLE001 - a copy that cannot be checked is not shown to serve
        return False


def prompt(homes: move.Homes, home: str, name: str, group: str | None = None) -> str | None:
    """The warning prompt for deleting <home>/<name>, or None (no move here, or the other copy serves)."""
    try:
        records = homes.ready().operations.all()
    except SecretStoreError:
        return None
    for record in records:
        if record["stage"] == "dropped":
            continue
        for this, other in ((record["source"], record["destination"]), (record["destination"], record["source"])):
            if not _same(this, home, name, group) or _serves(homes, record, other):
                continue
            moved = (f"was moved by {record['operation']} on {record['updated'][:10]}"
                     if record["stage"] == "finished" else f"is being moved by {record['operation']}")
            return (f"{name} {moved}; its other copy at {other['home']}/{other['name']} does not serve now. "
                    f"Deleting this one leaves the credential nowhere. Type {CONFIRM} to continue: ")
    return None


def local_homes(admin: Callable[[str, dict], dict] | None = None) -> move.Homes:
    """This computer's stores, as a move's Homes would hold them; a store not set up here is left out."""
    from .store import SecretStore
    from .team import TeamStore
    stores: dict[str, Any] = {}
    for home, kind in (("personal", SecretStore), ("team", TeamStore)):
        try:
            stores[home] = kind()
        except Exception:  # noqa: BLE001 - not set up on this computer
            stores[home] = None
    return move.Homes(personal=stores["personal"], team=stores["team"], admin=admin)

