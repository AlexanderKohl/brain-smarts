"""Moves of a static credential between homes (design credential-admin-stage-3.md, V and V1): copy,
verify, switch, retire; the source is never retired before the destination is verified.

  to_team(homes, name, source="personal"|"relay", values=None)      personal or relay -> team vault
  to_personal(homes, name, source="team"|"relay", values=None)      team or relay -> personal vault
  to_relay(homes, name, credential, private, source="personal"|"team")  a vault -> the relay
  resume(operation, homes)                                           continue an open move
  drop(operation, homes)                                             before verified: remove the destination
  handover_retire(store, operations)                                 step 7 of the sign-in handover (3A Hooks)

One operation record per move (V1) in <checkpoint folder>/operations.json: operation id, source and
destination (home, name, group, object id or relay cid, revision), and a stage in step order: copied,
verified, switched, retire-committed, retire-on-GitHub, finished (dropped ends a move that never reached
verified). A stage is written before the step it names is taken, so a restart repeats the step, and every
step is safe to repeat: a copy that is already there is found, not written twice; a retire whose id no
longer resolves is on GitHub. The record holds names, ids and revisions, never a value. The move is
finished only when the source no longer resolves: the store's verified state does not hold its object
id, or relay-status has no row with its cid.

Retirement is the Stage 2 administrator transaction (R4, delete_ops.retire): an administrator's commit,
or a team member's delete request that waits for one. A copy into the team vault is an administrator's
put, or a member's register request (R4) sealed from the source's values. A relay mutation (advance,
relay-serve, relay-delete) carries {cid, incarnation, revision} read from relay-status at that step, and a
delete the complete grant set. While the relay reports migration-incomplete, or is older than 0.8.0,
every move that involves the relay is refused. Sign-ins are not moved here: a rotating one is handed over
(team_relay/handover.py); one that keeps its refresh token is signed in afresh at its new home."""

from __future__ import annotations

import datetime
import json
import re
import secrets
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable, Iterator

from . import delete_ops, fileio
from .errors import SecretStoreError

SCHEMA = 1
STAGES = ("copied", "verified", "switched", "retire-committed", "retire-on-GitHub", "finished")
ENDS = ("finished", "dropped")
KINDS = {"to-team": ("personal", "relay"), "to-personal": ("team", "relay"), "to-relay": ("personal", "team")}
DESTINATION = {"to-team": "team", "to-personal": "personal", "to-relay": "relay"}
RELAY_MINIMUM = "0.8.0"
LOCK_SECONDS = 30.0
OPERATION = re.compile(r"[0-9a-f]{16}")
FIELDS = frozenset({"schema", "type", "operation", "kind", "private", "rotate", "source", "destination",
                    "stage", "request", "created", "updated"})
SIDE_FIELDS = frozenset({"home", "name", "group", "id", "cid", "revision"})
PRIVACY_NOTE = ("Others may still hold the old value: the team vault gave it to them. Rotate it at the provider "
                "before you treat it as yours alone.")
SIGNIN = ("{name} is a sign-in, not a plain entry: a rotating sign-in is handed over to the relay (handover), "
          "and one that keeps its refresh token is signed in afresh at its new home")


class SourceChanged(SecretStoreError):
    """A move to the relay whose source changed after its copy was made: the relay's row holds the old
    value, so it is never accepted and the source is never retired on this path."""
    code = "source-changed"


def now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def check(record: Any) -> dict:
    """The record's shape; a malformed record is refused, never repaired."""
    def side(value: Any) -> bool:
        return (isinstance(value, dict) and set(value) == SIDE_FIELDS
                and value["home"] in ("personal", "team", "relay") and isinstance(value["name"], str)
                and bool(value["name"])
                and all(value[k] is None or isinstance(value[k], str) for k in ("group", "id", "cid"))
                and (value["revision"] is None or (isinstance(value["revision"], int) and value["revision"] >= 1)))
    ok = (isinstance(record, dict) and set(record) == FIELDS and record["schema"] == SCHEMA
          and record["type"] == "move" and isinstance(record["operation"], str)
          and OPERATION.fullmatch(record["operation"]) is not None and record["kind"] in KINDS
          and isinstance(record["private"], bool) and isinstance(record["rotate"], bool)
          and side(record["source"]) and side(record["destination"])
          and record["source"]["home"] in KINDS[record["kind"]]
          and record["destination"]["home"] == DESTINATION[record["kind"]]
          and record["stage"] in STAGES + ENDS and (record["request"] is None or isinstance(record["request"], str))
          and isinstance(record["created"], str) and isinstance(record["updated"], str))
    if not ok:
        raise SecretStoreError("a move's operation record is malformed; nothing was changed")
    return record


class Operations:
    """The move operations of this computer (V1), in one file under one lock. retire_requests keeps the
    delete request a handover's retire wrote, by handover operation, so a retry never writes another."""

    def __init__(self, folder: Any) -> None:
        self.path = Path(folder) / "operations.json"
        self._lock_path = Path(folder) / "operations.lock"

    def lock(self) -> Iterator[None]:
        return fileio.locked(self._lock_path, LOCK_SECONDS,
                             lambda: SecretStoreError("another process holds the move operations; try again"))

    def _load(self) -> dict:
        if not self.path.exists():
            return {"schema": SCHEMA, "operations": {}, "retire_requests": {}}
        try:
            doc = json.loads(self.path.read_text("utf-8"))
        except (OSError, ValueError):
            raise SecretStoreError("the move operations cannot be read; nothing was changed") from None
        if not (isinstance(doc, dict) and doc.get("schema") == SCHEMA and isinstance(doc.get("operations"), dict)
                and isinstance(doc.get("retire_requests"), dict)):
            raise SecretStoreError("the move operations are malformed; nothing was changed")
        return doc

    def _save(self, doc: dict) -> None:
        fileio.write_durable(self.path, json.dumps(doc, sort_keys=True, indent=1).encode("utf-8"))

    def read(self, operation: str) -> dict | None:
        found = self._load()["operations"].get(operation)
        return None if found is None else check(found)

    def write(self, record: dict) -> dict:
        record = check({**record, "updated": now()})
        with self.lock():
            doc = self._load()
            doc["operations"][record["operation"]] = record
            self._save(doc)
        return record

    def all(self) -> list[dict]:
        """Every move, oldest first (the order they were started in), then by operation id."""
        return sorted((check(r) for r in self._load()["operations"].values()),
                      key=lambda r: (r["created"], r["operation"]))

    def open(self) -> list[dict]:
        """The moves a restarted page lists and retries: every one not finished or dropped."""
        return [r for r in self.all() if r["stage"] not in ENDS]

    def request_of(self, key: str) -> str | None:
        return self._load()["retire_requests"].get(key)

    def set_request(self, key: str, rid: str | None) -> None:
        with self.lock():
            doc = self._load()
            if rid is None:
                doc["retire_requests"].pop(key, None)
            else:
                doc["retire_requests"][key] = rid
            self._save(doc)


@dataclass
class Homes:
    """What a move touches: the opened stores, the relay's admin call and its public key, relay.json's
    records (view.records), the operations file, and for a move off the relay the test call that verifies
    the fresh credential through its new home: test(home, name) -> bool."""
    personal: Any = None
    team: Any = None
    admin: Callable[[str, dict], dict] | None = None
    relay_public: Any = None
    records: dict | None = None
    operations: Operations | None = None
    test: Callable[[str, str], bool] | None = None

    def ready(self) -> "Homes":
        if self.operations is None:
            store = self.personal if self.personal is not None else self.team
            if store is None:
                raise SecretStoreError("a move needs this computer's store")
            self.operations = Operations(store.config["checkpoint_dir"])
        return self

    def store(self, home: str) -> Any:
        store = self.personal if home == "personal" else self.team
        if store is None:
            raise SecretStoreError(f"this computer has no {home} store")
        return store.open() or store

    def person(self) -> str:
        store = self.personal if self.personal is not None else self.team
        return store._identity().person


@dataclass(frozen=True)
class Result:
    stage: str
    message: str
    operation: str | None = None


# ---------------------------------------------------------------- reads

def _status(homes: Homes) -> dict:
    """relay-status, refused while the relay is not ok (migration-incomplete) or older than 0.8.0."""
    if homes.admin is None:
        raise SecretStoreError("this computer has no relay; a move to or from the relay needs it")
    from team_relay.client import require_relay
    status = homes.admin("status", {})
    if status.get("state", "ok") != "ok":
        raise SecretStoreError(f"the relay reports {status.get('state')}; every move waits until that is resolved")
    require_relay(status, RELAY_MINIMUM)
    return status


def _row(status: dict, name: str) -> dict | None:
    return next((c for c in status.get("credentials") or () if c.get("name") == name), None)


def _object(store: Any, name: str, group: str | None) -> str | None:
    return store._index(group).get(name)


def _side(store: Any, home: str, name: str, group: str | None) -> dict:
    oid = _object(store, name, group)
    if oid is None:
        return {"home": home, "name": name, "group": group, "id": None, "cid": None, "revision": None}
    return {"home": home, "name": name, "group": group, "id": oid, "cid": store.policy.credential_of(oid),
            "revision": store.checkpoint.objects[oid]["revision"]}


def _values(store: Any, name: str, group: str | None) -> tuple[dict, dict]:
    """(values, kinds) of a static entry; a sign-in is refused with the way it moves instead."""
    try:
        return store.get_typed(name, group)
    except SecretStoreError as error:
        if "not a plain entry" in str(error):
            raise SecretStoreError(SIGNIN.format(name=name)) from None
        raise


def _save(homes: Homes, record: dict, stage: str, **changes: Any) -> dict:
    return homes.operations.write({**record, **changes, "stage": stage})


def _result(record: dict, message: str) -> Result:
    return Result(record["stage"], message, record["operation"])


def _new(kind: str, source: dict, destination: dict, private: bool = False) -> dict:
    stamp = now()
    return check({"schema": SCHEMA, "type": "move", "operation": secrets.token_hex(8), "kind": kind,
                  "private": private, "rotate": kind == "to-personal" and source["home"] == "team",
                  "source": source, "destination": destination, "stage": "copied", "request": None,
                  "created": stamp, "updated": stamp})


# ---------------------------------------------------------------- starting a move

def _start_vault(homes: Homes, kind: str, name: str, source: str, group: str | None, values: dict | None,
                 kinds: dict | None) -> Result:
    homes.ready()
    if source not in KINDS[kind]:
        raise SecretStoreError(f"a move {kind} starts from {' or '.join(KINDS[kind])}, not {source}")
    dest_home = DESTINATION[kind]
    dest = homes.store(dest_home)
    if _object(dest, name, group) is not None:
        raise SecretStoreError(f"the {dest_home} vault already holds {name}; nothing was moved")
    if source == "relay":
        status = _status(homes)
        row, record = _row(status, name), (homes.records or {}).get(name) or {}
        if row is None:
            raise SecretStoreError(f"the relay holds no {name}; nothing was moved")
        if record.get("per_person"):
            raise SecretStoreError(f"{name} is a shared sign-in; it cannot leave the relay")
        if not values or homes.test is None:
            raise SecretStoreError("the relay returns no value: type the credential afresh, with a test call "
                                   "through its new home")
        src = {"home": "relay", "name": name, "group": None, "id": None, "cid": row.get("cid"),
               "revision": row.get("revision")}
        if not src["cid"]:
            raise SecretStoreError(f"the relay's row {name} has no credential id; nothing was moved")
    else:
        store = homes.store(source)
        values, kinds = _values(store, name, group)
        src = _side(store, source, name, group)
        if src["id"] is None:
            raise SecretStoreError(f"the {source} vault has no {name}")
    if homes.admin is not None and source != "relay":
        _status(homes)  # migration-incomplete disables every Stage 3 action
    record = homes.operations.write(_new(kind, src, _side(dest, dest_home, name, group)))
    return _continue(homes, record, (values, kinds))


def to_team(homes: Homes, name: str, source: str = "personal", group: str | None = None,
            values: dict | None = None, kinds: dict | None = None) -> Result:
    """personal -> team vault (the personal copy is retired once the team copy is verified), or relay ->
    team vault with values typed afresh (the relay row is deleted once the team copy passes the test)."""
    return _start_vault(homes, "to-team", name, source, group, values, kinds)


def to_personal(homes: Homes, name: str, source: str = "team", group: str | None = None,
                values: dict | None = None, kinds: dict | None = None) -> Result:
    """team -> personal vault: relocation, not privacy (the result says others may still hold the value and
    offers rotation); or relay -> personal vault with values typed afresh."""
    return _start_vault(homes, "to-personal", name, source, group, values, kinds)


def to_relay(homes: Homes, name: str, credential: str, private: bool, source: str = "personal",
             group: str | None = None) -> Result:
    """A vault's static credential -> the relay record credential (made beforehand by relay-record, or a
    request where the person is not an administrator). private: the record must be private and owned by
    this person, and the source is the personal vault (decision 3). The source stays until serving."""
    homes.ready()
    if source not in KINDS["to-relay"]:
        raise SecretStoreError(f"a move to the relay starts from the personal or team vault, not {source}")
    if private and source != "personal":
        raise SecretStoreError("a private relay credential comes from the personal vault")
    record = (homes.records or {}).get(credential)
    if not isinstance(record, dict):
        raise SecretStoreError(f"relay.json has no record {credential}; run relay-record first (a request where "
                               "you are not an administrator)")
    if (record.get("private") is True) != private:
        raise SecretStoreError(f"the relay record {credential} is {'' if record.get('private') else 'not '}private; "
                               "nothing was moved")
    if private and record.get("owner") != homes.person():
        raise SecretStoreError(f"the private relay record {credential} is not yours; nothing was moved")
    if not isinstance(record.get("cid"), str) or not record["cid"]:
        raise SecretStoreError(f"relay.json's record {credential} has no credential id")
    if _row(_status(homes), credential) is not None:
        raise SecretStoreError(f"the relay already holds {credential}; nothing was moved")
    store = homes.store(source)
    values, kinds = _values(store, name, group)
    src = _side(store, source, name, group)
    dest = {"home": "relay", "name": credential, "group": None, "id": None, "cid": record["cid"], "revision": None}
    op = homes.operations.write(_new("to-relay", src, dest, private))
    return _continue(homes, op, (values, kinds))


# ---------------------------------------------------------------- the steps

def resume(operation: Any, homes: Homes) -> Result:
    """Continue an open move from its stage (V1 crash table); operation is an id or a record."""
    homes.ready()
    record = homes.operations.read(operation) if isinstance(operation, str) else check(operation)
    if record is None:
        raise SecretStoreError(f"there is no move {operation}")
    if record["stage"] in ENDS:
        return _result(record, f"This move is {record['stage']}.")
    if homes.admin is not None or "relay" in (record["source"]["home"], record["destination"]["home"]):
        _status(homes)
    return _continue(homes, record, None)


def _continue(homes: Homes, record: dict, fresh: tuple | None) -> Result:
    if record["stage"] == "copied":
        record, stop = _copy(homes, record, fresh)
        if stop is not None:
            return _result(record, stop)
    if record["stage"] == "verified":
        record, stop = _switch(homes, record)
        if stop is not None:
            return _result(record, stop)
    if record["stage"] in ("switched", "retire-committed"):
        record, stop = _retire(homes, record)
        if stop is not None:
            return _result(record, stop)
    return _finish(homes, record)


def _copy(homes: Homes, record: dict, fresh: tuple | None) -> tuple[dict, str | None]:
    """copied -> verified: the copy is written once (found, not written again, on a retry), then verified."""
    if record["destination"]["home"] == "relay":
        return _copy_relay(homes, record, fresh)
    dest_home, src = record["destination"]["home"], record["source"]
    name, group = record["destination"]["name"], record["destination"]["group"]
    dest = homes.store(dest_home)
    if _object(dest, name, group) is None:
        from . import request
        if record["request"] is not None and request._existing(dest, record["request"]):
            return record, f"The register request {record['request']} for {name} waits for an administrator."
        if src["home"] != "relay":
            fresh = _values(homes.store(src["home"]), src["name"], src["group"])
        elif fresh is None:
            return record, (f"The team or personal copy of {name} was never stored, and the relay returns no value: "
                            "drop this move and start it again with the values typed afresh.")
        values, kinds = fresh
        if dest_home == "team" and not delete_ops._is_admin(dest):
            path = request.make(dest, "register", {"name": name, "kind": "static"}, values=values, kinds=kinds)
            rid = str(path).rsplit("/", 1)[-1].split(".", 1)[0]
            record = _save(homes, record, "copied", request=rid)
            return record, f"The register request {rid} for {name} is written; an administrator approves it."
        dest.put_entry(name, values, field_kinds=kinds, group=group)
        dest = homes.store(dest_home)
        record = _save(homes, record, "copied", destination=_side(dest, dest_home, name, group))  # drop finds it
    side = _side(dest, dest_home, name, group)
    if src["home"] == "relay":
        verified = homes.test is not None and homes.test(dest_home, name) is True
    else:
        verified = (_values(dest, name, group)[0] == _values(homes.store(src["home"]), src["name"], src["group"])[0])
    if not verified:
        return _save(homes, record, "copied", destination=side), \
            f"The {dest_home} copy of {name} did not verify; the source is kept. Resume, or drop the move."
    return _save(homes, record, "verified", destination=side, request=None), None


def _copy_relay(homes: Homes, record: dict, fresh: tuple | None) -> tuple[dict, str | None]:
    """copied -> verified at the relay: a put sealed from the source (revision 1) when no row exists, a
    retest with the condition read now when the row waits in pending-test; verified once tested."""
    from team_relay import envelope
    from team_relay.commands import condition_of
    dest, src = record["destination"], record["source"]
    name = dest["name"]
    row = _row(_status(homes), name)
    if row is not None and row.get("cid") != dest["cid"]:
        raise SecretStoreError(f"the relay's row {name} has another credential id; the move stops")
    if row is not None and src["home"] != "relay":
        changed = _source_changed(homes, record)
        if changed is not None:  # the row was sealed from an older revision of the source: never accepted
            raise SourceChanged(_source_changed_text(src["name"], src["revision"], changed["revision"]))
    if row is None:
        values = (fresh or _values(homes.store(src["home"]), src["name"], src["group"]))[0]
        sealed = envelope.seal(homes.relay_public, name, 1, dict(values), dest["cid"])
        answer = homes.admin("put", {"credential": name, "revision": 1, "envelope": sealed})
        if answer.get("test") != "passed":
            return record, (f"The relay's test of {name} did not pass ({answer.get('test')}); the source is kept. "
                            "Resume to test again, or drop the move.")
        row = _row(_status(homes), name)
    elif row.get("state") == "pending-test":
        answer = homes.admin("test", {"credential": name, "condition": condition_of(row)})
        if answer.get("test") != "passed":
            return record, f"The relay's test of {name} failed again; the source is kept."
        row = _row(_status(homes), name)
    if row is None or row.get("state") not in ("pending-revoke", "pending-delete", "serving"):
        return record, f"The relay shows {name} {None if row is None else row.get('state')}; resume the move."
    side = {**dest, "revision": row["revision"]}
    return _save(homes, record, "verified", destination=side), None


def _switch(homes: Homes, record: dict) -> tuple[dict, str | None]:
    """verified -> switched. At the relay: advance to pending-delete, then relay-serve, each with the
    condition read from relay-status at that step (V1); the old copy is still live, so for a static
    credential the administrator's advance needs no handover operation. A vault destination is used by name
    as soon as it is verified: nothing to switch."""
    if record["destination"]["home"] == "relay":
        from team_relay.client import RelayRefused
        from team_relay.commands import condition_of
        name = record["destination"]["name"]
        for before, to in (("pending-revoke", "pending-delete"), ("pending-delete", "serving")):
            row = _row(_status(homes), name)
            if row is None or row.get("cid") != record["destination"]["cid"]:
                return record, f"The relay shows no row {name} of this move; run relay-status."
            if row["state"] != before:
                continue
            try:
                homes.admin("advance", {"credential": name, "to": to, "condition": condition_of(row)})
            except RelayRefused as refusal:
                return record, (f"The relay refused to advance {name} to {to} ({refusal.code}); the source is kept. "
                                "Resume the move (an administrator advances to pending-delete).")
        row = _row(_status(homes), name)
        if row is None or row.get("state") != "serving":
            return record, f"The relay shows {name} {None if row is None else row.get('state')}; resume the move."
    return _save(homes, record, "switched"), None


def _retire(homes: Homes, record: dict) -> tuple[dict, str | None]:
    """switched or retire-committed -> retire-on-GitHub: retire-committed is written before the retire, so
    a crash or a refused push repeats it; a retire that finds the source gone only advances the stage."""
    src = record["source"]
    changed = _source_changed(homes, record)
    if changed is not None:
        return _back_to_copied(homes, record, changed)
    if record["stage"] != "retire-committed":
        record = _save(homes, record, "retire-committed")
    if src["home"] == "relay":
        return _retire_relay(homes, record)
    try:
        outcome = delete_ops.retire(homes.store(src["home"]), src["id"], record["request"])
    except SecretStoreError as error:
        return record, (f"The retire of {src['name']} did not reach GitHub ({error}); the move stays open. "
                        "Resume it to push the retire again.")
    if outcome.state == "requested":
        record = _save(homes, record, "retire-committed", request=outcome.request)
        return record, (f"The delete request {outcome.request} for {src['name']} waits for an administrator; "
                        "the move stays open until it is approved.")
    return _save(homes, record, "retire-on-GitHub", request=None), None


def _source_changed(homes: Homes, record: dict) -> dict | None:
    """The source side as it is now when its revision is no longer the one the record verified the copy
    against, else None. A vault source is compared by its object's revision in the verified state (an
    object that no longer resolves is left to the retire, which finds it on GitHub); a relay source by
    its row's revision, when the row of its cid is still there."""
    src = record["source"]
    if src["revision"] is None:
        return None
    if src["home"] == "relay":
        row = _row(_status(homes), src["name"])
        if row is None or row.get("cid") != src["cid"] or row.get("revision") == src["revision"]:
            return None
        return {**src, "revision": row.get("revision")}
    store = homes.store(src["home"])
    if src["id"] is None or not delete_ops.live(store.policy, src["id"]):
        return None
    revision = store.checkpoint.objects[src["id"]]["revision"]
    return None if revision == src["revision"] else {**src, "revision": revision}


def _back_to_copied(homes: Homes, record: dict, changed: dict) -> tuple[dict, str | None]:
    """The source changed after the copy was verified: nothing is retired, an open delete request of
    the source is withdrawn, and the move goes back to copied with the source's new revision, so the
    copy is verified again against it (or the move is dropped)."""
    src = record["source"]
    if src["home"] != "relay" and record["request"] is not None:
        from . import request
        store = homes.store(src["home"])
        if request._existing(store, record["request"]):
            request.decline(store, record["request"])
    if record["destination"]["home"] == "relay":
        # The relay's row holds the old value and the relay returns none to compare: the source keeps the
        # revision the copy was made from, so _copy_relay refuses the row until the move is dropped.
        _save(homes, record, "copied", request=None)
        raise SourceChanged(_source_changed_text(src["name"], src["revision"], changed["revision"]))
    record = _save(homes, record, "copied", source=changed, request=None)
    return record, (f"{src['name']} changed in its old home after the copy was verified (revision {src['revision']} "
                    f"is now {changed['revision']}); nothing was retired. Resume to verify the copy again, or drop "
                    "the move.")


def _source_changed_text(name: str, was: Any, now_: Any) -> str:
    return (f"{name} changed in its old home after it was copied to the relay (revision {was} is now {now_}); "
            "nothing was retired. Drop the move and start it again.")


def _retire_relay(homes: Homes, record: dict) -> tuple[dict, str | None]:
    """relay-delete of the source row with {cid, incarnation, revision} and the grant set read now (V1)."""
    from team_relay.client import RelayRefused
    from team_relay.commands import condition_of, grant_set_of
    name, cid = record["source"]["name"], record["source"]["cid"]
    status = _status(homes)
    row = _row(status, name)
    if row is not None and row.get("cid") == cid:
        want, grants = condition_of(row), grant_set_of(status, name)
        if want is None or grants is None:
            return record, f"The relay's row {name} reports no incarnation; delete it by hand after relay-status."
        try:
            homes.admin("delete", {"credential": name, "condition": want, "grants": grants})
        except RelayRefused as refusal:
            return record, f"The relay refused to delete {name} ({refusal.code}); resume the move."
    return _save(homes, record, "retire-on-GitHub"), None


def _resolves(homes: Homes, record: dict) -> bool:
    src = record["source"]
    if src["home"] == "relay":
        return any(r.get("cid") == src["cid"] for r in _status(homes).get("credentials") or ())
    return delete_ops.live(homes.store(src["home"]).policy, src["id"])


def _finish(homes: Homes, record: dict) -> Result:
    """retire-on-GitHub -> finished, only once the source no longer resolves."""
    src, dest = record["source"], record["destination"]
    if _resolves(homes, record):
        record = _save(homes, record, "retire-committed")
        return _result(record, f"{src['name']} still resolves in its old home; resume the move.")
    record = _save(homes, record, "finished")
    where = {"team": "the team vault", "personal": "your personal vault", "relay": "the relay"}[dest["home"]]
    message = f"{src['name']} is moved to {where} as {dest['name']}; the old copy is retired."
    return _result(record, message + (" " + PRIVACY_NOTE if record["rotate"] else ""))


def drop(operation: Any, homes: Homes) -> Result:
    """Before verified only: the move's open register request, if any, is withdrawn (it holds the sealed
    value); the destination copy this move recorded, by its object id or relay cid, is removed (its own
    retirement, or relay-delete with the condition read now), never another entry of the same name; and
    the move ends dropped. The source was never touched."""
    homes.ready()
    record = homes.operations.read(operation) if isinstance(operation, str) else check(operation)
    if record is None:
        raise SecretStoreError(f"there is no move {operation}")
    if record["stage"] != "copied":
        raise SecretStoreError(f"the move is {record['stage']}; only a move that never verified is dropped")
    dest, remains = record["destination"], ""
    if dest["home"] == "relay":
        from team_relay.commands import condition_of, grant_set_of
        status = _status(homes)
        row = _row(status, dest["name"])
        if row is not None and row.get("cid") == dest["cid"]:
            homes.admin("delete", {"credential": dest["name"], "condition": condition_of(row),
                                   "grants": grant_set_of(status, dest["name"]) or []})
    else:
        store = homes.store(dest["home"])
        oid = dest["id"]  # only this move's own copy, never another entry of the same name
        if record["request"] is not None:
            from . import request
            if request._existing(store, record["request"]):  # still open: it holds the sealed value
                request.decline(store, record["request"])
            elif oid is None and record["request"] in request.team_applied(store):
                oid = _object(store, dest["name"], dest["group"])  # approved: the object it created, by name
            record = _save(homes, record, "copied", request=None,
                           destination=_side(store, dest["home"], dest["name"], dest["group"]) if oid else dest)
        if oid is not None and oid != record["source"]["id"]:
            outcome = delete_ops.retire(store, oid)
            if outcome.state == "requested":  # a member's retire: one delete request for an administrator
                remains = (f" The delete request {outcome.request} for the {dest['home']} copy waits for an "
                           "administrator; the copy stays until it is approved.")
        elif oid is None and _object(store, dest["name"], dest["group"]) is not None:
            remains = (f" The {dest['home']} vault holds an entry named {dest['name']} that this move did not record "
                       "as its copy; it remains (delete it by hand if it is the copy).")
    record = _save(homes, record, "dropped", request=None)
    return _result(record, f"The move of {record['source']['name']} is dropped; the source is unchanged."
                   + remains)


# ---------------------------------------------------------------- the handover's retire (3A, H3 step 7)

def handover_retire(store: Any, operations: Operations) -> Callable[[dict], bool]:
    """Hooks.retire for team_relay.handover: the retirement of a handover record's source sign-in, by the
    grant object id its journal key names (an administrator transaction for a team entry). True once the
    tombstone is on GitHub; safe to call again (a member's delete request is written once)."""
    def retire(record: dict) -> bool:
        grant_id = record["key"].rsplit("/", 1)[-1]
        if record["source"]["repository"] != (store.open() or store).policy.repository:
            raise SecretStoreError("the handover's source is in another repository; nothing was retired")
        outcome = delete_ops.retire(store, grant_id, operations.request_of(record["operation"]))
        operations.set_request(record["operation"], outcome.request)
        return outcome.state == "on-github"
    return retire
