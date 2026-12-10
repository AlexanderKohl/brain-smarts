"""The Slices section of a development card: its grammar, the check-card findings K16 to K30,
the waves a card's slices run in, and the plan shape `new-run --plan` reads.

A card's `## Slices` section may open with prose; then each slice is a heading
`### S<n> <title>` followed by a ```slice block of `key: value` lines (see
/shared/skills/delegate-work/references/slices.md). `cards.check` appends `check_slices`,
`cmd_check_card` prints `waves_line`, `waves.py` writes the packets of the next wave, and
`delegation.cmd_new_run` reaches `plan_shape` through a late import.

Standard library only; this module imports nothing from the skill, so `cards`, `waves` and
`delegation` may import it at any point without a cycle. Section splitting repeats
`cards.card_sections` and path nesting repeats `delegation.within` on repository-root paths,
for that reason. Parsing never raises: faults are kept on each slice and `check_slices` turns
them into findings.

`under_root` places a card's slash path under its `project_root` (the absolute folder of a
project repository's checkout), for `cards.check` (K32) and `waves.py`. `_within` compares two
slash paths through `os.path.normcase`, so K22 and K24 ignore case where the file system does
(Windows) and keep it where it does not (Linux); findings quote the paths as the card writes them.
"""

from __future__ import annotations

import os
import posixpath
import re
from pathlib import PurePath, PurePosixPath

RUNGS = ("no-judgement", "bounded-judgement", "open-judgement")
SLICE_KEYS = ("objective", "writes", "tests", "test_command", "waits", "provides", "uses", "rung", "reads",
              "tool_calls")
REQUIRED_SLICE_KEYS = ("objective", "writes", "test_command", "waits", "rung")
DEFAULT_TOOL_CALLS = 35
ORDINARY_RUN = 4
PLAN_RUN = 8

HEADING_RE = re.compile(r"^### S(\S*) (.*\S)\s*$")
SLICE_ID_RE = re.compile(r"^S[1-9]\d*$")
CONTRACT_ID_RE = re.compile(r"^C[1-9]\d*$")
SURFACE_CHANGES_RE = re.compile(r"^\s*-\s+changes\s+`?(/[^\s`]+)", re.MULTILINE)
LIST_KEYS = ("writes", "tests", "waits", "provides", "uses", "reads")
PATH_KEYS = ("writes", "tests", "reads")

K16 = ("Slices has no slice: write each as a heading '### S<n> <title>' followed by a ```slice block with "
       "objective, writes, tests, test_command, waits, provides, uses, rung (see "
       "/shared/skills/delegate-work/references/slices.md)")


# ---------------------------------------------------------------- sections and paths


def _sections(body: str) -> dict[str, str]:
    """`cards.card_sections`: '## Heading' -> content; a '## ' line inside a ``` fence is content."""
    found: dict[str, str] = {}
    current = None
    buffer: list[str] = []
    fenced = False
    for line in body.splitlines():
        if line.strip().startswith("```"):
            fenced = not fenced
        if line.startswith("## ") and not fenced:
            if current is not None:
                found[current] = "\n".join(buffer).strip()
            current = line[3:].strip()
            buffer = []
        elif current is not None:
            buffer.append(line)
    if current is not None:
        found[current] = "\n".join(buffer).strip()
    return found


def _pure(path: str) -> PurePosixPath:
    return PurePosixPath(posixpath.normpath("/" + path.strip("/")))


def _fold(path: str) -> str:
    """`os.path.normcase` of a slash path, with the separator it may introduce turned back into '/'.

    On Windows normcase lowers the case and turns '/' into '\\'; the slashes are restored so that
    `_pure` still sees the folders and nesting is judged as before. On Linux both steps change nothing.
    """
    return os.path.normcase(path).replace(os.sep, "/")


def _within(path: str, scope: str) -> bool:
    """`delegation.within` on repository-root paths: `path` is `scope` or lies inside it.

    Compared through `os.path.normcase` (C7): one path where the file system ignores case.
    """
    inner, outer = _pure(_fold(path)), _pure(_fold(scope))
    return inner == outer or outer in inner.parents


def under_root(project_root: str | None, path: str) -> str:
    """A card's slash path under its project_root (C7); the path unchanged when there is no root."""
    if project_root is None:
        return path
    return PurePath(project_root).joinpath(path.lstrip("/")).as_posix()


def _nest(a: str, b: str) -> bool:
    return _within(a, b) or _within(b, a)


# ---------------------------------------------------------------- parsing (C2)


def _split_list(key: str, value: str, bad: list) -> list:
    tokens = value.split()
    if tokens == ["none"]:
        return []
    if key in PATH_KEYS:
        return tokens
    pattern = SLICE_ID_RE if key == "waits" else CONTRACT_ID_RE
    kept: list = []
    for token in tokens:
        if pattern.match(token):
            kept.append(int(token[1:]) if key == "waits" else token)
        else:
            bad.append((key, token))
    return kept


def _parse_block(slice_: dict, chunk: list[str]) -> None:
    """Fill one slice from the lines under its heading; faults go to slice_['errors']."""
    sid = f"S{slice_['id']}"
    errors = slice_["errors"]
    start = next((i for i, line in enumerate(chunk) if line.strip() == "```slice"), None)
    if start is None:
        errors.append(f"slice {sid} has no slice block")
        return
    end = next((i for i in range(start + 1, len(chunk)) if chunk[i].strip().startswith("```")), None)
    if end is None:
        errors.append(f"slice {sid} has an unclosed slice block")
        return
    seen: dict[str, str] = {}
    for line in chunk[start + 1:end]:
        if not line.strip():
            continue
        if ": " not in line:
            errors.append(f"slice {sid} has a line without 'key: value': {line.strip()}")
            continue
        key, value = line.split(": ", 1)
        key = key.strip()
        if key not in SLICE_KEYS:
            errors.append(f"slice {sid} has an unknown key '{key}'")
        elif key in seen:
            errors.append(f"slice {sid} repeats the key '{key}'")
        else:
            seen[key] = value.strip()
    for key in REQUIRED_SLICE_KEYS:
        if key not in seen:
            errors.append(f"slice {sid} lacks {key}")
    slice_["present"] = set(seen)
    for key in ("objective", "test_command", "rung"):
        slice_[key] = seen.get(key, "")
    for key in LIST_KEYS:
        slice_[key] = _split_list(key, seen.get(key, "none"), slice_["bad_ids"])
    raw = seen.get("tool_calls")
    if raw is None:
        slice_["tool_calls"] = DEFAULT_TOOL_CALLS
    else:
        slice_["tool_calls"] = int(raw) if re.fullmatch(r"[0-9]+", raw) else raw


def parse_slices(body: str) -> list[dict]:
    """One dict per '### S<n> <title>' heading of the card's Slices section, in heading order."""
    lines = _sections(body).get("Slices", "").splitlines()
    heads = [(i, HEADING_RE.match(line)) for i, line in enumerate(lines)]
    heads = [(i, m) for i, m in heads if m and re.fullmatch(r"[0-9]+", m.group(1))]
    result: list[dict] = []
    for n, (i, match) in enumerate(heads):
        end = heads[n + 1][0] if n + 1 < len(heads) else len(lines)
        slice_ = {"id": int(match.group(1)), "title": match.group(2).strip(), "objective": "", "writes": [],
                  "tests": [], "test_command": "", "waits": [], "provides": [], "uses": [], "bad_ids": [],
                  "rung": "", "reads": [], "tool_calls": DEFAULT_TOOL_CALLS, "errors": [], "line": i + 1,
                  "present": set()}
        _parse_block(slice_, lines[i + 1:end])
        result.append(slice_)
    return result


def write_paths(slice_: dict) -> list[str]:
    """A slice's packet write paths: `writes` then `tests`, in order, without repeats."""
    paths: list[str] = []
    for path in list(slice_.get("writes", [])) + list(slice_.get("tests", [])):
        if path not in paths:
            paths.append(path)
    return paths


def changed_surface_paths(body: str) -> list[str]:
    """Every `- changes /path` of the Surface section (C9), whole, in order, without repeats."""
    paths: list[str] = []
    for path in SURFACE_CHANGES_RE.findall(_sections(body).get("Surface", "")):
        if path not in paths:
            paths.append(path)
    return paths


# ---------------------------------------------------------------- the waits graph


def _graph(slices: list[dict]) -> dict[int, list[int]]:
    """id -> the slice ids it waits for that exist and are not itself (first slice of an id wins)."""
    ids = {slice_["id"] for slice_ in slices}
    graph: dict[int, list[int]] = {}
    for slice_ in slices:
        if slice_["id"] not in graph:
            graph[slice_["id"]] = sorted({w for w in slice_["waits"] if w in ids and w != slice_["id"]})
    return graph


def _unknown_waits(slices: list[dict]) -> list[tuple[int, int]]:
    ids = {s["id"] for s in slices}
    return [(s["id"], w) for s in slices for w in s["waits"] if w not in ids or w == s["id"]]


def _first_cycle(graph: dict[int, list[int]]) -> list[int]:
    """The first cycle a depth-first walk finds, starting points and neighbours in id order."""
    state: dict[int, int] = {}
    stack: list[int] = []

    def visit(node: int) -> list[int]:
        state[node] = 1
        stack.append(node)
        for nxt in graph.get(node, []):
            if state.get(nxt) == 1:
                return stack[stack.index(nxt):] + [nxt]
            if nxt not in state:
                found = visit(nxt)
                if found:
                    return found
        stack.pop()
        state[node] = 2
        return []

    for node in sorted(graph):
        if node not in state:
            found = visit(node)
            if found:
                return found
    return []


def _upstream(graph: dict[int, list[int]], start: int) -> set[int]:
    """Every slice `start` waits for, directly or through other waits."""
    seen: set[int] = set()
    todo = list(graph.get(start, []))
    while todo:
        node = todo.pop()
        if node not in seen:
            seen.add(node)
            todo.extend(graph.get(node, []))
    return seen


# ---------------------------------------------------------------- the checks (C3)


def check_slices(fields: dict, body: str) -> list[str]:
    """The check-card findings K16 to K30, in that order; an empty list means the Slices pass."""
    slices = parse_slices(body)
    findings: list[str] = []
    if not slices:
        findings.append(K16)
    ids = [s["id"] for s in slices]
    if slices and ids != list(range(1, len(slices) + 1)):
        findings.append("slice ids are not S1..S<n> in order")
    for s in slices:
        findings.extend(s["errors"])
    for s in slices:
        if "writes" in s["present"] and not s["writes"]:
            findings.append(f"slice S{s['id']} has no write path")
    for sid, wid in _unknown_waits(slices):
        findings.append(f"slice S{sid} waits for S{wid}, which is not a slice")
    graph = _graph(slices)
    cycle = _first_cycle(graph)
    if cycle:
        findings.append("slices wait in a cycle: " + " -> ".join(f"S{n}" for n in cycle))
    for a in range(len(slices)):
        for b in range(a + 1, len(slices)):
            for pa in write_paths(slices[a]):
                for pb in write_paths(slices[b]):
                    if _nest(pa, pb):
                        findings.append(f"slices S{slices[a]['id']} and S{slices[b]['id']} share or nest a "
                                        f"write path: {pa} and {pb}")
    contract = _sections(body).get("Contract", "")
    for s in slices:
        upstream = _upstream(graph, s["id"])
        for cid in s["uses"]:
            if re.search(rf"\b{cid}\b", contract):
                continue
            if any(cid in o["provides"] for o in slices if o["id"] in upstream):
                continue
            providers = sorted(o["id"] for o in slices if cid in o["provides"] and o["id"] != s["id"])
            hint = f"(wait for S{providers[0]}, or fix {cid} in the Contract)" if providers else \
                "(no slice it waits for provides it)" if cid in s["provides"] else "(no slice provides it)"
            findings.append(f"slice S{s['id']} uses {cid}, which the Contract does not name and no slice it "
                            f"waits for provides {hint}")
    for path in changed_surface_paths(body):
        if not any(_nest(path, w) for s in slices for w in write_paths(s)):
            findings.append(f"Surface changes {path}, which no slice writes")
    for s in slices:
        if "rung" in s["present"] and s["rung"] not in RUNGS:
            findings.append(f"slice S{s['id']} has rung '{s['rung']}', not one of {', '.join(RUNGS)}")
    for s in slices:
        if not isinstance(s["tool_calls"], int) or s["tool_calls"] < 1:
            findings.append(f"slice S{s['id']} has tool_calls '{s['tool_calls']}', not a positive integer")
    if str(fields.get("examples_first")).lower() == "true" and not any(s["tests"] for s in slices):
        findings.append("examples-first card whose slices name no tests path: the test-writer packet would "
                        "have nothing to write")
    waiting = sorted(s["id"] for s in slices if _waits_at_all(s))
    if len(slices) > ORDINARY_RUN and waiting:
        findings.append(f"card has {len(slices)} slices and S{waiting[0]} waits for another: a run holds four "
                        "packets, eight only when no slice waits (SMART-RULE-0024); cut it into two cards or "
                        "remove the waits")
    if len(slices) > PLAN_RUN:
        findings.append(f"card has {len(slices)} slices; a run holds at most eight (SMART-RULE-0024): cut it "
                        "into two cards")
    for s in slices:
        for key, token in s["bad_ids"]:
            kind = "S<n>" if key == "waits" else "C<n>"
            findings.append(f"slice S{s['id']} has an invalid id '{token}' in {key} (ids are {kind})")
    return findings


def _waits_at_all(slice_: dict) -> bool:
    """True when the slice waits for anything, a bad id token included."""
    return bool(slice_["waits"]) or any(key == "waits" for key, _ in slice_["bad_ids"])


# ---------------------------------------------------------------- waves (C4) and the plan (C10)


def waves(slices: list[dict]) -> list[list[int]]:
    """Wave 1 is the slices that wait for nothing; [] when the waits are faulty (K20, K21, K30)."""
    if _unknown_waits(slices) or any(key == "waits" for s in slices for key, _ in s["bad_ids"]):
        return []
    graph = _graph(slices)
    if _first_cycle(graph):
        return []
    level: dict[int, int] = {}

    def wave_of(node: int) -> int:
        if node not in level:
            level[node] = 1 + max((wave_of(w) for w in graph[node]), default=0)
        return level[node]

    result: list[list[int]] = []
    for node in sorted(graph):
        n = wave_of(node)
        while len(result) < n:
            result.append([])
        result[n - 1].append(node)
    return result


def waves_line(slices: list[dict]) -> str:
    """`waves: 1: S1 S2 S3 | 2: S4 | widest: 3`, or `waves: none`."""
    found = waves(slices)
    if not found:
        return "waves: none"
    parts = [f"{n}: " + " ".join(f"S{i}" for i in wave) for n, wave in enumerate(found, 1)]
    return "waves: " + " | ".join(parts) + f" | widest: {max(len(wave) for wave in found)}"


def plan_shape(fields: dict, body: str) -> dict:
    """What `new-run --plan <card>` needs: the findings, the number of slices, and whether none waits."""
    slices = parse_slices(body)
    return {"findings": check_slices(fields, body), "slices": len(slices),
            "single_wave": not any(_waits_at_all(s) for s in slices)}
