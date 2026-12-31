#!/usr/bin/env python3
"""The commit writes the time (CONTRACT §8.2): no agent types the present time into a file.

    stamp.py now [--root <brain root>]        the time in the owner's home zone, for use before a commit
    stamp.py staged --repo <repository> [--folder brain] [--root <brain root>]    before a commit (pre-commit hook)
    stamp.py settle --repo <repository>       after a commit (post-commit hook)

`staged` changes the Markdown files of the commit being made: it sets `updated`, and replaces `{{now}}`
where a timestamp stands: a whole front matter value, a heading, the start of a list item; never in
code. It changes the staged version, and the working file too when that is the same text, so a change
left out of the commit stays out. A changed `updated` at most an hour old and not ahead of the clock
is kept: a script wrote it, or the hook did in a commit that was then refused.

Left alone:
  a commit that finishes a merge, a cherry-pick, a revert or a step of a rebase    its files carry the times they were given
  a file only moved, a generated file, a template, a raw file
  a file in a folder that keeps a fingerprint of its files (LEDGERS): a new time would break it
A task record's `updated` is the time of its newest History entry, as the tasks skill requires, so
the hook gives it that and not the clock's.

`git commit -- <path>` commits from an index of its own, and Git then puts the version from before the
hook in the real one. `settle` replaces exactly those entries with what was committed.
"""

from __future__ import annotations

import argparse
import json
import os
import re
import subprocess
import sys
import tempfile
from datetime import datetime, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
TASKS = HERE.parents[1] / "tasks" / "scripts"
for folder in (HERE, TASKS):
    if str(folder) not in sys.path:
        sys.path.insert(0, str(folder))

NOW = "{{now}}"
KEEP = timedelta(hours=1)                   # a changed `updated` this recent was read from a clock
LEDGERS = ("VERSION-LEDGER.json",)          # a folder holding one keeps a fingerprint over its files
RECORD = "brain-stamped.json"               # in the Git folder: what `staged` replaced, for `settle`
OTHERS_WORK = ("MERGE_HEAD", "CHERRY_PICK_HEAD", "REVERT_HEAD")
REBASING = ("rebase-merge", "rebase-apply")
STAMP = r"\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}(?:Z|[+-]\d{2}:\d{2})"
FIELD_RE = re.compile(r"^(\s*[A-Za-z_][A-Za-z0-9_-]*:\s+)(['\"]?)\{\{now\}\}\2(\s*)$")
UPDATED_RE = re.compile(r"^(\s*updated:)[ \t]*(['\"]?)([^'\"]*?)\2[ \t]*$")
GENERATED_RE = re.compile(r"^(generated_by:\s*\S|type:\s*generated\s*$)")
FENCE_RE = re.compile(r"^\s*(?:[-*+]\s+|\d+[.)]\s+)?(`{3,}|~{3,})")
HEADING_RE = re.compile(r"^#{1,6}\s")
ITEM_RE = re.compile(r"^( {0,3}(?:[-*+]|\d+[.)])\s+)\{\{now\}\}")
CODE_SPAN_RE = re.compile(r"(`+[^`]*`+)")
CONFLICT_RE = re.compile(r"^<{7} .*\n((?:.*\n)*?)(?:\|{7}.*\n(?:.*\n)*?)?={7}\n((?:.*\n)*?)>{7} .*(?:\n|\Z)", re.M)


def owner_time(root: Path) -> tuple[str, str | None]:
    """The time in the owner's home zone, and a note when that zone could not be used."""
    from task_history import owner_now
    return owner_now(root)


def parse(value: str) -> datetime | None:
    value = value.strip().strip("'\"")
    return datetime.fromisoformat(value.replace("Z", "+00:00")) if re.fullmatch(STAMP, value) else None


def front_end(lines: list[str]) -> int:
    """The index of the line that closes the front matter; 0 when there is none."""
    if not lines or lines[0].lstrip("\ufeff").rstrip() != "---":
        return 0
    return next((n for n, line in enumerate(lines[1:], 1) if line.rstrip() == "---"), 0)


def body_lines(lines: list[str], start: int):
    """(index, line) of every body line outside a fenced code block."""
    fence = ""
    for n in range(start, len(lines)):
        found = FENCE_RE.match(lines[n])
        if found and not fence:
            fence = found.group(1)
        elif found and found.group(1)[0] == fence[0] and len(found.group(1)) >= len(fence):
            fence = ""
        elif not fence:
            yield n, lines[n]


def fill(line: str, now: str, front: bool) -> str:
    """The line with `{{now}}` replaced where a timestamp stands."""
    if NOW not in line:
        return line
    if front:
        return FIELD_RE.sub(lambda m: m.group(1) + now + m.group(3), line)
    if HEADING_RE.match(line):
        return "".join(part if part.startswith("`") else part.replace(NOW, now) for part in CODE_SPAN_RE.split(line))
    return ITEM_RE.sub(lambda m: m.group(1) + now, line)


def unfilled(text: str) -> bool:
    """Whether `{{now}}` still stands where a timestamp belongs."""
    if NOW not in text:
        return False
    lines = text.replace("\r\n", "\n").split("\n")
    end = front_end(lines)
    return (any(fill(line, "", True) != line for line in lines[1:end])
            or any(fill(line, "", False) != line for _, line in body_lines(lines, end + 1 if end else 0)))


def updated_of(text: str) -> str | None:
    lines = text.replace("\r\n", "\n").split("\n")
    return next((m.group(3).strip() for line in lines[1:front_end(lines)] if (m := UPDATED_RE.match(line))), None)


def generated(text: str) -> bool:
    lines = text.replace("\r\n", "\n").split("\n")
    return any(GENERATED_RE.match(line) for line in lines[1:front_end(lines)])


def stamped(text: str, now: str, before: str | None = None) -> str:
    """The text as it is committed at `now`; `before` is its version in the last commit, if any."""
    lines = text.split("\n")
    end = front_end(lines)
    for n in range(1, end):
        lines[n] = fill(lines[n], now, True)
    for n, line in body_lines(lines, end + 1 if end else 0):
        lines[n] = fill(line, now, False)
    at = next((n for n in range(1, end) if UPDATED_RE.match(lines[n])), None)
    if at is None:
        return "\n".join(lines)
    value = now
    if any(re.match(r"type:\s*task\s*$", line) for line in lines[1:end]):
        from task_history import newest_attributed
        entry = newest_attributed("\n".join(lines))
        if entry is not None:
            value = entry.at.isoformat()
    else:
        found = UPDATED_RE.match(lines[at]).group(3)
        had, clock = parse(found), parse(now)
        if had is not None and found != (updated_of(before) if before else None) and timedelta(0) <= clock - had <= KEEP:
            value = found
    lines[at] = UPDATED_RE.sub(lambda m: f"{m.group(1)} {m.group(2)}{value}{m.group(2)}", lines[at])
    return "\n".join(lines)


# ---------------------------------------------------------------- Git

def git(repo: Path, *args: str, data: bytes | None = None) -> bytes:
    done = subprocess.run(["git", *args], cwd=repo, input=data, capture_output=True)
    if done.returncode:
        raise RuntimeError(f"git {args[0]}: {done.stderr.decode('utf-8', 'replace').strip()}")
    return done.stdout


def git_folder(repo: Path) -> Path:
    return Path(git(repo, "rev-parse", "--absolute-git-dir").decode().strip())


def has_head(repo: Path) -> bool:
    return subprocess.run(["git", "rev-parse", "-q", "--verify", "HEAD"], cwd=repo, capture_output=True).returncode == 0


def commit_base(repo: Path) -> str:
    """What a commit is compared with: the last commit, or nothing at all before the first."""
    return "HEAD" if has_head(repo) else git(repo, "hash-object", "-t", "tree", "--stdin", data=b"").decode().strip()


def others_work(repo: Path) -> list[Path]:
    """The files in the Git folder that name commits being merged, picked, reverted or rebased."""
    own = git_folder(repo)
    names = OTHERS_WORK + (("REBASE_HEAD",) if any((own / name).is_dir() for name in REBASING) else ())
    return [own / name for name in names if (own / name).is_file()]


def blobs(repo: Path, names: list[str]) -> list[bytes | None]:
    """The content of each object name (`<sha>` or `<revision>:<path>`), None when it does not exist."""
    out, at, found = git(repo, "cat-file", "--batch", data="".join(n + "\n" for n in names).encode()), 0, []
    for _ in names:
        stop = out.index(b"\n", at)
        head = out[at:stop]
        if head.endswith((b" missing", b" ambiguous")):
            found.append(None)
            at = stop + 1
            continue
        size = int(head.rsplit(b" ", 1)[1])
        found.append(out[stop + 1:stop + 1 + size])
        at = stop + 2 + size
    return found


def exempt(repo: Path, path: str) -> bool:
    parts = Path(path).parts
    return ("raw" in parts[:-1] or "templates" in parts[:-1] or parts[-1] == "_TEMPLATE.md"
            or any((repo.joinpath(*parts[:n]) / ledger).is_file() for n in range(len(parts)) for ledger in LEDGERS))


def changed_markdown(repo: Path, *against: str) -> list[tuple[str, str, str | None]]:
    """(status, path, its path in the last commit or None when new) of each changed Markdown file that
    still exists, from `git diff` with the arguments given; a moved file keeps its earlier path."""
    fields = git(repo, "diff", "--name-status", "-M", "-z", *against).decode("utf-8", "replace").split("\0")
    found, at = [], 0
    while at < len(fields) - 1:
        status = fields[at]
        moved = status[0] in "RC"
        old, path = fields[at + 1], fields[at + 2 if moved else at + 1]
        at += 3 if moved else 2
        if status[0] != "D" and path.lower().endswith(".md"):
            found.append((status, path, None if status[0] == "A" else old))
    return found


def staged_markdown(repo: Path, folder: str | None = None) -> list[tuple[str, str | None]]:
    """(path, its path in the last commit or None) of each Markdown file whose content the commit changes."""
    return [(path, old) for status, path, old in changed_markdown(repo, "--cached", commit_base(repo))
            if status not in ("R100", "C100") and (folder is None or path.startswith(folder + "/"))
            and not exempt(repo, path)]


def replace_in_place(path: Path, text: str) -> None:
    """Write the text with the file's own line endings, whole or not at all."""
    newline = "\r\n" if b"\r\n" in path.read_bytes() else "\n"
    handle, temporary = tempfile.mkstemp(dir=path.parent, prefix=".stamp-")
    try:
        with os.fdopen(handle, "wb") as stream:
            stream.write(text.replace("\n", newline).encode("utf-8"))
        os.chmod(temporary, path.stat().st_mode)
        os.replace(temporary, path)
    except BaseException:
        os.unlink(temporary)
        raise


def stamp_staged(repo: Path, now: str, folder: str | None = None) -> list[str]:
    """Stamp the files of the commit being made; the paths changed."""
    own = git_folder(repo)
    (own / RECORD).unlink(missing_ok=True)
    if others_work(repo):
        return []
    files = staged_markdown(repo, folder)
    if not files:
        return []
    index = {}
    for row in git(repo, "ls-files", "-s", "-z", "--", *(f":(literal){p}" for p, _ in files)).split(b"\0"):
        if row:
            meta, path = row.split(b"\t", 1)
            mode, sha, stage = meta.decode().split()
            if mode.startswith("100") and stage == "0":
                index[path.decode("utf-8")] = (mode, sha)
    files = [(path, old) for path, old in files if path in index]
    texts = blobs(repo, [index[path][1] for path, _ in files])
    before = blobs(repo, [f"HEAD:{old}" if old else "0" * 40 for _, old in files])
    changes: list[tuple[str, str]] = []
    for (path, _), content, last in zip(files, texts, before):
        try:
            text = (content or b"").decode("utf-8")
        except UnicodeDecodeError:
            continue
        if generated(text):
            continue
        crlf = "\r\n" in text
        new = stamped(text.replace("\r\n", "\n"), now, last.decode("utf-8", "replace") if last else None)
        new = new.replace("\n", "\r\n") if crlf else new
        if new != text:
            changes.append((path, new))
    if not changes:
        return []
    # The working files that hold exactly the staged text, asked before anything changes.
    present = [path for path, _ in changes if (repo / path).is_file()]
    hashes = git(repo, "hash-object", "--stdin-paths", data="".join(p + "\n" for p in present).encode()).decode().split()
    same = {path for path, sha in zip(present, hashes) if sha == index[path][1]}
    with tempfile.TemporaryDirectory(prefix="stamp-") as scratch:
        names = []
        for n, (_, text) in enumerate(changes):
            name = Path(scratch) / str(n)
            name.write_bytes(text.encode("utf-8"))
            names.append(name.as_posix())
        made = git(repo, "hash-object", "-w", "--no-filters", "--stdin-paths",
                   data="".join(n + "\n" for n in names).encode()).decode().split()
    git(repo, "update-index", "-z", "--index-info",
        data=b"".join(f"{index[p][0]} {sha}\t{p}".encode() + b"\0" for (p, _), sha in zip(changes, made)))
    for path, text in changes:
        if path in same:
            replace_in_place(repo / path, text.replace("\r\n", "\n"))
    record = {path: [index[path][1], sha] for (path, _), sha in zip(changes, made)}
    (own / RECORD).write_text(json.dumps(record), encoding="utf-8")
    return [path for path, _ in changes]


def settle(repo: Path) -> list[str]:
    """After `git commit -- <path>`: the real index still holds the version from before the hook.
    An entry is replaced only when it is that version and the commit holds the stamped one."""
    path = git_folder(repo) / RECORD
    if not path.is_file():
        return []
    record = json.loads(path.read_text(encoding="utf-8"))
    path.unlink()
    rows, literal = [], [f":(literal){name}" for name in record]
    for row in git(repo, "ls-files", "-s", "-z", "--", *literal).split(b"\0") if record else []:
        if row:
            meta, name = row.split(b"\t", 1)
            mode, sha, stage = meta.decode().split()
            old, new = record.get(name.decode("utf-8"), (None, None))
            if sha == old and stage == "0":
                rows.append((name.decode("utf-8"), mode, new))
    if not rows:
        return []
    committed = git(repo, "rev-parse", *(f"HEAD:{name}" for name, _, _ in rows)).decode().split()
    rows = [row for row, sha in zip(rows, committed) if sha == row[2]]
    if rows:
        git(repo, "update-index", "-z", "--index-info",
            data=b"".join(f"{mode} {new}\t{name}".encode() + b"\0" for name, mode, new in rows))
        subprocess.run(["git", "update-index", "-q", "--refresh"], cwd=repo, capture_output=True)
    return [name for name, _, _ in rows]


def later_updated(text: str) -> str | None:
    """A file in conflict only on `updated` lines, settled on the later time; None for any other conflict."""
    crlf = "\r\n" in text
    text = text.replace("\r\n", "\n")

    def side(value: str) -> tuple[str, datetime] | None:
        found = UPDATED_RE.match(value.rstrip("\n")) if value.count("\n") == 1 else None
        at = parse(found.group(3)) if found else None
        return (value, at) if at else None

    good = True

    def choose(match: re.Match) -> str:
        nonlocal good
        ours, theirs = side(match.group(1)), side(match.group(2))
        if ours is None or theirs is None:
            good = False
            return match.group(0)
        return max(ours, theirs, key=lambda s: s[1])[0]

    settled, count = CONFLICT_RE.subn(choose, text)
    if not count or not good or re.search(r"^(<{7}|>{7}) ", settled, re.M):
        return None
    return settled.replace("\n", "\r\n") if crlf else settled


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("command", choices=("now", "staged", "settle"))
    parser.add_argument("--root", type=Path, default=HERE.parents[3])
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--folder", help="stamp only this folder of the repository")
    args = parser.parse_args(argv)
    if args.command == "settle":
        settle(args.repo)
        return 0
    now, note = owner_time(args.root.resolve())
    if note:
        print(note, file=sys.stderr)
    if args.command == "now":
        print(now)
    else:
        stamp_staged(args.repo, now, args.folder)
    return 0


if __name__ == "__main__":
    sys.exit(main())
