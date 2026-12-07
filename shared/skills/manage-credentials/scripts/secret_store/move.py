"""Moves of a static credential between homes (design credential-move-fix.md, skill 2.0.0): copy, verify,
switch and stop. A move never retires, tombstones or deletes its source: the old copy stays until a person
removes it with an ordinary delete.

  to_team(homes, name, source="personal"|"relay", values=None)      personal or relay -> team vault
  to_personal(homes, name, source="team"|"relay", values=None)      team or relay -> personal vault
  to_relay(homes, name, credential, private, source="personal"|"team")  a vault -> the relay
  resume(operation, homes)                                           continue an open move, by its id
  drop(operation, homes)                                             at copied or verified: remove this move's copy
  handover_retire(store, operations)                                 step 7 of the sign-in handover (3A Hooks)

One operation record per move in <checkpoint folder>/operations.json: operation id, source and destination
(home, name, group, object id or relay cid, revision), and a stage in step order: copied, verified,
switched, finished (dropped ends a move before its switch). Records a 1.4.0 computer wrote at
retire-committed or retire-on-GitHub are read and finished without retiring; nothing writes those stages.
A stage is written before the step it names is taken, so a restart repeats the step, and every step is
safe to repeat: a copy that is already there is found, not written twice. The record holds names, ids and
revisions, never a value.

One run lock: start, resume and drop reread the record and run to their result under the operations lock
(Operations.run, run_new), and every publication is preceded by a _save that rechecks the stage, so a
stale or cancelled runner never publishes. Under the lock every internal is lock-free.

A copy into the team vault is an administrator's put, or a member's register request (R4) sealed from the
source's values. A relay mutation (advance, put, test, relay-delete of this move's own row) carries
{cid, incarnation, revision} read from relay-status at that step. While the relay reports
migration-incomplete, or is older than 0.8.0, every move that involves the relay is refused. Sign-ins are
not moved here: a rotating one is handed over (team_relay/handover.py); one that keeps its refresh token is
signed in afresh at its new home."""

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
STAGES = ("copied", "verified", "switched", "finished")
LEGACY_STAGES = ("retire-committed", "retire-on-GitHub")  # written by 1.4.0 only; read and finished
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
CHANGED_UNDER = "the move changed under this step; resume it again"
SWITCHED = ("this move has switched readers to the new copy; resume to finish it, then remove the copy you do not "
            "want with an ordinary delete")
WHERE = {"team": "the team vault", "personal": "your personal vault", "relay": "the relay"}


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
          and record["stage"] in STAGES + LEGACY_STAGES + ENDS
          and (record["request"] is None or isinstance(record["request"], str))
          and isinstance(record["created"], str) and isinstance(record["updated"], str))
    if not ok:
        raise SecretStoreError("a move's operation record is malformed; nothing was changed")
    return record


def _operation_id(operation: Any) -> str:
    if not (isinstance(operation, str) and OPERATION.fullmatch(operation)):
        raise SecretStoreError("a move is named by its operation id (16 hex characters); nothing was changed")
    return operation


class Operations:
    """The move operations of this computer (V1), in one file under one lock. retire_requests keeps the
    delete request a handover's retire wrote, by handover operation, so a retry never writes another.
    run and run_new hold the lock from the reread to the result; under them only the *_unlocked methods
    are used (the lock is not recursive). read, write and set_request are for callers outside a run."""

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

    def _read_unlocked(self, operation: str) -> dict | None:
        found = self._load()["operations"].get(operation)
        return None if found is None else check(found)

    def _record_unlocked(self, record: dict) -> dict:
        record = check({**record, "updated": now()})
        doc = self._load()
        doc["operations"][record["operation"]] = record
        self._save(doc)
        return record

    def _set_request_unlocked(self, key: str, rid: str | None) -> None:
        doc = self._load()
        if rid is None:
            doc["retire_requests"].pop(key, None)
        else:
            doc["retire_requests"][key] = rid
        self._save(doc)

    def read(self, operation: str) -> dict | None:
        return self._read_unlocked(operation)

    def write(self, record: dict) -> dict:
        with self.lock():
            return self._record_unlocked(record)

    def run(self, operation: str, step: Callable[[dict | None], Any]) -> Any:
        """step(record) under the lock, the record reread inside it (None when there is none)."""
        with self.lock():
            return step(self._read_unlocked(operation))

    def run_new(self, record: dict, step: Callable[[dict], Any]) -> Any:
        """A new move's record written, then step(record), under one lock: the record is on disk before
        the step's first publication."""
        with self.lock():
            return step(self._record_unlocked(record))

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
            self._set_request_unlocked(key, rid)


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
    """Write the record at stage, inside the run's lock, only while the canonical record is still the one
    this step loaded (same stage, same updated): a runner whose record another runner moved on stops."""
    canonical = homes.operations._read_unlocked(record["operation"])
    if canonical is None or canonical["stage"] != record["stage"] or canonical["updated"] != record["updated"]:
        raise SecretStoreError(CHANGED_UNDER)
    return homes.operations._record_unlocked({**record, **changes, "stage": stage})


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
    record = _new(kind, src, _side(dest, dest_home, name, group))
    return homes.operations.run_new(record, lambda r: _continue(homes, r, (values, kinds)))


def to_team(homes: Homes, name: str, source: str = "personal", group: str | None = None,
            values: dict | None = None, kinds: dict | None = None) -> Result:
    """personal -> team vault, or relay -> team vault with values typed afresh (verified by a test call
    through the team vault). The old copy stays until you delete it."""
    return _start_vault(homes, "to-team", name, source, group, values, kinds)


def to_personal(homes: Homes, name: str, source: str = "team", group: str | None = None,
                values: dict | None = None, kinds: dict | None = None) -> Result:
    """team -> personal vault: relocation, not privacy (the result says others may still hold the value and
    offers rotation); or relay -> personal vault with values typed afresh. The old copy stays."""
    return _start_vault(homes, "to-personal", name, source, group, values, kinds)


def to_relay(homes: Homes, name: str, credential: str, private: bool, source: str = "personal",
             group: str | None = None) -> Result:
    """A vault's static credential -> the relay record credential (made beforehand by relay-record, or a
    request where the person is not an administrator). private: the record must be private and owned by
    this person, and the source is the personal vault (decision 3). The source stays until you delete it."""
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
    return homes.operations.run_new(_new("to-relay", src, dest, private),
                                    lambda r: _continue(homes, r, (values, kinds)))


# ---------------------------------------------------------------- the steps

def resume(operation: str, homes: Homes) -> Result:
    """Continue an open move from its stage, under the run lock; operation is its id, nothing else."""
    homes.ready()
    _operation_id(operation)
    return homes.operations.run(operation, lambda record: _resume(homes, operation, record))


def _resume(homes: Homes, operation: str, record: dict | None) -> Result:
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
    return _finish(homes, record)  # switched, or a 1.4.0 record at a legacy stage


def _foreign(home: str, name: str) -> str:
    return (f"The {home} vault already holds an entry named {name} that this move did not write; it is not verified "
            "or removed by this move; rename or delete it by hand, or drop the move.")


def _copy(homes: Homes, record: dict, fresh: tuple | None) -> tuple[dict, str | None]:
    """copied -> verified: the copy is written once (found, not written again, on a retry), then verified.
    Only an object this move wrote is recorded and verified: one this run's put made (revision 1), one this
    move's register request created, or the id an earlier run of this move recorded."""
    if record["destination"]["home"] == "relay":
        return _copy_relay(homes, record, fresh)
    from . import request
    dest_home, src = record["destination"]["home"], record["source"]
    name, group = record["destination"]["name"], record["destination"]["group"]
    dest = homes.store(dest_home)
    found = _object(dest, name, group)
    if found is None:
        if record["request"] is not None and request._existing(dest, record["request"]):
            return record, f"The register request {record['request']} for {name} waits for an administrator."
        if src["home"] != "relay":
            fresh = _values(homes.store(src["home"]), src["name"], src["group"])
        elif fresh is None:
            return record, (f"The team or personal copy of {name} was never stored, and the relay returns no value: "
                            "drop this move and start it again with the values typed afresh.")
        values, kinds = fresh
        if dest_home == "team" and not delete_ops._is_admin(dest):
            record = _save(homes, record, "copied")  # the stage that authorises the request
            path = request.make(dest, "register", {"name": name, "kind": "static"}, values=values, kinds=kinds)
            rid = str(path).rsplit("/", 1)[-1].split(".", 1)[0]
            record = _save(homes, record, "copied", request=rid)
            return record, f"The register request {rid} for {name} is written; an administrator approves it."
        record = _save(homes, record, "copied")  # the stage that authorises the put
        dest.put_entry(name, values, field_kinds=kinds, group=group)
        dest = homes.store(dest_home)
        side = _side(dest, dest_home, name, group)
        if side["id"] is None or side["revision"] != 1:  # the put updated an entry someone else wrote meanwhile
            return record, _foreign(dest_home, name)
        record = _save(homes, record, "copied", destination=side)  # drop finds it
    elif found != record["destination"]["id"] and not (
            record["request"] is not None and record["request"] in request.team_applied(dest)):
        return record, _foreign(dest_home, name)
    side = _side(dest, dest_home, name, group)
    if src["home"] == "relay":
        verified = homes.test is not None and homes.test(dest_home, name) is True
    else:
        verified = (_values(dest, name, group)[0] == _values(homes.store(src["home"]), src["name"], src["group"])[0])
    if not verified:
        return _save(homes, record, "copied", destination=side), \
            f"The {dest_home} copy of {name} did not verify; the source is kept. Resume, or drop the move."
    return _save(homes, record, "verified", destination=side, request=None), None


def _changed(text: str) -> SecretStoreError:
    error = SecretStoreError(text)
    error.code = "source-changed"  # the page's registered code for it
    return error


def _copy_relay(homes: Homes, record: dict, fresh: tuple | None) -> tuple[dict, str | None]:
    """copied -> verified at the relay: a put sealed from the source (revision 1) when no row exists, a
    retest with the condition read now when the row waits in pending-test; verified once tested. A row of
    this move's cid is refused when its revision is not 1, or when the vault source's revision is no longer
    the recorded one: a static row stays at revision 1 however the source changes."""
    from team_relay import envelope
    from team_relay.commands import condition_of
    dest, src = record["destination"], record["source"]
    name = dest["name"]
    row = _row(_status(homes), name)
    if row is not None and row.get("cid") != dest["cid"]:
        raise SecretStoreError(f"the relay's row {name} has another credential id; the move stops")
    if row is not None and row.get("revision") != 1:
        raise _changed(f"the relay's row {name} changed after this move sealed it; drop the move and start it again")
    if row is not None:
        changed = _source_changed(homes, record)
        if changed is not None:  # the row was sealed from an older revision of the source: never accepted
            raise _changed(_source_changed_text(src["name"], src["revision"], changed["revision"]))
    if row is None:
        values = (fresh or _values(homes.store(src["home"]), src["name"], src["group"]))[0]
        sealed = envelope.seal(homes.relay_public, name, 1, dict(values), dest["cid"])
        record = _save(homes, record, "copied")  # the stage that authorises the put
        answer = homes.admin("put", {"credential": name, "revision": 1, "envelope": sealed})
        if answer.get("test") != "passed":
            return record, (f"The relay's test of {name} did not pass ({answer.get('test')}); the source is kept. "
                            "Resume to test again, or drop the move.")
        row = _row(_status(homes), name)
    elif row.get("state") == "pending-test":
        record = _save(homes, record, "copied")  # the stage that authorises the test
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
            record = _save(homes, record, "verified")  # the stage that authorises the advance
            try:
                homes.admin("advance", {"credential": name, "to": to, "condition": condition_of(row)})
            except RelayRefused as refusal:
                return record, (f"The relay refused to advance {name} to {to} ({refusal.code}); the source is kept. "
                                "Resume the move (an administrator advances to pending-delete).")
        row = _row(_status(homes), name)
        if row is None or row.get("state") != "serving":
            return record, f"The relay shows {name} {None if row is None else row.get('state')}; resume the move."
    return _save(homes, record, "switched"), None


def _source_changed(homes: Homes, record: dict) -> dict | None:
    """A vault source as it is now when its object's revision is no longer the recorded one, else None
    (also None for a relay source, and for a source that no longer resolves)."""
    src = record["source"]
    if src["home"] == "relay" or src["revision"] is None or src["id"] is None:
        return None
    store = homes.store(src["home"])
    if not delete_ops.live(store.policy, src["id"]):
        return None
    revision = store.checkpoint.objects[src["id"]]["revision"]
    return None if revision == src["revision"] else {**src, "revision": revision}


def _source_changed_text(name: str, was: Any, now_: Any) -> str:
    return (f"{name} changed after this move sealed it (revision {was} is now {now_}); drop the move and start "
            "it again")


def _resolves(homes: Homes, record: dict) -> bool:
    """Whether the move's source still resolves: a vault object live in the verified state, or a relay row
    with the recorded cid in relay-status."""
    src = record["source"]
    if src["home"] == "relay":
        return any(r.get("cid") == src["cid"] for r in _status(homes).get("credentials") or ())
    return delete_ops.live(homes.store(src["home"]).policy, src["id"])


def _copy_resolves(homes: Homes, record: dict) -> bool:
    """Whether the move's recorded copy still resolves: a vault object by its id, a relay row by its cid."""
    dest = record["destination"]
    if dest["home"] == "relay":
        return any(r.get("cid") == dest["cid"] for r in _status(homes).get("credentials") or ())
    return dest["id"] is not None and delete_ops.live(homes.store(dest["home"]).policy, dest["id"])


def _drift(homes: Homes, record: dict) -> str | None:
    """Once more before finished, with both copies resolving: vault-to-vault the two values, a vault source
    to the relay its object's revision; a move from the relay compares nothing."""
    src, dest = record["source"], record["destination"]
    if src["home"] == "relay":
        return None
    changed = _source_changed(homes, record)
    if changed is not None:
        return (f"the old copy changed after it was copied (revision {src['revision']} is now {changed['revision']}); "
                "check which value is right before you delete either")
    if dest["home"] != "relay" and (_values(homes.store(dest["home"]), dest["name"], dest["group"])[0]
                                    != _values(homes.store(src["home"]), src["name"], src["group"])[0]):
        return "the two copies no longer hold the same value; check which value is right before you delete either"
    return None


def _how_to_delete(src: dict) -> str:
    if src["home"] == "relay":
        return f"brain_secrets.py relay-delete --credential {src['name']}"
    team = " --group " + src["group"] if src["group"] else ""
    return f"brain_secrets.py delete --entry {src['name']}{team}"


def _finish(homes: Homes, record: dict) -> Result:
    """switched (or a 1.4.0 legacy stage) -> finished. Nothing is retired. A legacy record's own open delete
    request is declined first, the only decline the engine makes. The two copies are compared only when
    both resolve, and no comparison error blocks finished."""
    src, dest = record["source"], record["destination"]
    notes = []
    legacy = record["stage"] in LEGACY_STAGES
    if legacy and src["home"] != "relay" and record["request"] is not None:
        from . import request
        store = homes.store(src["home"])
        if request._existing(store, record["request"]):
            record = _save(homes, record, record["stage"])  # the stage that authorises the decline
            request.decline(store, record["request"])
            notes.append(f"the delete request {record['request']} this move wrote under the earlier version is "
                         "withdrawn; the old copy stays until you delete it.")
    source, copy = _resolves(homes, record), _copy_resolves(homes, record)
    if source and copy:
        try:
            drift = _drift(homes, record)
        except SecretStoreError as error:
            drift = f"the two copies could not be compared ({error})"
        if drift is not None:
            notes.append(drift[0].upper() + drift[1:] + ".")
    record = _save(homes, record, "finished", request=None)
    where, old = WHERE[dest["home"]], WHERE[src["home"]]
    if copy:
        message = f"{src['name']} is copied to {where} as {dest['name']} and the new copy serves."
    else:
        message = f"{src['name']} was copied to {where} as {dest['name']}; that copy no longer resolves (deleted by hand)."
    if source:
        message += (f" The old copy in {old} is unchanged; remove it with an ordinary delete when you are sure the "
                    f"new one is right ({_how_to_delete(src)}).")
    elif legacy:
        message += " The old copy was already retired by the earlier version."
    else:
        message += f" The old copy in {old} no longer resolves."
    message = " ".join([message, *notes])
    return _result(record, message + (" " + PRIVACY_NOTE if record["rotate"] else ""))


# ---------------------------------------------------------------- drop

def drop(operation: str, homes: Homes) -> Result:
    """At copied or verified only, under the run lock; operation is its id, nothing else. While the source
    resolves: the move's open register request is withdrawn (it holds the sealed value) and the copy this
    move recorded, by its object id or relay cid, is removed (its own retirement, or relay-delete with the
    condition read now), never another entry of the same name and never the source. When the source no
    longer resolves, nothing is removed or declined, and the result names what is left."""
    homes.ready()
    _operation_id(operation)
    return homes.operations.run(operation, lambda record: _drop(homes, operation, record))


def _left(homes: Homes, record: dict) -> list[str]:
    """What a drop with the source gone leaves: the recorded copy that resolves, the open register request."""
    from . import request
    dest, left = record["destination"], []
    state = "verified" if record["stage"] == "verified" else "not verified"
    if _copy_resolves(homes, record):
        left.append(f"the recorded copy at {dest['home']}/{dest['name']} ({state})")
    if dest["home"] != "relay" and record["request"] is not None and request._existing(
            homes.store(dest["home"]), record["request"]):
        left.append(f"the open register request {record['request']}")
    return left


def _same_value(homes: Homes, record: dict, store: Any, oid: str) -> bool:
    """A vault source's value equals the value of the recorded object oid, read by its name."""
    src, dest = record["source"], record["destination"]
    if _object(store, dest["name"], dest["group"]) != oid:
        return False
    try:
        return (_values(store, dest["name"], dest["group"])[0]
                == _values(homes.store(src["home"]), src["name"], src["group"])[0])
    except SecretStoreError:
        return False


def _drop(homes: Homes, operation: str, record: dict | None) -> Result:
    from . import request
    if record is None:
        raise SecretStoreError(f"there is no move {operation}")
    if record["stage"] == "dropped":
        raise SecretStoreError("the move is dropped already; nothing was changed")
    if record["stage"] not in ("copied", "verified"):
        raise SecretStoreError(SWITCHED)
    name = record["source"]["name"]
    if not _resolves(homes, record):
        left = _left(homes, record)
        record = _save(homes, record, "dropped")
        return _result(record, f"The move of {name} is dropped. The old copy of {name} no longer resolves, so "
                               f"nothing is removed; left: {'; '.join(left) if left else 'nothing'}.")
    dest, remains = record["destination"], ""
    if dest["home"] == "relay":
        from team_relay.commands import condition_of, grant_set_of
        status = _status(homes)
        row = _row(status, dest["name"])
        if row is not None and row.get("cid") == dest["cid"]:
            record = _save(homes, record, record["stage"])  # the stage that authorises the removal
            homes.admin("delete", {"credential": dest["name"], "condition": condition_of(row),
                                   "grants": grant_set_of(status, dest["name"]) or []})
    else:
        store = homes.store(dest["home"])
        oid = dest["id"]  # only this move's own copy, never another entry of the same name
        if record["request"] is not None:
            if request._existing(store, record["request"]):  # still open: it holds the sealed value
                record = _save(homes, record, record["stage"])  # the stage that authorises the decline
                request.decline(store, record["request"])
            elif oid is None and record["request"] in request.team_applied(store):
                oid = _object(store, dest["name"], dest["group"])  # approved: the object it created, by name
            record = _save(homes, record, record["stage"], request=None,
                           destination=_side(store, dest["home"], dest["name"], dest["group"]) if oid else dest)
        if oid is not None and oid != record["source"]["id"]:
            if (record["stage"] == "copied" and record["source"]["home"] != "relay"
                    and not _same_value(homes, record, store, oid)):
                # a 1.4.0 record may hold an id it adopted by name: only a copy of the source's value is removed
                remains = (f" The {dest['home']} vault's entry {dest['name']} that this move recorded does not hold "
                           "the source's value; it remains (delete it by hand if it is the copy).")
            else:
                record = _save(homes, record, record["stage"])  # the stage that authorises the removal
                outcome = delete_ops.retire(store, oid)
                if outcome.state == "requested":  # a member's removal: one delete request for an administrator
                    remains = (f" The delete request {outcome.request} for the {dest['home']} copy waits for an "
                               "administrator; the copy stays until it is approved.")
        elif oid is None and _object(store, dest["name"], dest["group"]) is not None:
            remains = (f" The {dest['home']} vault holds an entry named {dest['name']} that this move did not record "
                       "as its copy; it remains (delete it by hand if it is the copy).")
    record = _save(homes, record, "dropped", request=None)
    return _result(record, f"The move of {name} is dropped; the source is unchanged." + remains)


# ---------------------------------------------------------------- the handover's retire (3A, H3 step 7)

def handover_retire(store: Any, operations: Operations) -> Callable[[dict], bool]:
    """Hooks.retire for team_relay.handover: the retirement of a handover record's source sign-in, by the
    grant object id its journal key names (an administrator transaction for a team entry). True once the
    tombstone is on GitHub; safe to call again (a member's delete request is written once). When the
    request cannot be recorded (the operations lock is held), the request just filed is declined and the
    lock's message raised, so the retry files one request, not a second beside an unrecorded one."""
    def retire(record: dict) -> bool:
        grant_id = record["key"].rsplit("/", 1)[-1]
        if record["source"]["repository"] != (store.open() or store).policy.repository:
            raise SecretStoreError("the handover's source is in another repository; nothing was retired")
        known = operations.request_of(record["operation"])
        outcome = delete_ops.retire(store, grant_id, known)
        try:
            operations.set_request(record["operation"], outcome.request)
        except SecretStoreError:
            if outcome.request is not None and outcome.request != known:
                from . import request
                request.decline(store.open() or store, outcome.request)
            raise
        return outcome.state == "on-github"
    return retire
