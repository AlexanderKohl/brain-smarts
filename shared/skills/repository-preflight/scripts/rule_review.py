#!/usr/bin/env python3
"""What `session.py finish` asks the agent about the rules (SMART-RULE-0036).

A rule that waits to be noticed does not fire, so a finish asks every time, before it merges
anything: the copy is still open then, and what a yes needs can be committed in it. A finish
without `--answered` prints the lines below and stops with exit code 3; the same command with
`--answered` finishes. Only a session that wrote is asked: a copy that holds no commit its base
lacks is asked nothing, and neither is a background job, whose output nobody reads.

1. Three questions about this session: did a rule cost time for no gain, did the model do by
   itself what a rule demands, can a newer model or tool do something better than the brain does
   it now.
2. What the two terms of the rule mean. **A hard limit** is a rule whose breach a script refuses,
   or a rule that says "never" about credentials, money, personal data, a write to an outside
   system or a deletion. **The rule test** is the owner's evaluation harness: scenarios that fresh
   agents run against the rules. No agent suggests dropping a hard limit before the rule test has
   a result for it.
3. One line for each model that made this session's commits (their Co-Authored-By trailers) and is
   in no list of models the rule test knows. A tool that writes no such trailer is not seen.

The list is `/memory/skills/repository-preflight/config/rule-test-models.json`:

    {"harness": "<where the owner keeps the rule test, in words or as a path>",
     "ready": false,
     "tested":   [{"model": "<name as in the trailer>", "date": "YYYY-MM-DD", "result": "<path or words>"}],
     "offered":  [{"model": "<name>", "date": "YYYY-MM-DD"}],
     "declined": [{"model": "<name>", "date": "YYYY-MM-DD"}],
     "ignore":   ["<a co-author that is not a model>"]}

The agent that tells the owner writes the model under `offered` and commits that before the
finish, so that the owner is told once and not at every finish; a run of the rule test moves it to
`tested`, and the owner's no to `declined`. `ready` says whether the rule test can run today: while
it is not true the line reports the model and offers no run. The list is read from the copy and
from the base branch as last fetched, so that an entry another thread has pushed counts. A missing
or unreadable list counts as empty and the line says so. Nothing here writes a file.
"""

from __future__ import annotations

import json
import os
import re
from pathlib import Path

import sync

MODELS = "memory/skills/repository-preflight/config/rule-test-models.json"
LISTS = ("tested", "offered", "declined", "ignore")
JOB_ENV = "BRAIN_BACKGROUND_JOB"      # background.py sets it: nobody reads that job's output
STOP = 3                              # the finish asked and merged nothing
QUESTIONS = (
    "before this finish merges anything, answer for this session (SMART-RULE-0036):",
    "  1. did a rule cost time and change nothing in the result?",
    "  2. did you do by yourself what a rule demands, so that the rule added nothing?",
    "  3. can a newer model or tool do something better than the brain does it now?",
    "  a yes: write a learning record with `rule_candidate:` in its front matter (SMART-RULE-0028), rebuild "
    "the learning views (learning_views.py build) and commit both in this copy now; in the reply, one line to "
    "the owner that names the rule or the way, what it cost and how likely that is again, high, medium or low "
    "impact, and what you suggest (SMART-RULE-0028). One such line per reply in all, a model "
    "line included; the rest goes only into learning records. Three times no: say nothing about it. Never "
    "change the rule yourself.",
    "  never suggest dropping a hard limit before the rule test has a result for it. A hard limit is a rule "
    "whose breach a script refuses, or a rule that says \"never\" about credentials, money, personal data, a "
    "write to an outside system or a deletion. The rule test is the owner's evaluation harness: scenarios "
    f"that fresh agents run against the rules; /{MODELS} says where it is kept (`harness`) and whether it "
    "can run today (`ready`).",
)
THEN = ("nothing is merged yet. Commit what the answers need in this copy, then run the same command with "
        "--answered. To wait for the merge, the checks and the pushes – when the reply says that something is "
        "released or ready to pull, or when the owner asks (SMART-RULE-0009) – give it --foreground as well, "
        "in place of --background.")


def model_name(trailer: str) -> str:
    """`Example Model 2.0 <noreply@example.com>` -> `example model 2.0`: the name two spellings share."""
    name = re.sub(r"<[^>]*>", "", trailer)
    name = re.sub(r"\([^)]*\)", "", name)
    return " ".join(name.lower().split())


def wrote(repos: list[tuple[Path, str]]) -> bool:
    """Whether a worktree of the copy holds a commit its base does not: only a session that wrote
    to the brain is asked. A count Git cannot give is taken as a yes."""
    for path, base in repos:
        done = sync.git(path, "rev-list", "--count", f"{base}..HEAD")
        if done.returncode or (done.stdout or "").strip() != "0":
            return True
    return False


def session_models(repos: list[tuple[Path, str]]) -> list[str]:
    """The names in the Co-Authored-By trailers of the commits each worktree holds and its base does
    not, as written in the first trailer found, in the order first seen."""
    seen: dict[str, str] = {}
    for path, base in repos:
        done = sync.git(path, "log", f"{base}..HEAD", "--format=%(trailers:key=Co-Authored-By,valueonly)")
        if done.returncode:
            continue
        for line in (done.stdout or "").splitlines():
            key = model_name(line)
            if key:
                seen.setdefault(key, re.sub(r"\s*<[^>]*>", "", line).strip())
    return list(seen.values())


def list_texts(copy: Path, repos: list[tuple[Path, str]]) -> list[str]:
    """The list as the copy holds it and as each base branch holds it (as last fetched)."""
    path = copy / MODELS
    texts = []
    try:
        if path.is_file():
            texts.append(path.read_text(encoding="utf-8"))
    except OSError:
        texts.append("")
    for work, base in repos:
        try:
            inside = path.resolve().relative_to(work.resolve()).as_posix()
        except ValueError:
            continue
        done = sync.git(work, "show", f"{base}:{inside}")
        if done.returncode == 0:
            texts.append(done.stdout or "")
    return texts


def known_models(copy: Path, repos: list[tuple[Path, str]]) -> tuple[set[str], str, bool]:
    """(every name in a list, a note on the list's state: empty when it was read, whether the rule
    test can run today)."""
    texts = list_texts(copy, repos)
    if not texts:
        return set(), "the list does not exist yet", False
    known: set[str] = set()
    ready, read = None, 0
    for text in texts:
        try:
            data = json.loads(text)
            rows = [row for key in LISTS for row in (data.get(key) or [])]
            known |= {model_name(str(row.get("model", "") if isinstance(row, dict) else row)) for row in rows}
            if ready is None and isinstance(data.get("ready"), bool):
                ready = data["ready"]      # the copy's own setting first; a base branch's only when the copy has none
            read += 1
        except (ValueError, AttributeError, TypeError):
            continue
    return known - {""}, "" if read else "the list could not be read", bool(ready)


def lines(copy: Path, repos: list[tuple[Path, str]]) -> list[str]:
    """What the finish prints to the agent; empty inside a background job, without a copy, in a brain
    without a memory (a yes could not be recorded there), and for a copy that holds no commit of its own."""
    if os.environ.get(JOB_ENV) or not repos or not (copy / "memory").is_dir() or not wrote(repos):
        return []
    found = list(QUESTIONS)
    known, note, ready = known_models(copy, repos)
    offer = ("offer to run the rule test on it" if ready else
             "say that the rule test must be brought up to date before it can run on it")
    for model in session_models(repos):
        if model_name(model) not in known:
            found.append(f"model not yet rule-tested: {model} made this session's commits and is in no list of "
                         f"/{MODELS}" + (f" ({note})" if note else "") + ". Write it under `offered` in that file "
                         f"and commit that in this copy now; in the reply, tell the owner and {offer} (a run "
                         "goes under `tested`, a no under `declined`, a name that is not a model under `ignore`).")
    return found + [THEN]


def ask(copy: Path, repos: list[tuple[Path, str]]) -> int:
    """Print what the finish asks. Returns `STOP` when something was asked, else 0: the finish stops
    before it merges, while the copy still takes the commit a yes needs."""
    asked = lines(copy, repos)
    for line in asked:
        print(line)
    return STOP if asked else 0
