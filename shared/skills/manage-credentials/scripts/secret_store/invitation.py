"""The kept invitation of the one-line join: one form, one approval, two whole writes (the design's card for build step 2).

An administrator's computer keeps what a new person was offered: <state folder of the team store>/invitations/<join id>.json,
names and ids only, no secret. What is given is read from this record alone, never from the request the new computer sends.

run() takes one record to its end and can be stopped anywhere and run again:

  waiting    the request that carries this join id and login is answered; the Allow window lists everything; "Allow" makes
  approving  ONE commit of the team store: the computer, the person, their templates and team logins (enrol.approve grants=);
  relay      ONE version of relay.json: their relay logins, the accounts they may connect, this computer's relay key;
  finished   nothing left. Also: refused, cancelled, expired.

Both versions name the join id in applied_requests, so a stopped run is settled by the verified history (did a version that
names it land?), never by a computer or a key that another administrator may have added. The approval holds a hash of every
relay record it changes: a record someone changed since is shown again in a fresh window, never written over.

A removal in the team store between the two writes needs no lock here: the relay itself asks the newest team policy at every
call, so a person or computer that is no longer in it gets nothing from a relay record that names them."""
from __future__ import annotations

import copy
import json
import os
import re
import secrets
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from . import enrol, fileio, invite
from . import request as requests
from . import team as team_ops
from .errors import SecretStoreError
from .policy import NAME, object_hash

OFFERED = False  # the one-line join is offered to people only after its trial on a fresh Windows computer and a fresh Mac
SWITCH = "BRAIN_ONE_LINE_JOIN"  # "1" for the tests and the trial
VALID = 3 * 24 * 60 * 60  # an invitation nobody approved yet
WAITING, APPROVING, RELAY = "waiting", "approving", "relay"
FINISHED, REFUSED, CANCELLED, EXPIRED = "finished", "refused", "cancelled", "expired"
OPEN = (WAITING, APPROVING, RELAY)
STATES = (*OPEN, FINISHED, REFUSED, CANCELLED, EXPIRED)
FIELDS = {"format", "id", "login", "created", "expires", "state", "templates", "team", "relay", "accounts", "github", "approval"}
ID = re.compile(r"[0-9a-f]{16}")
ADDRESS = re.compile(r"[A-Za-z0-9._%+-]{1,128}@[A-Za-z0-9.-]{1,126}\.[A-Za-z]{2,24}")
BUSY = "another window on this computer is working on this invitation"
CHANGED = "what this person may use was changed while the window was open; nothing was given; look again"
OFF = "the one-line join is not switched on yet; use invite"


def offered(environ: Any = None) -> bool:
    return OFFERED or (os.environ if environ is None else environ).get(SWITCH) == "1"


def _require(ok: Any, text: str) -> None:
    if not ok:
        raise SecretStoreError(text)


# -- the record ------------------------------------------------------------------------------------
def folder(store: Any) -> Path:
    return Path(store.config["checkpoint_dir"]) / "invitations"


def _path(store: Any, join_id: str) -> Path:
    _require(isinstance(join_id, str) and ID.fullmatch(join_id), f"{join_id!r} is not an invitation's id")
    return folder(store) / f"{join_id}.json"


def _well_formed(doc: Any, join_id: str) -> bool:
    texts = lambda value: isinstance(value, list) and all(isinstance(v, str) for v in value)  # noqa: E731
    return (isinstance(doc, dict) and set(doc) == FIELDS and doc["format"] == 1 and doc["id"] == join_id
            and doc["state"] in STATES and isinstance(doc["login"], str) and bool(NAME.fullmatch(doc["login"]))
            and all(isinstance(doc[name], int) for name in ("created", "expires"))
            and all(texts(doc[name]) for name in ("templates", "team", "relay", "github"))
            and isinstance(doc["accounts"], dict) and texts(list(doc["accounts"].values()))
            and (doc["approval"] is None or isinstance(doc["approval"], dict)))


def load(store: Any, join_id: str) -> dict:
    path = _path(store, join_id)
    try:
        doc = json.loads(path.read_text("utf-8"))
    except (OSError, ValueError):
        doc = None
    _require(_well_formed(doc, join_id), f"the invitation {join_id} cannot be read on this computer")
    return doc


def save(store: Any, record: dict, **changes: Any) -> dict:
    record.update(changes)
    path = _path(store, record["id"])
    path.parent.mkdir(parents=True, exist_ok=True)
    fileio.write_durable(path, (json.dumps(record, indent=1, sort_keys=True) + "\n").encode("utf-8"))
    return record


def kept(store: Any, now: float | None = None) -> list[dict]:
    """Every record of this computer, newest first; one that cannot be read as {"id", "state": "unreadable"}. An invitation
    nobody approved in time becomes expired here (its GitHub access is taken back by take_back)."""
    now, found = time.time() if now is None else now, []
    for path in sorted(folder(store).glob("*.json")) if folder(store).is_dir() else []:
        if not ID.fullmatch(path.stem):
            continue
        try:
            record = load(store, path.stem)
        except SecretStoreError:
            found.append({"id": path.stem, "state": "unreadable", "login": "", "created": 0})
            continue
        if record["state"] == WAITING and now > record["expires"]:
            try:  # a run that is working on it (its window may be open) decides for itself
                with _alone(store, record, 0):
                    record = load(store, path.stem)
                    if record["state"] == WAITING:
                        save(store, record, state=EXPIRED)
            except SecretStoreError:
                pass
        found.append(record)
    return sorted(found, key=lambda r: (-r["created"], r["id"]))


# -- what an invitation gives ----------------------------------------------------------------------
@dataclass(frozen=True)
class Names:
    """What the ids of a record are called: read from the opened store and the verified relay document."""
    templates: dict
    team: dict
    relay: dict

    @classmethod
    def of(cls, store: Any, relay_doc: dict | None) -> "Names":
        records = (relay_doc or {}).get("credentials") or {}
        return cls({tid: t["name"] for tid, t in store.policy.doc.get("templates", {}).items()},
                   {cid: name for name, cid in requests._store_names(store).items()},
                   {r["cid"]: name for name, r in records.items() if isinstance(r, dict) and r.get("cid")})


def check(record: dict, policy_doc: dict, relay_doc: dict | None) -> None:
    """Everything named is live and may be given to this person now; SecretStoreError says what is not."""
    login = record["login"]
    _require(policy_doc.get("schema") == 2, "the one-line join needs a team that shares through templates and people")
    _require(login not in (policy_doc.get("suspended_people") or []), f"{login} is suspended in this team")
    for tid in record["templates"]:
        _require(tid in policy_doc["templates"] and not policy_doc["templates"][tid]["retired"], f"there is no template {tid}")
    for cid in record["team"]:
        held = [a for a in policy_doc["assignments"].values() if a["cid"] == cid]
        _require(held, f"the team store has no login {cid}")
        _require(not any(login in a["suspended"] for a in held), f"{login} is suspended on {cid}; clear that first")
    for cid in record["relay"]:
        name, relayed = requests.relay_record(relay_doc, cid)
        _require(relayed.get("private") is not True, f"{name} is private to its owner")
        _require(login not in (relayed.get("suspended") or []), f"{login} is suspended on {name}; clear that first")
    for cid, address in record["accounts"].items():
        name, relayed = requests.relay_record(relay_doc, cid)
        _require(relayed.get("per_person") is True, f"{name} takes no account of a person")
        _require(ADDRESS.fullmatch(address), f"{address!r} is not an e-mail address")
        others = {p: a for p, a in (relayed.get("accounts") or {}).items() if p != login}
        taken = next((p for p, a in sorted(others.items()) if str(a).lower() == address.lower()), None)
        _require(taken is None, f"{address} is already {taken}'s account for {name}")
        through = set(relayed.get("templates") or []) & set(record["templates"])
        reads = cid in record["relay"] or through or login in requests.access.readers_v2(policy_doc, relayed)
        _require(reads, f"an account is named for {name}, which this invitation does not give")


def new(store: Any, relay_doc: dict | None, login: str, *, templates: list[str] = (), team: list[str] = (),
        relay: list[str] = (), accounts: dict | None = None, now: float | None = None) -> dict:
    """The record of a new invitation, checked and saved; nothing is sent or given by it."""
    now = int(time.time() if now is None else now)
    team_ops._require_admin(store)
    _require(isinstance(login, str) and NAME.fullmatch(login), f"{login!r} is not a GitHub name the team can hold")
    login = invite._spelled(store.policy.doc["people"], login)
    record = {"format": 1, "id": secrets.token_hex(8), "login": login, "created": now, "expires": now + VALID, "state": WAITING,
              "templates": sorted(set(templates)), "team": sorted(set(team)), "relay": sorted(set(relay)),
              "accounts": dict(sorted((accounts or {}).items())), "github": [], "approval": None}
    _require(record["templates"] or record["team"] or record["relay"], "choose at least one thing this person may use")
    check(record, store.policy.doc, relay_doc)
    with _alone(store, None):  # one new invitation at a time, so that two never stand for one person
        return _first(store, record, login, now)


def _first(store: Any, record: dict, login: str, now: float) -> dict:
    standing = next((r for r in kept(store, now) if r["state"] in OPEN and r["login"].casefold() == login.casefold()), None)
    _require(standing is None, f"{login} already has an open invitation; continue or cancel that one")
    return save(store, record)


def adds(record: dict, names: Names) -> list[str]:
    """One line for each thing the invitation gives, templates first, then single logins, then accounts, each by name."""
    line = lambda kind, found: sorted((f"{kind}: {name}" for name in found), key=str.casefold)  # noqa: E731
    return [*line("Template", (names.templates.get(t, t) for t in record["templates"])),
            *line("Login", [names.team.get(c, c) for c in record["team"]] + [names.relay.get(c, c) for c in record["relay"]]),
            *line("May connect", (f"{address} for {names.relay.get(c, c)}" for c, address in record["accounts"].items()))]


def relay_hashes(record: dict, relay_doc: dict | None) -> dict:
    """A hash of each relay record this invitation changes, as the approver's window showed it."""
    return {cid: object_hash(requests.relay_record(relay_doc, cid)[1])
            for cid in sorted(set(record["relay"]) | set(record["accounts"]))}


class Grants:
    """enrol.approve's grants: the window's lines, the re-check under the store's lock, and the edit of the policy."""

    def __init__(self, store: Any, record: dict, relay_doc: dict | None) -> None:
        self.store, self.record, self.relay_doc = store, record, relay_doc

    def lines(self, grant: enrol.Grant) -> list[str]:
        self.record["login"] = grant.login  # GitHub's own spelling, which the request carries; the form's may differ in case
        record, names = self.record, Names.of(self.store, self.relay_doc)
        mark = "an administrator" if grant.administrator else "not an administrator"
        known = (f"already in the team ({mark}), with {', '.join(grant.computers) or 'no computer'}"
                 if grant.existing else "new in the team")
        keeps = []
        if grant.existing:
            held = ", ".join(names.templates.get(t, t) for t in grant.templates) or "no template"
            keeps = [f"Keeps: {held}; {grant.direct} login(s) shared directly"]
        return [f"Person: {grant.login}, {known}", f"New computer: {grant.computer}", f"Team store: {grant.team}", *keeps,
                "This gives them:", *(f"  {line}" for line in adds(record, names))]

    def check(self, policy_doc: dict) -> None:
        check(self.record, policy_doc, self.relay_doc)

    def approved(self, grant: enrol.Grant) -> None:
        """Saved inside the commit's build, once everything has been checked again and before anything is written: from here a stopped run asks the history whether the commit landed."""
        save(self.store, self.record, state=APPROVING,
             approval={"request": grant.request, "computer": grant.computer, "keys": dict(grant.keys),
                       "relay": relay_hashes(self.record, self.relay_doc)})

    def landed(self) -> bool:
        """After a commit that reported a failure: whether it is in the store all the same. When it is not, the invitation is
        waiting again, so that it can run out like any other."""
        self.store.open()
        if self.record["id"] in requests.team_applied(self.store):
            return True
        if self.record["state"] == APPROVING:
            save(self.store, self.record, state=WAITING, approval=None)
        return False

    def edit(self, doc: dict) -> None:
        login = self.record["login"]
        for tid in self.record["templates"]:
            doc["templates"][tid]["people"] = sorted({*doc["templates"][tid]["people"], login})
        for assignment in doc["assignments"].values():
            if assignment["cid"] in self.record["team"]:
                assignment["people"] = sorted({*assignment["people"], login})
        doc["applied_requests"] = sorted({*doc["applied_requests"], self.record["id"]})


# -- GitHub ----------------------------------------------------------------------------------------
def open_doors(store: Any, record: dict, github: Any, repositories: list[tuple[str, str]]) -> None:
    """The GitHub invitations, each noted in the record before it is sent when this invitation is what gives the access."""
    with _alone(store, record):
        record.update(load(store, record["id"]))
        _require(record["state"] == WAITING, f"the invitation of {record['login']} is {record['state']} now; nothing was sent")
        for repository, permission in repositories:
            if repository not in record["github"] and not github.has_access(repository, record["login"]):
                save(store, record, github=[*record["github"], repository])
            github.invite(repository, record["login"], permission=permission)


def tidy(store: Any, record: dict, github: Any, say: Callable[[str], None] = print) -> bool:
    """take_back on its own, for the list; an invitation another window works on is left to it."""
    try:
        with _alone(store, record, 0):
            return take_back(store, load(store, record["id"]), github, say)
    except SecretStoreError:
        return False


def take_back(store: Any, record: dict, github: Any, say: Callable[[str], None] = print) -> bool:
    """After a refusal, a cancellation or the expiry: the GitHub access this invitation gave, from a person who is not in the
    team. A repository that fails stays in the record and is tried again at the next look. True when nothing is left. The
    caller holds the invitation's lock."""
    if record["state"] not in (REFUSED, CANCELLED, EXPIRED) or not record["github"]:
        return True
    store.open()
    others = [r for r in kept(store) if r["state"] in OPEN and r["login"].casefold() == record["login"].casefold()]
    if others or any(name.casefold() == record["login"].casefold() for name in store.policy.doc["people"]):
        save(store, record, github=[])  # in the team, or invited again: the access is no longer this invitation's
        return True
    for repository in list(record["github"]):
        try:
            github.withdraw(repository, record["login"])
        except github.GitHubError as error:
            say(f"{record['login']}'s GitHub access to {repository} could not be taken back yet: {error}")
            continue
        save(store, record, github=[r for r in record["github"] if r != repository])
    return not record["github"]


# -- the run ---------------------------------------------------------------------------------------
def settle(store: Any, record: dict, relay: Any) -> dict:
    """Where a stopped run really stands, from the verified histories."""
    store.open()
    if record["state"] == APPROVING:
        landed = record["id"] in requests.team_applied(store)
        save(store, record, **({"state": RELAY} if landed else {"state": WAITING, "approval": None}))
    if record["state"] == RELAY and relay.present():
        _verified(store, relay)
        if record["id"] in requests.relay_applied(relay.history()):
            _done(store, record)
    return record


def _done(store: Any, record: dict) -> None:
    from team_relay import join as relay_join
    save(store, record, state=FINISHED)
    relay_join.remove_waiting(store, record["login"], record["approval"]["computer"])


def look(store: Any, join_id: str, relay: Any, now: float | None = None) -> dict:
    """The record as it really stands now (settle, then the expiry), for a caller about to show or continue it."""
    with _alone(store, {"id": join_id}):
        record = settle(store, load(store, join_id), relay)
        if record["state"] == WAITING and (time.time() if now is None else now) > record["expires"]:
            save(store, record, state=EXPIRED)
        return record


def cancel(store: Any, record: dict, relay: Any, github: Any, say: Callable[[str], None] = print) -> dict:
    with _alone(store, record):
        record.update(load(store, record["id"]))
        settle(store, record, relay)
        if record["state"] in OPEN:
            save(store, record, state=CANCELLED)
        take_back(store, record, github, say)
        if record["login"] in store.policy.doc["people"]:
            say(f"{record['login']} is in the team. To end that, remove the person or the computer.")
    return record


def _alone(store: Any, record: dict | None, wait: float = 0.5) -> Any:
    """The lock of one invitation, or, for None, of making a new one."""
    path = folder(store) / "new.lock" if record is None else _path(store, record["id"]).with_suffix(".lock")
    path.parent.mkdir(parents=True, exist_ok=True)
    return fileio.locked(path, wait, lambda: SecretStoreError(BUSY))


def run(store: Any, join_id: str, relay: Any, *, allow: Callable | None = None, github: Any = None,
        say: Callable[[str], None] = print, **waiting: Any) -> dict:
    """One invitation, from where it stands to its end. allow is enrol.approve's window; waiting is invite_member's timing."""
    store.open()
    with _alone(store, {"id": join_id}):
        record = load(store, join_id)
        allow = allow or _noticed(store, record["login"])
        settle(store, record, relay)  # first: an approval that never landed is waiting again, and may have run out
        if record["state"] == WAITING and waiting.get("clock", time.time)() > record["expires"]:
            save(store, record, state=EXPIRED)
        if record["state"] == WAITING:
            grants = Grants(store, record, _verified(store, relay))
            grants.check(store.policy.doc)
            try:
                invite.invite_member(store, record["login"], [], allow=allow, say=say, join_id=join_id, grants=grants, **waiting)
            except enrol.Refused:
                save(store, record, state=REFUSED)
            else:
                save(store, record, state=RELAY)
        if record["state"] == RELAY:
            _relay(store, record, relay, allow, say, waiting)
        if github is not None:
            take_back(store, record, github, say)
        return record


def notice(login: str, computer: str) -> str:
    return f"{login}'s computer is ready to join. Open the window here, on {computer}, to see what they get and compare the words."


def _noticed(store: Any, login: str) -> Callable:
    """The window of a run without a page: the notice, seen above other windows, then the Allow window."""
    def allow(body: list[str], words: list[str] | None, note: str | None, still_open: Callable | None = None) -> bool:
        from secret_window import show_allow, show_notice  # the scripts folder is on sys.path for the CLI
        show_notice(notice(login, store.config["computer"]), still_open)
        return show_allow(body, words, note, still_open)
    return allow


def _verified(store: Any, relay: Any) -> dict | None:
    from team_relay import document
    if not relay.present():
        return None
    doc = relay.document()
    if doc is not None:
        document.verify(doc, store.policy)
    return doc


def _relay(store: Any, record: dict, relay: Any, allow: Callable | None, say: Callable[[str], None], waiting: dict) -> None:
    """The second write. The computer must still be the approved one; a record changed since is shown again."""
    from team_relay import join as relay_join
    if not relay.present():
        save(store, record, state=FINISHED)
        return
    login, approval = record["login"], record["approval"]
    computer = approval["computer"]
    timing = {name: waiting[name] for name in ("poll", "wait", "clock", "sleep") if name in waiting}
    say(f"Waiting for {login}/{computer}'s relay key (their computer sends it by itself).")
    public = relay_join.waiting_key(store, login, computer, say=say, **timing)

    def standing() -> None:
        team_ops._require_admin(store)
        held = store.policy.doc["people"].get(login, {}).get("computers", {}).get(computer)
        if held != approval["keys"]:
            save(store, record, state=CANCELLED)
            raise SecretStoreError(f"{login}/{computer} was removed from the team since you approved it; nothing more was given")

    while True:
        standing()
        doc = _verified(store, relay)
        check(record, store.policy.doc, doc)
        shown = relay_hashes(record, doc)
        if shown != approval["relay"]:
            body = [f"Person: {login}", f"Computer: {computer}", "Someone changed who may use these since you approved it.",
                    "Give them now:", *(f"  {line}" for line in adds({**record, "templates": [], "team": []}, Names.of(store, doc)))]
            if enrol._call_allow(allow, body, None, "No words this time: the computer is already "
                                 "in the team.", None) is not True:
                save(store, record, state=CANCELLED)
                say(f"Nothing at the relay was given to {login}.")
                return
            approval = {**approval, "relay": shown}
            save(store, record, approval=approval)
        moved: list[bool] = []

        def apply(next_doc: dict) -> None:
            if relay_hashes(record, next_doc) != approval["relay"]:
                moved.append(True)
                raise SecretStoreError(CHANGED)
            check(record, store.policy.doc, next_doc)
            for cid in approval["relay"]:
                name, held = requests.relay_record(next_doc, cid)
                held = copy.deepcopy(held)
                if cid in record["relay"]:
                    held["people"] = sorted({*(held.get("people") or []), login})
                if cid in record["accounts"]:
                    held["accounts"] = dict(sorted({**(held.get("accounts") or {}), login: record["accounts"][cid]}.items()))
                next_doc["credentials"][name] = held
            next_doc["computers"].setdefault(login, {})[computer] = public
            next_doc["applied_requests"] = sorted({*next_doc["applied_requests"], record["id"]})
        store.open()
        standing()
        try:
            relay.change(store, apply, f"Invitation {record['id']}")
        except SecretStoreError:
            if moved:
                continue
            raise
        _done(store, record)
        say(f"{login}/{computer} has everything you approved.")
        return
