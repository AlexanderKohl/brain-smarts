"""The relay's part of joining a team (design team-credential-relay.md, 8.1 and 8.7): one command on the
new member's computer, nothing more.

The member's `setup_store.py --join`, once the computer is enrolled in the team store and admitted to
a group, accepts the read-only invitation to brain-team-relay, clones it beside the team store, makes
the computer's relay key and leaves its relay enrolment (a public key, signed by the computer's store
key) in the team repository as `requests/<id>.relay.json`. It then waits until relay.json names the key.

The administrator's `invite`, which waited for the store enrolment, waits on for that file, checks it
against the team policy, adds the key to relay.json (signed and pushed) and removes the file. The file
holds a public key only; commit acceptance treats it like the other request files, outside the policy."""

from __future__ import annotations

import hashlib
import time
from pathlib import Path
from typing import Any, Callable

import child_process
from secret_store import canonical
from secret_store.errors import SecretStoreError

RELAY_REPOSITORY = "brain-team-relay"
POLL = 5.0
WAIT = 2 * 60 * 60


def request_path(person: str, computer: str) -> str:
    digest = hashlib.sha256(f"{person}/{computer}".encode("utf-8")).hexdigest()[:16]
    return f"requests/{digest}.relay.json"


def relay_repository(team_repository: str) -> str:
    """owner/brain-team-relay beside the team repository owner/name."""
    return team_repository.split("/", 1)[0] + "/" + RELAY_REPOSITORY


# ---------------------------------------------------------------- the member's computer

def _clone(repository: str, clone: Path) -> None:
    if (clone / ".git").is_dir():
        return
    result = child_process.run(["git", "clone", "-q", f"https://github.com/{repository}.git", str(clone)],
                               capture_output=True)
    if result.returncode != 0:
        raise SecretStoreError(f"git could not clone {repository}")


def leave_enrolment(team: Any) -> str:
    """Make this computer's relay key (when it has none) and leave its signed enrolment in the team
    repository; returns the file's path. Nothing changes when relay.json already names the key."""
    from . import keys
    team.open()
    me = team._identity()
    try:
        relay_key = keys.load(me.person, me.computer)
    except SecretStoreError:
        relay_key = keys.create_relay_key(me.person, me.computer)
    doc = keys.enrolment(team.policy.repository, me.person, me.computer, relay_key, me.ed25519)
    path = request_path(me.person, me.computer)
    team._write(lambda: ({path: doc}, "update"))
    return path


def admitted(clone: Path, person: str, computer: str, public: str, policy: Any) -> bool:
    """Whether relay.json, signed by an administrator of the team policy, names this key."""
    from . import document
    try:
        document.pull(clone)
        doc = document.read(clone)
        if doc is None:
            return False
        document.verify(doc, policy)
    except SecretStoreError:
        return False
    return doc["computers"].get(person, {}).get(computer) == public


def join_relay(team: Any, github: Any, team_url: str, clone: Path, say: Callable[[str], None] = print,
               poll: float = POLL, wait: float = WAIT, clock: Callable[[], float] = time.time,
               sleep: Callable[[float], None] = time.sleep) -> None:
    """The member's whole part: invitation, clone, key, enrolment, and the wait for the administrator."""
    from . import keys
    repository = relay_repository(github.repository_of(team_url))
    deadline = clock() + wait
    if not (github.can_read(repository) or github.accept(repository)):
        say("This team offers no credential relay to this account (no invitation to its relay document); "
            "skipped. If the team has one, ask the administrator to run the invite again, then run this "
            "setup again.")
        return
    _clone(repository, clone)
    team.open()
    me = team._identity()
    try:
        public = keys.public_text(keys.load(me.person, me.computer))
    except SecretStoreError:
        public = None
    if public is not None and admitted(clone, me.person, me.computer, public, team.policy):
        say("This computer can already use the team credential relay.")
        return
    leave_enrolment(team)
    public = keys.public_text(keys.load(me.person, me.computer))
    say("This computer's relay key is made; waiting for the administrator's computer to add it.")
    while not admitted(clone, me.person, me.computer, public, team.policy):
        if clock() > deadline:
            raise SecretStoreError("the administrator's computer did not add this computer to the relay in time; "
                                   "run the setup again")
        sleep(poll)
    say("This computer can use the team credential relay.")


# ---------------------------------------------------------------- the administrator's computer

def admit_waiting(store: Any, login: str, computer: str, say: Callable[[str], None] = print,
                  poll: float = POLL, wait: float = WAIT, clock: Callable[[], float] = time.time,
                  sleep: Callable[[float], None] = time.sleep) -> None:
    """Wait for login/computer's relay enrolment, check it, add the key to relay.json, remove the file.
    A file at that path that does not verify for login/computer is left alone and the wait goes on, so
    only a valid enrolment, or the deadline, ends it."""
    from . import document, keys
    path = request_path(login, computer)
    deadline = clock() + wait
    refused = None
    while True:
        store.open()
        file = Path(store.clone) / path
        if file.exists():
            try:
                person, machine, public = keys.verify_enrolment(canonical.loads(file.read_bytes()), store.policy)
                if (person, machine) != (login, computer):
                    raise SecretStoreError("the relay enrolment names another computer than the one just enrolled")
                break
            except SecretStoreError as error:
                if str(error) != refused:
                    say(f"A relay enrolment for {login}/{computer} was refused ({error}); still waiting.")
                    refused = str(error)
        if clock() > deadline:
            raise SecretStoreError(f"no valid relay enrolment from {login}/{computer} came in time; "
                                   "they run the setup again")
        sleep(poll)

    def admit(doc: dict) -> None:
        if doc["computers"].get(person, {}).get(machine) == public:
            raise document.Unchanged
        doc["computers"].setdefault(person, {})[machine] = public
    # Under the clone's lock, against the relay.json GitHub holds, verified before it is signed.
    document.change(document.clone_path(), store.policy, store._identity().ed25519, admit,
                    f"Admit {person}/{machine} to the relay")
    store._write(lambda: ({path: None}, "update"))
    say(f"{person}/{machine} can use the team credential relay from its next pull (within a minute).")
