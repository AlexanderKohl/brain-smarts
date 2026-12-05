"""The Stage 2 commands of brain_secrets.py (template, request, suspend, revoke, migrate-templates) and
the relay side they use, split out of brain_secrets.py to keep each file under the size limit.

Moved unchanged from brain_secrets.py. brain_secrets.py imports these names back, so everything that
uses brain_secrets sees the same names.
"""

from __future__ import annotations

import sys
from pathlib import Path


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

    def check(self):
        from team_relay import commands as relay_commands
        return relay_commands._check_with(self.client())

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
    shown = preview.diff(requests.read_request(store, args.id), snap)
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


def _relay_cids(relay: RelaySide) -> dict:
    """cid -> name of every schema-2 relay record, or nothing when the team has no schema-2 relay.json."""
    doc = relay.document()
    if not doc or doc.get("schema") != 2:
        return {}
    return {r["cid"]: n for n, r in doc["credentials"].items() if isinstance(r, dict) and isinstance(r.get("cid"), str)}


def _suspend(store, args, relay: RelaySide) -> int:
    """R1: suspension outranks every source and management, in the team vault and on relay records."""
    from secret_store import SecretStoreError
    from secret_store import team as team_ops
    policy = store.open().policy
    relayed = _relay_cids(relay)
    team_cids = set(policy.by_cid) if hasattr(policy, "by_cid") else set()
    wanted = set(args.cid) if args.cid else None
    unknown = sorted((wanted or set()) - team_cids - set(relayed))
    if unknown:
        raise SecretStoreError("no such credential: " + ", ".join(unknown))
    in_team = None if wanted is None else sorted(wanted & team_cids)
    if in_team is None or in_team:
        team_ops.suspend(store, args.login, in_team, on=not args.clear)
    on_relay = sorted(relayed if wanted is None else wanted & set(relayed))

    def edit(record: dict, policy_doc: dict) -> None:
        if args.login in policy_doc["administrators"]:
            raise SecretStoreError(f"{args.login} is an administrator, and an administrator is never suspended")
        rest = [p for p in record["suspended"] if p != args.login]
        record["suspended"] = rest if args.clear else sorted(rest + [args.login])
    if on_relay:
        _relay_edit(store, relay, on_relay, edit, f"{'Clear the suspension of' if args.clear else 'Suspend'} "
                                                  f"{args.login} on {', '.join(on_relay)}")
    count = (len(in_team) if in_team is not None else len(team_cids)) + len(on_relay)
    print(f"{args.login} is {'no longer suspended' if args.clear else 'suspended'} on {count} credential(s).")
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
