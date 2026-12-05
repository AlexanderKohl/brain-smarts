"""What the assignment page shows and what each tick changes (design team-credential-relay.md, 8.7).

Who may use a relayed app credential is the team policy's groups that its record in relay.json names.
A person is given a credential through that credential's own group, named after it, made and added to
the record when first needed; a group is given a credential by adding it to the record. Each change is
one signed policy change or one signed relay.json version, checked at the relay before it is pushed,
and the relay serves it from its next pull. Individual logins are not here: their owners share them."""

from __future__ import annotations

from typing import Any, Callable

from secret_store import access
from secret_store.errors import SecretStoreError
from secret_store.policy import NAME, SCHEMA_2

TEMPLATES_INSTEAD = "this team shares through templates and people, not groups: use template"


def state(store: Any, doc: dict, relay_status: dict | None, invited: list[str]) -> dict:
    """The page's data: credentials, groups and people, each list sorted by name without regard to
    case (SMART-RULE-0027). A credential's people are the members of its groups, as the relay grants
    it (brain-relay authority.granted): being an administrator gives no use of a credential."""
    fold = str.lower
    policy = store.policy.doc
    if policy.get("schema") == SCHEMA_2:
        return state_2(store, doc, relay_status, invited)
    groups = policy["groups"]
    admins = set(policy["administrators"])
    states = {c["name"]: c for c in (relay_status or {}).get("credentials", [])}
    def assigned(grant: dict) -> str:
        record = doc.get("credentials", {}).get(grant["credential"]) or {}
        return str((record.get("accounts") or {}).get(grant["person"]) or "").lower()
    # connected: serving, and made for the account the relay document assigns that person now (16.12)
    serving = {(g["credential"], g["person"]) for g in (relay_status or {}).get("grants", [])
               if g["state"] == "serving" and not g["ended"] and not g["uncertain"]
               and assigned(g) and assigned(g) == str(g.get("account") or "").lower()}
    credentials = []
    for name in sorted(doc.get("credentials", {}), key=str.lower):
        record = doc["credentials"][name]
        named = [g for g in record.get("groups", []) if g in groups]
        people = sorted({p for g in named for p in groups[g]}, key=fold)
        row = states.get(name)
        credentials.append({"name": name, "provider": record.get("provider"), "groups": sorted(named, key=fold),
                            "own_group": name if name in groups else None,
                            "state": row["state"] if row else "not held",
                            "ended": bool(row and row["ended"]),
                            "uncertain": bool(row and row["uncertain"] and not row["ended"]),
                            "people": people,
                            "direct": sorted(groups.get(name, []), key=fold),
                            # design 16: each person connects their own account; who has, by login
                            "per_person": bool(record.get("per_person")),
                            "connected": sorted((p for p in people if (name, p) in serving), key=fold)})
    relay_computers = doc.get("computers", {})
    people = []
    for person in sorted(policy["people"], key=fold):
        computers = sorted(policy["people"][person]["computers"], key=fold)
        people.append({"login": person, "administrator": person in admins,
                       "groups": sorted((g for g, members in groups.items() if person in members), key=fold),
                       "computers": [{"name": c, "relay": c in relay_computers.get(person, {})} for c in computers],
                       "joined": True})
    joined = {fold(p) for p in policy["people"]}  # GitHub logins ignore case
    for login in sorted({i for i in invited if fold(i) not in joined}, key=fold):
        people.append({"login": login, "administrator": False, "groups": [], "computers": [], "joined": False})
    return {"credentials": credentials, "groups": sorted(groups, key=fold), "people": people}


def _serving(doc: dict, relay_status: dict | None) -> set:
    def assigned(grant: dict) -> str:
        record = doc.get("credentials", {}).get(grant["credential"]) or {}
        return str((record.get("accounts") or {}).get(grant["person"]) or "").lower()
    return {(g["credential"], g["person"]) for g in (relay_status or {}).get("grants", [])
            if g["state"] == "serving" and not g["ended"] and not g["uncertain"]
            and assigned(g) and assigned(g) == str(g.get("account") or "").lower()}


def state_2(store: Any, doc: dict, relay_status: dict | None, invited: list[str]) -> dict:
    """The page's data under schema 2 (R1, R5): each credential's owner, co-managers, direct people,
    templates and suspended people, and who may call it as the relay decides (access.granted, which
    counts every administrator, F14); templates and people, each list sorted without regard to case."""
    fold = str.lower
    policy = store.policy.doc
    admins = set(policy["administrators"])
    templates = policy["templates"]
    states = {c["name"]: c for c in (relay_status or {}).get("credentials", [])}
    serving = _serving(doc, relay_status)
    credentials = []
    for name in sorted(doc.get("credentials", {}), key=fold):
        record = doc["credentials"][name]
        callers = sorted(access.callers(policy, record), key=fold)
        row = states.get(name)
        credentials.append({"name": name, "cid": record.get("cid"), "provider": record.get("provider"),
                            "owner": record.get("owner"),
                            "co_managers": sorted(record.get("co_managers", []), key=fold),
                            "direct": sorted(record.get("people", []), key=fold),
                            "templates": sorted(record.get("templates", []),
                                                key=lambda t: fold(templates.get(t, {}).get("name", t))),
                            "suspended": sorted(record.get("suspended", []), key=fold),
                            "state": row["state"] if row else "not held",
                            "ended": bool(row and row["ended"]),
                            "uncertain": bool(row and row["uncertain"] and not row["ended"]),
                            "people": callers,
                            "per_person": bool(record.get("per_person")),
                            "connected": sorted((p for p in callers if (name, p) in serving), key=fold)})
    relay_computers = doc.get("computers", {})
    people = []
    for person in sorted(policy["people"], key=fold):
        computers = sorted(policy["people"][person]["computers"], key=fold)
        people.append({"login": person, "administrator": person in admins,
                       "templates": sorted((t for t, v in templates.items() if not v["retired"] and person in v["people"]),
                                           key=lambda t: fold(templates[t]["name"])),
                       "computers": [{"name": c, "relay": c in relay_computers.get(person, {})} for c in computers],
                       "joined": True})
    joined = {fold(p) for p in policy["people"]}
    for login in sorted({i for i in invited if fold(i) not in joined}, key=fold):
        people.append({"login": login, "administrator": False, "templates": [], "computers": [], "joined": False})
    rows = [{"tid": t, "name": v["name"], "people": sorted(v["people"], key=fold), "retired": v["retired"]}
            for t, v in templates.items()]
    return {"credentials": credentials, "templates": sorted(rows, key=lambda r: fold(r["name"])), "people": people}


class Assigner:
    """Applies one tick. change_relay(change, message) signs, checks and pushes the next relay.json;
    team is the team store opened on the administrator's computer."""

    def __init__(self, team: Any, change_relay: Callable[[Callable[[dict], None], str], str],
                 read_relay: Callable[[], dict]) -> None:
        self.team, self.change_relay, self.read_relay = team, change_relay, read_relay

    def _templates(self) -> bool:
        return self.team.policy.doc.get("schema") == SCHEMA_2

    def _groups_only(self) -> None:
        if self._templates():
            raise SecretStoreError(TEMPLATES_INSTEAD)

    def credential_template(self, credential: str, tid: str, on: bool) -> str:
        """Schema 2: put a template on a relayed credential's record (on) or take it off; the record's
        future people are then the template's (R1, the delegation note on the page)."""
        self.team.open()
        if not self._templates():
            raise SecretStoreError("this team still shares through groups; migrate it to templates first")
        template = self.team.policy.doc["templates"].get(tid)
        if template is None or (on and template["retired"]):
            raise SecretStoreError(f"there is no live template {tid}")
        return self.relay_access(credential, "templates", tid, on)

    def relay_access(self, credential: str, field: str, value: str, on: bool) -> str:
        """Schema 2: add value to (on) or take it from one access list of a relayed credential's record,
        decided against the relay.json GitHub holds, under the clone's lock (change_relay)."""
        from . import document
        if field not in ("people", "templates", "co_managers", "suspended"):
            raise SecretStoreError(f"{field} is not an access list of a relay record")
        if field != "templates" and value not in self.team.policy.doc["people"]:
            raise SecretStoreError(f"{value} has not joined yet; invite them first")

        def change(doc: dict) -> None:
            listed = self._fresh(doc, credential)[field]
            if (value in listed) == on:
                raise document.Unchanged
            if on:
                listed.append(value)
            else:
                listed.remove(value)
            listed.sort()
        verb = "Add" if on else "Remove"
        done = self.change_relay(change, f"{verb} {value} {'to' if on else 'from'} {field} of {credential}")
        return "changed" if done else "unchanged"

    def _groups_of(self, login: str) -> list[str]:
        return sorted(g for g, members in self.team.policy.doc["groups"].items() if login in members)

    def credential_group(self, credential: str, group: str, on: bool) -> str:
        """Give a group a credential (on) or take it away (off). Decided against the relay.json GitHub
        holds, under the clone's lock (change_relay), so a change made meanwhile is never overwritten."""
        from . import document
        self.team.open()
        self._groups_only()
        if group not in self.team.policy.doc["groups"]:
            raise SecretStoreError(f"there is no group {group}")

        def change(doc: dict) -> None:
            groups = self._fresh(doc, credential)["groups"]
            if (group in groups) == on:
                raise document.Unchanged
            if not on and len(groups) == 1:
                raise SecretStoreError(f"{group} is the only group of {credential}; a record names at least one")
            if on:
                groups.append(group)
            else:
                groups.remove(group)
            groups.sort()
        done = self.change_relay(change, f"{'Give' if on else 'Take'} {credential} "
                                         f"{'to' if on else 'from'} group {group}")
        return "changed" if done else "unchanged"

    @staticmethod
    def _fresh(doc: dict, credential: str) -> dict:
        record = doc.get("credentials", {}).get(credential)
        if record is None:
            raise SecretStoreError(f"relay.json has no credential {credential}")
        return record

    def _own_group_refusal(self, doc: dict, credential: str, login: str) -> str | None:
        """Why the credential's own group may not be put on its record for login alone, or None: it would
        also give the credential to its other members, or give login what the group already opens (store
        entries kept in it, another credential naming it)."""
        own = credential
        policy = self.team.policy.doc
        others = sorted((p for p in policy["groups"].get(own, []) if p != login), key=str.lower)
        if others:
            return (f"group {own} already has {', '.join(others)}; give the group {credential} on its row, "
                    "or take them out of it first")
        if any(a.get("group") == own for a in policy.get("assignments", {}).values()):
            return f"group {own} holds store entries; give {credential} through a group of its own"
        named = sorted((c for c, r in doc.get("credentials", {}).items() if c != credential and own in r["groups"]),
                       key=str.lower)
        if named:
            return f"group {own} is also on {', '.join(named)}; give {credential} through a group of its own"
        return None

    def person_credential(self, login: str, credential: str, on: bool) -> str:
        """Give a person a credential through its own group (made when first needed), or take that
        away. Access through another group the person is in is unchanged; the page shows it."""
        from secret_store import team as team_ops

        from . import document
        if not NAME.fullmatch(credential):
            raise SecretStoreError("a credential name is letters, digits, '_' and '-'")
        self.team.open()
        if self._templates():
            return self.relay_access(credential, "people", login, on)
        if login not in self.team.policy.doc["people"]:
            raise SecretStoreError(f"{login} has not joined yet; invite them first")
        own = credential
        if not on:  # works after the credential has left relay.json too
            current = self._groups_of(login)
            wanted = [g for g in current if g != own]
            if wanted == current:
                return "unchanged"
            team_ops.set_groups(self.team, login, wanted)
            return "changed"
        # A first check, so a name relay.json does not hold, or a group that may not be used, leaves
        # nothing made; the change below checks again against the document GitHub holds.
        doc = self.read_relay()
        record = self._fresh(doc, credential)
        if own not in record["groups"] and (why := self._own_group_refusal(doc, credential, login)):
            raise SecretStoreError(why)
        if own not in self.team.policy.doc["groups"]:
            team_ops.create_groups(self.team, [own])
        self.team.open()
        current = self._groups_of(login)  # read after the reload, so no group of theirs is dropped
        joined = own not in current
        if joined:  # first the membership: the group has no access until the record names it
            team_ops.set_groups(self.team, login, sorted(set(current) | {own}))

        def change(fresh: dict) -> None:
            if own in self._fresh(fresh, credential)["groups"]:
                raise document.Unchanged
            self.team.open()
            why = self._own_group_refusal(fresh, credential, login)
            if why:
                raise SecretStoreError(why)
            fresh["credentials"][credential]["groups"] = sorted([*fresh["credentials"][credential]["groups"], own])
        try:
            done = self.change_relay(change, f"Give {credential} to {login} (group {own})")
        except document.Unconfirmed:
            raise  # it may have landed: the membership stays, and relay-status tells
        except (SecretStoreError, OSError):
            if joined:  # the record did not change: take the person out of the group again, and only that
                self.team.open()
                team_ops.set_groups(self.team, login, [g for g in self._groups_of(login) if g != own])
            raise
        return "changed" if (joined or done) else "unchanged"

    def person_group(self, login: str, group: str, on: bool) -> str:
        from secret_store import team as team_ops
        self.team.open()
        self._groups_only()
        if login not in self.team.policy.doc["people"]:
            raise SecretStoreError(f"{login} has not joined yet; invite them first")
        if group not in self.team.policy.doc["groups"]:
            raise SecretStoreError(f"there is no group {group}")
        current = self._groups_of(login)
        wanted = sorted(set(current) | {group}) if on else [g for g in current if g != group]
        if wanted == current:
            return "unchanged"
        team_ops.set_groups(self.team, login, wanted)
        return "changed"
