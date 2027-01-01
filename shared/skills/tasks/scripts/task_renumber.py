"""`tasks.py renumber`: a new reserved number for a task that has not been pushed.

    renumber(root, old, ...)           the record's file name, `id` and one History entry; its own file name
                                       where other files name it; its companion; STATE.md; the list of the rest
    board_commands(root, path, old)    the commands that rebuild every page that may still show the old number

A number can be given twice when it was claimed without the memory's remote, or by a computer still on
old code; the preflight's duplicate check stops the finish that brings the second record. The published
record keeps its number: **published** is a record when the memory's published branch, or the store branch of
any reachable repository store, holds a record file of the same identifier and the same `created`, there or at
the merge base of HEAD with it. A file there that cannot be read counts as published.

**It changes what is certain and lists the rest.** Certain are the chosen record's file name, its `id` and
one entry; mentions of its own old file name; its companion; the stores' STATE.md; the boards. What another
sentence or field means by the old number only the agent knows: each such line is listed (`look at:`) with a
hint, in the files that differ from the published branch as last fetched. No other record is ever written.

**In this order:** the new record is written first and the old file stays, so a run that stops leaves a mark:
the same command again finishes it (a second run) without taking a number. Nothing is staged or committed,
and a merge in progress is left as it is. The number comes from `task_numbers.take`, nowhere else.
"""

from __future__ import annotations

import os
import re
import shlex
import subprocess
import sys
from dataclasses import dataclass, field
from pathlib import Path

import task_counter
import task_numbers
import task_remote
import task_stores
from task_git import conflicted, ready_to_write
from task_history import ENTRY_RE, apply_change, brain_author, entries
from task_private import companion_path
from task_records import STORE_FOLDERS, Task, parse_front_matter, parse_id, write_atomic
from task_write import refuse_memory_paths, regenerate, stamp

BOARD_SCRIPTS = Path(__file__).resolve().parents[2] / "owner-board" / "scripts"    # a core sibling
TEXT_TYPES = (".md", ".json", ".yaml", ".yml", ".txt", ".csv")
GENERATED = frozenset({"status.html", "state.json", "repository-manifest.json"})
UNKNOWN = "NEW-NUMBER"       # stands for the new identifier where none is taken (a dry run): never written

ENTRY, FIELD = "a History entry, which stays", "a reference field: see which task this record means"
PUBLISHED, ONLY_HERE = "the same line is published", "only here"
NOT_LOOKED_AT = ("Stage and commit in each repository named above, tell whoever was told {old}, and finish again if a "
                 "finish stopped on it. Not looked at: files equal to origin, anything outside the memory and the "
                 "brain/ folders, other file types, commit messages, /temp/")


def add_parser(sub) -> None:
    r = sub.add_parser("renumber", help="give a task that has not been pushed a new reserved number (its file, id, "
                                        "History, private notes, STATE.md and boards); the rest is listed")
    r.add_argument("task", help="the identifier used twice")
    r.add_argument("--file", metavar="PATH", help="the record to renumber, when more than one here is not on origin")
    r.add_argument("--note", help="kept verbatim in the record's History entry")
    r.add_argument("--dry-run", action="store_true", help="say what would be done; take no number, write nothing")
    r.add_argument("--now", help="the timestamp, ISO 8601 with offset; default now")
    r.add_argument("--no-board", action="store_true", help="do not rebuild the boards; each command is named")


# ---------------------------------------------------------------- the repositories and what origin holds


@dataclass
class Repo:
    name: str                 # "memory", or the repository's name
    top: Path                 # the working tree
    branch: str               # the published branch, or the store branch
    under: str = ""           # "brain/" for a project repository
    _trees: dict = field(default_factory=dict)

    @property
    def git(self) -> bool:
        return (self.top / ".git").exists()

    @property
    def ref(self) -> str:
        return f"refs/remotes/origin/{self.branch}"

    def ask(self, *args: str) -> task_remote.Answer:
        return task_remote.ask(self.top, *args)

    def versions(self, merging: bool = False) -> list[tuple[str, str]]:
        """(revision, how a person reads it): origin's branch as last fetched, its merge base with HEAD, and,
        with `merging`, MERGE_HEAD."""
        if not self.git or self.ask("rev-parse", "-q", "--verify", self.ref + "^{commit}").code != 0:
            return []
        found = [(self.ref, f"origin/{self.branch}")]
        base = self.ask("merge-base", "HEAD", self.ref)
        if base.code == 0 and base.out.strip():
            found.append((base.out.strip(), f"merge base {base.out.strip()[:10]}"))
        if merging:
            head = self.ask("rev-parse", "-q", "--verify", "MERGE_HEAD")
            if head.code == 0 and head.out.strip():
                found.append((head.out.strip(), "MERGE_HEAD"))
        return found

    def tree(self, revision: str) -> list[str]:
        if revision not in self._trees:
            answer = self.ask("ls-tree", "-r", "--name-only", "-z", revision, *([self.under] if self.under else []))
            self._trees[revision] = [p for p in answer.out.split("\0") if p] if answer.code == 0 else []
        return self._trees[revision]

    def differing(self) -> list[Path]:
        """The text files that differ from origin's branch as last fetched, committed or not; without that
        ref, or without Git, every text file."""
        base = self.top / self.under if self.under else self.top
        if self.git and self.ask("rev-parse", "-q", "--verify", self.ref + "^{commit}").code == 0:
            names = self.ask("diff", "--name-only", "-z", self.ref).out.split("\0")
            names += self.ask("ls-files", "-z", "--others", "--exclude-standard").out.split("\0")
            paths = {self.top / n for n in names if n and (not self.under or n.startswith(self.under))}
        elif base.is_dir():
            paths = {Path(folder) / name for folder, dirs, files in os.walk(base)
                     for name in files if ".git" not in Path(folder).relative_to(self.top).parts}
        else:
            paths = set()
        return sorted(p for p in paths if p.suffix.lower() in TEXT_TYPES and p.is_file())

    def published_lines(self, old: str) -> set[str]:
        lines: set[str] = set()
        for revision, _ in self.versions(merging=True):
            answer = self.ask("grep", "-h", "-F", "-e", old, revision, "--", *([self.under] if self.under else []))
            lines.update(line.rstrip("\r") for line in answer.out.split("\n") if line)
        return lines

    def holds(self, path: Path) -> bool:
        try:
            inside = path.resolve().relative_to(self.top.resolve()).as_posix()
        except ValueError:
            return False
        return not self.under or inside.startswith(self.under)


def _repos(root: Path) -> list[Repo]:
    """The memory first, then every reachable repository store."""
    found = [Repo("memory", root / "memory", task_numbers.published_branch(root))]
    for store in task_stores.stores(root):
        if store.kind == "repository" and store.reachable and store.checkout is not None:
            found.append(Repo(store.repository or "", store.checkout, store.branch or "main", "brain/"))
    return found


def _names(tid: str) -> re.Pattern:
    """A mention of the identifier, not of a longer one."""
    return re.compile(rf"(?<![A-Za-z0-9]){re.escape(tid)}(?!\d)")


def _of(name: str, tid: str) -> bool:
    return name == f"{tid}.md" or (name.startswith(f"{tid}-") and name.endswith(".md"))


class Origin:
    """What the published branches hold, read once: the record files of one identifier, with their `created`."""

    def __init__(self, repos: list[Repo]) -> None:
        self.repos = repos
        self._found: dict[str, list[tuple[str, str | None]]] = {}

    def copies(self, tid: str) -> list[tuple[str, str | None]]:
        if tid not in self._found:
            found = []
            for repo in self.repos:
                for revision, label in repo.versions():
                    for path in repo.tree(revision):
                        if task_remote.RECORD_RE.search(path) and _of(path.rsplit("/", 1)[-1], tid):
                            text = repo.ask("cat-file", "blob", f"{revision}:{path}")
                            meta = parse_front_matter(text.out) if text.code == 0 else None
                            created = str(meta.get("created") or "") if meta else None
                            found.append((f"{repo.name}, {label}:{path}", created))
            self._found[tid] = found
        return self._found[tid]

    def published(self, task: Task) -> str | None:
        """Where the record stands on origin, or None when it is this computer's own."""
        for where, created in self.copies(task.tid):
            if created is None or created == task.get("created"):
                return where
        return None


def _fetch(root: Path, repos: list[Repo], old: str) -> None:
    """The memory, and each repository with a record of the old number, fetched now (M34)."""
    for repo in repos:
        if repo.name != "memory":
            folders = [repo.top / "brain" / "tasks" / f for f in STORE_FOLDERS]
            if not repo.git or not any(_of(p.name, old) for f in folders if f.is_dir() for p in f.iterdir()):
                continue
        answer = task_remote.fetch_branch(repo.top, repo.branch, task_numbers.START_LIMIT)
        if answer.code != 0 and not task_remote.no_such_ref(answer):
            raise ValueError(f"{old}: whether it is on origin cannot be checked ({repo.name}: {task_remote.line(answer)}); "
                             "try again when that repository can be read, or, with the owner's agreement, give "
                             "--offline before the command to judge by what was last fetched")


# ---------------------------------------------------------------- which record


def _renumbered(task: Task, old: str) -> bool:
    try:
        text = task.path.read_text(encoding="utf-8")
    except (OSError, UnicodeDecodeError):
        return False
    if f"renumbered from {old} to {task.tid}" not in text:
        return False
    return any(e.author and e.what == f"renumbered from {old} to {task.tid}" for e in entries(text))


def _after_number(task: Task) -> str:
    return task.path.name[len(task.tid):]


@dataclass
class Choice:
    record: Task | None = None                    # the record to renumber
    left_over: Task | None = None                 # an earlier run's old file: a second run
    renumbered: list[Task] = field(default_factory=list)   # M48: renumbered already, nothing of its own left


def _choose(root: Path, old: str, origin: Origin, file: str | None) -> tuple[Choice, list[Task]]:
    everything = task_stores.load_all(root)
    records = [t for t in everything if t.tid == old]
    done = [t for t in everything if t.tid != old and _renumbered(t, old) and not origin.published(t)]
    left_overs = {id(t): r for t in records for r in done
                  if r.get("created") == t.get("created") and _after_number(r) == _after_number(t)}

    def published(task: Task) -> ValueError:
        return ValueError(f"{old} is on origin ({origin.published(task)}) and keeps its number; only a task that has "
                          "not been pushed gets a new one")

    if file is not None:
        named = [t for t in records if t.path.resolve() == Path(file).resolve()]
        if not named:
            raise ValueError(f"--file {file} is no record of {old}")
        if id(named[0]) in left_overs:
            return Choice(record=left_overs[id(named[0])], left_over=named[0]), records
        if origin.published(named[0]):
            raise published(named[0])
        return Choice(record=named[0]), records
    own = [t for t in records if not origin.published(t) and id(t) not in left_overs]
    if len(own) == 1:
        return Choice(record=own[0]), records
    if own:
        raise ValueError(f"{old}: more than one record here is not on origin: "
                         f"{', '.join(str(t.path) for t in own)}; name the one to renumber with --file")
    left = [t for t in records if id(t) in left_overs]
    if left:
        return Choice(record=left_overs[id(left[0])], left_over=left[0]), records
    if done:
        return Choice(renumbered=done), records
    if records:
        raise published(records[0])
    missing = task_stores.unreachable(root)
    tail = ("; not read: " + ", ".join(f"{s.label} ({s.reason})" for s in missing)) if missing else ""
    raise LookupError(f"no task {old} in any reachable store{tail}")


# ---------------------------------------------------------------- what is written


@dataclass
class Plan:
    """Every file the run writes (text) or removes (None), and what it says."""
    files: dict[Path, str | None] = field(default_factory=dict)
    changed: list[str] = field(default_factory=list)       # M42
    left: list[str] = field(default_factory=list)          # M45, M50
    companion_from: Path | None = None
    keep_old: bool = False


def _swap(text: str, pattern: re.Pattern, new: str) -> tuple[str, list[int]]:
    """The text with each mention replaced, and the numbers of the lines that changed."""
    lines, numbers = text.split("\n"), []
    for n, line in enumerate(lines):
        swapped = pattern.sub(new, line)
        if swapped != line:
            lines[n] = swapped
            numbers.append(n + 1)
    return "\n".join(lines), numbers


def _stem(task_path: Path, old: str) -> tuple[re.Pattern, str]:
    """A mention of the record's own file name (`<OLD>-<slug>`), and what follows the number in it."""
    stem = task_path.stem
    return re.compile(rf"(?<![A-Za-z0-9-]){re.escape(stem)}(?![A-Za-z0-9-])"), stem[len(old):]


def _is_record(path: Path, store_paths: set[Path]) -> bool:
    return path.parent.name in STORE_FOLDERS and path.parent.parent.resolve() in store_paths


def _generated(path: Path, repo: Repo, store_paths: set[Path]) -> bool:
    inside = path.resolve().relative_to(repo.top.resolve()).as_posix()
    parts = inside.split("/")
    return (path.name in GENERATED or "raw" in parts or "/tasks/migrations/" in f"/{inside}"
            or (repo.name == "memory" and parts[0] == "boards")
            or (path.name == "STATE.md" and path.parent.resolve() in store_paths))


def _companion_text(text: str, old: str, new: str) -> str:
    """The companion under the new number: its `id`, `title`, `task`, heading and opening sentence."""
    names, out, front = _names(old), [], 0
    for line in text.split("\n"):
        front += line == "---"
        if (front == 1 and line.startswith(("id:", "title:", "task:"))) or line.startswith(
                ("# Private notes – ", "The owner's private notes about `")):
            line = names.sub(new, line)
        out.append(line)
    return "\n".join(out)


def _companion(root: Path, plan: Plan, old: str, new: str, record: Task, records: list[Task],
               left_over: Task | None, origin: Origin) -> None:
    """Step 3: the private notes under the new number, or left with the reason (M45)."""
    path = companion_path(root, old)
    if not path.is_file():
        return
    text = path.read_text(encoding="utf-8")
    store = str((parse_front_matter(text) or {}).get("store") or "")
    target = companion_path(root, new)
    moved = _companion_text(text, old, new)
    memory = origin.repos[0]
    inside = path.relative_to(memory.top).as_posix()
    others = [t for t in records if t is not record and t is not left_over and t.store is not None
              and t.store.label == store]
    why = None
    if any(inside in memory.tree(revision) for revision, _ in memory.versions()):
        why = "on origin"
    elif record.store is None or store != record.store.label:
        why = f"for the store {store}"
    elif others:
        why = f"{others[0].path} has the number too"
    elif target.is_file() and target.read_text(encoding="utf-8") != moved:
        why = f"{target} exists already with other content"
    if why:
        plan.left.append(f"left: the private notes {path} ({why}); move this task's entries by hand")
        return
    plan.companion_from = path
    plan.files[path] = None
    if not target.is_file():
        plan.files[target] = moved


def _conflict(path: Path, text: str) -> None:
    if conflicted(text):
        raise ValueError(f"{path} has a Git conflict marker: resolve it first; nothing was changed")


def _plan(root: Path, old: str, new: str, choice: Choice, records: list[Task], origin: Origin, note: str | None,
          at: str, author: str, dry_run: bool) -> tuple[Plan, Path, Path]:
    """Steps 2 to 5 as files: what each would hold. Returns the plan, the new record's path and the path under
    which its lines are shown (the old one in a dry run of a first run)."""
    plan, record = Plan(), choice.record
    store_paths = {s.path.resolve() for s in task_stores.stores(root)}
    pattern, after = _stem(choice.left_over.path if choice.left_over else record.path, old)
    if choice.left_over:
        new_path = shown = record.path
        old_path = choice.left_over.path
        old_text = old_path.read_text(encoding="utf-8")
        _conflict(old_path, old_text)
        new_text = record.path.read_text(encoding="utf-8")
        _conflict(record.path, new_text)              # M37 for the record an earlier run wrote, too
        have = {(e.at, e.author, e.what) for e in entries(new_text)}
        plan.keep_old = any((e.at, e.author, e.what) not in have for e in entries(old_text))
    else:
        old_path = record.path
        original = old_path.read_text(encoding="utf-8")
        _conflict(old_path, original)
        text = apply_change(original, {"id": new}, f"renumbered from {old} to {new}", author, at, note)
        text, numbers = _swap(text, pattern, new + after)
        new_path = old_path.parent / f"{new}{after}.md"
        shown = old_path if dry_run else new_path
        plan.files[new_path] = text
        plan.changed += [f"{shown} line {n}" for n in numbers]
    if plan.keep_old:
        plan.left.append(f"left: {old_path} holds History entries that {new_path} lacks; move them by hand, then "
                         "remove the old file")
    else:
        plan.files[old_path] = None
    _companion(root, plan, old, new, record, records, choice.left_over, origin)
    companion = companion_path(root, old)
    if companion.is_file():
        _conflict(companion, companion.read_text(encoding="utf-8"))
    # Step 4: the record's own file name, in the memory and in the record's own repository.
    for repo in origin.repos:
        if repo.name != "memory" and not repo.holds(old_path):
            continue
        for path in repo.differing():
            if (path in plan.files or path == companion or _is_record(path, store_paths)
                    or _generated(path, repo, store_paths)):
                continue
            try:
                text = path.read_text(encoding="utf-8")
            except (OSError, UnicodeDecodeError):
                continue
            swapped, numbers = _swap(text, pattern, new + after)
            if numbers:
                _conflict(path, text)
                plan.files[path] = swapped
                plan.changed += [f"{path} line {n}" for n in numbers]
    return plan, new_path, shown


def _hint(path: Path, lines: list[str], n: int, old: str, published: set[str]) -> str:
    line = lines[n]
    heading = next((lines[k] for k in range(n, -1, -1) if lines[k].startswith("## ")), "")
    if heading.rstrip() == "## History":
        return ENTRY
    tid = re.escape(old)
    if (re.fullmatch(rf"\s*(?:-\s+|[\w-]+:\s*)['\"]?{tid}['\"]?\s*", line)
            or re.match(rf"\s*(?:related_tasks|depends_on):\s*\[.*{tid}", line)):
        return FIELD
    if line.rstrip("\r") in published:
        return PUBLISHED
    return ONLY_HERE


def _look_at(root: Path, old: str, new: str, plan: Plan, new_path: Path, shown: Path, records: list[Task],
             record: Task, origin: Origin) -> list[str]:
    """M43: every other mention of the old number in the files that differ from origin."""
    store_paths = {s.path.resolve() for s in task_stores.stores(root)}
    skip = {t.path.resolve() for t in records if t is not record}
    companion = companion_path(root, old)
    if companion.is_file() and plan.companion_from is None:
        store = str((parse_front_matter(companion.read_text(encoding="utf-8")) or {}).get("store") or "")
        if record.store is None or store != record.store.label:
            skip.add(companion.resolve())          # the companion of another record of the old number
    names, own_entry = _names(old), f"renumbered from {old} to {new}"
    said = []
    for repo in origin.repos:
        published = None
        candidates = set(repo.differing()) | {p for p, text in plan.files.items() if text is not None and repo.holds(p)}
        for path in sorted(candidates):
            text = plan.files.get(path, "")
            if path in plan.files and text is None:
                continue
            if path.resolve() in skip or _generated(path, repo, store_paths):
                continue
            if path not in plan.files:
                try:
                    text = path.read_text(encoding="utf-8")
                except (OSError, UnicodeDecodeError):
                    continue
            if not names.search(text):
                continue
            mine = path == new_path
            lines = text.split("\n")
            for n, line in enumerate(lines):
                if not names.search(line):
                    continue
                found = ENTRY_RE.match(line)
                if mine and found and found.group("what").startswith(own_entry):
                    continue
                if published is None:
                    published = repo.published_lines(old)
                where = shown if mine else path
                said.append(f"look at: {where} line {n + 1} names {old} ({_hint(path, lines, n, old, published)})")
    return said


def _apply(plan: Plan) -> None:
    """New files first, then removals: a run that stops leaves the old file as its mark."""
    for path, text in plan.files.items():
        if text is not None:
            write_atomic(path, text)
    for path, text in plan.files.items():
        if text is None and path.exists():
            path.unlink()


def _store_of(root: Path, path: Path):
    for store in task_stores.stores(root):
        if store.path.resolve() in path.resolve().parents:
            return store
    return task_stores.owner_store(root)


# ---------------------------------------------------------------- the command


def renumber(root: Path, old: str, file: str | None = None, note: str | None = None, now: str | None = None,
             offline: bool = False, dry_run: bool = False) -> tuple[Path, list[str]]:
    """Give the chosen record of `old` a new reserved number, or finish an earlier run. Returns the record's
    path and what to print; the boards (step 6) are the caller's, and M47 stays its last line."""
    author = brain_author(root)
    parsed = parse_id(old)
    if not parsed or parsed[0] != author:
        raise ValueError(f"{old} does not carry this brain's author, {author}, and is not renumbered here")
    try:
        missing = task_counter.no_remote(root / "memory")
    except task_counter.NoReservation as stopped:
        raise ValueError(f"{old}: {stopped.why}") from None
    if missing:
        raise ValueError(f"{old}: the memory is no Git repository with a remote named origin, so what is on origin "
                         "cannot be known; nothing was changed")
    repos = _repos(root)
    if not offline:
        _fetch(root, repos, old)
    origin = Origin(repos)
    choice, records = _choose(root, old, origin, file)
    if choice.renumbered:
        said = [f"{old} was renumbered here already: it is {t.tid} in {t.path}; nothing was "
                + ("written" if dry_run else "changed but what is generated") for t in choice.renumbered]
        if not dry_run:
            for store in {t.store.label: t.store for t in choice.renumbered if t.store}.values():
                said += regenerate(store)
        return choice.renumbered[0].path, said
    record = choice.record
    at, notes = stamp(root, now)
    new = record.tid if choice.left_over else UNKNOWN
    plan, new_path, shown = _plan(root, old, new, choice, records, origin, note, at, author, dry_run)
    store = record.store or task_stores.owner_store(root)
    notes += ready_to_write(store, offline=offline, record=record.path)   # on a second run, the new record
    if not choice.left_over:
        refuse_memory_paths(store, plan.files[new_path] or "", f"the change to {old}")
    if dry_run:
        head = (f"would finish the renumbering of {old} to {new}: {new_path}; nothing was written" if choice.left_over
                else f"would renumber {old}: {record.path}; no number was taken and nothing was written")
        looks = _look_at(root, old, new, plan, new_path, shown, records, record, origin)
        return record.path, [head, *[f"would change: {line}" for line in plan.changed], *looks, *plan.left]
    if not choice.left_over:
        taken = task_numbers.take(root, author, parsed[1], offline)
        new = taken.id
        notes += taken.notes
        plan, new_path, shown = _plan(root, old, new, choice, records, origin, note, at, author, dry_run)
    looks = _look_at(root, old, new, plan, new_path, shown, records, record, origin)
    _apply(plan)
    said = notes + [f"renumbered {old} to {new}: {new_path}", *[f"changed: {line}" for line in plan.changed], *looks,
                    *plan.left]
    said += regenerate(_store_of(root, new_path))
    if choice.left_over is None and store.path.resolve() != _store_of(root, new_path).path.resolve():
        said += regenerate(store)
    wanted = (f'in the lines marked "look at", those that mean this task need {new} (tasks.py edit for a field, an '
              "editor for prose). ") if looks else ""
    said.append("next: " + wanted + NOT_LOOKED_AT.format(old=old))
    return new_path, said


# ---------------------------------------------------------------- step 6: the boards


def _boards(root: Path) -> list[dict] | None:
    """The registered boards (`id`, `folder`, `node`), or None without an owner-board configuration."""
    if str(BOARD_SCRIPTS) not in sys.path:
        sys.path.append(str(BOARD_SCRIPTS))
    try:
        import board_config
        return board_config.Config(root).boards
    except Exception:  # noqa: BLE001 – no configuration, or one that cannot be read: no page to rebuild here
        return None


def board_commands(root: Path, path: Path, old: str) -> list[list[str]]:
    """The record's own board and every page in the memory's boards/, then each registered board, wherever it
    lies, whose page still names the old number; each without a fetch. Empty without the owner board."""
    task_board, build_status = BOARD_SCRIPTS / "task_board.py", BOARD_SCRIPTS / "build_status.py"
    if not task_board.is_file():
        return []
    boards = _boards(root)
    if boards is None:
        return []
    commands = [[sys.executable, str(task_board), "--root", str(root), "--no-fetch", "build", "--for", str(path)]]
    if not build_status.is_file():
        return commands
    own = _store_of(root, path).node
    names = _names(old)
    for board in boards:
        page = Path(str(board.get("folder") or "")) / "status.html"
        if own and board.get("node") == own:
            continue                           # built by the command above
        try:
            named = page.is_file() and names.search(page.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError):
            named = True
        if named:
            commands.append([sys.executable, str(build_status), "--root", str(root), "--no-fetch",
                             "--board", str(board["id"])])
    return commands


def command_text(command: list[str]) -> str:
    return subprocess.list2cmdline(command) if os.name == "nt" else shlex.join(command)


def not_rebuilt(old: str, reason: str, command: list[str]) -> str:
    """M49."""
    return (f"board not rebuilt ({reason}): a page may still show {old} with buttons that act on it. Press nothing "
            f"there before this has run: {command_text(command)}")


def rebuild(root: Path, path: Path, old: str, run_board, no_board: bool = False) -> list[str]:
    """Step 6: each command on its own, so one that refuses does not stop the next. A page written outside the
    memory is named; every command that failed, did not write its page or was not run is M49."""
    said, memory = [], (root / "memory").resolve()
    for command in board_commands(root, path, old):
        if no_board:
            said.append(not_rebuilt(old, "--no-board", command))
            continue
        ok, lines = run_board(command)
        held = next((line for line in lines if " not written in " in line), None)
        if not ok or held:
            said.append(not_rebuilt(old, held or (lines[-1] if lines else "no message"), command))
            continue
        for line in lines:
            if line.startswith("wrote "):
                page = Path(line[6:].rsplit(" (", 1)[0])
                if memory not in page.resolve().parents:
                    said.append(f"board: {line}")
    return said
