"""The approval preview of an assignment request (design credential-admin-stage-2.md, R3; packet 2B).

  preview.diff(request, snapshot) -> dict
      the action-specific before-and-after an administrator sees before Approve, computed from the
      verified snapshot (secret_store.request.Snapshot) with the same function approval writes with
      (request.changed_access), so the preview is never a re-derivation. Raises SecretStoreError
      when the request itself does not verify against the snapshot's policy.

The result, for every action:
  {"id", "action", "cid", "name", "home", "by", "created_at", "expires_at", "request_hash",
   "stale": reason or None, "error": reason or None, "rows": [...], "lost": [...], "note": text or None,
   "templates": [...], "register": {...} or None, "delete": {...} or None}

  rows       one per access field, in the fixed order of the documents (owner, co-managers, direct
             people, templates, suspended, accounts of a per-person relay record, then the effective
             readers of a team credential or callers of a relay record, M2's functions):
             {"field", "before", "after", "changed", "added", "removed"}; owner is a login, accounts
             are "login: address" lines, the rest are logins or template ids sorted by name.
  lost       people who read or call before and not after, flagged in red by the page.
  note       the delegation note when a template is attached (R1): the administrators decide its
             future members; the people it gives the credential now are in templates.
  templates  every template named before or after: {"id", "name", "people", "retired"}, by name.
  register   {"name", "kind", "fields", "owner", "readers", "suspended_on"}: field names only, never a
             value; suspended_on lists every credential id that suspends the requester (R1), and
             request.approve refuses while it is not empty.
  delete     {"objects": [{"id", "kind"}], "indexes": [ids], "retire": cid, "move": {...} or None}: every
             object and index the approval tombstones or rewrites, the credential id retired for good, and,
             when this computer's move operations (moves) hold a move whose source is that credential,
             {"operation", "home", "name"} of it and its new copy, shown as "written by move <operation>;
             its new copy is <home>/<name>" (design credential-move-fix.md).

Names, logins, ids and account addresses only: the preview never opens an object. A stale request is
still described (with its reason) when its credential exists, so the administrator sees why; its
Approve is refused by request.approve."""

from __future__ import annotations

from typing import Any

NOTE = ("Attaching a template delegates who gets this credential to the administrators: everyone they "
        "put on the template later gets it too.")
ROWS = ("owner", "co_managers", "people", "templates", "suspended", "accounts")


def _fold(text: str) -> str:
    return text.lower()


def _row(name: str, before: Any, after: Any) -> dict:
    if isinstance(before, str) or before is None or isinstance(after, str):
        return {"field": name, "before": before, "after": after, "changed": before != after,
                "added": [], "removed": []}
    b, a = sorted(before, key=_fold), sorted(after, key=_fold)
    return {"field": name, "before": b, "after": a, "changed": b != a,
            "added": sorted(set(a) - set(b), key=_fold), "removed": sorted(set(b) - set(a), key=_fold)}


def _accounts(record: dict) -> list[str]:
    return [f"{p}: {a}" for p, a in sorted((record.get("accounts") or {}).items(), key=lambda i: _fold(i[0]))]


def _templates(policy_doc: dict, tids: set) -> list[dict]:
    found = []
    for tid in tids:
        t = policy_doc["templates"].get(tid)
        if isinstance(t, dict):
            found.append({"id": tid, "name": t["name"], "people": sorted(t["people"], key=_fold),
                          "retired": t["retired"]})
    return sorted(found, key=lambda t: (_fold(t["name"]), t["id"]))


def _name_of(snap: Any, cid: str, home: str) -> str | None:
    names = snap.relay_names() if home == "relay" else snap.names
    found = sorted(n for n, c in names.items() if c == cid)
    return found[0] if found else None


def _access_rows(doc: dict, snap: Any, out: dict) -> None:
    from secret_store import access
    from secret_store import request as requests
    before, after = requests.changed_access(doc, snap)
    policy_doc = snap.policy.doc
    for name in ROWS:
        if name == "accounts":
            if before.get("per_person") is True:
                out["rows"].append(_row("accounts", _accounts(before), _accounts(after)))
            continue
        out["rows"].append(_row(name, before[name], after[name]))
    if doc["home"] == "relay":
        label, was, now = "callers", access.callers(snap.policy, before), access.callers(snap.policy, after)
    else:
        label, was, now = "readers", access.readers_v2(policy_doc, before), access.readers_v2(policy_doc, after)
    out["rows"].append(_row(label, sorted(was), sorted(now)))
    out["lost"] = sorted(was - now, key=_fold)
    out["templates"] = _templates(policy_doc, set(before["templates"]) | set(after["templates"]))
    if set(after["templates"]) - set(before["templates"]):
        out["note"] = NOTE


def _suspended_on(snap: Any, person: str) -> list[str]:
    """Every credential id whose suspended list names person, in the team policy and the relay
    document the snapshot carries: the same documents request.authority reads (R1)."""
    found = {a.get("cid") for a in snap.policy.doc["assignments"].values()
             if isinstance(a, dict) and person in (a.get("suspended") or [])}
    for record in ((snap.relay or {}).get("credentials") or {}).values():
        if isinstance(record, dict) and person in (record.get("suspended") or []):
            found.add(record.get("cid"))
    return sorted(c for c in found if isinstance(c, str))


def _register(doc: dict, snap: Any, out: dict) -> None:
    from secret_store import access
    from secret_store.store_ops import new_assignment
    payload, owner = doc["payload"], doc["by"][0]
    readers = access.readers_v2(snap.policy.doc, new_assignment(doc["cid"], "static", owner))
    out["name"] = payload["name"]
    out["register"] = {"name": payload["name"], "kind": payload["kind"],
                       "fields": sorted(payload["fields"], key=_fold), "owner": owner,
                       "readers": sorted(readers, key=_fold), "suspended_on": _suspended_on(snap, owner)}


def _move_line(moves: Any, cid: str) -> dict | None:
    """The move of this computer whose source is cid (any stage but dropped) and its new copy, or None."""
    for record in moves or ():
        if record.get("stage") != "dropped" and (record.get("source") or {}).get("cid") == cid:
            dest = record.get("destination") or {}
            return {"operation": record.get("operation"), "home": dest.get("home"), "name": dest.get("name")}
    return None


def _delete(doc: dict, snap: Any, out: dict, moves: Any = None) -> None:
    from secret_store import access
    from secret_store import request as requests
    policy, cid = snap.policy, doc["cid"]
    oids = policy.by_cid[cid]
    out["delete"] = {"objects": [{"id": o, "kind": policy.doc["assignments"][o]["kind"]} for o in sorted(oids)],
                     "indexes": requests.credential_indexes(policy, cid), "retire": cid,
                     "move": _move_line(moves, cid)}
    readers = access.readers_v2(policy.doc, policy.doc["assignments"][oids[0]])
    out["rows"].append(_row("readers", sorted(readers), []))
    out["lost"] = sorted(readers, key=_fold)


def diff(request: dict, snapshot: Any, moves: Any = None) -> dict:
    """The before-and-after of one request against the verified snapshot (R3). moves: this computer's move
    records (secret_store.move.Operations.all), for the line a delete request a move wrote gains."""
    from secret_store import request as requests
    from secret_store.errors import SecretStoreError
    from secret_store.policy import object_hash
    doc = requests.check_request(request, snapshot.policy)
    out: dict[str, Any] = {
        "id": doc["id"], "action": doc["action"], "cid": doc["cid"], "name": _name_of(snapshot, doc["cid"], doc["home"]),
        "home": doc["home"], "by": f"{doc['by'][0]}/{doc['by'][1]}", "created_at": doc["created_at"],
        "expires_at": doc["expires_at"], "request_hash": object_hash(doc), "stale": requests.stale(doc, snapshot),
        "error": None, "rows": [], "lost": [], "note": None, "templates": [], "register": None, "delete": None}
    try:
        if doc["action"] == "register":
            _register(doc, snapshot, out)
        elif doc["action"] == "delete":
            _delete(doc, snapshot, out, moves)
        else:
            _access_rows(doc, snapshot, out)
    except (SecretStoreError, KeyError) as error:
        # The change no longer applies to the snapshot (the credential is gone, the record moved):
        # nothing to show but why. The message names ids and logins only.
        out["error"] = str(error) if isinstance(error, SecretStoreError) else f"credential {doc['cid']} is gone"
        out["rows"], out["lost"], out["templates"], out["note"] = [], [], [], None
    return out
