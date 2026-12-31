"""Both ends of a team enrolment, waited for, so that nobody copies a request id between computers.

invite_member (an administrator's computer) waits for a request from one login, answers it, shows
the four words, with the login and the computer, for comparison with the words the new member
sends by hand (for a person who already exists, inside the Allow window of enrol.approve, card
CARD-20261212-090217), enrols the computer and admits a new person to their first groups. join_team (the new member's computer) writes the request,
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

# The new computer's lines (the rehearsal of stage 1): each one plain sentence saying the one thing to do there.
REQUESTED = "This computer has asked to join; leave this window open until it says it is done."
SEND_AFTER = "Send the four words in the window to the administrator who invited you; this window then waits."
OWN_AFTER = "Check that your other computer shows the same four words, then press \"They match\" there."
WAIT_FOR_GROUP = "This computer is in; leave this window open until the administrator adds you to a group."
# What happened to a request, truthfully on every path (card CARD-20261211-054345, C4). ANSWERED is said only where
# no words window is shown (after_words None); the suffix NEW_WORDS only where one is.
ANSWERED = "Your other computer answered the request by key; waiting for it to approve."
ENDED_UNANSWERED = "The enrolment request ended before any computer answered it; making a new one."
ENDED_ANSWERED = "The enrolment request ended after it was answered, before it was approved; making a new one."
NEW_WORDS = " It will show new words."

# Card CARD-20261212-090217, C5 and C11: the invitation's join id, the words' origin, an existing person.
NO_JOIN_ID = ("A request from {login} came without this invitation's join id (an older brain-vault join or "
              "setup_store.py --join); following it with the words window as before.")
WINDOW_OPEN = "The words window is open for {login}/{computer}: compare it with {source}."
SEND_SOURCE = "the four words {login} sends you"
OWN_SOURCE = "the four words on your new computer's screen"
KEEPS = "{login} keeps the templates and shares they have; an invitation never widens an existing person's access."
NO_TEMPLATE_YET = ("{login} already has a computer here and is in no template. This waits for their new computer's "
                   "request; if instead their first invitation stopped before the admission, finish it with "
                   "brain_secrets.py team-admit --login {login} --group G.")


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
                 newer_than: int | None = None, expected: enrol.Expected | None = None,
                 join_id: str | None = None, without_root: bool = False) -> tuple[str, str] | None:
    """The newest request from login that is well formed, unexpired and not yet answered: its id and
    the hash of the request as checked here, which the answer and the approval are then bound to.
    computer, when given, takes only that computer's requests; newer_than only those expiring later;
    expected only those carrying exactly its computer, keys and trust root (plan 8, finding 3: filtered
    before any answer, and checked again by enrol.approve); join_id only those carrying that join id; without_root
    skips the requests that name a trust root (an own computer's by-key request belongs to add-computer)."""
    folder = store.clone / "requests"
    found = []
    for path in folder.glob("*.json") if folder.is_dir() else []:
        rid = path.name[:-len(".json")]
        if not enrol._ID.fullmatch(rid) or _request_path(store, rid, ".answer").exists():
            continue  # an answer or proof file, or a request already answered
        request = _read(store, rid)
        if not isinstance(request, dict) or not isinstance(request.get("login"), str) \
                or request["login"].casefold() != login.casefold():
            continue  # GitHub logins ignore case (review 1, L5); the request carries GitHub's own spelling
        if computer is not None and request.get("computer") != computer:
            continue  # the request switch follows one computer only (plan finding 3)
        if expected is not None and not expected.matches(request):
            continue  # another computer's or another key's request is never answered on the silent path
        if join_id is not None and request.get(enrol.JOIN) != join_id:
            continue
        if without_root and enrol.ROOT in request:
            continue
        if newer_than is not None and not (isinstance(request.get("expires"), int) and request["expires"] > newer_than):
            continue
        try:
            enrol.check_request(request, store.policy.repository, now)
        except SecretStoreError:
            continue
        found.append((request["expires"], rid, object_hash(request)))
    return max(found)[1:] if found else None


def _spelled(names, login: str) -> str:
    """The spelling of login among names when one of them differs from it in case only, else login."""
    return next((name for name in sorted(names) if name.casefold() == login.casefold()), login)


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
                  allow: Callable[[list[str], list[str] | None, str | None], bool] | None = None,
                  say: Callable[[str], None] = print, poll: float = POLL, wait: float = WAIT,
                  clock: Callable[[], float] = time.time, sleep: Callable[[float], None] = time.sleep,
                  intro: str | None = None, join_id: str | None = None, source: str = SEND_SOURCE,
                  grants: Any = None) -> str:
    """Administrator: wait for login's request, answer it, compare words, enrol, admit. Returns the
    computer that was enrolled. A request that expires or ends on mismatches is let go, and the next
    request from the same login is taken up. allow is passed to enrol.approve, which opens the Allow window
    through it when the person already has a computer (card CARD-20261212-090217, C3); a cancellation it
    raises (a BaseException, not a SecretStoreError) is not caught here and ends the invitation.
    A newer unanswered request of the same login and the same computer replaces the one followed: the
    old one is ended and the new one answered; an open window closes (still_open) and the
    comparison starts again with fresh words, never counted as a mismatch. Another computer's request
    is ignored while one is followed (plan finding 3; design 10, finding 5). intro, only when display is None:
    the body of this skill's own words window in place of CHECK_WORDS (own_computer.add_computer's team reach).
    A request naming a trust root is never taken here. join_id (the invitation line's, C5): a request carrying it
    is preferred; a request without any join id is taken when none carries it, with NO_JOIN_ID said once. source
    names where the words to compare come from (C11). In a team store a person who already exists is never
    admitted to anything here (KEEPS); the existing-person shortcut runs only for an older caller (join_id None).
    grants (invitation.Grants): only a request carrying join_id is taken, the window and the one commit are enrol.approve's
    with grants, nobody is admitted here, and a refusal ends the invitation (enrol.Refused)."""
    store.open()
    check_can_invite(store, groups)
    login = _spelled(store.policy.doc["people"], login)  # the store's spelling of a person it names (L5)
    unadmitted = sorted(store.policy.doc["people"].get(login, {}).get("computers", {}))
    if unadmitted and not groups_of(store, login) and grants is None:
        if join_id is None:  # an earlier run stopped between enrolment and admission (older callers only)
            say(f"{login} has an enrolled computer but no group yet; admitting them now.")
            _admit(store, login, groups, say)
            return unadmitted[0]
        say(NO_TEMPLATE_YET.format(login=login))
    deadline, pulled = clock() + wait, [clock()]
    followed: dict[str, Any] = {"rid": None, "computer": None, "expires": None}

    def newer(now: float) -> tuple[str, str] | None:
        """A newer unanswered request of the same login and the same computer as the one followed."""
        if followed["rid"] is None:
            return None
        return open_request(store, login, now, computer=followed["computer"], newer_than=followed["expires"],
                            join_id=join_id if grants is not None else None, without_root=True)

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

    display = display or _show(intro or CHECK_WORDS, True, still_open=lambda: not replaced())

    told: list[bool] = []

    def choose(now: float, computer: str | None) -> tuple[str, str] | None:
        if join_id is None:
            return open_request(store, login, now, computer=computer, without_root=True)
        chosen = open_request(store, login, now, computer=computer, join_id=join_id, without_root=True)
        if chosen is not None or grants is not None:
            return chosen
        chosen = open_request(store, login, now, computer=computer, without_root=True)
        if chosen is None or enrol.JOIN in (_read(store, chosen[0]) or {}):
            return None  # only a request without any join id is followed in its place (C10)
        if not told:
            say(NO_JOIN_ID.format(login=login))
            told.append(True)
        return chosen

    def take(now: float, computer: str | None = None) -> None:
        chosen = choose(now, computer)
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
                say(WINDOW_OPEN.format(login=login, computer=request.get("computer"),
                                       source=source.format(login=login)))
                # Review 1, L2: new or existing is decided at approval time, against the policy just pulled, never
                # when the invitation started: a person who became existing while it waited is shown the Allow
                # window, which names no group, so they are admitted to nothing.
                person = request["login"]
                existed = person in store.policy.doc["people"]
                try:
                    enrol.approve(store, rid, display, clock=clock, say=say, replaced=replaced, allow=allow, grants=grants)
                except enrol.Replaced:
                    switch(clock())
                except enrol.Refused:
                    if grants is not None:
                        raise
                    say(f"Not enrolled: {enrol.REFUSED}.\nWaiting for a new request from {login}.")
                    followed.update(rid=None, computer=None, expires=None)
                except SecretStoreError as error:
                    say(f"Not enrolled: {error}.")
                    if grants is not None:
                        if grants.landed():
                            return request["computer"]
                        grants.check(store.policy.doc)  # what was offered can no longer be given: no new request mends that
                    if enrol._load_pending(store, rid) is None:  # the attempt has ended
                        say(f"Waiting for a new request from {login}.")
                        followed.update(rid=None, computer=None, expires=None)
                else:
                    computer = request["computer"]
                    say(f"{person}/{computer} is enrolled.")
                    # Also existing when the policy enrol.approve committed to names another computer of theirs.
                    if grants is not None:
                        return computer
                    others = set(store.policy.doc["people"].get(person, {}).get("computers", {})) - {computer}
                    if store.team and (existed or others):  # an invitation never widens an existing person's access (C5)
                        say(KEEPS.format(login=person))
                    else:
                        _admit(store, person, groups, say)
                    return computer
        if now > deadline:
            raise SecretStoreError(f"no enrolment from {login} finished within {int(wait // 60)} minutes; "
                                   "run the invitation again")
        sleep(poll)
        store.open()
        pulled[0] = clock()


def enrol_expected(store, login: str, expected: enrol.Expected, *, display: Callable | None = None,
                   allow: Callable[[list[str], list[str] | None, str | None], bool] | None = None,
                   say: Callable[[str], None] = print, informed: bool = False, poll: float = POLL, wait: float = WAIT,
                   clock: Callable[[], float] = time.time, sleep: Callable[[float], None] = time.sleep) -> str:
    """The approver's own second computer in the team store (plan 8, finding 4): wait for login's request
    that carries exactly the expected computer, keys and trust root, answer it, and approve it without a
    words window (enrol.approve expected=); the Allow window (allow, card CARD-20261212-090217) opens unless
    informed is True, which only own_computer.add_computer sets, in the same call in which its own words window
    showed the reach and was pressed. Apart from invite_member: no
    group admission, no existing-person shortcut, and the computer is returned only after the policy names it
    with the expected keys. The approver must be an administrator of this store (finding 5). display, when
    given, puts the words into that window in addition to the key check (stage 1 review, finding 1), never instead."""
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
                    enrol.approve(store, rid, display, clock=clock, say=say, expected=expected,
                                  informed=informed, allow=allow)
                except enrol.Refused:  # the person at this computer said no: the run ends here (X16)
                    raise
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
        # A personal store's one group is not something its person chose: name it only in a team store.
        say(f"{login} is already in {', '.join(held)}; nothing more to do for them." if store.team else
            "Your computers all read the same entries; nothing more to do here.")
        return
    team_ops.admit(store, login, groups)
    say(f"Admitted {login} to {', '.join(groups)}.")


def join_team(store, fingerprint: str | None, display: Callable | None = None, *, root: bool = False,
              after_words: str | None = SEND_AFTER, join_id: str | None = None, first_group: bool = True,
              say: Callable[[str], None] = print, poll: float = POLL, wait: float = WAIT,
              clock: Callable[[], float] = time.time, sleep: Callable[[float], None] = time.sleep) -> list[str]:
    """New member: request enrolment (pinning the trust root by fingerprint at the first open), show
    the four words once the administrator has answered, and wait until this computer is enrolled and,
    for a new person, admitted. A request that expires or ends is replaced by a new one, and the line says whether
    it was ever answered (ENDED_ANSWERED or ENDED_UNANSWERED, with NEW_WORDS only where a words window is shown).
    root names the trust root in each request (enrol.request root=): only for a request your own other computer
    checks by key. after_words is the line said once the words are shown (None where no window is shown: then
    ANSWERED is said when the answer comes). join_id, the invitation line's, is carried by every request made here,
    a renewed one included (enrol.request join=). Returns the groups.

    A person the policy already names with another computer is finished once this computer is enrolled: no
    approver admits them to a group then (invite_member leaves their groups as they are, enrol_expected admits
    none), so an administrator in no group returns no group rather than waiting for ever (the rehearsal of stage
    1). Only a person whose one computer this is waits for their first group. first_group False (the one-line join, whose
    invitation may give single logins alone): nobody waits here; the relay step that follows ends once everything is given."""
    display = display or _show(SEND_WORDS, False)
    me = (store.config["person"], store.config["computer"])
    deadline = clock() + wait
    while not _enrolled(store, me):
        try:
            rid = enrol.request(store, fingerprint, clock(), root=root, join=join_id)
        except SecretStoreError:
            if _enrolled(store, me):  # enrolled earlier: request refuses, and the open was made
                break
            raise
        say(REQUESTED)
        _follow(store, rid, me, display, say, (poll, deadline, wait), clock, sleep, after_words)
    said = False
    while True:
        groups = groups_of(store, me[0])
        if groups or not first_group or set(store.policy.doc["people"].get(me[0], {}).get("computers", {})) - {me[1]}:
            return groups
        if not said:
            say(WAIT_FOR_GROUP)
            said = True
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
            timing: tuple[float, float, float], clock: Callable, sleep: Callable,
            after_words: str | None = SEND_AFTER) -> None:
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
            # Truthful on every path (card C4): was it ever answered, seen earlier or present now?
            answered = shown or _request_path(store, rid, ".answer").exists()
            ended = ENDED_ANSWERED if answered else ENDED_UNANSWERED
            say(ended + (NEW_WORDS if after_words is not None else ""))
            return
        if not shown and _request_path(store, rid, ".answer").exists():
            enrol.prove(store, rid, display, now)
            shown = True
            if after_words is None:  # the own silent path only (setup_store.join_own by key)
                say(ANSWERED)
            elif after_words:
                say(after_words)
