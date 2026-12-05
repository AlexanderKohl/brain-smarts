"""The relay-* commands of brain_secrets.py (design 8.1, 8.5, 10.1 to 10.6). Values are typed only
into the masked window; output names credentials, fields, states, people and computers, never a
value. Every command that changes the relay or its document is an administrator's.

  relay-enrol [--out FILE]                     this computer: make its relay key, write the enrolment
  relay-admit (--enrolment FILE | --this-computer | --waiting LOGIN/COMPUTER)
                                               administrator: add a computer to relay.json; --waiting takes
                                               the key an enrolled computer's setup left (join.admit_waiting)
  relay-init --url URL --relay-key PUBLIC      administrator: the first relay.json
  relay-keygen --recovery-file FILE --railway-project ID --railway-environment ID --railway-service ID
                                               administrator: the relay's key pair (6.1, 6.3)
  relay-record --credential C (--file RECORD.json | --remove)   administrator: a credential's record
  relay-put --credential C --secret FIELD [...]   administrator: fields typed straight to the relay
  relay-connect --credential C                 administrator: the relay's own browser sign-in
  relay-move --credential C --entry E [--field F]  refused: the handover comes with Stage 3 of the admin page
  relay-revoke --credential C (--old-entry E [--old-field F] [--group G] | --no-old-secret)
  relay-serve --credential C                   administrator: serve, once the store copy is deleted
  relay-test --credential C                    administrator: test a credential waiting in pending-test again
  relay-status | relay-log [--person L] [--credential C] [--since DATE]
  relay-page                                   the credential admin page (an alias of admin-page)
  relay-disable | relay-enable (--credential C | --person L)
  relay-delete --credential C                  administrator: remove a credential from the relay
  relay-account --credential C --person L (--account ADDRESS | --remove)   administrator: the one account a
                                               person may connect to a per-person credential (design 16, D1)
  relay-revoke-grant --credential C --person L administrator: end a person's own grant at the provider
  relay-signin --credential C                  a member: connect your own account (design 16.3)
  relay-signout --credential C                 a member: disconnect it, revoked at the provider (16.5)

relay-delete, relay-serve, relay-revoke and relay-revoke-grant are command-line only throughout Stage 1
of the admin page (design credential-admin-page.md 1.3). From Stage 2 (R5, R7) relay-serve, relay-delete
and relay-revoke-grant send conditions: the cid, incarnation and revision relay-status showed for the
credential (relay-delete also the complete grant set, relay-revoke-grant the grant's), read before the
confirmation, so the relay refuses (condition-changed) when the row changed meanwhile. A relay that
reports no cid or incarnation (schema 1, a legacy row) gets the request without one, as before.
relay-revoke is unchanged (R5, F6). Under schema 2 relay-put and relay-move seal under the record's cid."""

from __future__ import annotations

import argparse
import json
import sys
import time
import webbrowser
from pathlib import Path
from typing import Any, Callable

from secret_store import canonical
from secret_store.errors import SecretStoreError

COMMANDS = ("relay-account", "relay-admit", "relay-connect", "relay-delete", "relay-disable", "relay-enable",
            "relay-enrol", "relay-init", "relay-keygen", "relay-log", "relay-move", "relay-put", "relay-record",
            "relay-revoke", "relay-revoke-grant", "relay-page", "relay-serve", "relay-signin", "relay-signout",
            "relay-status", "relay-test")
# Design credential-admin-page.md 1.3: the page offers no form for these, whatever the relay reports.
COMMAND_LINE_ONLY = ("relay-delete", "relay-serve", "relay-revoke", "relay-revoke-grant")
NOT_OFFERED = {"relay-move": "comes with Stage 3: the sign-in handover (design credential-admin-stage-3.md)"}
SIGNIN_WAIT = 300
# What a member is told before their first sign-in (design 16.9, D5); they type yes to go on.
DISCLOSURE = ("Your own account will be connected to the team credential relay. The relay keeps your sign-in, "
              "not your computer, and uses it only for your own brain's calls. Whoever runs the relay (its "
              "administrator, with the relay's server and database) could read the mail, calendar and files "
              "this sign-in reaches. You can disconnect at any time with relay-signout, or by removing the "
              "app in your account's security settings.")
CONNECT_WAIT = 300


def print_event(kind: str, params: dict) -> None:
    """Today's terminal text of the relay's typed event (design credential-admin-page.md 1.1)."""
    if kind != "signin-disclosure":
        raise ValueError(f"unknown event {kind!r}")
    print(DISCLOSURE)


def _checked_start(client: Any, start: Any) -> str:
    """Vault M4: a sign-in address the relay returns is opened or shown only when it lies under the
    relay's own address (the view.url the verified relay document names, which the client was made
    with). The address itself is never put in the error: it works once and is a credential."""
    base = str(client.url).rstrip("/") + "/"
    if not isinstance(start, str) or not start.startswith(base):
        raise SecretStoreError("the relay answered a sign-in address outside its own address; nothing was opened")
    return start


def parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="brain_secrets.py", description="The team credential relay.")
    sub = p.add_subparsers(dest="command", required=True)
    sub.add_parser("relay-enrol").add_argument("--out")
    admit = sub.add_parser("relay-admit").add_mutually_exclusive_group(required=True)
    admit.add_argument("--enrolment")
    admit.add_argument("--this-computer", action="store_true")
    admit.add_argument("--waiting", metavar="LOGIN/COMPUTER", help="the relay key an enrolled computer's setup left")
    init = sub.add_parser("relay-init")
    init.add_argument("--url", required=True)
    init.add_argument("--relay-key", required=True, help="the relay's public key, as relay-keygen printed it")
    keygen = sub.add_parser("relay-keygen")
    for name in ("--recovery-file", "--railway-project", "--railway-environment", "--railway-service"):
        keygen.add_argument(name, required=True)
    record = sub.add_parser("relay-record")
    record.add_argument("--credential", required=True)
    what = record.add_mutually_exclusive_group(required=True)
    what.add_argument("--file")
    what.add_argument("--remove", action="store_true")
    put = sub.add_parser("relay-put")
    put.add_argument("--credential", required=True)
    put.add_argument("--secret", action="append", required=True, metavar="FIELD")
    move = sub.add_parser("relay-move")
    move.add_argument("--credential", required=True)
    move.add_argument("--entry", required=True)
    move.add_argument("--field", default="oauth_token_json")
    sub.add_parser("relay-connect").add_argument("--credential", required=True)
    sub.add_parser("relay-delete").add_argument("--credential", required=True)
    sub.add_parser("relay-serve").add_argument("--credential", required=True)
    sub.add_parser("relay-test").add_argument("--credential", required=True)
    revoke = sub.add_parser("relay-revoke")
    revoke.add_argument("--credential", required=True)
    old = revoke.add_mutually_exclusive_group(required=True)
    old.add_argument("--old-entry")
    old.add_argument("--no-old-secret", action="store_true")
    revoke.add_argument("--old-field", default="oauth_token_json")
    revoke.add_argument("--group")
    sub.add_parser("relay-status")
    sub.add_parser("relay-page")
    account = sub.add_parser("relay-account")
    account.add_argument("--credential", required=True)
    account.add_argument("--person", required=True)
    which = account.add_mutually_exclusive_group(required=True)
    which.add_argument("--account")
    which.add_argument("--remove", action="store_true")
    revoke_grant = sub.add_parser("relay-revoke-grant")
    revoke_grant.add_argument("--credential", required=True)
    revoke_grant.add_argument("--person", required=True)
    signin = sub.add_parser("relay-signin")
    signin.add_argument("--credential", required=True)
    signin.add_argument("--yes", action="store_true", help="the notice was read; do not ask")
    sub.add_parser("relay-signout").add_argument("--credential", required=True)
    log = sub.add_parser("relay-log")
    for name in ("--person", "--credential", "--since"):
        log.add_argument(name)
    for switch in (sub.add_parser("relay-disable").add_mutually_exclusive_group(required=True),
                   sub.add_parser("relay-enable").add_mutually_exclusive_group(required=True)):
        switch.add_argument("--credential")
        switch.add_argument("--person")
    return p


# ---------------------------------------------------------------- the relay document

def _change_document(client_check: Callable[[dict], dict] | None, change: Callable[[dict], None],
                     message: str) -> str:
    """Sign, check at the relay where it can be reached, commit and push the next relay.json, all under
    the clone's lock and against what GitHub holds (document.change). An unchanged document is not
    written; the current commit is returned."""
    from secret_store.team import TeamStore

    from . import document
    store = TeamStore().open()
    clone = document.clone_path()
    commit = document.change(clone, store.policy, store._identity().ed25519, change, message, client_check)
    return commit or document._git(clone, "rev-parse", "HEAD").stdout.decode("ascii").strip()


def _check_with(client: Any) -> Callable[[dict], dict]:
    """The relay's check of a proposed relay.json; when the relay has not pulled the policy the document
    names yet, it is waited for, 90 seconds at most (relay R0 2.6)."""
    from .document import RelayCheck
    return RelayCheck(lambda doc, timeout: client.admin("check", {"document": doc}, timeout=timeout),
                      lambda timeout: client.admin("status", timeout=timeout))


def _admin_client():
    from .client import for_this_computer
    client, _context = for_this_computer(admin=True)
    return client


def relay_enrol(out: str | None) -> int:
    from secret_store.team import TeamStore

    from . import keys
    store = TeamStore().open()
    me = store._identity()
    try:
        relay_key = keys.load(me.person, me.computer)
    except SecretStoreError:
        relay_key = keys.create_relay_key(me.person, me.computer)
    doc = keys.enrolment(store.policy.repository, me.person, me.computer, relay_key, me.ed25519)
    path = Path(out or f"relay-enrolment-{me.person}-{me.computer}.json").resolve()
    path.write_bytes(canonical.dumps(doc))
    print(f"Relay key ready for {me.person}/{me.computer}. Enrolment written to {path}; it holds a public key "
          "only. Send it to an administrator, who runs: brain_secrets.py relay-admit --enrolment FILE")
    return 0


def relay_admit(enrolment: str | None, this_computer: bool) -> int:
    from secret_store.team import TeamStore

    from . import keys
    if this_computer:
        store = TeamStore().open()
        me = store._identity()
        try:
            relay_key = keys.load(me.person, me.computer)
        except SecretStoreError:
            relay_key = keys.create_relay_key(me.person, me.computer)
        doc = keys.enrolment(store.policy.repository, me.person, me.computer, relay_key, me.ed25519)
    else:
        doc = canonical.loads(Path(enrolment).read_bytes())
    person, computer, public = keys.verify_enrolment(doc, TeamStore().open().policy)

    def change(relay_doc: dict) -> None:
        relay_doc["computers"].setdefault(person, {})[computer] = public
    commit = _change_document(None, change, f"Admit {person}/{computer} to the relay")
    print(f"{person}/{computer} is in relay.json (commit {commit[:12]}); the relay serves it from its next pull.")
    return 0


def relay_admit_waiting(waiting: str, say: Callable[[str], None]) -> int:
    """The continuation of a manual enrol-approve --team (design credential-admin-page.md 1.2): add the
    relay key login/computer's setup left in the team repository, as invite does (join.admit_waiting)."""
    from secret_store.policy import NAME
    from secret_store.team import TeamStore

    from . import join
    login, sep, computer = waiting.partition("/")
    if not sep or not NAME.fullmatch(login) or not NAME.fullmatch(computer):
        raise SecretStoreError(f"{waiting!r} is not LOGIN/COMPUTER")
    join.admit_waiting(TeamStore().open(), login, computer, say=say)
    return 0


def relay_init(url: str, relay_key: str) -> int:
    from secret_store.team import TeamStore

    from . import document
    store = TeamStore().open()
    clone = document.clone_path()
    with document.changing(clone):  # the absence is checked and the first version written under one lock
        document.pull(clone)
        if document.read(clone) is not None:
            raise SecretStoreError("brain-team-relay already has a relay.json")
        me = store._identity()
        if me.person not in store.policy.doc["administrators"]:
            raise SecretStoreError("only an administrator of the team store starts the relay document")
        doc = document.first(store.policy, me.ed25519, url, relay_key, me.person)
        document.verify(doc, store.policy)
        commit = document.write(clone, doc, "The relay document: address, key and first administrator")
    print(f"relay.json written (commit {commit[:12]}). Next: relay-admit --this-computer, then relay-record.")
    return 0


def relay_record(credential: str, file: str | None, remove: bool) -> int:
    record = None if remove else json.loads(Path(file).read_text("utf-8"))

    def change(doc: dict) -> None:
        if remove:
            doc["credentials"].pop(credential, None)
            return
        old = doc["credentials"].get(credential) or {}
        if record.get("per_person") and "accounts" not in record and "accounts" in old:
            record["accounts"] = old["accounts"]  # a record file holds no person's account (relay-account does)
        doc["credentials"][credential] = record
    client = _admin_client()
    commit = _change_document(_check_with(client), change,
                              f"{'Remove' if remove else 'Set'} the relay record of {credential}")
    print(f"The record of {credential} is {'removed' if remove else 'set'} in relay.json (commit {commit[:12]}).")
    return 0


# ---------------------------------------------------------------- credentials at the relay

def _row(client: Any, credential: str) -> dict | None:
    return next((c for c in client.admin("status")["credentials"] if c["name"] == credential), None)


def _is_count(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool) and value >= 1


def condition_of(row: dict | None) -> dict | None:
    """The condition of a credential row as relay-status shows it (R7, G3): {cid, incarnation,
    revision}; None when the relay reports no cid or incarnation (schema 1, or a legacy row)."""
    if not isinstance(row, dict) or not isinstance(row.get("cid"), str) or not row["cid"]:
        return None
    if not _is_count(row.get("incarnation")) or not _is_count(row.get("revision")):
        return None
    return {"cid": row["cid"], "incarnation": row["incarnation"], "revision": row["revision"]}


def grant_set_of(status: dict, credential: str) -> list[dict] | None:
    """relay-delete's complete grant set (G4): {person, incarnation, revision} of every grant under the
    credential, by person; None when a grant reports no incarnation (then no condition is sent)."""
    found = []
    for grant in status.get("grants") or ():
        if grant.get("credential") != credential:
            continue
        if not _is_count(grant.get("incarnation")) or not _is_count(grant.get("revision")):
            return None
        found.append({"person": grant["person"], "incarnation": grant["incarnation"], "revision": grant["revision"]})
    return sorted(found, key=lambda g: g["person"])


def grant_condition_of(status: dict, credential: str, person: str) -> dict | None:
    """relay-revoke-grant's condition (R7): {cid, person, incarnation, revision} of person's grant."""
    grant = next((g for g in status.get("grants") or ()
                  if g.get("credential") == credential and g.get("person") == person), None)
    found = condition_of(grant)
    return None if found is None else {**found, "person": person}


def _shown(want: dict | None) -> str:
    return "" if want is None else f" (incarnation {want['incarnation']}, revision {want['revision']})"


def record_cid(view: Any, credential: str) -> str | None:
    """The record's immutable cid under schema 2 (R7), which a sealed envelope binds; None under schema 1."""
    if getattr(view, "schema", 1) != 2:
        return None
    cid = view.records[credential].get("cid")
    if not isinstance(cid, str) or not cid:
        raise SecretStoreError(f"relay.json's record {credential} has no credential id")
    return cid


def relay_put(credential: str, fields: list[str], ask: Callable | None) -> int:
    from . import envelope
    from .client import for_this_computer
    client, (_store, view, _clone) = for_this_computer(admin=True)
    if credential not in view.records:
        raise SecretStoreError(f"relay.json has no record for {credential}; run relay-record first")
    answer = (ask or _ask_window)(f"Relay {credential}", list(fields))
    if answer is None:
        print("Cancelled; nothing was sent.")
        return 1
    row = _row(client, credential)
    revision = (row["revision"] if row else 0) + 1
    sealed = envelope.seal(view.relay_public, credential, revision, dict(answer[0]), record_cid(view, credential))
    result = client.admin("put", {"credential": credential, "revision": revision, "envelope": sealed})
    print(f"Sent {', '.join(sorted(fields))} of {credential} to the relay. Test: {result['test']}; "
          f"state: {result['state']}.")
    return 0 if result["test"] != "failed" else 1


def relay_move(credential: str, entry: str, field: str, confirm: Callable[[str], str] | None = None) -> int:
    """Move a rotating sign-in that only its owner's personal store has ever held into the relay
    (the owner's choice for HighLevel: the existing app and key, no new installation). Under the
    store's refresh lock for the entry, so no refresh here can run meanwhile: the grant is read, the
    client id and secret, the refresh token, the company id and the redirect address the sign-in was
    made with are sealed to the relay, and the relay tests them. HighLevel rotates the refresh token on
    the relay's first refresh, which leaves the store's copy dead: that rotation is the revocation of
    10.1, step 2. This computer's refresher is switched off when the token was rotated, or when the
    outcome is unknown; it stays on only when the relay certainly did not use the token."""
    import os

    from secret_store import oauth_ops
    from secret_store.journal import Journal
    from secret_store.store import SecretStore

    from . import envelope, revoke
    from .client import RelayUnreachable, for_this_computer
    client, (_store, view, _clone) = for_this_computer(admin=True)
    if credential not in view.records or view.records[credential].get("provider") != "highlevel":
        raise SecretStoreError(f"relay.json has no HighLevel record {credential}; only a HighLevel sign-in is moved")
    if _row(client, credential) is not None:
        raise SecretStoreError(f"the relay already holds {credential}; it is moved in once")
    if (confirm or input)(f"Type {credential} to move {entry} into the relay; this computer stops refreshing it: "
                          ).strip() != credential:
        print("Nothing was moved.")
        return 1
    store = SecretStore().open()
    signin = oauth_ops.find(store, entry, field)
    if signin is None or not signin.mine:
        raise SecretStoreError(f"{entry} is not a sign-in this computer refreshes")
    journal = Journal(store.config["checkpoint_dir"], store._identity().x25519)
    key = signin.journal_key
    with journal.lock(key):
        record = journal.read(key)
        if record is not None and record["state"] == "calling":
            raise SecretStoreError(f"{entry} has an uncertain refresh; it cannot be moved")
        store.open()  # the latest verified state, read under the lock: no refresh here can rotate it now
        signin = oauth_ops.find(store, entry, field)
        shared, grant = oauth_ops.read_shared(store, signin), oauth_ops.read_grant(store, signin)
        fields = {"client_id": str(store.get_record(entry).get("client_id", "")),
                  "client_secret": str(revoke.find_token(grant, "client_secret") or ""),
                  "refresh_token": str(revoke.find_token(grant, "refresh_token") or ""),
                  "company_id": str(revoke.find_token(shared, "company_id") or ""),
                  "scope": str(revoke.find_token(shared, "scope") or ""),
                  "redirect_uri": os.environ.get("GHL_REDIRECT_URI", "").strip() or "http://localhost:8766/oauth/callback"}
        missing = sorted(k for k, v in fields.items() if not v and k != "scope")
        if missing:
            raise SecretStoreError(f"{entry} lacks " + ", ".join(missing))
        sealed = envelope.seal(view.relay_public, credential, 1, fields, record_cid(view, credential))
        try:
            result = client.admin("put", {"credential": credential, "revision": 1, "envelope": sealed})
        except (RelayUnreachable, OSError):
            journal.set_disabled(key)  # the relay may have rotated the token: never refresh it here again
            print("No answer from the relay: the token may already be rotated there. This computer no longer "
                  "refreshes the entry. Run relay-status before anything else.")
            return 1
        if result.get("rotated") or result.get("uncertain"):
            journal.set_disabled(key)  # the store's token is dead, or may be: never sent from here again
    print(f"Moved {entry} into the relay as {credential}. Test: {result['test']}; state: {result.get('state')}.")
    if not result.get("rotated"):
        print("The relay did not rotate the refresh token. " + (
            "Its refresh was uncertain, so the store's copy may be dead; this computer no longer refreshes it. "
            "Sign in again at the relay with relay-connect." if result.get("uncertain") else
            "The relay holds nothing; the store's copy works as before and this computer still refreshes it."))
        return 1
    if result["test"] != "passed":
        print("HighLevel rotated the token, so the relay holds the only working copy, but its test failed; the "
              f"store's copy is dead. Run relay-status, then relay-test --credential {credential}; if the relay "
              f"shows the sign-in ended, sign in again at the relay with relay-connect --credential {credential}.")
        return 1
    client.admin("advance", {"credential": credential, "to": "pending-delete"})
    print(f"The refresh token was rotated at HighLevel, so the store's copy is dead. Next: brain_secrets.py delete "
          f"--entry {entry} --field {field}, then brain_secrets.py relay-serve --credential {credential}")
    return 0


def _ask_window(title: str, fields: list[str]):
    from secret_window import ask_secrets
    return ask_secrets(title, fields, False)


def relay_connect(credential: str, opener: Callable[[str], Any] = webbrowser.open,
                  sleep: Callable[[float], None] = time.sleep) -> int:
    client = _admin_client()
    before = _row(client, credential)
    start = client.admin("connect", {"credential": credential})
    address = _checked_start(client, start.get("start"))
    print("Opening the browser at the relay's sign-in. Sign in with the account the record names.")
    opener(address)
    waited = 0
    while waited < CONNECT_WAIT:
        sleep(5)
        waited += 5
        row = _row(client, credential)
        if row and before and row["revision"] >= before["revision"] + 2 and row["state"] == before["state"]:
            print("The sign-in finished but the relay's test call failed, so it was dropped; nothing else changed.")
            return 1
        if row and before and row["revision"] != before["revision"] and row["state"] != "pending-test":
            print(f"Signed in at the relay; {credential} is now {row['state']}.")
            if row["state"] == "pending-revoke":
                print(f"Next: brain_secrets.py relay-revoke --credential {credential} --old-entry ENTRY "
                      "(or --no-old-secret when there is none)")
            return 0
    print("No finished sign-in was seen in five minutes; run relay-status, or relay-connect again.")
    return 1


def _old_signin(entry: str, field: str, group: str | None) -> dict:
    from secret_store import oauth_ops
    from secret_store.store import SecretStore
    from secret_store.team import TeamStore
    store = (TeamStore() if group else SecretStore()).open()
    signin = oauth_ops.find(store, entry, field, group)
    if signin is None:
        raise SecretStoreError(f"there is no sign-in {entry} {field}")
    return oauth_ops.read(store, signin)


def relay_revoke(credential: str, old_entry: str | None, old_field: str, group: str | None,
                 no_old_secret: bool, confirm: Callable[[str], str] | None = None) -> int:
    from . import revoke
    client = _admin_client()
    row = _row(client, credential)
    if row is None or row["state"] != "pending-revoke":
        raise SecretStoreError(f"{credential} is not waiting for its old secret to be revoked")
    if no_old_secret:
        client.admin("advance", {"credential": credential, "to": "pending-delete"})
        print(f"{credential} had no old secret; next: brain_secrets.py relay-serve --credential {credential}")
        return 0
    record = _old_signin(old_entry, old_field, group)
    refresh_token = revoke.find_token(record, "refresh_token")
    if not refresh_token:
        raise SecretStoreError(f"{old_entry} holds no refresh token to revoke")
    if (confirm or input)(f"Type {credential} to revoke the old sign-in {old_entry} at Google now: ").strip() != credential:
        print("Nothing was revoked.")
        return 1
    outcome = revoke.google_revoke(refresh_token)
    if outcome.state == "uncertain":
        expires = revoke.find_token(record, "expires_at")
        access = revoke.find_token(record, "access_token")
        fresh = access if expires is None or str(expires) > str(int(time.time()) + 60) else None
        outcome = revoke.google_probe(fresh, revoke.http_status)
    print(f"Revocation: {outcome.detail}.")
    if outcome.state != "dead":
        print("The relay stays in pending-revoke and does not serve. "
              + ("Run relay-revoke again." if outcome.state == "alive" else
                 "Check the Google account's third-party access page and remove the old app's access there, "
                 "then run relay-revoke again."))
        return 1
    client.admin("advance", {"credential": credential, "to": "pending-delete"})
    flag = f" --group {group}" if group else ""
    print(f"Next: brain_secrets.py delete --entry {old_entry} --field {old_field}{flag}, then "
          f"brain_secrets.py relay-serve --credential {credential}")
    return 0


def relay_serve(credential: str, condition: dict | None = None) -> int:
    """Serve credential, on the condition the row is still the one read here (or the one condition
    names, as the page read it): {cid, incarnation, revision} (R5, G3)."""
    client = _admin_client()
    row = _row(client, credential)
    if row is None or row["state"] != "pending-delete":
        raise SecretStoreError(f"{credential} is not ready to serve (it must be pending-delete)")
    want = condition if condition is not None else condition_of(row)
    client.admin("advance", {"credential": credential, "to": "serving",
                             **({"condition": want} if want is not None else {})})
    print(f"The relay now serves {credential}. Connectors use it through the relay from now on.")
    return 0


def relay_test(credential: str) -> int:
    result = _admin_client().admin("test", {"credential": credential})
    print(f"Test of {credential}: {result['test']}; state: {result['state']}.")
    return 0 if result["test"] == "passed" else 1


def relay_status() -> int:
    client = _admin_client()
    status = client.admin("status")
    if status.get("version"):
        print(f"relay {status['version']} ({status.get('commit') or 'unknown'})")
    else:
        print("relay 0.5.3 or older (it names no version)")
    if status.get("state") == "invalid":
        print("The relay refuses every call (policy-invalid): a version after the served one does not verify. "
              f"Served: policy.json at {status.get('policy_commit')} in brain-team-secrets, relay.json at "
              f"{status.get('relay_commit')} in brain-team-relay. Reset the branch that moved to its served commit.")
    print(f"Policy epoch {status['policy_epoch']}, relay document epoch {status['relay_epoch']}.")
    for c in status["credentials"]:
        flags = [f for f, on in (("ended", c["ended"]), ("uncertain refresh", c["uncertain"])) if on]
        print(f"{c['name']}: {c['state']}, revision {c['revision']}, fields: {', '.join(c['fields']) or 'none'}"
              + (f" ({', '.join(flags)})" if flags else ""))
    waiting = sorted(set(status["records"]) - {c["name"] for c in status["credentials"]})
    if waiting:
        print("Records with no credential at the relay yet: " + ", ".join(waiting))
    for g in status.get("grants", []):
        flags = [f for f, on in (("ended", g["ended"]), ("uncertain refresh", g["uncertain"]),
                                 ("not in the team since " + str(g["missing_since"]), g["missing_since"])) if on]
        print(f"{g['credential']} for {g['person']} ({g['account']}): {g['state']}"
              + (f" ({', '.join(flags)})" if flags else ""))
    for kind, name in status["switches"]:
        print(f"Switched off: {kind} {name}")
    return 0


def relay_log(person: str | None, credential: str | None, since: str | None) -> int:
    rows = _admin_client().admin("log", {k: v for k, v in (("person", person), ("credential", credential),
                                                            ("since", since)) if v is not None})["rows"]
    for r in rows:
        print(f"{r['at']}  {r['person'] or '-'}/{r['computer'] or '-'}  {r['credential'] or '-'}  "
              f"{r['method'] or '-'} {r['host'] or ''}{r['path'] or ''}  {r['status'] or ''} {r['code'] or ''}")
    if not rows:
        print("No use in that window.")
    return 0


def relay_switch(on: bool, credential: str | None, person: str | None) -> int:
    kind, name = ("credential", credential) if credential else ("person", person)
    _admin_client().admin("enable" if on else "disable", {"kind": kind, "name": name})
    print(f"{kind} {name} is switched {'on' if on else 'off'} at the relay.")
    return 0


def relay_account(credential: str, person: str, account: str | None) -> int:
    """Name, or with None remove, the one account person may connect to a per-person credential (16.2,
    D1); the relay refuses any other account at its callback. The checks the relay's record parser makes
    run here first, so a document the relay would refuse is never pushed."""
    import re
    from secret_store.policy import NAME
    if not NAME.fullmatch(person):
        raise SecretStoreError(f"{person!r} is not a login the team policy can hold")
    if account is not None and not re.fullmatch(r"[A-Za-z0-9._%+-]{1,128}@[A-Za-z0-9.-]{1,126}\.[A-Za-z]{2,24}", account):
        raise SecretStoreError(f"{account!r} is not an e-mail address")

    def change(doc: dict) -> None:
        record = doc["credentials"].get(credential)
        if record is None or not record.get("per_person"):
            raise SecretStoreError(f"relay.json has no per-person record {credential}")
        accounts = dict(record.get("accounts") or {})
        if account is None:
            accounts.pop(person, None)
        else:
            taken = [p for p, a in accounts.items() if p != person and a.lower() == account.lower()]
            if taken:
                raise SecretStoreError(f"{account} is already {taken[0]}'s account; each person needs their own")
            accounts[person] = account
        record["accounts"] = dict(sorted(accounts.items()))
    client = _admin_client()
    commit = _change_document(_check_with(client), change, f"Account of {person} for {credential}")
    print(f"{person}'s account for {credential} is {'removed' if account is None else 'set'} "
          f"(commit {commit[:12]}).")
    return 0


def relay_revoke_grant(credential: str, person: str, confirm: Callable[[str], str] | None = None,
                       condition: dict | None = None) -> int:
    """End person's grant, on the condition it is still the grant relay-status shows once the login is
    typed again (or the one condition names, as the page read it): {cid, person, incarnation,
    revision} (R7)."""
    if (confirm or input)(f"Type {person} to end {person}'s own sign-in to {credential}: ").strip() != person:
        print("Nothing was changed.")
        return 1
    client = _admin_client()  # nothing reaches the relay before the login is typed again
    want = condition if condition is not None else grant_condition_of(client.admin("status"), credential, person)
    result = client.admin("revoke-grant", {"credential": credential, "person": person,
                                           **({"condition": want} if want is not None else {})})
    return _said_revoked(result["revoked"], f"{person}'s sign-in to {credential}")


def _said_revoked(outcome: str, what: str) -> int:
    print({"done": f"{what} is revoked at the provider and removed from the relay.",
           "not-sent": f"The provider could not be reached; nothing changed. Run the command again.",
           "refused": f"The provider refused the revocation: {what} is switched off at the relay, but may still be "
                      "valid at the provider. Remove the app in the account's security settings, or run the "
                      "command again.",
           "uncertain": f"The provider's answer was lost: {what} is switched off at the relay, but may still be "
                        "valid at the provider. Remove the app in the account's security settings, or run the "
                        "command again."}.get(outcome, f"Revocation: {outcome}."))
    return 0 if outcome == "done" else 1


def _member_client():
    from .client import for_this_computer
    client, _context = for_this_computer()
    return client


def relay_signin(credential: str, agreed: bool, opener: Callable[[str], Any] = webbrowser.open,
                 confirm: Callable[[str], str] | None = None, sleep: Callable[[float], None] = time.sleep,
                 event: Callable[[str, dict], None] | None = None) -> int:
    """Connect this person's own account (16.3). The disclosure goes out as the signin-disclosure event
    before the prompt. The one-time address is opened in the browser only when it lies under the relay's
    own address (vault M4), and never logged; it is printed once, to this terminal only, when no browser
    opens."""
    client = _member_client()
    before = client.signin_status(credential)
    if not agreed:
        (event or print_event)("signin-disclosure", {"credential": credential})
        if (confirm or input)("Type yes to go on: ").strip().lower() != "yes":
            print("Nothing was changed.")
            return 1
    address = _checked_start(client, client.signin(credential).get("start"))
    print(f"Sign in with {before.get('account') or 'the account assigned to you'}.")
    if opener(address):
        print("The sign-in is open in your browser.")
    else:
        print("Open this address in your browser within five minutes; it works once: " + address)
    waited = 0
    while waited < SIGNIN_WAIT:
        sleep(5)
        waited += 5
        now = client.signin_status(credential)
        if now.get("state") == "serving" and now.get("revision") != before.get("revision"):
            print(f"Connected: your brain now uses {now.get('account')} through the relay for {credential}.")
            return 0
    print("No finished sign-in was seen in five minutes. If the page said the account was not the one assigned "
          "to you, ask an administrator; otherwise run relay-signin again.")
    return 1


def relay_signout(credential: str) -> int:
    result = _member_client().signout(credential)
    return _said_revoked(result["revoked"], f"your sign-in to {credential}")


def relay_delete(credential: str, confirm: Callable[[str], str] | None = None, condition: dict | None = None,
                 grants: list[dict] | None = None) -> int:
    """Remove credential with its grants, on the condition the row and the complete grant set are still
    the ones read before the confirmation (or the ones the page passes): G4. Without a cid or an
    incarnation to bind (schema 1, a legacy or retired row), the request goes by name, as before."""
    client = _admin_client()
    if condition is None:
        status = client.admin("status")
        row = next((c for c in status["credentials"] if c["name"] == credential), None)
        condition, grants = condition_of(row), grant_set_of(status, credential)
        if condition is None or grants is None:
            condition, grants = None, None
    elif grants is None:
        raise SecretStoreError("a condition on relay-delete comes with the complete grant set")
    people = f"; its grants of {', '.join(g['person'] for g in grants)} go too" if grants else ""
    if (confirm or input)(f"Type {credential} to remove it from the relay{_shown(condition)}{people}: "
                          ).strip() != credential:
        print("Nothing was removed.")
        return 1
    client.admin("delete", {"credential": credential,
                            **({"condition": condition, "grants": grants} if condition is not None else {})})
    print(f"{credential} is removed from the relay.")
    return 0


def _admin_page() -> int:
    """relay-page is an alias of admin-page (design credential-admin-page.md 1.8)."""
    from admin_page import launch
    code = launch.main()
    return 0 if code is None else code


def main(argv: list[str], ask: Callable | None = None, confirm: Callable | None = None,
         say: Callable[[str], None] = print, event: Callable[[str, dict], None] | None = None) -> int:
    args = parser().parse_args(argv)
    try:
        if args.command in NOT_OFFERED:
            raise SecretStoreError(f"{args.command} {NOT_OFFERED[args.command]}; nothing was changed")
        if args.command == "relay-enrol":
            return relay_enrol(args.out)
        if args.command == "relay-admit":
            if args.waiting:
                return relay_admit_waiting(args.waiting, say)
            return relay_admit(args.enrolment, args.this_computer)
        if args.command == "relay-init":
            return relay_init(args.url, args.relay_key)
        if args.command == "relay-keygen":
            from .keygen import relay_keygen
            return relay_keygen(args.recovery_file, args.railway_project, args.railway_environment,
                                args.railway_service)
        if args.command == "relay-record":
            return relay_record(args.credential, args.file, args.remove)
        if args.command == "relay-put":
            return relay_put(args.credential, args.secret, ask)
        if args.command == "relay-connect":
            return relay_connect(args.credential)
        if args.command == "relay-revoke":
            return relay_revoke(args.credential, args.old_entry, args.old_field, args.group, args.no_old_secret,
                                confirm)
        if args.command == "relay-serve":
            return relay_serve(args.credential)
        if args.command == "relay-test":
            return relay_test(args.credential)
        if args.command == "relay-page":
            return _admin_page()
        if args.command == "relay-status":
            return relay_status()
        if args.command == "relay-log":
            return relay_log(args.person, args.credential, args.since)
        if args.command in ("relay-disable", "relay-enable"):
            return relay_switch(args.command == "relay-enable", args.credential, args.person)
        if args.command == "relay-delete":
            return relay_delete(args.credential, confirm)
        if args.command == "relay-account":
            return relay_account(args.credential, args.person, None if args.remove else args.account)
        if args.command == "relay-revoke-grant":
            return relay_revoke_grant(args.credential, args.person, confirm)
        if args.command == "relay-signin":
            return relay_signin(args.credential, args.yes, confirm=confirm, event=event)
        if args.command == "relay-signout":
            return relay_signout(args.credential)
    except (SecretStoreError, OSError, ValueError) as error:
        print(f"Team credential relay: {error}", file=sys.stderr)
        return 1
    return 2

