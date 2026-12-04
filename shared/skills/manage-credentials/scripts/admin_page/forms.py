"""The forms of the admin page: one entry per command variant (design credential-admin-page.md 1.1).

A form builds the argv of today's brain_secrets.py command, nothing more: each field is checked
with the rule the command itself applies (a name of the store's policy, a 16-hex request or write id,
PERSON/COMPUTER, an account address), every other key is refused, and a value never starts with
"-" so it cannot be read as an option. No form has a field for a secret value: values are typed only
into the masked window the command opens through its `ask` hook.

  forms.REGISTRY                  {form id: Form}
  Form.argv(fields, identity, spool=None) -> list[str]
                                  fields: {field name: str | bool | list[str]}
                                  identity: {"administrator": bool, "member": bool, "groups": [str]}
                                  (this computer's signing identity, as the inventory reads it);
                                  spool(text) -> path writes a pasted record (relay-record) to a file
                                  the command reads. Raises codes.Refused("bad-field" | "not-allowed"
                                  | "no-spool").
  forms.get(form_id) -> Form      codes.Refused("unknown-form") for anything else
  forms.NOT_OFFERED               the commands Stage 1 does not offer (1.3), with why and the command
  forms.COMMAND_LINE_ONLY         other commands that stay on the command line, with why
  forms.command_line(argv, brain_root) -> str
                                  the exact PowerShell line to copy: cd <brain root>; python ...

Who may run a form follows today's enforcement (1.6): "own" (this person's own computers),
"member" (a team member computer), "group-member" (a member of the form's --group, or an
administrator) and "administrator". The page shows a form only where its row allows; the command's
own refusal stays the last word.
"""

from __future__ import annotations

import json
import re
from dataclasses import dataclass, field
from typing import Any, Callable

from .codes import Refused

SCRIPT = r"shared\skills\manage-credentials\scripts\brain_secrets.py"

# The rules the commands apply. NAME is secret_store.policy.NAME (entries, fields, groups, people,
# computers, relay credentials); request and write ids are enrol._ID and pending.WRITE_ID; an account
# is the address relay_account accepts; a share path is share._PATH.
NAME = r"[A-Za-z0-9_-]{1,128}"
RULES: dict[str, str] = {
    "name": NAME,
    "id": r"[0-9a-f]{16}",
    "target": NAME + "/" + NAME,
    "account": r"[A-Za-z0-9._%+-]{1,128}@[A-Za-z0-9.-]{1,126}\.[A-Za-z]{2,24}",
    "date": r"[0-9]{4}-[0-9]{2}-[0-9]{2}",
    "share-path": r"requests/[0-9a-f]{16}\.share\.json",
    "text": r"[^\x00-\x1f\x7f]{1,300}",
}
RECORD_LIMIT = 64 * 1024
MAX_ITEMS = 50
WHO = ("own", "member", "group-member", "administrator")


@dataclass(frozen=True)
class Field:
    """One field of a form. flag None is a positional argument; rule is a key of RULES, "flag" (a
    switch, True or absent) or "record" (pasted JSON, spooled to a file for --file)."""

    name: str
    flag: str | None
    rule: str
    required: bool = True
    many: bool = False


@dataclass(frozen=True)
class Form:
    id: str
    command: str
    title: str
    home: str                      # personal | team | relay
    who: str                       # one of WHO
    fields: tuple[Field, ...] = ()
    fixed: tuple[str, ...] = ()    # argv tokens after the command, before the fields
    hooks: tuple[str, ...] = ()    # the hooks the command calls: ask, confirm, display, event
    one_of: tuple[str, ...] = ()   # at least one of these fields must be given

    def argv(self, fields: Any, identity: Any, spool: Callable[[str], str] | None = None) -> list[str]:
        if not isinstance(fields, dict) or not all(type(k) is str for k in fields):
            raise Refused("bad-field")
        known = {f.name: f for f in self.fields}
        if set(fields) - set(known):
            raise Refused("bad-field")
        values = {name: _checked(known[name], value) for name, value in fields.items() if not _absent(value)}
        for f in self.fields:
            if f.required and f.name not in values:
                raise Refused("bad-field")
        if self.one_of and not any(name in values for name in self.one_of):
            raise Refused("bad-field")
        self._allowed(values, identity)
        argv = [self.command, *self.fixed]
        for f in self.fields:
            if f.name not in values:
                continue
            value = values[f.name]
            if f.rule == "flag":
                argv.append(f.flag)
            elif f.rule == "record":
                if spool is None:
                    raise Refused("no-spool")
                argv += [f.flag, str(spool(value))]
            elif f.many:
                for item in value:
                    argv += [f.flag, item]
            elif f.flag is None:
                argv.append(value)
            else:
                argv += [f.flag, value]
        return argv

    def _allowed(self, values: dict[str, Any], identity: Any) -> None:
        if not isinstance(identity, dict):
            raise Refused("not-allowed")
        admin = identity.get("administrator") is True
        member = identity.get("member") is True or admin
        groups = identity.get("groups") or []
        if self.who == "own":
            return
        if self.who == "administrator" and admin:
            return
        if self.who == "member" and member:
            return
        if self.who == "group-member" and (admin or (member and values.get("group") in groups)):
            return
        raise Refused("not-allowed")

    def describe(self) -> dict[str, Any]:
        """The form as the page shows it: names, rules and who, never a value."""
        return {"id": self.id, "command": self.command, "title": self.title, "home": self.home, "who": self.who,
                "fixed": list(self.fixed), "hooks": list(self.hooks), "one_of": list(self.one_of),
                "fields": [{"name": f.name, "flag": f.flag, "rule": f.rule, "pattern": RULES.get(f.rule),
                            "required": f.required, "list": f.many} for f in self.fields]}


def _absent(value: Any) -> bool:
    """None, False or an empty list: the field is not given."""
    return value is None or value is False or (isinstance(value, list) and not value)


def _checked(f: Field, value: Any) -> Any:
    if f.rule == "flag":
        if value is not True:
            raise Refused("bad-field")
        return True
    if f.rule == "record":
        if type(value) is not str or len(value.encode("utf-8")) > RECORD_LIMIT:
            raise Refused("bad-field")
        try:
            parsed = json.loads(value)
        except ValueError:
            raise Refused("bad-field") from None
        if not isinstance(parsed, dict):
            raise Refused("bad-field")
        return value
    if f.many:
        if not isinstance(value, list) or not value or len(value) > MAX_ITEMS:
            raise Refused("bad-field")
        return [_one(f.rule, item) for item in value]
    return _one(f.rule, value)


def _one(rule: str, value: Any) -> str:
    if type(value) is not str or value.startswith("-") or value != value.strip() \
            or not re.fullmatch(RULES[rule], value):
        raise Refused("bad-field")
    return value


def _f(name: str, flag: str | None, rule: str = "name", required: bool = True, many: bool = False) -> Field:
    return Field(name, flag, rule, required, many)


ENTRY = _f("entry", "--entry")
GROUP = _f("group", "--group")
GROUP_OPT = _f("group", "--group", required=False)
CREDENTIAL = _f("credential", "--credential")
PERSON = _f("person", "--person")
LOGIN = _f("login", "--login")
REQUEST = _f("request", "--request", "id")
SECRETS = _f("secret", "--secret", many=True, required=False)
EMPTY_JSON = _f("empty_json", "--empty-json", many=True, required=False)
TO = _f("to", "--to", "target")
CONFIRMATION = _f("confirmation", "--confirmation", "text")


def _forms() -> list[Form]:
    personal, team, relay = "personal", "team", "relay"
    own, member, gm, admin = WHO
    return [
        # personal store (1.6 row 1 and 2)
        Form("list", "list", "Entries of your store", personal, own),
        Form("get-check", "get-check", "Fields an entry holds", personal, own, (ENTRY,)),
        Form("put", "put", "Store fields typed in the window", personal, own, (ENTRY, SECRETS, EMPTY_JSON),
             hooks=("ask",), one_of=("secret", "empty_json")),
        Form("delete", "delete", "Delete an entry", personal, own, (ENTRY,), hooks=("confirm",)),
        Form("delete-field", "delete", "Delete one sign-in of an entry", personal, admin,
             (ENTRY, _f("field", "--field")), hooks=("confirm",)),
        Form("unfinished", "unfinished", "Pending writes on this computer", personal, own),
        Form("unfinished-apply", "unfinished", "Apply a pending write", personal, own, (_f("apply", "--apply", "id"),)),
        Form("unfinished-discard", "unfinished", "Discard a pending write", personal, own,
             (_f("discard", "--discard", "id"),), hooks=("confirm",)),
        Form("grant-scan", "grant-scan", "Plain entries holding a grant field", personal, own),
        Form("recovery-package", "recovery-package", "Write a fresh recovery package", personal, own),
        Form("share", "share", "Share one of your logins", personal, own, (ENTRY, _f("with", "--with"))),
        Form("share-accept-list", "share-accept", "Logins shared with you", personal, own),
        Form("share-accept", "share-accept", "Take a shared login", personal, own,
             (_f("file", "--file", "share-path"), _f("as", "--as", required=False))),
        Form("add-computer", "add-computer", "Enrol your new computer", personal, own, hooks=("display",)),
        Form("enrol-approve", "enrol-approve", "Approve your waiting computer", personal, own, (REQUEST,),
             hooks=("display", "confirm")),
        Form("handover-release", "handover-release", "Release a sign-in this computer refreshes", personal, own,
             (ENTRY, TO)),
        Form("replace-signin", "replace-signin", "End an uncertain sign-in", personal, admin,
             (_f("entry", None), _f("field", "--field", required=False),
              _f("even_if_working", "--even-if-working", "flag", required=False))),
        # team store (1.6 rows 3 to 8)
        Form("list-group", "list", "Entries of a group", team, gm, (GROUP,)),
        Form("get-check-group", "get-check", "Fields a team entry holds", team, gm, (ENTRY, GROUP)),
        Form("put-group-update", "put", "Change a team entry", team, gm, (ENTRY, SECRETS, EMPTY_JSON, GROUP),
             hooks=("ask",), one_of=("secret", "empty_json")),
        Form("put-group-new", "put", "Add a team entry", team, admin, (ENTRY, SECRETS, EMPTY_JSON, GROUP),
             hooks=("ask",), one_of=("secret", "empty_json")),
        Form("delete-group", "delete", "Delete a team entry", team, admin, (ENTRY, GROUP), hooks=("confirm",)),
        Form("delete-group-field", "delete", "Delete one sign-in of a team entry", team, admin,
             (ENTRY, _f("field", "--field"), GROUP), hooks=("confirm",)),
        Form("replace-signin-group", "replace-signin", "End an uncertain team sign-in", team, admin,
             (_f("entry", None), _f("field", "--field", required=False), GROUP,
              _f("even_if_working", "--even-if-working", "flag", required=False))),
        Form("handover-release-group", "handover-release", "Release a team sign-in this computer refreshes",
             team, gm, (ENTRY, TO, GROUP)),
        Form("handover-accept", "handover-accept", "Move a released sign-in", team, admin, (ENTRY, GROUP_OPT)),
        Form("supersede", "supersede", "Move a sign-in of an unreachable refresher", team, admin,
             (ENTRY, TO, CONFIRMATION, GROUP_OPT)),
        Form("supersede-all", "supersede", "Move every sign-in of an unreachable refresher", team, admin,
             (_f("all_from", "--all-from", "target"), TO, CONFIRMATION, GROUP_OPT)),
        Form("unfinished-team", "unfinished", "Pending team writes on this computer", team, member, fixed=("--team",)),
        Form("unfinished-team-apply", "unfinished", "Apply a pending team write", team, member,
             (_f("apply", "--apply", "id"),), fixed=("--team",)),
        Form("unfinished-team-discard", "unfinished", "Discard a pending team write", team, member,
             (_f("discard", "--discard", "id"),), fixed=("--team",), hooks=("confirm",)),
        Form("grant-scan-team", "grant-scan", "Team entries holding a grant field", team, member, fixed=("--team",)),
        Form("recovery-package-team", "recovery-package", "Write a fresh team recovery package", team, member,
             fixed=("--team",)),
        Form("invite", "invite", "Invite a person", team, admin, (LOGIN, _f("group", "--group", many=True)),
             hooks=("display", "confirm", "event")),
        Form("enrol-approve-team", "enrol-approve", "Approve a waiting computer", team, admin, (REQUEST,),
             fixed=("--team",), hooks=("display", "confirm")),
        Form("team-admit", "team-admit", "Admit a person to their first groups", team, admin,
             (LOGIN, _f("group", "--group", many=True))),
        Form("team-groups-set", "team-groups", "Set a person's groups", team, admin,
             (LOGIN, _f("group", "--group", many=True, required=False))),
        Form("team-groups-create", "team-groups", "Create groups", team, admin, (_f("create", "--create", many=True),)),
        Form("team-remove", "team-remove", "Remove a person", team, admin, (LOGIN,), hooks=("event",)),
        Form("team-remove-computer", "team-remove", "Remove one computer of a person", team, admin,
             (LOGIN, _f("computer", "--computer")), hooks=("event",)),
        # relay (1.6 rows 9 and 10)
        Form("relay-status", "relay-status", "Relay state", relay, admin),
        Form("relay-log", "relay-log", "Relay log", relay, admin,
             (_f("person", "--person", required=False), _f("credential", "--credential", required=False),
              _f("since", "--since", "date", required=False))),
        Form("relay-record", "relay-record", "Set a credential's relay record", relay, admin,
             (CREDENTIAL, _f("record", "--file", "record"))),
        Form("relay-put", "relay-put", "Fields typed straight to the relay", relay, admin,
             (CREDENTIAL, _f("secret", "--secret", many=True)), hooks=("ask",)),
        Form("relay-connect", "relay-connect", "The relay's own browser sign-in", relay, admin, (CREDENTIAL,)),
        Form("relay-test", "relay-test", "Test a credential waiting in pending-test", relay, admin, (CREDENTIAL,)),
        Form("relay-disable-credential", "relay-disable", "Switch a credential off at the relay", relay, admin,
             (CREDENTIAL,)),
        Form("relay-enable-credential", "relay-enable", "Switch a credential on at the relay", relay, admin,
             (CREDENTIAL,)),
        Form("relay-disable-person", "relay-disable", "Switch a person off at the relay", relay, admin, (PERSON,)),
        Form("relay-enable-person", "relay-enable", "Switch a person on at the relay", relay, admin, (PERSON,)),
        Form("relay-account", "relay-account", "The account a person may connect", relay, admin,
             (CREDENTIAL, PERSON, _f("account", "--account", "account"))),
        Form("relay-account-remove", "relay-account", "Remove the account a person may connect", relay, admin,
             (CREDENTIAL, PERSON, _f("remove", "--remove", "flag"))),
        Form("relay-admit-waiting", "relay-admit", "Add a waiting computer's relay key", relay, admin,
             (_f("waiting", "--waiting", "target"),)),
        Form("relay-signin", "relay-signin", "Connect your own account", relay, member, (CREDENTIAL,),
             hooks=("confirm", "event")),
        Form("relay-signout", "relay-signout", "Disconnect your own account", relay, member, (CREDENTIAL,)),
    ]


REGISTRY: dict[str, Form] = {form.id: form for form in _forms()}

# 1.3: not offered in Stage 1, whatever the relay reports; the page shows the command line only.
NOT_OFFERED: dict[str, dict[str, str]] = {
    "relay-move": {
        "template": "relay-move --credential CREDENTIAL --entry ENTRY",
        "why": "it sends the refresh token before the old refresher's switch-off is saved; a crash between "
               "the two leaves two refreshers",
        "comes_with": "Stage 3",
    },
    "relay-delete": {
        "template": "relay-delete --credential CREDENTIAL",
        "why": "it acts on a name the relay may have replaced since the page showed it",
        "comes_with": "Stage 2",
    },
    "relay-serve": {
        "template": "relay-serve --credential CREDENTIAL",
        "why": "it acts on a name the relay may have replaced since the page showed it",
        "comes_with": "Stage 2",
    },
    "relay-revoke": {
        "template": "relay-revoke --credential CREDENTIAL --old-entry ENTRY",
        "why": "it acts on a name the relay may have replaced since the page showed it",
        "comes_with": "Stage 2",
    },
    "relay-revoke-grant": {
        "template": "relay-revoke-grant --credential CREDENTIAL --person LOGIN",
        "why": "it acts on a name the relay may have replaced since the page showed it",
        "comes_with": "Stage 2",
    },
}

COMMAND_LINE_ONLY: dict[str, dict[str, str]] = {
    "init": {"template": "init", "why": "it sets up the store and shows the recovery words once"},
    "team-init": {"template": "team-init --owner ORG_OR_LOGIN", "why": "it sets up the team store"},
    "restore": {"template": "restore --package FILE --target EMPTY_FOLDER",
                "why": "it recovers a store from its package on a computer without one"},
    "enrol-request": {"template": "enrol-request --fingerprint FINGERPRINT",
                      "why": "it runs on the new computer, which has no page yet"},
    "relay-enrol": {"template": "relay-enrol", "why": "setup_store.py --join does it on the new computer"},
    "relay-init": {"template": "relay-init --url URL --relay-key PUBLIC", "why": "it sets up the relay document"},
    "relay-keygen": {"template": "relay-keygen --recovery-file FILE --railway-project ID "
                                 "--railway-environment ID --railway-service ID",
                     "why": "it makes the relay's key pair once"},
    "relay-record-remove": {"template": "relay-record --credential CREDENTIAL --remove",
                            "why": "it acts on a name the relay may have replaced since the page showed it"},
}

_PLAIN = re.compile(r"[A-Za-z0-9_./:\\-]+")  # PowerShell reads none of these specially


def get(form_id: Any) -> Form:
    form = REGISTRY.get(form_id) if type(form_id) is str else None
    if form is None:
        raise Refused("unknown-form")
    return form


def _quote(token: str) -> str:
    """A PowerShell argument: as it is when plain, else in single quotes with ' doubled."""
    return token if _PLAIN.fullmatch(token) else "'" + token.replace("'", "''") + "'"


def command_line(argv: list[str], brain_root: str) -> str:
    """The exact line to copy into PowerShell (MEMORY-RULE-0010): cd to the brain root first."""
    return "cd " + _quote(str(brain_root)) + "; python " + SCRIPT + "".join(" " + _quote(t) for t in argv)
