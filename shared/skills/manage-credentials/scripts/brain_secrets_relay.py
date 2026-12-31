"""The Stage 2 commands of brain_secrets.py (template, request, suspend, revoke, migrate-templates) and
the relay side they use, split out of brain_secrets.py to keep each file under the size limit, and the
Stage 3 commands (design credential-admin-stage-3.md, packet 3E): handover start, resume and recover
(team_relay/handover.py; relay-move is an alias of handover start) and move start and resume
(secret_store/move.py), with the stores and the relay they use (Stage3Side).

The Stage 2 part moved unchanged from brain_secrets.py. brain_secrets.py imports these names back, so
everything that uses brain_secrets sees the same names.
"""

from __future__ import annotations

import sys
from pathlib import Path

# No skill module is imported at load: admin-page and relay-page reach the launcher and its proof before
# any skill code is loaded (test_admin_page_launcher). Every function imports what it needs.


class RelaySide:
    """The relay document and the relay as the Stage 2 commands use them (tests pass their own): the
    clone, pulled; its history; the administrator's client, its status and the relay's check."""

    def __init__(self) -> None:
        self._client = None

    def clone(self) -> Path:
        from team_relay import document
        return document.clone_path()

    def document(self) -> dict | None:
        from team_relay import document
        clone = self.clone()
        if not (clone / ".git").is_dir():
            return None
        document.pull(clone)
        return document.read(clone)

    def history(self) -> list:
        from team_relay import document
        clone = self.clone()
        return document.history(clone) if (clone / ".git").is_dir() else []

    def client(self):
        if self._client is None:
            from team_relay import commands as relay_commands
            self._client = relay_commands._admin_client()
        return self._client

    def status(self) -> dict | None:
        from secret_store import SecretStoreError
        try:
            return self.client().admin("status")
        except (SecretStoreError, OSError):
            return None

    def present(self) -> bool:
        """Whether the team has a relay here: its relay.json clone is checked out."""
        from secret_store import SecretStoreError
        try:
            return (self.clone() / ".git").is_dir()
        except SecretStoreError:
            return False

    def check(self):
        from team_relay import commands as relay_commands
        return relay_commands._check_with(self.client())

    def change(self, store, apply, message: str):
        """One relay.json version through document.change, checked at the relay: its commit, or None
        when the relay document already held the change."""
        from team_relay import document
        return document.change(self.clone(), store.policy, store._identity().ed25519, apply, message, self.check())

    def publish(self, store):
        """publish(apply, message): the next relay.json through document.change, checked at the relay."""
        from secret_store import SecretStoreError
        from team_relay import document
        clone, signer, check = self.clone(), store._identity().ed25519, self.check()

        def publish(apply, message: str) -> None:
            if document.change(clone, store.policy, signer, apply, message, check) is None:
                raise SecretStoreError("the relay document already holds the change")
        return publish


def _fmt(value) -> str:
    if isinstance(value, dict):
        return ", ".join(f"{k}: {v}" for k, v in sorted(value.items())) or "none"
    if isinstance(value, (list, tuple, set)):
        return ", ".join(str(v) for v in value) or "none"
    return "none" if value is None else str(value)


def _payload(args) -> dict:
    """The request payload of R2 from the make arguments; anything else is refused."""
    from secret_store import SecretStoreError
    action = args.action

    def need(ok: bool, text: str) -> None:
        if not ok:
            raise SecretStoreError(f"request make --action {action}: {text}")
    if action in ("share", "unshare"):
        need((args.person is None) != (args.template is None), "name --person or --template")
        return {"person": args.person} if args.person else {"template": args.template}
    if action == "co-manager":
        need(args.person is not None and (args.add or args.remove), "name --person with --add or --remove")
        return {"person": args.person, "add": bool(args.add)}
    if action == "transfer":
        need(args.to is not None, "name --to")
        return {"to": args.to}
    if action == "account":
        need(args.person is not None and (args.account is None) == bool(args.remove),
             "name --person with --account or --remove")
        return {"person": args.person, "remove": True} if args.remove else {"person": args.person,
                                                                             "account": args.account}
    return {}


def _snapshot(store, relay: RelaySide, history: bool = True):
    """The verified state requests are judged against, with every request id the relay history applied."""
    from secret_store import request as requests
    doc = relay.document()
    applied = requests.relay_applied(relay.history()) if history and doc is not None else set()
    return requests.snapshot(store, doc, applied)


def _resolve(snap, credential, cid, home) -> tuple[str, str]:
    """(cid, home) of the credential a make names: by id, or by the name this computer reads (a team
    entry, else a relay record; --home decides when both have it)."""
    from secret_store import SecretStoreError
    team, relayed = snap.names, snap.relay_names()
    if cid is not None:
        in_team, in_relay = cid in team.values(), cid in relayed.values()
    else:
        in_team, in_relay = credential in team, credential in relayed
    if home is None:
        home = "relay" if in_relay and not in_team else "team"
    if not (in_relay if home == "relay" else in_team):
        raise SecretStoreError(f"{'relay.json' if home == 'relay' else 'the team store'} has no credential "
                               f"{cid or credential} you can see")
    return (cid if cid is not None else (relayed if home == "relay" else team)[credential]), home


def _relay_edit(store, relay: RelaySide, cids: list[str], edit, message: str) -> None:
    """An administrator's change of relay records' access fields (R1, R5), each found by its cid, in
    one relay.json version."""
    from secret_store import request as requests

    def apply(doc: dict) -> None:
        for cid in cids:
            name, record = requests.relay_record(doc, cid)
            edit(record, store.policy.doc)
            doc["credentials"][name] = record
    relay.publish(store)(apply, message)


def _request_make(store, args, relay: RelaySide) -> int:
    from secret_store import SecretStoreError
    from secret_store import request as requests
    from secret_store import team as team_ops
    payload = _payload(args)
    snap = _snapshot(store, relay, history=False)
    cid, home = _resolve(snap, args.credential, args.cid, args.home)
    if not requests._is_admin(store):
        path = requests.make(store, args.action, payload, cid=cid, home=home, relay_doc=snap.relay)
        rid = Path(path).name.split(".")[0]
        print(f"Request {rid} written ({path}). An administrator approves it with: "
              f"brain_secrets.py request approve --id {rid}")
        return 0
    # R2: an administrator's own action skips the file and is applied at once, with the same checks.
    if args.action == "delete":
        raise SecretStoreError("an administrator deletes at once: brain_secrets.py delete --entry NAME")
    if home == "relay":
        _relay_edit(store, relay, [cid], lambda record, policy: requests.edit(record, args.action, payload, policy),
                    f"{args.action} of {cid} by an administrator")
    elif args.action in ("share", "unshare"):
        team_ops.share(store, cid, person=payload.get("person"), template=payload.get("template"),
                       on=args.action == "share")
    elif args.action == "co-manager":
        team_ops.co_manager(store, cid, payload["person"], on=payload["add"])
    elif args.action == "transfer":
        team_ops.transfer(store, cid, payload["to"])
    else:
        raise SecretStoreError("account is a relay request: name a relay credential")
    print(f"Applied at once (an administrator's own change): {args.action} of {cid}.")
    return 0


def _local_moves() -> list:
    """This computer's move records, for the preview line of a delete request a move wrote; none when they
    cannot be read."""
    from secret_store import SecretStoreError, move_warning
    try:
        return move_warning.local_homes().ready().operations.all()
    except SecretStoreError:
        return []


def _preview_lines(shown: dict) -> list[str]:
    """The approval preview (R3) as lines: names, logins, ids and addresses only, never a value."""
    lines = [f"Request {shown['id']}: {shown['action']} of {shown['name'] or shown['cid']} ({shown['home']}) "
             f"by {shown['by']}, made {shown['created_at']}, expires {shown['expires_at']}."]
    if shown["stale"]:
        lines.append(f"Stale: {shown['stale']}.")
    if shown["error"]:
        lines.append(f"It no longer applies: {shown['error']}.")
    for row in shown["rows"]:
        lines.append(f"{'*' if row['changed'] else ' '} {row['field']}: {_fmt(row['before'])} -> {_fmt(row['after'])}")
    if shown["lost"]:
        lines.append("Loses access: " + _fmt(shown["lost"]))
    for template in shown["templates"]:
        lines.append(f"Template {template['name']} ({template['id']}): {_fmt(template['people'])}"
                     + (" (retired)" if template.get("retired") else ""))
    if shown["note"]:
        lines.append(shown["note"])
    if shown["register"]:
        r = shown["register"]
        lines.append(f"Registers {r['name']} ({r['kind']}) owned by {r['owner']}, fields: {_fmt(r['fields'])}; "
                     f"readers: {_fmt(r.get('readers'))}")
    if shown["delete"]:
        d = shown["delete"]
        lines.append(f"Retires credential {d['retire']} for good: objects "
                     f"{_fmt([o['id'] for o in d['objects']])}; indexes {_fmt(d['indexes'])}")
        if d.get("move"):
            m = d["move"]
            lines.append(f"This delete request was written by move {m['operation']}; its new copy is "
                         f"{m['home']}/{m['name']}.")
    return lines


def _request(store, args, relay: RelaySide, ask, confirm) -> int:
    from admin_page import preview
    from secret_store import request as requests
    if args.step == "make":
        return _request_make(store, args, relay)
    if args.step == "register":
        answer = (ask or _ask_window)(f"Register {args.entry}", list(args.secret))
        if answer is None:
            print("Cancelled; nothing was requested.")
            return 1
        path = requests.make(store, "register", {"name": args.entry, "kind": "static"}, values=dict(answer[0]),
                             relay_doc=relay.document())
        rid = Path(path).name.split(".")[0]
        print(f"Request {rid} to register {args.entry} written. An administrator approves it with: "
              f"brain_secrets.py request approve --id {rid}")
        return 0
    if args.step == "list":
        found = requests.list(store, _snapshot(store, relay))
        for r in found:  # oldest first: a queue (request.list)
            if r["state"] == "invalid":
                print(f"{r['id']}  invalid")
                continue
            print(f"{r['id']}  {r['state']}  {r['action']} {r['cid']} ({r['home']})  by {r['by']}  "
                  f"expires {r['expires_at']}" + (f"  ({r['reason']})" if r["reason"] else "")
                  + ("" if r["accepted"] is None else "  accepted by the new owner" if r["accepted"]
                     else "  not yet accepted by the new owner"))
        if not found:
            print("No requests.")
        return 0
    if args.step == "cleanup":
        removed = requests.cleanup(store, requests.relay_applied(relay.history()) if relay.document() else ())
        print("Removed the files of " + ", ".join(removed) + "." if removed else "Nothing to remove.")
        return 0
    if args.step == "accept":
        print(f"Accepted the transfer ({requests.accept_transfer(store, args.id)}). An administrator approves it now.")
        return 0
    if args.step == "decline":
        requests.decline(store, args.id)
        print(f"Request {args.id} is removed.")
        return 0
    snap = _snapshot(store, relay)
    shown = preview.diff(requests.read_request(store, args.id), snap, _local_moves())
    print("\n".join(_preview_lines(shown)))
    if args.step == "show":
        return 0
    if shown["stale"] or shown["error"]:
        print("Nothing was approved.")
        return 1
    if (confirm or input)(f"Type {args.id} to approve this change: ").strip() != args.id:
        print("The id did not match; nothing was approved.")
        return 1
    home = shown["home"]
    result = requests.approve(store, args.id, snap, shown["request_hash"],
                              publish=relay.publish(store) if home == "relay" else None)
    print(f"Request {args.id} is applied." if result["state"] == "applied" else
          f"Request {args.id} is applied; its files are removed later (brain_secrets.py request cleanup).")
    return 0


def _template(store, args) -> int:
    from secret_store import team as team_ops
    if args.step == "list":
        templates = store.open().policy.doc.get("templates")
        if templates is None:
            print("This team still shares through groups; migrate it first (migrate-templates gate).")
            return 1
        for tid, t in sorted(templates.items(), key=lambda kv: (kv[1]["name"].casefold(), kv[0])):  # by name
            print(f"{t['name']} ({tid}): {_fmt(t['people'])}" + (" (retired)" if t["retired"] else ""))
        if not templates:
            print("No templates.")
        return 0
    if args.step == "create":
        tid = team_ops.template_create(store, args.name, args.person)
        print(f"Created template {args.name} ({tid}) for {_fmt(sorted(set(args.person)))}.")
    elif args.step == "rename":
        team_ops.template_rename(store, args.id, args.name)
        print(f"Template {args.id} is now named {args.name}.")
    elif args.step == "retire":
        team_ops.template_retire(store, args.id)
        print(f"Template {args.id} is retired for good.")
    else:
        people = [] if args.nobody else sorted(set(args.person))
        team_ops.template_people(store, args.id, people)
        print(f"Template {args.id} now gives its credentials to {_fmt(people)}; objects whose readers change "
              "are re-keyed.")
    return 0


def _cids_of(doc: dict | None) -> dict:
    """cid -> name of every schema-2 relay record of doc, or nothing when doc is not a schema-2 relay.json."""
    if not doc or doc.get("schema") != 2:
        return {}
    return {r["cid"]: n for n, r in doc["credentials"].items() if isinstance(r, dict) and isinstance(r.get("cid"), str)}


def _relay_cids(relay: RelaySide) -> dict:
    """cid -> name of every schema-2 relay record, or nothing when the team has no schema-2 relay.json."""
    return _cids_of(relay.document())


# Person-wide suspension touches things that cannot be written together: the suspension marker (the
# team policy's suspended_people), the relay's person switch, the shared relay records (one relay.json
# version) and the team vault. suspend_person alone owns it and writes them in the order that fails
# closed. On suspend: the marker first (only for the owner of private credentials, whom the switch
# suspends), then the switch off, then the relay records, then the team vault. On clearing: the team
# vault, the relay records, then the switch on if and only if the marker is there and the switch is off,
# and the marker removed last. Nothing is inferred from state: a switch turned off by relay-disable has
# no marker and is never turned on by a clear, and a retry in either direction converges. Each part done
# is a registered code (admin_page/codes.py SUSPENSION); a part that fails stops the rest and raises
# SuspensionIncomplete with the parts done before it. A team with a relay whose relay.json cannot be
# read is refused (RelayNotReachable), never read as a relay with no records.
PART_TEXT = {
    "suspension-marked": "the team policy marks {login} as suspended person-wide",
    "switch-off": "the relay switched {login} off (their private credentials {private})",
    "relay-records-changed": "relay.json changed on {relay}",
    "team-vault-changed": "the team vault changed",
    "switch-on": "the relay switched {login} on again",
    "switch-left-off": ("the relay's switch for {login} is off, but not by a person-wide suspension (no marker), "
                        "so it was left off: brain_secrets.py relay-enable --person {login} switches it on"),
    "suspension-unmarked": "the team policy no longer marks {login} as suspended person-wide",
}


# SuspensionIncomplete and RelayNotReachable live in secret_store/team.py, imported where they are raised,
# so loading this module loads no skill code.


class Suspension:
    def __init__(self, parts: list, line: str) -> None:
        self.parts, self.line = tuple(parts), line


def suspend_person(store, login: str, cids, clear: bool, doc: dict | None, publish, admin, team_ops=None,
                   relay_present: bool | None = None) -> Suspension:
    """R1 suspension of login, or its clearing: cids None is person-wide, else those credentials (no
    marker, no switch). doc is relay.json (None when the team has no relay; relay_present True with doc
    None is refused). publish(apply, message) writes one relay.json version and returns None when the
    relay already held it; admin(action, args) is the relay's administrator call. A private relay record
    (Stage 3, P) shares with nobody: a person-wide change skips it, and naming one in cids is refused."""
    from secret_store import SecretStoreError
    from secret_store import request as requests
    from secret_store.accept_rules import is_private, private_owned
    from secret_store.team import RelayNotReachable, SuspensionIncomplete
    if team_ops is None:
        from secret_store import team as team_ops
    wanted = set(cids) if cids else None
    if wanted is None and relay_present and doc is None:
        raise RelayNotReachable("the team has a relay, but its relay.json cannot be read now; nothing was changed")
    policy = (store.open() or store).policy
    relayed = _cids_of(doc)
    private = {cid for cid, name in relayed.items() if is_private(doc["credentials"][name])}
    team_cids = set(policy.by_cid) if hasattr(policy, "by_cid") else set()
    unknown = sorted((wanted or set()) - team_cids - set(relayed))
    if unknown:
        raise SecretStoreError("no such credential: " + ", ".join(unknown))
    named_private = sorted((wanted or set()) & private)
    if named_private:
        raise SecretStoreError(f"{', '.join(named_private)} is private and shares with nobody, so it has no suspension "
                               "of its own; suspend its owner person-wide (no --cid), which switches the owner off "
                               "at the relay. Nothing was changed")
    if login in policy.doc["administrators"]:
        raise SecretStoreError(f"{login} is an administrator, and an administrator is never suspended")
    person_wide = wanted is None
    owned = private_owned(doc, login) if person_wide else []
    marked = login in (policy.doc.get("suspended_people") or [])
    shared = sorted((set(relayed) if person_wide else wanted & set(relayed)) - private)
    on_relay = [cid for cid in shared
                if (login in (doc["credentials"][relayed[cid]].get("suspended") or [])) == clear]
    in_team = None if person_wide else sorted(wanted & team_cids)
    parts: list = []

    def step(part: str, write) -> None:
        try:
            done = write()
        except Exception as error:  # noqa: BLE001 - every failure stops the rest and names what was done
            raise SuspensionIncomplete(parts, part, error) from error
        if done is not False:
            parts.append(part)

    def relay_records():
        def apply(next_doc: dict) -> None:
            for cid in on_relay:
                name, record = requests.relay_record(next_doc, cid)
                rest = [p for p in record["suspended"] if p != login]
                record["suspended"] = rest if clear else sorted(rest + [login])
                next_doc["credentials"][name] = record
        published = publish(apply, f"{'Clear the suspension of' if clear else 'Suspend'} {login} on "
                                   f"{', '.join(on_relay)}")
        return published is not None  # reported only when a version was published

    def team_vault() -> None:
        team_ops.suspend(store, login, in_team, on=not clear)

    def switch_on():
        switches = (admin("status", {}) or {}).get("switches") or []
        if ["person", login] not in [list(s) for s in switches if isinstance(s, (list, tuple))]:
            return False  # on already: nothing to do
        if not marked:
            parts.append("switch-left-off")  # relay-disable's, not this suspension's: never turned on here
            return False
        admin("enable", {"kind": "person", "name": login})
        return True

    if not clear:
        if owned:
            step("suspension-marked", lambda: team_ops.mark_suspended(store, login, True))
            step("switch-off", lambda: admin("disable", {"kind": "person", "name": login}))
        if on_relay:
            step("relay-records-changed", relay_records)
        if in_team is None or in_team:
            step("team-vault-changed", team_vault)
    else:
        if in_team is None or in_team:
            step("team-vault-changed", team_vault)
        if on_relay:
            step("relay-records-changed", relay_records)
        if person_wide and doc is not None:
            step("switch-on", switch_on)
        if person_wide and marked:
            step("suspension-unmarked", lambda: team_ops.mark_suspended(store, login, False))
    count = (len(in_team) if in_team is not None else len(team_cids)) + len(shared)
    said = [PART_TEXT[p].format(login=login, private=", ".join(owned), relay=", ".join(on_relay)) for p in parts]
    line = (f"{login} is {'no longer suspended' if clear else 'suspended'} on {count} credential(s). Done: "
            + ("; ".join(said) or "nothing needed to change") + ".")
    return Suspension(parts, line)


def _suspend(store, args, relay: RelaySide) -> int:
    """The suspend command: suspend_person with this computer's relay clone and administrator client. A
    relay.json that cannot be read refuses a person-wide change (never read as no records)."""
    from secret_store import SecretStoreError
    from secret_store.team import RelayNotReachable
    present = relay.present() if hasattr(relay, "present") else None
    try:
        doc = relay.document()
    except (SecretStoreError, OSError) as error:
        if args.cid:
            raise
        raise RelayNotReachable(f"the team has a relay, but its relay.json cannot be read now ({error}); nothing "
                             "was changed") from None
    print(suspend_person(store, args.login, args.cid, args.clear, doc,
                         (lambda apply, message: relay.change(store, apply, message)) if hasattr(relay, "change")
                         else (lambda apply, message: relay.publish(store)(apply, message) or "published"),
                         lambda action, params: relay.client().admin(action, params), relay_present=present).line)
    return 0


def _revoke(store, args, relay: RelaySide) -> int:
    """Remove all access of one person to one credential (R1): a team credential, or a relay record."""
    from secret_store import SecretStoreError
    from secret_store import team as team_ops
    policy = store.open().policy
    if args.cid in getattr(policy, "by_cid", {}):
        team_ops.revoke(store, args.login, args.cid)
    elif args.cid in _relay_cids(relay):
        def edit(record: dict, policy_doc: dict) -> None:
            if args.login == record["owner"]:
                raise SecretStoreError(f"{args.login} owns the credential; transfer it first")
            if args.login in policy_doc["administrators"]:
                raise SecretStoreError(f"{args.login} is an administrator, and an administrator reads every credential")
            for name in ("people", "co_managers"):
                record[name] = [p for p in record[name] if p != args.login]
            record["suspended"] = sorted({*record["suspended"], args.login})
        _relay_edit(store, relay, [args.cid], edit, f"Revoke {args.login} on {args.cid}")
    else:
        raise SecretStoreError(f"there is no credential {args.cid}")
    print(f"{args.login} has no access to {args.cid} any more; a template they are on no longer gives it to them.")
    return 0


def _migrate(store, step: str, relay: RelaySide, confirm) -> int:
    """M1 to M4 from the command line: gate, compare, publish (gate and compare again, then policy
    first), finish. There is no undo."""
    from secret_store import migrate_templates as migration
    if step in ("gate", "publish"):
        problems = migration.gate(store, relay.status())
        for problem in problems:
            print("Not yet: " + problem + ".")
        if problems:
            return 1
        if step == "gate":
            print("The gate is open: run migrate-templates compare.")
            return 0
    if step == "finish":
        commit = migration.finish(store, clone=relay.clone(), check=relay.check())
        print("relay.json is of schema 2 already; nothing to finish." if commit is None else
              f"Finished: the migrated relay.json is pushed (commit {commit[:12]}).")
        now = migration.state(store, relay.document(), relay.status())
        print(f"State: {now['state']}." + (f" {now['message']}" if now.get("message") else ""))
        return 0
    doc = relay.document()
    comparison = migration.compare(store, doc)
    for tid, t in sorted(comparison.templates.items(), key=lambda kv: (kv[1]["name"].casefold(), kv[0])):
        print(f"Template {t['name']} ({tid}): {_fmt(t['people'])}")
    for row in comparison:  # by credential, then what, then who (compare_documents)
        print(f"{'LOST ' if row['lost'] else ''}{row['what']} {row['credential']} {row['who']}: "
              f"{_fmt(row['before'])} -> {_fmt(row['after'])}")
    print(f"{len(comparison)} difference(s)." if len(comparison) else "No difference.")
    if step == "compare":
        return 0
    print(migration.NO_UNDO)
    if (confirm or input)("Type migrate to accept every difference above and publish: ").strip() != "migrate":
        print("Nothing was published.")
        return 1
    try:
        result = migration.publish(store, doc, comparison, clone=relay.clone() if doc is not None else None,
                                   check=relay.check() if doc is not None else None)
    except migration.HalfPublished as error:
        print(f"{error} Run: brain_secrets.py migrate-templates finish", file=sys.stderr)
        return 1
    print(f"Published policy epoch {result['policy_epoch']}"
          + (f" and relay.json epoch {result['relay_epoch']}." if result.get("relay_epoch") else "."))
    return 0


def _ask_window(title: str, fields: list[str]):
    from secret_window import ask_secrets
    return ask_secrets(title, fields, False)


# ---------------------------------------------------------------- Stage 3: handover and moves (packet 3E)

STAGE_3 = ("handover", "move")
MOVE_FROM = {"personal": "team", "relay": "personal", "team": "personal"}  # the default source of each destination
WHERE = {"personal": "your personal vault", "relay": "the relay", "team": "the team vault"}


class Stage3Side:
    """The stores and the relay the Stage 3 commands use (tests pass their own): the opened store of a
    sign-in (the team store when a group is named), the relay's administrator client with the verified
    relay document, the handover records of a store, and the homes of a move."""

    def store(self, group: str | None):
        from secret_store.store import SecretStore
        from secret_store.team import TeamStore
        return (TeamStore() if group else SecretStore()).open()

    def relay(self):
        from team_relay.client import for_this_computer
        client, (_store, view, _clone) = for_this_computer(admin=True)
        return client, view

    def has_relay(self) -> bool:
        from secret_store import SecretStoreError
        from team_relay import document
        try:
            return (document.clone_path() / ".git").is_dir()
        except SecretStoreError:
            return False

    def records(self, store):
        from secret_store.handover_record import HandoverRecord
        from secret_store.journal import Journal
        folder, key = store.config["checkpoint_dir"], store._identity().x25519
        return HandoverRecord(folder, key, Journal(folder, key))

    def homes(self):
        """A move's homes: the personal store, the team store where this computer has one, and the relay
        where its document is checked out here (a move to or from the relay is refused without it)."""
        from secret_store import SecretStoreError
        from secret_store.move import Homes
        from secret_store.store import SecretStore
        from secret_store.team import TeamStore
        try:
            team = TeamStore()
        except SecretStoreError:
            team = None
        homes = Homes(personal=SecretStore(), team=team)
        if self.has_relay():
            client, view = self.relay()
            homes.admin, homes.relay_public, homes.records = client.admin, view.relay_public, view.records
        return homes


def _hooks(side: Stage3Side, store, credential: str, group: str | None):
    """The handover's Hooks for the relay record credential: its cid and provider from the verified relay
    document, and step 7's retire as the move module's administrator transaction (3B)."""
    from secret_store import SecretStoreError
    from secret_store import move
    from secret_store.handover_record import relay_key_id
    from team_relay import commands as relay_commands
    from team_relay import handover
    client, view = side.relay()
    record = view.records.get(credential)
    if not isinstance(record, dict):
        raise SecretStoreError(f"relay.json has no record for {credential}; run relay-record first (a request where "
                               "you are not an administrator)")
    cid = relay_commands.record_cid(view, credential)
    if cid is None:
        raise SecretStoreError("a handover needs a schema-2 relay.json, whose record names the credential id")
    operations = move.Operations(store.config["checkpoint_dir"])
    return handover.Hooks(store=store, admin=client.admin, relay_public=view.relay_public,
                          relay_key=relay_key_id(view.relay_public), cid=cid, provider=record.get("provider"),
                          retire=move.handover_retire(store, operations), group=group)


def _said(result, done: tuple = ("finished",)) -> int:
    """Print a handover's or a move's result; 0 only when it reached done (a move's stage, a handover's state)."""
    state = getattr(result, "state", None) or getattr(result, "stage", None)
    print(result.message)
    if result.operation:
        print(f"Operation {result.operation}: {state}.")
    return 0 if state in done else 1


def handover_start(credential: str, entry: str, field: str, group: str | None, confirm, side=None) -> int:
    """H3 from step 0: a provider that keeps its refresh token is refused before anything is asked or
    fenced; the name of the relay credential is typed again, then the handover runs as far as it can."""
    from team_relay import handover, payload
    side = side or Stage3Side()
    hooks = _hooks(side, side.store(group), credential, group)
    payload.check_provider(hooks.provider)
    prompt = f"Type {credential} to hand {entry} over to the relay; this computer stops refreshing it: "
    if (confirm or input)(prompt).strip() != credential:
        print("Nothing was handed over.")
        return 1
    return _said(handover.run(credential, entry, field, hooks))


def _handover_record(side: Stage3Side, store, operation: str) -> dict:
    from secret_store import SecretStoreError
    found = [r for r in side.records(store).all() if r["operation"] == operation]
    if not found:
        raise SecretStoreError(f"there is no handover {operation} on this computer"
                               " (name --group for a team sign-in)")
    return found[0]


def handover_step(args, confirm, side=None) -> int:
    """handover start | resume | recover; resume and recover find the record by its operation id."""
    from team_relay import handover
    side = side or Stage3Side()
    if args.step == "start":
        return handover_start(args.credential, args.entry, args.field, args.group, confirm, side)
    store = side.store(args.group)
    record = _handover_record(side, store, args.operation)
    hooks = _hooks(side, store, record["target"]["name"], args.group)
    if args.step == "resume":
        return _said(handover.resume(record, hooks))
    prompt = (f"Type {args.operation} to end this handover: {record['source']['entry']} stays fenced and you sign in "
              "afresh at the relay: ")
    if (confirm or input)(prompt).strip() != args.operation:
        print("Nothing was changed.")
        return 1
    return _said(handover.recover(record, hooks), done=("recovery",))


def _typed_test(confirm):
    """A move off the relay is verified by a test call through the new home; on the command line the
    person makes that call and types the name once it works."""
    def test(home: str, name: str) -> bool:
        prompt = f"Make a call that uses {name} from {WHERE[home]}; type {name} once it works: "
        return (confirm or input)(prompt).strip() == name
    return test


def move_step(args, ask, confirm, side=None) -> int:
    """move start | resume | drop (design V and V1; credential-move-fix.md): copy, verify, switch and stop;
    the old copy stays until you delete it. resume and drop take the operation id."""
    from secret_store import SecretStoreError
    from secret_store import move
    side = side or Stage3Side()
    homes = side.homes()
    homes.test = _typed_test(confirm)
    if args.step == "resume":
        return _said(move.resume(args.operation, homes))
    if args.step == "drop":
        return _said(move.drop(args.operation, homes), ("dropped",))
    source = args.source or MOVE_FROM[args.to]
    if args.private and args.to != "relay":
        raise SecretStoreError("--private is for a move to the relay")
    if (confirm or input)(f"Type {args.name} to move it from {WHERE[source]} to {WHERE[args.to]}; the old copy stays "
                          "until you delete it: ").strip() != args.name:
        print("Nothing was moved.")
        return 1
    if args.to == "relay":
        return _said(move.to_relay(homes, args.name, args.credential or args.name, args.private, source, args.group))
    values = kinds = None
    if source == "relay":
        if not args.secret:
            raise SecretStoreError("the relay returns no value: name the fields to type afresh with --secret FIELD")
        answer = (ask or _ask_window)(f"{args.name} for {WHERE[args.to]}", list(args.secret))
        if answer is None:
            print("Cancelled; nothing was moved.")
            return 1
        values = dict(answer[0])
        kinds = {name: "text" for name in values}
    start = move.to_team if args.to == "team" else move.to_personal
    return _said(start(homes, args.name, source, args.group, values, kinds))


def stage_3(args, ask, confirm, side=None) -> int:
    if args.command == "handover":
        return handover_step(args, confirm, side)
    return move_step(args, ask, confirm, side)


def _share(args, team_factory=None, personal_factory=None) -> int:
    """Design team-credential-relay.md 8.6: a member's own login, shared without an administrator."""
    from secret_store import SecretStoreError, share
    from secret_store.store import SecretStore
    from secret_store.team import TeamStore
    team, personal = (team_factory or TeamStore)(), (personal_factory or SecretStore)()
    try:
        if args.command == "share":
            from team_relay import document
            relayed = (document.read(document.clone_path()) or {}).get("credentials", {})
            path = share.share(team, personal, args.entry, args.to, relayed)
            print(f"Shared {args.entry} with {args.to} ({path}). It cannot be taken back once read: to end it, "
                  "change its password at the provider.")
        elif args.file:
            print(f"Stored {share.accept(team, personal, args.file, args.name)} in your personal store.")
        else:
            found = share.incoming(team)
            lines = [f"{path}: {doc['entry']} from {doc['from']}" for path, doc in found]
            print("\n".join(lines) if lines else "Nothing has been shared with you.")
        return 0
    except SecretStoreError as error:
        print(f"Secrets store: {error}", file=sys.stderr)
        return 1
