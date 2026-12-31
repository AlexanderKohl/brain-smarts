"""Typed times that are off (CONTRACT §8.2), for preflight.py.

The commit writes the present time (stamp.py), so a time an agent typed is for something that
happened earlier and says so. This finds the ones that do not: a new file's `created` or a new log
heading more than an hour behind the clock, and a `{{now}}` that reached a commit unreplaced.
"""

from __future__ import annotations

import re
import subprocess
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any, Callable

import stamp
from preflight_base import is_template_path, text_at

BEHIND = timedelta(hours=1)
HEADING_RE = re.compile(rf"^## ({stamp.STAMP})([^\n]*)$", re.M)
REMEDY = (f"write {stamp.NOW} and the commit puts the time in")


def headings(text: str) -> set[str]:
    return {match.group(0).rstrip() for match in HEADING_RE.finditer(text.replace("\r\n", "\n"))}


def parents(repo: Path) -> list[str]:
    """The last commit, and the other side of a merge, cherry-pick, revert or rebase in progress: what
    either already holds is not new."""
    found = ["HEAD"] if stamp.has_head(repo) else []
    for path in stamp.others_work(repo):
        found += path.read_text(encoding="utf-8").split()
    return found


def changed(repo: Path) -> dict[str, str | None]:
    """{path: its path in the last commit, or None when new} of the uncommitted Markdown files."""
    found = {path: old for _, path, old in stamp.changed_markdown(repo, stamp.commit_base(repo))}
    others = stamp.git(repo, "ls-files", "--others", "--exclude-standard", "-z").decode("utf-8", "replace")
    found.update({path: None for path in others.split("\0") if path.lower().endswith(".md")})
    return found


def validate_typed_times(repo: Path, records: dict[Path, dict[str, Any]], label: Callable[[Path], str],
                         now: datetime, errors: list[str], top: Path) -> None:
    """Errors for one repository's uncommitted files; `records` holds the files the validator reads."""
    try:
        files, sides = changed(repo), parents(repo)
    except (OSError, RuntimeError, subprocess.CalledProcessError):
        return                                           # no Git here: preflight.py says so elsewhere
    for relative, old in sorted(files.items()):
        path = repo / relative
        if path not in records or is_template_path(path, top):
            continue
        text = path.read_text(encoding="utf-8-sig")
        if stamp.generated(text):
            continue
        versions = [found for side in sides
                    for found in [text_at(repo, side, old if old and side == "HEAD" else relative)] if found is not None]
        if not versions:
            created = re.search(rf"^created:\s*['\"]?({stamp.STAMP})", text, re.M)
            at = stamp.parse(created.group(1)) if created else None
            if at and now - at > BEHIND and not records[path].get("created_from"):
                errors.append(f"{label(path)}: created {created.group(1)} is {behind(now - at)} behind the clock in a new "
                              f"file; {REMEDY}, or say in created_from where the time comes from (CONTRACT §8.2)")
        if path.name == "LOG.md":
            held = set().union(*(headings(version) for version in versions))
            for line in sorted(headings(text) - held):
                match = HEADING_RE.match(line)
                at = stamp.parse(match.group(1))
                if at and now - at > BEHIND and not match.group(2).startswith(" (event)"):
                    errors.append(f"{label(path)}: log heading {match.group(1)} is {behind(now - at)} behind the clock; "
                                  f"{REMEDY}, or write (event) after the time of something earlier (CONTRACT §8.2)")


def behind(gap: timedelta) -> str:
    minutes = int(gap.total_seconds() // 60)
    return f"{minutes // 60} h {minutes % 60} min"


def validate_unfilled(repo: Path, records: dict[Path, dict[str, Any]], label: Callable[[Path], str],
                      errors: list[str], top: Path) -> None:
    """A commit that holds `{{now}}` where a timestamp stands: the hook did not run for it."""
    done = subprocess.run(["git", "grep", "-l", "-z", "-F", stamp.NOW, "HEAD", "--", "*.md"], cwd=repo, capture_output=True)
    for name in done.stdout.decode("utf-8", "replace").split("\0") if done.returncode == 0 else []:
        relative = name.partition(":")[2]
        path = repo / relative
        if relative and path in records and not is_template_path(path, top):
            text = text_at(repo, "HEAD", relative)
            # A file already repaired in the working tree waits only for its commit.
            if text and not stamp.generated(text) and stamp.unfilled(text) and stamp.unfilled(path.read_text(encoding="utf-8")):
                errors.append(f"{label(path)}: a commit holds {stamp.NOW} where a time belongs, so the hook did not run; "
                              "change the file and commit it with the hook on (hooks.py install), or take the time from "
                              "stamp.py now (CONTRACT §8.2)")
