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
  forms.command_line(argv, brain_root, platform=sys.platform) -> str
                                  the exact line to copy: cd <brain root>; python ... in PowerShell on
                                  Windows, python3 and forward slashes in a POSIX shell elsewhere (the page
                                  copies launch.command_line, which names the installed start.py once
                                  this computer has an installed copy)
  forms.ACTIONS                   {action id: Action}: Stage 2's in-process actions (packet 2D)
  forms.action(action_id) -> Action   codes.Refused("unknown-action") for anything else
  Action.check(fields, identity) -> dict
                                  the checked values (str, list[str] or int; an absent optional
                                  field is not in the result); codes.Refused("bad-field" | "not-allowed")

Stage 2 (design credential-admin-stage-2.md, packet 2D): templates, sharing, suspension, requests and
approvals, the migration and the three conditional relay mutations are ACTIONS, not forms. Each is
applied in this process by server.App.act through the store's and the relay's own functions, as the
relay ticks of Stage 1 are (POST /api/assign), because each binds what the page showed: the request
hash of the preview, the accepted comparison, or the relay row's {cid, incarnation, revision}. They
have no command line of today's script; the store's and the relay's own checks stay the last word.
"who" of an action: "administrator", "member" (any enrolled person; the store decides, so a manager's
change becomes a request) or "own" (this computer's person).

Stage 3 (design credential-admin-stage-3.md, packet 3D): move-start, move-resume, move-drop,
handover-start, handover-resume and handover-recover (forms.STAGE3_ACTIONS) are ACTIONS too, applied by
operations.Moves; a move off the relay is a job, its values typed afresh into the masked window.

Stage 4 (design credential-admin-stage-4.md, decision 3a): forms.UPDATE, Install update, is an Action outside
ACTIONS: its "who" is "computer", anyone using the page on this login, store or not, since it installs this
login's own copy; the typed version in start.py install's confirmation window stays the last word.

Who may run a form follows today's enforcement (1.6): "own" (this person's own computers),
"member" (a team member computer), "group-member" (a member of the form's --group, or an
administrator) and "administrator". The page shows a form only where its row allows; the command's
own refusal stays the last word.
"""

from __future__ import annotations

import json
import re
import sys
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
    "label": r"(?=.*[^ ])[^\x00-\x1f\x7f]{1,128}",      # a template's display name (policy._label)
    "hash": r"[0-9a-f]{64}",                             # policy.object_hash
    "home": r"team|relay",
    "grant": NAME + r":[1-9][0-9]{0,17}:[1-9][0-9]{0,17}",  # PERSON:INCARNATION:REVISION of one grant
    "move-kind": r"to-team|to-personal|to-relay",        # secret_store/move.py KINDS
    "source": r"personal|team|relay",                    # a move's source home
    "vault": r"personal|team",                           # the vault a handed-over sign-in lives in
    "version": r"[0-9]+\.[0-9]+\.[0-9]+",                 # a credential skill version (Stage 4 offer)
    "commit": r"[0-9a-f]{40}|[0-9a-f]{64}",              # the offered commit, in full
}
NUMBER_LIMIT = 10 ** 18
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
    hooks: tuple[str, ...] = ()    # the hooks the command calls: ask, confirm, display, allow, event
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
    if f.rule in ("number", "count"):  # a positive whole number (incarnation, revision), or a count from 0
        if type(value) is not int or not (0 if f.rule == "count" else 1) <= value < NUMBER_LIMIT:
            raise Refused("bad-field")
        return value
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
        Form("add-computer", "add-computer", "Enrol your new computer", personal, own,
             hooks=("display", "allow")),
        Form("enrol-approve", "enrol-approve", "Approve your waiting computer", personal, own, (REQUEST,),
             hooks=("display", "allow")),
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
             hooks=("display", "allow", "event")),
        # the one-line join (brain_secrets_invite.py): the People screen shows these once it is switched on
        Form("invitation-new", "invitation", "Invite a person", team, admin,
             (LOGIN, _f("template", "--template", many=True, required=False),
              _f("credential", "--credential", many=True, required=False), _f("google", "--google", "account", required=False)),
             fixed=("new",), hooks=("allow", "event"), one_of=("template", "credential")),
        Form("invitation-continue", "invitation", "Continue an invitation", team, admin, (_f("id", "--id", "id"),),
             fixed=("continue",), hooks=("allow", "event")),
        Form("invitation-cancel", "invitation", "Cancel an invitation", team, admin, (_f("id", "--id", "id"),),
             fixed=("cancel",)),
        Form("enrol-approve-team", "enrol-approve", "Approve a waiting computer", team, admin, (REQUEST,),
             fixed=("--team",), hooks=("display", "allow")),
        Form("team-admit", "team-admit", "Admit a person to their first groups", team, admin,
             (LOGIN, _f("group", "--group", many=True))),
        # team-groups (set, create) is gone in Stage 2 (packet 2E): templates replace groups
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


# ---------------------------------------------------------------- Stage 2 actions (packet 2D)

@dataclass(frozen=True)
class Action:
    """One in-process action of Stage 2. many fields may be empty lists when not required (a
    template's people set to nobody); every other key is refused."""

    id: str
    title: str
    who: str                       # administrator | member | own | computer (UPDATE only)
    fields: tuple[Field, ...] = ()
    one_of: tuple[str, ...] = ()   # exactly one of these must be given

    def check(self, fields: Any, identity: Any) -> dict[str, Any]:
        if fields is None:
            fields = {}
        if not isinstance(fields, dict) or not all(type(k) is str for k in fields):
            raise Refused("bad-field")
        known = {f.name: f for f in self.fields}
        if set(fields) - set(known):
            raise Refused("bad-field")
        values: dict[str, Any] = {}
        for name, value in fields.items():
            f = known[name]
            if f.many and value == [] and not f.required:
                values[name] = []
            elif value is not None and value is not False:
                values[name] = _checked(f, value)
        for f in self.fields:
            if f.required and f.name not in values:
                raise Refused("bad-field")
        if self.one_of and sum(name in values for name in self.one_of) != 1:
            raise Refused("bad-field")
        if self.who == "computer":  # this login's own installed copy (UPDATE): no store identity needed
            return values
        if not isinstance(identity, dict):
            raise Refused("not-allowed")
        admin = identity.get("administrator") is True
        member = identity.get("member") is True or admin
        if not ((self.who == "own" and identity.get("person")) or (self.who == "member" and member)
                or (self.who == "administrator" and admin)):
            raise Refused("not-allowed")
        return values

    def describe(self) -> dict[str, Any]:
        return {"id": self.id, "title": self.title, "who": self.who, "one_of": list(self.one_of),
                "fields": [{"name": f.name, "rule": f.rule, "pattern": RULES.get(f.rule), "required": f.required,
                            "list": f.many} for f in self.fields]}


def _a(name: str, rule: str = "name", required: bool = True, many: bool = False) -> Field:
    return Field(name, None, rule, required, many)


CID, TID, WHO_ = _a("cid"), _a("template"), _a("person")
HOME = _a("home", "home")
RELAY_NAME = _a("credential", required=False)   # the relay record's name, for a relay-home change
CONDITION = (_a("credential"), CID, _a("incarnation", "number"), _a("revision", "number"))


def _actions() -> list[Action]:
    admin, member, own = "administrator", "member", "own"
    share = (HOME, CID, RELAY_NAME, _a("person", required=False), _a("template", required=False))
    return [
        # templates (R1): administrators only
        Action("template-create", "Create a template", admin, (_a("name", "label"), _a("people", many=True, required=False))),
        Action("template-rename", "Rename a template", admin, (TID, _a("name", "label"))),
        Action("template-people", "Set who a template gives its credentials to", admin,
               (TID, _a("people", many=True, required=False))),
        Action("template-retire", "Retire a template for good", admin, (TID,)),
        # sharing in Credential detail (R1, R5): an administrator's change is applied at once, an
        # owner's or co-manager's is written as a request (R2)
        Action("share", "Share", member, share, one_of=("person", "template")),
        Action("unshare", "Remove one source", member, share, one_of=("person", "template")),
        Action("co-manager-add", "Add a co-manager", member, (HOME, CID, RELAY_NAME, WHO_)),
        Action("co-manager-remove", "Remove a co-manager", member, (HOME, CID, RELAY_NAME, WHO_)),
        Action("transfer", "Transfer ownership", member, (HOME, CID, RELAY_NAME, _a("to"))),
        Action("account", "Bind a person's own account", member,
               (CID, _a("credential"), WHO_, _a("account", "account", required=False),
                _a("remove", "flag", required=False)), one_of=("account", "remove")),
        Action("delete-request", "Ask for the credential to be deleted", member, (CID,)),
        # Add step 4 for a member (R4, G6): a static credential only, its values typed into the masked
        # window of a job; an administrator adds through the put forms at once
        Action("register-request", "Ask for a new team entry", member, (_a("name"), _a("fields", many=True))),
        Action("remove-access", "Remove all access of a person", admin, (HOME, CID, RELAY_NAME, WHO_)),
        Action("suspend", "Suspend a person", admin, (HOME, WHO_, _a("cid", required=False), RELAY_NAME)),
        Action("unsuspend", "Clear a suspension", admin, (HOME, WHO_, _a("cid", required=False), RELAY_NAME)),
        # requests and approvals (R2, R3)
        Action("request-approve", "Approve a request", admin, (_a("request", "id"), _a("hash", "hash"))),
        Action("request-decline", "Decline a request", admin, (_a("request", "id"),)),
        Action("request-withdraw", "Withdraw my request", own, (_a("request", "id"),)),
        Action("transfer-accept", "Accept a transfer to me", own, (_a("request", "id"),)),
        Action("request-cleanup", "Remove applied requests", member),
        # the migration (M2 to M4): no undo
        Action("migration-gate", "Check the version gate", admin),
        Action("migration-compare", "Compare access before and after", admin),
        Action("migration-publish", "Publish the migration", admin,
               (_a("policy_hash", "hash"), _a("accepted", "count"))),
        Action("migration-finish", "Finish the migration", admin),
        # the conditional relay mutations (R5, R7): the page sends back what relay-status showed
        Action("relay-serve", "Serve at the relay", member, CONDITION),
        Action("relay-delete", "Delete at the relay", member, CONDITION + (_a("grants", "grant", required=False, many=True),
                                                                            _a("confirmation", "text", required=False))),
        Action("relay-revoke-grant", "Revoke a person's own sign-in", admin, CONDITION + (WHO_,)),
        # Stage 3 (design credential-admin-stage-3.md V, V1, H, P; packet 3D): moves and the sign-in
        # handover, each step through secret_store/move.py or team_relay/handover.py, whose own checks
        # and the relay's stay the last word. A move off the relay types the values afresh in the
        # masked window of a job (server.MOVE); "fields" are their names.
        Action("move-start", "Move a credential to another home", member,
               (_a("kind", "move-kind"), _a("name"), _a("source", "source"), _a("group", required=False),
                _a("credential", required=False), _a("private", "flag", required=False),
                _a("fields", many=True, required=False))),
        Action("move-resume", "Take a move's next step", member, (_a("operation", "id"),)),
        Action("move-drop", "Drop a move that never verified", member, (_a("operation", "id"),)),
        Action("handover-start", "Hand a sign-in over to the relay", admin,
               (_a("credential"), _a("entry"), _a("field"), _a("home", "vault"), _a("group", required=False))),
        Action("handover-resume", "Take a handover's next step", admin, (_a("operation", "id"),)),
        Action("handover-recover", "Recover a handover: restage, then sign in at the relay", admin,
               (_a("operation", "id"),)),
    ]


STAGE3_ACTIONS = ("move-start", "move-resume", "move-drop", "handover-start", "handover-resume", "handover-recover")


ACTIONS: dict[str, Action] = {a.id: a for a in _actions()}

# Stage 4 (decision 3a): the offer the page showed, bound by its version and commit (operations.Update.check).
UPDATE = Action("install-update", "Install update", "computer", (_a("version", "version"), _a("commit", "commit")))


def action(action_id: Any) -> Action:
    found = ACTIONS.get(action_id) if type(action_id) is str else None
    if found is None:
        raise Refused("unknown-action")
    return found

# 1.3: not offered in Stage 1, whatever the relay reports; the page shows the command line only.
NOT_OFFERED: dict[str, dict[str, str]] = {
    "relay-move": {
        "template": "relay-move --credential CREDENTIAL --entry ENTRY",
        "why": "it sends the refresh token before the old refresher's switch-off is saved; a crash between "
               "the two leaves two refreshers",
        "comes_with": "Stage 3",
    },
    "relay-revoke": {
        "template": "relay-revoke --credential CREDENTIAL --old-entry ENTRY",
        "why": "it revokes the source token at the provider before it sends its condition, so a condition "
               "cannot protect it; binding source and target comes with the sign-in handover",
        "comes_with": "Stage 3",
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


_POSIX_PLAIN = re.compile(r"[A-Za-z0-9_./:=@%+-]+")  # a POSIX shell reads none of these specially


def _posix_quote(token: str) -> str:
    """A POSIX shell argument: as it is when plain, else in single quotes, each ' closed, escaped and reopened."""
    return token if _POSIX_PLAIN.fullmatch(token) else "'" + token.replace("'", "'\\''") + "'"


def command_line(argv: list[str], brain_root: str, platform: str | None = None) -> str:
    """The exact line to copy (MEMORY-RULE-0010): cd to the brain root first. On Windows the PowerShell line with
    python and backslashes; on macOS and Linux python3 and forward slashes, as the invitation gives it."""
    if (sys.platform if platform is None else platform) != "win32":
        return ("cd " + _posix_quote(str(brain_root)) + "; python3 " + SCRIPT.replace("\\", "/")
                + "".join(" " + _posix_quote(t) for t in argv))
    return "cd " + _quote(str(brain_root)) + "; python " + SCRIPT + "".join(" " + _quote(t) for t in argv)
