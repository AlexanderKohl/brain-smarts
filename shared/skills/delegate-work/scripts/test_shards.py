"""The mechanics' test suite in shards: the same command on a GitHub runner and on the computer.

  python test_shards.py list [--shards N] [--where WHERE] [--only FILE...] [--json]
  python test_shards.py run --shard K --shards N [--where WHERE] [--only FILE...] [--jobs J] [--out DIR]
         [--timeout SECONDS] [--rerun-limit N] [--no-rerun] [--cache-hit true|false] [--install-seconds S]
  python test_shards.py run --files FILE... [--rerun-pass] [--where WHERE] [--out DIR] ...
  python test_shards.py summarise DIR --shards N [--out PATH] [--state-dir PATH]
  python test_shards.py weigh SUMMARY.json...

Every `test_*.py` directly inside a folder named `tests` under shared/skills is a test file, named by
its repository-root path. Sharding is deterministic from the config
(shared/skills/delegate-work/config/test-shards.json) alone: the `serial` files are shard N of N, run
one after another; the others go longest-processing-time-first to shards 1..N-1 by weight. A file of
a `contained` folder runs inside one run_all.py container per run process; every other file runs as
`python -m unittest discover -s <folder> -p <file> -v` from the brain root. Standard library only.
Card CARD-20261210-210340, contract C1, C4 and C6.
"""

from __future__ import annotations

import argparse
import importlib.util
import json
import os
import platform
import re
import secrets
import socket
import statistics
import subprocess
import sys
import tempfile
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE))
import full_run  # noqa: E402  (default_state_dir and repo_key: the same state folder as the full-run lock)

CONFIG = Path("shared/skills/delegate-work/config/test-shards.json")
RUN_ALL = Path("shared/skills/manage-credentials/tests/run_all.py")
SKILLS = Path("shared/skills")
WHERES = ("runner", "local", "local-remainder")
RAN = re.compile(r"^Ran (\d+) tests? in", re.M)
SKIPPED = re.compile(r"skipped=(\d+)")
# A verbose line; a test with a docstring prints the docstring's first line before the outcome.
SKIP_LINE = re.compile(r"^(\S+) \((\S+)\)(?:\n[^\n]*?)? \.\.\. skipped '(.*)'$", re.M)
# A test that wrote to stderr puts FAIL or ERROR alone on a later line; the text between never crosses
# another test's line or a separator.
FAIL_LINE = re.compile(r"^(\S+) \((\S+)\)(?:\n[^\n]*?)? \.\.\. (?:[^\n]+\n(?:(?!\S+ \(\S+\)(?:$| \.\.\. )|={10}|-{10})"
                       r"[^\n]*\n)*?)?(FAIL|ERROR)$", re.M)
KILLED = "shard killed at its deadline"
HISTORY_WINDOW, HISTORY_RERUNS, SHRINK = 20, 3, 0.02


class Refusal(Exception):
    """A refusal of C6: the message is printed after `test_shards: ` and the exit code returned."""

    def __init__(self, message: str, code: int) -> None:
        super().__init__(message)
        self.code = code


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


def now_iso() -> str:
    """The local ISO timestamp of full_run.py, so every record of the state folder reads alike."""
    return full_run.now_stamp()


def write_json(path: Path, data: dict) -> None:
    """Replace path whole: a temporary name, then os.replace."""
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(f".{path.name}.{os.getpid()}.{secrets.token_hex(4)}.tmp")
    tmp.write_text(json.dumps(data, indent=2) + "\n", encoding="utf-8")
    os.replace(tmp, path)


# -- the test files and the plan ---------------------------------------------------------------------
def discover(root: Path) -> list[str]:
    found = {p.relative_to(root).as_posix() for p in (root / SKILLS).rglob("test_*.py")
             if p.is_file() and p.parent.name == "tests" and "__pycache__" not in p.parts}
    return sorted(found)


def normalise(root: Path, name: str) -> str:
    path = Path(name)
    if path.is_absolute():
        try:
            return path.resolve().relative_to(root.resolve()).as_posix()
        except ValueError:
            return path.as_posix()
    return name.replace("\\", "/").removeprefix("./").lstrip("/")


def named_files(root: Path, suite: list[str], names: list[str]) -> list[str]:
    chosen = sorted({normalise(root, n) for n in names})
    strangers = [n for n in chosen if n not in set(suite)]
    if strangers:
        raise Refusal(f"not a test file of the suite: {', '.join(strangers)}", 2)
    return chosen


def select(root: Path, config: dict, only: list[str] | None, where: str) -> tuple[list[str], dict[str, str]]:
    """The files of the run, and the files left out on the runner with their reasons."""
    suite = discover(root)
    if not suite:
        raise Refusal(f"no test files found under {root / SKILLS}", 2)
    files = named_files(root, suite, only) if only else suite
    excluded: dict[str, str] = {}
    if where == "runner":
        reasons = config.get("runner_excluded") or {}
        excluded = {f: reasons[f] for f in files if f in reasons}
        files = [f for f in files if f not in excluded]
    return files, excluded


def weight_of(config: dict) -> callable:
    weights = config.get("weights") or {}
    median = statistics.median(weights.values()) if weights else 1.0
    return lambda name: float(weights.get(name, median))


def plan_shards(files: list[str], shards: int, config: dict) -> list[list[str]]:
    """The files of each shard, in running order. With 2 or more shards the serial files are the
    last shard; the others go longest-processing-time-first to the least loaded of shards 1..N-1."""
    serial = set(config.get("serial") or [])
    ordinary = [f for f in files if f not in serial]
    last = sorted(f for f in files if f in serial)
    if shards == 1:
        return [sorted(ordinary) + last]
    weight = weight_of(config)
    plan: list[list[str]] = [[] for _ in range(shards - 1)]
    loads = [0.0] * (shards - 1)
    for name in sorted(ordinary, key=lambda f: (-weight(f), f)):
        index = min(range(shards - 1), key=lambda i: (loads[i], i))
        plan[index].append(name)
        loads[index] += weight(name)
    return [sorted(p) for p in plan] + [last]


def git_state(root: Path) -> tuple[str, bool]:
    def git(*args: str) -> str:
        done = subprocess.run(["git", *args], cwd=root, capture_output=True, text=True, timeout=60)
        if done.returncode != 0:
            raise OSError(done.stderr.strip())
        return done.stdout
    try:
        return git("rev-parse", "HEAD").strip(), bool(git("status", "--porcelain").strip())
    except (OSError, subprocess.SubprocessError):
        return "unknown", True


# -- running files -----------------------------------------------------------------------------------
def parse_output(output: str) -> dict:
    ran = RAN.findall(output)
    skips = [{"test": f"{m[0]} ({m[1]})", "reason": m[2]} for m in SKIP_LINE.findall(output)]
    counted = SKIPPED.findall(output)
    return {"tests": int(ran[-1]) if ran else 0,
            "skipped": int(counted[-1]) if counted else len(skips),
            "skips": sorted(skips, key=lambda s: s["test"]),
            "failed_tests": sorted({f"{m[0]} ({m[1]})" for m in FAIL_LINE.findall(output)})}


def run_plain(root: Path, name: str, timeout: float, env: dict[str, str]) -> tuple[int | None, str, float]:
    path = Path(name)
    started = time.monotonic()
    try:
        done = subprocess.run([sys.executable, "-m", "unittest", "discover", "-s", path.parent.as_posix(),
                               "-p", path.name, "-v"], cwd=root, timeout=timeout, env=env,
                              stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
                              encoding="utf-8", errors="replace")
        return done.returncode, done.stdout or "", time.monotonic() - started
    except subprocess.TimeoutExpired as exc:
        output = exc.stdout if isinstance(exc.stdout, str) else ""
        return None, output, time.monotonic() - started


def run_contained(folder: Path, name: str, timeout: float, env: dict[str, str]) -> tuple[int | None, str, float]:
    """A contained file as run_all.py's run_file starts it (`python -m unittest <stem>` in its folder of
    the container's brain copy), with -v after unittest so the output names each skipped and failed test.
    run_all.py stays unchanged: its fingerprint is part of the credential skill's version."""
    started = time.monotonic()
    try:
        done = subprocess.run([sys.executable, "-m", "unittest", "-v", Path(name).stem], cwd=folder,
                              timeout=timeout, env=env, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                              text=True, encoding="utf-8", errors="replace")
        return done.returncode, done.stdout or "", time.monotonic() - started
    except subprocess.TimeoutExpired as exc:
        output = exc.stdout if isinstance(exc.stdout, str) else ""
        return None, output, time.monotonic() - started


class Runner:
    """One `run` process: the files, their container (built once, when a contained file runs) and results."""

    def __init__(self, root: Path, config: dict, timeout: float, shard_label: str) -> None:
        self.root, self.config, self.timeout = root, config, timeout
        self.contained = [c.rstrip("/") for c in config.get("contained") or []]
        self.env = dict(os.environ, PYTHONIOENCODING="utf-8", BRAIN_TEST_SHARD=shard_label)
        self.run_all = None
        self.container: Path | None = None
        self.brain_copy: Path | None = None
        self.pipes: dict[str, str] = {}

    def folder_of(self, name: str) -> str | None:
        parent = Path(name).parent.as_posix()
        return parent if parent in self.contained else None

    def prepare(self, files: list[str]) -> None:
        inside = [f for f in files if self.folder_of(f)]
        if not inside:
            return
        spec = importlib.util.spec_from_file_location("run_all", self.root / RUN_ALL)
        if spec is None or spec.loader is None:
            raise Refusal(f"the config {self.root / CONFIG} cannot be read: no run_all.py at {self.root / RUN_ALL}", 2)
        module = importlib.util.module_from_spec(spec)
        sys.modules["run_all"] = module  # its dataclass looks itself up there while it is executed
        spec.loader.exec_module(module)
        self.run_all = module
        self.container = Path(tempfile.mkdtemp(prefix="brain-tests-"))
        module.build_brain(self.root / self.folder_of(inside[0]), self.container)
        self.brain_copy = self.container / "brain"  # build_brain copies the whole of shared/ there
        module.prepare_container(self.container)
        run_id = secrets.token_hex(4)
        self.pipes = {f: module.new_pipe_name(run_id, i) for i, f in enumerate(inside, start=1)}

    def remove(self) -> bool:
        if self.container is None or self.run_all is None:
            return True
        return bool(self.run_all.remove_container(self.container))

    def run_one(self, name: str) -> tuple[dict, str]:
        folder = self.folder_of(name)
        if folder:
            env = self.run_all.barrier_environment(self.container, self.pipes[name], os.environ)
            env.update(PYTHONIOENCODING="utf-8", BRAIN_TEST_SHARD=self.env["BRAIN_TEST_SHARD"])
            code, output, seconds = run_contained(self.brain_copy / folder, name, self.timeout, env)
        else:
            code, output, seconds = run_plain(self.root, name, self.timeout, self.env)
        parsed = parse_output(output)
        why = ""
        if code is None:
            why = f"no result within {self.timeout:.0f} s"
            say(f"{name}: no result within {self.timeout:.0f} s")
        elif code != 0:
            why = f"exit {code}"
        elif parsed["tests"] == 0:
            why = "ran no test"
            say(f"{name}: ran no test")
        entry = {"file": name, "tests": parsed["tests"], "skipped": parsed["skipped"],
                 "seconds": round(seconds, 1), "passed": not why, "why": why, "rerun": None,
                 "failed_tests": parsed["failed_tests"], "skips": parsed["skips"]}
        state = "ok   " if not why else "FAIL "
        print(f"{state} {name}: {entry['tests']} tests, {entry['skipped']} skipped, {seconds:.1f} s"
              + (f" ({why})" if why else ""), flush=True)
        print("file-result " + json.dumps(entry), flush=True)  # read back by the local run after a kill
        return entry, output

    def run_many(self, files: list[str], jobs: int) -> dict[str, tuple[dict, str]]:
        with ThreadPoolExecutor(max_workers=max(1, jobs)) as pool:
            return dict(zip(files, pool.map(self.run_one, files)))


def cmd_run(args: argparse.Namespace, root: Path) -> int:
    config = load_config(root)
    if args.rerun_pass and not args.files:
        raise Refusal("--rerun-pass needs --files", 2)
    if args.files and (args.shard is not None or args.only):
        raise Refusal("--shard and --only cannot be given with --files", 2)
    if not args.files:
        if args.shard is None or args.shards is None:
            raise Refusal("run needs --shard K and --shards N, or --files", 2)
        if args.shards < 1:
            raise Refusal(f"--shards {args.shards} is below 1", 2)
        if not 1 <= args.shard <= args.shards:
            raise Refusal(f"--shard {args.shard} is not within 1..{args.shards}", 2)
    if args.files:
        files, excluded = select(root, config, args.files, args.where)
        plan_files, serial_files, jobs = files, [], 1 if args.rerun_pass else args.jobs
        label, name = "files", ("rerun-pass.json" if args.rerun_pass else "files.json")
    else:
        files, excluded = select(root, config, args.only, args.where)
        shard_files = plan_shards(files, args.shards, config)[args.shard - 1]
        serial = set(config.get("serial") or [])
        if args.shards == 1:
            plan_files = [f for f in shard_files if f not in serial]
            serial_files = [f for f in shard_files if f in serial]
        elif args.shard == args.shards:
            plan_files, serial_files = [], shard_files
        else:
            plan_files, serial_files = shard_files, []
        jobs = args.jobs if plan_files else 1  # the serial files run one after another
        label, name = f"{args.shard}/{args.shards}", f"shard-{args.shard}-of-{args.shards}.json"
    timeout = args.timeout if args.timeout is not None else float(config.get("file_timeout_seconds", 1800))
    limit = args.rerun_limit if args.rerun_limit is not None else int(config.get("rerun_limit", 5))
    commit, dirty = git_state(root)
    runner = Runner(root, config, timeout, label)
    started, clock = now_iso(), time.monotonic()
    warnings: list[str] = []
    removed = True
    try:
        runner.prepare(plan_files + serial_files)
        results = runner.run_many(plan_files, jobs)
        for serial_file in serial_files:  # one after another, last
            results[serial_file] = runner.run_one(serial_file)
        failed = sorted(f for f, (entry, _) in results.items() if not entry["passed"])
        if failed and not (args.no_rerun or args.rerun_pass):
            if len(failed) > limit:
                message = f"{len(failed)} files failed, more than the rerun limit {limit}; none rerun"
                say(message)
                warnings.append(f"TS07 {message}")
            else:
                for failed_file in failed:  # alone, one after another, in name order
                    entry, output = runner.run_one(failed_file)
                    first_output = results[failed_file][1]
                    if entry["passed"]:
                        entry.update(rerun="passed", first_output=first_output)
                    else:
                        entry["rerun"] = "failed"
                    results[failed_file] = (entry, output)
    finally:
        removed = runner.remove()
    entries = [results[f][0] for f in sorted(results)]
    failed = [e["file"] for e in entries if not e["passed"]]
    result = {
        "shard": None if args.files else args.shard, "shards": None if args.files else args.shards,
        "where": args.where, "commit": commit, "tree_dirty": dirty, "python": platform.python_version(),
        "platform": sys.platform, "hostname": socket.gethostname(), "started": started, "finished": now_iso(),
        "seconds": round(time.monotonic() - clock, 1), "crashed": False, "cache_hit": args.cache_hit,
        "install_seconds": args.install_seconds, "jobs": jobs, "files": entries, "excluded": excluded,
        "failed": failed, "rerun_passed": [e["file"] for e in entries if e["rerun"] == "passed"],
        "warnings": warnings, "total_tests": sum(e["tests"] for e in entries),
        "total_skipped": sum(e["skipped"] for e in entries),
        "outputs": {f: results[f][1] for f in failed},
    }
    out = Path(args.out) if args.out else root / "temp" / "test-shards"
    write_json(out / name, result)
    print(f"{name}: {len(entries)} files, {result['total_tests']} tests, {len(failed)} failed "
          f"({result['seconds']:.0f} s, {jobs} at once)", flush=True)
    if not removed:
        say(f"the container could not be removed: {runner.container}")
        return 1
    return 1 if failed else 0


# -- history -----------------------------------------------------------------------------------------
def shards_folder(state_dir: str | None, root: Path) -> Path:
    base = Path(state_dir) if state_dir else full_run.default_state_dir()
    folder = base / full_run.repo_key(root.resolve()) / "shards"
    folder.mkdir(parents=True, exist_ok=True)
    return folder


def read_lines(path: Path, warnings: list[str]) -> list[dict]:
    """The JSON lines of path; a bad line is skipped with a warning."""
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    except OSError as exc:
        warnings.append(f"{path.name} cannot be read ({exc}); a new line is appended")
        return []
    lines: list[dict] = []
    for number, line in enumerate(text.splitlines(), start=1):
        if not line.strip():
            continue
        try:
            value = json.loads(line)
            if not isinstance(value, dict):
                raise ValueError("not an object")
            lines.append(value)
        except ValueError:
            warnings.append(f"{path.name} line {number} is not JSON and was skipped")
    return lines


def append_lines(path: Path, values: list[dict]) -> None:
    """Append one JSON object per line; a half-written last line must not swallow the first of them."""
    try:
        torn = path.stat().st_size > 0 and not path.read_bytes().endswith(b"\n")
    except OSError:
        torn = False
    with path.open("a", encoding="utf-8") as handle:
        if torn:
            handle.write("\n")
        for value in values:
            handle.write(json.dumps(value) + "\n")


def append_history(folder: Path, files: list[dict], where: str, commit: str, warnings: list[str]) -> None:
    """One line per file of a summary (C1 History); TS09 for a file that passed only when rerun."""
    path = folder / "history.jsonl"
    stamp = now_iso()
    append_lines(path, [{"file": f["file"], "time": stamp, "where": where, "commit": commit,
                         "result": f["result"]} for f in files])
    lines = read_lines(path, warnings)
    for name in sorted(f["file"] for f in files):
        recent = [line for line in lines if line.get("file") == name][-HISTORY_WINDOW:]
        reruns = sum(1 for line in recent if line.get("result") == "rerun")
        if reruns >= HISTORY_RERUNS:
            message = (f"warning: {name} passed only when rerun alone in {reruns} of its last {len(recent)} "
                       "runs; report it and fix it")
            say(message)
            warnings.append(f"TS09 {message}")


def append_last_runner(folder: Path, commit: str, where: str, total: int, warnings: list[str]) -> None:
    """One JSON line per runner summary in last-runner.json; TS08 when the count fell more than 2 %."""
    path = folder / "last-runner.json"
    previous = read_lines(path, warnings)
    if previous:
        before = previous[-1]
        count = int(before.get("total_tests") or 0)
        if total < count * (1 - SHRINK):
            message = (f"warning: the suite ran {total} tests, {count - total} fewer than the last recorded "
                       f"run ({count}, {before.get('time')})")
            say(message)
            warnings.append(f"TS08 {message}")
    append_lines(path, [{"commit": commit, "where": where, "total_tests": total, "time": now_iso()}])


# -- summarise ---------------------------------------------------------------------------------------
def read_result(path: Path) -> dict | None:
    try:
        value = json.loads(path.read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return value if isinstance(value, dict) else None


def parse_time(text: str | None) -> float | None:
    try:
        return datetime.fromisoformat(str(text)).timestamp()
    except ValueError:
        return None


def merge(shards: list[dict], rerun_pass: dict | None) -> dict:
    """The summary of C1 from shard results 1..N and the rerun pass, by the merge rule."""
    again = {e["file"]: e for e in (rerun_pass or {}).get("files", [])}
    warnings: list[str] = []
    for shard in shards:
        warnings.extend(shard.get("warnings") or [])
    files, failed_tests, outputs, skipped, crashed = [], [], {}, [], []
    excluded: dict[str, str] = {}
    failed_in_shard: set[str] = set()
    for shard in shards:
        excluded.update(shard.get("excluded") or {})
        killed = sorted(e["file"] for e in shard.get("files", []) if e.get("why") == KILLED)
        if shard.get("crashed"):
            crashed.append({"shard": shard.get("shard"), "files_without_result": killed})
        for entry in shard.get("files", []):
            name = entry["file"]
            if not entry.get("passed"):
                failed_in_shard.add(name)
            last, output = entry, (shard.get("outputs") or {}).get(name, "")
            if entry.get("passed"):
                result = "rerun" if entry.get("rerun") == "passed" else "ok"
            elif name in again and again[name].get("passed"):
                result, last = "rerun", again[name]
            else:
                result = "fail"
                if name in again:
                    last, output = again[name], (rerun_pass.get("outputs") or {}).get(name, "")
            files.append({"file": name, "result": result, "seconds": last.get("seconds", 0.0),
                          "tests": last.get("tests", 0), "skipped": last.get("skipped", 0)})
            if result == "fail":
                failed_tests.extend({"file": name, "test": t} for t in last.get("failed_tests") or [])
                if output:
                    outputs[name] = output
            skipped.extend({"file": name, "test": s["test"], "reason": s["reason"]} for s in last.get("skips") or [])
    for name in sorted(set(again) - failed_in_shard):
        warnings.append(f"{name} is in rerun-pass.json but did not fail in its shard; ignored")
    files.sort(key=lambda f: f["file"])
    starts = [t for t in (parse_time(s.get("started")) for s in shards) if t is not None]
    ends = [t for t in (parse_time(s.get("finished")) for s in shards + ([rerun_pass] if rerun_pass else []))
            if t is not None]
    hits = [s.get("cache_hit") for s in shards if s.get("cache_hit") is not None]
    installs = [s.get("install_seconds") for s in shards if s.get("install_seconds") is not None]
    failing = [f["file"] for f in files if f["result"] == "fail"]
    return {
        "commit": shards[0].get("commit"), "where": shards[0].get("where"), "shards": len(shards),
        "verdict": "failed" if failing or crashed else "passed",
        "total_tests": sum(f["tests"] for f in files), "total_skipped": sum(f["skipped"] for f in files),
        "seconds_wall": round(max(ends) - min(starts), 1) if starts and ends else 0.0,
        "seconds_sum": round(sum(float(s.get("seconds") or 0) for s in shards), 1),
        "files": files, "failed_tests": sorted(failed_tests, key=lambda t: (t["file"], t["test"])),
        "failed_files": failing, "rerun_passed": [f["file"] for f in files if f["result"] == "rerun"],
        "not_run": {"excluded": dict(sorted(excluded.items())),
                    "skipped": sorted(skipped, key=lambda s: (s["file"], s["test"]))},
        "crashed_shards": crashed, "cache_hit": (all(hits) if hits else None),
        "install_seconds": max(installs) if installs else None,
        "per_shard": [{"shard": s.get("shard"), "seconds": s.get("seconds"), "files": len(s.get("files", [])),
                       "tests": sum(e.get("tests", 0) for e in s.get("files", []))} for s in shards],
        "shard_count": None, "warnings": warnings, "outputs": dict(sorted(outputs.items())),
    }


def number(value: int) -> str:
    return f"{value:,}".replace(",", " ")


def duration(seconds: float) -> str:
    whole = int(round(seconds or 0))
    return f"{whole // 60} min {whole % 60} s" if whole >= 60 else f"{whole} s"


def format_block(summary: dict, url: str | None = None) -> str:
    """The printed block of C4, the same from summarise, the local run and read."""
    commit = str(summary.get("commit") or "unknown")[:7]
    where = summary.get("where")
    lines = [f"tests: {summary.get('verdict')}  commit {commit}  where {where}  {summary.get('shards')} shards  "
             f"wall {duration(summary.get('seconds_wall', 0))}  (sum {duration(summary.get('seconds_sum', 0))})"]
    excluded = summary.get("not_run", {}).get("excluded") or {}
    hit, install = summary.get("cache_hit"), summary.get("install_seconds")
    cache = "cache not recorded" if hit is None else ("cache warm" if hit else "cache cold")
    if install is not None:
        cache += f" (install {install:g} s)"
    lines.append(f"ran {number(summary.get('total_tests', 0))} tests, {number(summary.get('total_skipped', 0))} "
                 f"skipped, {len(excluded)} excluded; {cache}")
    named = {t["file"] for t in summary.get("failed_tests", [])}
    failures = [f"{t['file']}::{t['test'].split(' ')[0]} ({t['test'].split('(', 1)[-1].rstrip(')')})"
                for t in summary.get("failed_tests", [])]
    failures += [f"{f} (no failed test named)" for f in summary.get("failed_files", []) if f not in named]
    if failures:
        lines.append(f"failed ({len(failures)}): " + ", ".join(sorted(failures)))
    for crash in summary.get("crashed_shards", []):
        lines.append(f"crashed: shard {crash['shard']} was killed at its deadline; files without a result: "
                     + (", ".join(crash["files_without_result"]) or "none"))
    if summary.get("rerun_passed"):
        lines.append(f"passed when rerun alone ({len(summary['rerun_passed'])}): " + ", ".join(summary["rerun_passed"]))
    groups: dict[str, list[dict]] = {}
    for skip in summary.get("not_run", {}).get("skipped", []):
        groups.setdefault(skip["file"], []).append(skip)
    parts = {f: f"{f}: {len(s)} skipped, {s[0]['reason']}" for f, s in groups.items()}
    parts.update({f: f"{f}: excluded, {reason}" for f, reason in excluded.items()})
    if parts:
        place = "on the runner" if where == "runner" else "here"
        tests = sum(len(s) for s in groups.values())
        lines.append(f"did not run {place} ({number(tests)} tests, {len(parts)} files): "
                     + "; ".join(parts[f] for f in sorted(parts)))
    if summary.get("warnings"):
        lines.append("warnings: " + "; ".join(summary["warnings"]))
    if url:
        lines.append(f"run: {url}")
    return "\n".join(lines)


def cmd_summarise(args: argparse.Namespace, root: Path) -> int:
    load_config(root)
    if args.shards < 1:
        raise Refusal(f"--shards {args.shards} is below 1", 2)
    folder = Path(args.dir)
    shards = []
    for k in range(1, args.shards + 1):
        shard = read_result(folder / f"shard-{k}-of-{args.shards}.json")
        if shard is None:
            raise Refusal(f"summarise: shard {k} of {args.shards} is missing from {folder}", 2)
        shards.append(shard)
    commits = sorted({str(s.get("commit")) for s in shards})
    if len(commits) > 1:
        raise Refusal(f"summarise: shards disagree on commit ({', '.join(commits)})", 2)
    rerun_pass = read_result(folder / "rerun-pass.json") if (folder / "rerun-pass.json").exists() else None
    summary = merge(shards, rerun_pass)
    state = shards_folder(args.state_dir, root)
    if str(summary["where"]).startswith("local"):
        append_history(state, summary["files"], summary["where"], summary["commit"], summary["warnings"])
    if summary["where"] == "runner":
        append_last_runner(state, summary["commit"], summary["where"], summary["total_tests"], summary["warnings"])
    write_json(Path(args.out) if args.out else folder / "summary.json", summary)
    print(format_block(summary), flush=True)
    return 0 if summary["verdict"] == "passed" else 1


# -- weigh and list ----------------------------------------------------------------------------------
def cmd_weigh(args: argparse.Namespace, root: Path) -> int:
    config = load_config(root)
    seen: dict[str, list[float]] = {}
    for name in args.summaries:
        summary = read_result(Path(name))
        if summary is None:
            raise Refusal(f"the summary {name} cannot be read", 2)
        for entry in summary.get("files", []):
            seen.setdefault(entry["file"], []).append(float(entry.get("seconds") or 0))
    weights = dict(config.get("weights") or {})
    changed = 0
    for name, values in seen.items():
        value = round(sum(values) / len(values), 1)
        if weights.get(name) != value:
            changed += 1
        weights[name] = value
    config["weights"] = dict(sorted(weights.items()))
    write_json(root / CONFIG, config)
    print(f"{changed} weight{'' if changed == 1 else 's'} changed")
    return 0


def cmd_list(args: argparse.Namespace, root: Path) -> int:
    config = load_config(root)
    shards = args.shards if args.shards is not None else int(config.get("runner_shards", 1))
    if shards < 1:
        raise Refusal(f"--shards {shards} is below 1", 2)
    files, excluded = select(root, config, args.only, args.where)
    weight = weight_of(config)
    plan = [{"shard": k, "files": f, "weight": round(sum(weight(n) for n in f), 1)}
            for k, f in enumerate(plan_shards(files, shards, config), start=1)]
    if args.json:
        print(json.dumps({"shards": shards, "where": args.where, "plan": plan, "excluded": excluded}, indent=2))
        return 0
    for item in plan:
        empty = " (empty)" if not item["files"] else ""
        print(f"shard {item['shard']}/{shards}: {len(item['files'])} files, {item['weight']:g} s by weight{empty}")
    for item in plan:
        print(f"\nshard {item['shard']}/{shards}:")
        for name in item["files"]:
            print(f"  {name}")
    for name, reason in excluded.items():
        print(f"excluded on the runner: {name}: {reason}")
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--root", help="the brain root (default: the one holding this script)")
    sub = parser.add_subparsers(dest="command", required=True)

    def common(p: argparse.ArgumentParser) -> None:
        p.add_argument("--root", dest="sub_root", help=argparse.SUPPRESS)

    p = sub.add_parser("list", help="print the shards")
    common(p)
    p.add_argument("--shards", type=int)
    p.add_argument("--where", choices=WHERES, default="local")
    p.add_argument("--only", nargs="+", action="extend")
    p.add_argument("--json", action="store_true")
    p.set_defaults(func=cmd_list)
    p = sub.add_parser("run", help="run one shard, or named files")
    common(p)
    p.add_argument("--shard", type=int)
    p.add_argument("--shards", type=int)
    p.add_argument("--files", nargs="+", action="extend")
    p.add_argument("--rerun-pass", action="store_true")
    p.add_argument("--where", choices=WHERES, default="local")
    p.add_argument("--only", nargs="+", action="extend")
    p.add_argument("--jobs", type=int, default=1)
    p.add_argument("--out")
    p.add_argument("--timeout", type=float)
    p.add_argument("--rerun-limit", type=int)
    p.add_argument("--no-rerun", action="store_true")
    p.add_argument("--cache-hit", choices=("true", "false"))
    p.add_argument("--install-seconds", type=float)
    p.add_argument("--state-dir", help="accepted for symmetry; run never writes history")
    p.set_defaults(func=cmd_run)
    p = sub.add_parser("summarise", help="merge the shard results of a run")
    common(p)
    p.add_argument("dir")
    p.add_argument("--shards", type=int, required=True)
    p.add_argument("--out")
    p.add_argument("--state-dir")
    p.set_defaults(func=cmd_summarise)
    p = sub.add_parser("weigh", help="set the weights from summaries")
    common(p)
    p.add_argument("summaries", nargs="+")
    p.set_defaults(func=cmd_weigh)
    return parser


def main(argv: list[str] | None = None) -> int:
    args = build_parser().parse_args(argv)
    try:
        given = getattr(args, "sub_root", None) or args.root
        root = Path(given).resolve() if given else find_root(HERE)
        if getattr(args, "cache_hit", None) is not None:
            args.cache_hit = args.cache_hit == "true"
        return args.func(args, root)
    except Refusal as refusal:
        say(str(refusal))
        return refusal.code


if __name__ == "__main__":
    raise SystemExit(main())
