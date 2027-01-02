"""The next-wave command of delegate-work (card C5): the packets of a card's next ready wave.

Given a checked, paper-checked card whose Slices are in the fixed form (slices.py) and an open
run, `next-wave` reads everything first (the run, the card, the run's packets and results, the
budget and the machine), then writes one `new-packet` per ready slice through `delegation.main`
and prints the dispatch lines, what is dispatched, what waits and why, and what is done. An
examples-first card gets its test-writer packet first, alone. Nothing is written before a
refusal, except N08, which stops the wave after the packets already written. A card with a
`project_root` gets its paths under that folder, a test command that starts there and
`--project-root` on every packet; `--dry-run` makes the checks of the real call and stops at N11.

Before any packet is written, the computer-wide processor gate of SMART-RULE-0037 runs once per
call (`processor_load.wait_for_processors`, card C5 of the processor-check card); its lines go to
stderr only, so stdout is as it was.

This module imports `delegation`, `cards`, `results`, `slices`, `machine_check` and
`processor_load` at module top; it is imported late, inside `cards.add_parsers`, so the cycle with
`delegation` is the one `cards` already lives with. Standard library only.
"""

from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

import cards
import context_guard
import delegation
import machine_check
import processor_load
import results
import slices
from delegation import discover_root, now_stamp, root_path, run_dir

FILE_RE = re.compile(r"^(W\d\d)(\.result)?\.md$")
SLICE_RE = re.compile(r"^S([1-9]\d*)$")
TEST_WRITER_OBJECTIVE = ("Turn the card's examples into failing tests at the tests paths of its Slices; change "
                         "nothing else.")


def _front(path: Path) -> dict:
    """The file's front matter, or {} when it cannot be read or has none."""
    try:
        text = path.read_bytes().decode("utf-8").replace("\r\n", "\n")
    except (OSError, UnicodeDecodeError):
        return {}
    fields, _ = delegation.parse_front_matter(text)
    return fields or {}


def _complete_packets(root: Path, run: Path, run_id: str) -> dict[str, tuple[dict, dict]]:
    """Every W?? of the run as (packet fields, result fields); N10 when a pair is incomplete."""
    numbers = sorted({m.group(1) for m in (FILE_RE.match(p.name) for p in run.iterdir()) if m})
    found: dict[str, tuple[dict, dict]] = {}
    for short in numbers:
        packet_path, result_path = run / f"{short}.md", run / f"{short}.result.md"
        packet = _front(packet_path) if packet_path.is_file() else {}
        result = _front(result_path) if result_path.is_file() else {}
        reason = ("no result skeleton" if not result_path.is_file() else "no packet file"
                  if not packet_path.is_file() else "front matter unreadable" if not packet or not result else None)
        if reason:
            raise SystemExit(f"error: run {run_id} has an incomplete packet {short} ({reason}): delete "
                             f"{root_path(packet_path, root)} and {root_path(result_path, root)}, then run next-wave "
                             f"again; when {short} is not the highest-numbered packet, open a new run instead "
                             "(new-packet numbers packets by counting files)")
        found[short] = (packet, result)
    return found


def slice_state(root: Path, run: Path, card_path: str) -> dict[int, dict]:
    """Slice id -> {short, status, valid} for the run's packets of this card that carry a card_slice.

    When two packets name one slice, a completed and valid one wins, else the later one.
    """
    state: dict[int, dict] = {}
    for packet_path in delegation.packet_files(run):
        packet = _front(packet_path)
        match = SLICE_RE.match(str(packet.get("card_slice") or ""))
        if packet.get("card") != card_path or not match:
            continue
        short = packet_path.stem
        status = _front(run / f"{short}.result.md").get("status")
        entry = {"short": short, "status": status,
                 "valid": status == "completed" and not results.validate_one(root, run, short)}
        sid = int(match.group(1))
        if sid not in state or not (state[sid]["valid"]):
            state[sid] = entry
    return state


def _state_text(entry: dict) -> str:
    if entry["status"] == "completed" and not entry["valid"]:
        return f"{entry['short']} completed but not valid"
    return f"{entry['short']} {entry['status']}"


def _machine(root: Path, in_flight: int) -> tuple[int, int]:
    """(memory_room, cpu_room) as C5 step 8 measures them now."""
    measured = machine_check.measure_machine()
    cost = machine_check.recorded_session_cost(root, measured["hostname"])
    free, logical = measured.get("free_mb"), measured.get("logical_processors") or 1
    if free is None or not cost:
        memory_room = 1  # unknown memory or cost: as new-run treats it
        by_processors = max(logical // machine_check.PROCESSORS_PER_SESSION, 1)
    else:
        cap = machine_check.machine_capacity(free, logical, cost)
        memory_room, by_processors = cap["by_memory"], cap["by_processors"]
    return memory_room, by_processors - in_flight


def _say(message: str) -> None:
    print(message, file=sys.stderr)


def _processor_gate(args) -> None:
    """C5 (SMART-RULE-0037): the computer-wide processor gate, once per call; stdout is never written.

    The real call waits through processor_load and refuses with L02 before any packet is written;
    `--dry-run` takes one reading without waiting or starting a sampler and says L08 when it is at
    or above the start threshold, L04 when it cannot be measured.
    """
    if args.dry_run:
        try:
            reading = processor_load.current_load(start=False)
        except processor_load.Unsampled as exc:
            _say(processor_load.unmeasured_message(exc))
            return
        if reading["busy"] >= processor_load.START_THRESHOLD:
            _say(processor_load.dry_run_message(reading))
        return
    figures = processor_load.wait_for_processors("next-wave", _say, args.owner_override)
    if not figures["passed"]:
        raise SystemExit(processor_load.refusal_message("next-wave", figures, "--owner-override"))


def _context_argv(args) -> list[str]:
    argv: list[str] = []
    for flag, value in (("--context-tokens", args.context_tokens), ("--context-unknown", args.context_unknown),
                        ("--owner-override", args.owner_override), ("--session", args.session)):
        if value is not None:
            argv += [flag, str(value)]
    return argv


def _issue(args, root: Path, label: str, argv: list[str]) -> None:
    """One `new-packet` through delegation.main; a refusal stops the wave (N08)."""
    head = ["--root", str(root)] + (["--now", args.now] if args.now else [])
    try:
        code = delegation.main(head + argv)
    except SystemExit as exc:
        message = exc.code if isinstance(exc.code, str) else f"exit code {exc.code}"
        raise SystemExit(f"error: next-wave stopped at {label}: {message}")
    if code:
        raise SystemExit(f"error: next-wave stopped at {label}: exit code {code}")


def _dispatch(args, root: Path, shorts: list[str]) -> None:
    if not shorts:
        return
    print(f"Dispatch {len(shorts)} packet(s) in one message:")
    head = ["--root", str(root)] + (["--now", args.now] if args.now else [])
    for short in shorts:
        delegation.main(head + ["dispatch-prompt", "--run", args.run, "--packet", short])


def _under(value: str | None, paths: list[str]) -> list[str]:
    """C8: a card's slash paths under its project_root; unchanged when the card has none."""
    return [slices.under_root(value, p) for p in paths]


def _in_root(value: str | None, command: str) -> str:
    """C8: the test command run in the project root; verbatim when the card has none."""
    return command if value is None else f'cd "{value}" && {command}'


def _dry_check(root: Path, run: Path, label: str, paths: list[str], refs: list[str],
               earlier: list[tuple[str, list[str]]]) -> None:
    """C9: the checks new-packet makes in the real call, re-raised as N11; `earlier` is (planned short, paths)."""
    try:
        delegation.check_write_overlap(root, delegation.packet_files(run), paths)
        for short, named in earlier:
            for mine, theirs in ((m, t) for m in paths for t in named):
                a, b = delegation.resolve(root, mine).resolve(), delegation.resolve(root, theirs).resolve()
                if delegation.within(a, b) or delegation.within(b, a):
                    raise SystemExit(f"error: {mine} overlaps {theirs}, already named by {short}; split the work so "
                                     "no two packets change the same file, or give one worker its own worktree")
        delegation.check_context_refs(root, refs)
    except SystemExit as exc:
        message = exc.code if isinstance(exc.code, str) else f"exit code {exc.code}"
        raise SystemExit(f"error: next-wave --dry-run would stop at {label}: {message}")


def _base_argv(args, fields: dict, card_path: str, title: str, objective: str, paths: list[str],
               test_command: str, model: str, reason: str, tool_calls: int, reads: list[str],
               value: str | None = None) -> list[str]:
    """`paths` and `reads` already under the root (C8); `value` adds --project-root when the card has one."""
    argv = ["new-packet", "--run", args.run, "--title", title, "--objective", objective, "--context", card_path]
    for ref in reads:
        argv += ["--context", ref]
    argv += ["--writes", "paths"]
    for path in paths:
        argv += ["--path", path]
    argv += ["--check-level", str(fields.get("check_level")), "--test-command", test_command, "--model", model,
             "--model-reason", reason, "--max-tool-calls", str(tool_calls)]
    if getattr(args, "no_paper_check", None):
        argv += ["--no-paper-check", args.no_paper_check]
    if value is not None:
        argv += ["--project-root", value]
    return argv


def cmd_next_wave(args) -> int:
    root = discover_root(args.root)
    stamp = now_stamp(args.now)
    run = run_dir(root, args.run)  # step 1
    run_meta, _ = delegation.load(run / "RUN.md")
    if run_meta.get("status") != "open":
        raise SystemExit(f"error: run {args.run} is closed (status {run_meta.get('status')})")
    fields, body, path = cards.load_card(root, args.card)  # step 2
    card_path = root_path(path, root)
    card_id = fields.get("id")
    value = cards.project_root(fields)  # C8: None keeps every argument exactly today's
    examples_first = fields.get("examples_first") == "true"
    tester = examples_first and args.tests_first is None
    cards.prepare(root, run, argparse.Namespace(card=args.card, card_role="test-writer" if tester else "build",
                                                tests_first=args.tests_first, check_level=fields.get("check_level"),
                                                no_card=None,
                                                no_paper_check=getattr(args, "no_paper_check", None)), stamp)
    findings = slices.check_slices(fields, body)  # step 3
    if findings:
        raise SystemExit(f"error: card {card_id} Slices: {findings[0]}")
    parsed = slices.parse_slices(body)
    by_id = {s["id"]: s for s in parsed}
    wave_of = {sid: n for n, wave in enumerate(slices.waves(parsed), 1) for sid in wave}
    marked: list[int] = []  # step 4
    for token in args.done or []:
        match = SLICE_RE.match(token)
        if not match or int(match.group(1)) not in by_id:
            raise SystemExit(f"error: --done {token} is not a slice of card {card_id}")
        marked.append(int(match.group(1)))

    packets = _complete_packets(root, run, args.run)  # step 5
    checked = fields.get("checked_hash")
    for short, (packet, _) in packets.items():
        if packet.get("card") == card_path and packet.get("card_hash") != checked:
            raise SystemExit(f"error: run {args.run} holds {short} for card {card_id} at hash "
                             f"{packet.get('card_hash')}; the card is now at hash {checked}: open a new run for it")
    state = slice_state(root, run, card_path)
    in_flight = sum(1 for _, result in packets.values() if result.get("status") == "pending")
    count = len(packets)
    numbered = len(delegation.packet_files(run))  # new-packet numbers by this glob, not by `count`
    budget = int(run_meta.get("max_workers") or delegation.DEFAULT_MAX_WORKERS)

    def room(needed: int) -> tuple[int, str]:  # step 8: budget (N09), then the machine; reads `ready` below
        if budget - count < needed:
            raise SystemExit(f"error: run {args.run} has room for {budget - count} more packet(s) but card {card_id} "
                             f"still needs {needed}: open the run with --max-workers {count + needed}")
        memory_room, cpu_room = _machine(root, in_flight)
        why = f"machine: memory allows {memory_room}, processors allow {cpu_room} with {in_flight} in flight"
        _processor_gate(args)
        return (len(ready) if args.owner_override else max(min(memory_room, cpu_room), 0)), why

    written_word = "would write" if args.dry_run else "written"
    if tester:  # step 6
        mine = [short for short, (packet, _) in packets.items()
                if packet.get("card") == card_path and packet.get("card_role") == "test-writer"]
        if mine:
            status = packets[mine[0]][1].get("status")
            print(f"{written_word}: none")
            print(f"test-writer: {mine[0]} ({status}); the build waves need --tests-first {args.run}/{mine[0]} in a "
                  "fresh run once it validates")
            return 0
        ready = [0]
        allowed, why = room(1)
        short = f"W{numbered + 1:02d}"
        if allowed < 1:
            print(f"{written_word}: none")
            print(f"waiting: test-writer ({why})")
            return 0
        tests = _under(value, slices.write_paths({"writes": [], "tests": [t for s in parsed for t in s["tests"]]}))
        commands = list(dict.fromkeys(s["test_command"] for s in parsed))
        reads = _under(value, list(dict.fromkeys(r for s in parsed for r in s["reads"])))
        if args.dry_run:
            _dry_check(root, run, "test-writer", tests, [card_path] + reads, [])
        else:
            argv = _base_argv(args, fields, card_path, f"Tests first: {fields.get('title')}", TEST_WRITER_OBJECTIVE,
                              tests, " ; ".join(_in_root(value, c) for c in commands), "test-writer",
                              f"card {card_id}: test-writer wave before the build (examples_first)",
                              sum(s["tool_calls"] for s in parsed), reads, value)
            _issue(args, root, "test-writer",
                   argv + ["--card", card_path, "--card-role", "test-writer"] + _context_argv(args))
        print(f"{written_word}: {short} test-writer")
        if not args.dry_run:
            _dispatch(args, root, [short])
        print(f"test-writer: {short} (pending); the build waves need --tests-first {args.run}/{short} in a fresh "
              "run once it validates")
        return 0

    # step 7
    done = {sid: f"{entry['short']}" for sid, entry in state.items() if entry["status"] == "completed"
            and entry["valid"]}
    for sid in marked:
        done.setdefault(sid, "--done")
    dispatched = {sid: entry for sid, entry in state.items() if sid not in done}
    ready = [s["id"] for s in parsed if s["id"] not in done and s["id"] not in dispatched
             and all(w in done for w in s["waits"])]
    needed = sum(1 for s in parsed if s["id"] not in done and s["id"] not in dispatched)
    allowed, why = room(needed)
    chosen, held = ready[:min(len(ready), allowed)], ready[min(len(ready), allowed):]

    def head(ids: list[int]) -> None:  # the written, dispatch and dispatched lines of step 10
        print(f"{written_word}: " + ("; ".join(f"{planned[sid]['short']} S{sid} (wave {wave_of[sid]})" for sid in ids)
                                     or "none"))
        if not args.dry_run:
            _dispatch(args, root, [planned[sid]["short"] for sid in ids])
        print("dispatched: " + (", ".join(f"S{sid} ({_state_text(dispatched[sid])})" for sid in sorted(dispatched))
                                or "none"))

    planned: dict[int, dict] = {}  # step 9
    earlier: list[tuple[str, list[str]]] = []  # C9 step 2: the dry run's planned shorts and their paths
    for n, sid in enumerate(chosen, 1):
        s = by_id[sid]
        planned[sid] = {"short": f"W{numbered + n:02d}", "status": "pending", "valid": False}
        paths, reads = _under(value, slices.write_paths(s)), _under(value, s["reads"])
        if args.dry_run:  # C9: the checks of the real call, before `would write:` is printed
            _dry_check(root, run, f"S{sid}", paths, [card_path] + reads, earlier)
            earlier.append((planned[sid]["short"], paths))
            continue
        argv = _base_argv(args, fields, card_path, f"S{sid} {s['title']}", s["objective"], paths,
                          _in_root(value, s["test_command"]), f"worker-{s['rung']}",
                          f"card {card_id} slice S{sid}: rung {s['rung']}, fixed by the design worker and "
                          "approved with the card", s["tool_calls"], reads, value)
        argv += ["--acceptance", f"Every Definition of Done item answered; the tests of S{sid} pass under its test "
                 "command", "--exclude", "The write paths of every other slice of the card", "--card", card_path,
                 "--card-role", "build", "--card-slice", f"S{sid}", "--card-wave", str(wave_of[sid])]
        if args.tests_first:
            argv += ["--tests-first", args.tests_first]
        try:
            _issue(args, root, f"S{sid}", argv + _context_argv(args))
        except SystemExit:  # N08: what was written is complete; say so, then stop
            head(chosen[:n - 1])
            raise

    head(chosen)  # step 10
    known = {**state, **planned}
    waiting: list[str] = []
    for s in parsed:
        sid = s["id"]
        if sid in held:
            waiting.append(f"S{sid} ({why})")
        elif sid not in done and sid not in dispatched and sid not in planned:
            states = [f"S{w} " + (_state_text(known[w]) if w in known else "not dispatched")
                      for w in s["waits"] if w not in done]
            waiting.append(f"S{sid} (waits {' '.join(f'S{w}' for w in s['waits'])}; {', '.join(states)})")
    print("waiting: " + ("; ".join(waiting) or "none"))
    print("done: " + (", ".join(f"S{sid} ({done[sid]})" for sid in sorted(done)) or "none"))
    if len(done) == len(parsed):
        print(f"all {len(parsed)} slices done")
    return 0


def add_parsers(sub) -> None:
    """Register next-wave on delegation.py's subparsers (called from cards.add_parsers)."""
    p = sub.add_parser("next-wave")
    p.add_argument("--run", required=True)
    p.add_argument("--card", required=True)
    p.add_argument("--tests-first", default=None, metavar="RUN/PACKET", help="the card's validated test-writer packet")
    p.add_argument("--no-paper-check", default=None, metavar="REASON", help="the card was not checked on paper: why")
    p.add_argument("--done", action="append", metavar="S<n>", help="a slice whose work landed outside this run")
    p.add_argument("--dry-run", action="store_true", help="print what would be written; write nothing")
    context_guard.add_context_arguments(p)
    p.set_defaults(func=cmd_next_wave)
