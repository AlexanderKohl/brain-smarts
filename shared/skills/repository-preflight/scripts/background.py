"""Work that goes on after the reply: a job in a process of its own, and the record of how it ended.

    python shared/skills/repository-preflight/scripts/background.py list
    python shared/skills/repository-preflight/scripts/background.py run <record>     (internal)

`session.py finish <name>` starts the ordinary finish through `start` and returns at once, so the
reply to the owner does not wait for the merge, the checks and the pushes; the session start's
sync of the shared checkout runs the same way (`shared_sync.py`, `in_background`). Each job has a
record, `/temp/background/<kind>-<name>.json` in the shared checkout, and its output in a `.log`
beside it (local scratch, CONTRACT §3.5). `hooks.py context-check`, which the host runs on every
prompt, reads the records through `report`:

- a job that failed is reported once, to whichever thread prompts next, with its errors, the end of
  its log and the command that repeats it;
- a job still running is named to the thread that started it, so that it does not write into a copy
  that is being merged; another thread hears nothing, and a job whose thread is not known is named
  to every thread, as before; the sync is never named while it runs, because nothing waits for it;
- a job that ended well says nothing, and its record is removed;
- the sync says what it found in words of its own (`OUTCOMES`): a repository that needs attention,
  once, to whichever thread prompts next; a fast-forward, once, to the thread that started it.

`report` also notes, under `/temp/background/prompted/`, each thread it is called for: a thread
with a note is one whose host runs the per-prompt hook in this brain, so a failed job will be
reported to someone. `session.py finish` goes to the background by itself only for such a thread.

A job whose process is gone without a result counts as failed. The pre-commit hook refuses a
commit in a session copy whose finish is running (`running`); the job's own commits pass, because
its process carries BRAIN_BACKGROUND_JOB.
"""

from __future__ import annotations

import datetime
import json
import os
import re
import subprocess
import sys
from pathlib import Path

FOLDER = Path("temp") / "background"
JOB_ENV = "BRAIN_BACKGROUND_JOB"     # set in a job's own process and inherited by its children
TAIL_LINES = 15                      # of a failed job's log, shown in the report
STALE_HOURS = 2                      # a "running" record older than this is not believed
SAFE_NAME = re.compile(r"^[a-z0-9][a-z0-9-]{0,59}$")
# What a failed job of each kind leaves behind, said in its failure notice; a finish is the default.
LEFT_BEHIND = {"sync": "The shared checkout may not be current."}
FINISH_LEFT_BEHIND = "Its work is committed locally and may not be merged or pushed."
# An end that is not a failure, by kind and exit code: the word for `list`, the notice, and whether
# only the thread that started the job is told. Such a record's state is `ended`, not `failed`, so
# the weekly report (cleanup.py) does not count it as a failed job. The sync of the shared checkout
# (shared_sync.py) ends with 3 when a repository needs attention and with 4 when it only has news.
OUTCOMES = {
    ("sync", 3): ("needs attention", "The background sync of the shared checkout found something that needs "
                  "attention (SMART-RULE-0034); the lines below say which repository and why. Diverged: run "
                  "sync.py, which merges it. Changed files that are not yours: change nothing and tell the owner. "
                  "Unreachable: tell the owner, and work on only after the owner agrees.", False),
    ("sync", 4): ("updated", "The shared checkout changed after this thread started; the lines below say which "
                  "repository. Where one was fast-forwarded, re-read any brain file you read before this prompt.",
                  True),
}
PROMPTED = FOLDER / "prompted"       # one empty file per thread the per-prompt hook has run for
THREAD_NAME = re.compile(r"^[A-Za-z0-9._-]{1,100}$")
PROMPTED_DAYS = 30                   # a thread's note older than this is removed when a new one is made


def now() -> str:
    return datetime.datetime.now().astimezone().replace(microsecond=0).isoformat()


def record_path(root: Path, kind: str, name: str) -> Path:
    if not SAFE_NAME.match(kind) or not SAFE_NAME.match(name):
        raise ValueError(f"not a job name: {kind} {name}")
    return root / FOLDER / f"{kind}-{name}.json"


def read(path: Path) -> dict | None:
    try:
        record = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return record if isinstance(record, dict) else None


def write(path: Path, record: dict) -> None:
    """Replace the record whole, so a reader never sees half of one."""
    path.parent.mkdir(parents=True, exist_ok=True)
    scratch = path.with_suffix(f".{os.getpid()}.tmp")
    scratch.write_text(json.dumps(record, indent=2) + "\n", encoding="utf-8")
    os.replace(scratch, path)


def alive(pid: object) -> bool:
    """Whether a process with this id exists. Never signals it: on Windows os.kill ends a process."""
    if not isinstance(pid, int) or pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        kernel = ctypes.windll.kernel32
        handle = kernel.OpenProcess(0x1000, False, pid)        # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return False
        code = ctypes.c_ulong()
        answered = kernel.GetExitCodeProcess(handle, ctypes.byref(code))
        kernel.CloseHandle(handle)
        return bool(answered) and code.value == 259            # STILL_ACTIVE
    # A process that has ended but has not been collected by its parent (a zombie) still answers
    # os.kill(pid, 0). A job stays a zombie while the process that started it lives on – a test, or a
    # long-lived host – so collect it here when it is our own child, and ask /proc where there is one.
    try:
        if os.waitpid(pid, os.WNOHANG)[0] == pid:
            return False
    except ChildProcessError:
        pass                                                    # not our child: its parent collects it
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    try:
        fields = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8").rsplit(")", 1)[1].split()
    except (OSError, IndexError):
        return True                                             # no /proc (macOS): the answer stands
    return fields[0] not in ("Z", "X")                          # zombie, or dead


def state(record: dict) -> str:
    """`running`, `done` or `failed`; a record that says running without a live process has failed.
    An end that OUTCOMES names (`ended` in the record) is `failed` here too: something to tell."""
    if record.get("state") != "running":
        return "done" if record.get("state") == "done" else "failed"
    try:
        age = datetime.datetime.now().astimezone() - datetime.datetime.fromisoformat(str(record.get("started")))
    except ValueError:
        return "failed"
    if age > datetime.timedelta(hours=STALE_HOURS):
        return "failed"
    # Between `start` and the job's first write there is no process id yet: believed for a minute.
    if record.get("pid") is None:
        return "running" if age < datetime.timedelta(minutes=1) else "failed"
    return "running" if alive(record.get("pid")) else "failed"


def running(root: Path, kind: str, name: str) -> bool:
    try:
        record = read(record_path(root, kind, name))
    except ValueError:
        return False
    return record is not None and state(record) == "running"


def start(root: Path, kind: str, name: str, command: list[str], cwd: Path, thread: str | None = None) -> Path:
    """Start `command` as a job of its own and return its record. Refuses while the same job runs.
    `thread` names the thread that starts it when the caller knows it better than the environment."""
    path = record_path(root, kind, name)
    if running(root, kind, name):
        raise RuntimeError(f"{kind} of {name} is already running in the background")
    log = path.with_suffix(".log")
    import threads                                          # which thread started it, when the host says
    write(path, {"kind": kind, "name": name, "state": "running", "started": now(), "pid": None,
                 "command": command, "cwd": str(cwd), "log": str(log), "thread": thread or threads.current()})
    options: dict = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL,
                     "cwd": str(root), "close_fds": True}
    if os.name == "nt":
        # No console window, and a process group of its own, so it outlives the shell that started it.
        options["creationflags"] = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        options["start_new_session"] = True
    subprocess.Popen([sys.executable, str(Path(__file__).resolve()), "run", str(path)], **options)
    return path


def run(path: Path) -> int:
    """The job's own process: run the command, keep its output, record how it ended."""
    record = read(path)
    if record is None:
        return 2
    record["pid"] = os.getpid()
    write(path, record)
    env = {**os.environ, JOB_ENV: str(path), "PYTHONIOENCODING": "utf-8"}
    try:
        with open(record["log"], "w", encoding="utf-8", errors="replace") as log:
            code = subprocess.run(record["command"], cwd=record["cwd"], stdin=subprocess.DEVNULL,
                                  stdout=log, stderr=subprocess.STDOUT, env=env).returncode
    except OSError as error:
        code = 1
        Path(record["log"]).write_text(f"could not run: {error}\n", encoding="utf-8")
    ended = "done" if code == 0 else "ended" if (record.get("kind"), code) in OUTCOMES else "failed"
    record.update(state=ended, exit=code, finished=now())
    write(path, record)
    return code


def outcome(record: dict) -> tuple[str, str, bool] | None:
    """The row of OUTCOMES for a job that ended with one of its kind's own exit codes, else None."""
    return OUTCOMES.get((str(record.get("kind")), record.get("exit"))) if record.get("state") == "ended" else None


def prompted(root: Path, thread: str | None, note: bool = False) -> bool:
    """Whether the per-prompt hook has run for `thread` in this brain; with `note`, record that it has.
    Never raises: a note that cannot be kept means the answer no, and a finish then waits."""
    if not thread or not THREAD_NAME.match(thread):
        return False
    path = root / PROMPTED / thread
    try:
        if note and not path.exists():
            path.parent.mkdir(parents=True, exist_ok=True)
            limit = datetime.datetime.now().timestamp() - PROMPTED_DAYS * 86400
            for old in path.parent.iterdir():
                if old.stat().st_mtime < limit:
                    old.unlink(missing_ok=True)
            path.touch()
        return path.exists()
    except OSError:
        return False


def tail(log: str) -> list[str]:
    """The end of a failed job's log, after any ERROR line that stands above it."""
    try:
        lines = Path(log).read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return ["(its log could not be read)"]
    lines = [line for line in lines if line.strip()]
    return [line for line in lines[:-TAIL_LINES] if line.lstrip().startswith("ERROR:")] + lines[-TAIL_LINES:]


def report(root: Path, thread: str | None = None) -> str:
    """What the next reply must carry about background jobs, or "" when there is nothing to say.
    Jobs are listed by name. A failure is told once: its record is marked, and kept for `list`.
    `thread` is the thread that prompts, as its host names it: a job still running is named only to
    the thread that started it, when both are known, and so is an end that OUTCOMES keeps for that
    thread. A sync that is still running is not named at all. The pre-commit hook refuses a commit beside a running finish in every thread, whether
    or not the thread was told. The thread is noted as one the per-prompt hook runs for (`prompted`)."""
    prompted(root, thread, note=True)
    folder = root / FOLDER
    lines: list[str] = []
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        record = read(path)
        if record is None or record.get("reported"):
            continue
        what = f"{record.get('kind')} of `{record.get('name')}`"
        found = state(record)
        if found == "done":
            path.unlink(missing_ok=True)
        elif found == "running":
            if record.get("kind") == "sync":
                continue                                    # nothing waits for it; its end is told
            if thread and record.get("thread") and record.get("thread") != thread:
                continue                                    # another thread's job: nothing to do here
            lines.append(f"Background {what} is still running (started {record.get('started')}): "
                         "do not write or commit in that session copy until it has ended.")
        elif outcome(record):
            _word, notice, starter_only = outcome(record)
            if starter_only and thread and record.get("thread") and record.get("thread") != thread:
                continue                                    # kept for the thread that started it
            lines += [notice] + ["    " + line for line in tail(str(record.get("log")))]
            record["reported"] = True
            write(path, record)
        else:
            ended = (f"failed with exit code {record.get('exit')} at {record.get('finished')}"
                     if record.get("state") == "failed" else "stopped without a result (its process is gone)")
            left = LEFT_BEHIND.get(str(record.get("kind")), FINISH_LEFT_BEHIND)
            lines.append(f"BACKGROUND {what.upper()} FAILED: it {ended}. {left} Tell the owner in this reply, "
                         "fix the cause, and run it again in the foreground: "
                         f"{subprocess.list2cmdline(record.get('command') or [])}. "
                         f"Full output: {record.get('log')}. Its errors and last lines:")
            lines += ["    " + line for line in tail(str(record.get("log")))]
            record["reported"] = True
            write(path, record)
    return "\n".join(lines)


def listing(root: Path) -> str:
    folder = root / FOLDER
    rows = []
    for path in sorted(folder.glob("*.json")) if folder.is_dir() else []:
        record = read(path)
        if record is not None:
            rows.append(f"{record.get('kind')} {record.get('name')}: {(outcome(record) or [state(record)])[0]}, started "
                        f"{record.get('started')}, log {record.get('log')}")
    return "\n".join(rows) or "no background jobs on record"


def main(argv: list[str]) -> int:
    if len(argv) == 2 and argv[0] == "run":
        return run(Path(argv[1]))
    if argv == ["list"]:
        for folder in [Path.cwd(), *Path.cwd().parents]:
            if (folder / "CONTRACT.md").is_file():
                print(listing(folder))
                return 0
        print("CONTRACT.md not found; run inside the brain")
        return 1
    print(__doc__)
    return 2


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
