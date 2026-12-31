#!/usr/bin/env python3
"""One full test run per machine at a time, its result shared with every caller in the same folder.

Commands
  run     --repo PATH [--name LABEL] [--timeout SECONDS] [--poll SECONDS] -- COMMAND...
          Take the machine-wide lock for the repository, run COMMAND in it, and write the result.
          A caller that finds the lock held by a run of the same folder waits for that run and
          prints its result instead of running, saying whether that run's tree equals the
          caller's own tree. A caller that finds it held by a run of another folder (another
          repository, or another worktree of this one) waits for its turn, then runs.
  hold    --repo PATH [--name LABEL] [--timeout SECONDS] [--poll SECONDS] [--first] -- COMMAND...
          Wait for the lock, run COMMAND under it in the current folder with its output going
          straight through, and exit with its code. Nothing is recorded or shared: for a project's
          own test command, and for a check of a commit that is not the folder's working tree.
          --first goes ahead of the callers waiting without it (a push check).
  latest  --repo PATH
          Print the last result without running anything.

Common option: --state-dir PATH (otherwise BRAIN_FULL_RUN_DIR, else a per-user folder under the
system temp folder).

Callers are served in the order they asked, by a ticket each in `queue/`. COMMAND runs with
BRAIN_FULL_RUN set to the run's id: a `run` or `hold` inside it, whose lock is already held for it,
runs at once.

The lock is one file, `lock.json`, in a per-user state folder; results and outputs are kept beside it
in a folder per repository path. The lock records the repository, the process id and when that
process was created, the start time, the commit (git rev-parse HEAD) and a hash of the working tree
(HEAD, git status --porcelain and git diff). A lock whose process is gone, or whose process id now
belongs to another process, is taken over with a warning. COMMAND given as one argument runs
through the shell; given as several, it runs as an argument list. Its output goes to a file in the state folder; the result keeps the last 200 lines.

Every result but `hold`'s is printed as JSON on stdout. Exit codes: the command's own exit code when this
caller ran it, or when it received the result of a run of the same tree; 125 when it received the
result of a run of a different tree (never a pass for the caller's tree); 124 when it waited
longer than --timeout, and never ran COMMAND; 1 for `latest` with no result yet. Standard library only, Windows and POSIX.
"""

from __future__ import annotations

import argparse
import getpass
import hashlib
import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import uuid
from collections import deque
from datetime import datetime, timedelta
from pathlib import Path

SUMMARY_LINES = 200
EXIT_TIMEOUT = 124
EXIT_OTHER_TREE = 125
DEFAULT_TIMEOUT = 3600.0
DEFAULT_POLL = 2.0
HELD_ENV = "BRAIN_FULL_RUN"      # the run_id whose lock covers this process and its children
DIR_ENV = "BRAIN_FULL_RUN_DIR"   # the state folder of that lock
UNREADABLE_SECONDS = 60          # a lock file without a readable record for this long is stale


# ---------------------------------------------------------------- helpers


def now_stamp() -> str:
    local = datetime.now().astimezone()
    offset = local.utcoffset() or timedelta(0)
    sign = "+" if offset >= timedelta(0) else "-"
    total = abs(int(offset.total_seconds()))
    return (local.strftime("%Y-%m-%dT%H:%M:%S.") + f"{local.microsecond // 1000:03d}"
            + f"{sign}{total // 3600:02d}:{(total % 3600) // 60:02d}")


def default_state_dir() -> Path:
    if os.environ.get(DIR_ENV):
        return Path(os.environ[DIR_ENV])
    try:
        user = getpass.getuser()
    except Exception:  # no login name on this platform: still one folder per account
        user = str(os.getuid()) if hasattr(os, "getuid") else "user"
    safe = "".join(ch if ch.isalnum() or ch in "-_." else "_" for ch in user)
    return Path(tempfile.gettempdir()) / f"brain-full-run-{safe}"


def repo_key(repo: Path) -> str:
    return hashlib.sha256(os.path.normcase(str(repo)).encode("utf-8")).hexdigest()[:16]


def git(repo: Path, *args: str) -> bytes:
    done = subprocess.run(["git", "-C", str(repo), *args], capture_output=True)
    if done.returncode:
        raise SystemExit(f"error: git {' '.join(args)} failed in {repo}: "
                         + done.stderr.decode("utf-8", "replace").strip())
    return done.stdout


def tree_state(repo: Path) -> tuple[str, str]:
    """The commit and a hash of the working tree: HEAD, git status --porcelain and git diff."""
    head = git(repo, "rev-parse", "HEAD")
    status = git(repo, "status", "--porcelain")
    diff = git(repo, "diff", "HEAD")
    digest = hashlib.sha256()
    for part in (head, status, diff):
        digest.update(part)
        digest.update(b"\0")
    return head.decode().strip(), digest.hexdigest()


def pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return ctypes.get_last_error() == 5  # access denied: the process exists
        try:
            code = wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return True
            return code.value == 259  # STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def process_created(pid: int) -> str | None:
    """When the process was created, as an opaque mark: a process id used again has another one.
    None where the platform does not say (macOS) or the process cannot be read."""
    if os.name == "nt":
        import ctypes
        from ctypes import wintypes
        kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.GetProcessTimes.argtypes = (wintypes.HANDLE, *[ctypes.POINTER(wintypes.FILETIME)] * 4)
        handle = kernel32.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
        if not handle:
            return None
        times = [wintypes.FILETIME() for _ in range(4)]
        try:
            if not kernel32.GetProcessTimes(wintypes.HANDLE(handle), *[ctypes.byref(t) for t in times]):
                return None
        finally:
            kernel32.CloseHandle(wintypes.HANDLE(handle))
        return str((times[0].dwHighDateTime << 32) + times[0].dwLowDateTime)
    try:
        boot = Path("/proc/sys/kernel/random/boot_id").read_text(encoding="ascii").strip()
        fields = Path(f"/proc/{pid}/stat").read_text(encoding="utf-8").rsplit(")", 1)[1].split()
        return f"{boot}:{fields[19]}"  # starttime, in clock ticks since boot
    except (OSError, IndexError):
        return None


def holder_alive(holder: dict) -> bool:
    """The process that took the lock still runs; a reused process id is not that process."""
    pid = int(holder.get("pid") or 0)
    if not pid_alive(pid):
        return False
    recorded, current = holder.get("pid_created"), process_created(pid)
    return not (recorded and current and recorded != current)


def same_folder(holder: dict, repo: Path) -> bool:
    return os.path.normcase(str(holder.get("repo"))) == os.path.normcase(str(repo))


def read_json(path: Path) -> dict | None:
    try:
        return json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None


def write_json(path: Path, data: dict) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{uuid.uuid4().hex[:8]}.tmp")
    tmp.write_text(json.dumps(data, indent=2), encoding="utf-8")
    os.replace(tmp, path)


def warn(message: str) -> None:
    print(f"full_run: {message}", file=sys.stderr, flush=True)


class Paths:
    def __init__(self, state_dir: Path, repo: Path):
        self.folder = state_dir / repo_key(repo)
        self.folder.mkdir(parents=True, exist_ok=True)
        self.lock = state_dir / "lock.json"  # one per machine, whatever the repository
        self.latest = self.folder / "latest.json"
        self.queue = state_dir / "queue"
        self.queue.mkdir(exist_ok=True)
        self.results = self.folder / "results"
        self.outputs = self.folder / "outputs"
        self.results.mkdir(exist_ok=True)
        self.outputs.mkdir(exist_ok=True)

    def result(self, run_id: str) -> Path:
        return self.results / f"{run_id}.json"


def try_acquire(paths: Paths, record: dict) -> bool:
    """Create the lock file atomically; False when another caller holds it."""
    try:
        fd = os.open(str(paths.lock), os.O_CREAT | os.O_EXCL | os.O_WRONLY)
    except FileExistsError:
        return False
    with os.fdopen(fd, "w", encoding="utf-8") as handle:
        json.dump(record, handle, indent=2)
    return True


def release(paths: Paths) -> None:
    """Remove our lock. On Windows a waiting caller that is reading it can hold it for a moment."""
    for _ in range(40):
        try:
            paths.lock.unlink()
            return
        except FileNotFoundError:
            return
        except OSError:
            time.sleep(0.05)


def read_holder(paths: Paths) -> dict | None:
    """The lock's record; {} for a lock file left without one; None when free or just being written."""
    holder = read_json(paths.lock)
    if holder is not None:
        return holder
    try:
        return {} if time.time() - paths.lock.stat().st_mtime > UNREADABLE_SECONDS else None
    except OSError:
        return None


def my_turn(paths: Paths, ticket: Path) -> bool:
    """No live caller has an earlier ticket. Tickets of callers that are gone are removed."""
    for other in sorted(paths.queue.glob("[0-9]*.json")):
        if other.name >= ticket.name:
            return True
        waiting = read_json(other)
        if waiting is None:  # removed since the listing, or being read by another caller
            if other.exists():
                return False
        elif holder_alive(waiting):
            return False
        else:
            try:
                other.unlink()
            except OSError:
                pass
    return True


def held_for_us(paths: Paths) -> bool:
    """This process runs inside a command that already holds this lock."""
    mark = os.environ.get(HELD_ENV)
    return bool(mark) and (read_json(paths.lock) or {}).get("run_id") == mark


def child_env(paths: Paths, record: dict) -> dict:
    return {**os.environ, HELD_ENV: record["run_id"], DIR_ENV: str(paths.lock.parent.resolve())}


def take_over(paths: Paths, stale: dict) -> None:
    """Move a lock whose process is gone aside, so exactly one caller takes it over."""
    aside = paths.lock.parent / f"stale-{os.getpid()}-{uuid.uuid4().hex[:8]}.json"
    try:
        os.rename(paths.lock, aside)
    except OSError:
        return  # another caller moved it first, or it was released
    moved = read_json(aside) or {}
    if moved.get("run_id") != stale.get("run_id"):  # a fresh lock slipped in: put it back
        try:
            os.rename(aside, paths.lock)
        except OSError:
            pass
        return
    warn(f"took over a stale lock: process {stale.get('pid')} that started {stale.get('started')} "
         "is gone and left no result")
    try:
        aside.unlink()
    except OSError:
        pass


def shared(result: dict, my_tree: str) -> tuple[dict, int]:
    same = result.get("tree") == my_tree
    out = dict(result, shared_with_caller=True, caller_tree=my_tree, same_tree=same)
    verdict = "equals your tree" if same else "differs from your tree: it is no verdict on your change"
    warn(f"another caller's run (process {result.get('pid')}, started {result.get('started')}, "
         f"commit {str(result.get('commit'))[:12]}) finished with exit code {result.get('exit_code')}; "
         f"its tree {verdict}")
    return out, (int(result.get("exit_code", 1)) if same else EXIT_OTHER_TREE)


def execute(paths: Paths, record: dict, command: list[str], env: dict) -> tuple[dict, int]:
    output = paths.outputs / f"{record['run_id']}.log"
    shell = len(command) == 1
    try:
        with open(output, "wb") as sink:
            done = subprocess.run(command[0] if shell else command, shell=shell, cwd=record["repo"],
                                  env=env,
                                  stdout=sink, stderr=subprocess.STDOUT)
        code = done.returncode
    except OSError as exc:
        output.write_text(f"could not start the command: {exc}\n", encoding="utf-8")
        code = 127
    with open(output, "r", encoding="utf-8", errors="replace") as handle:
        tail = [line.rstrip("\r\n") for line in deque(handle, maxlen=SUMMARY_LINES)]
    result = dict(record, finished=now_stamp(), exit_code=code, summary=tail, output_file=str(output))
    write_json(paths.result(record["run_id"]), result)
    write_json(paths.latest, result)
    return result, code


# ---------------------------------------------------------------- commands


def prepare(args) -> tuple[list[str], Path, Paths]:
    command = list(args.command)
    if command and command[0] == "--":
        command = command[1:]
    if not command:
        raise SystemExit("error: give the command after --")
    repo = Path(args.repo).resolve()
    return command, repo, Paths(Path(args.state_dir) if args.state_dir else default_state_dir(), repo)


def new_record(repo: Path, name: str | None, command: list[str], shares: bool) -> dict:
    return {"run_id": f"{datetime.now().strftime('%Y%m%d-%H%M%S')}-{os.getpid()}-{uuid.uuid4().hex[:6]}",
            "repo": str(repo), "name": name, "command": command, "pid": os.getpid(),
            "pid_created": process_created(os.getpid()), "started": now_stamp(), "shares": shares}


def take_lock(paths: Paths, record: dict, args, first: bool = False) -> tuple[str, dict]:
    """Wait for our turn: ("held", our record), ("shared", the result of the run waited for) or
    ("timeout", the holder). Only a caller and a holder that both share receive a result."""
    ticket = paths.queue / f"{0 if first else 1}-{time.time_ns():020d}-{os.getpid()}-{uuid.uuid4().hex[:6]}.json"
    write_json(ticket, record)
    deadline = time.monotonic() + args.timeout
    awaited: str | None = None    # the run_id whose result we will take
    announced: str | None = None  # the run_id of the holder last named
    try:
        while True:
            if awaited:
                finished = read_json(paths.result(awaited))
                if finished:
                    return "shared", finished
            if my_turn(paths, ticket):
                record["started"] = now_stamp()
                if try_acquire(paths, record):
                    return "held", record
            holder = read_holder(paths)
            if holder is not None and not holder_alive(holder):
                take_over(paths, holder)
                awaited = None
                continue
            if holder and holder.get("run_id") != announced:
                announced = holder.get("run_id")
                share = record["shares"] and holder.get("shares", True) and same_folder(holder, Path(record["repo"]))
                awaited = announced if share else None  # another folder's result says nothing about this one
                warn(f"a full run of {holder.get('repo')} holds the machine's lock (process {holder.get('pid')}, "
                     f"started {holder.get('started')}); waiting for "
                     + ("its result instead of starting another" if share else "our turn, then running"))
            if time.monotonic() >= deadline:
                warn(f"gave up after {args.timeout:g} s without a turn"
                     + (f"; the run of process {holder.get('pid')} is still going" if holder else ""))
                return "timeout", holder or {}
            time.sleep(args.poll)
    finally:
        try:
            ticket.unlink()
        except OSError:
            pass  # being read by another caller: it is dropped once this process has ended


def cmd_run(args) -> int:
    command, repo, paths = prepare(args)
    commit, tree = tree_state(repo)
    record = dict(new_record(repo, args.name, command, shares=True), commit=commit, tree=tree)
    if held_for_us(paths):
        outcome, found = "nested", record
    else:
        outcome, found = take_lock(paths, record, args)
    if outcome == "shared":
        out, code = shared(found, tree)
        print(json.dumps(out, indent=2))
        return code
    if outcome == "timeout":
        print(json.dumps({"repo": str(repo), "waiting_for": found, "timed_out": True, "caller_tree": tree}, indent=2))
        return EXIT_TIMEOUT
    if outcome == "nested":
        result, code = execute(paths, record, command, dict(os.environ))  # still the outer run's lock
    else:
        try:
            # The files may have changed during the wait: name the tree that is run.
            record["commit"], record["tree"] = tree_state(repo)
            result, code = execute(paths, record, command, child_env(paths, record))
        finally:
            release(paths)
    print(json.dumps(dict(result, shared_with_caller=False), indent=2))
    return code


def run_through(command: list[str], env: dict) -> int:
    """Run with our own input and output. A signal to stop goes to the command, whose end we await,
    so that the lock is never free while the command still runs."""
    try:
        child = subprocess.Popen(command[0] if len(command) == 1 else command, shell=len(command) == 1, env=env)
    except OSError as exc:
        warn(f"could not start the command: {exc}")
        return 127
    for name in ("SIGTERM", "SIGHUP"):
        if hasattr(signal, name):
            signal.signal(getattr(signal, name), lambda number, _frame: child.send_signal(number))
    signal.signal(signal.SIGINT, lambda *_: None)  # Ctrl+C reaches the command by itself
    code = child.wait()
    return code if code >= 0 else 128 - code


def cmd_hold(args) -> int:
    command, repo, paths = prepare(args)
    if held_for_us(paths):
        return run_through(command, dict(os.environ))
    record = new_record(repo, args.name, command, shares=False)
    outcome, _ = take_lock(paths, record, args, first=args.first)
    if outcome == "timeout":
        return EXIT_TIMEOUT
    try:
        return run_through(command, child_env(paths, record))
    finally:
        release(paths)


def cmd_latest(args) -> int:
    repo = Path(args.repo).resolve()
    paths = Paths(Path(args.state_dir) if args.state_dir else default_state_dir(), repo)
    result = read_json(paths.latest)
    if result is None:
        print(f"no full run recorded yet for {repo}", file=sys.stderr)
        return 1
    holder = read_json(paths.lock)
    if holder:
        warn(f"a run of {holder.get('repo')} is in progress now (process {holder.get('pid')}, "
             f"started {holder.get('started')})")
    try:
        _, tree = tree_state(repo)
        result = dict(result, caller_tree=tree, same_tree=result.get("tree") == tree)
    except SystemExit:
        pass
    print(json.dumps(result, indent=2))
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    sub = parser.add_subparsers(dest="action", required=True)
    for action, func, text in (
            ("run", cmd_run, "run the full suite under the machine lock, or receive the running one's result"),
            ("hold", cmd_hold, "run a command under the machine lock with its own output, sharing nothing")):
        p = sub.add_parser(action, help=text)
        p.add_argument("--repo", required=True)
        p.add_argument("--name", help="a label for the run, recorded in the lock")
        p.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT, help="seconds to wait for a turn")
        p.add_argument("--poll", type=float, default=DEFAULT_POLL, help="seconds between looks at the lock")
        p.add_argument("--state-dir", help="where locks and results live (tests)")
        if action == "hold":
            p.add_argument("--first", action="store_true", help="go ahead of the callers waiting without it")
        p.add_argument("command", nargs=argparse.REMAINDER)
        p.set_defaults(func=func)
    p = sub.add_parser("latest", help="print the last result without running")
    p.add_argument("--repo", required=True)
    p.add_argument("--state-dir", help="where locks and results live (tests)")
    p.set_defaults(func=cmd_latest)
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        getattr(stream, "reconfigure", lambda **_: None)(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
