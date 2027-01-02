#!/usr/bin/env python3
"""Search the whole brain in one command, before telling the owner "no", "unknown" or "do it by hand".

    python shared/skills/repository-preflight/scripts/recall.py <term> [<term> ...] [--any] [--max N]
                                                                  [--root PATH] [--raw]

SMART-RULE-0003 (third bullet): reading less is never knowing less. A fact may sit in a file no
bootstrap names – a state history, a handover file, a skill's notes – or in the memory or the skill
library, which the mechanics' `.gitignore` hides from search tools. This script walks the folders
itself and honours no ignore file.

Where it looks: the brain root (the mechanics, with `/library/` and `/memory/` inside it) and the
`brain/` folder of every project repository a pointer node in the memory names, found by the
preflight's own `repository_checkouts` (SMART-RULE-0018). What it reads: `.md`, `.txt`, `.json`,
`.yaml` and `.yml` files of at most 2,000,000 bytes, decoded as UTF-8 with errors replaced. What it
skips, always: `.git`, `node_modules`, `temp`, `dist`, `build`, `__pycache__`, generated boards
(`boards/`; a board's `status/*.html` has no ending read here), and a folder holding a `CONTRACT.md`
of its own (a session copy of the brain). `raw/` folders are skipped unless `--raw` is given.

A hit is a line holding every term (`--any`: at least one), whatever the case. The output is plain
text: one block per file, its path from the brain root (a project repository's as
`<repository>:brain/...`), then per hit its line number, the nearest Markdown heading above it and
an excerpt of at most 240 characters around the first term found. A hit in a knowledge file whose
line, or the heading above it, says "unverified" has UNVERIFIED before its excerpt, and the last
line counts them: an aid to CONTRACT section 5.2, which the status of a claim written elsewhere in
the file escapes. The last line gives the counts.
Exit code 0 with hits, 1 with none, 2 on a usage error. No write, no network, no credential.
"""
from __future__ import annotations

import argparse
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

EXTENSIONS = frozenset({".md", ".txt", ".json", ".yaml", ".yml"})
MAX_BYTES = 2_000_000
SKIP_DIRS = frozenset({".git", "node_modules", "temp", "dist", "build", "__pycache__", "boards"})
RAW = "raw"
EXCERPT = 240
DEFAULT_MAX = 40
HEADING = re.compile(r"^#{1,6}[ \t]+\S")
UNVERIFIED = re.compile(r"\bunverified\b", re.I)
MARK = "UNVERIFIED  "

# The order of the output (SMART-RULE-0027): by kind of file, the most authoritative first, because
# a fact filed in knowledge outranks the same words in a log; inside a kind, alphabetically by path.
KINDS = ("knowledge", "skill", "rules", "state", "handover", "history", "log", "task", "other")
RULE_FILES = frozenset({"RULES.md", "RULES-CORE.md", "CONTRACT.md", "CONTRACT-CORE.md"})


@dataclass
class Found:
    label: str
    kind: int
    hits: list[tuple[int, str, str]] = field(default_factory=list)  # (line number, heading, excerpt)


def kind_of(parts: tuple[str, ...]) -> int:
    """The rank in KINDS of a file, from its path parts below the brain root or the repository."""
    name, folders = parts[-1], parts[:-1]
    if "knowledge" in folders:
        return KINDS.index("skill" if "skills" in folders else "knowledge")
    if name == "KNOWLEDGE.md":
        return KINDS.index("knowledge")
    if name in ("SKILL.md", "NOTES.md"):
        return KINDS.index("skill")
    if name in RULE_FILES or (folders and folders[0] == "rules"):
        return KINDS.index("rules")
    if name == "STATE.md":
        return KINDS.index("state")
    if name.startswith("HANDOVER-") and name.endswith(".md"):
        return KINDS.index("handover")
    if name == "STATE-HISTORY.md":
        return KINDS.index("history")
    if name == "LOG.md":
        return KINDS.index("log")
    if "tasks" in folders:
        return KINDS.index("task")
    return KINDS.index("other")


def walk(base: Path, raw: bool):
    """Every file under base with an ending read here; skipped folders are pruned before descending."""
    for folder, dirs, files in os.walk(base, onerror=lambda _error: None):
        here = Path(folder)
        dirs[:] = sorted(d for d in dirs if d not in SKIP_DIRS and (raw or d != RAW)
                         and not (here / d / "CONTRACT.md").is_file())
        for name in sorted(files):
            if Path(name).suffix.lower() in EXTENSIONS:
                yield here / name


def read_bytes(path: Path) -> bytes:
    return path.read_bytes()


def excerpt(line: str, at: int) -> str:
    """At most EXCERPT characters of the line, around the position of the first term found."""
    line = line.strip()
    if len(line) <= EXCERPT:
        return line
    at = max(0, min(at, len(line)))
    width = EXCERPT - 6  # room for the two "..." marks
    start = max(0, min(at - width // 3, len(line) - width))
    end = start + width
    return ("..." if start else "") + line[start:end] + ("..." if end < len(line) else "")


def search_text(text: str, terms: list[str], any_term: bool, markdown: bool, mark: bool = False) -> list[tuple[int, str, str]]:
    """The hits of one file. With `mark` (a knowledge file), a hit whose line or nearest heading says
    "unverified" gets MARK before its excerpt; a struck-through line is a superseded claim and gets none."""
    hits, heading, fenced = [], "", False
    for number, line in enumerate(text.splitlines(), 1):
        if markdown and line.lstrip().startswith("```"):
            fenced = not fenced
        elif markdown and not fenced and HEADING.match(line):
            heading = line.strip()
        lower = line.lower()
        places = [lower.find(term) for term in terms]
        found = [p for p in places if p >= 0]
        if found and (any_term or len(found) == len(terms)):
            offset = len(line) - len(line.lstrip())
            unverified = (mark and not line.lstrip().lstrip("-*+ ").startswith("~~")
                          and bool(UNVERIFIED.search(line) or UNVERIFIED.search(heading)))
            hits.append((number, heading, (MARK if unverified else "") + excerpt(line, min(found) - offset)))
    return hits


def areas(root: Path, notes: list[str]) -> list[tuple[Path, str]]:
    """(folder to walk, label prefix) in turn: the brain root, then each project repository's brain/."""
    out = [(root, "/")]
    for name in ("library", "memory"):
        if not (root / name).is_dir():
            notes.append(f"/{name}/ is not checked out here; searched the rest")
    if not (root / "memory").is_dir():
        return out
    try:
        from preflight_tasks import repository_checkouts  # the preflight's own list of project repositories
        checkouts = repository_checkouts(root)
    except Exception as error:  # a search goes on without them, and says so
        notes.append(f"project repositories could not be listed: {error}")
        return out
    for name in sorted(checkouts):
        checkout, why = checkouts[name]
        if checkout is None:
            notes.append(f"project repository {name}: {why}; not searched")
        else:
            out.append((checkout / "brain", f"{name}:brain/"))
    return out


def recall(root: Path, terms: list[str], any_term: bool, raw: bool) -> tuple[list[Found], int, list[str], list[str]]:
    """(files with hits in output order, files searched, files not searched with why, notes)."""
    terms = [term.lower() for term in terms]
    notes: list[str] = []
    found: list[Found] = []
    searched, skipped = 0, []
    for base, prefix in areas(root, notes):
        for path in walk(base, raw):
            parts = path.relative_to(base).parts
            label = prefix + "/".join(parts)
            try:
                if path.stat().st_size > MAX_BYTES:
                    skipped.append(f"{label} (over {MAX_BYTES:,} bytes)")
                    continue
                text = read_bytes(path).decode("utf-8", errors="replace")
            except OSError as error:
                skipped.append(f"{label} (cannot be read: {error.strerror or type(error).__name__})")
                continue
            searched += 1
            kind = kind_of(("brain", *parts) if prefix != "/" else parts)
            hits = search_text(text, terms, any_term, path.suffix.lower() == ".md", kind == KINDS.index("knowledge"))
            if hits:
                found.append(Found(label, kind, hits))
    found.sort(key=lambda f: (f.kind, f.label.lower(), f.label))
    return found, searched, sorted(skipped), notes


def brain_root(start: Path) -> Path | None:
    for folder in (start, *start.parents):
        if (folder / "CONTRACT.md").is_file():
            return folder
    return None


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__.split("\n\n")[0])
    parser.add_argument("terms", nargs="+", help="words to find; a hit holds every one, whatever the case")
    parser.add_argument("--any", action="store_true", help="a hit holds at least one term")
    parser.add_argument("--max", type=int, default=DEFAULT_MAX, help=f"hits shown (default {DEFAULT_MAX})")
    parser.add_argument("--root", type=Path, help="the brain root; found above the current folder when absent")
    parser.add_argument("--raw", action="store_true", help="search raw/ folders too (immutable evidence, often large)")
    args = parser.parse_args(argv)
    terms = [term.strip() for term in args.terms]
    if not all(terms):
        parser.error("a term is empty")
    if args.max < 1:
        parser.error("--max takes a number of 1 or more")
    root = brain_root(args.root.resolve()) if args.root else (brain_root(Path.cwd().resolve())
                                                             or brain_root(Path(__file__).resolve().parent))
    if root is None:
        parser.error("no brain root: give --root, the folder that holds CONTRACT.md or one inside it")
    if hasattr(sys.stdout, "reconfigure"):
        sys.stdout.reconfigure(encoding="utf-8", errors="replace")  # a Windows console would garble the dashes

    found, searched, skipped, notes = recall(root, terms, args.any, args.raw)
    total, shown, marked = sum(len(f.hits) for f in found), 0, 0
    for item in found:
        if shown >= args.max:
            break
        print(item.label)
        for number, heading, text in item.hits[:args.max - shown]:
            print(f"  {number:>5}  [{heading or 'no heading'}]  {text}")
            shown += 1
            marked += text.startswith(MARK)
        print()
    for note in notes:
        print(note)
    if skipped:
        print(f"{len(skipped)} files not searched: " + "; ".join(skipped))
    if not total:
        print(f"no match in {searched:,} files")
        return 1
    last = f"{shown:,} of {total:,} hits shown, in {len(found):,} files; {searched:,} files searched"
    if total > shown:
        last += f"; {total - shown:,} more – add a term to narrow the search"
    if marked:
        last += f"; {marked:,} marked UNVERIFIED – a reply that rests on one says so and asks (CONTRACT 5.2)"
    print(last)
    return 0


if __name__ == "__main__":
    sys.exit(main())
