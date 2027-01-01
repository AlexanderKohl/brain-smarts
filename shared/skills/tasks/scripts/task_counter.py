"""The counter of task numbers on the memory's remote: one number that nobody else gets.

    reserve(memory, author, year, floor, start, deadline)   the next number, as a push that only one can win
    seen_number(memory, author, year)                       what this computer saw last, without the network

**The counter** is the ref `refs/brain/task-numbers/<author>/<year>` on the memory's `origin`. Each
reservation is one small commit on top of its tip, whose only file, `number`, holds the number. The push is
an ordinary one: never forced, never with a lease, never a deletion. It touches no branch, index or working
file, so it works while other work is open in the copy. `refs/brain-seen/task-numbers/<author>/<year>` is
the local mirror: what this computer saw last. No push ever rests on it.

**Two things make it safe.** Every commit carries a random token; without it two computers could make the
same commit and both be told that they won. And the outcome of a push is read from the ref, never from
Git's words: our commit is the tip or an ancestor of it, and then the number is ours, also when the reply
was lost; or it is not. After a push without an outcome the same commit is pushed again, never a new one,
because the first push may still land.

**A counter that is gone** from the remote is made again above what `start` finds on origin and above
everything this computer knows. A number that another computer had reserved and not pushed may then be given
twice; nothing can know it, the preflight finds it and `tasks.py renumber` repairs it.

`NoReservation` means: claim a number on this computer instead. `CounterError` means: stop.
"""

from __future__ import annotations

import random
import re
import time
import uuid
from pathlib import Path
from typing import Callable, NamedTuple

import task_remote

PUSH_ROOM = 15            # seconds that must be left for a push to begin: the push and the look after it
UNMOVED_TRIES = 3         # pushes of one commit while the counter stands still
UNMOVED_WAITS = (0.2, 0.5)
LAST_NUMBER = 9999
IDENTITY = ("-c", "user.name=brain task numbers", "-c", "user.email=task-numbers@invalid")

NOT_REACHED = "no number could be reserved on the memory's remote: "                        # W1
NOT_ALLOWED = "the memory's remote does not let this computer reserve a number: "           # W2
NO_ORIGIN = "the memory has no remote named origin"                                         # W3
NO_REPOSITORY = "/memory/ is not a Git repository of its own"                               # W4
GIT_FAILED = "git failed here: "                                                            # W7
NO_TIME = "the time ran out before a number could be reserved on the memory's remote"       # W8


class NoReservation(Exception):
    """No number was reserved: claim one on this computer, and say why."""

    def __init__(self, why: str, keep: int | None = None, above: int = 0, lost: int = 0, gone: bool = False) -> None:
        super().__init__(why)
        self.why = why
        self.keep = keep          # a number that is ours if its push landed, and nobody's if it did not
        self.above = above        # this number and those below it may be somebody's
        self.lost = lost
        self.gone = gone


class CounterError(ValueError):
    """No number may be taken at all: nothing is claimed instead."""


class Overtaken(CounterError):
    """Other reservations kept taking the next number until the time ran out."""

    def __init__(self, seconds: float, lost: int) -> None:
        super().__init__(f"no number could be reserved in {seconds:g} s: other reservations took the next one {lost} "
                         "times; no record was written; run the command again")
        self.lost = lost


class Reserved(NamedTuple):
    number: int
    lost: int                     # pushes of this reservation judged "taken"
    gone: bool                    # the counter was missing on the remote, and this computer had seen it


def ref(author: str, year: int) -> str:
    return f"refs/brain/task-numbers/{author}/{year}"


def mirror(author: str, year: int) -> str:
    return f"refs/brain-seen/task-numbers/{author}/{year}"


def used_up(author: str, year: int) -> str:
    return f"the numbers of {author} for {year} end at {LAST_NUMBER}; no record was written"


def why_not(answer: task_remote.Answer) -> str:
    """The reason for a call to the remote that failed."""
    return (NOT_ALLOWED if task_remote.refused(answer) else NOT_REACHED) + task_remote.line(answer)


def no_remote(memory: Path, limit: float | None = None) -> str | None:
    """Why this memory has no remote to reserve on, or None when it has one. `.git` is looked for before
    Git is asked: in a folder without one, `git -C` answers for the repository around it."""
    if not (memory / ".git").exists():
        return NO_REPOSITORY
    answer = task_remote.ask(memory, "remote", "get-url", "origin", limit=limit)
    if answer.code == 2:
        return NO_ORIGIN
    if answer.code != 0:
        raise NoReservation(GIT_FAILED + task_remote.line(answer))
    return None


def _number(text: str) -> int | None:
    found = re.fullmatch(r"[1-9][0-9]{0,3}", text.strip())
    return int(found[0]) if found else None


def seen_number(memory: Path, author: str, year: int) -> int:
    """The number the mirror holds; 0 without a mirror, or when it holds none."""
    if not (memory / ".git").exists():
        return 0
    answer = task_remote.ask(memory, "cat-file", "blob", f"{mirror(author, year)}:number")
    return (_number(answer.out) or 0) if answer.code == 0 else 0


def reserve(memory: Path, author: str, year: int, floor: int, start: Callable[[], int],
            deadline: float) -> Reserved:
    """Reserve the next number above `floor` and above the counter, before `deadline` (time.monotonic()).

    `start` reads where a new counter has to begin. It runs only when the counter is not on the remote,
    and once at most."""
    return _Reservation(memory, author, year, floor, start, deadline).run()


class _Reservation:
    """One reservation under way: what it knows of the counter, and how it would end if it ended now."""

    def __init__(self, memory: Path, author: str, year: int, floor: int, start: Callable[[], int],
                 deadline: float) -> None:
        self.memory, self.author, self.year = memory, author, year
        self.ref, self.mirror = ref(author, year), mirror(author, year)
        self.floor, self.start, self.deadline = floor, start, deadline
        self.began = time.monotonic()
        self.started = False
        self.tip: str | None = None
        self.lost, self.gone = 0, False
        # The end, if it came now: the reason, or `taken`; and what may be claimed on this computer.
        self.why, self.taken = NO_TIME, False
        self.keep: int | None = None
        self.above = floor

    # ------------------------------------------------------------ time, and how it ends

    def left(self) -> float:
        return self.deadline - time.monotonic()

    def limit(self, most: float) -> float:
        """Never longer than the time left; with none left the call is not made."""
        left = self.left()
        if left <= 0:
            raise self.out_of_time()
        return min(most, left)

    def standing(self, why: str, keep: int | None, above: int) -> None:
        self.why, self.taken, self.keep, self.above = why, False, keep, above

    def give_up(self, why: str) -> NoReservation:
        return NoReservation(why, self.keep, self.above, self.lost, self.gone)

    def out_of_time(self) -> Exception:
        """The last push decides: taken, without an outcome, or none yet."""
        return Overtaken(round(self.deadline - self.began), self.lost) if self.taken else self.give_up(self.why)

    def need_room(self) -> None:
        if self.left() < PUSH_ROOM:
            raise self.out_of_time()

    def wait(self, seconds: float) -> None:
        time.sleep(max(0.0, min(seconds, self.left())))

    # ------------------------------------------------------------ local Git

    def local(self, *args: str, stdin: str | None = None, codes: tuple[int, ...] = (0,)) -> task_remote.Answer:
        """A local call that ends with one of `codes`; anything else ends the reservation."""
        answer = task_remote.ask(self.memory, *args, stdin=stdin, limit=self.limit(task_remote.LOCAL_LIMIT))
        if answer.code in codes:
            return answer
        if answer.code is None and self.left() <= 0:
            raise self.out_of_time()
        raise self.give_up(GIT_FAILED + task_remote.line(answer))

    def seen(self) -> str | None:
        """The commit the mirror names."""
        return self.local("rev-parse", "--verify", "--quiet", self.mirror, codes=(0, 1)).out.strip() or None

    def number_of_tip(self) -> int:
        if self.tip is None:
            return 0
        text = self.local("cat-file", "blob", f"{self.tip}:number", codes=(0, 128)).out      # 128: no such file
        number = _number(text)
        if number is None:
            held = " ".join(text.split())[:40] or "nothing"
            raise CounterError(f'the counter {self.ref} cannot be read: its file "number" holds {held}; no record was '
                               "written")
        return number

    def commit(self, number: int) -> str:
        blob = self.local("hash-object", "-w", "--stdin", stdin=f"{number}\n").out.strip()
        tree = self.local("mktree", stdin=f"100644 blob {blob}\tnumber\n").out.strip()
        parent = ["-p", self.tip] if self.tip else []
        return self.local(*IDENTITY, "commit-tree", tree, *parent, "-m", f"number {number}",
                          "-m", f"token {uuid.uuid4().hex}").out.strip()

    # ------------------------------------------------------------ the remote

    def look(self, most: float) -> str | None:
        """The counter's tip on the remote now; None when it has none."""
        answer = task_remote.fetch(self.memory, self.ref, self.mirror, self.limit(most))
        if answer.code == 0:
            return self.seen()
        if task_remote.no_such_ref(answer):
            return None
        raise self.give_up(why_not(answer))

    def push(self, commit: str) -> tuple[str | None, str, task_remote.Answer]:
        """(flag, summary, answer); the flag is None when Git gave no line for our ref."""
        answer = task_remote.ask(self.memory, "push", "--porcelain", "--no-follow-tags", "--recurse-submodules=no",
                                 "origin", f"{commit}:{self.ref}", limit=self.limit(task_remote.CALL_LIMIT))
        for text in answer.out.splitlines():
            found = re.match(r"([ *=!])\t[^\t]*:(\S+)\t(.*)$", text)
            if found and found[2] == self.ref:
                return found[1], found[3].strip(), answer
        return None, "", answer

    def begin(self) -> None:
        """The counter is not on the remote: raise the floor to where a new one has to begin."""
        if not self.started:
            try:
                self.floor = max(self.floor, self.start())
            except NoReservation as stopped:
                raise self.give_up(stopped.why) from None
            self.started = True

    # ------------------------------------------------------------ the reservation

    def run(self) -> Reserved:
        try:
            none = no_remote(self.memory, self.limit(task_remote.LOCAL_LIMIT))
        except NoReservation as stopped:
            raise self.give_up(stopped.why) from None
        if none:
            raise self.give_up(none)
        seen_before = self.seen() is not None
        self.tip = self.look(task_remote.CALL_LIMIT)
        if self.tip is None:
            self.gone = seen_before
            self.begin()
            self.standing(NO_TIME, None, self.floor)
        while True:
            at = self.number_of_tip()
            number = max(at, self.floor) + 1
            if number > LAST_NUMBER:
                raise CounterError(used_up(self.author, self.year))
            self.need_room()
            if self.won(number, at, self.commit(number)):
                return Reserved(number, self.lost, self.gone)

    def won(self, number: int, at: int, commit: str) -> bool:
        """Push until it is known whose the number is. When it is not ours, `tip` and `floor` say where the
        next one begins. `at` is the number of the tip."""
        for attempt in range(1, UNMOVED_TRIES + 1):
            self.need_room()
            flag, summary, answer = self.push(commit)
            if flag in ("*", " ", "="):
                if self.left() > 0:        # a mirror that is not set costs nothing but a later fetch
                    task_remote.ask(self.memory, "update-ref", self.mirror, commit,
                                    limit=self.limit(task_remote.LOCAL_LIMIT))
                return self.made_again(number, commit) if flag == "*" and self.tip else True

            # Not said to be ours. Until the ref has been read: with `!` somebody may have the number; with
            # no line it is ours if the push landed.
            if flag:
                self.standing(NOT_REACHED + summary, None, number)
            else:
                self.standing(why_not(answer), number, self.floor)
            tip = self.look(task_remote.REREAD_LIMIT if answer.code is None else task_remote.CALL_LIMIT)
            if tip == self.tip:
                not_allowed = bool(flag) or task_remote.refused(answer)
                if not_allowed:
                    self.standing(NOT_ALLOWED + (summary or task_remote.line(answer)), None, at)
                if attempt == UNMOVED_TRIES or task_remote.refused(answer):
                    raise self.give_up(self.why)
                self.wait(UNMOVED_WAITS[min(attempt, len(UNMOVED_WAITS)) - 1])
                continue
            if tip is None:
                self.gone, self.tip, self.floor = True, None, max(self.floor, at)
                self.standing(NO_TIME, None, self.floor)
                self.begin()
                self.above = self.floor
                return False
            if self.local("merge-base", "--is-ancestor", commit, tip, codes=(0, 1)).code == 0:
                return True                # the reply was lost
            self.tip, self.taken, self.keep, self.above = tip, True, None, number
            self.lost += 1
            self.wait(random.uniform(0, min(0.05 * 2 ** self.lost, 2)))
            return False
        raise self.give_up(self.why)       # only with UNMOVED_TRIES below 1

    def made_again(self, number: int, commit: str) -> bool:
        """Our push made a counter that was there a moment ago. The number is ours only above what origin
        holds; else the next one is worked out on top of our commit."""
        self.gone = True
        self.standing(NO_TIME, None, number)
        self.begin()
        if number > self.floor:
            return True
        self.tip, self.above = commit, self.floor
        return False
