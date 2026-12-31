"""Unresolved Git conflict markers in the brain's own repositories (SMART-RULE-0009).

`git add` marks a conflicted file as resolved whatever it still holds, so a merge can be committed
with both sides and their markers in it. Git searches the working tree of the mechanics, the skill
library and the memory for a line that begins with an opening or closing marker and its label. A
line of equals signs alone is not looked for: it underlines a heading in Markdown.
"""
from __future__ import annotations

import subprocess
from pathlib import Path
from typing import Any

from preflight_base import is_own_repository, library_root, memory_root, root_path
from preflight_tasks import raw_store_skipper

MARKER = "^(<{7}|>{7}) "


def marked_lines(repo: Path) -> dict[Path, list[int]] | None:
    """File -> its lines with a marker, among the text files Git tracks or would track in `repo`;
    None when Git could not search."""
    try:
        found = subprocess.run(
            ["git", "-c", f"safe.directory={repo.as_posix()}", "-C", str(repo), "grep", "--untracked", "--full-name",
             "--no-color", "-z", "-n", "-I", "-E", MARKER],
            capture_output=True, text=True, encoding="utf-8", errors="replace")
    except OSError:
        return None
    if found.returncode not in (0, 1):          # 1: nothing found; anything else: Git could not search
        return None
    lines: dict[Path, list[int]] = {}
    for row in found.stdout.split("\n"):
        name, _, rest = row.partition("\0")
        number = rest.partition("\0")[0]
        if number.isdigit():
            lines.setdefault(repo / name, []).append(int(number))
    return lines


def validate_conflict_markers(root: Path, result: Any) -> None:
    """One error per file, naming its first marker; raw evidence is kept as it came and not checked."""
    is_raw = raw_store_skipper(root)
    for repo in (root, library_root(root), memory_root(root)):
        if repo is None or not is_own_repository(repo):
            continue
        marked = marked_lines(repo)
        if marked is None:
            result.errors.append(f"{root_path(repo, root)}: Git could not search for conflict markers")
            continue
        for path, numbers in sorted(marked.items()):
            if not is_raw(path):
                more = f" ({len(numbers)} in the file)" if len(numbers) > 1 else ""
                result.errors.append(f"{root_path(path, root)}: unresolved Git conflict marker on line {numbers[0]}{more}")
