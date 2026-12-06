"""The migration from groups to templates (design credential-admin-stage-2.md, M1 to M5): the version
gate, the access comparison through the real functions, publishing the pair (policy first, then the
relay document) and Finish. There is no undo (M4): a migration that stopped half published is
finished forward, and a later change is a new corrective pair.

The rules (M1): group highlevel becomes template "HighLevel", google "Google", shared "Shared", any
other group a template of its own name, with the id t-<group>; a relay credential's own group (the
person tick of Stage 1: a group named after the record, named on that record only and holding no store
entry) becomes direct people of that record; the group indexes are retired and every person who reads
something gets a person index (L1); the migrating administrator owns every credential; refreshers,
grants and per-person accounts are unchanged. Anything the rules do not classify stops the run.

Credential ids are derived, not drawn, so the comparison and the publication build the same documents
from the same heads: c- and 16 hex digits of SHA-256 over the repository id and the object id (a static
object, or the oauth object of a sign-in) or the relay record's name. Messages name people, groups,
templates and credentials, never values."""

from __future__ import annotations

import contextlib
import copy
import hashlib
import json
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

from . import access
from .errors import SecretStoreError
from .policy import INDEX_PREFIX, NAME, SCHEMA, SCHEMA_2, Policy, object_hash
from .store_ops import build_policy_change, credential_names, seal_object

TEMPLATE_NAMES = {"google": "Google", "highlevel": "HighLevel", "shared": "Shared"}  # M1; others keep their name
TEMPLATE_PREFIX = "t-"
REQUIRED = {"skill": "0.9.0", "relay": "0.7.0"}  # M3; VERSION-LEDGER.json "migration_requires" overrides
LEDGER = Path(__file__).resolve().parents[2] / "VERSION-LEDGER.json"
NO_UNDO = "The migration cannot be undone. Finish it, then correct with a new change."
UNSIGNED = "unsigned"  # the comparison's documents are shape-checked, never signed or published


class Stopped(SecretStoreError):
    """The rules do not classify something in the documents (M1): nothing was built or published."""


class MovedOn(SecretStoreError):
    """A head moved after the comparison (M3 step 4): nothing was published; compare again."""


class HalfPublished(SecretStoreError):
    """The migration policy is published and the relay document is not (M4): only Finish remains."""


# -- the rules (M1) --------------------------------------------------------------------------------
@dataclass
class Plan:
    """What the rules make of one schema-1 policy and its relay document."""
    templates: dict  # tid -> {"name", "people", "retired"}
    group_tid: dict  # group -> tid, for every group that becomes a template
    own_groups: dict  # relay record name -> the members of its own group (direct people)
    cids: dict = field(default_factory=dict)  # object id -> credential id
    record_cids: dict = field(default_factory=dict)  # relay record name -> credential id
    group_indexes: list = field(default_factory=list)  # index object ids to retire


def _stop(message: str) -> None:
    raise Stopped("migration stopped: " + message)


def derived_cid(repository: str, kind: str, key: str) -> str:
    return "c-" + hashlib.sha256(f"{repository}\0{kind}\0{key}".encode("utf-8")).hexdigest()[:16]


def _records(relay_doc: dict | None) -> dict:
    records = (relay_doc or {}).get("credentials", {})
    if not isinstance(records, dict):
        _stop("relay.json's credentials is not an object")
    for name, record in records.items():
        groups = record.get("groups") if isinstance(record, dict) else None
        if not (isinstance(groups, list) and all(isinstance(g, str) for g in groups)):
            _stop(f"relay record {name} has no list of groups")
    return records


def plan(policy_doc: dict, relay_doc: dict | None, objects: Iterable[str] = ()) -> Plan:
    """Classify every group, assignment, index object and relay record of a schema-1 team (M1)."""
    if policy_doc.get("schema") != SCHEMA:
        _stop("the team policy is not of schema 1 (groups)")
    groups, assignments = policy_doc["groups"], policy_doc["assignments"]
    records = _records(relay_doc)
    stored = {a["group"] for a in assignments.values()}
    own: dict[str, list[str]] = {}
    for g in groups:
        named_by = sorted(n for n, r in records.items() if g in r["groups"])
        if g in records and named_by == [g] and g not in stored:
            own[g] = sorted(groups[g])
    group_tid: dict[str, str] = {}
    templates: dict[str, dict] = {}
    names: dict[str, str] = {}
    for g in sorted(groups):
        if g in own:
            continue
        if g.startswith("p-"):
            _stop(f"group {g} would collide with a person index (index-p-<login>)")
        tid = TEMPLATE_PREFIX + g
        if not NAME.fullmatch(tid):
            _stop(f"group {g} is too long to become template {tid}")
        name = TEMPLATE_NAMES.get(g, g)
        if name.casefold() in names:
            _stop(f"groups {names[name.casefold()]} and {g} would both become template {name}")
        names[name.casefold()] = g
        group_tid[g] = tid
        templates[tid] = {"name": name, "people": sorted(groups[g]), "retired": False}
    result = Plan(templates, group_tid, own)
    repository = policy_doc["repository"]
    pairs = {r["oauth"]: grant for grant, r in policy_doc["refreshers"].items()}
    for oid, a in sorted(assignments.items()):
        if a["kind"] == "static":
            result.cids[oid] = derived_cid(repository, "object", oid)
        elif a["kind"] == "oauth":
            if oid not in pairs:
                _stop(f"oauth object {oid} has no grant, so it is no sign-in a template can carry")
            result.cids[oid] = result.cids[pairs[oid]] = derived_cid(repository, "object", oid)
        elif a["kind"] != "grant":
            _stop(f"object {oid} is of kind {a['kind']}")
    for oid in sorted(objects):
        if oid in assignments or oid in policy_doc["retired"]:
            continue
        if oid.startswith(INDEX_PREFIX) and oid[len(INDEX_PREFIX):] in groups:
            result.group_indexes.append(oid)
            continue
        _stop(f"object {oid} is neither an assigned object nor a group index")
    for name in sorted(records):
        result.record_cids[name] = derived_cid(repository, "relay", name)
    return result


def convert_policy(doc: dict, p: Plan, owner: str, tombstones: dict[str, str]) -> None:
    """Turn the next policy document (a copy of the schema-1 one) into schema 2, in place: templates,
    schema-2 assignments owned by owner, and the group indexes retired with their tombstones' hashes."""
    doc.pop("groups")
    doc["schema"] = SCHEMA_2
    doc["templates"] = copy.deepcopy(p.templates)
    doc["retired_cids"], doc["applied_requests"] = [], []
    converted = {}
    for oid, a in doc["assignments"].items():
        new = {"cid": p.cids[oid], "kind": a["kind"], "owner": owner, "co_managers": [], "people": [],
               "templates": [p.group_tid[a["group"]]], "suspended": []}
        if "provider" in a:
            new["provider"] = a["provider"]
        converted[oid] = new
    doc["assignments"] = converted
    doc["retired"].update(tombstones)


def convert_relay(doc: dict, p: Plan, owner: str, policy_doc: dict | None = None) -> None:
    """Turn the next relay document into schema 2, in place: each record's groups become its
    templates, its own group's members its direct people; accounts and the rest unchanged. With
    policy_doc (Finish against a later policy), people it no longer enrols and templates it retired
    are left out: neither would give anyone anything there."""
    doc["schema"] = SCHEMA_2
    doc["applied_requests"] = []
    enrolled = set(policy_doc["people"]) if policy_doc else None
    live = {t for t, v in policy_doc["templates"].items() if not v["retired"]} if policy_doc else None
    for name, record in doc["credentials"].items():
        groups = record.pop("groups")
        people = p.own_groups.get(name, []) if name in groups else []
        tids = sorted({p.group_tid[g] for g in groups if g in p.group_tid})
        if enrolled is not None:
            people = [x for x in people if x in enrolled]
            tids = [t for t in tids if t in live]
        record.update({"cid": p.record_cids.get(name) or derived_cid(doc["team_repository"], "relay", name),
                       "owner": owner, "co_managers": [], "people": sorted(people), "templates": tids,
                       "suspended": []})


# -- the comparison (M2) ---------------------------------------------------------------------------
@dataclass
class Comparison:
    """The access comparison against the heads it was computed from. Iterating it gives the
    differences, sorted by credential, then what (account, call, read), then who."""
    differences: list
    policy_epoch: int
    policy_hash: str
    relay_epoch: int | None
    relay_hash: str | None
    templates: dict

    def __iter__(self):
        return iter(self.differences)

    def __len__(self) -> int:
        return len(self.differences)

    def to_dict(self) -> dict:
        return {"policy_epoch": self.policy_epoch, "policy_hash": self.policy_hash, "relay_epoch": self.relay_epoch,
                "relay_hash": self.relay_hash, "templates": copy.deepcopy(self.templates),
                "differences": copy.deepcopy(self.differences)}


def _labels(policy: Policy, key_ids: Iterable[str]) -> set[str]:
    by_key = {enc: ("recovery key" if who == ("", "recovery") else f"{who[0]}/{who[1]}")
              for who, (enc, _s) in policy.computers.items()}
    return {by_key[k] for k in key_ids}


def _row(what: str, credential: str, who: str, before: Any, after: Any) -> dict:
    lost = bool(before) and not after if what != "account" else before is not None and after != before
    return {"what": what, "credential": credential, "who": who, "before": before, "after": after, "lost": lost}


def compare_documents(old: Policy, new: Policy, relay_old: dict | None, relay_new: dict | None,
                      names: dict[str, str]) -> list[dict]:
    """Every difference, through the real functions: vault readers (Policy.readers_for of both
    schemas, by computer and the recovery key), relay callers (access.callers: granted_v1 with
    Policy.members, administrators included, and granted_v2) and per-person accounts
    (access.account_requirement)."""
    rows: list[dict] = []
    for oid in sorted(old.doc["assignments"]):
        label = names.get(oid, oid)
        before = _labels(old, old.readers_for(oid))
        after = _labels(new, new.readers_for(oid)) if oid in new.doc["assignments"] else set()
        rows += [_row("read", label, who, who in before, who in after) for who in sorted(before ^ after)]
    records_old = (relay_old or {}).get("credentials", {})
    records_new = (relay_new or {}).get("credentials", {})
    for name in sorted(set(records_old) | set(records_new)):
        r_old, r_new = records_old.get(name), records_new.get(name)
        before = access.callers(old, r_old) if r_old is not None else set()
        after = access.callers(new, r_new) if r_new is not None else set()
        rows += [_row("call", name, who, who in before, who in after) for who in sorted(before ^ after)]
        people = set(old.doc["people"]) | set(new.doc["people"])
        for person in sorted(people):
            a_old = access.account_requirement(r_old, person) if r_old is not None else None
            a_new = access.account_requirement(r_new, person) if r_new is not None else None
            if a_old != a_new:
                rows.append(_row("account", name, person, a_old, a_new))
    return sorted(rows, key=lambda r: (r["credential"].casefold(), r["what"], r["who"].casefold()))


def _unsigned_next(policy: Policy, change: Callable[[dict], None], writer: str) -> Policy:
    doc = copy.deepcopy(policy.doc)
    doc.pop("signature", None)
    doc.pop("endorsement", None)
    doc["epoch"], doc["previous"], doc["cites"] = policy.epoch + 1, policy.hash, []
    change(doc)
    doc["writer"], doc["signature"] = writer, UNSIGNED
    return Policy(doc)


def _check_names(old: Policy, new: Policy, entries: dict, open_payload: Callable[[str], dict]) -> None:
    """The person indexes the publication writes: every credential named, no name twice for one person."""
    known = credential_names(old, new, entries, open_payload)
    for login in sorted(new.doc["people"]):
        seen: dict[str, str] = {}
        for cid in new.reading_set(login):
            name = known.get(cid)
            if name is None:
                _stop(f"credential {cid} has no name in any index this computer reads")
            if name in seen:
                _stop(f"{login} would read two credentials named {name}")
            seen[name] = cid


def _opener(team: Any) -> Callable[[str], dict]:
    return lambda oid: team._open_object(team._tree_object(oid, team.checkpoint))


def _team_ready(team: Any) -> Any:
    if team.policy is None:
        team.open()
    return team


def _relay_schema_1(doc: dict | None, policy: Policy) -> None:
    if doc is None:
        return
    from team_relay import document
    view = document.verify(doc, policy)
    if view.schema != SCHEMA or view.half_published:
        _stop("relay.json is not of schema 1")


def compare(team: Any, doc: dict | None) -> Comparison:
    """M2: build the migration policy and relay document in memory from the team head and the relay
    document doc (None when the team has no relay), and list every access difference."""
    from . import team as team_ops
    _team_ready(team)
    old = team.policy
    _relay_schema_1(doc, old)
    owner = team.config["person"]
    if owner not in old.doc["administrators"]:
        _stop("only an administrator migrates the team")
    p = plan(old.doc, doc, team.checkpoint.objects)
    tombstones = {oid: "0" * 64 for oid in p.group_indexes}  # stand-ins: hashes never change who reads
    new = _unsigned_next(old, lambda d: convert_policy(d, p, owner, tombstones), UNSIGNED)
    relay_new = None
    if doc is not None:
        from team_relay import document
        relay_new = copy.deepcopy(doc)
        convert_relay(relay_new, p, owner)
        relay_new["policy_epoch"] = new.epoch
        document.check_records_2(relay_new, new.doc)
    _check_names(old, new, team.checkpoint.objects, _opener(team))
    rows = compare_documents(old, new, doc, relay_new, team_ops.entry_names(team))
    return Comparison(rows, old.epoch, old.hash, doc["epoch"] if doc else None,
                      object_hash(doc) if doc is not None else None, copy.deepcopy(p.templates))


# -- the gate (M3) ---------------------------------------------------------------------------------
def _version(text: Any) -> tuple | None:
    try:
        parts = tuple(int(x) for x in str(text).split("."))
    except ValueError:
        return None
    return parts if len(parts) == 3 else None


def required() -> dict:
    """The versions the migration needs: VERSION-LEDGER.json's migration_requires, else REQUIRED."""
    try:
        found = json.loads(LEDGER.read_text("utf-8")).get("migration_requires")
    except (OSError, ValueError, AttributeError):
        found = None
    if isinstance(found, dict) and _version(found.get("skill")) and _version(found.get("relay")):
        return {"skill": found["skill"], "relay": found["relay"]}
    return dict(REQUIRED)


def gate(store: Any, relay_status: dict | None, skill_version: str | None = None,
         needs: dict | None = None) -> list[str]:
    """M3 step 2, before anything is computed: every reason the migration may not start, in the order
    they are fixed (this computer, then the relay); an empty list lets it start."""
    needs = needs or required()
    if skill_version is None:
        import skill_version as sv
        skill_version = sv.version()
    problems: list[str] = []
    _team_ready(store)
    if store.policy.schema != SCHEMA:
        problems.append("the team already shares through templates: there is nothing to migrate")
    from . import keys
    who = store.policy.signers.get(keys.key_id(store._identity().ed25519.public_key()))
    if who is None or who[0] not in store.policy.doc["administrators"]:
        problems.append("only an administrator migrates the team")
    if (_version(skill_version) or (0, 0, 0)) < _version(needs["skill"]):
        problems.append(f"this computer runs credential skill {skill_version}; update it to {needs['skill']} first")
    if relay_status is None:
        problems.append("the relay could not be reached, so its version is unknown")
    else:
        running = relay_status.get("version")
        if not running:
            problems.append(f"the relay is 0.5.3 or older (it names no version); it needs {needs['relay']}")
        elif (_version(running) or (0, 0, 0)) < _version(needs["relay"]):
            problems.append(f"the relay runs {running}; it needs {needs['relay']}, which refuses calls "
                            "until the migration is finished instead of serving an older policy")
        if relay_status.get("state") == "invalid":
            problems.append("the relay refuses every call (policy-invalid); repair that first")
    return problems


def announcement(when: str, needs: dict | None = None) -> str:
    """M3 step 1: the message the administrator sends before the window."""
    needs = needs or required()
    return (f"Credential maintenance at {when}: the team moves from groups to templates. Before then, update "
            f"the credential skill to {needs['skill']} or later. During the window, change nothing in the team "
            "vault or the relay; calls through the relay may be refused until it ends.")


# -- publication (M3 step 4) and Finish (M4) -----------------------------------------------------
def _base(accepted: Any) -> dict:
    found = accepted.to_dict() if isinstance(accepted, Comparison) else accepted
    if not (isinstance(found, dict) and {"policy_hash", "relay_hash", "differences"} <= set(found)):
        raise SecretStoreError("publish needs the accepted comparison")
    return found


def _signer(team: Any) -> Any:
    return team._identity().ed25519


def migration_files(team: Any, doc: dict | None) -> tuple[dict, Plan]:
    """The one team-repository commit of the migration: policy epoch n+1 of schema 2, a tombstone for
    every group index, the person indexes and any object whose readers change."""
    old = team.policy
    owner = team.config["person"]
    p = plan(old.doc, doc, team.checkpoint.objects)
    signer = _signer(team)
    entries = team.checkpoint.objects
    stones = {oid: seal_object(old, oid, "tombstone", {}, signer, entries.get(oid), epoch=old.epoch + 1,
                               readers=old.readers_for(oid)) for oid in p.group_indexes}
    hashes = {oid: object_hash(obj) for oid, obj in stones.items()}
    files = build_policy_change(old, entries, lambda d: convert_policy(d, p, owner, hashes), signer, _opener(team))
    files.update({f"objects/{oid}.json": obj for oid, obj in stones.items()})
    return files, p


def _relay_clone(clone: Any) -> Path:
    from team_relay import document
    return Path(clone) if clone is not None else document.clone_path()


def _push_relay(team: Any, clone: Path, current: dict, old: Policy, owner: str,
                check: Callable[[dict], dict] | None, later: bool) -> str:
    from team_relay import document
    p = plan(old.doc, current)
    new = document.next_version(current, team.policy, _signer(team),
                                lambda d: convert_relay(d, p, owner, team.policy.doc if later else None))
    if check is not None:
        answer = check(new)
        if answer.get("ok") is not True:
            code = answer.get("code")
            raise SecretStoreError("the relay would refuse the migrated relay.json" + (f" ({code})" if code else "")
                                   + ": " + str(answer.get("error", "unknown")))
    return document.write(clone, new, f"Migrate relay.json to templates (policy epoch {team.policy.epoch})")


def publish(team: Any, doc: dict | None, accepted: Any, clone: Any = None,
            check: Callable[[dict], dict] | None = None) -> dict:
    """M3 step 4: the migration policy, then the relay document naming it, each only on the head the
    accepted comparison was computed against (MovedOn: compare again). A relay push that fails after
    the policy landed raises HalfPublished: the only way on is finish()."""
    from team_relay import document

    from .team import _require_admin
    base = _base(accepted)
    _team_ready(team)
    if (object_hash(doc) if doc is not None else None) != base["relay_hash"]:
        raise MovedOn("the relay document is not the one compared; compare again")
    path = _relay_clone(clone) if doc is not None else None
    held: dict = {}
    with (document.changing(path) if path is not None else contextlib.nullcontext()):
        if path is not None:
            document.pull(path)
            current = document.read(path)
            if current is None or object_hash(current) != base["relay_hash"]:
                raise MovedOn("relay.json moved since the comparison; nothing was published, compare again")

        def build() -> tuple[dict, str]:
            _require_admin(team)
            if team.policy.hash != base["policy_hash"]:
                raise MovedOn("the team policy moved since the comparison; nothing was published, compare again")
            if compare(team, doc).to_dict()["differences"] != base["differences"]:
                raise MovedOn("the differences are not the ones accepted; compare again")
            held["old"] = team.policy
            files, _p = migration_files(team, doc)
            return files, "policy"
        team._write(build)
        result = {"policy_epoch": team.policy.epoch, "relay_epoch": None}
        if path is None:
            return result
        try:
            document.verify(current, team.policy)
            commit = _push_relay(team, path, current, held["old"], team.config["person"], check, later=False)
        except SecretStoreError as error:
            raise HalfPublished(f"policy epoch {team.policy.epoch} is published but relay.json is not ({error}). "
                                + NO_UNDO) from None
    result.update(relay_epoch=current["epoch"] + 1, relay_commit=commit)
    return result


def migration_base(team: Any) -> tuple[Policy, dict]:
    """The last schema-1 policy and the migration policy after it, found from the current policy by
    its chain of previous hashes in the team repository's history (so each is bound to the verified
    head). Refused when the team was never migrated."""
    docs: dict[str, dict] = {}
    for commit in team.repo.commits():
        found = team.repo.read_at(commit, "policy.json")
        if isinstance(found, dict):
            docs[object_hash(found)] = found
    current = team.policy.doc
    while current.get("schema") == SCHEMA_2:
        previous = docs.get(current.get("previous"))
        if previous is None:
            raise SecretStoreError("the policy before the migration is not in the team repository's history")
        if previous.get("schema") == SCHEMA:
            return Policy(previous), current
        current = previous
    raise SecretStoreError("the team policy is of schema 1: there is nothing to finish; publish the migration")


def finish(team: Any, clone: Any = None, check: Callable[[dict], dict] | None = None) -> str | None:
    """M4's one action: push the schema-2 relay document naming the current policy, rebuilt from the
    relay head and re-signed. Returns the commit, or None when relay.json is of schema 2 already."""
    from team_relay import document

    from .team import _require_admin
    team.open()
    _require_admin(team)
    if team.policy.schema != SCHEMA_2:
        raise SecretStoreError("the team policy is of schema 1: there is nothing to finish; publish the migration")
    path = _relay_clone(clone)
    with document.changing(path):
        document.pull(path)
        current = document.read(path)
        if current is None or not document.verify(current, team.policy).half_published:
            return None
        old, migration = migration_base(team)
        signer = old.signers.get(migration["writer"])
        owner = signer[0] if signer and signer[0] in team.policy.doc["people"] else team.config["person"]
        return _push_relay(team, path, current, old, owner, check, later=True)


# -- the page's view (M4) --------------------------------------------------------------------------
def served(relay_status: dict | None, policy_epoch: int, relay_epoch: int) -> bool:
    """The relay serves the pair: its status reports this policy epoch and this relay epoch, or later ones."""
    return type(policy_epoch) is int and type(relay_epoch) is int \
        and served_at_least(relay_status, policy_epoch, relay_epoch)


def served_at_least(relay_status: dict | None, policy_epoch: int | None = None, relay_epoch: int | None = None) -> bool:
    """The relay serves at least these epochs: its status (relay-status: policy_epoch and relay_epoch, the
    versions it pulled and verified) reports each given epoch or a later one, and it is not invalid. An
    epoch given as None is not asked about; a status that reports no whole number for one asked is False."""
    if not isinstance(relay_status, dict) or relay_status.get("state") == "invalid":
        return False
    for key, wanted in (("policy_epoch", policy_epoch), ("relay_epoch", relay_epoch)):
        held = relay_status.get(key)
        if wanted is not None and not (type(held) is int and type(wanted) is int and held >= wanted):
            return False
    return policy_epoch is not None or relay_epoch is not None


def state(team: Any, doc: dict | None, relay_status: dict | None = None) -> dict:
    """Where the migration stands and the actions the page offers; never an undo (M4)."""
    _team_ready(team)
    policy = team.policy
    if policy.schema == SCHEMA:
        return {"state": "groups", "actions": ["gate", "compare", "publish"], "message": None}
    if doc is not None and doc.get("schema") == SCHEMA:
        return {"state": "migration-incomplete", "actions": ["finish"], "policy_epoch": policy.epoch,
                "relay_epoch": doc.get("epoch"), "message": NO_UNDO}
    relay_epoch = doc.get("epoch") if doc else None
    done = doc is None or served(relay_status, policy.epoch, relay_epoch)
    return {"state": "served" if done else "published", "actions": [], "policy_epoch": policy.epoch,
            "relay_epoch": relay_epoch,
            "message": None if done else "Published; the relay serves it from its next pull."}
