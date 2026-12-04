"""The relay assignment ticks the credential admin page reuses (design credential-admin-page.md 1.2
Groups and 1.8 row 1D; before Stage 1 this module also served the assignment page itself, which
`relay-page` now opens as an alias of `admin-page`).

  page.KINDS                       the three ticks: credential-group, person-credential, person-group
  page.check(action) -> dict       the tick, its names checked with the policy's name rule;
                                   SecretStoreError("unknown action") for anything else
  page.assigner(team, client, clone) -> assign.Assigner
                                   each tick one signed policy change or relay.json version, checked
                                   at the relay before it is pushed, exactly as the relay-* commands
  page.for_this_computer() -> assign.Assigner
                                   the administrator's team store, relay client and clone
  page.act(assigner, action) -> str   "changed" or "unchanged"; a refusal raises

No value of any credential is read, held or shown: a tick names credentials, groups and people. The
admin page runs a tick under inventory.LOCK, so a load never resets the relay clone between a
change's commit and its push."""

from __future__ import annotations

import re
from typing import Any, Callable

from secret_store.errors import SecretStoreError

KINDS = ("credential-group", "person-credential", "person-group")
_NAME = re.compile(r"[A-Za-z0-9_-]{1,128}")
_FIELDS = {"credential-group": ("credential", "group"), "person-credential": ("login", "credential"),
           "person-group": ("login", "group")}


def check(action: Any) -> dict:
    """The tick as the assigner takes it: kind, its two names and on; nothing else is accepted."""
    if not isinstance(action, dict) or action.get("kind") not in KINDS:
        raise SecretStoreError("unknown action")
    names = _FIELDS[action["kind"]]
    if set(action) - {"kind", "on", *names} or type(action.get("on")) is not bool:
        raise SecretStoreError("unknown action")
    for name in names:
        value = action.get(name)
        if type(value) is not str or not _NAME.fullmatch(value):
            raise SecretStoreError("unknown action")
    return {"kind": action["kind"], "on": action["on"], **{name: action[name] for name in names}}


def assigner(team: Any, client: Any, clone: Any) -> Any:
    """The Assigner of today's relay-page: relay.json read from the clone, each change signed with the
    team store key and checked at the relay before it is pushed."""
    from . import assign, document

    def read_relay() -> dict:
        document.pull(clone)
        return document.read(clone) or {}

    def change_relay(change: Callable[[dict], None], message: str) -> str | None:
        """Under the clone's lock, against what GitHub holds; None when nothing needed to change."""
        team.open()
        return document.change(clone, team.policy, team._identity().ed25519, change, message,
                               lambda new: client.admin("check", {"document": new}))

    return assign.Assigner(team, change_relay, read_relay)


def for_this_computer() -> Any:
    """The assigner of this computer: only an administrator of the team store assigns credentials."""
    from .client import for_this_computer as relay_client
    client, (team, _view, clone) = relay_client(admin=True)
    if team._identity().person not in team.policy.doc["administrators"]:
        raise SecretStoreError("only an administrator of the team store assigns credentials")
    return assigner(team, client, clone)


def act(assigner: Any, action: Any) -> str:
    """One checked tick (check); "changed" or "unchanged"."""
    action = check(action)
    on = action["on"]
    if action["kind"] == "credential-group":
        return assigner.credential_group(action["credential"], action["group"], on)
    if action["kind"] == "person-credential":
        return assigner.person_credential(action["login"], action["credential"], on)
    return assigner.person_group(action["login"], action["group"], on)
