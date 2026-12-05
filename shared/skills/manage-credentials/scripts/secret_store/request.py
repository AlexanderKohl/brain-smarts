"""Assignment requests of a schema-2 team (design credential-admin-stage-2.md, R2 to R4): "the owner
asks, an administrator approves".

  request.snapshot(store, relay_doc=None, relay_applied=()) -> Snapshot
      the verified state a request is made, previewed and approved against: the team policy, the
      checkpoint's object hashes, the names this computer reads, the verified relay document (or
      None) and every request id applied in a verified version (team history and relay_applied).
  request.make(store, action, payload, *, cid=None, home="team", relay_doc=None, values=None,
               kinds=None, now=None) -> path
      a signed requests/<id>.request.json (and, for register, the staged requests/<id>.object.json)
      written to the team repository. register takes the values to seal through values (and kinds);
      its payload names only "name" and "kind".
  request.list(store, snap=None, now=None) -> list[dict]
      every request file, checked, with its state: waiting, stale, expired, applied (cleanup
      pending) or invalid; oldest first (a queue is a sequence, SMART-RULE-0027).
  request.stale(request, snapshot, now=None) -> str | None
      why the request no longer holds against the snapshot (expired, applied, or a base field that
      moved), or None.
  request.accept_transfer(store, request_id) -> path
      the transfer's new owner signs requests/<id>.accept.json.
  request.approve(store, request_id, snapshot, request_hash, *, publish=None, now=None) -> dict
      an administrator applies the request bound to its hash and to the snapshot the preview showed;
      everything is checked again under the change lock after synchronisation, on every retry.
      Team home: one commit (policy naming the id in applied_requests, objects, indexes, the request
      files deleted). Relay home: the relay version naming the id is published and confirmed first
      (publish(apply, message)); the files are then removed by cleanup, which may stay pending.
  request.decline(store, request_id) -> None
      an administrator (or the requester) removes the request's files.
  request.cleanup(store, relay_applied=()) -> list[str]
      idempotent: removes the files of every request applied in a verified version, and staged or
      acceptance files whose request is gone; the removed ids, sorted.

The signed fields decide time, never the file's dates. A request file holds names, ids, hashes and
times; only a register request's staged object holds values, sealed to the readers the approved
credential will have. Nothing here prints or returns a value."""

from __future__ import annotations

import builtins
import copy
import re
import secrets
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable, Iterable

from . import access, canonical, keys, provider_profiles, signing, static_fields
from .errors import SecretStoreError
from .policy import HASH, NAME, REQUEST_ID, SCHEMA_2, Policy, object_hash, sign_policy
from .request_check import (
    SCHEMA, TYPE, ACTIONS, HOMES, TEAM_ONLY, RELAY_ONLY, FIELDS, BASE_FIELDS, REGISTER_BASE_FIELDS,
    REGISTER_FIELDS, LIFETIME, EMAIL, FOLDER, path_of, _refuse, _require, _name, _label, _int,
    _time, _check_payload, _check_hash_list, _check_base, check_request,
)

ACCEPT_TYPE = "transfer-accept"
ACCEPT_FIELDS = frozenset({"type", "request", "request_hash", "by", "signature"})
SUFFIXES = ("request", "accept", "object")
_FILE = re.compile(r"([0-9a-f]{16})\.(request|accept|object)\.json")
_GRANT_SUFFIX = "#grant"  # oauth_ops.GRANT_SUFFIX: a sign-in's grant name in a person index


def _now(now: datetime | None) -> datetime:
    return (now or datetime.now().astimezone()).replace(microsecond=0)


# -- the snapshot ---------------------------------------------------------------------------------
@dataclass(frozen=True)
class Snapshot:
    """The verified state a request is judged against. objects: checkpoint entries by object id
    ({"revision", "hash"}); names: entry name -> credential id of every live credential the taker
    reads (an administrator reads every one); relay: the verified relay document or None; applied:
    every request id a verified version names in applied_requests."""
    policy: Policy
    objects: dict
    names: dict = field(default_factory=dict)
    relay: dict | None = None
    applied: frozenset = frozenset()

    def relay_names(self) -> dict:
        records = (self.relay or {}).get("credentials") or {}
        return {n: r["cid"] for n, r in records.items() if isinstance(r, dict) and isinstance(r.get("cid"), str)}


def _store_names(store: Any) -> dict[str, str]:
    found = {}
    for name, oid in store._index().items():
        cid = store.policy.credential_of(oid)
        if not name.endswith(_GRANT_SUFFIX) and cid is not None:
            found[name] = cid
    return found


def team_applied(store: Any) -> set[str]:
    """Every request id a policy of the clone's history names: each commit there was verified by the
    store's synchronisation before it was followed."""
    found: set[str] = set()
    for commit in store.repo.commits():
        doc = store.repo.read_at(commit, "policy.json")
        if isinstance(doc, dict) and doc.get("schema") == SCHEMA_2:
            found |= {r for r in doc.get("applied_requests", []) if isinstance(r, str)}
    return found


def relay_applied(versions: Iterable[dict]) -> set[str]:
    """Request ids named by a chain of relay versions, newest first. The newest must already be
    verified (document.verify); each older one is taken only while its hash is the previous hash of
    the one after it, so the walk stays on the verified chain. A break refuses."""
    found: set[str] = set()
    expected = None
    for doc in versions:
        if expected is not None and object_hash(doc) != expected:
            raise SecretStoreError("the relay history does not chain to the verified relay document")
        found |= {r for r in doc.get("applied_requests", []) if isinstance(r, str) and REQUEST_ID.fullmatch(r)}
        expected = doc.get("previous")
        if expected is None:
            break
    return found


def relay_history(clone: Path) -> list[dict]:
    """Every version of relay.json in the relay clone's history, newest first (for relay_applied)."""
    import child_process
    log = child_process.run(["git", "-C", str(clone), "log", "--format=%H", "--", "relay.json"], capture_output=True)
    if log.returncode != 0:
        raise SecretStoreError("the relay clone's history cannot be read")
    versions = []
    for commit in log.stdout.decode("ascii").split():
        shown = child_process.run(["git", "-C", str(clone), "show", f"{commit}:relay.json"], capture_output=True)
        if shown.returncode == 0:
            versions.append(canonical.loads(shown.stdout))
    return versions


def snapshot(store: Any, relay_doc: dict | None = None, relay_applied_ids: Iterable[str] = (),
             history: bool = True) -> Snapshot:
    """The opened store's verified state; relay_doc is checked with document.verify first."""
    _ready(store)
    if relay_doc is not None:
        from team_relay import document
        document.verify(relay_doc, store.policy)
    applied = (team_applied(store) if history else set()) | set(store.policy.doc.get("applied_requests", []))
    return Snapshot(store.policy, copy.deepcopy(store.checkpoint.objects), _store_names(store),
                    copy.deepcopy(relay_doc), frozenset(applied | set(relay_applied_ids)))


# -- the base of a request (R2) -------------------------------------------------------------------
def relay_record(relay: dict | None, cid: str) -> tuple[str, dict]:
    """(name, record) of the relay record with credential id cid."""
    for name, record in ((relay or {}).get("credentials") or {}).items():
        if isinstance(record, dict) and record.get("cid") == cid:
            return name, record
    raise SecretStoreError(f"request refused: the relay document has no credential {cid}")


def _team_assignment(policy: Policy, cid: str) -> dict:
    oids = policy.by_cid.get(cid)
    if not oids:
        raise SecretStoreError(f"request refused: there is no credential {cid}")
    return {oid: policy.doc["assignments"][oid] for oid in oids}


def credential_indexes(policy: Policy, cid: str) -> list[str]:
    """The person index of everyone who reads cid (every index naming it, L1), by login."""
    return [policy.person_index_id(login) for login in sorted(policy.doc["people"])
            if login in policy.credential_people(cid)]


def base_of(snap: Snapshot, cid: str, home: str) -> dict:
    """The base of an access request against snap: the policy, for a relay home the relay document
    and its record, for a team home every object of the credential and every index naming it. A team
    home's request does not bind the relay document (its approval never touches it)."""
    policy = snap.policy
    base = {"policy_epoch": policy.epoch, "policy_hash": policy.hash, "relay_epoch": None, "relay_hash": None}
    if home == "relay":
        _name_, record = relay_record(snap.relay, cid)
        base.update(relay_epoch=snap.relay["epoch"], relay_hash=object_hash(snap.relay),
                    assignment_hash=object_hash(record), targets=[], indexes=[])
        return base
    assignment = _team_assignment(policy, cid)
    base["assignment_hash"] = object_hash(assignment)
    base["targets"] = [{"id": oid, "hash": snap.objects.get(oid, {}).get("hash")} for oid in sorted(assignment)]
    base["indexes"] = [{"id": oid, "hash": snap.objects.get(oid, {}).get("hash")}
                       for oid in credential_indexes(policy, cid)]
    return base


def register_base(snap: Snapshot, cid: str, name: str) -> dict:
    return {"policy_epoch": snap.policy.epoch, "policy_hash": snap.policy.hash, "absent": {"cid": cid, "name": name}}


def request_hash(doc: dict) -> str:
    return object_hash(doc)


# -- authority and the change itself (shared with the preview) -------------------------------------
def access_of(doc: dict, snap: Snapshot) -> dict:
    """The access fields the request changes, as they are in snap: a team credential's (every object
    carries the same), or the whole relay record (its accounts and the rest included)."""
    if doc["home"] == "relay":
        return copy.deepcopy(relay_record(snap.relay, doc["cid"])[1])
    first = _team_assignment(snap.policy, doc["cid"])
    return copy.deepcopy({f: first[sorted(first)[0]][f] for f in access.ACCESS_FIELDS})


def suspended_on(snap: Snapshot, person: str) -> list[str]:
    """Every credential id whose suspended list names person: the team policy's credentials and,
    when the snapshot carries one, the relay document's records (R1)."""
    found = {a.get("cid") for a in snap.policy.doc["assignments"].values()
             if isinstance(a, dict) and person in (a.get("suspended") or [])}
    for record in ((snap.relay or {}).get("credentials") or {}).values():
        if isinstance(record, dict) and person in (record.get("suspended") or []):
            found.add(record.get("cid"))
    return sorted(c for c in found if isinstance(c, str))


def authority(doc: dict, snap: Snapshot) -> None:
    """R2: the requester must be owner or co-manager and not suspended (register: any enrolled
    person who is suspended on no credential, R1); an administrator's own change is applied at once
    and needs no request."""
    person = doc["by"][0]
    policy = snap.policy.doc
    _require(person in policy["people"], f"{person} is not in the team policy")
    if doc["action"] == "register":
        held = suspended_on(snap, person)
        _require(not held, f"{person} is suspended on credential {', '.join(held)}, so registers nothing")
        return
    _require(person in access.managers_v2(policy, access_of(doc, snap)),
             f"{person} is not an owner or co-manager of credential {doc['cid']}, or is suspended on it")


def edit(fields: dict, action: str, payload: dict, policy_doc: dict) -> None:
    """Apply one access action to fields (a team credential's access fields or a relay record), as
    an administrator's own change does (team.share, co_manager, transfer; relay_account). Refuses a
    change that changes nothing, or that the documents would refuse."""
    before = copy.deepcopy(fields)
    people = policy_doc["people"]
    if action in ("share", "unshare"):
        if "template" in payload:
            template = policy_doc["templates"].get(payload["template"])
            _require(template is not None, f"there is no template {payload['template']}")
            _require(action == "unshare" or not template["retired"], f"template {template['name']} is retired")
            target, value = "templates", payload["template"]
        else:
            _require(action == "unshare" or payload["person"] in people, f"{payload['person']} is not enrolled")
            target, value = "people", payload["person"]
        current = [v for v in fields[target] if v != value]
        fields[target] = sorted(current + [value]) if action == "share" else current
    elif action == "co-manager":
        person = payload["person"]
        _require(person != fields["owner"], f"{person} owns the credential")
        _require(not payload["add"] or person in people, f"{person} is not enrolled")
        current = [v for v in fields["co_managers"] if v != person]
        fields["co_managers"] = sorted(current + [person]) if payload["add"] else current
    elif action == "transfer":
        to, old = payload["to"], fields["owner"]
        _require(to in people, f"{to} is not enrolled")
        _require(to not in fields["suspended"], f"{to} is suspended on the credential")
        fields["owner"] = to
        fields["co_managers"] = sorted({c for c in fields["co_managers"] if c != to} | ({old} if old != to else set()))
    elif action == "account":
        _require(fields.get("per_person") is True, "the relay record is not per-person")
        accounts = dict(fields.get("accounts") or {})
        person = payload["person"]
        if payload.get("remove"):
            accounts.pop(person, None)
        else:
            account = payload["account"]
            taken = [p for p, a in accounts.items() if p != person and str(a).lower() == account.lower()]
            _require(not taken, f"{account} is already {taken[0] if taken else ''}'s account; each person needs "
                                "their own")
            accounts[person] = account
        fields["accounts"] = dict(sorted(accounts.items()))
    else:
        _refuse(f"{action} is not an access action")
    for name in ("co_managers", "people", "templates", "suspended"):
        fields[name] = sorted(set(fields[name]))
    _require(fields != before, "the request changes nothing")


def changed_access(doc: dict, snap: Snapshot) -> tuple[dict, dict]:
    """(before, after) of the access the request changes, computed from snap: what the preview shows
    and what approval writes."""
    before = access_of(doc, snap)
    after = copy.deepcopy(before)
    edit(after, doc["action"], doc["payload"], snap.policy.doc)
    return before, after


# -- staleness (R2, R3) -------------------------------------------------------------------------------
def stale(doc: dict, snap: Snapshot, now: datetime | None = None) -> str | None:
    """Why the request no longer holds against snap, or None. Checked in this order: expiry, applied
    already, then each base field (policy, relay, the credential's access, each object, each index);
    a register request: the policy and the verified absence of its id and name."""
    if _now(now) >= _time(doc["expires_at"]):
        return "expired: make a new request"
    if doc["id"] in snap.applied:
        return "applied already"
    base, policy = doc["base"], snap.policy
    if (base["policy_epoch"], base["policy_hash"]) != (policy.epoch, policy.hash):
        return "the team policy changed since the request was made"
    if doc["action"] == "register":
        absent = base["absent"]
        if absent["cid"] in policy.by_cid or absent["cid"] in policy.doc["retired_cids"]:
            return f"credential id {absent['cid']} exists"
        if absent["name"] in snap.names:
            return f"a credential named {absent['name']} exists"
        return None
    try:
        now_base = base_of(snap, doc["cid"], doc["home"])
    except SecretStoreError:
        return f"credential {doc['cid']} no longer exists"
    if (base["relay_epoch"], base["relay_hash"]) != (now_base["relay_epoch"], now_base["relay_hash"]):
        return "the relay document changed since the request was made"
    if base["assignment_hash"] != now_base["assignment_hash"]:
        return "the credential's access changed since the request was made"
    for kind, label in (("targets", "object"), ("indexes", "index")):
        if base[kind] != now_base[kind]:
            moved = sorted({i["id"] for i in base[kind]} ^ {i["id"] for i in now_base[kind]}
                           | {a["id"] for a, b in zip(base[kind], now_base[kind]) if a != b})
            return f"{label} {', '.join(moved)} changed since the request was made"
    return None


# -- files in the team clone ------------------------------------------------------------------------
def _ready(store: Any) -> Any:
    if store.policy is None:
        store.open()
    return store


def _require_schema_2(store: Any) -> None:
    _require(store.policy.schema == SCHEMA_2, "this team still shares through groups; migrate it to templates first")


def _read(store: Any, rel: str) -> dict | None:
    path = Path(store.clone) / rel
    if not path.is_file():
        return None
    try:
        return canonical.loads(path.read_bytes())
    except (SecretStoreError, OSError):
        return {}


def _existing(store: Any, rid: str) -> list[str]:
    return [path_of(rid, s) for s in SUFFIXES if (Path(store.clone) / path_of(rid, s)).is_file()]


def read_request(store: Any, rid: str) -> dict:
    _require(isinstance(rid, str) and REQUEST_ID.fullmatch(rid) is not None, "the request id is malformed")
    doc = _read(store, path_of(rid))
    _require(doc is not None, f"there is no request {rid}")
    check_request(doc, store.policy)
    _require(doc["id"] == rid, "the request's id does not match its file")
    return doc


def _is_admin(store: Any) -> bool:
    return store.policy.is_admin_key(keys.key_id(store._identity().ed25519.public_key()))


def _remove(store: Any, rid: str) -> bool:
    """One commit removing the request's files; False when there was nothing to remove."""
    removed = []

    def build() -> tuple[dict, str]:
        found = _existing(store, rid)
        _require(bool(found), "nothing to remove")
        removed[:] = found
        return {p: None for p in found}, "update"
    if not _existing(store, rid):
        return False
    store._write(build)
    return bool(removed)


# -- making a request ------------------------------------------------------------------------------
def draft(snap: Snapshot, by: tuple[str, str], signer: Any, action: str, payload: dict, cid: str,
          home: str = "team", now: datetime | None = None, rid: str | None = None,
          lifetime: timedelta = LIFETIME) -> dict:
    """The signed request (pure: no file is written). Its authority and change are checked against
    snap first, so a request the approval would refuse is never made."""
    rid = rid or secrets.token_hex(8)
    created = _now(now)
    doc = {"schema": SCHEMA, "type": TYPE, "id": rid, "repository": snap.policy.repository, "cid": cid,
           "home": home, "by": [by[0], by[1]], "created_at": created.isoformat(),
           "expires_at": (created + lifetime).isoformat(), "action": action, "payload": copy.deepcopy(payload)}
    _require(action in ACTIONS, f"unknown action {action!r}")
    _check_payload(action, doc["payload"], rid)
    if action == "register":
        doc["base"] = register_base(snap, cid, payload["name"])
    else:
        doc["base"] = base_of(snap, cid, home)
    signed = signing.sign(doc, signer)
    check_request(signed, snap.policy)
    _require(keys.key_id(signer.public_key()) == snap.policy.computers[(by[0], by[1])][1],
             "the signer is not this computer's key")
    authority(signed, snap)
    if action == "register":
        reason = stale(signed, snap, created)
        _require(reason is None, reason or "")
    elif action != "delete":  # a delete changes no access field: it retires the credential (R4)
        changed_access(signed, snap)
    return signed


def _staged(snap: Snapshot, owner: str, cid: str, values: dict, kinds: dict | None, signer: Any) -> dict:
    """A register request's object: sealed, at the epoch after the base, to the readers the approved
    assignment will have (the requester's computers, every administrator, the recovery key)."""
    from .store_ops import new_assignment, new_object_id, seal_object
    exposed = sorted(set(values) & provider_profiles.grant_fields())
    _require(not exposed, f"{', '.join(exposed)} is a grant field and never goes in a plain entry")
    _require(bool(values) and all(isinstance(k, str) and k and isinstance(v, str) for k, v in values.items()),
             "fields must be named text values")
    policy = snap.policy
    oid = new_object_id(policy)
    future = copy.deepcopy(policy.doc)
    future.pop("endorsement", None)
    future["assignments"][oid] = new_assignment(cid, "static", owner)
    future.update(epoch=policy.epoch + 1, previous=policy.hash, applied_requests=[], cites=[])
    payload = static_fields.merged(None, values, kinds if kinds is not None else {f: "text" for f in values})
    return seal_object(Policy(future), oid, "static", payload, signer, None)


def make(store: Any, action: str, payload: dict, *, cid: str | None = None, home: str = "team",
         relay_doc: dict | None = None, values: dict | None = None, kinds: dict | None = None,
         now: datetime | None = None) -> str:
    """Write a signed request of this computer's person to the team repository; returns its path."""
    from .store_ops import new_cid
    _ready(store)
    _require_schema_2(store)
    me = store._identity()
    _require(me.person not in store.policy.doc["administrators"],
             "an administrator's own change is applied at once; it needs no request")
    signer = me.ed25519
    if action == "register":
        _require(isinstance(payload, dict) and set(payload) == {"name", "kind"},
                 "a register request names a name and a kind; the values come through values")
        _require(payload["kind"] == "static", "only a static credential is registered by request; an "
                 "administrator creates a sign-in (G6)")
        _require(values is not None, "a register request needs the values to seal")
    else:
        _require(cid is not None, "name the credential the request is about")
    rid = secrets.token_hex(8)
    while _existing(store, rid) or rid in store.policy.doc["applied_requests"]:
        rid = secrets.token_hex(8)

    def build() -> tuple[dict, str]:
        # After the write's own synchronisation: the base is the state the request lands on.
        snap = snapshot(store, relay_doc, history=False)
        files: dict = {}
        body, target = payload, cid
        if action == "register":
            target = new_cid(store.policy)
            staged = _staged(snap, me.person, target, values, kinds, signer)
            body = {"name": payload["name"], "kind": "static", "fields": sorted(values),
                    "staged_object": path_of(rid, "object"), "object_hash": object_hash(staged),
                    "target_epoch": store.policy.epoch + 1}
            files[path_of(rid, "object")] = staged
        files[path_of(rid)] = draft(snap, (me.person, me.computer), signer, action, body, target, home, now, rid)
        return files, "update"
    store._write(build)
    return path_of(rid)


def accept_transfer(store: Any, rid: str) -> str:
    """The new owner's acceptance of a transfer (R2): requests/<id>.accept.json, signed by their key."""
    _ready(store)
    doc = read_request(store, rid)
    me = store._identity()
    _require(doc["action"] == "transfer" and doc["payload"]["to"] == me.person,
             "only the person a transfer names accepts it")
    accept = {"type": ACCEPT_TYPE, "request": rid, "request_hash": object_hash(doc), "by": [me.person, me.computer]}
    signed = signing.sign(accept, me.ed25519)
    store._write(lambda: ({path_of(rid, "accept"): signed}, "update"))
    return path_of(rid, "accept")


def check_acceptance(doc: dict, accept: Any, policy: Policy) -> None:
    """A transfer is approvable only with the acceptance its new owner signed for this request."""
    _require(isinstance(accept, dict) and set(accept) == ACCEPT_FIELDS and accept["type"] == ACCEPT_TYPE,
             "the transfer has no well-formed acceptance by its new owner")
    by = accept["by"]
    _require(accept["request"] == doc["id"] and accept["request_hash"] == object_hash(doc),
             "the acceptance is for another request")
    _require(isinstance(by, builtins.list) and len(by) == 2 and by[0] == doc["payload"]["to"]
             and (by[0], by[1]) in policy.computers, "the acceptance is not by the transfer's new owner")
    try:
        policy.verify(accept, policy.computers[(by[0], by[1])][1])
    except SecretStoreError:
        _refuse("the acceptance's signature is not the new owner's computer key")


# -- listing -----------------------------------------------------------------------------------------
def list_requests(store: Any, snap: Snapshot | None = None, now: datetime | None = None) -> builtins.list:
    """Every request in the team clone: {"id", "state", "action", "cid", "home", "by", "created_at",
    "expires_at", "payload", "reason", "accepted"}; an invalid one carries its id and state only.
    state: waiting, stale, expired, applied (cleanup pending) or invalid. Oldest first, then by id."""
    _ready(store)
    snap = snap or snapshot(store)
    folder = Path(store.clone) / FOLDER
    ids = sorted({m.group(1) for p in (folder.iterdir() if folder.is_dir() else ())
                  if (m := _FILE.fullmatch(p.name)) and m.group(2) == "request"})
    found = []
    for rid in ids:
        try:
            doc = read_request(store, rid)
        except SecretStoreError:
            found.append({"id": rid, "state": "invalid", "created_at": None})
            continue
        reason = stale(doc, snap, now)
        state = ("applied" if reason == "applied already" else "expired" if reason and reason.startswith("expired")
                 else "stale" if reason else "waiting")
        accepted = None
        if doc["action"] == "transfer":
            try:
                check_acceptance(doc, _read(store, path_of(rid, "accept")), store.policy)
                accepted = True
            except SecretStoreError:
                accepted = False
        payload = {k: v for k, v in doc["payload"].items() if k not in ("staged_object", "object_hash")}
        found.append({"id": rid, "state": state, "action": doc["action"], "cid": doc["cid"], "home": doc["home"],
                      "by": f"{doc['by'][0]}/{doc['by'][1]}", "created_at": doc["created_at"],
                      "expires_at": doc["expires_at"], "payload": payload, "reason": reason, "accepted": accepted})
    found.sort(key=lambda r: (r["created_at"] is None, _time(r["created_at"]) if r["created_at"] else 0, r["id"]))
    return found


# -- approval ----------------------------------------------------------------------------------------
def _mark_applied(files: dict, rid: str, signer: Any) -> None:
    """The policy of the commit names the request in applied_requests; re-signed (objects in the
    commit bind its epoch, never its hash)."""
    doc = {k: v for k, v in files["policy.json"].items() if k != "signature"}
    doc["applied_requests"] = sorted(set(doc["applied_requests"]) | {rid})
    files["policy.json"] = sign_policy(doc, signer)


def _check_staged(store: Any, doc: dict, staged: Any, result: Policy) -> str:
    """R4: the staged object's signature, readers, hash, credential id, name and target epoch, and its
    field names, before it joins the commit. Returns its object id."""
    from .accept_rules import check_object_shape
    payload = doc["payload"]
    _require(isinstance(staged, dict), "the staged object is missing")
    try:
        check_object_shape(staged, str(staged.get("id")))
    except SecretStoreError:
        _refuse("the staged object is malformed")
    oid = staged["id"]
    requester = store.policy.computers[(doc["by"][0], doc["by"][1])][1]
    _require(object_hash(staged) == payload["object_hash"], "the staged object is not the one the request names")
    _require(staged["kind"] == "static" and staged["group"] == doc["cid"] and staged["revision"] == 1
             and staged["previous"] is None and staged["operation"] is None
             and staged["repository"] == result.repository, "the staged object is not a new static credential")
    _require(staged["policy_epoch"] == payload["target_epoch"] == result.epoch,
             "the staged object's epoch is not the approval's epoch")
    _require(staged["writer"] == requester, "the staged object is not signed by the requester's computer")
    try:
        store.policy.verify(staged, requester)
    except SecretStoreError:
        _refuse("the staged object's signature does not verify")
    _require(sorted(r["key"] for r in staged["readers"]) == result.readers_for(oid),
             "the staged object's readers are not the readers of the approved credential")
    values, _kinds = static_fields.split(store._open_object(staged))
    _require(sorted(values) == sorted(payload["fields"]), "the staged object's fields are not the request's")
    return oid


def _team_files(store: Any, doc: dict, live: Snapshot, signer: Any) -> dict:
    from .delete_ops import _tombstone_commit_2
    from .store_ops import build_policy_change, new_assignment
    policy, entries, rid, cid = store.policy, store.checkpoint.objects, doc["id"], doc["cid"]

    def open_payload(oid: str) -> dict:
        return store._open_object(store._tree_object(oid, store.checkpoint))
    if doc["action"] == "delete":
        files, _message = _tombstone_commit_2(policy, entries, set(policy.by_cid[cid]), f"credential {cid}", signer,
                                              open_payload)
    elif doc["action"] == "register":
        staged = _read(store, doc["payload"]["staged_object"])
        oid = staged.get("id") if isinstance(staged, dict) else None
        _require(_name(oid) and oid not in policy.doc["assignments"] and oid not in policy.doc["retired"],
                 "the staged object's id is taken")

        def register(d: dict) -> None:
            d["assignments"][oid] = new_assignment(cid, "static", doc["by"][0])
        files = build_policy_change(policy, entries, register, signer, open_payload,
                                    names={cid: doc["payload"]["name"]})
        _check_staged(store, doc, staged, Policy(files["policy.json"]))
        files[f"objects/{oid}.json"] = staged
    else:
        _before, after = changed_access(doc, live)

        def change(d: dict) -> None:
            for a in d["assignments"].values():
                if a["cid"] == cid:
                    a.update({f: copy.deepcopy(after[f]) for f in access.ACCESS_FIELDS})
        files = build_policy_change(policy, entries, change, signer, open_payload)
    _mark_applied(files, rid, signer)
    files.update({p: None for p in _existing(store, rid)})
    return files


def _default_publish(store: Any) -> Callable[[Callable[[dict], None], str], None]:
    from team_relay import document
    clone, signer = document.clone_path(), store._identity().ed25519

    def publish(apply: Callable[[dict], None], message: str) -> None:
        if document.change(clone, store.policy, signer, apply, message) is None:
            _refuse("the relay document already holds the change")
    return publish


def approve(store: Any, rid: str, snap: Snapshot, shown_hash: str, *,
            publish: Callable[[Callable[[dict], None], str], None] | None = None,
            now: datetime | None = None) -> dict:
    """Apply the request as an administrator, bound to the hash the preview showed and to snap (its
    base must hold there and again in the live state under the change lock, on every retry). Returns
    {"id", "state"}: "applied", or "applied-cleanup-pending" when a relay approval is published and
    confirmed but its files could not be removed yet (cleanup removes them later)."""
    from .team import _require_admin
    _ready(store)
    _require_schema_2(store)
    _require_admin(store)
    doc = read_request(store, rid)
    _require(object_hash(doc) == shown_hash, "the request is not the one the preview showed")
    reason = stale(doc, snap, now)
    _require(reason is None, reason or "")
    authority(doc, snap)
    if doc["action"] == "transfer":
        check_acceptance(doc, _read(store, path_of(rid, "accept")), store.policy)
    if doc["home"] == "relay":
        return _approve_relay(store, doc, snap, publish or _default_publish(store), now)
    signer = store._identity().ed25519

    def build() -> tuple[dict, str]:
        # After the write's own synchronisation, under the repository lock: everything again.
        current = read_request(store, rid)
        _require(object_hash(current) == shown_hash, "the request changed since the preview")
        # The relay document the approval was judged against stays in the second check, so a
        # suspension on a relay record still refuses a register here (review round 2, low).
        live = Snapshot(store.policy, store.checkpoint.objects, _store_names(store), snap.relay,
                        frozenset(snap.applied | set(store.policy.doc["applied_requests"])))
        why = stale(current, live, now)
        _require(why is None, why or "")
        authority(current, live)
        if current["action"] == "transfer":
            check_acceptance(current, _read(store, path_of(rid, "accept")), store.policy)
        return _team_files(store, current, live, signer), "policy"
    store._write(build)
    return {"id": rid, "state": "applied"}


def _approve_relay(store: Any, doc: dict, snap: Snapshot, publish: Callable, now: datetime | None) -> dict:
    rid, base = doc["id"], doc["base"]
    _before, after = changed_access(doc, snap)

    def apply(next_doc: dict) -> None:
        # Inside the relay's change lock, on the version GitHub holds (next_version's copy of it): the
        # chain is linear, so its epoch names it; the record, the policy and the change are re-checked.
        _ready(store)
        _require(next_doc["epoch"] == base["relay_epoch"], "the relay document changed since the request was made")
        _require((store.policy.epoch, store.policy.hash) == (base["policy_epoch"], base["policy_hash"]),
                 "the team policy changed since the request was made")
        name, record = relay_record(next_doc, doc["cid"])
        _require(object_hash(record) == base["assignment_hash"], "the credential's access changed since the "
                 "request was made")
        next_doc["credentials"][name] = copy.deepcopy(after)
        next_doc["applied_requests"] = sorted(set(next_doc.get("applied_requests") or []) | {rid})
    publish(apply, f"Request {rid}")
    try:
        _remove(store, rid)
    except SecretStoreError:
        return {"id": rid, "state": "applied-cleanup-pending"}
    return {"id": rid, "state": "applied"}


def decline(store: Any, rid: str) -> None:
    """Remove a request's files: an administrator declines it, or the requester withdraws it."""
    _ready(store)
    doc = read_request(store, rid)
    _require(_is_admin(store) or doc["by"][0] == store._identity().person,
             "only an administrator or the requester removes a request")
    _remove(store, rid)


def cleanup(store: Any, relay_applied_ids: Iterable[str] = ()) -> builtins.list:
    """Remove, in one commit, the files of every request a verified version names as applied (the
    team's history and relay_applied_ids), and acceptance or staged files whose request is gone.
    Idempotent: nothing to remove makes no commit. Returns the removed ids, sorted."""
    _ready(store)
    applied = team_applied(store) | set(relay_applied_ids)
    removed: builtins.list = []

    def doomed() -> dict:
        folder = Path(store.clone) / FOLDER
        files: dict[str, set] = {}
        for p in folder.iterdir() if folder.is_dir() else ():
            m = _FILE.fullmatch(p.name)
            if m:
                files.setdefault(m.group(1), set()).add(m.group(2))
        return {rid: s for rid, s in files.items() if rid in applied or "request" not in s}

    def build() -> tuple[dict, str]:
        gone = doomed()
        _require(bool(gone), "nothing to remove")
        removed[:] = sorted(gone)
        return {path_of(rid, s): None for rid, kinds in gone.items() for s in kinds}, "update"
    if doomed():
        store._write(build)
    return removed


list = list_requests  # noqa: A001 - the interface's name (design P, packet 2B); builtins.list is used above
