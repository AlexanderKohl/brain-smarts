#!/usr/bin/env python3
"""The local parallel full run of the mechanics' suite: test_shards.py's shards side by side under
the machine's full-run lock. Card CARD-20261210-210340, contract C2 and C6.

  python shared/skills/delegate-work/scripts/test_shards_local.py [--shards N] [--override REASON]
         [--remainder [--commit SHA]] [--files FILE...] [--name LABEL] [--out DIR] [--state-dir PATH]
         [--timeout SECONDS]

The shard count is the lowest of three numbers, never below one: by memory and by processors from
machine_check.py (SMART-RULE-0037's margin, `shard_cost_mb` from the config), and one shard per two
logical processors idle over a 3-second load sample taken here (GetSystemTimes on Windows, /proc/stat
on Linux). The run then goes through full_run.py as a child, which calls this script again with the
hidden --under-lock: a run folder of its own, N children of `test_shards.py run --no-rerun` at once,
each with a deadline (killed past it, the shard file written in the crashed shape), the rerun pass of
the failed files, then `summarise --shards N`. --remainder runs the files the kept runner summary of
a commit lists as skipped or excluded. Exit code: full_run.py's. Standard library only.
"""

from __future__ import annotations

import argparse
import json
import os
import signal
import subprocess
import sys
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import full_run  # noqa: E402  (repo_key and default_state_dir: the state folder of the lock)
import machine_check  # noqa: E402  (read and called, never changed)

CONFIG = Path("shared/skills/delegate-work/config/test-shards.json")
FULL_RUN = Path("shared/skills/delegate-work/scripts/full_run.py")
SAMPLE_SECONDS = 3.0
KILLED = "shard killed at its deadline"
POLL_SECONDS = 0.1
DEFAULT_TIMEOUT = 3600.0


class Refusal(Exception):
    """A refusal of C6: printed after `test_shards: `, the exit code returned."""

    def __init__(self, message: str, code: int) -> None:
        super().__init__(message)
        self.code = code


class Unsampled(Exception):
    """The processor load could not be sampled; the message says why (TS18)."""


def say(message: str) -> None:
    print(f"test_shards: {message}", file=sys.stderr, flush=True)


def find_root(start: Path) -> Path:
    for candidate in [start, *start.parents]:
        if (candidate / "CONTRACT.md").is_file():
            return candidate
    raise Refusal(f"no CONTRACT.md at or above {start}; give --root", 2)


def load_config(root: Path) -> dict:
    path = root / CONFIG
    try:
        config = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError) as exc:
        raise Refusal(f"the config {path} cannot be read: {exc}", 2) from None
    if not isinstance(config, dict):
        raise Refusal(f"the config {path} cannot be read: not a JSON object", 2)
    return config


def state_base(state_dir: str | None) -> Path:
    return Path(state_dir) if state_dir else full_run.default_state_dir()


def git_head(root: Path, ref: str = "HEAD") -> str | None:
    try:
        done = subprocess.run(["git", "rev-parse", "--verify", f"{ref}^{{commit}}"], cwd=root,
                              capture_output=True, text=True, timeout=60)
    except (OSError, subprocess.SubprocessError):
        return None
    return done.stdout.strip() if done.returncode == 0 and done.stdout.strip() else None


# -- the processor load ------------------------------------------------------------------------------
def pause(seconds: float) -> None:
    time.sleep(seconds)


def times_from_filetimes(idle: int, kernel: int, user: int) -> tuple[int, int]:
    """GetSystemTimes: the kernel time includes the idle time, so the total is kernel + user."""
    return idle, kernel + user


def times_from_proc_stat(text: str) -> tuple[int, int]:
    """The first `cpu` line of /proc/stat: idle is idle + iowait, the total the sum of all fields."""
    for line in text.splitlines():
        fields = line.split()
        if fields and fields[0] == "cpu":
            values = [int(v) for v in fields[1:]]
            if len(values) < 4:
                raise Unsampled("the cpu line of /proc/stat has fewer than four fields")
            return values[3] + (values[4] if len(values) > 4 else 0), sum(values)
    raise Unsampled("/proc/stat has no cpu line")


def read_times() -> tuple[int, int]:
    """The cumulative idle and total processor times of this computer."""
    if sys.platform == "win32":
        import ctypes
        idle, kernel, user = ctypes.c_ulonglong(), ctypes.c_ulonglong(), ctypes.c_ulonglong()
        if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
            raise Unsampled("GetSystemTimes failed")
        return times_from_filetimes(idle.value, kernel.value, user.value)
    if sys.platform.startswith("linux"):
        try:
            text = Path("/proc/stat").read_text(encoding="ascii")
        except OSError as exc:
            raise Unsampled(f"/proc/stat cannot be read: {exc}") from None
        return times_from_proc_stat(text)
    raise Unsampled(f"no load reading on {sys.platform}")


def busy_between(first: tuple[int, int], second: tuple[int, int]) -> float:
    idle, total = second[0] - first[0], second[1] - first[1]
    if total <= 0:
        raise Unsampled("the processor times did not move")
    return min(max(1.0 - idle / total, 0.0), 1.0)


def sample_load() -> float:
    """busy = 1 - idle delta / total delta over SAMPLE_SECONDS; Unsampled when it cannot be taken."""
    try:
        first = read_times()
        pause(SAMPLE_SECONDS)
        return busy_between(first, read_times())
    except Unsampled:
        raise
    except (OSError, ValueError, AttributeError, TypeError) as exc:
        raise Unsampled(str(exc) or type(exc).__name__) from None


# -- the shard count ---------------------------------------------------------------------------------
def count_shards(free_mb: int | None, logical: int, cost: int | None, busy: float | None) -> tuple[dict, int, str]:
    """The shard_count record, the allowed count and the figures text of the printed line."""
    by_processors = max(logical // machine_check.PROCESSORS_PER_SESSION, 1)
    if busy is None:
        by_idle, busy_percent = by_processors, None
        idle_text = f"by idle processors {by_idle}: load unsampled"
    else:
        idle = round(logical * (1 - busy))
        by_idle, busy_percent = idle // 2, round(busy * 100, 1)
        idle_text = f"by idle processors {by_idle}: {busy_percent:g} % busy over {SAMPLE_SECONDS:.1f} s, {idle} idle"
    if free_mb is None or cost is None:
        by_memory, allowed, decided = None, 1, "memory unmeasured"
        memory_text = ("by memory unknown: " + ("free memory could not be measured" if free_mb is None
                                               else "no shard_cost_mb in the config"))
    else:
        capacity = machine_check.machine_capacity(int(free_mb), int(logical), int(cost))
        by_memory = capacity["by_memory"]
        memory_text = (f"by memory {by_memory}: {free_mb} MB free, {capacity['margin_mb']} MB kept back, "
                       f"{cost} MB per shard")
        candidates = [("memory", by_memory), ("processors", by_processors), ("idle processors", by_idle)]
        lowest = min(value for _, value in candidates)
        decided = next(name for name, value in candidates if value == lowest)
        if decided == "processors" and busy is None:
            decided = "processors (load unsampled)"
        allowed = max(1, lowest)
    record = {"by_memory": by_memory, "by_processors": by_processors, "by_idle": by_idle,
              "busy_percent": busy_percent, "sample_seconds": SAMPLE_SECONDS if busy is not None else None,
              "decided_by": decided, "override": None}
    figures = f"{memory_text}; by processors {by_processors}: {logical} logical; {idle_text}; decided by {decided}"
    return record, allowed, figures


# -- the remainder -----------------------------------------------------------------------------------
def remainder_files(root: Path, commit: str | None, state_dir: str | None) -> list[str]:
    """Every file the kept runner summary of the commit lists with a skipped test, or as excluded."""
    ref = commit or "HEAD"
    sha = git_head(root, ref) or ref
    path = state_base(state_dir) / full_run.repo_key(root) / "shards" / f"runner-{sha}.json"
    advice = f"run test_shards_read.py --commit {sha} first, or run the whole local suite"
    if not path.is_file():
        raise Refusal(f"remainder: no runner summary for commit {sha} at {path}; {advice}", 2)
    try:
        summary = json.loads(path.read_text(encoding="utf-8"))
        if not isinstance(summary, dict):
            raise ValueError("not a JSON object")
    except (OSError, ValueError) as exc:
        raise Refusal(f"remainder: no runner summary for commit {sha} at {path} ({exc}); {advice}", 2) from None
    chosen = {str(f.get("file")) for f in summary.get("files") or []
              if isinstance(f, dict) and int(f.get("skipped") or 0) >= 1}
    chosen |= set((summary.get("not_run") or {}).get("excluded") or {})
    if not chosen:
        raise Refusal(f"remainder: the runner summary for {sha} lists no skipped or excluded file; "
                      "the runner covered everything, nothing to run", 2)
    return sorted(chosen)


# -- the caller: count, then the lock ----------------------------------------------------------------
def outer(args: argparse.Namespace, root: Path) -> int:
    config = load_config(root)
    lock = root / FULL_RUN
    if not lock.is_file():
        raise Refusal(f"local: full_run.py is not at {lock}", 2)
    if args.shards is not None and args.shards < 1:
        raise Refusal(f"--shards {args.shards} is below 1", 2)
    if args.files and args.remainder:
        raise Refusal("local: --files cannot be given with --remainder", 2)
    if args.commit and not args.remainder:
        raise Refusal("local: --commit is given only with --remainder", 2)
    where, only = "local", list(args.files or [])
    if args.remainder:
        where, only = "local-remainder", remainder_files(root, args.commit, args.state_dir)
    measured = machine_check.measure_machine()
    cost = config.get("shard_cost_mb")
    try:
        busy = sample_load()
    except Unsampled as exc:
        busy = None
        say(f"warning: processor load could not be sampled ({exc}); using one shard per two logical processors")
    if measured.get("free_mb") is None or cost is None:
        say(f"warning: free memory could not be measured (or no session cost is recorded for "
            f"{measured.get('hostname')}); running 1 shard")
    record, allowed, figures = count_shards(measured.get("free_mb"), int(measured.get("logical_processors") or 1),
                                            cost, busy)
    shards = allowed
    if args.shards is not None:
        if args.shards > allowed and not args.override:
            raise Refusal(f"local: {args.shards} shards asked for, this machine allows {allowed} ({figures}); "
                          f"use --shards {allowed} or --override REASON", 2)
        shards = args.shards
    record["override"] = args.override
    line = f"shards: {shards} ({figures}" + (f"; override: {args.override}" if args.override else "") + ")"
    print(line, flush=True)
    out = Path(args.out).resolve() if args.out else root / "temp" / "test-shards"
    command = [sys.executable, str(lock), "run", "--repo", str(root), "--name", args.name or "shards",
               "--timeout", f"{args.timeout:g}"]
    hidden = ["--under-lock", "--root", str(root), "--shards", str(shards), "--where", where, "--out", str(out),
              "--shard-count", json.dumps(record), "--shards-line", line]
    if args.scripts_dir:
        hidden += ["--scripts-dir", str(Path(args.scripts_dir).resolve())]
    if args.state_dir:
        state = str(Path(args.state_dir).resolve())
        command += ["--state-dir", state]
        hidden += ["--state-dir", state]
    if only:
        hidden += ["--only", *only]
    command += ["--", sys.executable, str(Path(__file__).resolve()), *hidden]
    done = subprocess.run(command, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                          encoding="utf-8", errors="replace")
    sys.stdout.write(done.stdout)
    sys.stderr.write(done.stderr)
    return done.returncode


# -- under the lock: the shards, the rerun pass, the summary -----------------------------------------
def start(command: list[str], root: Path, log) -> subprocess.Popen:
    env = dict(os.environ, PYTHONIOENCODING="utf-8")
    return subprocess.Popen(command, cwd=root, stdout=log, stderr=subprocess.STDOUT, env=env,
                            start_new_session=os.name != "nt")


def kill_tree(proc: subprocess.Popen) -> None:
    """The child and its children: taskkill /T /F on Windows, SIGKILL to its process group on POSIX."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/T", "/F", "/PID", str(proc.pid)], capture_output=True)
    else:
        try:
            os.killpg(proc.pid, signal.SIGKILL)
        except OSError:
            pass
    try:
        proc.wait(timeout=30)
    except subprocess.TimeoutExpired:
        proc.kill()
        proc.wait()


def read_json(path: Path) -> dict | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def write_json(path: Path, data: dict) -> None:
    tmp = path.with_name(f".{path.name}.{os.getpid()}.tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


def shard_plan(root: Path, shards_py: Path, shards: int, where: str, selection: list[str]) -> list[list[str]]:
    done = subprocess.run([sys.executable, str(shards_py), "--root", str(root), "list", "--shards", str(shards),
                           "--where", where, "--json", *selection], cwd=root, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    if done.returncode != 0:
        sys.stderr.write(done.stderr)
        raise Refusal(f"local: test_shards.py list refused the run (exit {done.returncode})", done.returncode or 2)
    return [list(item["files"]) for item in json.loads(done.stdout)["plan"]]


def crashed_shard(k: int, n: int, where: str, commit: str, seconds: float, files: list[str], log_text: str) -> dict:
    """The crashed shape of C1: the files that printed a result kept, every other one failed."""
    entries: dict[str, dict] = {}
    for line in log_text.splitlines():
        if line.startswith("file-result "):
            try:
                entry = json.loads(line[len("file-result "):])
                entries[entry["file"]] = entry
            except (ValueError, KeyError, TypeError):
                continue
    for name in files:
        entries.setdefault(name, {"file": name, "tests": 0, "skipped": 0, "seconds": 0.0, "passed": False,
                                  "why": KILLED, "rerun": None, "failed_tests": [], "skips": []})
    listed = [entries[name] for name in sorted(entries)]
    return {"shard": k, "shards": n, "where": where, "commit": commit, "crashed": True, "seconds": round(seconds, 1),
            "files": listed, "excluded": {}, "failed": [e["file"] for e in listed if not e.get("passed")],
            "rerun_passed": [], "warnings": [], "total_tests": sum(int(e.get("tests") or 0) for e in listed),
            "total_skipped": sum(int(e.get("skipped") or 0) for e in listed)}


def under_lock(args: argparse.Namespace, root: Path) -> int:
    config = load_config(root)
    shards_py = (Path(args.scripts_dir) if args.scripts_dir else HERE) / "test_shards.py"
    n, where = args.shards, args.where
    folder = Path(args.out) / f"run-{datetime.now():%Y%m%d-%H%M%S}-{os.getpid()}"
    folder.mkdir(parents=True)
    print(f"results: {folder}{os.sep}", flush=True)
    if args.shards_line:
        print(args.shards_line, flush=True)
    selection = ["--only", *args.only] if args.only else []
    plan = shard_plan(root, shards_py, n, where, selection)
    per_file = float(config.get("file_timeout_seconds", 1800))
    margin = float(config.get("shard_margin_seconds", 300))
    base = [sys.executable, str(shards_py), "--root", str(root)]
    children: dict[int, tuple] = {}
    for k in range(1, n + 1):
        argv = ["run", "--shard", str(k), "--shards", str(n), "--where", where, "--no-rerun", "--out", str(folder),
                *selection]
        print(f"shard {k}/{n}: {' '.join(argv)}", flush=True)
        log_path = folder / f"shard-{k}-of-{n}.log"
        log = open(log_path, "w", encoding="utf-8")
        deadline = len(plan[k - 1]) * per_file + margin
        children[k] = (start(base + argv, root, log), log, log_path, time.monotonic(), deadline)
    commit = git_head(root) or "unknown"
    pending = set(children)
    while pending:
        for k in sorted(pending):
            proc, log, log_path, began, deadline = children[k]
            if proc.poll() is not None:
                pending.discard(k)
                log.close()
                print(f"shard {k}/{n} finished: exit {proc.returncode}, {time.monotonic() - began:.1f} s", flush=True)
            elif time.monotonic() - began > deadline:
                kill_tree(proc)
                pending.discard(k)
                log.close()
                record = crashed_shard(k, n, where, commit, time.monotonic() - began, plan[k - 1],
                                       log_path.read_text(encoding="utf-8", errors="replace"))
                write_json(folder / f"shard-{k}-of-{n}.json", record)
                missing = [e["file"] for e in record["files"] if e.get("why") == KILLED]
                say(f"local: shard {k} passed its deadline of {deadline:g} s and was killed; "
                    f"files without a result: {', '.join(missing) or 'none'}")
        if pending:
            time.sleep(POLL_SECONDS)
    failed: set[str] = set()
    for k in range(1, n + 1):
        shard = read_json(folder / f"shard-{k}-of-{n}.json") or {}
        failed |= {e["file"] for e in shard.get("files", []) if not e.get("passed") and e.get("why") != KILLED}
    limit = int(config.get("rerun_limit", 5))
    if len(failed) > limit:
        say(f"{len(failed)} files failed, more than the rerun limit {limit}; none rerun")
    elif failed:
        argv = ["run", "--files", *sorted(failed), "--rerun-pass", "--where", where, "--out", str(folder)]
        print(f"rerun pass: {' '.join(argv)}", flush=True)
        with open(folder / "rerun-pass.log", "w", encoding="utf-8") as log:
            try:
                proc = start(base + argv, root, log)
                try:
                    proc.wait(timeout=len(failed) * per_file + margin)
                except subprocess.TimeoutExpired:
                    kill_tree(proc)
                    say("local: the rerun pass passed its deadline and was killed; the failed files stay failed")
            except OSError as exc:
                say(f"local: the rerun pass could not start ({exc}); the failed files stay failed")
    argv = ["summarise", str(folder), "--shards", str(n)] + (["--state-dir", args.state_dir] if args.state_dir else [])
    done = subprocess.run(base + argv, cwd=root, capture_output=True, text=True, encoding="utf-8", errors="replace")
    summary_path = folder / "summary.json"
    summary = read_json(summary_path)
    if summary is not None and args.shard_count:
        summary["shard_count"] = json.loads(args.shard_count)
        write_json(summary_path, summary)
    sys.stdout.write(done.stdout)
    sys.stderr.write(done.stderr)
    return done.returncode


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", help="the brain root (default: the one holding this script)")
    parser.add_argument("--shards", type=int, help="the shard count; above the allowed one only with --override")
    parser.add_argument("--override", help="the reason to run more shards than this machine allows")
    parser.add_argument("--remainder", action="store_true",
                        help="run the files the kept runner summary lists as skipped or excluded")
    parser.add_argument("--commit", help="the commit of --remainder (default HEAD)")
    parser.add_argument("--files", nargs="+", action="extend", help="restrict the run to these test files")
    parser.add_argument("--name", help="the label of the full run (default shards)")
    parser.add_argument("--out", help="where run folders are made (default temp/test-shards/)")
    parser.add_argument("--state-dir", help="the state folder of full_run.py and the shard history")
    parser.add_argument("--timeout", type=float, default=DEFAULT_TIMEOUT,
                        help="seconds full_run.py waits for a run that holds the lock")
    parser.add_argument("--under-lock", action="store_true", help=argparse.SUPPRESS)
    parser.add_argument("--scripts-dir", help=argparse.SUPPRESS)  # E25's hanging stand-in only
    parser.add_argument("--where", choices=("local", "local-remainder"), default="local", help=argparse.SUPPRESS)
    parser.add_argument("--only", nargs="+", action="extend", help=argparse.SUPPRESS)
    parser.add_argument("--shard-count", help=argparse.SUPPRESS)
    parser.add_argument("--shards-line", help=argparse.SUPPRESS)
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        getattr(stream, "reconfigure", lambda **_: None)(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    try:
        root = Path(args.root).resolve() if args.root else find_root(HERE)
        if args.under_lock:
            if not args.shards or args.shards < 1:
                raise Refusal("--under-lock needs --shards N of 1 or more", 2)
            return under_lock(args, root)
        return outer(args, root)
    except Refusal as refusal:
        say(str(refusal))
        return refusal.code


if __name__ == "__main__":
    sys.exit(main())
