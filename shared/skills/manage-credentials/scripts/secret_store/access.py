"""Who may read and who may call (design credential-admin-stage-2.md, R1, R5 and M2): the one code the
store, the administrator's page and the relay run, never a re-derivation.

Schema 1 (groups): a credential's people are the members of its groups, every administrator included
(Policy.members); `granted_v1` is relay 0.6.0's Authority.granted, word for word in effect.

Schema 2 (templates): a credential's people are its owner, co-managers, direct people and the people
of its templates, plus every administrator, minus its suspended people. A retired template gives no
one anything. A grant keeps its exception (its refresher computer and the recovery key only), which
policy.Policy.readers_for applies before it asks here.

Pure functions on documents: no keys, no Git, no network. A record is either the parsed JSON of a
relay record (a dict) or the relay's own Record object; both are read by field name."""

from __future__ import annotations

from typing import Any, Iterable

ACCESS_FIELDS = ("owner", "co_managers", "people", "templates", "suspended")
INDEX_PERSON_PREFIX = "p-"  # a person index is index-p-<login> (L1)


def _field(record: Any, name: str, default: Any = None) -> Any:
    if isinstance(record, dict):
        return record.get(name, default)
    return getattr(record, name, default)


def _people_doc(policy: Any) -> dict:
    return policy.doc if hasattr(policy, "doc") else policy


# -- schema 1 ------------------------------------------------------------------------------------
def members_v1(policy_doc: dict, group: str) -> set[str]:
    """Policy.members of schema 1: the group plus every administrator."""
    return set(policy_doc["groups"][group]) | set(policy_doc["administrators"])


def granted_v1(policy: Any, person: str, record: Any) -> bool:
    """relay 0.6.0 Authority.granted: a person may call a record when a group it names exists in the
    policy and the person is a member of it, every administrator being a member of every group."""
    doc = _people_doc(policy)
    groups = doc["groups"]
    return any(g in groups and person in members_v1(doc, g) for g in (_field(record, "groups") or ()))


# -- schema 2 ------------------------------------------------------------------------------------
def template_people(policy_doc: dict, tids: Iterable[str]) -> set[str]:
    """The people of the named templates that exist and are not retired."""
    templates = policy_doc.get("templates", {})
    found: set[str] = set()
    for tid in tids or ():
        template = templates.get(tid)
        if isinstance(template, dict) and not template.get("retired"):
            found |= set(template.get("people", []))
    return found


def sources(policy_doc: dict, access: Any) -> set[str]:
    """Everyone an access record (an assignment or a relay record) names, before administrators and
    suspension: owner, co-managers, direct people and template people."""
    owner = _field(access, "owner")
    named = {owner} if isinstance(owner, str) else set()
    named |= set(_field(access, "co_managers") or ())
    named |= set(_field(access, "people") or ())
    return named | template_people(policy_doc, _field(access, "templates") or ())


def readers_v2(policy_doc: dict, access: Any) -> set[str]:
    """The people who read a non-grant team object or call a relay record under schema 2: every
    source, every administrator, minus the suspended; only people the policy enrols."""
    enrolled = set(policy_doc["people"])
    if _field(access, "private") is True:
        # Stage 3 (P): a private credential's callers are its owner's current computers and no one else,
        # administrators included; its sharing lists are empty, and a suspended owner calls nothing.
        owner = _field(access, "owner")
        return ({owner} - set(_field(access, "suspended") or ())) & enrolled if isinstance(owner, str) else set()
    everyone = sources(policy_doc, access) | set(policy_doc["administrators"])
    return (everyone - set(_field(access, "suspended") or ())) & enrolled


def managers_v2(policy_doc: dict, access: Any) -> set[str]:
    """Owner and co-managers who are not suspended (R5: they change the value of their credential)."""
    owner = _field(access, "owner")
    named = ({owner} if isinstance(owner, str) else set()) | set(_field(access, "co_managers") or ())
    return (named - set(_field(access, "suspended") or ())) & set(policy_doc["people"])


def granted_v2(policy: Any, person: str, record: Any) -> bool:
    """Stage 2 relay authority: the person is a reader of the record's access under the policy."""
    return person in readers_v2(_people_doc(policy), record)


def granted(policy: Any, person: str, record: Any) -> bool:
    """The relay's granted for either schema, chosen by the policy's schema: a schema-2 policy reads
    the record's own access fields, a schema-1 policy its groups."""
    doc = _people_doc(policy)
    return granted_v2(doc, person, record) if doc.get("schema") == 2 else granted_v1(doc, person, record)


# -- per-person accounts --------------------------------------------------------------------------
def account_requirement(record: Any, person: str) -> str | None:
    """The one account a per-person record lets this person connect (relay_account's check), or None
    when the record is not per-person or names no account for the person."""
    if not _field(record, "per_person", False):
        return None
    accounts = _field(record, "accounts") or {}
    value = accounts.get(person) if isinstance(accounts, dict) else None
    return value.lower() if isinstance(value, str) else None


# -- comparison helpers (M2) ----------------------------------------------------------------------
def callers(policy: Any, record: Any) -> set[str]:
    """Every enrolled person granted the record under the policy's schema."""
    doc = _people_doc(policy)
    return {p for p in doc["people"] if granted(doc, p, record)}


def vault_reader_people(policy: Any, oid: str) -> set[str]:
    """The people whose computers read an object (the recovery key aside), from Policy.readers_for."""
    keys = set(policy.readers_for(oid))
    return {person for (person, _c), (enc, _s) in policy.computers.items() if person and enc in keys}


def person_index_id(login: str) -> str:
    return "index-" + INDEX_PERSON_PREFIX + login
