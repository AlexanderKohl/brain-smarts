"""Hook failures, counted by day, so that one that repeats is seen and repaired, not only printed.

    python shared/skills/repository-preflight/scripts/hook_errors.py list [--days N] [--root <brain>]

A hook the host runs never fails a session: `hooks.py` turns any failure into one line. In December
2026 one such line was printed at the first prompt of 106 threads of one owner and nobody acted on
it. So every failure is counted here: `/temp/hook-errors/<date>.json` under the shared checkout
(local scratch, CONTRACT §3.5), one entry per kind (hook and error type) with `count`, `first`,
`last` and `example`.

- A repeated failure of the context check is printed once a day and counted after that: a thread
  loses nothing but a warning about its size.
- A failure of the session start, of the background report or of a compaction hook is printed every
  time, because something the thread needs was not done, and is counted too.
- A printed line for a failure that repeats – five times or more, or on two days or more, of the
  last seven – also asks the agent that reads it to open one task for the repair, unless one is
  open, and to tell the owner. No script opens the task: a scheduled job cannot commit one.

`list` prints one line per kind for the last N days (default 7), most frequent first:
`<hook>: <ErrorType> – <count> time(s) on <days> day(s), last <time>: <example>`. Exit code 0 when
there is nothing, 1 when there is, so a scheduled job that runs it is shown as failed in its report.
"""

from __future__ import annotations

import datetime
import json
import os
import sys
from pathlib import Path

FOLDER = Path("temp") / "hook-errors"
DAYS = 7              # how far back a failure counts as the same trouble
REPEATS = (5, 2)      # it repeats from this many times, or on this many days, within DAYS
ONCE_A_DAY = ("context-check",)   # hooks whose repeated failure costs the thread nothing: shown once a day


def now() -> datetime.datetime:
    return datetime.datetime.now().astimezone().replace(microsecond=0)


def first_today(root, name: str, error: BaseException) -> bool:
    """Count one failure of hook `name` in today's record under `root` (a folder, or a function
    that gives it) and say whether it is the first of its kind there today. A record that cannot
    be kept answers True: a failure is never hidden because of a second one. A root that is not
    a folder is never made: nothing is counted there."""
    try:
        base = root() if callable(root) else root
        if not base.is_dir():
            return True
        folder = base / FOLDER
        at = now()
        path = folder / f"{at:%Y-%m-%d}.json"
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            record = {}
        record = record if isinstance(record, dict) else {}
        key = f"{name}: {type(error).__name__}"
        entry = record.get(key) if isinstance(record.get(key), dict) else {}
        count = int(entry.get("count") or 0) + 1
        record[key] = {"count": count, "first": entry.get("first") or at.isoformat(), "last": at.isoformat(),
                       "example": " ".join(str(error).split())[:300]}
        folder.mkdir(parents=True, exist_ok=True)
        scratch = path.with_suffix(f".{os.getpid()}.tmp")
        scratch.write_text(json.dumps(record, indent=1, sort_keys=True) + "\n", encoding="utf-8")
        os.replace(scratch, path)
        return count == 1
    except Exception:  # noqa: BLE001 – see the docstring
        return True


def shown(root, name: str, error: BaseException, line: str) -> str:
    """Count one failure of hook `name` and return what to print for it: `line`, or "" for a hook in
    ONCE_A_DAY whose failure of this kind was already shown today. A failure that repeats gets a
    sentence asking for one task, so that it is repaired and not only shown."""
    if not first_today(root, name, error) and name in ONCE_A_DAY:
        return ""
    try:
        kind = f"{name}: {type(error).__name__}"
        row = next((r for r in repeated((root() if callable(root) else root), DAYS) if r["kind"] == kind), None)
    except Exception:  # noqa: BLE001 – the line is shown whatever the record says
        row = None
    if row and (row["count"] >= REPEATS[0] or row["days"] >= REPEATS[1]):
        line += (f" This failure was counted {row['count']} time(s) on {row['days']} day(s) of the last {DAYS} on "
                 "this computer: open one task for its repair unless one is open, and tell the owner.")
    return line


def repeated(root: Path, days: int = DAYS, today: datetime.date | None = None) -> list[dict]:
    """Each kind of failure recorded in the last `days` days: kind, count, days, last, example.
    Ordered for the reader (SMART-RULE-0027): most frequent first, then by kind."""
    today = today or now().date()
    found: dict[str, dict] = {}
    for back in range(days):
        path = root / FOLDER / f"{today - datetime.timedelta(days=back):%Y-%m-%d}.json"
        try:
            record = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        for kind, entry in (record.items() if isinstance(record, dict) else []):
            if not isinstance(entry, dict):
                continue
            row = found.setdefault(kind, {"kind": kind, "count": 0, "days": 0, "last": "", "example": ""})
            row["count"] += int(entry.get("count") or 0)
            row["days"] += 1
            if str(entry.get("last") or "") > row["last"]:
                row["last"], row["example"] = str(entry.get("last") or ""), str(entry.get("example") or "")
    return sorted(found.values(), key=lambda row: (-row["count"], row["kind"]))


def main(argv: list[str]) -> int:
    if not argv or argv[0] != "list":
        print(__doc__)
        return 2
    try:
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")
    except (AttributeError, ValueError):
        pass
    days = int(argv[argv.index("--days") + 1]) if "--days" in argv else DAYS
    root = Path(argv[argv.index("--root") + 1]) if "--root" in argv else next(
        (folder for folder in [Path.cwd(), *Path.cwd().parents] if (folder / "CONTRACT.md").is_file()), None)
    if root is None:
        print("CONTRACT.md not found; run inside the brain or name it with --root")
        return 2
    rows = repeated(root, days)
    for row in rows:
        print(f"{row['kind']} – {row['count']} time(s) on {row['days']} day(s), last {row['last']}: {row['example']}")
    if not rows:
        print(f"no hook failure recorded in the last {days} day(s)")
    return 1 if rows else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
