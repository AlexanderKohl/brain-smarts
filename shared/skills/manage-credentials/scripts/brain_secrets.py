#!/usr/bin/env python3
"""Command line of the synced secrets store (design synced-secrets-repository.md, sections 8 and 9).

  brain_secrets.py init | status | list [--group G] | recovery-package [--team]
  brain_secrets.py --version [--verbose]         the skill's version (and commit, branch)
  brain_secrets.py restore [--team] --package FILE --target EMPTY_FOLDER [--fingerprint F]
                                                  recovery words typed in the masked window
  brain_secrets.py replace-signin ENTRY [--field F] [--group G] [--even-if-working]
                                                  refresher: end an uncertain sign-in (an administrator), or
                                                  name the administrator's step, delete --field (exit 3)
  brain_secrets.py put --entry E --secret FIELD [--secret FIELD ...] [--empty-json FIELD ...] [--group G]
  brain_secrets.py get-check --entry E [--group G]
  brain_secrets.py delete --entry E [--field F] [--group G]
                                                  the whole entry, or with --field (an administrator) only
                                                  that sign-in, the entry's other fields kept
  brain_secrets.py enrol-request [--team] --fingerprint F     new computer: write the request
  brain_secrets.py enrol-request [--team] --request ID        new computer: answer the challenge, show words
  brain_secrets.py enrol-approve [--team] --request ID        approver: answer, later compare words and approve
  brain_secrets.py team-init --owner ORG_OR_LOGIN
  brain_secrets.py invite --login L --group G [--group G ...]
                                                  administrator: GitHub invitation and the one line to paste
                                                  (brain-vault join --login L ... --join ID), then wait for L's
                                                  computer, compare words (in the Allow window when L already
                                                  has a computer), enrol and admit a new person
  brain_secrets.py invitation new | list | continue | cancel      administrator: the one-line join
                                                  (brain_secrets_invite.py; not switched on yet)
  brain_secrets.py add-computer                   one of your computers: print the personal fingerprint, then
                                                  wait for your new computer (setup_store.py), compare, enrol
  brain_secrets.py team-admit --login L --group G [--group G ...]
  brain_secrets.py template list | create --name N [--person L ...] | rename --id T --name N | retire --id T
                         | people --id T (--person L [--person L ...] | --nobody)
                                                  administrator: the templates of a schema-2 team (design
                                                  credential-admin-stage-2.md, R1); team-groups is gone
  brain_secrets.py request list | show --id ID | approve --id ID | decline --id ID | accept --id ID | cleanup
  brain_secrets.py request make --action A (--credential NAME | --cid CID) [--home team|relay]
                         [--person L] [--template T] [--to L] [--account ADDRESS] [--add | --remove]
  brain_secrets.py request register --entry NAME --secret FIELD [--secret FIELD ...]
                                                  an owner or co-manager asks, an administrator approves
                                                  (R2 to R4); an administrator's own make applies at once
  brain_secrets.py suspend --login L [--cid C ...] [--clear]    administrator: suspend on credentials (R1)
  brain_secrets.py revoke --login L --cid C       administrator: remove all of L's access to one credential
  brain_secrets.py migrate-templates gate | compare | publish | finish
                                                  administrator: the migration from groups (M1 to M4); no undo
  brain_secrets.py team-remove --login L [--computer C]   refused while L owns a private relay credential
  brain_secrets.py handover start --credential C --entry E [--field F] [--group G]
                         | resume --operation OP [--group G] | recover --operation OP [--group G]
                                                  hand a rotating sign-in over to the relay (design
                                                  credential-admin-stage-3.md, H); relay-move is an alias of start
  brain_secrets.py move start --name N --to personal|team|relay [--from HOME] [--credential C] [--private]
                         [--group G] [--secret FIELD ...] | resume --operation OP
                                                  copy, verify, switch, retire (V); --secret: values typed
                                                  afresh for a move off the relay
  brain_secrets.py handover-release --entry E --to PERSON/COMPUTER [--group G]   old refresher: release
  brain_secrets.py handover-accept --entry E [--group G]                         administrator: move it
  brain_secrets.py supersede --entry E --to PERSON/COMPUTER --confirmation TEXT [--group G]
                                                  administrator, old refresher unreachable
  brain_secrets.py grant-scan [--team]            plain entries holding a grant field (names only)
  brain_secrets.py share --entry E --with LOGIN   share one of your own logins with another member
  brain_secrets.py share-accept [--file PATH] [--as NAME]    list the logins shared with you, or take one
  brain_secrets.py relay-...                      the team credential relay (team_relay/commands.py)
  brain_secrets.py admin-page                     the local credential admin page (relay-page is an alias)
  brain_secrets.py install-update                 the installed copy's start.py install: the offered version,
                                                  confirmed by typing it (the page's Install update job)

Stage 4 (design credential-admin-stage-4.md, decision 9): once this computer has an installed copy, every
command but --version, install-update and the page commands (launch.py guards those after its proof) runs
only from it, through start.py cli; BRAIN_VAULT_FROM_CHECKOUT=1 allows the checkout, with a warning line.

--group selects the team repository. Values are typed only into the masked window and the
enrolment and recovery words are shown only in a local window, never on the command line or in
the output. All output names entries, fields, groups, people and computers only."""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import brain_secrets_invite  # noqa: E402
from brain_secrets_relay import (
    RelaySide, _fmt, _payload, _snapshot, _resolve, _relay_edit, _request_make, _preview_lines,
    _request, _template, _relay_cids, _suspend, _revoke, _migrate, _ask_window, _share, STAGE_3, Stage3Side, stage_3,
)

_GROUPED = ("list", "put", "get-check", "delete", "handover-release", "handover-accept", "supersede",
            "replace-signin")
WORDS_FIELD = "Recovery words"
STAGE_2 = ("migrate-templates", "request", "revoke", "suspend", "template")  # design credential-admin-stage-2.md, P
PAGE_COMMANDS = ("admin-page", "relay-page")  # design credential-admin-page.md 1.8: relay-page is an alias
EVENTS = ("invitation", "signin-disclosure", "rotate-after-removal")  # design 1.1: the three typed events
INSTALL_UPDATE = "install-update"  # Stage 4 (decision 3a): the page's Install update job


def print_event(kind: str, params: dict) -> None:
    """Today's terminal text of a typed event (design 1.1): the default of the event hook, so the
    terminal shows what it showed before the hook existed. Every parameter is a name, never a value."""
    if kind == "invitation":
        print(f"Send {params['login']} this message (a message app is fine; nothing in it is secret):\n")
        words, install = params["command"].removeprefix("brain-vault "), "manage-credentials/scripts/install/first.py"
        print("  Paste one line and leave the window open. On a Mac, in Terminal:")
        print(f"  ~/.portable-ai-brain/vault/brain-vault {words}")
        print("  On Windows, in PowerShell:")
        print(f"  & \"$env:USERPROFILE\\.portable-ai-brain\\vault\\brain-vault.cmd\" {words}")
        print("  If it says there is no such file, the vault is not installed yet. In your brain folder, brought up to date "
              "and pushed to your own GitHub, run this first, then paste the line above again. On a Mac:")
        print(f"  python3.13 shared/skills/{install} --expect {params['expect']}")
        print("  On Windows (it shows two things to type back):")  # pinned there too once a fresh Windows account has tried it
        print(f"  python shared\\skills\\{install.replace('/', chr(92))}")
        print(f"\n{JOIN_VERSION}\n")
    elif kind == "one-line":
        import join_line
        print(join_line.texts()["intro"].replace("{login}", params["login"]) + "\n\n" + join_line.message(params) + "\n")
    elif kind == "rotate-after-removal":
        print("Removed and re-keyed. Change these provider secrets: " + (", ".join(params["secrets"]) or "none") + ".")
    elif kind == "signin-disclosure":
        from team_relay import commands as relay_commands
        relay_commands.print_event(kind, params)
    else:
        raise ValueError(f"unknown event {kind!r}")


def _word_count() -> str:
    """The number of enrolment words, in words (enrol.WORD_COUNT)."""
    from secret_store import enrol
    return {4: "four", 5: "five", 6: "six"}.get(enrol.WORD_COUNT, str(enrol.WORD_COUNT))


def _invitation_parser(sub) -> None:
    found = sub.add_parser("invitation", help="administrator: invite a person who joins with one pasted line")
    steps = found.add_subparsers(dest="step", required=True)
    new = steps.add_parser("new")
    new.add_argument("--login", required=True, help="their GitHub username")
    new.add_argument("--template", action="append", default=[], help="a template's id")
    new.add_argument("--credential", action="append", default=[], help="a single login, by name")
    new.add_argument("--google", help="the one Google address they may connect")
    new.add_argument("--account", action="append", default=[], help="NAME=ADDRESS, for another login of their own")
    steps.add_parser("list")
    steps.add_parser("continue").add_argument("--id", required=True)
    steps.add_parser("cancel").add_argument("--id", required=True)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="brain_secrets.py", description="Synced secrets store.")
    sub = parser.add_subparsers(dest="command", required=True)
    sub.add_parser("init", help="first computer: keys, recovery words, private repository")
    sub.add_parser("status", help="plain-words state of the store")
    sub.add_parser("list", help="entry names").add_argument("--group")
    sub.add_parser("recovery-package", help="write a fresh recovery package").add_argument("--team", action="store_true")
    restore = sub.add_parser("restore", help="recover a store from its recovery package into an empty folder")
    restore.add_argument("--team", action="store_true")
    restore.add_argument("--package", required=True, help="the recovery package file")
    restore.add_argument("--target", required=True, help="an empty or new folder")
    restore.add_argument("--fingerprint", help="the trust root fingerprint, when the words alone cannot pin it")
    replace = sub.add_parser("replace-signin", help="end an uncertain sign-in on its refresher")
    replace.add_argument("entry")
    replace.add_argument("--field")
    replace.add_argument("--group")
    replace.add_argument("--even-if-working", action="store_true", help="replace a sign-in that is not uncertain")
    put = sub.add_parser("put", help="store fields typed into the masked window")
    put.add_argument("--entry", required=True)
    put.add_argument("--secret", action="append", default=[], metavar="FIELD")
    put.add_argument("--empty-json", action="append", default=[], metavar="FIELD")
    put.add_argument("--group")
    check = sub.add_parser("get-check", help="names of the fields an entry holds")
    check.add_argument("--entry", required=True)
    check.add_argument("--group")
    delete = sub.add_parser("delete", help="delete an entry, or one sign-in of it (type its name to confirm)")
    delete.add_argument("--entry", required=True)
    delete.add_argument("--field", help="administrator: delete only this sign-in; the entry's other fields stay")
    delete.add_argument("--group")
    req = sub.add_parser("enrol-request", help="new computer: request enrolment, then answer the challenge")
    req.add_argument("--team", action="store_true")
    step = req.add_mutually_exclusive_group(required=True)
    step.add_argument("--fingerprint", help="the trust root fingerprint, compared on the other screen")
    step.add_argument("--request", help="the request id, once the approver has answered")
    approve = sub.add_parser("enrol-approve", help="approver: answer a request, then compare words and approve")
    approve.add_argument("--team", action="store_true")
    approve.add_argument("--request", required=True)
    sub.add_parser("team-init", help="create the team repository").add_argument("--owner", required=True)
    invite = sub.add_parser("invite", help="administrator: invite a person, then enrol and admit their computer")
    invite.add_argument("--login", required=True, help="their GitHub username")
    invite.add_argument("--template", "--group", dest="group", action="append", required=True)
    sub.add_parser("add-computer", help="one of your computers: enrol your new computer in your personal store")
    admit = sub.add_parser("team-admit", help="admit an enrolled person to their first groups")
    admit.add_argument("--login", required=True)
    admit.add_argument("--group", action="append", required=True)
    _invitation_parser(sub)
    _stage_2_parsers(sub)
    _stage_3_parsers(sub)
    remove = sub.add_parser("team-remove", help="remove a person or one of their computers")
    remove.add_argument("--login", required=True)
    remove.add_argument("--computer")
    release = sub.add_parser("handover-release", help="old refresher: release a sign-in to another computer")
    release.add_argument("--entry", required=True)
    release.add_argument("--to", required=True, metavar="PERSON/COMPUTER")
    release.add_argument("--group")
    take = sub.add_parser("handover-accept", help="administrator: move a released sign-in to its new refresher")
    take.add_argument("--entry", required=True)
    take.add_argument("--group")
    sup = sub.add_parser("supersede", help="administrator: move every sign-in of an unreachable refresher")
    which = sup.add_mutually_exclusive_group(required=True)
    which.add_argument("--entry", help="one sign-in of the lost computer")
    which.add_argument("--all-from", metavar="PERSON/COMPUTER", help="the lost computer")
    sup.add_argument("--to", required=True, metavar="PERSON/COMPUTER")
    sup.add_argument("--confirmation", required=True, help="how the old grant was revoked at the provider")
    sup.add_argument("--group")
    sub.add_parser("grant-scan", help="plain entries holding a grant field").add_argument("--team", action="store_true")
    share = sub.add_parser("share", help="share one of your own logins with another member (re-encrypted to them)")
    share.add_argument("--entry", required=True)
    share.add_argument("--with", dest="to", required=True, metavar="LOGIN")
    accept = sub.add_parser("share-accept", help="list the logins shared with you, or take one into your store")
    accept.add_argument("--file", help="the share's path, as the list names it")
    accept.add_argument("--as", dest="name", help="store it under this entry name")
    unfinished = sub.add_parser("unfinished", help="pending writes kept on this computer (ids, entries, times)")
    unfinished.add_argument("--team", action="store_true")
    act = unfinished.add_mutually_exclusive_group()
    act.add_argument("--apply", metavar="ID", help="write the kept values over the present ones")
    act.add_argument("--discard", metavar="ID", help="remove the kept values for good (type the id to confirm)")
    update = sub.add_parser(INSTALL_UPDATE, help="install the offered version of the skill (typed confirmation)")
    update.add_argument("--commit", metavar="COMMIT", help="install only when the offer is this commit (40 hex)")
    return parser


def install_update(words: list[str], say=print) -> int:
    """Stage 4, decision 3a: the installed start.py install as a job (admin_page/launch.install_update), refused
    at once while install.lock is held; before an install there is nothing to update."""
    rest, commit = words[1:], None
    if rest[:1] == ["--commit"] and len(rest) == 2:
        commit = rest[1]
    elif rest:
        print(f"{INSTALL_UPDATE} takes no arguments but --commit COMMIT.", file=sys.stderr)
        return 2
    if commit is not None and not re.fullmatch(r"[0-9a-f]{40}", commit):
        print("bad-commit", file=sys.stderr)
        return 2
    import portable_vault
    from admin_page import launch
    try:
        paths = portable_vault.installed_layout()
    except portable_vault.CredentialError as error:
        print(f"Install update: {error}", file=sys.stderr)
        return 2
    if paths is None:
        print("This computer has no installed copy yet: run scripts/install/first.py once from the checkout.",
              file=sys.stderr)
        return 2
    return launch.install_update(paths.root, say=say, commit=commit)


def _stage_2_parsers(sub) -> None:
    """The Stage 2 commands (design credential-admin-stage-2.md, P, packet 2E)."""
    template = sub.add_parser("template", help="administrator: create, rename, retire templates or set their people")
    tsub = template.add_subparsers(dest="step", required=True)
    tsub.add_parser("list")
    create = tsub.add_parser("create")
    create.add_argument("--name", required=True)
    create.add_argument("--person", action="append", default=[])
    rename = tsub.add_parser("rename")
    rename.add_argument("--id", required=True)
    rename.add_argument("--name", required=True)
    tsub.add_parser("retire").add_argument("--id", required=True)
    people = tsub.add_parser("people")
    people.add_argument("--id", required=True)
    who = people.add_mutually_exclusive_group(required=True)
    who.add_argument("--person", action="append")
    who.add_argument("--nobody", action="store_true")
    request = sub.add_parser("request", help="an owner or co-manager asks, an administrator approves")
    rsub = request.add_subparsers(dest="step", required=True)
    rsub.add_parser("list")
    rsub.add_parser("cleanup")
    for step in ("show", "approve", "decline", "accept"):
        rsub.add_parser(step).add_argument("--id", required=True)
    make = rsub.add_parser("make")
    make.add_argument("--action", required=True, choices=REQUEST_ACTIONS)
    target = make.add_mutually_exclusive_group(required=True)
    target.add_argument("--credential", help="the credential's name")
    target.add_argument("--cid", help="the credential's id")
    make.add_argument("--home", choices=("relay", "team"))
    for name in ("--person", "--template", "--to", "--account"):
        make.add_argument(name)
    switch = make.add_mutually_exclusive_group()
    switch.add_argument("--add", action="store_true")
    switch.add_argument("--remove", action="store_true")
    register = rsub.add_parser("register", help="a new static credential, owned by you once approved")
    register.add_argument("--entry", required=True)
    register.add_argument("--secret", action="append", required=True, metavar="FIELD")
    suspend = sub.add_parser("suspend", help="administrator: suspend a person on credentials, or clear it")
    suspend.add_argument("--login", required=True)
    suspend.add_argument("--cid", action="append", help="a credential id; every credential when none is named")
    suspend.add_argument("--clear", action="store_true")
    revoke = sub.add_parser("revoke", help="administrator: remove all of a person's access to one credential")
    revoke.add_argument("--login", required=True)
    revoke.add_argument("--cid", required=True)
    sub.add_parser("migrate-templates", help="administrator: the migration from groups to templates"
                   ).add_argument("step", choices=("compare", "finish", "gate", "publish"))


def _stage_3_parsers(sub) -> None:
    """The Stage 3 commands (design credential-admin-stage-3.md, K, packet 3E)."""
    handover = sub.add_parser("handover", help="hand a rotating sign-in over to the relay")
    hsub = handover.add_subparsers(dest="step", required=True)
    start = hsub.add_parser("start")
    start.add_argument("--credential", required=True, help="the relay record it goes to")
    start.add_argument("--entry", required=True)
    start.add_argument("--field", default="oauth_token_json")
    start.add_argument("--group")
    for step in ("recover", "resume"):
        again = hsub.add_parser(step)
        again.add_argument("--operation", required=True)
        again.add_argument("--group")
    move = sub.add_parser("move", help="move a static credential between your vault, the team vault and the relay")
    msub = move.add_subparsers(dest="step", required=True)
    begin = msub.add_parser("start")
    begin.add_argument("--name", required=True)
    begin.add_argument("--to", required=True, choices=("personal", "relay", "team"))
    begin.add_argument("--from", dest="source", choices=("personal", "relay", "team"))
    begin.add_argument("--credential", help="the relay record a move to the relay fills (the name when none)")
    begin.add_argument("--private", action="store_true", help="a private relay credential (decision 3)")
    begin.add_argument("--group")
    begin.add_argument("--secret", action="append", default=[], metavar="FIELD")
    msub.add_parser("resume").add_argument("--operation", required=True)
    msub.add_parser("drop").add_argument("--operation", required=True)


REQUEST_ACTIONS = ("account", "co-manager", "delete", "share", "transfer", "unshare")
TEAM_GROUPS_GONE = ("team-groups is gone: a team shares through templates and people now. Use template "
                    "(create, people, rename, retire) for templates, request make --action share for one "
                    "credential, and team-admit for a new person's first templates.")


def _entries(names: list[str]) -> dict[str, list[str]]:
    """Index names by entry name: a static entry as it is, a sign-in ("<entry>#<field>") under its
    entry with its field; the grant's own name is never shown."""
    from secret_store.oauth_ops import GRANT_SUFFIX
    entries: dict[str, list[str]] = {}
    for name in names:
        if name.endswith(GRANT_SUFFIX):
            continue
        entry, sep, field = name.partition("#")
        entries.setdefault(entry if sep else name, []).extend([field] if sep else [])
    return entries


def _describe(store, entry: str, group) -> list[str]:
    """Field names (never values) of an entry's static record and of each of its sign-ins: the
    shared settings, and the grant's fields on the refresher (elsewhere, where the grant is held)."""
    from secret_store import SecretStoreError, oauth_ops
    lines, fields = [], oauth_ops.signin_fields(store, entry, group)
    if entry in store._index(group) or not fields:
        lines.append(f"{entry} has fields: " + ", ".join(sorted(store.get_record(entry, group))))
    for field in fields:
        signin = oauth_ops.find(store, entry, field, group)
        if signin is None:
            raise SecretStoreError(f"there is no sign-in {entry} {field}")
        shared = ", ".join(sorted(oauth_ops.read_shared(store, signin))) or "none"
        if signin.mine:
            grant = oauth_ops.read_grant(store, signin)
            names = sorted(set(grant.get("token") or {}) | set(grant.get("fields") or {}))
            held = "grant fields: " + (", ".join(names) or "none")
        else:
            held = f"its grant is held on {signin.refresher[0]}/{signin.refresher[1]}"
        lines.append(f"{entry} sign-in {field}: shared fields: {shared}; {held}")
    return lines


def _move_warning(store, entry: str, group) -> str | None:
    """The other-copy warning (design credential-move-fix.md): a move on this computer whose other copy of
    this entry does not serve now; the relay is asked only when that other copy is at the relay."""
    from secret_store import move_warning

    def admin(action: str, params: dict) -> dict:
        from team_relay.client import for_this_computer
        return for_this_computer(admin=True)[0].admin(action, params)
    home = "team" if getattr(store, "team", False) else "personal"
    return move_warning.prompt(move_warning.local_homes(admin), home, entry, group)


def _delete(store, entry: str, field, group, confirm) -> bool:
    """Plan R11, rule 3: with field exactly the sign-in of entry under field (an administrator's step),
    else the whole entry. The entry name is typed again first; False when it does not match. When a move
    on this computer has this entry as a copy and its other copy does not serve, DELETE ANYWAY is typed
    instead."""
    warning = _move_warning(store, entry, group) if field is None else None
    if warning is not None:
        from secret_store.move_warning import CONFIRM
        if (confirm or input)(warning).strip() != CONFIRM:
            print("Nothing was deleted.")
            return False
    elif field is not None:
        prompt = f"Type the entry name {entry} to delete its sign-in {field}; the entry's other fields stay: "
    else:
        from secret_store import oauth_ops
        fields = oauth_ops.signin_fields(store, entry, group)
        prompt = (f"Type the entry name {entry} to delete it with its plain fields and every sign-in under it "
                  f"({', '.join(fields)}): " if fields and entry in store._index(group)
                  else f"Type the entry name {entry} to delete it: ")
    if warning is None and (confirm or input)(prompt).strip() != entry:
        print("The name did not match; nothing was deleted.")
        return False
    if field is None:
        store.delete_entry(entry, group)
        print(f"Deleted {entry}.")
    else:
        store.delete_entry(entry, group, field=field)
        print(f"Deleted the sign-in {field} of {entry}; its other fields stay.")
    return True


def _clear_target(target: Path, created: bool) -> None:
    """Remove what a refused restore wrote: the folder it made, or the contents of the empty one."""
    from secret_store.recovery_package import _remove_tree
    if created:
        _remove_tree(target)
    elif target.is_dir():
        for child in target.iterdir():
            if child.is_dir():
                _remove_tree(child)
            else:
                child.unlink(missing_ok=True)


def _restore(args, ask, errors: tuple) -> int:
    """Recover a person's or the team's store from a package chosen by path into an empty folder;
    the words are typed in the masked window only. Refused with nothing written otherwise."""
    import time

    import child_process
    from secret_store.store import SecretStore
    from secret_store.team import TeamStore
    target, package = Path(args.target), Path(args.package)
    if target.exists() and (not target.is_dir() or any(target.iterdir())):
        print("Secrets store: the restore target must be a new or empty folder; nothing was written.", file=sys.stderr)
        return 1
    if not package.is_file():
        print("Secrets store: there is no recovery package at that path; nothing was written.", file=sys.stderr)
        return 1
    answer = (ask or _ask_window)("Recovery words for " + ("the team store" if args.team else "your store"),
                                  [WORDS_FIELD])
    if answer is None:
        print("Cancelled; nothing was restored.")
        return 1
    words = " ".join(str(answer[0].get(WORDS_FIELD, "")).split())
    created = not target.exists()
    try:
        store = (TeamStore if args.team else SecretStore).restore_from_package(words, package, target,
                                                                                args.fingerprint)
    except (*errors, ValueError, OSError) as error:
        _clear_target(target, created)
        print(f"Secrets store: the restore was refused ({error}); nothing was written.", file=sys.stderr)
        return 1
    finally:
        del words, answer
    days = int((time.time() - package.stat().st_mtime) // 86400)
    log = child_process.run(["git", "log", "-1", "--format=%cs"], cwd=str(store.clone), capture_output=True)
    dated = log.stdout.decode().strip() or "unknown"
    print(f"Restored the {'team' if args.team else 'personal'} store into {store.clone}.")
    print(f"Freshness: the package was made {days} day(s) ago and its latest change is dated {dated}; "
          "anything saved after that is not in it.")
    if days >= 7:
        print("Warning: the package is more than seven days old.")
    print("Next step: enrol a new computer, approved with the recovery key.")
    return 0


def _recovery_package(store) -> int:
    """Write a fresh package; an unwritable folder gives the warning and the upkeep-error file."""
    flag = " --team" if store.team else ""
    opened = store.open()
    try:
        path = opened.refresh_recovery_package(force=True)
    except OSError as error:
        opened.package_error = f"the recovery package could not be written ({type(error).__name__})"
        opened.record_upkeep()
        print(f"Warning: {opened.package_error}. Run brain_secrets.py recovery-package{flag} once the folder is "
              "reachable.", file=sys.stderr)
        return 1
    opened.package_error = None
    opened.record_upkeep()
    print(f"Recovery package written: {path}")
    return 0


def _unfinished(store, apply_id, discard_id, confirm) -> int:
    """Plan section L2: list this computer's pending writes (write id, entry and time, never a value);
    --apply ID writes the kept values over the present ones through the normal path; --discard ID
    removes the record after the write id is typed again."""
    from secret_store.pending import PendingWrites, describe
    pending = PendingWrites(store.config["checkpoint_dir"], store._identity().x25519)
    if apply_id:
        from secret_store.typed_write import apply
        print(f"Stored {apply(store.open(), apply_id)} from pending write {apply_id}.")
        return 0
    if discard_id:
        pending.path(discard_id)  # refuses a malformed id
        if not pending.path(discard_id).exists():
            print(f"There is no pending write {discard_id} on this computer.")
            return 1
        typed = (confirm or input)(f"Type the write id {discard_id} to remove its kept values for good: ")
        if typed.strip() != discard_id:
            print("The id did not match; nothing was removed.")
            return 1
        pending.remove(discard_id)
        print(f"Removed pending write {discard_id}.")
        return 0
    opened = store.open()
    records = {i: r for i, r in pending.all().items() if r is None or r["repository"] == opened.policy.repository}
    if not records:
        print("No pending writes on this computer.")
        return 0
    for write_id, record in records.items():
        print(describe(write_id, record))
    return 0


# Review 1, L4: an older brain-vault answers the line with its own usage text; the admin page says the same words.
JOIN_VERSION = ("Their brain-vault must be at 2.3.0 or later (the tray offers the update); if it prints a usage line, "
                "update it and paste the line again.")


def _expect() -> str:
    """This computer's own version and fingerprint, as first.py --expect takes them: what a colleague may install."""
    import skill_version
    ledger = skill_version.recorded()
    return f"{ledger['version']}:{ledger['fingerprint']}"


def _github_spelling(github, opened, repository: str, member: str) -> str:
    """Review 1, L5: GitHub logins ignore case, and the joining computer signs in with GitHub's own spelling. The
    store's spelling of a person it already names, else the one GitHub lists for the invitation just sent, else the
    login as typed (a collaborator already: invite_member then follows the request's own spelling)."""
    from secret_store import invite
    spelled = invite._spelled(opened.policy.doc["people"], member)
    if spelled != member:
        return spelled
    try:
        return invite._spelled(github.pending(repository), member)
    except github.GitHubError:
        return member


def _invite(store, member: str, groups: list[str], display, github=None, wait=None, allow=None,
            say=print, event=None) -> int:
    """Administrator: check, invite on GitHub, give the message to send (the invitation event, with the join id
    and the colleague's one line) and print that line, then wait for the member's computer, compare the words
    (inside the Allow window for a person who already has a computer), enrol and admit."""
    import secrets as _secrets
    from secret_store import enrol
    from secret_store import invite
    import team_github
    from team_relay import document as relay_document
    from team_relay import join as relay_join
    github = github or team_github
    opened = store.open()
    invite.check_can_invite(opened, groups)
    url = opened._remote_url()
    # Design 8.7: a team whose relay document is checked out here and holds relay.json has a relay; its
    # read-only invitation goes out with the team one, so the member's single setup joins both. A clone
    # that cannot be pulled stops the invite here, before anything is sent.
    relay_clone = relay_document.clone_path()
    relay = None
    if (relay_clone / ".git").is_dir():
        relay_document.pull(relay_clone)
        relay = relay_document.read(relay_clone)
    try:  # the relay's read-only invitation first: if it fails, nothing has been sent
        if relay is not None:
            github.invite(relay_join.relay_repository(github.repository_of(url)), member, permission="pull")
        github.invite(github.repository_of(url), member)
    except github.GitHubError as error:
        print(f"Secrets store: {error}", file=sys.stderr)
        return 1
    member = _github_spelling(github, opened, github.repository_of(url), member)
    print(f"{member} is invited to the team repository on GitHub"
          + (" (and, read only, to its credential relay document)" if relay is not None else "") + ".\n")
    join_id = _secrets.token_hex(8)  # routing for the invitation and the joining computer's resume; not a secret
    fingerprint = enrol.root_of(opened._pinned)
    command = (f"brain-vault join --login {member} --team {url} --team-fingerprint {fingerprint} "
               f"--join {join_id}")
    (event or print_event)("invitation", {"login": member, "fingerprint": opened._pinned, "address": url,
                                          "join": join_id, "command": command, "expect": _expect()})
    print(f"This window waits for their computer; leave it open. Their {_word_count()} words come back to you "
          "by message.")
    waiting = {"wait": wait} if wait is not None else {}
    computer = invite.invite_member(opened, member, groups, display, allow=allow, say=say, join_id=join_id,
                                    **waiting)
    member = invite._spelled(opened.policy.doc["people"], member)  # as enrolled, should GitHub not have listed it
    if relay is not None:  # design 8.7: their setup leaves the computer's relay key; it is added here
        print(f"Waiting for {member}/{computer}'s relay key (their setup sends it by itself).")
        relay_join.admit_waiting(opened, member, computer, say=say, **waiting)
    print(f"Done: {member}/{computer} can read the entries of {', '.join(invite.groups_of(opened, member))}.")
    return 0


def _add_computer(store, display, wait=None, ask=None, say=print, allow=None) -> int:
    """One of the person's computers: own_computer.add_computer (brain-vault add-computer), the one command that
    enrols the new computer in the personal store, the team store and the relay."""
    import own_computer
    return own_computer.add_computer(store, display, wait=wait, ask=ask, say=say, allow=allow)


CONSOLE_COMMANDS = ("enrol-approve", "invite", "add-computer")  # each may ask a question in the console
NEXT_PERSONAL = "Next: nothing; the new computer finishes by itself."
NEXT_TEAM = ("Next: when the team has a relay, run brain_secrets.py relay-admit --waiting LOGIN/COMPUTER here, or "
             "brain-vault add-computer next time, which does both.")


def main(argv=None, store_factory=None, team_factory=None, ask=None, confirm=None, display=None, say=print,
         event=None, relay=None, stage3=None, allow=None) -> int:
    """Run one command. The hooks (design credential-admin-page.md 1.1): ask opens the masked window,
    confirm answers a command's own typed prompt, display shows the words window, allow shows the Allow window
    of an enrolment (card CARD-20261212-090217; None: secret_window.show_allow), say takes the progress
    lines of a waiting command, event takes the three typed events (print_event, today's text, when None);
    relay is the RelaySide of the Stage 2 commands and team-remove (a new one when None); stage3 is the
    Stage3Side of handover and move (a new one when None)."""
    words = sys.argv[1:] if argv is None else list(argv)
    if words and words[0] == "team-groups":  # design credential-admin-stage-2.md, P: removed, naming template
        print(TEAM_GROUPS_GONE, file=sys.stderr)
        return 2
    if words and words[0] in PAGE_COMMANDS:  # before any skill import: the launcher proves them first (1.5)
        if len(words) > 1:
            print(f"{words[0]} takes no arguments.", file=sys.stderr)
            return 2
        from admin_page import launch
        code = launch.main()
        return 0 if code is None else code
    if words and words[0] == INSTALL_UPDATE:
        return install_update(words, say)
    if "--version" not in words and not {"-h", "--help"} & set(words):
        import portable_vault  # decision 9: refused before any store is opened
        try:
            portable_vault.guard_checkout("brain_secrets.py", words)
        except portable_vault.CredentialError as error:
            print(error, file=sys.stderr)
            return 2
    from secret_store import SecretStoreError, enrol, handover
    from secret_store import team as team_ops
    from secret_store.store import EMPTY_JSON, SecretStore
    try:
        from portable_vault import CredentialError
    except ImportError:  # pragma: no cover - the vault ships beside this script
        CredentialError = SecretStoreError
    if "--version" in words:  # SMART-RULE-0026: the build identity, before a subcommand is required
        import skill_version
        print(skill_version.identity("--verbose" in words))
        return 0
    if words and words[0].startswith("relay-"):  # the team credential relay keeps its own commands
        from team_relay import commands as relay_commands
        return relay_commands.main(words, ask=ask, confirm=confirm, say=say, event=event or print_event)
    args = _parser().parse_args(argv)
    if args.command in ("share", "share-accept"):
        return _share(args)
    if args.command in STAGE_3:  # design credential-admin-stage-3.md, K (3E): each opens its own stores
        try:
            return stage_3(args, ask, confirm, stage3 or Stage3Side())
        except (SecretStoreError, CredentialError) as error:
            print(f"Secrets store: {error}", file=sys.stderr)
            return 1
    if args.command in CONSOLE_COMMANDS and confirm is None and display is None:
        import console_check  # a caller with its own confirm and display hooks asks nothing in the console
        if not console_check.console_stdin():  # before any store opens (plan 2)
            print(console_check.NOT_A_CONSOLE, file=sys.stderr)
            return 2
    if args.command == "restore":  # no configured store: the target folder is the whole store
        return _restore(args, ask, (SecretStoreError, CredentialError))
    group = getattr(args, "group", None) if args.command in _GROUPED else None
    use_team = bool(getattr(args, "team", False) or group or args.command.startswith("team-")
                    or args.command in ("invite", "invitation", *STAGE_2))
    store = (team_factory or team_ops.TeamStore)() if use_team else (store_factory or SecretStore)()
    try:
        if args.command == "status":
            print(store.status())
        elif args.command == "init":
            print("The personal secrets store is set up.")
            print("Trust root fingerprint (compare it on screen when another computer joins):")
            print(store.init_personal())
        elif args.command == "list":
            entries = _entries(store.open().list_entries(group))
            print("\n".join(name + (f" (sign-in: {', '.join(fields)})" if fields else "")
                            for name, fields in sorted(entries.items())) if entries else "No entries.")
        elif args.command == "recovery-package":
            return _recovery_package(store)
        elif args.command == "replace-signin":
            from secret_store import replace_ops
            try:
                signin = replace_ops.replace(store, args.entry, args.field, group, args.even_if_working)
            except replace_ops.AdministratorStep as step:  # nothing changed: the administrator's step
                print(step)
                return 3
            print(replace_ops.next_step(signin))
        elif args.command == "put":
            if not args.secret and not args.empty_json:
                print("Name at least one --secret or --empty-json field.", file=sys.stderr)
                return 2
            fields: dict[str, str] = {}
            if args.secret:
                answer = (ask or _ask_window)(f"Store {args.entry}", list(args.secret))
                if answer is None:
                    print("Cancelled; nothing was stored.")
                    return 1
                fields.update(answer[0])
            fields.update({name: EMPTY_JSON for name in args.empty_json})
            from secret_store import provider_profiles
            from secret_store.typed_write import write_typed
            opened = store.open()
            grant = {k: v for k, v in fields.items() if k in provider_profiles.grant_fields()}
            plain = {k: v for k, v in fields.items() if k not in grant}
            kinds = {k: "json" if k in args.empty_json else "text" for k in plain}  # plan N2
            # One commit with its pending-write record (plan L4): static object, grant, index and policy
            # together; grant fields never go into a static object.
            write_typed(opened, args.entry, plain, kinds, grant, group=group)
            print(f"Stored {args.entry}: " + ", ".join(sorted(fields)))
        elif args.command == "get-check":
            print("\n".join(_describe(store.open(), args.entry, group)))
        elif args.command == "delete":
            if not _delete(store.open(), args.entry, args.field, group, confirm):
                return 1
        elif args.command == "enrol-request":
            flag = " --team" if args.team else ""
            if args.fingerprint:
                rid = enrol.request(store, args.fingerprint)
                print(f"Enrolment request {rid} written. On an approving computer run: "
                      f"brain_secrets.py enrol-approve{flag} --request {rid}")
            else:
                enrol.prove(store, args.request, display=display)
                print(f"Challenge answered. Compare the {_word_count()} words in the window with the approver's screen; "
                      f"the approver then runs enrol-approve{flag} --request {args.request} again.")
        elif args.command == "enrol-approve":
            if enrol.approve_step(store, args.request, display=display, say=say, allow=allow) == "answered":
                print(f"Request answered. On the new computer run: brain_secrets.py enrol-request "
                      f"{'--team ' if args.team else ''}--request {args.request}")
            else:
                print("The computer is enrolled.")
                print(NEXT_TEAM if args.team else NEXT_PERSONAL)
        elif args.command == "team-init":
            print("The team secrets store is set up.")
            print("Team trust root fingerprint (compare it on screen when a member joins):")
            print(store.init_team(args.owner))
        elif args.command == "invite":
            return _invite(store, args.login, args.group, display, allow=allow, say=say, event=event)
        elif args.command == "invitation":  # the one-line join, refused until it is switched on
            return brain_secrets_invite.invitation(store, args, relay or RelaySide(), allow=allow, say=say,
                                                   event=event or print_event)
        elif args.command == "add-computer":
            return _add_computer(store, display, ask=confirm or input, say=say, allow=allow)
        elif args.command == "team-admit":
            team_ops.admit(store.open(), args.login, args.group)
            print(f"Admitted {args.login} to " + ", ".join(args.group) + ".")
        elif args.command in STAGE_2:
            relay = relay or RelaySide()
            if args.command == "template":
                return _template(store, args)
            if args.command == "request":
                return _request(store, args, relay, ask, confirm)
            if args.command == "suspend":
                return _suspend(store, args, relay)
            if args.command == "revoke":
                return _revoke(store, args, relay)
            return _migrate(store, args.step, relay, confirm)
        elif args.command == "team-remove":
            # Stage 3 (P): the relay document's private credentials block their owner's removal
            relay_doc = None if args.computer else (relay or RelaySide()).document()
            names = team_ops.remove(store.open(), args.login, args.computer, relay_doc=relay_doc)
            (event or print_event)("rotate-after-removal", {"login": args.login, "secrets": list(names),
                                                             **({"computer": args.computer} if args.computer else {})})
        elif args.command == "handover-release":
            handover.release(store.open(), args.entry, args.to, group)
            print(f"Released {args.entry} to {args.to}; this computer no longer refreshes it. On an administrator's "
                  f"computer run: brain_secrets.py handover-accept --entry {args.entry}" + (f" --group {group}" if group else ""))
        elif args.command == "handover-accept":
            person, computer = handover.accept(store.open(), args.entry, group)
            print(f"{args.entry} now refreshes on {person}/{computer}.")
        elif args.command == "supersede":
            person, computer = handover.supersede(store.open(), args.entry, args.to, args.confirmation, group,
                                                  all_from=args.all_from)
            print(f"Every sign-in of the old computer now refreshes on {person}/{computer}; the old computer may "
                  "no longer refresh.")
        elif args.command == "unfinished":
            return _unfinished(store, args.apply, args.discard, confirm)
        elif args.command == "grant-scan":
            found = store.open().static_grant_exposures()
            print("No plain entry holds a grant field." if not found else
                  "These plain entries hold grant fields every group member could read; move them to the "
                  "sign-in's grant and change them at the provider:\n" + "\n".join(found))
        warning = getattr(store, "package_error", None)
        if warning:  # the operation succeeded; only the recovery package needs attention
            print(f"Warning: {warning}. Run brain_secrets.py recovery-package{' --team' if store.team else ''} once "
                  "the folder is reachable.",
                  file=sys.stderr)
        return 0
    except (SecretStoreError, CredentialError) as error:
        print(f"Secrets store: {error}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
