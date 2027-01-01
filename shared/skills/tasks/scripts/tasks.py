"""Task stores of the brain (see /shared/skills/tasks/SKILL.md, CONTRACT §9).

Commands:
    review   tasks that need attention today, across every reachable store
    check    record and store checks of every store, or one (`--store LABEL`)
    next-id  reserve the next TASK-<author>-YYYY-NNNN number on the memory's remote and claim it here
             (task_numbers.py); `--look` only shows it, reserving nothing
    reminders  one line per reminder that has come due (sync.py and the session start print it); exit 0
    new      one task per project, each in its project's store (task_new.py), and its board
    remind   a reminder for the owner: a scheduled task with `reminder: true` due on a day; with
             `--repeat-days N` a repeating one in recurring/ (task_reminders.py)
    done     complete a task: status, History, move to completed/; a repeating task is re-armed
             unless `--final`
    do-now   ask for a task now: priority high, status ready (unless in progress), History
    note     a History entry; `--run JOB` records a scheduled run; `--private` writes the
             companion file in memory instead of the record
    edit     change allowed fields, with a History entry naming each `key: old -> new`
    claim    a team thread takes a card: in_progress, claimed_by and claimed_at (task_claims.py)
    release  the thread lets it go: claimed_by and claimed_at cleared, ready (task_claims.py)
    claims   the cards other brains hold in shared repositories, live then lapsed
    state    regenerate STATE.md of every store, or one
    migrate  the move of tasks into node and repository stores (task_migrate.py)
    renumber a new reserved number for a task that has not been pushed, when its number was given
             twice; every other mention of the old number is listed (task_renumber.py)

`--tasks` names the owner store (default /memory/tasks); the brain above it is searched for
every other store (task_stores.py). A task is found in whichever store holds it. Every change
names this brain's author in its History entry and sets `updated` to the same timestamp
(task_history.py); a repository store is fetched first and refused when it is behind, on another
branch or unmerged (task_git.py; `--offline` only after the owner agrees). Each store's STATE.md
is generated (task_state.py). Commits stay with the conductor; in a repository they follow that
repository's Git rules (CONTRACT §16.3). Standard library only.

`complete`, `do_now` and `add_note` are also the functions the owner board applies the owner's
saved task actions through, so a task changes one way only.

Git Bash on Windows rewrites an argument that starts with `/` into a Windows path, so
`--project /memory/...` would arrive as `C:/Program Files/Git/memory/...`. `new` refuses such a
value; run the command with `MSYS_NO_PATHCONV=1` in front.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from datetime import date, timedelta
from pathlib import Path

import task_claims
import task_migrate
import task_numbers
import task_reminders
import task_remote
import task_renumber
import task_stores
from task_check import REQUIRED, Report, check  # noqa: F401  (Report, REQUIRED: re-exported)
from task_git import WriteRefused
from task_history import AUTHOR_RE, author_name, brain_author, owner_now  # noqa: F401  (owner_now: re-exported)
from task_new import (NEW_STATUSES, MSYS_HINT, claim_id, create, looks_path_converted,  # noqa: F401
                      next_id, schedule_job)
from task_private import add_private
from task_records import (DATE_RE, FOLDER_STATUSES, ID_RE, Task, load_tasks, parse_front_matter,  # noqa: F401
                          parse_id)
from task_write import brain_root, change, decode_image, locate, regenerate, stamp  # noqa: F401
from state_table import review

DEFAULT_STORE = "/memory/tasks"
BOARD_SCRIPT = Path(__file__).resolve().parents[2] / "owner-board" / "scripts" / "task_board.py"  # a core sibling
EDITABLE = ("depends_on", "due", "next_review", "owner", "priority", "related_tasks", "schedule", "skill_refs",
            "status", "team", "waiting_on")
LIST_FIELDS = ("depends_on", "related_tasks", "skill_refs")
NOT_EDITABLE = {"id": "an identifier never changes", "author": "the author never changes",
                "created": "the creation time never changes",
                "project_refs": "a change of project is a change of store: `tasks.py migrate`"}


def resolve_store(store: str | None, cwd: Path) -> Path:
    candidate = store or DEFAULT_STORE
    path = Path(candidate)
    if path.is_absolute() and path.exists():
        return path
    root = brain_root(cwd) or brain_root(Path(__file__).resolve().parent)
    if candidate.startswith("/") and root is not None:
        return root / candidate.lstrip("/")
    return (cwd / candidate).resolve()


def find_task(store: Path, tid: str) -> Task:
    """A task in any store of the brain that holds this owner store."""
    return locate(store, tid)[1]


# ---------------------------------------------------------------- done, do-now, note, edit


def complete(store: Path, tid: str, note: str | None = None, shots: list[str] | None = None,
             now: str | None = None, shot_stamp: str | None = None, offline: bool = False,
             final: bool = False) -> tuple[Path, list[str]]:
    """Mark a task completed: status, a History entry with the note, the record moved to its
    store's completed/, a claim on it cleared, STATE.md regenerated.

    A task with `repeat_days` is re-armed instead, unless `final`: it stays in its folder,
    status scheduled, `next_review` the day of completion plus `repeat_days`, a claim cleared, and
    the History entry `done; next on <date>`. A `repeat_days` that is not a positive whole number
    is refused before anything is written."""
    root, task = locate(store, tid)
    if task.folder == "completed":
        raise ValueError(f"{tid} is already {task.get('status') or 'completed'}")
    days = None if final else task_reminders.repeat_days(task)   # ValueError: the record is unchanged
    if days is not None:
        at, notes = stamp(root, now)
        following = (date.fromisoformat(at[:10]) + timedelta(days=days)).isoformat()
        fields = dict(task_claims.cleared(task), status="scheduled", next_review=following)
        path, said = change(root, task, fields, f"done; next on {following}", note=note, shots=shots,
                            shot_stamp=shot_stamp, now=at, offline=offline)
        return path, notes + [f"done {tid}; next on {following}: {path}"] + said
    fields = dict(task_claims.cleared(task), status="completed")
    path, said = change(root, task, fields, "done (completed)", note=note, shots=shots, shot_stamp=shot_stamp,
                        folder="completed", now=now, offline=offline)
    return path, [f"completed {tid}: {path}"] + said


def do_now(store: Path, tid: str, note: str | None = None, shots: list[str] | None = None,
           now: str | None = None, shot_stamp: str | None = None, offline: bool = False) -> tuple[Path, list[str]]:
    """Ask for a task now: priority high; status ready unless already in progress (an inbox task
    moves to open/); a History entry with the note."""
    root, task = locate(store, tid)
    if task.folder == "completed":
        raise ValueError(f"{tid} is already {task.get('status') or 'completed'}; reopen it by hand")
    status = "in_progress" if task.get("status") == "in_progress" else "ready"
    fields: dict = {"priority": "high", "status": status}
    if status != "in_progress":
        fields.update(task_claims.cleared(task))   # a card that is not in progress is held by nobody
    folder = "recurring" if task.folder == "recurring" else "open"
    path, said = change(root, task, fields, f"asked for now (priority high, {status})", note=note, shots=shots,
                        shot_stamp=shot_stamp, folder=folder, now=now, offline=offline)
    return path, [f"do now {tid}: {path}"] + said


def add_note(store: Path, tid: str, note: str | None = None, shots: list[str] | None = None,
             now: str | None = None, shot_stamp: str | None = None, offline: bool = False,
             run: str | None = None, private: bool = False) -> tuple[Path, list[str]]:
    """A History entry with the note (and screenshots); `run` records the outcome of a scheduled
    run (P11); `private` appends to the companion file in memory and leaves the record alone."""
    root, task = locate(store, tid)
    text = (note or "").strip()
    if private:
        if not text:
            raise ValueError(f"{tid}: an empty private note")
        if task.store is None or task.store.kind != "repository":
            raise ValueError(f"{tid} is in memory, which is already private; add an ordinary note")
        at, said = stamp(root, now)
        path = add_private(root, tid, task.store.label, brain_author(root), at, "private note", lines=[text])
        return path, said + [f"private note on {tid}: {path} (the record is unchanged)"]
    if run:
        if not text:
            raise ValueError(f"{tid}: a run needs --note with its outcome")
        job = schedule_job(task.get("schedule"))
        path, said = change(root, task, {}, f"run of `{run}`: {text}", now=now, offline=offline)
        if job != run:
            said.append(f"warning: {tid} schedules {job or 'no job'}, not {run}")
        return path, [f"run of {run} on {tid}: {path}"] + said
    if not text and not any(decode_image(s) for s in shots or []):
        raise ValueError(f"{tid}: an empty note")
    path, said = change(root, task, {}, "note", note=note, shots=shots, shot_stamp=shot_stamp, now=now,
                        offline=offline)
    return path, [f"note on {tid}: {path}"] + said


def _edit_value(key: str, value: str):
    if key in LIST_FIELDS:
        return [v.strip() for v in value.split(",") if v.strip()]
    return None if value.strip() in ("", "null") else value.strip()


def edit(store: Path, tid: str, sets: list[str], why: str, now: str | None = None,
         offline: bool = False) -> tuple[Path, list[str]]:
    """Change allowed fields; the History entry lists each `key: old -> new` and the reason."""
    if not (why or "").strip():
        raise ValueError("edit needs --note with the reason")
    changes: dict = {}
    for item in sets:
        key, sep, value = item.partition("=")
        key = key.strip()
        if not sep:
            raise ValueError(f"--set {item}: write key=value")
        if key in NOT_EDITABLE:
            raise ValueError(f"--set {key}: {NOT_EDITABLE[key]}")
        if key not in EDITABLE:
            raise ValueError(f"--set {key}: not an editable field ({', '.join(EDITABLE)})")
        changes[key] = _edit_value(key, value)
    root, task = locate(store, tid)
    if "status" in changes and changes["status"] not in FOLDER_STATUSES[task.folder]:
        raise ValueError(f"status {changes['status']} does not belong in {task.folder}/; use done, do-now or "
                         "claim to move a task between folders")
    for key in ("due", "next_review"):
        if changes.get(key) and not DATE_RE.match(changes[key]):
            raise ValueError(f"{key} {changes[key]} is not a date")
    if "schedule" in changes and changes["schedule"] and schedule_job(changes["schedule"]) is None:
        raise ValueError(f"schedule {changes['schedule']!r} is not \"<app> | <job> | <cadence>\"")
    if "team" in changes and changes["team"]:
        changes["team"] = task_claims.check_team(changes["team"])

    def shown(value) -> str:
        if isinstance(value, list):
            return "[" + ", ".join(value) + "]"
        return "null" if value in (None, "") else str(value)

    what = "edit: " + "; ".join(f"{k}: {shown(task.meta.get(k))} -> {shown(v)}" for k, v in sorted(changes.items()))
    path, said = change(root, task, changes, what, note=why, now=now, offline=offline)
    return path, [f"edited {tid}: {path}"] + said


def remind(root: Path, title: str, on: str, repeat_days: int | None = None, project: str | None = None,
           next_action: str | None = None, waiting_on: str | None = None, now: str | None = None,
           offline: bool = False, update_state: bool = True) -> tuple[str, Path, list[str]]:
    """A reminder for the owner, through the one path that creates tasks (`create`): status
    scheduled, `reminder: true`, `next_review` the day it is due; recurring/ with `repeat_days`.
    Returns the identifier, the path and what was said."""
    if not DATE_RE.match(on or "") or len(on) != 10:
        raise ValueError(f"--on {on} is not a date YYYY-MM-DD")
    paths, said = create(root, title, status="scheduled", projects=[project] if project else [],
                         next_review=on, waiting_on=waiting_on, next_action=next_action, now=now,
                         offline=offline, update_state=update_state, reminder=True, repeat_days=repeat_days)
    meta = parse_front_matter(paths[0].read_text(encoding="utf-8")) or {}
    return str(meta.get("id") or paths[0].stem), paths[0], said


ACTIONS = {"done": complete, "do_now": do_now, "note": add_note}
BOARD_LIMIT = 60      # seconds for one command of the owner board; read at each call


def run_board(command: list[str]) -> tuple[bool, list[str]]:
    """Run one command of the owner board: whether it ended with exit code 0, and its lines that hold text.
    A command still running after BOARD_LIMIT seconds has its process tree ended and counts as failed."""
    limit = BOARD_LIMIT
    done = task_remote._run(command, dict(os.environ), None, limit)     # ends the whole tree at the limit
    if done.code is None:
        return False, [f"no answer in {limit:g} s"]
    lines = [line for line in (done.out + done.err).splitlines() if line.strip()]
    return done.code == 0, lines or ([] if done.code == 0 else [f"exit {done.code}"])


def refresh_board(path: Path, store: Path) -> list[str]:
    """Regenerate the owner board that shows the task, when the owner board is set up.

    Runs the owner-board skill's own script, so the routing lives in one place. Without that
    skill, or without its configuration, the task still stands and this says what to run.
    """
    root = brain_root(store)
    if not BOARD_SCRIPT.is_file() or root is None:
        return ["board: the owner-board skill is not installed; nothing to refresh"]
    ok, lines = run_board([sys.executable, str(BOARD_SCRIPT), "--root", str(root), "--no-fetch", "build", "--for",
                           str(path)])
    if ok:
        return ["board: " + line for line in lines]
    return ["board: not refreshed (" + "; ".join(lines) + ")",
            f"board: after fixing it, run python {BOARD_SCRIPT.as_posix()} build --for {path.name}"]


# ---------------------------------------------------------------- CLI


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--tasks", help="the owner store (repository-root or absolute; default /memory/tasks)")
    parser.add_argument("--json", action="store_true", help="machine-readable output")
    parser.add_argument("--offline", action="store_true",
                        help="ask no remote: write a repository store without fetching it, and claim a task number "
                             "on this computer only; only after the owner agrees")
    sub = parser.add_subparsers(dest="command", required=True)
    r = sub.add_parser("review", help="tasks that need attention")
    r.add_argument("--today", help="YYYY-MM-DD, default the local date")
    r.add_argument("--horizon", type=int, default=7, help="days ahead for deadlines (default 7)")
    r.add_argument("--all", action="store_true", help="also tasks in repositories that other brains own")
    m = sub.add_parser("reminders", help="one line per reminder that has come due; always exits 0")
    m.add_argument("--today", help="YYYY-MM-DD, default the local date")
    m.add_argument("--json", action="store_true", default=argparse.SUPPRESS, help="machine-readable output")
    w = sub.add_parser("remind", help="a reminder for the owner, due on a day (repeating with --repeat-days)")
    w.add_argument("--title", required=True, help="what the owner is to be reminded of, in his words")
    w.add_argument("--on", required=True, metavar="YYYY-MM-DD", help="the day it is due")
    w.add_argument("--repeat-days", type=int, metavar="N", help="repeat every N days: recurring/, re-armed by done")
    w.add_argument("--project", metavar="NODE", help="a project reference such as /memory/projects/<node> "
                                                    "(Git Bash: put MSYS_NO_PATHCONV=1 in front)")
    w.add_argument("--next-action", help="text for the Next action section")
    w.add_argument("--waiting-on", help="who or what is expected to move it")
    w.add_argument("--now", help="the creation timestamp, ISO 8601 with offset; default now")
    w.add_argument("--no-board", action="store_true", help="do not refresh the owner board")
    for name, text in (("check", "validate task records and stores"), ("state", "regenerate STATE.md")):
        s = sub.add_parser(name, help=text)
        s.add_argument("--store", metavar="LABEL", help="one store, as `check` names it")
    sub.add_parser("claims", help="cards other brains hold in shared repositories (a claim lasts 6 hours)")
    n = sub.add_parser("next-id", help="reserve the next task number on the memory's remote and print it")
    n.add_argument("--year", type=int, help="default the year on the owner's clock")
    n.add_argument("--author", help="default this brain's author name")
    n.add_argument("--look", action="store_true", help="only show the next number: reserve and write nothing")
    c = sub.add_parser("new", help="create one task per project and show it on its board")
    c.add_argument("--title", required=True, help="the outcome or next action, in the owner's words")
    c.add_argument("--status", default="inbox", choices=NEW_STATUSES, help="default inbox (captured, not yet processed)")
    c.add_argument("--priority", default="normal", help="default normal")
    c.add_argument("--project", action="append", default=[], metavar="NODE",
                   help="a project reference such as /memory/projects/<node>, repeatable: one task per project, "
                        "each in its node's store (Git Bash: put MSYS_NO_PATHCONV=1 in front)")
    c.add_argument("--private", action="store_true", help="a pointer node's private store instead of its repository")
    c.add_argument("--skill", action="append", default=[], metavar="SKILL", help="a skill_refs entry, repeatable")
    c.add_argument("--due", help="YYYY-MM-DD, only for a real deadline")
    c.add_argument("--next-review", help="YYYY-MM-DD; required for waiting and scheduled")
    c.add_argument("--waiting-on", help="who or what is expected to move it; required for waiting")
    c.add_argument("--schedule", help='"<app> | <job> | <cadence>" when an app or the system runs work for it')
    c.add_argument("--team", metavar="LABEL", help="the team thread that works the card: a short lowercase label")
    c.add_argument("--owner", help="default the template's owner, else owner_short_name in /memory/OWNER.md")
    c.add_argument("--slug", help="file name after the id; default from the title")
    c.add_argument("--outcome", help="text for the Outcome section")
    c.add_argument("--next-action", help="text for the Next action section")
    c.add_argument("--now", help="the creation timestamp, ISO 8601 with offset; default now")
    c.add_argument("--no-state", action="store_true", help="do not regenerate STATE.md")
    c.add_argument("--no-board", action="store_true", help="do not refresh the owner board")
    for name, text in (("done", "complete a task and move it to completed/"),
                       ("do-now", "ask for a task now: priority high, status ready unless in progress"),
                       ("note", "add a note to a task's History"),
                       ("edit", "change allowed fields, with the reason"),
                       ("claim", "a team thread takes a card: in_progress, claimed_by, claimed_at"),
                       ("release", "the thread lets a card go: claim cleared, status ready")):
        a = sub.add_parser(name, help=text)
        a.add_argument("task", help="the task id")
        a.add_argument("--note", required=name in ("note", "edit"), help="kept verbatim in History")
        a.add_argument("--now", help="the timestamp, ISO 8601 with offset; default now")
        a.add_argument("--no-board", action="store_true", help="do not refresh the owner board")
        if name == "done":
            a.add_argument("--final", action="store_true", help="complete a repeating task for good")
        if name == "note":
            a.add_argument("--run", metavar="JOB", help="record the outcome of a run of this scheduled job")
            a.add_argument("--private", action="store_true", help="the companion file in memory, not the record")
        if name == "edit":
            a.add_argument("--set", action="append", default=[], required=True, metavar="KEY=VALUE",
                           help="repeatable; list fields take comma-separated values")
        if name == "claim":
            a.add_argument("--by", required=True, metavar="SESSION NAME", help="the session taking the card")
            a.add_argument("--team", metavar="LABEL", help="also set the card's team: a short lowercase label")
    task_migrate.add_parser(sub)
    task_renumber.add_parser(sub)
    return parser


def _say(args, paths: list[Path], said: list[str]) -> None:
    if args.json:
        print(json.dumps({"path": paths[0].as_posix() if paths else None, "paths": [p.as_posix() for p in paths],
                          "notes": said}, indent=2))
    else:
        print("\n".join(said))


def _rows(root: Path, today: date, horizon: int, everyone: bool = False) -> tuple[list[dict], list]:
    """The review's rows of this brain's tasks (every brain's with `everyone`), and the stores not read."""
    own = brain_author(root) if not everyone else None
    tasks = [t for t in task_stores.load_all(root)
             if everyone or t.store.kind != "repository" or author_name(t.get("owner") or "") == own]
    return review(tasks, today, horizon), task_stores.unreachable(root)


def _review(args, root: Path) -> int:
    today = date.fromisoformat(args.today) if args.today else date.today()
    rows, missing = _rows(root, today, args.horizon, args.all)
    if args.json:
        print(json.dumps(rows, indent=2))
        for store in missing:      # stderr, so the JSON on stdout keeps one shape
            print(f"Not read: {store.label} ({store.reason})", file=sys.stderr)
        return 0
    due, rows = task_reminders.split(rows, today)
    print(f"Reminders for the owner ({len(due)})\n")
    print("\n".join(task_reminders.entry(row) for row in due) or "- none due")
    print(f"\nTask review {today.isoformat()} (deadlines within {args.horizon} days)\n")
    print("| Task | Status | Priority | Why | Waiting on | Title | Store |")
    print("|---|---|---|---|---|---|---|")
    for row in rows:
        cells = [row["id"], row["status"], row["priority"], "; ".join(row["reasons"]),
                 row["waiting_on"] or "-", row["title"], row["store"]]
        print("| " + " | ".join(cell.replace("|", "/") for cell in cells) + " |")
    print(f"\n{len(rows)} task(s) need attention")
    print(f"{len(due)} reminder(s) due")
    for store in missing:
        print(f"Not read: {store.label} ({store.reason})")
    return 0


def reminders(store: Path, today: date | None = None) -> dict:
    """The reminders that have come due, and a line for each store that could not be read.

    Never raises: whatever stops the read becomes one `reminder: could not be read (...)` line,
    and the reminders read before it still count. `lines` is exactly what the text form prints."""
    found: list[dict] = []
    not_read: list[str] = []
    try:
        root = brain_root(store) if store.is_dir() else None
        if root is None:
            raise LookupError(f"task store not found: {store}")
        rows, missing = _rows(root, today or date.today(), 0)
        found = task_reminders.split(rows, today or date.today())[0]
        not_read = [f"{s.label}: {s.reason}" for s in missing]
    except Exception as err:  # noqa: BLE001 – a reminder read never fails its caller (interface 5)
        not_read.append(str(err).strip(chr(39)) or type(err).__name__)
    for row in found:
        row["line"] = task_reminders.line(row)
        row["entry"] = task_reminders.entry(row)
    lines = [row["line"] for row in found] + [task_reminders.unreadable(r) for r in not_read]
    return {"reminders": found, "not_read": not_read, "lines": lines}


def _reminders(args, store: Path) -> int:
    try:
        today = date.fromisoformat(args.today) if args.today else None
    except ValueError:
        today = None
    result = reminders(store, today)
    if args.today and today is None:
        result["not_read"].append(f"--today {args.today} is not a date")
        result["lines"].append(task_reminders.unreadable(result["not_read"][-1]))
    if getattr(args, "json", False):
        print(json.dumps(result, indent=2, ensure_ascii=False))
    elif result["lines"]:
        print("\n".join(result["lines"]))
    return 0


def main(argv: list[str] | None = None, cwd: Path | None = None) -> int:
    args = _parser().parse_args(argv)
    store = resolve_store(args.tasks, cwd or Path.cwd())
    if args.command == "reminders":     # always exits 0, naming what it could not read (interface 5)
        return _reminders(args, store)
    root = brain_root(store) if store.exists() else None
    if not store.is_dir() or root is None:
        hint = f" ({MSYS_HINT})" if args.tasks and looks_path_converted(args.tasks) else ""
        print(f"ERROR: task store not found: {store}{hint}")
        return 2
    try:
        return _run(args, store, root)
    except (LookupError, ValueError, WriteRefused, OSError) as err:
        print(f"ERROR: {str(err).strip(chr(39))}")
        return 1


def _run(args, store: Path, root: Path) -> int:
    if args.command == "review":
        return _review(args, root)
    if args.command == "migrate":
        return task_migrate.run(args, root)
    if args.command == "claims":
        lines = task_claims.held_by_others(root)
        print(json.dumps(lines, indent=2) if args.json else "\n".join(lines or ["no card is held by another brain"]))
        return 0
    if args.command == "new":
        paths, said = create(root, args.title, status=args.status, priority=args.priority, projects=args.project,
                             skills=args.skill, due=args.due, next_review=args.next_review,
                             waiting_on=args.waiting_on, owner=args.owner, slug=args.slug, outcome=args.outcome,
                             next_action=args.next_action, now=args.now, update_state=not args.no_state,
                             team=args.team, private=args.private, schedule=args.schedule, offline=args.offline)
        if not args.no_board:
            for path in paths:
                said += refresh_board(path, store)
        _say(args, paths, said)
        return 0
    if args.command == "remind":
        tid, path, said = remind(root, args.title, args.on, repeat_days=args.repeat_days, project=args.project,
                                 next_action=args.next_action, waiting_on=args.waiting_on, now=args.now,
                                 offline=args.offline)
        if not args.no_board:
            said += refresh_board(path, store)
        if args.json:
            print(json.dumps({"id": tid, "path": path.as_posix(), "notes": said}, indent=2))
        else:
            print("\n".join([tid] + said))    # the identifier on its own line, for the agent's reply
        return 0
    if args.command in ("done", "do-now", "note", "edit", "claim", "release"):
        common = {"now": args.now, "offline": args.offline}
        if args.command == "claim":
            path, said = task_claims.claim(store, args.task, args.by, team=args.team, note=args.note, **common)
        elif args.command == "release":
            path, said = task_claims.release(store, args.task, note=args.note, **common)
        elif args.command == "edit":
            path, said = edit(store, args.task, args.set, args.note, **common)
        elif args.command == "note":
            path, said = add_note(store, args.task, note=args.note, run=args.run, private=args.private, **common)
        elif args.command == "done":
            path, said = complete(store, args.task, note=args.note, final=args.final, **common)
        else:
            path, said = ACTIONS[args.command.replace("-", "_")](store, args.task, note=args.note, **common)
        if not args.no_board and not (args.command == "note" and args.private):
            said += refresh_board(path, store)
        _say(args, [path], said)
        return 0
    if args.command == "state":
        chosen = [task_stores.store_by_label(root, args.store)] if args.store else task_stores.stores(root)
        said = []
        for each in chosen:
            if each.reachable and each.path.is_dir():
                said += regenerate(each) or [f"STATE.md: {each.label} already matches its records"]
            elif not each.reachable:
                said.append(f"STATE.md: {each.label} not read ({each.reason})")
        _say(args, [], said)
        return 0
    if args.command == "renumber":
        path, said = task_renumber.renumber(root, args.task, file=args.file, note=args.note, now=args.now,
                                            offline=args.offline, dry_run=args.dry_run)
        if not args.dry_run and said[-1].startswith("next: "):        # M47 stays the last line
            said[-1:-1] = task_renumber.rebuild(root, path, args.task, run_board, args.no_board)
        elif not args.dry_run:
            said += task_renumber.rebuild(root, path, args.task, run_board, args.no_board)
        _say(args, [path], said)
        return 0
    if args.command == "check":
        report = check(root, args.store)
        if args.json:
            print(json.dumps({"errors": report.errors, "warnings": report.warnings}, indent=2))
        else:
            for line in report.errors:
                print(f"ERROR: {line}")
            for line in report.warnings:
                print(f"WARN: {line}")
            print(f"{'FAIL' if report.errors else 'PASS'}: {len(report.errors)} error(s), "
                  f"{len(report.warnings)} warning(s)")
        return 1 if report.errors else 0
    author = author_name(args.author) if args.author else brain_author(root)
    if not AUTHOR_RE.match(author):
        raise ValueError(f"--author {args.author!r} gives no author name")
    year = args.year or int(stamp(root, None)[0][:4])     # the year of a record made now
    if args.look:
        tid = next_id(root, author, year)
        if args.json:
            print(json.dumps({"id": tid, "reserved": False, "lost": 0, "notes": []}, indent=2))
        else:
            print(f"{tid} (not reserved: what the next task would take, as far as this copy knows; next-id without "
                  "--look reserves it)")
        return 0
    taken = task_numbers.take(root, author, year, args.offline)
    if args.json:
        print(json.dumps({"id": taken.id, "reserved": taken.reserved, "lost": taken.lost, "notes": taken.notes},
                         indent=2))
        return 0
    print(taken.id)
    for note in taken.notes:
        print(note, file=sys.stderr)
    return 0


if __name__ == "__main__":
    sys.exit(main())
