"""The team repository of the synced secrets store (design synced-secrets-repository.md, sections
5, 6 and 8): creation with the owner as first administrator and the team recovery key, groups,
admission after a team enrolment, group changes and removal. Every change is one administrator
commit judged by accept.py; messages name people, computers, groups and entries, never values."""

from __future__ import annotations

import os
import secrets
import shutil
import stat
import subprocess
import sys
from pathlib import Path
from typing import Any, Callable

import child_process  # the scripts folder is on sys.path wherever secret_store is importable

from . import accept_rules, keys, recovery
from .errors import SecretStoreError
from .policy import ACCESS_FIELDS, INDEX_PREFIX, NAME, SCHEMA_2, create_trust_root, public_entry
from .store import SecretStore, _default_words_window
from .store_ops import build_policy_change, safe_name

REPOSITORY_NAME = "brain-team-secrets"
_CHECKPOINT = "team-checkpoint.json"
_PIN = "team-trust-root.json"


def _gh(*args: str) -> subprocess.CompletedProcess:
    return child_process.run(["gh", *args], capture_output=True)


def _clone_git(clone: Path, *args: str) -> subprocess.CompletedProcess:
    # --git-dir: a damaged clone fails here instead of git finding a repository above it
    return child_process.run(["git", "--git-dir", str(clone / ".git"), *args], capture_output=True)


def clone_has_history(clone: Path) -> bool:
    """True when the team clone holds a commit or any ref (a fetched remote branch included), or
    git cannot read it: fail closed. A clone left by opening a repository with no commit yet (the
    agent's backend, plan section H) holds neither, so it does not count as a team store."""
    if not (clone / ".git").exists():
        return False
    if not (clone / ".git").is_dir() or _clone_git(clone, "rev-parse", "--verify", "--quiet", "HEAD").returncode == 0:
        return True
    refs = _clone_git(clone, "for-each-ref", "--count=1")
    return refs.returncode != 0 or bool(refs.stdout.strip())


def _writable_then_retry(func: Callable[..., Any], path: str, _error: Any) -> None:
    os.chmod(path, stat.S_IWRITE)  # git marks some files read-only on Windows
    func(path)


def replace_empty_clone(clone: Path, remote_url: str) -> None:
    """An empty clone of another remote is removed so team-init can clone the configured one;
    refused when the folder holds anything but the empty clone."""
    origin = _clone_git(clone, "remote", "get-url", "origin")
    if origin.returncode == 0 and origin.stdout.decode().strip() == remote_url:
        return  # the same repository: team-init reuses the empty clone
    if clone_has_history(clone) or {p.name for p in clone.iterdir()} != {".git"}:
        raise SecretStoreError("the team store is already set up on this computer")
    handler = {"onexc": _writable_then_retry} if sys.version_info >= (3, 12) else {"onerror": _writable_then_retry}
    shutil.rmtree(clone, **handler)


def create_team_repository(owner: str, gh: Callable[..., Any] | None = None) -> str:
    """gh repo create <org-or-login>/brain-team-secrets --private; returns the clone URL."""
    name = f"{safe_name(owner)}/{REPOSITORY_NAME}"
    if (gh or _gh)("repo", "create", name, "--private").returncode != 0:
        raise SecretStoreError(f"gh could not create the private repository {name}")
    return f"https://github.com/{name}.git"


class TeamStore(SecretStore):
    """The team repository: the same verified store, its own clone, pin and checkpoint, and a
    group named on every read and write."""
    team = True

    def __init__(self, use_config_file: bool = True, brain_root: Any = None, **overrides: Any) -> None:
        super().__init__(use_config_file, brain_root, **overrides)
        self.clone = self.config["team_clone"]
        self.checkpoint_path = self.config["checkpoint_dir"] / _CHECKPOINT
        self.pin_path = self.config["checkpoint_dir"] / _PIN
        self.group = None

    def _remote_url(self) -> str:
        url = self.config["team_repo_url"]
        if not url and (self.clone / ".git").is_dir():
            result = child_process.run(["git", "remote", "get-url", "origin"], cwd=str(self.clone), capture_output=True)
            url = result.stdout.decode().strip() if result.returncode == 0 else None
        if not url:
            raise SecretStoreError("no team repository is configured; run team-init or set team_repo_url")
        return url

    def _package_path(self):
        return self.config["recovery_package_dir"] / f"{REPOSITORY_NAME}-{self.config['person']}.package"

    def init_team(self, owner: str, remote_url: str | None = None,
                  words_callback: Callable[[list[str]], bool] | None = None,
                  gh: Callable[..., Any] | None = None) -> str:
        """Create the team repository: this computer's person is the first administrator; the
        team recovery words are shown once in the local window and endorse the trust root. A
        team clone with no commit and no ref, and no team checkpoint, is not a team store: the
        agent leaves one when the configured repository is still empty (plan section H)."""
        self._require_enabled()
        self._require_not_set_up()
        person, computer = self.config["person"], self.config["computer"]
        try:
            ident = self._identity()
        except SecretStoreError:
            x, e = keys.generate_key_pairs()
            keys.store_private_keys(person, computer, x, e)
            ident = self._identity()
        words = recovery.generate_mnemonic()
        if (words_callback or _default_words_window)(words.split()) is not True:
            raise SecretStoreError("the team recovery words were not confirmed as stored; nothing was set up")
        rx, re_ = recovery.derive_recovery_keys(words)
        del words
        remote_url = remote_url or self.config["team_repo_url"] or create_team_repository(owner, gh)
        people = {person: {"computers": {computer: public_entry(ident.x25519.public_key(), ident.ed25519.public_key())},
                           "disabled_refresher": []}}
        root = create_trust_root(people, public_entry(rx.public_key(), re_.public_key()), {}, [person],
                                 ident.ed25519, recovery_signer=re_)
        del rx, re_
        self._require_not_set_up()  # again: the words window may have stayed open a while
        if (self.clone / ".git").exists():
            replace_empty_clone(self.clone, remote_url)
        return self._publish(root, remote_url, "team_repo_url")

    def _require_not_set_up(self) -> None:
        if self.checkpoint_path.exists() or clone_has_history(self.clone):
            raise SecretStoreError("the team store is already set up on this computer")


# -- administrator transactions -------------------------------------------------------------------
def _ready(store: SecretStore) -> SecretStore:
    if store.policy is None:
        store.open()
    return store


def _require_admin(store: SecretStore) -> None:
    if not store.policy.is_admin_key(keys.key_id(store._identity().ed25519.public_key())):
        raise SecretStoreError("only an administrator may change the policy")


def _transact(store: SecretStore, change: Callable[[dict], None]) -> None:
    """One commit: the policy change and a new revision of every object whose readers change."""
    _ready(store)

    def build() -> tuple[dict, str]:
        _require_admin(store)
        files = build_policy_change(store.policy, store.checkpoint.objects, change, store._identity().ed25519,
                                    lambda oid: store._open_object(store._tree_object(oid, store.checkpoint)))
        return files, "policy"
    store._write(build)


TEMPLATES_INSTEAD = "this team shares through templates and people, not groups: use template"


def _no_groups(doc: dict) -> None:
    if doc.get("schema") == SCHEMA_2:
        raise SecretStoreError(TEMPLATES_INSTEAD)


def _check_groups(doc: dict, groups: list[str]) -> None:
    if doc.get("schema") == SCHEMA_2:  # under templates a person's first "groups" are template ids
        unknown = [t for t in groups if t not in doc["templates"] or doc["templates"][t]["retired"]]
        if unknown:
            raise SecretStoreError("no such template: " + ", ".join(unknown))
        return
    unknown = [g for g in groups if g not in doc["groups"]]
    if unknown:
        raise SecretStoreError("no such group: " + ", ".join(unknown))


def create_groups(store: SecretStore, names: list[str]) -> None:
    def change(doc: dict) -> None:
        _no_groups(doc)
        for name in names:
            if not isinstance(name, str) or not NAME.fullmatch(name) or name in doc["groups"]:
                raise SecretStoreError(f"group {name} is malformed or exists already")
            doc["groups"][name] = []
    _transact(store, change)


def set_groups(store: SecretStore, login: str, groups: list[str]) -> None:
    """Make login a member of exactly these groups; objects whose readers change are re-keyed."""
    def change(doc: dict) -> None:
        _no_groups(doc)
        if login not in doc["people"]:
            raise SecretStoreError(f"{login} is not enrolled; enrol a computer of theirs first")
        _check_groups(doc, groups)
        for name, members in doc["groups"].items():
            if name in groups and login not in members:
                members.append(login)
            elif name not in groups and login in members:
                members.remove(login)
        for grant, r in doc["refreshers"].items():
            group = doc["assignments"][grant]["group"]
            if r["person"] == login and login not in doc["groups"][group] and login not in doc["administrators"]:
                raise SecretStoreError(f"{login} refreshes grant {grant} of group {group}; move its refresher first")
    _transact(store, change)


def admit(store: SecretStore, login: str, groups: list[str]) -> None:
    """Admit a person after their team enrolment: their first groups, in one commit."""
    doc = _ready(store).policy.doc
    if login not in doc["people"]:
        raise SecretStoreError(f"{login} has no enrolled computer; run the team enrolment first")
    if doc.get("schema") == SCHEMA_2:  # groups are templates: their first templates, by id
        template_add_person(store, login, groups)
        return
    if any(login in members for members in doc["groups"].values()):
        raise SecretStoreError(f"{login} is admitted already; change their groups instead")
    set_groups(store, login, groups)


def entry_names(store: SecretStore) -> dict[str, str]:
    """Object id -> entry name, from every index this computer can read."""
    names: dict[str, str] = {}
    for oid in store.checkpoint.objects:
        if oid.startswith(INDEX_PREFIX) and oid not in store.policy.doc["retired"]:
            try:
                index = store._open_object(store._tree_object(oid, store.checkpoint))
            except SecretStoreError:
                continue
            for name, value in index["entries"].items():
                for oid in (value["objects"] if isinstance(value, dict) else [value]):
                    names[oid] = name  # a schema-2 person index lists a credential's objects
    return names


def remove(store: SecretStore, login: str, computer: str | None = None, relay_doc: dict | None = None) -> list[str]:
    """Remove a person (computer None) or one computer: one commit re-keying everything they could
    read. Returns the entry names whose provider secrets must be changed. relay_doc is the relay
    document (relay.json) where the team has one: removing the owner of a private credential still in
    it is refused until that credential is retired (design credential-admin-stage-3.md, P); the owner
    is never reassigned."""
    policy = _ready(store).policy
    _require_admin(store)
    gone = {enc for (person, comp), (enc, _s) in policy.computers.items()
            if person == login and (computer is None or comp == computer)}
    if not gone:
        raise SecretStoreError(f"{login}{'/' + computer if computer else ''} is not in the policy")
    names = entry_names(store)
    exposed = sorted({names[oid] for oid in store.checkpoint.objects
                      if oid in names and gone & set(policy.readers_for(oid))})

    me = store.config["person"]

    def change(doc: dict) -> None:
        for grant, r in doc["refreshers"].items():
            if r["person"] == login and (computer is None or r["computer"] == computer):
                raise SecretStoreError(f"{login} refreshes grant {grant}; move its refresher first")
        if computer is None:
            del doc["people"][login]
            for members in doc.get("groups", {}).values():
                if login in members:
                    members.remove(login)
            for template in doc.get("templates", {}).values():
                if login in template["people"]:
                    template["people"].remove(login)
            if login in (doc.get("suspended_people") or []):  # the marker names only enrolled people
                doc["suspended_people"].remove(login)
            for a in doc["assignments"].values() if doc.get("schema") == SCHEMA_2 else ():
                for field in ("co_managers", "people", "suspended"):
                    if login in a[field]:
                        a[field].remove(login)
                if a["owner"] == login:  # R1: the removing administrator becomes the owner
                    a["owner"] = me
                    if me in a["co_managers"]:
                        a["co_managers"].remove(me)
            if login in doc["administrators"]:
                doc["administrators"].remove(login)
            if not doc["administrators"]:
                raise SecretStoreError("removing the last administrator is refused")
            accept_rules.check_private_owners(doc, relay_doc)
        else:
            record = doc["people"][login]
            del record["computers"][computer]
            if computer in record["disabled_refresher"]:
                record["disabled_refresher"].remove(computer)
    store.relay_doc = relay_doc  # the write's verify checks the commit itself against it (accept_commit)
    try:
        _transact(store, change)
    finally:
        store.relay_doc = None
    return exposed


# -- schema 2: templates, sharing, suspension (design credential-admin-stage-2.md, R1 and R5) ---------
def _templates_only(doc: dict) -> None:
    if doc.get("schema") != SCHEMA_2:
        raise SecretStoreError("this team still shares through groups; migrate it to templates first")


def _template(doc: dict, tid: str, live: bool = True) -> dict:
    template = doc["templates"].get(tid) if isinstance(tid, str) else None
    if template is None:
        raise SecretStoreError(f"there is no template {tid}")
    if live and template["retired"]:
        raise SecretStoreError(f"template {template['name']} is retired")
    return template


def _new_tid(doc: dict) -> str:
    while True:
        tid = "t-" + secrets.token_hex(6)
        if tid not in doc["templates"]:
            return tid


def template_create(store: SecretStore, name: str, people: list[str] | None = None) -> str:
    """A new template with a display name and its first people; returns its immutable id."""
    made: list[str] = []

    def change(doc: dict) -> None:
        _templates_only(doc)
        tid = _new_tid(doc)
        doc["templates"][tid] = {"name": name, "people": sorted(set(people or [])), "retired": False}
        made[:] = [tid]
    _transact(store, change)
    return made[0]


def template_rename(store: SecretStore, tid: str, name: str) -> None:
    def change(doc: dict) -> None:
        _templates_only(doc)
        _template(doc, tid)["name"] = name
    _transact(store, change)


def template_retire(store: SecretStore, tid: str) -> None:
    """Retire a template for good (its id never returns). Refused while a credential names it: taking
    it off a credential is its own change, with its own preview."""
    def change(doc: dict) -> None:
        _templates_only(doc)
        template = _template(doc, tid)
        on = sorted({a["cid"] for a in doc["assignments"].values() if tid in a["templates"]})
        if on:
            raise SecretStoreError(f"template {template['name']} is on {len(on)} credential(s); take it off first")
        template["retired"] = True
    _transact(store, change)


def template_people(store: SecretStore, tid: str, people: list[str]) -> None:
    """Set exactly who a template gives its credentials to (the delegation of R1)."""
    def change(doc: dict) -> None:
        _templates_only(doc)
        _template(doc, tid)["people"] = sorted(set(people))
    _transact(store, change)


def template_add_person(store: SecretStore, login: str, tids: list[str]) -> None:
    """Add login to each named template (admission of a new person under schema 2)."""
    def change(doc: dict) -> None:
        _templates_only(doc)
        for tid in tids:
            template = _template(doc, tid)
            if login not in template["people"]:
                template["people"] = sorted([*template["people"], login])
    _transact(store, change)


def _credential(doc: dict, cid: str) -> list[dict]:
    found = [a for a in doc["assignments"].values() if a["cid"] == cid]
    if not found:
        raise SecretStoreError(f"there is no credential {cid}")
    return found


def change_access(store: SecretStore, cid: str, edit: Callable[[dict, dict], None]) -> None:
    """One administrator change of one credential's access fields: edit(access, policy document)
    changes a copy of them, which every object of the credential then carries (R1)."""
    def change(doc: dict) -> None:
        _templates_only(doc)
        objects = _credential(doc, cid)
        fields = {f: (list(objects[0][f]) if isinstance(objects[0][f], list) else objects[0][f]) for f in ACCESS_FIELDS}
        edit(fields, doc)
        for f in ("co_managers", "people", "templates", "suspended"):
            fields[f] = sorted(set(fields[f]))
        for a in objects:
            a.update(copy_fields(fields))
    _transact(store, change)


def copy_fields(fields: dict) -> dict:
    return {f: (list(v) if isinstance(v, list) else v) for f, v in fields.items()}


def share(store: SecretStore, cid: str, person: str | None = None, template: str | None = None,
          on: bool = True) -> None:
    """Share (on) or unshare one source: a direct person or a template."""
    if (person is None) == (template is None):
        raise SecretStoreError("name one person or one template")

    def edit(access: dict, doc: dict) -> None:
        if template is not None:
            _template(doc, template, live=on)
        field, value = ("people", person) if person is not None else ("templates", template)
        if on and value not in access[field]:
            access[field].append(value)
        elif not on and value in access[field]:
            access[field].remove(value)
    change_access(store, cid, edit)


def co_manager(store: SecretStore, cid: str, login: str, on: bool = True) -> None:
    def edit(access: dict, _doc: dict) -> None:
        if login == access["owner"]:
            raise SecretStoreError(f"{login} owns the credential")
        if on and login not in access["co_managers"]:
            access["co_managers"].append(login)
        elif not on and login in access["co_managers"]:
            access["co_managers"].remove(login)
    change_access(store, cid, edit)


def transfer(store: SecretStore, cid: str, to: str) -> None:
    """The owner becomes to; the old owner a co-manager (R2, the administrator's own action)."""
    def edit(access: dict, _doc: dict) -> None:
        old, access["owner"] = access["owner"], to
        if to in access["co_managers"]:
            access["co_managers"].remove(to)
        if old != to and old not in access["co_managers"]:
            access["co_managers"].append(old)
    change_access(store, cid, edit)


def suspend(store: SecretStore, login: str, cids: list[str] | None = None, on: bool = True) -> None:
    """Suspend login on the named credentials (every credential when cids is None), or clear it.
    Suspension outranks every source and management (R1); only an administrator clears it."""
    def change(doc: dict) -> None:
        _templates_only(doc)
        if login not in doc["people"]:
            raise SecretStoreError(f"{login} is not in the policy")
        if login in doc["administrators"]:
            raise SecretStoreError(f"{login} is an administrator, and an administrator is never suspended")
        wanted = set(cids) if cids is not None else {a["cid"] for a in doc["assignments"].values()}
        for cid in sorted(wanted):
            _credential(doc, cid)
        for a in doc["assignments"].values():
            if a["cid"] in wanted:
                if on and login not in a["suspended"]:
                    a["suspended"] = sorted([*a["suspended"], login])
                elif not on and login in a["suspended"]:
                    a["suspended"].remove(login)
    _transact(store, change)


class SuspensionIncomplete(SecretStoreError):
    """A part of a person-wide suspension or its clearing (brain_secrets_relay.suspend_person) failed;
    parts are the codes of the parts done before it."""
    code = "suspension-incomplete"

    def __init__(self, parts, failed: str, error: BaseException) -> None:
        self.parts = tuple(parts)
        done = ", ".join(self.parts) or "nothing"
        super().__init__(f"the suspension is incomplete: {failed} failed ({error}); done before it: {done}. "
                         "Run the same command again")


class RelayNotReachable(SecretStoreError):
    """The team has a relay, but its relay.json cannot be read now: a person-wide change is refused."""
    code = "relay-not-reachable"


def suspended_people(store: SecretStore) -> list[str]:
    """The person-wide suspension markers of the verified policy (policy.SUSPENDED_PEOPLE)."""
    return list((_ready(store).policy.doc.get("suspended_people") or []))


def mark_suspended(store: SecretStore, login: str, on: bool) -> bool:
    """Write, or remove, login's person-wide suspension marker: one administrator commit, made only when
    it changes something (a retry finds it done). True when a commit was made. The marker grants and
    withholds nothing; suspend_person writes it first on suspend and removes it last on clearing."""
    if (login in suspended_people(store)) == on:
        return False

    def change(doc: dict) -> None:
        _templates_only(doc)
        if login not in doc["people"]:
            raise SecretStoreError(f"{login} is not in the policy")
        if login in doc["administrators"]:
            raise SecretStoreError(f"{login} is an administrator, and an administrator is never suspended")
        rest = [p for p in doc.get("suspended_people") or [] if p != login]
        doc["suspended_people"] = sorted(rest + [login]) if on else rest
    _transact(store, change)
    return True


def revoke(store: SecretStore, login: str, cid: str) -> None:
    """Remove all access of login to one credential: every source this credential names for them
    (direct share, co-management) and a suspension, which outranks the templates they stay in."""
    def edit(access: dict, doc: dict) -> None:
        if login == access["owner"]:
            raise SecretStoreError(f"{login} owns the credential; transfer it first")
        if login in doc["administrators"]:
            raise SecretStoreError(f"{login} is an administrator, and an administrator reads every credential")
        for field in ("people", "co_managers"):
            if login in access[field]:
                access[field].remove(login)
        if login not in access["suspended"]:
            access["suspended"].append(login)
    change_access(store, cid, edit)
