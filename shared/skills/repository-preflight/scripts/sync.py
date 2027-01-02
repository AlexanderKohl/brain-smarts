#!/usr/bin/env python3
"""Start from the latest (SMART-RULE-0034): bring every brain repository up to date with `origin`.

    python shared/skills/repository-preflight/scripts/sync.py [--also <repo>]... [--no-merge] [--json]

For the mechanics (the brain root), the skill library (`library/`) and the memory (`memory/`) –
and any project repository named with `--also` – it fetches `origin` and, for the checked-out
branch:

- only behind, no uncommitted changes: fast-forwards it;
- diverged (commits on both sides), no uncommitted changes, a brain repository in the shared
  checkout: merges it, through `session.py`'s merge – in a session copy whose branch begins at the
  local commit, `origin` is merged in (a merge commit; a conflicting generated file is rebuilt),
  preflight is run, the result is pushed (never forced, retried when `origin` moves on) and the
  shared checkout is fast-forwarded to it. The shared checkout is never merged into. A conflict in
  a hand-written file, a failed preflight or a push refused three times stops it: the copy is kept
  with the merge in progress, the shared checkout is unchanged, and it says so;
- diverged in a project repository (`--also`), in a session copy, or with `--no-merge`: changes
  nothing and says so – a project repository follows its own merge routine, and a session copy is
  merged by `session.py finish`;
- behind or diverged with uncommitted changes: changes nothing and says so, because they may be
  another session's work (SMART-RULE-0034);
- ahead only: says how many commits are not pushed yet;
- `origin` unreachable: says so.

Then, when every brain repository is current and the owner's setting `follow_upstream` is true
(SMART-RULE-0032), it merges `upstream/main` into the mechanics and the library with the same
routine (`upstream_merge.py`), records each merge in `/memory/governance/upstream-merges.md` and
prints one summary line per merge. When the setting is false or absent nothing more happens, as
before. `--no-merge` skips it.

It never rebases, resets, stashes or discards anything, and never forces a push. Untracked files
do not count as changes; a fast-forward that would overwrite one fails in Git and is reported.
Exit code 0 when every repository is up to date (or was fast-forwarded or merged), 1 when one
needs attention or could not be checked.

After the repositories it also nudges: a cloned repository under the owner's `project_repos_root`
that carries `brain/JOINING.md` (a shared project's joining manifest) but has no pointer node in
this memory, or a shared board the manifest lists that is not registered, is reported as
`not joined` with the join command (`/shared/skills/join-project/`). A nudge never changes the
exit code: joining is the person's own step.

Last, after its repository lines, it prints one line per reminder task that has come due,
`reminder: <title> – <ID>, due <date>; when done: python shared/skills/tasks/scripts/tasks.py done <ID>`,
read through `tasks.py reminders` (the tasks skill), and includes them in `--json`. A reminder read
that fails prints `reminder: could not be read (<reason>)` and never changes the exit code.

After the reminders it prints one line, also beginning `reminder:`, for each date-bound field of
the owner profile whose date has passed (`lapsed_profile_dates`): a front-matter field of
`/memory/OWNER.md` whose name ends in `_until`. The session-start hook prints the same lines.
"""

from __future__ import annotations

import argparse
import datetime
import json
import os
import re
import subprocess
import sys
import time
from pathlib import Path


def git(repo: Path, *args: str, timeout: float | None = None) -> subprocess.CompletedProcess:
    return subprocess.run(["git", "-C", str(repo), *args], capture_output=True, text=True, encoding="utf-8",
                          timeout=timeout)


LOCKED = ("cannot lock ref", "index.lock", "Unable to create")   # git's words when another git holds a lock


def fetch(repo: Path, timeout: float | None = None, tries: int = 3, pause: float = 1.0) -> subprocess.CompletedProcess:
    """`git fetch --quiet origin`, tried again when another fetch of the same repository held a lock.

    Two fetches of one repository that both find something new collide: the loser ends with
    "cannot lock ref". The session start's sync runs beside a thread's own first commands
    (shared_sync.py), so every fetch of `origin` in this skill goes through here. `timeout` bounds
    all the tries together and raises subprocess.TimeoutExpired, as git() does."""
    end = None if timeout is None else time.monotonic() + timeout
    for attempt in range(1, tries + 1):
        done = git(repo, "fetch", "--quiet", "origin", timeout=None if end is None else max(end - time.monotonic(), 0.1))
        if done.returncode == 0 or attempt == tries or not any(word in (done.stderr or "") for word in LOCKED):
            return done
        time.sleep(pause)
    return done


def brain_root(start: Path) -> Path | None:
    for folder in (start, *start.parents):
        if (folder / "CONTRACT.md").is_file():
            return folder
    return None


def repositories(root: Path, also: list[Path]) -> list[tuple[str, Path]]:
    found = [("mechanics", root)]
    for name in ("library", "memory"):
        if (root / name / ".git").exists():
            found.append((name, root / name))
    found += [(path.name, path) for path in also]
    return found


def is_session_copy(repo: Path) -> bool:
    """A linked worktree (a session copy), as opposed to the repository's main checkout."""
    dirs = [git(repo, "rev-parse", "--path-format=absolute", flag).stdout.strip()
            for flag in ("--git-dir", "--git-common-dir")]
    return all(dirs) and Path(dirs[0]).resolve() != Path(dirs[1]).resolve()


def sync_one(name: str, repo: Path, merge_from: Path | None = None, project: bool = False,
             fetch_timeout: float | None = None) -> dict:
    """What happened to one repository, as {name, state, detail, ok}.

    `merge_from` is the brain root of the shared checkout when a diverged branch may be merged
    (SMART-RULE-0034); without it a diverged branch is only reported. `project` marks a project
    repository, whose own merge routine applies. `fetch_timeout` (seconds) bounds the fetch, for
    the session-start hook's time budget; a fetch that takes longer counts as unreachable.
    """
    def result(state: str, detail: str, ok: bool) -> dict:
        return {"name": name, "path": str(repo), "state": state, "detail": detail, "ok": ok}

    if not (repo / ".git").exists():
        return result("not a repository", "no .git here", False)
    if git(repo, "remote", "get-url", "origin").returncode:
        return result("no origin", "nothing to fetch from", False)
    try:
        fetched = fetch(repo, timeout=fetch_timeout)
    except subprocess.TimeoutExpired:
        return result("unreachable", f"fetching origin took longer than {fetch_timeout:.0f} s", False)
    if fetched.returncode:
        return result("unreachable", "could not fetch origin: " + (fetched.stderr.strip().splitlines() or ["?"])[-1], False)
    branch = git(repo, "rev-parse", "--abbrev-ref", "HEAD").stdout.strip()
    tracking = git(repo, "rev-parse", "--abbrev-ref", "--symbolic-full-name", "@{u}")
    if tracking.returncode:
        return result("no upstream branch", branch + " does not track a branch of origin", False)
    counts = git(repo, "rev-list", "--left-right", "--count", "HEAD...@{u}").stdout.split()
    ahead, behind = int(counts[0]), int(counts[1])
    changed = [line for line in git(repo, "status", "--porcelain").stdout.splitlines()
               if line and not line.startswith("??")]
    if ahead and behind:
        both = f"{ahead} local and {behind} remote commits"
        if changed:
            return result("diverged, with changes", f"{both} and {len(changed)} changed file(s); not merged – "
                          "commit your own changes and run sync again; changes that are not yours go to the owner", False)
        if project:
            return result("diverged", f"{both}; not merged – the project's own merge routine applies; "
                          "without one, tell the owner", False)
        if is_session_copy(repo):
            return result("diverged", f"{both}; not merged here – session.py finish merges a session copy", False)
        if merge_from is None:
            return result("diverged", f"{both}; not merged – sync.py without --no-merge merges it", False)
        import session  # here, not at the top: session.py imports this module (SMART-RULE-0018)
        merged, copy, lines = session.merge_diverged(merge_from, name, repo)
        if not merged:
            said = [line for line in lines if not line.startswith(("session copy:", "work only there"))
                    and "up to date with" not in line]
            return result("diverged, merge stopped", f"{both}; the shared checkout is unchanged; the merge stopped "
                          f"in {copy}: " + " | ".join(said), False)
        left = git(repo, "rev-list", "--count", "HEAD..@{u}").stdout.strip()
        if left != "0":
            return result("merged, not fast-forwarded", f"{both} merged and pushed; the shared checkout is still "
                          f"{left} commit(s) behind: " + (lines[-1] if lines else "?"), False)
        return result("merged", f"{both} merged (a merge commit), checked, pushed and fast-forwarded", True)
    if behind and changed:
        return result("behind, with changes", f"{behind} commit(s) behind and {len(changed)} changed file(s); not updated", False)
    if behind:
        merged = git(repo, "merge", "--ff-only", "--quiet", "@{u}")
        if merged.returncode:
            return result("not updated", "fast-forward failed: " + (merged.stderr.strip().splitlines() or ["?"])[-1], False)
        return result("updated", f"fast-forwarded {behind} commit(s)", True)
    if ahead:
        return result("ahead", f"{ahead} commit(s) not pushed yet", True)
    return result("up to date", "", True)


def not_joined(root: Path) -> list[dict]:
    """Shared projects cloned under `project_repos_root` that this brain has not joined (the nudge).

    One result per repository, in the shape of `sync_one`'s, state `not joined`, `ok` True. The
    decision of what "joined" means lives in `/shared/skills/join-project/scripts/joining.py`
    (SMART-RULE-0018), found from this script's own brain root so a test root needs no copy of it.
    """
    scripts = (brain_root(Path(__file__).resolve().parent) or root) / "shared" / "skills" / "join-project" / "scripts"
    if not (scripts / "joining.py").is_file():
        return []
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    import joining  # noqa: E402
    return [{"name": nudge["name"], "path": nudge["path"], "state": "not joined",
             "detail": f"{nudge['detail']}; run: {nudge['command']}", "ok": True}
            for nudge in joining.not_joined(root)]


def held_by_others(root: Path) -> list[dict]:
    """Cards other brains hold in the shared repositories (a claim lasts six hours), so a session
    sees them before it picks work. The rule of what a claim is lives in the tasks skill
    (SMART-RULE-0018); a brain without it, or without an owner profile, reports nothing."""
    scripts = (brain_root(Path(__file__).resolve().parent) or root) / "shared" / "skills" / "tasks" / "scripts"
    if not (scripts / "task_claims.py").is_file():
        return []
    if str(scripts) not in sys.path:
        sys.path.insert(0, str(scripts))
    try:
        import task_claims  # noqa: E402
        lines = task_claims.held_by_others(root)
    except Exception:  # a notice never stops a sync
        return []
    return [{"name": "claim", "path": "", "state": "held elsewhere", "detail": line, "ok": True} for line in lines]


REMINDERS_TIMEOUT = 60   # seconds; a slow read becomes a `could not be read` line, never a hang


def reminders(root: Path) -> list[dict]:
    """The reminders that have come due, one result each, so every host's session start shows them.

    Read through the tasks skill's own command, `tasks.py reminders --json` (its review function,
    SMART-RULE-0018), found from this script's brain root rather than by a relative import. Each
    result carries `line`, printed unchanged in the text form. A read that fails is one
    `reminder: could not be read (<reason>)` result; reminders are `ok`, so the exit code is
    never changed by them."""
    def result(line: str, state: str, path: str = "") -> dict:
        return {"name": "reminder", "path": path, "state": state, "detail": line, "line": line, "ok": True}

    def failed(reason: str) -> list[dict]:
        return [result(f"reminder: could not be read ({' '.join(reason.split())})", "could not be read")]

    script = (brain_root(Path(__file__).resolve().parent) or root) / "shared" / "skills" / "tasks" / "scripts" / "tasks.py"
    if not script.is_file():
        return failed(f"the tasks skill is not at {script.as_posix()}")
    command = [sys.executable, str(script), "--tasks", str(root / "memory" / "tasks"), "reminders", "--json"]
    done = None
    try:
        done = subprocess.run(command, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=REMINDERS_TIMEOUT, stdin=subprocess.DEVNULL,
                              env={**os.environ, "PYTHONIOENCODING": "utf-8"})
        found = json.loads(done.stdout)
        rows, lines = found["reminders"], found["lines"]
    except subprocess.TimeoutExpired:
        return failed(f"tasks.py reminders took longer than {REMINDERS_TIMEOUT} s")
    except (OSError, ValueError, KeyError, TypeError) as err:
        said = ((done.stderr or done.stdout).strip().splitlines() or [""])[-1] if done is not None else ""
        return failed(said or str(err) or type(err).__name__)
    paths = {row.get("line"): row.get("path", "") for row in rows if isinstance(row, dict)}
    return [result(line, "due" if line in paths else "could not be read", paths.get(line, "")) for line in lines]


DATE_BOUND = re.compile(r"^([A-Za-z][A-Za-z0-9_]*_until):\s*['\"]?(\d{4}-\d{2}-\d{2})['\"]?\s*$")


def lapsed_profile_dates(root: Path, today: datetime.date | None = None) -> list[str]:
    """One line per date-bound field of the owner profile whose date has passed.

    A front-matter field of `/memory/OWNER.md` whose name ends in `_until` and whose value is a
    date says that something holds until that day. A rule that says the field is cleared afterwards
    is kept by this line at every session start, not by anyone's memory. An empty field, a missing
    profile and a value that is not a date say nothing."""
    try:
        lines = (root / "memory" / "OWNER.md").read_text(encoding="utf-8").splitlines()
    except OSError:
        return []
    if not lines or lines[0].strip() != "---":
        return []
    today = today or datetime.date.today()
    found = []
    for line in lines[1:]:
        if line.strip() == "---":
            break
        field = DATE_BOUND.match(line)
        if not field:
            continue
        try:
            until = datetime.date.fromisoformat(field.group(2))
        except ValueError:
            continue
        if until < today:
            found.append(f"reminder: `{field.group(1)}` in /memory/OWNER.md was {until.isoformat()} and has passed; "
                         "clear or renew it and the fields it bounds, as the rule that defines it says")
    return found


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--root", type=Path, default=None, help="the brain root (default: found from here)")
    parser.add_argument("--also", type=Path, action="append", default=[], help="a project repository to sync too")
    parser.add_argument("--no-merge", action="store_true", help="report a diverged brain repository, do not merge it")
    parser.add_argument("--json", action="store_true")
    args = parser.parse_args(argv)
    try:
        sys.stdout.reconfigure(encoding="utf-8")   # a Windows console would garble the dashes
    except (AttributeError, ValueError):
        pass
    root = args.root or brain_root(Path.cwd()) or brain_root(Path(__file__).resolve().parent)
    if root is None:
        print("CONTRACT.md not found; run inside the brain")
        return 1
    brain = len(repositories(root, []))
    results = [sync_one(name, repo, merge_from=None if args.no_merge else root)
               if index < brain else sync_one(name, repo, project=True)
               for index, (name, repo) in enumerate(repositories(root, args.also))]
    if not args.no_merge and all(r["ok"] for r in results):
        import upstream_merge  # noqa: E402 – here, as session is (SMART-RULE-0018)
        results += upstream_merge.merge_all(root)
    results += not_joined(root)
    results += held_by_others(root)
    results += reminders(root)
    results += [{"name": "reminder", "path": "memory/OWNER.md", "state": "date passed", "detail": line, "line": line,
                 "ok": True} for line in lapsed_profile_dates(root)]
    if args.json:
        print(json.dumps(results, indent=2))
    else:
        for r in results:
            print(r["line"] if "line" in r else f"{r['name']}: {r['state']}" + (f" – {r['detail']}" if r["detail"] else ""))
    return 0 if all(r["ok"] for r in results) else 1


if __name__ == "__main__":
    raise SystemExit(main())
