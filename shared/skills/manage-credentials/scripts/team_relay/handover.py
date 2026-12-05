"""The sign-in handover to the relay (design credential-admin-stage-3.md, H3 and H6): a rotating sign-in
this computer refreshes is handed over to the relay with at most one authorised refresher at any time.

  run(credential, entry, field, hooks)   steps 0 to 7 of H3, for a new handover
  resume(record, hooks)                  continue a handover record from its state (H6)
  recover(record, hooks)                 R: the source stays fenced, the client material is restaged at
                                         the relay when it holds no row, and a fresh relay-connect follows;
                                         refused once abandoned or activated, it retires the source once
                                         the relay serves the row with token_origin signin

Steps: 0 ready (a rotating provider, a record with no row at the relay, a payload dry run that passes the
put-field check); 1 fence under Journal.lock (a calling journal refuses, the disabled flag is set, an
answered record is published, then the record is written fenced); 2 seal (the latest grant, sealed with
name, revision and cid); 3 send (the put names the operation and the digest; the record says sent before
the call, so a record that says sealed was certainly never sent); 4 tested (the relay's settled outcome);
5 evidence (advance to pending-delete with the operation and the condition read now); 6 activate
(relay-serve with the condition read now); 7 retire (the source's delete, until its tombstone is on
GitHub). Every resume sets the disabled flag again and sends only while the grant revision equals the
record's. The only automatic unfence is the relay's settled outcome refused (never stored).

Hooks hands in the opened store, the relay's admin call, the relay's public key and key id, the record's
cid and provider, and the retire of step 7 (an administrator transaction for a team entry, design 3B).
Messages name entries, credentials, states and codes, never a value."""

from __future__ import annotations

import secrets
from dataclasses import dataclass
from typing import Any, Callable

from secret_store import handover_record, oauth_ops
from secret_store.errors import SecretStoreError
from secret_store.handover_record import HandoverRecord
from secret_store.journal import Journal

from . import envelope, payload
from .client import RelayRefused, RelayUnreachable, require_relay
from .commands import condition_of

RELAY_MINIMUM = "0.8.0"  # operation rows, idempotent put and the rotation-gated advance (H4)
OUTCOME_KEYS = ("stage", "outcome", "rotated", "rotated_revision", "code", "state", "incarnation")


@dataclass
class Hooks:
    store: Any  # the opened store (personal or team) that holds the source sign-in
    admin: Callable[[str, dict], dict]  # RelayClient.admin
    relay_public: Any  # the relay's X25519 public key (relay.json)
    relay_key: str  # the relay's key id, kept in the record's target
    cid: str  # the relay record's credential id (commands.record_cid)
    provider: str  # the relay record's provider
    retire: Callable[[dict], bool]  # step 7 for a record's source: True once its tombstone is on GitHub
    group: str | None = None
    journal: Journal | None = None
    records: HandoverRecord | None = None
    unreachable: tuple = (RelayUnreachable, OSError)

    def ready(self) -> "Hooks":
        if self.journal is None:
            self.journal = Journal(self.store.config["checkpoint_dir"], self.store._identity().x25519)
        if self.records is None:
            self.records = HandoverRecord(self.store.config["checkpoint_dir"], self.store._identity().x25519,
                                          self.journal)
        return self


@dataclass(frozen=True)
class Result:
    state: str  # the record's state, or "finished" once the record is removed
    message: str
    operation: str | None = None


# ---------------------------------------------------------------- relay and store reads

def _status(hooks: Hooks) -> dict:
    status = hooks.admin("status", {})
    state = status.get("state", "ok")
    if state != "ok":
        raise SecretStoreError(f"the relay reports {state}; every handover step waits until that is resolved")
    require_relay(status, RELAY_MINIMUM)
    return status


def _row(status: dict, credential: str) -> dict | None:
    return next((c for c in status.get("credentials") or () if c.get("name") == credential), None)


def _operation(status: dict, operation: str) -> dict | None:
    return next((o for o in status.get("operations") or () if o.get("operation") == operation), None)


def _find(hooks: Hooks, entry: str, field: str, group: str | None) -> oauth_ops.SignIn | None:
    hooks.store.open()  # the latest verified state
    return oauth_ops.find(hooks.store, entry, field, group)


def _revisions(store: Any, signin: oauth_ops.SignIn) -> tuple[int, int]:
    objects = store.checkpoint.objects
    return objects[signin.grant_id]["revision"], objects[signin.oauth_id]["revision"]


def _view(answer: dict) -> dict:
    return {k: answer.get(k) for k in OUTCOME_KEYS}


def _save(hooks: Hooks, record: dict, state: str, **changes: Any) -> dict:
    return hooks.records.write(record["key"], {**record, **changes, "state": state})


def _result(record: dict, message: str, state: str | None = None) -> Result:
    return Result(state or record["state"], message, record["operation"])


# ---------------------------------------------------------------- steps 0 to 2

def run(credential: str, entry: str, field: str, hooks: Hooks) -> Result:
    """A new handover of the sign-in entry#field to the relay credential (H3, steps 0 to 7)."""
    hooks.ready()
    payload.check_provider(hooks.provider)  # step 0: a provider that keeps its refresh token is refused
    signin = _find(hooks, entry, field, hooks.group)
    if signin is None:
        raise SecretStoreError(f"there is no sign-in {entry}#{field}")
    if not signin.mine:
        oauth_ops.refuse_other(signin)
    key = signin.journal_key
    existing = hooks.records.read(key)
    if existing is not None and existing["state"] != "abandoned":
        raise SecretStoreError(f"a handover of {entry}#{field} is open ({existing['state']}, operation "
                               f"{existing['operation']}); resume or recover it")
    if _row(_status(hooks), credential) is not None:
        raise SecretStoreError(f"the relay already holds {credential}; a handover needs its record and no row")
    payload.build(hooks.store, signin, hooks.provider)  # the dry run: refused here, before anything is fenced
    with hooks.records.lock(key):
        found = hooks.journal.read(key)
        if found is not None and found["state"] == "calling":
            raise SecretStoreError(f"{entry}#{field} has an uncertain refresh; run replace-signin or wait")
        hooks.journal.set_disabled(key)  # from here this computer never refreshes the source
        if found is not None and found["state"] == "answered":  # its last answered token is put on disk
            hooks.journal._finish(key, found,
                                  lambda op, answer: oauth_ops.publish(hooks.store, signin, answer, op),
                                  lambda op, answer: oauth_ops.is_published(hooks.store, signin, op, answer))
        signin = _find(hooks, entry, field, signin.group)
        if signin is None or signin.journal_key != key:
            raise SecretStoreError(f"{entry}#{field} changed meanwhile; it stays fenced: run handover again")
        grant_revision, shared_revision = _revisions(hooks.store, signin)
        source = {"repository": signin.repository, "group": signin.group, "entry": entry, "field": field,
                  "grant_revision": grant_revision, "shared_revision": shared_revision}
        target = {"relay": hooks.relay_key, "name": credential, "revision": 1}
        record = hooks.records.write(key, handover_record.new(key, secrets.token_hex(8), hooks.cid, source, target))
        record = _seal(hooks, record, signin)
    return _send(hooks, record)


def _seal(hooks: Hooks, record: dict, signin: oauth_ops.SignIn) -> dict:
    """Step 2, under the lock: the payload of the latest grant, sealed to the relay with name, revision
    and cid; the digest and the envelope are kept so a retry sends the same put."""
    fields = payload.build(hooks.store, signin, hooks.provider)
    target = record["target"]
    sealed = envelope.seal(hooks.relay_public, target["name"], target["revision"], fields, record["cid"])
    return _save(hooks, record, "sealed", digest=payload.digest(fields), envelope=sealed)


# ---------------------------------------------------------------- steps 3 and 4

RECOVER = "recover"  # _guard's answer when a sent record meets an uncertain refresh


def _guard(hooks: Hooks, record: dict) -> oauth_ops.SignIn | str | None:
    """Every resume of fenced, sealed or sent, under the lock: the disabled flag is set again, then the
    refresh journal is read, as step 1 reads it. A calling journal (an uncertain refresh, made while the
    flag was absent) stops the send: a sent record goes to recovery (RECOVER: the token it carried may be
    spent), any other is refused and stays fenced. An answered journal is published (Journal._finish) and
    the sign-in found again, so the good token is on disk and the revision check below sees the refresh.
    The sign-in is returned only while its grant revision is still the record's, else None (the source
    refreshed meanwhile)."""
    key, src = record["key"], record["source"]
    hooks.journal.set_disabled(key)
    found = hooks.journal.read(key)
    if found is not None and found["state"] == "calling":
        if record["state"] == "sent":
            return RECOVER
        raise SecretStoreError(f"{src['entry']}#{src['field']} has an uncertain refresh; it stays fenced. Run "
                               "replace-signin, then resume the handover")
    signin = _find(hooks, src["entry"], src["field"], src["group"])
    if signin is None or signin.journal_key != key:
        return None
    if found is not None and found["state"] == "answered":  # its last answered token is put on disk
        hooks.journal._finish(key, found,
                              lambda op, answer: oauth_ops.publish(hooks.store, signin, answer, op),
                              lambda op, answer: oauth_ops.is_published(hooks.store, signin, op, answer))
        signin = _find(hooks, src["entry"], src["field"], src["group"])
        if signin is None or signin.journal_key != key:
            return None
    return signin if _revisions(hooks.store, signin)[0] == src["grant_revision"] else None


def _send(hooks: Hooks, record: dict) -> Result:
    key, src = record["key"], record["source"]
    with hooks.records.lock(key):
        signin = _guard(hooks, record)
        if signin == RECOVER:
            signin = None  # recovery below, after the lock: recover takes it itself
        elif signin is not None:
            if record["state"] == "fenced":
                record = _seal(hooks, record, signin)
            if record["state"] == "sealed":
                record = _save(hooks, record, "sent")  # before the call: sealed means never sent
        elif record["state"] != "sent":
            hooks.records.remove(key)  # nothing was sent: the record is discarded
    if signin is None:  # the source refreshed meanwhile (the grant revision moved)
        if record["state"] == "sent":
            return recover(record, hooks)
        return run(record["target"]["name"], src["entry"], src["field"], hooks)  # step 1, a new operation
    args = {"credential": record["target"]["name"], "revision": record["target"]["revision"],
            "envelope": record["envelope"], "operation": record["operation"], "cid": record["cid"],
            "digest": record["digest"], "source_revision": src["grant_revision"]}
    try:
        answer = hooks.admin("put", args)
    except RelayRefused as refusal:
        return _result(record, f"The relay refused the put ({refusal.code}); {src['entry']} stays fenced. "
                               "Run relay-status, then resume the handover.")
    except hooks.unreachable:
        return _result(record, f"No answer from the relay; {src['entry']} stays fenced. Resume the handover: "
                               "the put is retried with the same operation and digest.")
    return _tested(hooks, record, answer)


def _tested(hooks: Hooks, record: dict, answer: dict) -> Result:
    if not isinstance(answer, dict) or answer.get("stage") != "settled":
        return _result(record, "The relay has not settled the operation yet; resume the handover.")
    if answer.get("outcome") == "refused":  # never stored: the only automatic unfence
        with hooks.records.lock(record["key"]):
            hooks.records.unfence(record["key"])
            record = _save(hooks, record, "abandoned", relay_outcome=_view(answer))
        return _result(record, f"The relay never stored the token ({answer.get('code')}); "
                               f"{record['source']['entry']} is refreshed on this computer again.")
    record = _save(hooks, record, "tested", relay_outcome=_view(answer))
    return _after_test(hooks, record)


def _after_test(hooks: Hooks, record: dict) -> Result:
    outcome = record["relay_outcome"] or {}
    if outcome.get("outcome") == "passed" and outcome.get("rotated"):
        return _evidence(hooks, record)
    if outcome.get("outcome") == "failed-rotated":
        return _retest(hooks, record)
    if outcome.get("outcome") in ("uncertain", "failed-deleted"):
        return recover(record, hooks)
    return _result(record, f"The relay's outcome is {outcome.get('outcome')} without a recorded rotation, so it "
                           "cannot advance; the source stays fenced. Run handover recover.")


def _retest(hooks: Hooks, record: dict) -> Result:
    """H6, test failed and rotated: the row is kept (the rotated token is the only working copy); a
    retest with the condition read now settles the operation passed."""
    name = record["target"]["name"]
    want = condition_of(_row(_status(hooks), name))
    if want is None:
        return _result(record, f"The relay shows no row for {name} to test again; run relay-status.")
    try:
        hooks.admin("test", {"credential": name, "condition": want, "operation": record["operation"]})
    except RelayRefused as refusal:
        return _result(record, f"The relay refused the test ({refusal.code}); the relay keeps the rotated "
                               "sign-in. Run relay-status, then resume the handover.")
    except hooks.unreachable:
        return _result(record, "No answer from the relay to the test; resume the handover.")
    op = _operation(_status(hooks), record["operation"])
    if op is None or op.get("outcome") != "passed":
        return _result(record, "The relay's test failed again; it keeps the rotated sign-in. Resume to test "
                               f"again, or sign in at the relay with relay-connect --credential {name}.")
    record = _save(hooks, record, "tested", relay_outcome=_view({**op, "stage": "settled"}))
    return _evidence(hooks, record)


# ---------------------------------------------------------------- steps 5 to 7

def _advance(hooks: Hooks, record: dict, to: str, operation: bool) -> tuple[str | None, str | None]:
    """One advance with the condition read from relay-status now (V1). Returns (the row's state after it,
    a message when it stopped)."""
    name = record["target"]["name"]
    row = _row(_status(hooks), name)
    if row is None:
        return None, f"The relay holds no row for {name}."
    if row.get("cid") != record["cid"]:
        raise SecretStoreError(f"the relay's row {name} has another credential id; the handover stops")
    before = {"pending-delete": "pending-revoke", "serving": "pending-delete"}[to]
    if row["state"] != before:
        return row["state"], None
    args = {"credential": name, "to": to, "condition": condition_of(row)}
    if operation:
        args["operation"] = record["operation"]
    try:
        hooks.admin("advance", args)
    except RelayRefused as refusal:
        return row["state"], f"The relay refused to advance {name} to {to} ({refusal.code}); resume the handover."
    except hooks.unreachable:
        return row["state"], f"No answer from the relay while advancing {name}; resume the handover."
    return to, None


def _evidence(hooks: Hooks, record: dict) -> Result:
    """Step 5: pending-delete on the relay's own record of the rotation that killed the source token."""
    state, stop = _advance(hooks, record, "pending-delete", operation=True)
    if state is None:
        return recover(record, hooks)
    if stop is not None:
        return _result(record, stop)
    if state not in ("pending-delete", "serving"):
        return _result(record, f"The relay shows {record['target']['name']} {state}; resume the handover.")
    return _activate(hooks, record)


def _activate(hooks: Hooks, record: dict) -> Result:
    """Step 6: relay-serve with the condition read now; connectors switch to the relay."""
    state, stop = _advance(hooks, record, "serving", operation=False)
    if stop is not None or state is None:
        return _result(record, stop or f"The relay holds no row for {record['target']['name']}.")
    if state != "serving":
        return _result(record, f"The relay shows {record['target']['name']} {state}; resume the handover.")
    record = _save(hooks, record, "activated")
    return _retire(hooks, record)


def _retire(hooks: Hooks, record: dict) -> Result:
    """Step 7: the source's delete (an administrator transaction for a team entry); the record is removed
    once the tombstone is on GitHub. A retry never sends the token again."""
    src = record["source"]
    if hooks.retire(record):
        record = _save(hooks, record, "retired")
        hooks.records.remove(record["key"])
        return _result(record, f"{src['entry']} is handed over: the relay serves {record['target']['name']} and the "
                               "source is retired on GitHub.", "finished")
    record = _save(hooks, record, "retire-committed")
    return _result(record, f"The relay serves {record['target']['name']}; the retire of {src['entry']} is "
                           "committed here but not on GitHub yet. Resume the handover to push it.")


# ---------------------------------------------------------------- resume and recovery

def resume(record: dict, hooks: Hooks) -> Result:
    """Continue a handover from its record (H6); a record read from HandoverRecord.read or all."""
    hooks.ready()
    record = handover_record.check(record)
    state = record["state"]
    if state == "abandoned":
        return _result(record, "This handover was abandoned: the relay never stored the token.")
    if state == "recovery":
        return recover(record, hooks)
    if state in ("fenced", "sealed", "sent"):
        return _send(hooks, record)
    hooks.journal.set_disabled(record["key"])
    if state == "tested":
        return _after_test(hooks, record)
    return _retire(hooks, record)  # activated or retire-committed


NO_RECOVERY = {
    "abandoned": "the relay never stored the token and {entry} is refreshed on this computer again; start a new "
                 "handover instead",
    "activated": "the relay serves {name} already; resume the handover to retire {entry}",
    "retire-committed": "the relay serves {name} already; resume the handover to retire {entry}",
    "retired": "the relay serves {name} already and {entry} is retired",
}


def recover(record: dict, hooks: Hooks) -> Result:
    """R: the source stays fenced; when the relay holds no row the client material only (no token) is
    put again; a fresh sign-in at the relay (relay-connect) follows. Forward only. Refused for a handover
    that was abandoned (the source is unfenced) or that the relay already serves (activated,
    retire-committed, retired): recovery would refence or overwrite it. Recovery ends at step 7 once
    relay-status shows the row serving with token_origin signin, the fresh sign-in made at the relay."""
    hooks.ready()
    record = handover_record.check(record)
    with hooks.records.lock(record["key"]):
        current = hooks.records.read(record["key"])
        state = (current or record)["state"]
        if state in NO_RECOVERY:
            src = record["source"]
            raise SecretStoreError("this handover is not recovered: " + NO_RECOVERY[state].format(
                entry=src["entry"], name=record["target"]["name"]))
        hooks.journal.set_disabled(record["key"])
        if record["state"] != "recovery":
            record = _save(hooks, record, "recovery")
    name, src = record["target"]["name"], record["source"]
    row = _row(_status(hooks), name)
    if row is not None and row.get("state") == "serving" and row.get("token_origin") == "signin" \
            and row.get("cid") == record["cid"]:
        record = _save(hooks, record, "activated")  # the fresh sign-in serves: the source is retired (step 7)
        return _retire(hooks, record)
    restaged = ""
    if row is None:
        signin = _find(hooks, src["entry"], src["field"], src["group"])
        builder = payload.BUILDERS.get(hooks.provider)
        if signin is not None and signin.mine and builder is not None:
            fields = payload.client_fields(builder(hooks.store, signin))
            sealed = envelope.seal(hooks.relay_public, name, 1, fields, record["cid"])
            try:
                hooks.admin("put", {"credential": name, "revision": 1, "envelope": sealed})
                restaged = "The client material is restaged at the relay. "
            except RelayRefused as refusal:
                restaged = f"The relay refused the client material ({refusal.code}). "
            except hooks.unreachable:
                restaged = "No answer from the relay to the client material; recover again. "
    return _result(record, f"{src['entry']} stays fenced. {restaged}Sign in afresh at the relay: "
                           f"brain_secrets.py relay-connect --credential {name}.")
