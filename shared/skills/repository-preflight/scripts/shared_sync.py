"""The session start's sync of the brain repositories, as a job of its own (SMART-RULE-0034).

    python shared/skills/repository-preflight/scripts/shared_sync.py [--root <brain>]

The session-start hook (`hooks.py session-start --background-sync`) starts this through
`in_background` and does not wait for it: a fetch takes seconds, and in one month of one owner's
threads only 3 of 149 starts had anything to fast-forward. The job syncs the mechanics, the skill
library and the memory the way `sync.py --no-merge` does: it fast-forwards a branch that is only
behind and changes nothing else.

The hook carries `--background-sync` only in the settings of a host that also runs the per-prompt
hook (`hooks.py host_settings`), because that hook is what passes the job's result on. On any other
host the sync stays inside the session-start hook and its lines are in the first reply, as before.

It prints one line per repository that is not up to date. Exit code 0 when every repository is up
to date; 3 when one needs attention (diverged, changed files, unreachable); 4 when there is only
news (fast-forwarded, or commits not pushed yet). The job's record is
`/temp/background/sync-shared-checkout.json` (background.py, whose `OUTCOMES` holds the words for 3
and 4): the per-prompt hook passes on a 3 once, at the next prompt of any thread, and a 4 once, to
the thread that started the job. While the job runs the hook says nothing about it. A 4 that its
thread has not been told of when the next job starts is kept under a record of its own
(`keep_news`), so the next job does not wipe it. A host without hooks runs `sync.py` itself, as
SMART-RULE-0034 says.
"""

from __future__ import annotations

import hashlib
import os
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import sync  # noqa: E402

JOB = ("sync", "shared-checkout")     # background.py's kind and name
FETCH_TIMEOUT = 120.0                 # seconds one fetch may take when nothing waits for it
ATTENTION, NEWS = 3, 4                # exit codes; background.OUTCOMES says what each tells the thread


def sync_shared(root: Path, deadline: float | None = None) -> tuple[list[str], bool]:
    """Sync every brain repository without merging. Returns one line per repository that is not up
    to date, and whether one of them needs attention (sync.py's `ok` is false). `deadline` (on
    time.monotonic's clock) bounds it for a caller that waits."""
    lines, attention = [], False
    for name, repo in sync.repositories(root, []):
        left = FETCH_TIMEOUT if deadline is None else deadline - time.monotonic()
        if left <= 1:
            lines.append(f"{name}: not synced; the session-start time budget is used up")
            attention = True
            continue
        r = sync.sync_one(name, repo, merge_from=None, fetch_timeout=left)
        if r["state"] != "up to date":
            lines.append(f"{name}: {r['state']}" + (f" – {r['detail']}" if r["detail"] else ""))
        attention = attention or not r["ok"]
    return lines, attention


def keep_news(root: Path) -> None:
    """Before a new job replaces the record: news (exit 4) that its thread has not been told of yet
    is moved to a record of its own, named after that thread, with its log, so that the thread still
    hears of it at its next prompt (background.report). Kept records that have been told go."""
    import background
    for old in (root / background.FOLDER).glob(f"{JOB[0]}-{JOB[1]}-*.json"):
        if (background.read(old) or {"reported": True}).get("reported"):
            old.unlink(missing_ok=True)
            old.with_suffix(".log").unlink(missing_ok=True)
    record = background.read(background.record_path(root, *JOB))
    news = background.outcome(record) if record else None
    if not news or not news[2] or record.get("reported"):
        return
    name = f"{JOB[1]}-{hashlib.sha256(str(record.get('thread')).encode()).hexdigest()[:12]}"
    kept = background.record_path(root, JOB[0], name)
    log = kept.with_suffix(".log")
    try:
        os.replace(str(record.get("log")), log)           # the next job writes a log of the old name
    except OSError:
        pass                                                # the notice then says so, in place of the lines
    record.update(name=name, log=str(log))
    background.write(kept, record)


def in_background(root: Path, thread: str | None = None) -> list[str]:
    """Start this script as a background job and return at once: no line when it was started, or
    when the job another thread started is still running; one line when it could not start.
    `thread` is the thread that starts, as the host's hook input names it."""
    import background
    command = [sys.executable, str(Path(__file__).resolve()), "--root", str(root)]
    try:
        keep_news(root)
        background.start(root, *JOB, command, root, thread)
    except RuntimeError:
        return []
    except (OSError, ValueError) as error:
        return [f"sync: not started in the background ({type(error).__name__}: {error})"]
    return []


def at_session_start(root: Path, deadline: float, thread: str | None) -> list[str]:
    """The session start's lines about the sync. With `thread` (the thread that starts; "" when the
    host names none) the job is started and the per-prompt hook passes on what it finds; with None
    the sync runs here, within the budget."""
    return sync_shared(root, deadline)[0] if thread is None else in_background(root, thread or None)


def main(argv: list[str]) -> int:
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    root = Path(argv[argv.index("--root") + 1]).resolve() if "--root" in argv else sync.brain_root(Path.cwd())
    if root is None or not (root / "CONTRACT.md").is_file():
        print("CONTRACT.md not found; run inside the brain or name it with --root")
        return 1
    lines, attention = sync_shared(root)
    print("\n".join(lines) or "every brain repository is up to date")
    return ATTENTION if attention else NEWS if lines else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
