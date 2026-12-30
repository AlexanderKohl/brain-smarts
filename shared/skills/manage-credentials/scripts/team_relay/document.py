"""The relay document (design 8.2): `relay.json` in the private repository brain-team-relay, checked
out beside the team store's clone. An administrator signs every version with their store key; the
relay verifies the whole chain (brain-relay, relay/authority.py). On a member's computer the
newest version is checked against the team policy the store already verified: signed by an
administrator of that policy who is one of the document's administrators, for this team store."""

from __future__ import annotations

import base64
import binascii
import contextlib
import copy
import subprocess
import threading
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PublicKey

import child_process
from secret_store import accept_rules, canonical, hpke, keys, signing
from secret_store.errors import SecretStoreError
from secret_store.policy import NAME, REQUEST_ID, SCHEMA_2, object_hash
from secret_store.store_ops import find_brain_root, installed_layout, project_repos_root

from .client import RelayUnreachable

FILE = "relay.json"
FIELDS = frozenset({"schema", "type", "team_repository", "epoch", "previous", "policy_epoch", "relay",
                    "administrators", "computers", "credentials", "writer", "signature"})
FIELDS_2 = FIELDS | {"applied_requests"}  # schema 2 (design credential-admin-stage-2.md, R1)
RECORD_ACCESS = ("cid", "owner", "co_managers", "people", "templates", "suspended")
RELAYED_MESSAGE = "this credential is used through the team credential relay; ask an administrator"
LOCK = "relay-change.lock"
_held = threading.local()


class Unchanged(Exception):
    """Raised by a change that finds the document already as it wants it: nothing is written."""


class Unconfirmed(SecretStoreError):
    """A version may or may not have reached GitHub: it could not be reached to tell. Never undone."""


def clone_path(brain_root: Path | None = None) -> Path:
    """The brain-team-relay clone: relay_clone of the installed layout once installed (design
    credential-admin-stage-4.md decision 8, no checkout fallback); before, beside the project repositories."""
    paths = installed_layout()
    if paths is not None:
        return paths.relay_clone
    root = brain_root or find_brain_root()
    if root is None:
        raise SecretStoreError("the brain root cannot be found")
    return project_repos_root(root) / "brain-team-relay"


def _git(clone: Path, *args: str, check: bool = True) -> subprocess.CompletedProcess:
    result = child_process.run(["git", "-C", str(clone), *args], capture_output=True)
    if check and result.returncode != 0:
        raise SecretStoreError(f"git {args[0]} in brain-team-relay failed")
    return result


@contextlib.contextmanager
def changing(clone: Path):
    """One read-change-push of the clone at a time, across processes (an OS file lock, released if the
    process dies); a thread that holds it may pull and write inside without taking it again."""
    if getattr(_held, "clone", None) == str(clone) or not (clone / ".git").is_dir():
        yield
        return
    from secret_store.repo import repo_lock
    with repo_lock(clone / ".git" / LOCK):
        _held.clone = str(clone)
        try:
            yield
        finally:
            _held.clone = None


def pull(clone: Path) -> None:
    """Make the clone exactly what GitHub holds. Every version is made here and pushed at once
    (write), so nothing worth keeping is ever only local: a commit whose push failed, or a written
    file never committed, is dropped rather than built on or pushed later."""
    if not (clone / ".git").is_dir():
        raise SecretStoreError(f"brain-team-relay is not checked out at {clone}")
    with changing(clone):
        if _git(clone, "ls-remote", "--heads", "origin").stdout.strip() == b"":  # unreachable: raises
            return  # the repository is still empty: relay-init makes its first commit
        branch = _branch(clone)
        _git(clone, "fetch", "-q", "origin")
        _git(clone, "reset", "-q", "--hard", f"origin/{branch}")


def read(clone: Path) -> dict | None:
    path = clone / FILE
    if not path.is_file():
        return None
    try:
        return canonical.loads(path.read_bytes())
    except SecretStoreError:
        raise SecretStoreError("relay.json is not valid JSON") from None


@dataclass
class RelayView:
    doc: dict
    url: str
    relay_public: X25519PublicKey
    half_published: bool = False  # a schema-1 document beside a schema-2 policy: the relay refuses (M4)
    retired: dict = field(default_factory=dict)  # cid -> name: every cid that left a schema-2 link (R7)

    @property
    def schema(self) -> int:
        return self.doc["schema"]

    @property
    def records(self) -> dict:
        return self.doc["credentials"]

    def relay_key_of(self, person: str, computer: str) -> str | None:
        return self.doc["computers"].get(person, {}).get(computer)


def verify(doc: Any, policy: Any, previous: dict | None = None, retired: dict | None = None) -> RelayView:
    """The newest relay document, checked against the team policy this computer verified. With
    previous (the version it follows) the cross-version credential-id rules of R7 hold too, as the
    relay applies them (check_link): retired is what earlier schema-2 links retired (retired_along of
    the history up to previous), empty when not given."""
    schema = doc.get("schema") if isinstance(doc, dict) else None
    if schema not in (1, SCHEMA_2) or set(doc) != (FIELDS if schema == 1 else FIELDS_2) or doc["type"] != "relay":
        raise SecretStoreError("relay.json has unexpected or missing fields")
    policy_schema = getattr(policy, "schema", 1)
    gone: dict = {}
    if schema == SCHEMA_2:
        if policy_schema != SCHEMA_2:
            raise SecretStoreError("relay.json is of schema 2 but the team policy is not")
        check_records_2(doc, policy.doc)
        if doc["policy_epoch"] == policy.epoch:  # the relay checks the policy the document names
            check_retired_cids(doc, policy.doc)
        if previous is not None:
            gone = check_link(previous, doc, retired or {})
    if doc["team_repository"] != policy.repository:
        raise SecretStoreError("relay.json belongs to another team store")
    signer = policy.signers.get(doc["writer"]) if isinstance(doc["writer"], str) else None
    if signer is None or signer[0] not in policy.doc["administrators"] or signer[0] not in doc["administrators"]:
        raise SecretStoreError("relay.json is not signed by an administrator of the relay and the team policy")
    policy.verify(doc, doc["writer"])
    try:
        public = hpke.load_public_key(base64.b64decode(doc["relay"]["x25519"], validate=True))
    except (binascii.Error, ValueError, TypeError, KeyError, SecretStoreError):
        raise SecretStoreError("relay.json names a malformed relay key") from None
    return RelayView(doc, str(doc["relay"]["url"]).rstrip("/"), public,
                     half_published=schema == 1 and policy_schema == SCHEMA_2, retired=gone)


def check_retired_cids(doc: dict, policy_doc: dict) -> None:
    """R7, as the relay applies it against the policy a version names: no record carries a credential
    id that policy retired."""
    retired = set(policy_doc.get("retired_cids") or ())
    for name, record in doc["credentials"].items():
        if record["cid"] in retired:
            raise SecretStoreError(f"relay.json record {name} reuses a retired credential id")


def check_link(previous: dict | None, doc: dict, retired: dict) -> dict:
    """The cross-version rules of R7 for one schema-2 version after previous, the relay's
    authority._check_schema_2: a name keeps its credential id while it lives; an id that leaves the
    document (its name gone or given another id) is retired for good and never returns, under any
    name; no record takes the id another record had. retired is what the links before previous
    retired (only a schema-2 previous carries any). Returns the ids retired up to doc, id -> name."""
    if doc.get("schema") != SCHEMA_2:
        return {}
    linked = isinstance(previous, dict) and previous.get("schema") == SCHEMA_2
    before = previous["credentials"] if linked else {}
    gone = dict(retired) if linked else {}
    now = doc["credentials"]
    live = {record["cid"] for record in now.values()}
    for name, record in before.items():
        if (now.get(name) or {}).get("cid") != record["cid"] and record["cid"] not in live:
            gone[record["cid"]] = name
    by_cid = {record["cid"]: record for record in before.values()}
    for name, record in now.items():
        cid = record["cid"]
        # Stage 3 (P), as relay authority.py: `private` and a private credential's owner never change.
        accept_rules.check_private_link(name, by_cid.get(cid), record)
        if cid in gone:
            raise SecretStoreError(f"relay.json record {name} reuses a retired credential id")
        if name in before and before[name]["cid"] != cid:
            raise SecretStoreError(f"relay.json record {name} changed its credential id")
        if any(r["cid"] == cid and n != name for n, r in before.items()):
            raise SecretStoreError(f"relay.json record {name} took another record's credential id")
    return gone


def retired_along(versions: list[dict]) -> dict:
    """The credential ids retired along the verified chain, newest version first (history()): the
    first must be the verified current document; each older one is taken while its hash is the
    previous hash of the one after it, back to the first schema-2 version. A break refuses."""
    chain: list[dict] = []
    expected = None
    for doc in versions:
        if expected is not None and object_hash(doc) != expected:
            raise SecretStoreError("the relay history does not chain to the verified relay document")
        if not isinstance(doc, dict) or doc.get("schema") != SCHEMA_2:
            break
        chain.append(doc)
        expected = doc.get("previous")
        if expected is None:
            break
    gone: dict = {}
    previous = None
    for doc in reversed(chain):
        gone = check_link(previous, doc, gone)
        previous = doc
    return gone


class _Unreadable:
    """The mark history_commits puts where a version cannot be read; never a parsed value."""

    def __repr__(self) -> str:
        return "UNREADABLE"


UNREADABLE = _Unreadable()


def history(clone: Path) -> list[Any]:
    """Every version of relay.json in the clone's history, newest first, each as it parses (null too). A
    version git cannot show is left out and one that does not parse raises, as before 1.2.0
    (document.change relies on all three)."""
    return [doc for _commit, _time, doc in history_commits(clone, parse_errors=True) if doc is not UNREADABLE]


def history_commits(clone: Path, limit: int | None = None,
                    parse_errors: bool = False) -> list[tuple[str, int | None, Any]]:
    """(commit, the time Git recorded for it in seconds, version) of every version of relay.json in the
    clone's history, newest first; at most limit when given. The version is the value it parses to, null
    too; a version git cannot show, or that does not parse, is UNREADABLE in its place, so a reader sees
    the hole (team_relay/history.py); with parse_errors a version that does not parse raises instead, as
    history() needs."""
    log = _git(clone, "log", "--format=%H %ct", *((f"-n{int(limit)}",) if limit else ()), "--", FILE)
    versions: list[tuple[str, int | None, Any]] = []
    for line in log.stdout.decode("ascii").splitlines():
        commit, _, when = line.partition(" ")
        shown = _git(clone, "show", f"{commit}:{FILE}", check=False)
        doc: Any = UNREADABLE
        if shown.returncode == 0:
            try:
                doc = canonical.loads(shown.stdout)
            except (SecretStoreError, ValueError):
                if parse_errors:
                    raise
        versions.append((commit, int(when) if when.isdigit() else None, doc))
    return versions


def on_remote(clone: Path, commit: str | None = None) -> bool | None:
    """Whether commit (HEAD when None) is in the branch on GitHub as the clone last fetched it; None
    when that cannot be told (no remote branch, no commit, not a clone). No fetch."""
    try:
        branch = _branch(clone)
        remote = _git(clone, "rev-parse", "-q", "--verify", f"refs/remotes/origin/{branch}", check=False)
        target = _git(clone, "rev-parse", "-q", "--verify", f"{commit or 'HEAD'}^{{commit}}", check=False)
    except SecretStoreError:
        return None
    if remote.returncode != 0 or target.returncode != 0:
        return None
    found = _git(clone, "merge-base", "--is-ancestor", target.stdout.decode("ascii").strip(),
                 f"refs/remotes/origin/{branch}", check=False).returncode
    return True if found == 0 else False if found == 1 else None


def _logins(value: Any, people: dict) -> bool:
    return isinstance(value, list) and all(isinstance(p, str) and p in people for p in value)         and len(set(value)) == len(value)


def check_records_2(doc: dict, policy_doc: dict) -> None:
    """Schema 2 records (R1): an immutable credential id each, never two records with one id; an
    owner, co-managers, direct people and suspended people the policy enrols, live templates of the
    policy and no administrator suspended; no groups. The rest of a record is the relay's to judge."""
    requests = doc["applied_requests"]
    if not (isinstance(requests, list) and all(isinstance(r, str) and REQUEST_ID.fullmatch(r) for r in requests)
            and len(set(requests)) == len(requests)):
        raise SecretStoreError("relay.json's applied_requests is malformed")
    people, templates = policy_doc["people"], policy_doc["templates"]
    seen: set[str] = set()
    for name, record in (doc["credentials"].items() if isinstance(doc["credentials"], dict) else ()):
        if not isinstance(record, dict) or "groups" in record or not all(f in record for f in RECORD_ACCESS):
            raise SecretStoreError(f"relay.json record {name} is not a schema-2 record")
        cid = record["cid"]
        if not (isinstance(cid, str) and NAME.fullmatch(cid)) or cid in seen:
            raise SecretStoreError(f"relay.json record {name} has a malformed or repeated credential id")
        seen.add(cid)
        if not (isinstance(record["owner"], str) and record["owner"] in people
                and all(_logins(record[f], people) for f in ("co_managers", "people", "suspended"))):
            raise SecretStoreError(f"relay.json record {name} names someone the team policy does not enrol")
        tids = record["templates"]
        if not (isinstance(tids, list) and len(set(tids)) == len(tids)
                and all(t in templates and not templates[t]["retired"] for t in tids)):
            raise SecretStoreError(f"relay.json record {name} names an unknown or retired template")
        if set(record["suspended"]) & set(policy_doc["administrators"]):
            raise SecretStoreError(f"relay.json record {name} suspends an administrator")
        accept_rules.check_private_record(name, record)  # Stage 3 (P): a private record shares with nobody
    if not isinstance(doc["credentials"], dict):
        raise SecretStoreError("relay.json's credentials is not an object")


def first(policy: Any, signer: Ed25519PrivateKey, url: str, relay_public: str, administrator: str) -> dict:
    """Epoch 1: the relay's address and public key, its first administrator, nothing granted."""
    doc = {"schema": 1, "type": "relay", "team_repository": policy.repository, "epoch": 1, "previous": None,
           "policy_epoch": policy.epoch, "relay": {"url": url.rstrip("/"), "x25519": relay_public},
           "administrators": [administrator], "computers": {}, "credentials": {}}
    doc["writer"] = keys.key_id(signer.public_key())
    return signing.sign(doc, signer)


def next_version(current: dict, policy: Any, signer: Ed25519PrivateKey, change: Callable[[dict], None],
                 retired: dict | None = None) -> dict:
    """The next version: change applied, epoch one higher, chained to current, signed, and checked
    against current by the cross-version rules of R7 (retired: what the history up to current retired,
    retired_along; when None, only the link from current is judged)."""
    doc = copy.deepcopy({k: v for k, v in current.items() if k != "signature"})
    if "applied_requests" in doc:
        doc["applied_requests"] = []  # each version names the requests it applies (R3)
    change(doc)
    doc.update({"epoch": current["epoch"] + 1, "previous": object_hash(current), "policy_epoch": policy.epoch,
                "team_repository": policy.repository, "writer": keys.key_id(signer.public_key())})
    signed = signing.sign(doc, signer)
    verify(signed, policy, previous=current, retired=retired)
    return signed


def change(clone: Path, policy: Any, signer: Ed25519PrivateKey, apply: Callable[[dict], None], message: str,
           check: Callable[[dict], dict] | None = None) -> str | None:
    """The one way a version after the first is made: under the lock, pull, verify what GitHub holds,
    apply the change to it (apply checks against that fresh document and raises to refuse, or raises
    Unchanged), sign, have the relay check it where it can, and write. Returns the commit, or None when
    nothing needed to change."""
    with changing(clone):
        pull(clone)
        current = read(clone)
        if current is None:
            raise SecretStoreError("brain-team-relay has no relay.json yet; run relay-init first")
        verify(current, policy)
        # Schema 2: the whole verified chain decides which credential ids are retired (R7).
        retired = retired_along(history(clone)) if current.get("schema") == SCHEMA_2 else None
        try:
            new = (next_version(current, policy, signer, apply) if retired is None
                   else next_version(current, policy, signer, apply, retired))
        except Unchanged:
            return None
        if check is not None:
            answer = check(new)
            if answer.get("ok") is not True:
                code = answer.get("code")
                raise SecretStoreError("the relay would refuse this relay.json" + (f" ({code})" if code else "")
                                       + ": " + str(answer.get("error", "unknown")))
        return write(clone, new, message)


CHECK_DEADLINE = 90  # seconds from the first check for the relay to pull the newest policy (relay R0 2.6)
CHECK_POLL = 5
CHECK_REQUEST = 30  # one request's transport time-out at most; never past the deadline


class RelayCheck:
    """The relay's check of a proposed relay.json, waiting for the relay to pull the newest policy.

    check(doc, timeout) and status(timeout) are signed administrator requests. When the relay answers
    exactly policy-behind (the document names a policy epoch it has not pulled yet), its signed status
    is polled every 5 seconds until it holds that epoch, within 90 seconds of the first check, and the
    document is checked once more; that answer is the one that counts. The same wait serves wrong-predecessor
    when the relay's own status shows it still holds an older relay document than the one this change follows (two
    changes in one minute). Any other answer is returned at once, so a real refusal is never retried or hidden."""

    def __init__(self, check: Callable[[dict, float], dict], status: Callable[[float], dict],
                 clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep) -> None:
        self.check, self.status, self.clock, self.sleep = check, status, clock, sleep

    def __call__(self, doc: dict) -> dict:
        deadline = self.clock() + CHECK_DEADLINE

        def left() -> float:
            return deadline - self.clock()

        answer, epoch, what = self.check(doc, min(CHECK_REQUEST, CHECK_DEADLINE)), "policy_epoch", "policy epoch"
        if answer.get("code") == "wrong-predecessor":
            epoch, what, named = "relay_epoch", "relay document epoch", doc.get("epoch", 0) - 1
            try:
                held = self.status(min(CHECK_REQUEST, left())).get(epoch)
            except RelayUnreachable:
                return answer
            if not isinstance(held, int) or held >= named:
                return answer  # it holds the version before this one: a real refusal
        elif answer.get("code") != "policy-behind":
            return answer
        else:
            held, named = answer.get("held"), answer.get("named")
        while not (isinstance(held, int) and isinstance(named, int) and held >= named):
            if left() <= 0:
                raise SecretStoreError(f"the relay still serves {what} {held}, this change names {named}; "
                                       "try again in a minute")
            self.sleep(min(CHECK_POLL, left()))
            if left() <= 0:
                continue
            try:
                held = self.status(min(CHECK_REQUEST, left())).get(epoch, held)
            except RelayUnreachable:
                continue  # no answer in time: polled again until the deadline
        if left() <= 0:
            raise SecretStoreError(f"the relay still serves {what} {held}, this change names {named}; "
                                   "try again in a minute")
        return self.check(doc, min(CHECK_REQUEST, left()))


def write(clone: Path, doc: dict, message: str) -> str:
    """Commit and push one version on top of what the clone holds; returns the commit. Whether it landed
    is decided by GitHub alone: after the push, the branch is fetched, and the version landed when the
    commit is in the branch's history. If not, the clone goes back to the commit it had and then to
    GitHub's branch, and SecretStoreError says nothing changed. If GitHub cannot be reached to tell,
    Unconfirmed says so and the clone stays at the new version."""
    with changing(clone):
        before = _git(clone, "rev-parse", "-q", "--verify", "HEAD", check=False).stdout.decode("ascii").strip()
        branch = _branch(clone)
        data = canonical.dumps(doc)
        try:
            (clone / FILE).write_bytes(data)
            _git(clone, "add", FILE)
            _git(clone, "commit", "-q", "-m", message)
            commit = _git(clone, "rev-parse", "HEAD").stdout.decode("ascii").strip()
            if _git(clone, "show", f"{commit}:{FILE}").stdout != data:
                raise SecretStoreError("the clone changed under this write")
        except (SecretStoreError, OSError):
            _back(clone, before)
            raise SecretStoreError("the change to relay.json could not be made; nothing changed") from None
        _git(clone, "push", "-q", "origin", f"{commit}:refs/heads/{branch}", check=False)
        if _git(clone, "fetch", "-q", "origin", check=False).returncode != 0:
            # The clone stays at the new version: if it did land, this computer must not act on the old
            # one (relayed() reads the clone without pulling); the next pull settles it either way.
            raise Unconfirmed("GitHub could not be reached to confirm the change to relay.json; it may have "
                              "reached it: run relay-status before changing anything else")
        if _git(clone, "merge-base", "--is-ancestor", commit, f"origin/{branch}", check=False).returncode == 0:
            _git(clone, "reset", "-q", "--hard", f"origin/{branch}", check=False)  # landed, whatever this says
            return commit
        _back(clone, before)
        _git(clone, "reset", "-q", "--hard", f"origin/{branch}", check=False)
        raise SecretStoreError("the change to relay.json could not be pushed; nothing changed")


def _back(clone: Path, before: str) -> None:
    """The clone as it was before a write, without the network."""
    if before:
        _git(clone, "reset", "-q", "--hard", before, check=False)
    else:  # the first version (relay-init): back to an empty branch and no file
        _git(clone, "update-ref", "-d", "HEAD", check=False)
        _git(clone, "rm", "-q", "--cached", "--ignore-unmatch", FILE, check=False)
        (clone / FILE).unlink(missing_ok=True)


def _branch(clone: Path) -> str:
    return _git(clone, "symbolic-ref", "--short", "HEAD").stdout.decode("ascii").strip()  # also when unborn


def relayed(credential: str, brain_root: Path | None = None) -> bool:
    """Whether the relay document marks credential as relayed (10.1). Read without verification: the
    answer only ever refuses a local sign-in, so a forged mark can stop one and never start one."""
    try:
        doc = read(clone_path(brain_root))
    except SecretStoreError:
        return False
    record = (doc or {}).get("credentials", {}).get(credential) if isinstance(doc, dict) else None
    return isinstance(record, dict) and record.get("relayed") is True
