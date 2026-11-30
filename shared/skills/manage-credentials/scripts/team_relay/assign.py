"""What the assignment page shows and what each tick changes (design team-credential-relay.md, 8.7).

Who may use a relayed app credential is the team policy's groups that its record in relay.json names.
A person is given a credential through that credential's own group, named after it, made and added to
the record when first needed; a group is given a credential by adding it to the record. Each change is
one signed policy change or one signed relay.json version, checked at the relay before it is pushed,
and the relay serves it from its next pull. Individual logins are not here: their owners share them."""

from __future__ import annotations

from typing import Any, Callable

from secret_store.errors import SecretStoreError
from secret_store.policy import NAME


def state(store: Any, doc: dict, relay_status: dict | None, invited: list[str]) -> dict:
    """The page's data: credentials, groups and people, sorted by name (SMART-RULE-0027)."""
    policy = store.policy.doc
    groups = policy["groups"]
    admins = set(policy["administrators"])
    states = {c["name"]: c for c in (relay_status or {}).get("credentials", [])}
    credentials = []
    for name in sorted(doc.get("credentials", {}), key=str.lower):
        record = doc["credentials"][name]
        named = [g for g in record.get("groups", []) if g in groups]
        people = sorted({p for g in named for p in groups[g]} | admins, key=str.lower)
        row = states.get(name)
        credentials.append({"name": name, "provider": record.get("provider"), "groups": sorted(named),
                            "own_group": name if name in groups else None,
                            "state": row["state"] if row else "not held",
                            "ended": bool(row and (row["ended"] or row["uncertain"])),
                            "people": people,
                            "direct": sorted(groups.get(name, []), key=str.lower)})
    relay_computers = doc.get("computers", {})
    people = []
    for person in sorted(policy["people"], key=str.lower):
        computers = sorted(policy["people"][person]["computers"])
        people.append({"login": person, "administrator": person in admins,
                       "groups": sorted(g for g, members in groups.items() if person in members),
                       "computers": [{"name": c, "relay": c in relay_computers.get(person, {})} for c in computers],
                       "joined": True})
    for login in sorted(set(invited) - set(policy["people"]), key=str.lower):
        people.append({"login": login, "administrator": False, "groups": [], "computers": [], "joined": False})
    return {"credentials": credentials, "groups": sorted(groups, key=str.lower), "people": people}


class Assigner:
    """Applies one tick. change_relay(change, message) signs, checks and pushes the next relay.json;
    team is the team store opened on the administrator's computer."""

    def __init__(self, team: Any, change_relay: Callable[[Callable[[dict], None], str], str],
                 read_relay: Callable[[], dict]) -> None:
        self.team, self.change_relay, self.read_relay = team, change_relay, read_relay

    def _groups_of(self, login: str) -> list[str]:
        return sorted(g for g, members in self.team.policy.doc["groups"].items() if login in members)

    def _record(self, credential: str) -> dict:
        record = self.read_relay().get("credentials", {}).get(credential)
        if record is None:
            raise SecretStoreError(f"relay.json has no credential {credential}")
        return record

    def credential_group(self, credential: str, group: str, on: bool) -> str:
        """Give a group a credential (on) or take it away (off)."""
        self.team.open()
        if group not in self.team.policy.doc["groups"]:
            raise SecretStoreError(f"there is no group {group}")
        record = self._record(credential)
        if (group in record["groups"]) == on:
            return "unchanged"
        if not on and len(record["groups"]) == 1:
            raise SecretStoreError(f"{group} is the only group of {credential}; a record names at least one")

        def change(doc: dict) -> None:
            groups = doc["credentials"][credential]["groups"]
            if on:
                groups.append(group)
            else:
                groups.remove(group)
            groups.sort()
        self.change_relay(change, f"{'Give' if on else 'Take'} {credential} {'to' if on else 'from'} group {group}")
        return "changed"

    def person_credential(self, login: str, credential: str, on: bool) -> str:
        """Give a person a credential through its own group (made when first needed), or take that
        away. Access through another group the person is in is unchanged; the page shows it."""
        from secret_store import team as team_ops
        if not NAME.fullmatch(credential):
            raise SecretStoreError("a credential name is letters, digits, '_' and '-'")
        self.team.open()
        if login not in self.team.policy.doc["people"]:
            raise SecretStoreError(f"{login} has not joined yet; invite them first")
        own = credential
        if on and own not in self.team.policy.doc["groups"]:
            team_ops.create_groups(self.team, [own])
            self.team.open()
        if on and own not in self._record(credential)["groups"]:
            self.credential_group(credential, own, True)
        current = self._groups_of(login)
        wanted = sorted(set(current) | {own}) if on else [g for g in current if g != own]
        if wanted == current:
            return "unchanged"
        team_ops.set_groups(self.team, login, wanted)
        return "changed"

    def person_group(self, login: str, group: str, on: bool) -> str:
        from secret_store import team as team_ops
        self.team.open()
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
