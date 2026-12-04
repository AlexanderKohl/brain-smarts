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
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PublicKey

import child_process
from secret_store import canonical, hpke, keys, signing
from secret_store.errors import SecretStoreError
from secret_store.policy import object_hash
from secret_store.store_ops import find_brain_root, project_repos_root

from .client import RelayUnreachable

FILE = "relay.json"
FIELDS = frozenset({"schema", "type", "team_repository", "epoch", "previous", "policy_epoch", "relay",
                    "administrators", "computers", "credentials", "writer", "signature"})
RELAYED_MESSAGE = "this credential is used through the team credential relay; ask an administrator"
LOCK = "relay-change.lock"
_held = threading.local()


class Unchanged(Exception):
    """Raised by a change that finds the document already as it wants it: nothing is written."""


class Unconfirmed(SecretStoreError):
    """A version may or may not have reached GitHub: it could not be reached to tell. Never undone."""


def clone_path(brain_root: Path | None = None) -> Path:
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

    @property
    def records(self) -> dict:
        return self.doc["credentials"]

    def relay_key_of(self, person: str, computer: str) -> str | None:
        return self.doc["computers"].get(person, {}).get(computer)


def verify(doc: Any, policy: Any) -> RelayView:
    """The newest relay document, checked against the team policy this computer verified."""
    if not isinstance(doc, dict) or set(doc) != FIELDS or doc["type"] != "relay" or doc["schema"] != 1:
        raise SecretStoreError("relay.json has unexpected or missing fields")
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
    return RelayView(doc, str(doc["relay"]["url"]).rstrip("/"), public)


def first(policy: Any, signer: Ed25519PrivateKey, url: str, relay_public: str, administrator: str) -> dict:
    """Epoch 1: the relay's address and public key, its first administrator, nothing granted."""
    doc = {"schema": 1, "type": "relay", "team_repository": policy.repository, "epoch": 1, "previous": None,
           "policy_epoch": policy.epoch, "relay": {"url": url.rstrip("/"), "x25519": relay_public},
           "administrators": [administrator], "computers": {}, "credentials": {}}
    doc["writer"] = keys.key_id(signer.public_key())
    return signing.sign(doc, signer)


def next_version(current: dict, policy: Any, signer: Ed25519PrivateKey, change: Callable[[dict], None]) -> dict:
    """The next version: change applied, epoch one higher, chained to current, signed."""
    doc = copy.deepcopy({k: v for k, v in current.items() if k != "signature"})
    change(doc)
    doc.update({"epoch": current["epoch"] + 1, "previous": object_hash(current), "policy_epoch": policy.epoch,
                "team_repository": policy.repository, "writer": keys.key_id(signer.public_key())})
    signed = signing.sign(doc, signer)
    verify(signed, policy)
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
        try:
            new = next_version(current, policy, signer, apply)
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
    document is checked once more; that answer is the one that counts. Any other answer is returned at
    once, so a real refusal is never retried or hidden."""

    def __init__(self, check: Callable[[dict, float], dict], status: Callable[[float], dict],
                 clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep) -> None:
        self.check, self.status, self.clock, self.sleep = check, status, clock, sleep

    def __call__(self, doc: dict) -> dict:
        deadline = self.clock() + CHECK_DEADLINE

        def left() -> float:
            return deadline - self.clock()

        answer = self.check(doc, min(CHECK_REQUEST, CHECK_DEADLINE))
        if answer.get("code") != "policy-behind":
            return answer
        held, named = answer.get("held"), answer.get("named")
        while not (isinstance(held, int) and isinstance(named, int) and held >= named):
            if left() <= 0:
                raise SecretStoreError(f"the relay still serves policy epoch {held}, this change names {named}; "
                                       "try again in a minute")
            self.sleep(min(CHECK_POLL, left()))
            if left() <= 0:
                continue
            try:
                held = self.status(min(CHECK_REQUEST, left())).get("policy_epoch", held)
            except RelayUnreachable:
                continue  # no answer in time: polled again until the deadline
        if left() <= 0:
            raise SecretStoreError(f"the relay still serves policy epoch {held}, this change names {named}; "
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
