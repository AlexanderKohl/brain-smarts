"""The relay part of the admin page's inventory (design credential-admin-page.md 1.7; Stage 2 and 3),
split out of admin_page/inventory.py without a change of behaviour (credential skill 1.2.0,
SMART-RULE-0041). inventory.py imports these names back, so inventory._load_relay and the others
are the same functions as before.

  _load_relay(clone, client, team, team_groups, brain_root, pull, read, verify)
      (relay home, verified document or None, relay status or None, top-level relay object)
  _relay_credentials(doc, status, team_groups, policy_doc=None, person=None, admin=False) -> rows
  _connected(doc, status) -> {person: credentials connected to their own account}
  _condition(row, grants) -> what the conditional mutations send back, or None

Names, states, epochs and codes only; no value is read here.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

from . import health


def _relay_kind(record: dict) -> str:
    if record.get("per_person") is True:
        return "per-person-signin"
    return "shared-signin" if record.get("provider") in inv.OAUTH_PROVIDERS else "static"


def _whole(value: Any) -> int | None:
    return value if type(value) is int and 0 < value < 10 ** 18 else None


def _condition(row: Any, grants: list) -> dict | None:
    """What the conditional mutations send back (R5, R7): the row's {cid, incarnation, revision} and
    every grant's {person, incarnation, revision}, by person; None when the relay reports no row."""
    if not isinstance(row, dict):
        return None
    cid, incarnation, revision = row.get("cid"), _whole(row.get("incarnation")), _whole(row.get("revision"))
    if not (type(cid) is str and inv._NAME.fullmatch(cid) and incarnation and revision):
        return None
    found = []
    for g in grants:
        person, inc, rev = g.get("person"), _whole(g.get("incarnation")), _whole(g.get("revision"))
        if not (type(person) is str and inv._NAME.fullmatch(person) and inc and rev):
            return None  # a grant the page cannot name: the complete set cannot be shown (G4)
        state = g.get("state")
        found.append({"person": person, "incarnation": inc, "revision": rev,
                      "state": state if type(state) is str and inv._RELAY_STATE.fullmatch(state) else None})
    return {"cid": cid, "incarnation": incarnation, "revision": revision,
            "grants": sorted(found, key=lambda g: inv._fold(g["person"]))}


def _relay_credentials(doc: dict, status: dict | None, team_groups: dict, policy_doc: dict | None = None,
                       person: str | None = None, admin: bool = False) -> list[dict]:
    rows_by_name = {c.get("name"): c for c in (status or {}).get("credentials", []) if isinstance(c, dict)}
    grants_by_name: dict[str, list] = {}
    for g in (status or {}).get("grants", []) or []:
        if isinstance(g, dict):
            grants_by_name.setdefault(g.get("credential"), []).append(g)
    schema_2 = doc.get("schema") == 2 and isinstance(policy_doc, dict) and policy_doc.get("schema") == 2
    switched = {tuple(s) for s in (status or {}).get("switches", []) if isinstance(s, (list, tuple)) and len(s) == 2}
    rows = []
    for name, record in sorted((doc.get("credentials") or {}).items(), key=lambda item: inv._fold(item[0])):
        if not (type(name) is str and inv._NAME.fullmatch(name) and isinstance(record, dict)):
            continue
        named = [g for g in record.get("groups") or [] if g in team_groups]
        kind = _relay_kind(record)
        row = rows_by_name.get(name)
        relay: dict[str, Any] = {"disabled": ("credential", name) in switched}
        if isinstance(row, dict):
            if type(row.get("state")) is str and inv._RELAY_STATE.fullmatch(row["state"]):
                relay["state"] = row["state"]
            relay["ended"] = row.get("ended") is True
            relay["uncertain"] = row.get("uncertain") is True and not relay["ended"]
        if type(record.get("provider")) is str and inv._PROVIDER.fullmatch(record["provider"]):
            relay["provider"] = record["provider"]
        fields = row.get("fields") if isinstance(row, dict) else []
        condition = _condition(row, grants_by_name.get(name, []))
        if condition is not None:
            relay["condition"] = condition
        users = {"people": inv._names(p for g in named for p in team_groups[g]), "groups": inv._names(named)}
        found = {"name": name, "kind": kind, "home": "relay", "group": None,
                 "fields": sorted({f for f in fields or () if type(f) is str and inv._FIELD.fullmatch(f)}, key=inv._fold),
                 "users": users, "refresher": "the relay" if kind != "static" else None,
                 "health": health.of_relay_row(row) if status is not None else health.UNKNOWN,
                 "last_refresh": health.last_refresh(row), "relay": relay}
        if schema_2:
            from secret_store import access
            found["users"] = {"people": inv._names(access.readers_v2(policy_doc, record)), "groups": []}
            found["access"] = inv._access(policy_doc, record, person, admin)
        rows.append(found)
    return rows


def _connected(doc: dict, status: dict | None) -> dict[str, set[str]]:
    """{person: relay credentials connected to their own account}: serving, not ended, not uncertain,
    and made for the account the relay document assigns that person now (as assign.state)."""
    found: dict[str, set[str]] = {}
    for g in (status or {}).get("grants", []):
        if not isinstance(g, dict) or g.get("state") != "serving" or g.get("ended") or g.get("uncertain"):
            continue
        record = (doc.get("credentials") or {}).get(g.get("credential")) or {}
        assigned = str((record.get("accounts") or {}).get(g.get("person")) or "").lower()
        if assigned and assigned == str(g.get("account") or "").lower():
            found.setdefault(g.get("person"), set()).add(g.get("credential"))
    return found


def _load_relay(clone: Any, client: Any, team: Any, team_groups: dict, brain_root: Any,
                pull: Callable, read: Callable, verify: Callable) -> tuple[dict, dict | None, dict | None, dict]:
    """(relay home, verified document or None, relay status or None, top-level relay object)."""
    if clone is None or team is None or not (Path(clone) / ".git").is_dir():
        return (inv._home("not-configured", None, None, brain_root), None, None, {"state": "not configured"})
    try:
        pull(clone)
        doc = read(clone)
    except Exception:  # noqa: BLE001
        return (inv._home("failed", "clone-unavailable", inv.HOME_COMMANDS["relay"], brain_root), None, None,
                {"state": "not configured" if client is None else "not reachable", "code": "clone-unavailable"})
    if doc is None:
        return (inv._home("not-configured", None, inv.HOME_COMMANDS["relay"], brain_root), None, None,
                {"state": "not configured"})
    try:
        verify(doc, team.policy)
    except Exception:  # noqa: BLE001
        return (inv._home("failed", "verify-failed", inv.HOME_COMMANDS["relay"], brain_root), None, None,
                {"state": "not configured" if client is None else "not reachable", "code": "verify-failed",
                 "document_epoch": None})
    epoch = doc.get("epoch") if type(doc.get("epoch")) is int else None
    relay: dict[str, Any] = {"state": "not configured", "document_epoch": epoch, "relay_epoch": None,
                             "served_policy_epoch": None, "version": None}
    if client is None:
        return inv._home("loaded", epoch=epoch), doc, None, relay
    try:
        status = client.admin("status")
        if not isinstance(status, dict):
            raise TypeError("status")
    except Exception as error:  # noqa: BLE001
        code = "relay-not-reachable" if type(error).__name__ == "RelayUnreachable" else "relay-refused"
        relay.update({"state": "not reachable", "code": code})
        return inv._home("not-reachable", code, inv.HOME_COMMANDS["relay"], brain_root, epoch=epoch), doc, None, relay
    relay["state"] = "reachable"
    relay["relay_epoch"] = status.get("relay_epoch") if type(status.get("relay_epoch")) is int else None
    # The team policy epoch the relay pulled and verified (relay-status policy_epoch; credential skill 1.2.0):
    # what the page compares the team home's epoch with to say whether a change is served yet.
    served = status.get("policy_epoch")
    relay["served_policy_epoch"] = served if type(served) is int else None
    version = status.get("version")
    relay["version"] = version if type(version) is str and inv._VERSION.fullmatch(version) else None
    if status.get("state") == "invalid":
        relay["code"] = "relay-refused"  # it refuses every call: a newer version does not verify
    return inv._home("loaded", epoch=epoch), doc, status, relay


# Last, so that either module may be imported first (inventory imports these functions at its end).
from . import inventory as inv  # noqa: E402
