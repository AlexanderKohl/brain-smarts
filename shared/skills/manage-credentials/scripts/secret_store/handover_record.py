"""The handover record (design credential-admin-stage-3.md, H1): one record per source sign-in that is
being handed over to the relay, kept in the checkpoint folder beside the refresh journal, sealed to this
computer's X25519 key like the journal, named by the sign-in's journal key (SignIn.journal_key: entry and
field, then the repository and the grant object id), and guarded by the journal's own per-entry lock
(Journal.lock), so the local OAuth refresh and the handover of one sign-in never run at once.

The journal removes a refresh record after publication; this record survives that cleanup in a folder of
its own and is removed only when the handover has finished (the source tombstone is on GitHub). Its
states, in step order: fenced, sealed, sent, tested, activated, retire-committed, retired, and the two
ends abandoned (the relay never stored the token, so the source was unfenced) and recovery (the source
stays fenced; a fresh sign-in at the relay follows).

Beyond the fields of H1 a record carries the journal key it is named by and, from sealed on, the
envelope sealed to the relay, so a retry of the put sends the very envelope whose digest the relay holds
for the operation (H4). That envelope is readable only by the relay; the record itself only by this
computer. Messages never carry values."""

from __future__ import annotations

import datetime
import hashlib
import json
import re
from contextlib import contextmanager
from pathlib import Path
from typing import Any, Iterator

from . import envelope, fileio
from .errors import SecretStoreError
from .journal import Journal, label
from .keys import key_id

SCHEMA = 1
STATES = ("fenced", "sealed", "sent", "tested", "activated", "retire-committed", "retired", "abandoned",
          "recovery")
OPEN_STATES = STATES[:6] + ("recovery",)  # retired is removed at once; abandoned ends the handover
FIELDS = frozenset({"schema", "type", "key", "operation", "cid", "source", "target", "digest", "state",
                    "relay_outcome", "updated", "envelope"})
SOURCE_FIELDS = frozenset({"repository", "group", "entry", "field", "grant_revision", "shared_revision"})
TARGET_FIELDS = frozenset({"relay", "name", "revision"})
OPERATION = re.compile(r"[0-9a-f]{16}")
DIGEST = re.compile(r"[0-9a-f]{64}")


def _count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


def now() -> str:
    return datetime.datetime.now(datetime.timezone.utc).replace(microsecond=0).isoformat()


def check(record: Any) -> dict:
    """The record's shape (H1); a malformed record is refused, never repaired."""
    ok = (isinstance(record, dict) and set(record) <= FIELDS and FIELDS - {"envelope"} <= set(record)
          and record["schema"] == SCHEMA and record["type"] == "handover" and record["state"] in STATES
          and isinstance(record["key"], str) and record["key"]
          and isinstance(record["operation"], str) and OPERATION.fullmatch(record["operation"]) is not None
          and isinstance(record["cid"], str) and record["cid"]
          and isinstance(record["source"], dict) and set(record["source"]) == SOURCE_FIELDS
          and isinstance(record["target"], dict) and set(record["target"]) == TARGET_FIELDS
          and (record["digest"] is None or (isinstance(record["digest"], str) and DIGEST.fullmatch(record["digest"])))
          and (record["relay_outcome"] is None or isinstance(record["relay_outcome"], dict))
          and isinstance(record["updated"], str))
    if ok:
        src, tgt = record["source"], record["target"]
        ok = (all(isinstance(src[k], str) for k in ("repository", "group", "entry", "field"))
              and _count(src["grant_revision"]) and _count(src["shared_revision"])
              and isinstance(tgt["relay"], str) and isinstance(tgt["name"], str) and tgt["name"]
              and _count(tgt["revision"]))
    if ok and record["state"] in ("sealed", "sent", "tested"):
        ok = record["digest"] is not None and isinstance(record.get("envelope"), dict)
    elif ok and record["state"] in ("activated", "retire-committed", "retired"):
        # a recovery that ends in a fresh sign-in at the relay may never have sealed: both or neither
        ok = (record["digest"] is None) == ("envelope" not in record) and (
            "envelope" not in record or isinstance(record["envelope"], dict))
    if not ok:
        raise SecretStoreError("a handover record is malformed; the sign-in stays as it is")
    return record


def relay_key_id(relay_public: Any) -> str:
    """The relay key's id a record keeps in its target (H1): the first 16 hex of key_id of the relay's
    X25519 public key. The one function the admin page and the command line both use (it lives here, not
    in keys.py, which the relay copies)."""
    return key_id(relay_public)[:16]


def new(key: str, operation: str, cid: str, source: dict, target: dict) -> dict:
    """A record in state fenced (H3 step 1)."""
    return check({"schema": SCHEMA, "type": "handover", "key": key, "operation": operation, "cid": cid,
                  "source": dict(source), "target": dict(target), "digest": None, "state": "fenced",
                  "relay_outcome": None, "updated": now()})


class HandoverRecord:
    """The handover records of this computer, one per source sign-in, under the journal's lock."""

    def __init__(self, checkpoint_dir: Any, x25519_private: Any, journal: Journal | None = None) -> None:
        self.folder = Path(checkpoint_dir) / "handover"
        self._key = x25519_private
        self._key_id = key_id(x25519_private.public_key())
        self.journal = journal or Journal(checkpoint_dir, x25519_private)

    @staticmethod
    def _name(key: str) -> str:
        return hashlib.sha256(key.encode("utf-8")).hexdigest()[:40]  # the journal's name for the same key

    def path(self, key: str) -> Path:
        return self.folder / f"{self._name(key)}.handover"

    @contextmanager
    def lock(self, key: str) -> Iterator[None]:
        """The journal's per-entry lock: one lock for the local OAuth refresh and grant pair (H1)."""
        with self.journal.lock(key):
            yield

    def _open(self, path: Path, key: str | None) -> dict:
        shown = label(key) if key else path.stem
        try:
            obj = json.loads(path.read_text("utf-8"))
        except (OSError, ValueError):
            raise SecretStoreError(f"the handover record of {shown} cannot be read; the sign-in stays fenced") from None
        record = check(envelope.open_(obj, self._key_id, self._key))
        if key is not None and record["key"] != key:
            raise SecretStoreError(f"the handover record of {shown} is malformed; the sign-in stays fenced")
        return record

    def read(self, key: str) -> dict | None:
        path = self.path(key)
        return self._open(path, key) if path.exists() else None

    def write(self, key: str, record: dict) -> dict:
        record = check({**record, "updated": now()})
        if record["key"] != key:
            raise SecretStoreError("a handover record names another sign-in")
        header = {"repository": "local-handover", "group": "local", "id": self._name(key), "kind": "static",
                  "revision": 1}
        obj = envelope.seal(record, [(self._key_id, self._key.public_key())], header)
        fileio.write_durable(self.path(key), json.dumps(obj).encode("utf-8"))
        return record

    def remove(self, key: str) -> None:
        fileio.remove_durable(self.path(key))

    def all(self) -> list[dict]:
        """Every record on this computer, by entry, field and key (the order the page lists them in)."""
        if not self.folder.is_dir():
            return []
        found = [self._open(p, None) for p in self.folder.glob("*.handover")]
        return sorted(found, key=lambda r: (r["source"]["entry"], r["source"]["field"], r["key"]))

    def unfence(self, key: str) -> None:
        """Clear the journal's local disabled flag of key: only for a token the relay never stored (H3),
        or as the typed administrator step. The caller holds the lock."""
        fileio.remove_durable(self.journal.folder / f"{self.journal._name(key)}.disabled")
