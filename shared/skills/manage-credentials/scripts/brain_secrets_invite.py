"""brain_secrets.py invitation: the administrator's side of the one-line join (design credential-one-line-join.md).

  invitation new --login L [--template T ...] [--credential NAME ...] [--google ADDRESS] [--account NAME=ADDRESS ...]
  invitation list
  invitation continue --id ID
  invitation cancel --id ID

new checks everything, writes the line (join_line.py), keeps the invitation (secret_store/invitation.py), sends the GitHub
invitations, shows the message to send, then waits as continue does: for the person's computer, one Allow window, and the two
writes that give everything. Closing it loses nothing; continue goes on. Names, ids and addresses only, never a value."""
from __future__ import annotations

import time
from typing import Any, Callable

GOOGLE = "google-workspace"  # the relay record --google names


def add_parser(sub: Any) -> None:
    command = sub.add_parser("invitation", help="administrator: invite a person who joins with one pasted line")
    steps = command.add_subparsers(dest="step", required=True)
    new = steps.add_parser("new")
    new.add_argument("--login", required=True, help="their GitHub username")
    new.add_argument("--template", action="append", default=[], help="a template's id")
    new.add_argument("--credential", action="append", default=[], help="a single login, by name")
    new.add_argument("--google", help="the one Google address they may connect")
    new.add_argument("--account", action="append", default=[], help="NAME=ADDRESS, for another login of their own")
    steps.add_parser("list")
    for step in ("continue", "cancel"):
        steps.add_parser(step).add_argument("--id", required=True)


def _chosen(store: Any, relay_doc: dict | None, args: Any) -> dict:
    """The form's names as ids: a login the team store holds, else one at the relay; an account by its relay login."""
    from secret_store import SecretStoreError
    from secret_store import request as requests
    team = requests._store_names(store)
    relayed = {name: r["cid"] for name, r in ((relay_doc or {}).get("credentials") or {}).items()}
    chosen: dict[str, Any] = {"templates": args.template, "team": [], "relay": [], "accounts": {}}
    for name in args.credential:
        if name in relayed:
            chosen["relay"].append(relayed[name])
        elif name in team:
            chosen["team"].append(team[name])
        else:
            raise SecretStoreError(f"there is no login {name}")
    accounts = [part.partition("=") for part in args.account] + ([(GOOGLE, "=", args.google)] if args.google else [])
    for name, _is, address in accounts:
        if name not in relayed:
            raise SecretStoreError(f"the relay has no login {name}")
        chosen["accounts"][relayed[name]] = address.strip()
    return chosen


def _line(opened: Any, record: dict) -> dict:
    import join_line
    import setup_store
    from secret_store import SecretStoreError, enrol
    root = setup_store._installed_root()
    if root is None:
        raise SecretStoreError("the one-line join is written by an installed vault only")
    try:
        return join_line.facts(root, opened._remote_url(), enrol.root_of(opened._pinned), record["login"], record["id"])
    except join_line.LineRefused as error:
        raise SecretStoreError(str(error)) from None


def _when(seconds: int) -> str:
    return time.strftime("%d %b %H:%M", time.localtime(seconds))


def invitation(store: Any, args: Any, relay: Any, *, allow: Callable | None = None, say: Callable[[str], None] = print,
               event: Callable[[str, dict], None], github: Any = None, line: Callable = _line, **waiting: Any) -> int:
    import team_github
    from secret_store import SecretStoreError
    from secret_store import invitation as kept
    from team_relay import join as relay_join
    if not kept.offered():
        raise SecretStoreError(kept.OFF)
    github, opened = github or team_github, store.open()
    if args.step == "list":
        for r in kept.kept(opened):
            if r["state"] == "unreadable":
                say(f"{r['id']}  cannot be read")
                continue
            kept.take_back(opened, r, github, say)
            until = f", valid until {_when(r['expires'])}" if r["state"] == kept.WAITING else ""
            say(f"{r['id']}  {r['login']}  {r['state']}{until}")
        return 0
    if args.step == "cancel":
        record = kept.cancel(opened, kept.load(opened, args.id), relay, github, say)
        say(f"The invitation of {record['login']} is {record['state']}.")
        return 0
    if args.step == "new":
        doc = kept._verified(opened, relay)
        record = kept.new(opened, doc, args.login, **_chosen(opened, doc, args))
        try:  # the line is proved before anyone is invited; the relay's read-only invitation goes first, as invite's does
            params = line(opened, record)
            team = github.repository_of(opened._remote_url())
            doors = ([(relay_join.relay_repository(team), "pull")] if doc is not None else []) + [(team, "push")]
            kept.open_doors(opened, record, github, doors)
        except (SecretStoreError, github.GitHubError) as error:
            kept.cancel(opened, record, relay, github, say)
            raise SecretStoreError(str(error)) from None
    else:
        record = kept.load(opened, args.id)
        params = line(opened, record) if record["state"] == kept.WAITING else None
    if params is not None:
        event("one-line", params)
        say("This waits for their computer. You can close it: the invitation is kept, and Continue goes on.")
    record = kept.run(store, record["id"], relay, allow=allow, github=github, say=say, **waiting)
    if record["state"] == kept.FINISHED:
        say(f"Done: {record['login']} has everything you approved.")
        return 0
    say(f"The invitation of {record['login']} is {record['state']}; nothing more is given by it.")
    return 1
