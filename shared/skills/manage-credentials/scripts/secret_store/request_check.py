"""The vocabulary of an assignment request (its actions, homes, fields and folder) and the checks of
its shape (check_request), split out of request.py to keep each file under the size limit.

Moved unchanged from request.py. request.py imports these names back, so everything that uses
request sees the same names.
"""

from __future__ import annotations

import builtins
import re
from datetime import datetime, timedelta
from typing import Any

from .errors import SecretStoreError
from .policy import HASH, NAME, REQUEST_ID, SCHEMA_2, Policy


SCHEMA = 1
TYPE = "assignment-request"


ACTIONS = ("account", "co-manager", "delete", "register", "share", "transfer", "unshare")
HOMES = ("relay", "team")
TEAM_ONLY = frozenset({"delete", "register"})  # a team object's tombstone or staged object (R4)
RELAY_ONLY = frozenset({"account"})  # a per-person record's accounts
FIELDS = frozenset({"schema", "type", "id", "repository", "cid", "home", "by", "created_at", "expires_at", "base",
                    "action", "payload", "signature"})
BASE_FIELDS = frozenset({"policy_epoch", "policy_hash", "relay_epoch", "relay_hash", "assignment_hash", "targets",
                         "indexes"})
REGISTER_BASE_FIELDS = frozenset({"policy_epoch", "policy_hash", "absent"})


REGISTER_FIELDS = frozenset({"name", "kind", "fields", "staged_object", "object_hash", "target_epoch"})
LIFETIME = timedelta(days=7)  # expires_at is at most seven days after created_at (R2)
EMAIL = re.compile(r"[A-Za-z0-9._%+-]{1,128}@[A-Za-z0-9.-]{1,126}\.[A-Za-z]{2,24}")  # relay_account's rule
FOLDER = "requests"


def path_of(request_id: str, suffix: str = "request") -> str:
    return f"{FOLDER}/{request_id}.{suffix}.json"


def _refuse(message: str) -> None:
    raise SecretStoreError("request refused: " + message)


def _require(condition: bool, message: str) -> None:
    if not condition:
        _refuse(message)


def _name(value: Any) -> bool:
    return isinstance(value, str) and NAME.fullmatch(value) is not None


def _label(value: Any) -> bool:
    """An entry name as the store holds it: 1 to 128 printable characters, not only spaces, no '#'."""
    return (isinstance(value, str) and 0 < len(value) <= 128 and value.isprintable() and bool(value.strip())
            and "#" not in value)


def _int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _time(value: Any) -> datetime:
    """A signed time: ISO 8601 with its UTC offset."""
    try:
        when = datetime.fromisoformat(value) if isinstance(value, str) else None
    except ValueError:
        when = None
    _require(when is not None and when.tzinfo is not None, "a time is not ISO 8601 with its offset")
    return when


# -- shape and signature ----------------------------------------------------------------------------
def _check_payload(action: str, payload: Any, rid: str) -> None:
    _require(isinstance(payload, dict), "the payload is not an object")
    keys_ = set(payload)
    if action == "account":
        _require(keys_ in ({"person", "account"}, {"person", "remove"}) and _name(payload["person"]),
                 "an account payload is {person, account} or {person, remove}")
        _require(payload.get("remove", True) is True, "remove is true")
        _require("account" not in payload or (isinstance(payload["account"], str)
                                             and EMAIL.fullmatch(payload["account"])),
                 "the account is not an e-mail address")
    elif action == "co-manager":
        _require(keys_ == {"person", "add"} and _name(payload["person"]) and isinstance(payload["add"], bool),
                 "a co-manager payload is {person, add}")
    elif action == "delete":
        _require(payload == {}, "a delete payload is empty")
    elif action == "register":
        _require(payload.get("kind") == "static", "only a static credential is registered by request; an "
                 "administrator creates a sign-in (G6)")
        _require(keys_ == REGISTER_FIELDS, "a register payload has unexpected or missing fields")
        fields = payload["fields"]
        _require(_label(payload["name"]), "the name is malformed")
        _require(isinstance(fields, builtins.list) and fields and len(set(fields)) == len(fields)
                 and all(isinstance(f, str) and f for f in fields), "the field names are malformed")
        _require(payload["staged_object"] == path_of(rid, "object"), "the staged object is not this request's")
        _require(isinstance(payload["object_hash"], str) and HASH.fullmatch(payload["object_hash"]) is not None,
                 "the staged object's hash is malformed")
        _require(_int(payload["target_epoch"]), "the target epoch is malformed")
    elif action in ("share", "unshare"):
        _require(keys_ in ({"person"}, {"template"}) and _name(next(iter(payload.values()))),
                 f"a {action} payload is {{person}} or {{template}}")
    elif action == "transfer":
        _require(keys_ == {"to"} and _name(payload["to"]), "a transfer payload is {to}")
    else:
        _refuse(f"unknown action {action!r}")


def _check_hash_list(items: Any) -> bool:
    return isinstance(items, builtins.list) and all(
        isinstance(i, dict) and set(i) == {"id", "hash"} and isinstance(i["id"], str)
        and (i["hash"] is None or (isinstance(i["hash"], str) and HASH.fullmatch(i["hash"]))) for i in items)


def _check_base(doc: dict) -> None:
    base = doc["base"]
    _require(isinstance(base, dict), "the base is not an object")
    _require(_int(base.get("policy_epoch")) and isinstance(base.get("policy_hash"), str)
             and HASH.fullmatch(base["policy_hash"]) is not None, "the base's policy is malformed")
    if doc["action"] == "register":
        absent = base.get("absent")
        _require(set(base) == REGISTER_BASE_FIELDS and isinstance(absent, dict) and set(absent) == {"cid", "name"}
                 and absent["cid"] == doc["cid"] and absent["name"] == doc["payload"]["name"],
                 "a register base is {policy_epoch, policy_hash, absent: {cid, name}} for this request")
        _require(doc["payload"]["target_epoch"] == base["policy_epoch"] + 1,
                 "the staged object's epoch is not the one after the base")
        return
    _require(set(base) == BASE_FIELDS, "the base has unexpected or missing fields")
    _require(isinstance(base["assignment_hash"], str) and HASH.fullmatch(base["assignment_hash"]) is not None,
             "the base's assignment hash is malformed")
    _require(_check_hash_list(base["targets"]) and _check_hash_list(base["indexes"]), "the base's hashes are malformed")
    if doc["home"] == "relay":
        _require(_int(base["relay_epoch"]) and isinstance(base["relay_hash"], str)
                 and HASH.fullmatch(base["relay_hash"]) is not None, "a relay request's base names no relay version")
    else:
        _require(base["relay_epoch"] is None and base["relay_hash"] is None, "a team request's base names no relay")


def check_request(doc: Any, policy: Policy) -> dict:
    """The request's shape, its home and payload rules and its signature by the requester's computer
    key in policy. Unknown fields are refused everywhere. Returns doc."""
    _require(isinstance(doc, dict) and set(doc) == FIELDS, "unexpected or missing fields")
    _require(doc["schema"] == SCHEMA and doc["type"] == TYPE, "unknown schema or type")
    _require(isinstance(doc["id"], str) and REQUEST_ID.fullmatch(doc["id"]) is not None, "the id is malformed")
    _require(getattr(policy, "schema", 1) == SCHEMA_2, "the team does not share through templates yet")
    _require(doc["repository"] == policy.repository, "the request belongs to another team store")
    _require(_name(doc["cid"]), "the credential id is malformed")
    _require(doc["home"] in HOMES, "the home is neither team nor relay")
    _require(doc["action"] in ACTIONS, "unknown action")
    _require(doc["action"] not in TEAM_ONLY or doc["home"] == "team", f"{doc['action']} is a team request")
    _require(doc["action"] not in RELAY_ONLY or doc["home"] == "relay", f"{doc['action']} is a relay request")
    by = doc["by"]
    _require(isinstance(by, builtins.list) and len(by) == 2 and all(_name(b) for b in by), "by is [person, computer]")
    created, expires = _time(doc["created_at"]), _time(doc["expires_at"])
    _require(created < expires <= created + LIFETIME, "expires_at is not within seven days after created_at")
    _check_payload(doc["action"], doc["payload"], doc["id"])
    _check_base(doc)
    who = (by[0], by[1])
    _require(who in policy.computers, f"{by[0]}/{by[1]} is not a computer of the team policy")
    try:
        policy.verify(doc, policy.computers[who][1])
    except SecretStoreError:
        _refuse("the signature is not the requester's computer key")
    return doc
