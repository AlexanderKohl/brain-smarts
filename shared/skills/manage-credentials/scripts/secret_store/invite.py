"""Both ends of a team enrolment, waited for, so that nobody copies a request id between computers.

invite_member (an administrator's computer) waits for a request from one login, answers it, shows
the four words, with the login and the computer, for comparison with the words the new member
sends by hand, takes the login typed when the person already exists (enrol.approve, vault review
H2), enrols the computer and
admits the person to their first groups. join_team (the new member's computer) writes the request,
waits for the answer, shows the four words to send, and waits until the computer is enrolled and the
person admitted.

The two computers meet only through the team repository, by the store's own verified pull
(store.open). Every write is one the enrolment protocol (enrol.py) and the administrator
transactions (team.py) already make; this module adds the waiting and the choice of request, and no
write of its own. The fingerprint and the four words are not secrets: the fingerprint names the
team's trust root, and the words only show that nobody stood between the two computers. Neither is
printed here: the fingerprint is printed by the command, the words appear in a local window only."""

from __future__ import annotations

import time
from typing import Any, Callable

from . import canonical, enrol
from . import team as team_ops
from .errors import SecretStoreError
from .policy import object_hash

POLL = 5.0  # seconds between pulls while waiting for the other computer
WAIT = 2 * 60 * 60  # how long either end waits in all before it gives up

SEND_WORDS = ("Send these four words to the administrator who invited you (a message is fine: they are "
              "not a secret). Their computer shows the same four words and asks them to compare.")
CHECK_WORDS = ("Compare these four words with the four words of the new computer (sent to you, or on its own "
               "screen), and check the login and the computer named above them. Press \"They match\" only "
               "when all four are the same, in the same order, and the names are the ones you expect.")
OWN_WORDS = ("Your other computer shows four words too, in its own window. They must be the same, in the same "
             "order; press \"They match\" there. Press Done here.")

# Your own computer joining the team store after a rerun without a continuation record (stage 1 review, finding 1):
# checked by key and compared by words. One sentence on each side says what to compare.
OWN_TEAM_CHECK = ("Your new computer shows four words in its own window: press \"They match\" here only when all "
                  "four are the same, in the same order, and the login and computer named above are your new one.")
OWN_TEAM_WORDS = ("Your other computer shows four words too, in its own window: they must be the same four, in the "
                  "same order; press \"They match\" there, then Done here.")


REPLACED_SAY = "A newer request from {login}/{computer} replaced the one being followed; following the new one."


def _show(intro: str, compare: bool, still_open: Callable[[], bool] | None = None) -> Callable[[str, list[str]], bool]:
    def show(title: str, words: list[str]) -> bool:
        from secret_window import show_words  # the scripts folder is on sys.path for the commands
        return show_words(title, words, intro, compare, still_open=still_open)
    return show


def _request_path(store, rid: str, part: str = "") -> Any:
    return store.clone / "requests" / f"{rid}{part}.json"


def _read(store, rid: str, part: str = "") -> Any:
    path = _request_path(store, rid, part)
    try:
        return canonical.loads(path.read_bytes()) if path.exists() else None
    except (OSError, ValueError):
        return None


def open_request(store, login: str, now: float, computer: str | None = None,
                 newer_than: int | None = None, expected: enrol.Expected | None = None) -> tuple[str, str] | None:
    """The newest request from login that is well formed, unexpired and not yet answered: its id and
    the hash of the request as checked here, which the answer and the approval are then bound to.
    computer, when given, takes only that computer's requests; newer_than only those expiring later;
    expected only those carrying exactly its computer, keys and trust root (plan 8, finding 3: filtered
    before any answer, and checked again by enrol.approve)."""
    folder = store.clone / "requests"
    found = []
    for path in folder.glob("*.json") if folder.is_dir() else []:
        rid = path.name[:-len(".json")]
        if not enrol._ID.fullmatch(rid) or _request_path(store, rid, ".answer").exists():
            continue  # an answer or proof file, or a request already answered
        request = _read(store, rid)
        if not isinstance(request, dict) or request.get("login") != login:
            continue
        if computer is not None and request.get("computer") != computer:
            continue  # the request switch follows one computer only (plan finding 3)
        if expected is not None and not expected.matches(request):
            continue  # another computer's or another key's request is never answered on the silent path
        if newer_than is not None and not (isinstance(request.get("expires"), int) and request["expires"] > newer_than):
            continue
        try:
            enrol.check_request(request, store.policy.repository, now)
        except SecretStoreError:
            continue
        found.append((request["expires"], rid, object_hash(request)))
    return max(found)[1:] if found else None


def groups_of(store, login: str) -> list[str]:
    doc = store.policy.doc
    if doc.get("schema") == 2:  # templates: the live ones that hold login
        return sorted(t for t, v in doc["templates"].items() if not v["retired"] and login in v["people"])
    return sorted(name for name, members in doc["groups"].items() if login in members)


def check_can_invite(store, groups: list[str]) -> None:
    """Before anyone waits: this computer is an administrator's and every group exists."""
    team_ops._require_admin(store)
    team_ops._check_groups(store.policy.doc, groups)


def invite_member(store, login: str, groups: list[str], display: Callable | None = None, *,
                  confirm: Callable[[str], str] | None = None, say: Callable[[str], None] = print, poll: float = POLL, wait: float = WAIT,
                  clock: Callable[[], float] = time.time, sleep: Callable[[float], None] = time.sleep) -> str:
    """Administrator: wait for login's request, answer it, compare words, enrol, admit. Returns the
    computer that was enrolled. A request that expires or ends on mismatches is let go, and the next
    request from the same login is taken up. confirm is passed to enrol.approve, which asks through it
    for the login typed when the person already has a computer (vault review H2); a cancellation it
    raises (a BaseException, not a SecretStoreError) is not caught here and ends the invitation.
    A newer unanswered request of the same login and the same computer replaces the one followed: the
    old one is ended and the new one answered; an open words window closes (still_open) and the
    comparison starts again with fresh words, never counted as a mismatch. Another computer's request
    is ignored while one is followed (plan finding 3; design 10, finding 5)."""
    store.open()
    check_can_invite(store, groups)
    unadmitted = sorted(store.policy.doc["people"].get(login, {}).get("computers", {}))
    if unadmitted and not groups_of(store, login):  # an earlier run stopped between enrolment and admission
        say(f"{login} has an enrolled computer but no group yet; admitting them now.")
        _admit(store, login, groups, say)
        return unadmitted[0]
    deadline, pulled = clock() + wait, [clock()]
    followed: dict[str, Any] = {"rid": None, "computer": None, "expires": None}

    def newer(now: float) -> tuple[str, str] | None:
        """A newer unanswered request of the same login and the same computer as the one followed."""
        if followed["rid"] is None:
            return None
        return open_request(store, login, now, computer=followed["computer"], newer_than=followed["expires"])

    def replaced() -> bool:
        """For enrol.approve and the open words window: whether the request followed has been replaced.
        Pulls at most once a poll; a pull that fails leaves the window as it is."""
        if clock() - pulled[0] >= poll:
            try:
                store.open()
            except SecretStoreError:
                return False
            pulled[0] = clock()
        return newer(clock()) is not None

    display = display or _show(CHECK_WORDS, True, still_open=lambda: not replaced())

    def take(now: float, computer: str | None = None) -> None:
        chosen = open_request(store, login, now, computer=computer)
        if chosen is None:
            return
        rid, request_hash = chosen
        enrol.answer(store, rid, now)
        request = _read(store, rid)
        if (enrol._load_pending(store, rid) or {}).get("request") != request_hash or request is None:
            # The request changed between choosing it and answering it (answer pulls again):
            # the answer may belong to someone else's request, so this attempt is let go.
            enrol._end(store, rid)
            say("The request changed while it was being answered; waiting for a new one.")
            return
        followed.update(rid=rid, computer=request["computer"], expires=request["expires"])
        say(f"Enrolment request from {login} answered; waiting for their computer to answer back.")

    def switch(now: float) -> None:
        """End the request followed and take up the newer one of the same login and computer."""
        computer = followed["computer"]
        enrol._end(store, followed["rid"])
        say(REPLACED_SAY.format(login=login, computer=computer))
        followed.update(rid=None, computer=None, expires=None)
        take(now, computer)

    while True:
        now, rid = clock(), followed["rid"]
        if rid is None:
            take(now)
        else:
            request = _read(store, rid)
            if request is None or now > request["expires"]:
                enrol._end(store, rid)
                say("That enrolment request expired before it finished; waiting for a new one (it will show new words).")
                followed.update(rid=None, computer=None, expires=None)
            elif newer(now) is not None:
                switch(now)
            elif _request_path(store, rid, ".proof").exists():
                say(f"The words window is open for {login}/{request.get('computer')}: compare it with the four "
                    f"words {login} sends you.")
                try:
                    enrol.approve(store, rid, display, clock=clock, confirm=confirm, say=say, replaced=replaced)
                except enrol.Replaced:
                    switch(clock())
                except SecretStoreError as error:
                    say(f"Not enrolled: {error}.")
                    if enrol._load_pending(store, rid) is None:  # the attempt has ended
                        say(f"Waiting for a new request from {login}.")
                        followed.update(rid=None, computer=None, expires=None)
                else:
                    computer = request["computer"]
                    say(f"{login}/{computer} is enrolled.")
                    _admit(store, login, groups, say)
                    return computer
        if now > deadline:
            raise SecretStoreError(f"no enrolment from {login} finished within {int(wait // 60)} minutes; "
                                   "run the invitation again")
        sleep(poll)
        store.open()
        pulled[0] = clock()


def enrol_expected(store, login: str, expected: enrol.Expected, *, display: Callable | None = None,
                   confirm: Callable[[str], str] | None = None,
                   say: Callable[[str], None] = print, poll: float = POLL, wait: float = WAIT,
                   clock: Callable[[], float] = time.time, sleep: Callable[[float], None] = time.sleep) -> str:
    """The approver's own second computer in the team store (plan 8, finding 4): wait for login's request
    that carries exactly the expected computer, keys and trust root, answer it, and approve it without a
    words window (enrol.approve expected=); the typed login (confirm) stays. Apart from invite_member: no
    group admission, no existing-person shortcut, and the computer is returned only after the policy names it
    with the expected keys. The approver must be an administrator of this store (finding 5). display, when
    given, is a words window shown in addition to the key check (stage 1 review, finding 1), never instead."""
    store.open()
    team_ops._require_admin(store)
    me = store.config["person"]
    if login != me:
        raise SecretStoreError(f"enrol_expected enrols your own computers only; {login} is not {me}")

    def enrolled() -> bool:
        entry = store.policy.doc["people"].get(login, {}).get("computers", {}).get(expected.computer)
        if entry is not None and entry != expected.keys:
            raise SecretStoreError(f"{login}/{expected.computer} is enrolled here with other keys than the ones "
                                   "just enrolled in the personal store; remove it first")
        return entry is not None

    if enrolled():
        say(f"{login}/{expected.computer} is already enrolled in the team store with these keys.")
        return expected.computer
    deadline, rid = clock() + wait, None
    while True:
        now = clock()
        if rid is None:
            chosen = open_request(store, login, now, expected=expected)
            if chosen is not None:
                enrol.answer(store, chosen[0], now)
                if (enrol._load_pending(store, chosen[0]) or {}).get("request") != chosen[1]:
                    enrol._end(store, chosen[0])  # the request changed while it was answered: let go
                    say("The request changed while it was being answered; waiting for a new one.")
                else:
                    rid = chosen[0]
                    say(f"Request from {login}/{expected.computer} answered by key; waiting for the computer to "
                        "answer back" + (" (it carries the keys just enrolled; the words window follows)."
                                         if display is not None else
                                         " (no words window: it carries the keys just enrolled)."))
        else:
            request = _read(store, rid)
            if request is None or now > request["expires"]:
                enrol._end(store, rid)
                say("That enrolment request expired before it finished; waiting for a new one.")
                rid = None
            elif _request_path(store, rid, ".proof").exists():
                try:
                    enrol.approve(store, rid, display, clock=clock, confirm=confirm, say=say, expected=expected)
                except SecretStoreError as error:
                    say(f"Not enrolled: {error}.")
                    if enrol._load_pending(store, rid) is None:
                        rid = None
                else:
                    store.open()
                    if enrolled():
                        say(f"{login}/{expected.computer} is enrolled in the team store.")
                        return expected.computer
        if now > deadline:
            raise SecretStoreError(f"no enrolment from {login}/{expected.computer} finished within "
                                   f"{int(wait // 60)} minutes; run add-computer again")
        sleep(poll)
        store.open()


def _admit(store, login: str, groups: list[str], say: Callable[[str], None]) -> None:
    held = groups_of(store, login)
    if held:  # a second computer of a member: their groups stay as they are
        say(f"{login} is already in {', '.join(held)}; their groups are unchanged.")
        return
    team_ops.admit(store, login, groups)
    say(f"Admitted {login} to {', '.join(groups)}.")


def join_team(store, fingerprint: str | None, display: Callable | None = None, *, root: bool = False,
              say: Callable[[str], None] = print, poll: float = POLL, wait: float = WAIT,
              clock: Callable[[], float] = time.time, sleep: Callable[[float], None] = time.sleep) -> list[str]:
    """New member: request enrolment (pinning the trust root by fingerprint at the first open), show
    the four words once the administrator has answered, and wait until this computer is enrolled and
    its person admitted. A request that expires or ends is replaced by a new one. root names the trust root in
    each request (enrol.request root=): only for a request your own other computer checks by key. Returns the groups."""
    display = display or _show(SEND_WORDS, False)
    me = (store.config["person"], store.config["computer"])
    deadline = clock() + wait
    while not _enrolled(store, me):
        try:
            rid = enrol.request(store, fingerprint, clock(), root=root)
        except SecretStoreError:
            if _enrolled(store, me):  # enrolled earlier: request refuses, and the open was made
                break
            raise
        say("Enrolment requested; waiting for the administrator's computer to answer.")
        _follow(store, rid, me, display, say, (poll, deadline, wait), clock, sleep)
    say("This computer is enrolled in the team store; waiting to be admitted to a group.")
    while True:
        groups = groups_of(store, me[0])
        if groups:
            return groups
        _tick(deadline, wait, clock, sleep, poll)
        store.open()


def _enrolled(store, me: tuple[str, str]) -> bool:
    return store.policy is not None and me in store.policy.computers


def _tick(deadline: float, wait: float, clock: Callable, sleep: Callable, poll: float) -> None:
    if clock() > deadline:
        raise SecretStoreError(f"the team enrolment did not finish within {int(wait // 60)} minutes; "
                               "run the setup again")
    sleep(poll)


def _follow(store, rid: str, me: tuple[str, str], display: Callable, say: Callable[[str], None],
            timing: tuple[float, float, float], clock: Callable, sleep: Callable) -> None:
    """Wait on one request until this computer is enrolled, or the request ends or expires."""
    poll, deadline, wait = timing
    request, shown = _read(store, rid), False
    while True:
        _tick(deadline, wait, clock, sleep, poll)
        store.open()
        if _enrolled(store, me):
            return
        now = clock()
        if not _request_path(store, rid).exists() or request is None or now > request["expires"]:
            say("The enrolment request ended without enrolling this computer; making a new one (new words).")
            return
        if not shown and _request_path(store, rid, ".answer").exists():
            enrol.prove(store, rid, display, now)
            shown = True
            say("Send the four words from the window to the administrator; waiting for their approval.")
