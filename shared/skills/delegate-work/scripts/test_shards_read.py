#!/usr/bin/env python3
"""Read the runner's verdict on the mechanics' full test suite for one commit (card C3).

  python shared/skills/delegate-work/scripts/test_shards_read.py --commit SHA [--repo OWNER/NAME]
          [--wait SECONDS] [--poll SECONDS] [--state-dir PATH] [--json] [--root PATH]

It finds the newest `tests.yml` run whose head commit is exactly SHA (`gh run list`), waits while it
runs, downloads its `summary` artifact, keeps a copy as `<state-dir>/<repo-key>/shards/runner-<sha>.json`
(for `test_shards_local.py --remainder`), prints the block of C4, and appends one `where: runner`
line per file to `history.jsonl` and the run to `last-runner.json` (both one JSON object per line).
`gh` is only read; no token is written or printed. `--root` names the repository (default: the brain
root above this script); `--json` prints one object instead of the block.

Exit codes: 0 passed for that exact commit; 1 failed (or TS13 after a failed run); 2 no run for the
commit (TS11) or TS13 after a cancelled or unknown run; 3 gh missing or signed out (TS10); 124 the
run was still going at the end of --wait (TS12). Standard library only, Windows and POSIX.
"""
from __future__ import annotations

import argparse
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
import time
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
WORKFLOW = "tests.yml"
LIST_FIELDS = "databaseId,status,conclusion,headSha,url,createdAt,updatedAt"
LIST_TIMEOUT = 30.0
DOWNLOAD_TIMEOUT = 300.0
FULL_SHA = re.compile(r"^[0-9a-f]{40}$")


def brain_root(start: Path) -> Path:
    for folder in (start, *start.parents):
        if (folder / "CONTRACT.md").is_file():
            return folder
    raise SystemExit("test_shards: no CONTRACT.md above " + str(start))


def load(name: str, path: Path):
    spec = importlib.util.spec_from_file_location(name, path)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


BRAIN = brain_root(HERE)
ci_status = load("ci_status", BRAIN / "shared" / "skills" / "repository-preflight" / "scripts" / "ci_status.py")
sys.path.insert(0, str(HERE))
import full_run  # noqa: E402  (default_state_dir, repo_key and now_stamp: the state folder of the lock)
# The history, the state folder and the printed block are the runner's own, so both writers agree.
from test_shards import (append_history, append_last_runner, append_lines, format_block,  # noqa: E402
                         read_lines, shards_folder)


class Stop(Exception):
    """A refusal of the error table: message (without prefix) and exit code."""

    def __init__(self, message: str, code: int):
        super().__init__(message)
        self.code = code


def say(message: str) -> None:
    print(f"test_shards: {message}", file=sys.stderr, flush=True)


def gh_environment() -> dict:
    """The environment ci_status.latest_run gives gh: no prompt, no update notice, no colour."""
    return {**os.environ, "GH_PROMPT_DISABLED": "1", "GH_NO_UPDATE_NOTIFIER": "1", "NO_COLOR": "1"}


def gh(binary: str, args: list[str], timeout: float) -> subprocess.CompletedProcess | None:
    try:
        return subprocess.run([binary, *args], capture_output=True, text=True, encoding="utf-8",
                              errors="replace", stdin=subprocess.DEVNULL, env=gh_environment(), timeout=timeout)
    except (OSError, subprocess.TimeoutExpired):
        return None


def full_commit(root: Path, sha: str) -> str:
    if FULL_SHA.match(sha.lower()):
        return sha.lower()
    done = subprocess.run(["git", "-C", str(root), "rev-parse", "--verify", "--quiet", sha + "^{commit}"],
                          capture_output=True, text=True, encoding="utf-8", errors="replace")
    return done.stdout.strip().lower() if done.returncode == 0 and done.stdout.strip() else sha


def newest_run(binary: str, repo: str, sha: str) -> dict | None:
    done = gh(binary, ["run", "list", "--repo", repo, "--workflow", WORKFLOW, "--commit", sha, "--limit", "5",
                       "--json", LIST_FIELDS], LIST_TIMEOUT)
    if done is None or done.returncode:
        raise Stop("read: gh is not installed or not signed in; install it and run gh auth login", 3)
    try:
        runs = json.loads(done.stdout or "[]")
    except json.JSONDecodeError:
        runs = []
    # The SHA is compared whole: a run for another commit is never taken. Newest first by creation.
    mine = [r for r in runs if isinstance(r, dict) and str(r.get("headSha") or "").lower() == sha]
    mine.sort(key=lambda r: (str(r.get("createdAt") or ""), int(r.get("databaseId") or 0)), reverse=True)
    return mine[0] if mine else None


def wait_for(binary: str, repo: str, sha: str, wait: float, poll: float) -> dict:
    began = time.monotonic()
    run = newest_run(binary, repo, sha)
    if run is None:
        raise Stop(f"read: no tests run found for commit {sha} in {repo}", 2)
    while run.get("status") != "completed":
        if time.monotonic() - began >= wait:
            raise Stop(f"read: the run for {sha} is still {run.get('status')} after {wait:g} s: {run.get('url')}", 124)
        time.sleep(max(0.0, min(poll, wait - (time.monotonic() - began))))
        run = newest_run(binary, repo, sha) or run
    return run


def download_summary(binary: str, repo: str, run: dict) -> dict | None:
    with tempfile.TemporaryDirectory(prefix="test-shards-read-") as tmp:
        done = gh(binary, ["run", "download", str(run.get("databaseId")), "--repo", repo, "--name", "summary",
                           "--dir", tmp], DOWNLOAD_TIMEOUT)
        if done is None or done.returncode:
            return None
        try:
            summary = json.loads((Path(tmp) / "summary.json").read_text(encoding="utf-8"))
        except (OSError, ValueError):
            return None
    if not isinstance(summary, dict) or summary.get("verdict") not in ("passed", "failed"):
        return None
    return summary


def record(folder: Path, sha: str, summary: dict, raw: str) -> list[str]:
    """Keep the summary, append history and last-runner.json; return the TS08/TS09 and file warnings.
    TS08 and TS09 are printed by the runner's functions as they are found."""
    keep = folder / f"runner-{sha}.json"
    tmp = keep.with_name(f".{keep.name}.{os.getpid()}.tmp")
    tmp.write_text(raw, encoding="utf-8")
    os.replace(tmp, keep)
    warnings: list[str] = []
    files = [{"file": str(entry.get("file")), "result": entry.get("result")}
             for entry in summary.get("files") or [] if isinstance(entry, dict)]
    append_history(folder, files, "runner", sha, warnings)
    append_last_runner(folder, sha, "runner", int(summary.get("total_tests") or 0), warnings)
    return warnings


def wall_seconds(run: dict) -> float | None:
    try:
        start = datetime.fromisoformat(str(run["createdAt"]).replace("Z", "+00:00"))
        end = datetime.fromisoformat(str(run["updatedAt"]).replace("Z", "+00:00"))
    except (KeyError, ValueError):
        return None
    return max(0.0, (end - start).total_seconds())


def block(summary: dict, sha: str, run: dict, warnings: list[str]) -> str:
    """The printed block of C4 by the runner's format_block: this commit, the run's own wall time, the
    warnings of this read and the run's URL."""
    wall = wall_seconds(run)
    shown = {**summary, "commit": sha, "where": summary.get("where") or "runner",
             "warnings": sorted(set(summary.get("warnings") or []) | set(warnings))}
    if wall is not None:
        shown["seconds_wall"] = wall
    return format_block(shown, run.get("url"))


def read(args) -> int:
    root = Path(args.root).resolve() if args.root else BRAIN
    binary = shutil.which("gh")
    if not binary:
        raise Stop("read: gh is not installed or not signed in; install it and run gh auth login", 3)
    repo = args.repo or ci_status.github_repository(root)
    if not repo:
        raise Stop(f"read: no tests run found for commit {args.commit} in (no GitHub origin at {root})", 2)
    sha = full_commit(root, args.commit)
    run = wait_for(binary, repo, sha, args.wait, args.poll)
    summary = download_summary(binary, repo, run)
    conclusion = run.get("conclusion") or "unknown"
    if summary is None:
        raise Stop(f"read: the summary artifact of run {run.get('databaseId')} is missing or unreadable; "
                   f"the run's conclusion is {conclusion}", 1 if conclusion in ci_status.FAILED else 2)
    folder = shards_folder(args.state_dir, root)
    warnings = record(folder, sha, summary, json.dumps(summary, indent=2, ensure_ascii=False))
    code = 0 if summary.get("verdict") == "passed" else 1
    for warning in warnings:
        if not warning.startswith(("TS08 ", "TS09 ")):  # those two the runner's functions printed already
            say(warning)
    if args.json:
        print(json.dumps({"commit": sha, "repo": repo, "exit": code, "warnings": sorted(warnings),
                          "run": {"id": run.get("databaseId"), "url": run.get("url"), "conclusion": conclusion,
                                  "wall_seconds": wall_seconds(run)}, "summary": summary}, indent=2))
    else:
        print(block(summary, sha, run, warnings))
    return code


def main(argv: list[str] | None = None) -> int:
    sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--commit", required=True)
    parser.add_argument("--repo")
    parser.add_argument("--wait", type=float, default=1800.0)
    parser.add_argument("--poll", type=float, default=10.0)
    parser.add_argument("--state-dir")
    parser.add_argument("--json", action="store_true")
    parser.add_argument("--root", help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    try:
        return read(args)
    except Stop as stop:
        say(str(stop))
        return stop.code


if __name__ == "__main__":
    sys.exit(main())
