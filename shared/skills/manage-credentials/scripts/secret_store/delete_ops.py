"""The tombstone transaction of the synced secrets store (design synced-secrets-repository.md,
section 7): one administrator commit deleting an entry or one sign-in. A rotating sign-in is deleted
whole: the tombstones of its oauth and grant objects, both index names removed, its refresher mapping
removed and both ids retired, so the policy never holds half a sign-in.

build_delete deletes an entry by name (its static object and every sign-in under it, found by
targets). build_signin_delete deletes exactly one sign-in, by the two object ids the store's own
lookup returned for its entry and field (follow-up plan R11, rule 3); it never scans names, so the
entry's static object and its other sign-ins stay out of the commit.

Stage 3 (design credential-admin-stage-3.md, V and V1; Stage 2 R4): a move's retirement is the same
transaction, keyed by the object id the move recorded, never by a name. build_retire tombstones that
object (under schema 2 its whole credential, under schema 1 the object with its sign-in pair); retire runs
it as an administrator's immediate commit, or writes a team member's delete request, and is safe to call
again: an id that no longer resolves in the verified state is reported as on GitHub."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .errors import SecretStoreError
from .policy import INDEX_PREFIX, SCHEMA_2, Policy, object_hash
from .store_ops import _no_payload, next_policy, person_index_files, seal_object


def _path(oid: str) -> str:
    return f"objects/{oid}.json"


def targets(policy: Policy, index: dict[str, str], name: str) -> set[str]:
    """Object ids deleting name removes: the entry the name maps to (a sign-in's oauth or grant
    name brings its pair), and every sign-in stored under name (index names name#field)."""
    ids: set[str] = set()

    def add(oid: str) -> None:
        grant = oid if oid in policy.doc["refreshers"] else policy.oauth_refresher.get(oid)
        ids.update({oid} if grant is None else {grant, policy.doc["refreshers"][grant]["oauth"]})

    if name in index:
        add(index[name])
    for key, oid in index.items():
        if key.startswith(name + "#") and policy.assignment(oid)[1] in ("oauth", "grant"):
            add(oid)
    if not ids:
        raise SecretStoreError(f"there is no entry {name}")
    return ids


def _tombstone_commit(policy: Policy, entries: dict, index: dict[str, str], ids: set[str], label: str,
                      signer: Any, open_payload: Any = None) -> tuple[dict, str]:
    """(files, message): the empty final revision of every id signed by the administrator, the
    policy change retiring each id with that revision's hash (and dropping a deleted grant's
    refresher), and the index without the deleted names. Under schema 2 every credential deleted is
    deleted whole, its id retired for good, and the person index of everyone who read it changes (L1)."""
    if policy.schema == SCHEMA_2:
        return _tombstone_commit_2(policy, entries, ids, label, signer, open_payload or _no_payload)
    groups = {policy.assignment(oid)[0] for oid in ids}
    if len(groups) != 1:
        raise SecretStoreError(f"{label} spans more than one group; nothing was deleted")
    index_id = INDEX_PREFIX + groups.pop()
    tombstones = {oid: seal_object(policy, oid, "tombstone", {}, signer, entries.get(oid),
                                   epoch=policy.epoch + 1, readers=policy.readers_for(oid)) for oid in sorted(ids)}

    def retire(doc: dict) -> None:
        for oid, tombstone in tombstones.items():
            del doc["assignments"][oid]
            doc["refreshers"].pop(oid, None)
            doc["retired"][oid] = object_hash(tombstone)

    new_doc = next_policy(policy, signer, retire)
    result = Policy(new_doc)
    names = {k: v for k, v in index.items() if v not in ids}
    files: dict = {"policy.json": new_doc}
    files.update({_path(oid): tombstone for oid, tombstone in tombstones.items()})
    files[_path(index_id)] = seal_object(result, index_id, "index", {"entries": names}, signer, entries.get(index_id))
    return files, "policy"


def _tombstone_commit_2(policy: Policy, entries: dict, ids: set[str], label: str, signer: Any,
                        open_payload: Any) -> tuple[dict, str]:
    cids = {policy.credential_of(oid) for oid in ids}
    if any(set(policy.by_cid[cid]) - ids for cid in cids):
        raise SecretStoreError(f"{label} would delete part of a credential; nothing was deleted")
    tombstones = {oid: seal_object(policy, oid, "tombstone", {}, signer, entries.get(oid),
                                   epoch=policy.epoch + 1, readers=policy.readers_for(oid)) for oid in sorted(ids)}

    def retire(doc: dict) -> None:
        for oid, tombstone in tombstones.items():
            del doc["assignments"][oid]
            doc["refreshers"].pop(oid, None)
            doc["retired"][oid] = object_hash(tombstone)
        doc["retired_cids"] = sorted(set(doc["retired_cids"]) | cids)

    new_doc = next_policy(policy, signer, retire)
    result = Policy(new_doc)
    files: dict = {"policy.json": new_doc}
    files.update({_path(oid): tombstone for oid, tombstone in tombstones.items()})
    files.update(person_index_files(policy, result, entries, signer, open_payload))
    return files, "policy"


def build_delete(policy: Policy, entries: dict, index: dict[str, str], name: str,
                 signer: Any, open_payload: Any = None) -> tuple[dict, str]:
    """The deletion of the entry name: its static object and every sign-in under it."""
    return _tombstone_commit(policy, entries, index, targets(policy, index, name), f"entry {name}", signer,
                             open_payload)


def build_signin_delete(policy: Policy, entries: dict, index: dict[str, str], oauth_id: str, grant_id: str,
                        signer: Any, open_payload: Any = None) -> tuple[dict, str]:
    """The deletion of exactly one sign-in, given the oauth and grant ids the store's lookup returned.
    Refused, with nothing built, unless the policy pairs these two ids as one sign-in (the grant's
    refresher names this oauth object) and the index holds both: nothing else is ever deleted."""
    refresher = policy.doc["refreshers"].get(grant_id)
    paired = (isinstance(refresher, dict) and refresher.get("oauth") == oauth_id
              and policy.assignment(oauth_id)[1] == "oauth" and policy.assignment(grant_id)[1] == "grant"
              and {oauth_id, grant_id} <= set(index.values()))
    if not paired:
        raise SecretStoreError("the sign-in's oauth and grant objects are not a pair in the policy; nothing was deleted")
    return _tombstone_commit(policy, entries, index, {oauth_id, grant_id}, "the sign-in", signer, open_payload)


# -- Stage 3: a move's retirement, by the recorded object id ------------------------------------------
@dataclass(frozen=True)
class Retired:
    """The outcome of retire: "on-github" (the id no longer resolves in the verified state, so its
    tombstone is on GitHub) or "requested" (a team member's delete request waits for an administrator),
    with the request id."""
    state: str
    request: str | None = None


class _Gone(Exception):
    """Inside a write, after its sync: the id was retired meanwhile, so nothing is built."""


def live(policy: Policy, oid: str) -> bool:
    """Whether oid still resolves: assigned by the policy and not retired (V1, the move's finish check)."""
    return isinstance(oid, str) and oid in policy.doc["assignments"] and oid not in policy.doc["retired"]


def retire_ids(policy: Policy, oid: str) -> set[str]:
    """The ids retiring oid takes with it: under schema 2 every object of its credential (a credential is
    deleted whole); under schema 1 oid, and its pair when it is a sign-in's oauth or grant object."""
    if not live(policy, oid):
        raise SecretStoreError(f"object {oid} is not live; nothing was retired")
    if policy.schema == SCHEMA_2:
        return set(policy.by_cid[policy.credential_of(oid)])
    grant = oid if oid in policy.doc["refreshers"] else policy.oauth_refresher.get(oid)
    return {oid} if grant is None else {grant, policy.doc["refreshers"][grant]["oauth"]}


def build_retire(policy: Policy, entries: dict, index: dict[str, str], oid: str, signer: Any,
                 open_payload: Any = None) -> tuple[dict, str]:
    """The tombstone commit retiring the credential that holds oid (R4): the same files build_delete
    makes, for the ids retire_ids names. index is the group index of oid under schema 1 (unused under 2)."""
    return _tombstone_commit(policy, entries, index, retire_ids(policy, oid), "the moved credential", signer,
                             open_payload)


def _is_admin(store: Any) -> bool:
    from .keys import key_id
    return store.policy.is_admin_key(key_id(store._identity().ed25519.public_key()))


def retire(store: Any, oid: str, request_id: str | None = None) -> Retired:
    """Retire the credential holding oid in store, safe to call again (V1, crash table). The store is opened
    (synchronised and verified) first; an id that no longer resolves is "on-github". In a team store an
    administrator's retirement is one immediate commit; a member's is a delete request bound to the whole
    target set (Stage 2 R4), made once: while request_id still names an open request, nothing new is
    written. A failed push raises; the caller keeps its operation open and calls again."""
    store.open()
    if not live(store.policy, oid):
        return Retired("on-github")
    if getattr(store, "team", False) and not _is_admin(store):
        from . import request
        if request_id is not None and request._existing(store, request_id):
            return Retired("requested", request_id)
        if store.policy.schema != SCHEMA_2:
            raise SecretStoreError("only an administrator retires a team entry of this team; nothing was retired")
        path = request.make(store, "delete", {}, cid=store.policy.credential_of(oid), home="team")
        return Retired("requested", str(path).rsplit("/", 1)[-1].split(".", 1)[0])

    def build() -> tuple[dict, str]:
        if not live(store.policy, oid):
            raise _Gone()
        if getattr(store, "team", False) and not _is_admin(store):
            raise SecretStoreError("only an administrator may retire a team entry; nothing was retired")
        index = {} if store.policy.schema == SCHEMA_2 else store._index(store.policy.assignment(oid)[0])
        return build_retire(store.policy, store.checkpoint.objects, index, oid, store._identity().ed25519,
                            lambda o: store._open_object(store._tree_object(o, store.checkpoint)))
    try:
        store._write(build)
    except _Gone:
        pass
    if live(store.policy, oid):
        raise SecretStoreError(f"object {oid} is still live after its retirement; retry the retire")
    return Retired("on-github")
