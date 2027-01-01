"""The real run of task numbers (card C10, T37): two computers, their session copies, many processes, lost replies.

Run from the brain root, by hand and by the conductor after every change to the reservation:
    python shared/skills/tasks/scripts/tests/real_run_numbers.py [--processes 2] [--each 3] [--lost 0.25]

In a new folder `brain-real-run-*` under the system's temporary folder it makes two bare remotes (the
mechanics and the memory), two computers (computer A, the brain that published them, and computer B, a second
clone of both) and one session copy of each, made by `session.py start`. All four folders hold staged, unstaged
and untracked work in both repositories. In each folder `--processes` processes wait for one gate and then
create `--each` tasks through `task_new.create(..., update_state=False)`: the reservation is the product's own
code. Each process wraps `task_remote.ask` so that the answer to a push is thrown away after the push has run,
with the chance `--lost`, and with half that chance a push is not sent, each at most once for one commit. A
fetch is never touched, so every loss can be settled by looking, and the harness makes no fallback of its own.

**It keeps away from live data.** Before the gate opens, and in every process before its first task, every
repository's `origin` and top folder must lie inside the run's folder, no `CONTRACT.md` may stand above that
folder, and Git must read the run's own empty global configuration and no system one, so that no credential
helper exists. Otherwise it prints `refused: <what>` and exits 2 before anything is pushed. `--origin-outside`
points computer B's memory at a path outside the run's folder, to show that refusal (E38).

**It passes** when every identifier given is unique across both computers, reserved or not; every reserved one is
on the remote's chain; the numbers fall all the way from tip to root; every given task has its record; HEAD,
branch, index, refs and the open work of all four folders are as before, the new records apart; and at most one
try in ten ended in M21 or in a claim on this computer only (M01). Exit 0, else 1. **It proves its clean-up:**
the folder is gone and the temporary folder holds as many `brain-real-run-*` folders as before; else exit 1.
Every name here is invented (SMART-RULE-0008).
"""

from __future__ import annotations

import argparse
import collections
import json
import os
import random
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from brainfix import NOW, SESSION, Brain, _writable_again  # noqa: E402

import task_counter  # noqa: E402
import task_new  # noqa: E402
import task_remote  # noqa: E402

PREFIX = "brain-real-run-"
AUTHOR, YEAR = "sam", int(NOW[:4])
READY_SECONDS = 120        # for every process to be ready at the gate
RUN_SECONDS = 900          # for every process to finish its tasks
CLEAN_SECONDS = 10         # for the run's folder to go
LOCAL = 30                 # one local Git call of the harness


def plain(repo: Path, *args: str) -> subprocess.CompletedProcess:
    """A local Git call of the harness itself; the reservation never goes through here."""
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, timeout=LOCAL)


def must(repo: Path, *args: str) -> str:
    done = plain(repo, *args)
    if done.returncode:
        raise RuntimeError(f"git {' '.join(args)} in {repo}: {done.stderr.strip()}")
    return done.stdout


def inside(path: Path, run: Path) -> bool:
    try:
        path.resolve().relative_to(run.resolve())
        return True
    except ValueError:
        return False


def repositories(roots: list[Path]) -> list[Path]:
    return [repo for root in roots for repo in (root, root / "memory")]


def refusal(run: Path, roots: list[Path]) -> str | None:
    """What keeps this run from being proved away from live data; None when nothing does."""
    empty = run / "empty.gitconfig"
    if os.environ.get("GIT_CONFIG_NOSYSTEM") != "1":
        return "GIT_CONFIG_NOSYSTEM is not 1"
    named = os.environ.get("GIT_CONFIG_GLOBAL", "")
    if not named or Path(named).resolve() != empty.resolve() or not empty.is_file() or empty.stat().st_size:
        return f"GIT_CONFIG_GLOBAL does not name the run's own empty file {empty}"
    for parent in run.resolve().parents:
        if (parent / "CONTRACT.md").exists():
            return f"{parent / 'CONTRACT.md'} stands above the run's folder"
    for repo in repositories(roots):
        top, origin = plain(repo, "rev-parse", "--show-toplevel"), plain(repo, "remote", "get-url", "origin")
        if top.returncode or not inside(Path(top.stdout.strip()), run):
            return f"the top folder of {repo} is not inside {run}"
        address = origin.stdout.strip()
        if origin.returncode or "://" in address or not inside(Path(address), run):
            return f"the origin of {repo} ({address or 'none'}) is not inside {run}"
    return None


# ---------------------------------------------------------------- one process


def lossy(chance: float, rng: random.Random, losses: collections.Counter):
    """`task_remote.ask` with lost pushes: after the push has run its answer is thrown away, with the chance
    `chance`; with half that chance it is not sent. Each at most once for one commit; a fetch is never touched."""
    real, spent = task_remote.ask, set()

    def ask(folder: Path, *args: str, **asked) -> task_remote.Answer:
        if args and args[0] == "push":
            commit = args[-1].split(":", 1)[0]
            if commit not in spent:
                draw = rng.random()
                if draw < chance * 1.5:
                    spent.add(commit)
                    if draw < chance:
                        real(folder, *args, **asked)
                    losses["reply lost" if draw < chance else "push not sent"] += 1
                    return task_remote.Answer(None, "", "no answer in 10 s (the real run threw it away)")
        return real(folder, *args, **asked)
    return ask


def child(root: Path, run: Path, gate: Path, ready: Path, each: int, chance: float, name: str) -> int:
    why = refusal(run, [root])
    if why:
        print(f"refused: {why}")
        return 2
    rng, losses, taken, lost = random.Random(name), collections.Counter(), [], [0]
    task_remote.ask = lossy(chance, rng, losses)
    real_take = task_new.take

    def take(*asked, **named):
        try:
            number = real_take(*asked, **named)
        except task_counter.Overtaken as stopped:
            lost[0] += getattr(stopped, "lost", 0)
            raise
        taken.append(number)
        lost[0] += number.lost
        return number
    task_new.take = take                       # `create` does not return `Taken.lost`
    ready.write_text("ready", encoding="utf-8")
    end = time.monotonic() + READY_SECONDS
    while not gate.exists():
        if time.monotonic() > end:
            print("refused: the gate never opened")
            return 2
        time.sleep(0.005)
    rows = []
    for n in range(each):
        start = time.monotonic()
        try:
            paths, _said = task_new.create(root, f"Real run {name} task {n + 1}", now=NOW, update_state=False)
            got = taken[-1]
            rows.append({"id": got.id, "reserved": got.reserved, "path": str(paths[0]), "notes": got.notes,
                         "seconds": round(time.monotonic() - start, 2)})
        except ValueError as err:
            rows.append({"error": str(err), "seconds": round(time.monotonic() - start, 2)})
    print(json.dumps({"name": name, "rows": rows, "lost": lost[0], "losses": dict(losses)}))
    return 0


# ---------------------------------------------------------------- the run


def open_work(roots: list[Path]) -> None:
    """A staged, an unstaged and an untracked file in every repository of the four folders."""
    for repo in repositories(roots):
        (repo / "real-run-staged.md").write_text("staged, not committed\n", encoding="utf-8")
        must(repo, "add", "real-run-staged.md")
        tracked = repo / ("OWNER.md" if repo.name == "memory" else "CONTRACT.md")
        with tracked.open("a", encoding="utf-8") as file:
            file.write("\nChanged, not staged.\n")
        (repo / "real-run-loose.md").write_text("untracked\n", encoding="utf-8")


def position(repo: Path) -> dict:
    """What a session could notice in a repository: HEAD, branch, index, refs and open work."""
    refs = [line for line in must(repo, "for-each-ref", "--format=%(refname) %(objectname)").splitlines()
            if not line.startswith("refs/brain-seen/")]
    return {"head": must(repo, "rev-parse", "HEAD"), "branch": must(repo, "symbolic-ref", "HEAD"),
            "index": must(repo, "ls-files", "--stage"), "refs": refs,
            "status": set(must(repo, "status", "--porcelain", "--untracked-files=all").splitlines())}


def computers(brain: Brain, run: Path) -> list[Path]:
    """Computer A, its session copy alpha, computer B and its session copy beta: four brain roots."""
    second = brain.second_computer()
    folder = run / "sessions-b"
    done = subprocess.run([sys.executable, str(SESSION), "--root", str(second), "start", "beta", "--sessions",
                           str(folder)], capture_output=True, text=True, encoding="utf-8", timeout=RUN_SECONDS)
    if done.returncode:
        raise RuntimeError(done.stdout + done.stderr)
    return [brain.root, brain.session_copy("alpha"), second, folder / "beta"]


def real_run(run: Path, args) -> int:
    empty = run / "empty.gitconfig"
    empty.write_bytes(b"")
    for key in [k for k in os.environ if k.startswith("GIT_")]:
        del os.environ[key]                     # a hook's or a shell's settings never reach this run
    os.environ.update(GIT_CONFIG_GLOBAL=str(empty), GIT_CONFIG_NOSYSTEM="1", GIT_TERMINAL_PROMPT="0")
    tempfile.tempdir = str(run)                 # the fixture's folder lies inside the run's folder
    try:
        brain = Brain()
    finally:
        tempfile.tempdir = None
    brain.publish()
    roots = computers(brain, run)
    if args.origin_outside:
        outside = Path(tempfile.gettempdir()) / f"{PREFIX}outside" / "memory.git"     # never made
        must(roots[2] / "memory", "remote", "set-url", "origin", str(outside))
    why = refusal(run, roots)
    if why:
        print(f"refused: {why}")
        print(f"counter on the remote: {brain.counter(AUTHOR, YEAR) or 'none'}; nothing was pushed")
        return 2
    open_work(roots)
    before = {repo: position(repo) for repo in repositories(roots)}
    gate, running = run / "gate", []
    for root in roots:
        for n in range(args.processes):
            name = f"{root.name}-{n + 1}" if root.name != "brain" else f"{root.parent.name}-{n + 1}"
            ready = run / f"ready-{len(running)}"
            running.append((ready, subprocess.Popen(
                [sys.executable, str(Path(__file__).resolve()), "child", str(root), str(run), str(gate), str(ready),
                 str(args.each), str(args.lost), name], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True,
                encoding="utf-8")))
    end = time.monotonic() + READY_SECONDS
    while not all(ready.exists() or process.poll() is not None for ready, process in running):
        if time.monotonic() > end:
            break
        time.sleep(0.05)
    why = refusal(run, roots) or next((f"a process was not ready at the gate ({ready.name})"
                                       for ready, _ in running if not ready.exists()), None)
    if why:
        for _, process in running:
            process.kill()
            process.communicate()
        print(f"refused: {why}")
        return 2
    started = time.monotonic()
    gate.write_text("go", encoding="utf-8")
    results, broken = [], []
    for _, process in running:
        out, err = process.communicate(timeout=RUN_SECONDS)
        if process.returncode:
            broken.append(f"exit {process.returncode}: {(out + err).strip()[-400:]}")
        else:
            results.append(json.loads(out.strip().splitlines()[-1]))
    return verdict(brain, roots, before, results, broken, time.monotonic() - started)


def verdict(brain: Brain, roots: list[Path], before: dict, results: list[dict], broken: list[str],
            seconds: float) -> int:
    rows = [row for result in results for row in result["rows"]]
    given = [row for row in rows if "id" in row]
    ids = [row["id"] for row in given]
    chain = brain.counter(AUTHOR, YEAR)
    reserved = [row for row in given if row["reserved"]]
    fallbacks = [row for row in given if not row["reserved"]]
    overtaken = [row for row in rows if "error" in row and row["error"].startswith("no number could be reserved in ")]
    other = [row["error"] for row in rows if "error" in row and row not in overtaken]
    missing = [row["id"] for row in given if not Path(row["path"]).is_file()
               or f"\nid: {row['id']}\n" not in Path(row["path"]).read_text(encoding="utf-8")]
    changed = []
    for repo, was in before.items():
        now = position(repo)
        new = {f"?? {Path(row['path']).relative_to(repo).as_posix()}" for row in given
               if repo.name == "memory" and Path(row["path"]).is_relative_to(repo)}
        for key in ("head", "branch", "index", "refs"):
            if now[key] != was[key]:
                changed.append(f"{repo}: {key}")
        if now["status"] != was["status"] | new:
            changed.append(f"{repo}: status {sorted(now['status'] ^ (was['status'] | new))}")
    losses = collections.Counter()
    for result in results:
        losses.update(result["losses"])
    checks = [
        ("processes that ended well", f"{len(results)} of {len(results) + len(broken)}", not broken),
        ("tries", str(len(rows)), bool(rows)),
        ("identifiers given, all unique", f"{len(ids)}, {len(set(ids))} unique", len(ids) == len(set(ids))),
        ("reserved ones on the remote's chain", f"{len(reserved)}, {sum(int(r['id'][-4:]) in chain for r in reserved)}"
         " on it", all(int(row["id"][-4:]) in chain for row in reserved)),
        ("the chain falls from tip to root", f"{len(chain)} commits, {chain[:1] and chain[0]} to "
         f"{chain[-1:] and chain[-1]}", bool(chain) and all(x > y for x, y in zip(chain, chain[1:]))),
        ("every given task has its record", f"{len(given) - len(missing)} of {len(given)}", not missing),
        ("HEAD, branch, index, refs and open work as before", f"{len(before) - len({c.split(':')[0] for c in changed})}"
         f" of {len(before)} repositories", not changed),
        ("M21 and fallbacks (M01), at most one try in ten", f"{len(overtaken)} M21, {len(fallbacks)} M01",
         (len(overtaken) + len(fallbacks)) * 10 <= len(rows)),
        ("other errors", str(len(other)), not other),
        ("pushes lost to another reservation (Taken.lost)", str(sum(r["lost"] for r in results)), True),
        ("pushes whose reply was thrown away", str(losses["reply lost"]), True),
        ("pushes not sent", str(losses["push not sent"]), True),
        ("seconds from the gate to the last process", f"{seconds:.1f}", True),
    ]
    width = max(len(name) for name, _, _ in checks)
    print(f"{'check'.ljust(width)}  {'found'.ljust(24)}  verdict")
    for name, found, good in checks:
        print(f"{name.ljust(width)}  {found.ljust(24)}  {'pass' if good else 'FAIL'}")
    for line in broken + other + changed + [f"no record for {tid}" for tid in missing]:
        print(f"  {line}")
    return 0 if all(good for _, _, good in checks) else 1


def remove(run: Path) -> None:
    handler = {"onexc" if sys.version_info >= (3, 12) else "onerror": _writable_again}
    end = time.monotonic() + CLEAN_SECONDS
    while run.exists() and time.monotonic() < end:
        shutil.rmtree(run, **handler)
        if run.exists():
            time.sleep(0.2)


def ours() -> int:
    return sum(1 for path in Path(tempfile.gettempdir()).glob(f"{PREFIX}*") if path.is_dir())


def main(argv: list[str]) -> int:
    if argv[:1] == ["child"]:
        root, run, gate, ready, each, chance, name = argv[1:]
        return child(Path(root), Path(run), Path(gate), Path(ready), int(each), float(chance), name)
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("--processes", type=int, default=2, help="processes in each of the four folders")
    parser.add_argument("--each", type=int, default=3, help="tasks each process creates")
    parser.add_argument("--lost", type=float, default=0.25, help="the chance that a push's answer is thrown away")
    parser.add_argument("--origin-outside", action="store_true",
                        help="point computer B's memory outside the run's folder, to show the refusal (E38)")
    args = parser.parse_args(argv)
    if args.processes < 1 or args.each < 1 or not 0 <= args.lost <= 0.5:
        parser.error("--processes and --each are at least 1, --lost is 0 to 0.5")
    before = ours()
    run = Path(tempfile.mkdtemp(prefix=PREFIX))
    print(f"run folder: {run}")
    code = 1
    try:
        code = real_run(run, args)
    finally:
        remove(run)
        after = ours()
        gone = not run.exists() and after == before
        print(f"clean-up: the run's folder is {'gone' if not run.exists() else 'STILL THERE'}; {PREFIX}* folders in "
              f"the temporary folder before {before}, after {after}")
    return code if gone else 1


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
