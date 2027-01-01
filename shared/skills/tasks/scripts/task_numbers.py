"""The one way to take a task number.

    take(root, author, year)      reserve the next number on the memory's remote and claim it here; what every
                                  command that makes a task calls
    next_id(root, author, year)   what the next number would be, as far as this copy knows; nothing is taken
    claim_id(root, author, year)  a number claimed on this computer only
    claims_folder(root)           the claims folder: one for every session copy of this computer

**Numbers.** A new identifier is TASK-<author>-YYYY-NNNN, the next in that author's one sequence across
every store. It is one more than the highest of: the counter on the memory's remote (task_counter.py),
every record in every reachable store, the record names on `origin` as last fetched, and the claims on this
computer. A legacy TASK-YYYY-NNNN counts toward an author's sequence when its record's `author` is that
author, and, for a record in this brain's memory that has no `author` yet, toward this brain's own sequence:
those records are this brain's, so its new numbers continue from its highest existing one. On `origin`,
where only its name is read, it counts for whoever asks: too high is a gap, too low a duplicate.

**In this order:** the reservation on the remote, the claim on this computer, the record (the caller's). Each
step only adds, so a process that dies after any of them leaves a number nobody has, never one that two
have. The claim is a file named after the identifier, made by an exclusive create in the shared checkout's
/memory/tasks/.claims/, found from any session copy, because Git ignores it and each copy would otherwise
have its own. A claim has to last until its task has reached every other copy, so claims are never removed.

**Without the remote** (no network, no right to push, no remote, `offline`) the claim alone is made, and a
note beginning `number:` says so with the reason: another computer may then take the same number, the
preflight's duplicate check stops the second finish, and `tasks.py renumber` repairs it. A remote that
answers while the number keeps being taken, or whose counter cannot be read, is an error instead.

**The turn** is a lock that lets the processes of one computer reserve one after the other. It is for order,
never for correctness: the remote and the exclusive create decide who has a number.
"""

from __future__ import annotations

import contextlib
import errno
import os
import random
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from pathlib import Path
from typing import Iterator

import task_counter
import task_remote
import task_stores
from task_counter import NoReservation
from task_history import brain_author
from task_records import STORE_FOLDERS, parse_id

CLAIMS = ".claims"
PREFLIGHT_SCRIPTS = Path(__file__).resolve().parents[2] / "repository-preflight" / "scripts"
TAKE_LIMIT = 60           # seconds: one `take`, the wait for the turn included
TURN_WAIT = 20            # the wait for the turn
START_LIMIT = 25          # `origin_start` as a whole
LOCAL_ROOM = 5            # what `origin_start` leaves for ending fetches, reading names and making the commit
CLAIM_TRIES = 1000
FETCHES = 8               # repositories asked at the same moment
BUSY = (errno.EACCES, errno.EAGAIN, errno.EDEADLK)      # another process has the turn
OFFLINE = "--offline was given"                                                             # W5


class NumberRefused(ValueError):
    """No number is taken, and nothing was written."""


@dataclass(frozen=True)
class Taken:
    id: str
    reserved: bool            # True: on the memory's remote; False: on this computer only
    notes: list[str]          # each begins "number: "
    lost: int = 0             # pushes lost to another computer in this reservation


def _tid(author: str, year: int, number: int) -> str:
    if number > task_counter.LAST_NUMBER:
        raise NumberRefused(task_counter.used_up(author, year))
    return f"TASK-{author}-{year}-{number:04d}"


def _check_year(year: int) -> None:
    if not 1000 <= year <= 9999:
        raise NumberRefused(f"year {year} is not four digits")


# ---------------------------------------------------------------- claims on this computer


def _counts(task, author: str, own: str | None) -> bool:
    if task.get("author"):
        return task.get("author") == author
    return own == author and task.store is not None and task.store.kind != "repository"


def _session():
    """session.py of the preflight, which knows the shared checkout (SMART-RULE-0018)."""
    if str(PREFLIGHT_SCRIPTS) not in sys.path:
        sys.path.append(str(PREFLIGHT_SCRIPTS))
    import session
    return session


def claims_place(root: Path) -> tuple[Path, str | None]:
    """Where every session copy of this computer claims its numbers: the shared checkout's memory.

    `session.shared_root` finds it, as for session.py itself. The second value is None, or why a session
    copy claims in its own folder because that checkout could not be made out. A main checkout is the
    shared one itself, and a `root` that is no Git checkout (a trial brain in a folder of another brain,
    whose numbers are not its own) claims in its own memory; neither needs a reason."""
    tasks = root / "memory" / "tasks"
    if not tasks.is_dir():
        raise NumberRefused(f"{tasks} is not there: task numbers are kept only in a brain with its memory")
    own = tasks / CLAIMS
    if not (root / ".git").is_file():
        return own, None
    try:
        shared = _session().shared_root(root)
    except (ImportError, AttributeError) as err:
        return own, f"session.py cannot be used: {err}"
    except OSError as err:
        return own, f"Git could not be started: {err}"
    if shared is None:
        return own, "no shared checkout was found"
    if shared.resolve() == root.resolve():
        return own, "Git did not name it"
    if not (shared / "CONTRACT.md").is_file():
        return own, f"{shared} has no CONTRACT.md"
    if not (shared / "memory" / "tasks").is_dir():
        return own, f"{shared} has no memory/tasks"
    return shared / "memory" / "tasks" / CLAIMS, None


def claims_folder(root: Path) -> Path:
    return claims_place(root)[0]


def _make(claims: Path) -> None:
    claims.mkdir(parents=True, exist_ok=True)
    ignore = claims / ".gitignore"
    if not ignore.exists():
        ignore.write_text("*\n", encoding="utf-8")


def _projects(root: Path) -> list[task_stores.Pointer]:
    """One pointer for each registered repository, by name without regard to case; one that is checked
    out here goes before one that is not."""
    found: dict[str, task_stores.Pointer] = {}
    for pointer in task_stores.pointers(root):
        name = pointer.repository.lower()
        if name not in found or (found[name].checkout is None and pointer.checkout is not None):
            found[name] = pointer
    return [found[name] for name in sorted(found)]


def published_branch(root: Path) -> str:
    """The branch of the memory that every computer shares."""
    try:
        return _session().base_ref(root / "memory").removeprefix("origin/")
    except (ImportError, AttributeError, OSError):
        return "main"


def seen_from_origin(root: Path, author: str, year: int) -> int:
    """The highest number origin is known to hold, without asking it: the counter's mirror, and the names
    of the records on the memory's branch and on every project's store branch, as last fetched."""
    memory = root / "memory"

    def named(checkout: Path, branch: str, under: str = "") -> int:
        return max((task_remote.record_number(path, author, year)
                    for path in task_remote.task_files(checkout, branch, under)), default=0)

    with ThreadPoolExecutor(FETCHES) as pool:
        asked = [pool.submit(task_counter.seen_number, memory, author, year)]
        if (memory / ".git").exists():
            asked.append(pool.submit(named, memory, published_branch(root)))
        for project in _projects(root):
            if project.checkout is not None and (project.checkout / ".git").exists():
                asked.append(pool.submit(named, project.checkout, project.branch, "brain/tasks"))
        return max(answer.result() for answer in asked)


def highest(root: Path, author: str, year: int, claims: Path | None = None, origin: int | None = None) -> int:
    """The highest number this copy knows of; 0 when there is none. `claims` is the claims folder and
    `origin` the answer of `seen_from_origin`, when the caller has them already."""
    _check_year(year)
    shared = claims_folder(root) if claims is None else claims
    try:
        own = brain_author(root)
    except ValueError:
        own = None
    number = seen_from_origin(root, author, year) if origin is None else origin
    for task in task_stores.load_all(root):
        parsed = parse_id(task.tid)
        if not parsed or parsed[1] != year:
            continue
        if parsed[0] == author or (parsed[0] is None and _counts(task, author, own)):
            number = max(number, parsed[2])
    # `load_all` passes over a project whose brain/JOINING.md cannot be read: the names of its records count.
    for project in _projects(root):
        if project.checkout is not None and project.problem:
            for folder in STORE_FOLDERS:
                for path in (project.checkout / "brain" / "tasks" / folder).glob("TASK-*.md"):
                    number = max(number, task_remote.record_number(path.name, author, year))
    # The copy's own folder too: it holds claims made while the shared checkout could not be found.
    for folder in {shared, root / "memory" / "tasks" / CLAIMS}:
        for claim in folder.iterdir() if folder.is_dir() else []:
            parsed = parse_id(claim.name)
            if parsed and parsed[1] == year and (parsed[0] == author or (parsed[0] is None and own == author)):
                number = max(number, parsed[2])
    return number


def next_id(root: Path, author: str, year: int, claims: Path | None = None, origin: int | None = None) -> str:
    """What the next number would be. It only reads, and never uses the network."""
    return _tid(author, year, highest(root, author, year, claims, origin) + 1)


def claim_number(claims: Path, tid: str) -> bool:
    """Claim this identifier by an exclusive create; False when it is taken."""
    try:
        os.close(os.open(claims / tid, os.O_CREAT | os.O_EXCL | os.O_WRONLY))
        return True
    except FileExistsError:
        return False


def claim_id(root: Path, author: str, year: int, above: int = 0, first: int | None = None) -> str:
    """Claim a number on this computer only: `first` when it is free and above `above`, else the next one,
    and never `above` or a lower one. Reading the highest number and then writing would be a race between
    sessions, so the exclusive create decides and is repeated on a clash."""
    _check_year(year)
    claims = claims_folder(root)
    _make(claims)
    origin = seen_from_origin(root, author, year)
    if first is not None and first > above and claim_number(claims, _tid(author, year, first)):
        return _tid(author, year, first)
    for _ in range(CLAIM_TRIES):
        tid = _tid(author, year, max(highest(root, author, year, claims, origin), above) + 1)
        if claim_number(claims, tid):
            return tid
    raise NumberRefused(f"no number could be claimed in {claims} after {CLAIM_TRIES} tries")


# ---------------------------------------------------------------- the turn


def _lock(handle: int) -> None:
    """Lock the first byte or raise OSError at once. The system frees it when this process ends."""
    if os.name == "nt":
        import msvcrt
        os.lseek(handle, 0, os.SEEK_SET)
        msvcrt.locking(handle, msvcrt.LK_NBLCK, 1)
    else:
        import fcntl
        fcntl.flock(handle, fcntl.LOCK_EX | fcntl.LOCK_NB)


def _unlock(handle: int) -> None:
    if os.name == "nt":            # elsewhere closing the file frees it at once
        import msvcrt
        os.lseek(handle, 0, os.SEEK_SET)
        msvcrt.locking(handle, msvcrt.LK_UNLCK, 1)


@contextlib.contextmanager
def turn(claims: Path, wait: float) -> Iterator[bool]:
    """One process of this computer at a time, as an operating-system lock on `<claims>/.turn`. False: the
    wait ran out. The file stays and means nothing. Without locks in the file system nobody waits."""
    end = time.monotonic() + wait
    handle = os.open(claims / ".turn", os.O_RDWR | os.O_CREAT)
    locked = False
    try:
        had = True
        while not locked:
            try:
                _lock(handle)
                locked = True
            except OSError as err:
                if err.errno not in BUSY:
                    break
                if time.monotonic() >= end:
                    had = False
                    break
                time.sleep(random.uniform(0.05, 0.1))
        yield had
    finally:
        if locked:
            _unlock(handle)
        os.close(handle)


# ---------------------------------------------------------------- one number


def origin_start(root: Path, author: str, year: int, deadline: float, notes: list[str]) -> int:
    """Where a counter that is not on the remote has to begin: the highest number origin holds, in the
    memory and in every registered project, fetched now. The memory must answer. A project that cannot be
    read never stops the counter: what this computer holds of it counts, and a note says so."""
    memory, projects = root / "memory", _projects(root)
    branch = published_branch(root)
    now = time.monotonic()
    end = now + min(START_LIMIT, deadline - now - task_counter.PUSH_ROOM - LOCAL_ROOM)

    def fetch(checkout: Path, name: str) -> task_remote.Answer | None:
        left = end - time.monotonic()
        return task_remote.fetch_branch(checkout, name, left) if left > 0 else None

    with ThreadPoolExecutor(FETCHES) as pool:
        of_memory = pool.submit(fetch, memory, branch)
        of_project = {p.node: pool.submit(fetch, p.checkout, p.branch) for p in projects
                      if p.checkout is not None and not p.problem and (p.checkout / ".git").exists()}
    answer = of_memory.result()
    if answer is None:
        raise NoReservation(task_counter.NO_TIME)
    if answer.code != 0 and not task_remote.no_such_ref(answer):      # no branch yet: it holds no numbers
        raise NoReservation(task_counter.why_not(answer))
    for project in projects:
        if project.checkout is None:
            notes.append(f"number: {project.repository} is not checked out here; its numbers were not counted for the "
                         f"start of the {year} counter")
            continue
        why = project.problem
        if not why and project.node not in of_project:
            why = "it is no Git repository"
        elif not why:
            answer = of_project[project.node].result()
            why = "no time was left" if answer is None else task_remote.line(answer) if answer.code != 0 else None
        if why:
            notes.append(f"number: {project.repository} could not be read from its remote ({why}); for the start of "
                         f"the {year} counter, what this computer holds of it was counted")
    return seen_from_origin(root, author, year)


def _claimed_here(memory: Path, tid: str, why: str) -> str:
    """The note for a number that is not reserved. Where no second computer shares the memory, nothing is
    said of one."""
    alone = why in (task_counter.NO_ORIGIN, task_counter.NO_REPOSITORY)
    if why == OFFLINE:
        with contextlib.suppress(NoReservation):
            alone = task_counter.no_remote(memory) is not None
    return f"number: {tid} is claimed on this computer only ({why})." + ("" if alone else (
        " Another computer may take the same number; a finish that stops on it is repaired with: "
        f"python shared/skills/tasks/scripts/tasks.py renumber {tid}"))


def take(root: Path, author: str, year: int, offline: bool = False) -> Taken:
    """One number for one task: reserved on the memory's remote and claimed here, or claimed here alone.

    CounterError and NumberRefused mean that no number was given and nothing may be written."""
    deadline = time.monotonic() + TAKE_LIMIT
    _check_year(year)
    claims, own_folder = claims_place(root)
    _make(claims)                      # a folder that cannot be written stops here, before the reservation
    of_start: list[str] = []
    lost, gone, local = 0, False, None
    with turn(claims, TURN_WAIT) as had_turn:
        try:
            if offline:
                raise NoReservation(OFFLINE)
            while True:
                reserved = task_counter.reserve(
                    root / "memory", author, year, highest(root, author, year, claims),
                    lambda: origin_start(root, author, year, deadline, of_start), deadline)
                lost, gone = lost + reserved.lost, gone or reserved.gone
                tid = _tid(author, year, reserved.number)
                if claim_number(claims, tid):
                    break              # else a copy on the old code took it meanwhile: a gap on the counter
        except task_counter.Overtaken as stopped:
            raise task_counter.Overtaken(TAKE_LIMIT, lost + stopped.lost) from None
        except NoReservation as stopped:
            local = stopped
            lost, gone = lost + stopped.lost, gone or stopped.gone
            tid = claim_id(root, author, year, stopped.above, first=stopped.keep)
    # What concerns this number first, then the counter, then the projects by name.
    notes = []
    if local:
        notes.append(_claimed_here(root / "memory", tid, local.why))
    if own_folder:
        notes.append(f"number: the shared checkout could not be made out ({own_folder}): {tid} is claimed in this "
                     f"copy's own folder, {claims}, which no other copy sees and which goes when this copy is removed")
    if not had_turn:
        notes.append(f"number: the turn on this computer did not come free in {TURN_WAIT:g} s; the number was taken "
                     "without it")
    if gone:
        notes.append(f"number: the counter for {year} was missing on the memory's remote. It is made again from "
                     "origin's records and from what each computer knows, so a number reserved on another computer "
                     "and not yet pushed may be given twice; the preflight finds that, and tasks.py renumber "
                     "repairs it")
    if not local:
        notes += dict.fromkeys(of_start)
    return Taken(tid, local is None, notes, lost)
