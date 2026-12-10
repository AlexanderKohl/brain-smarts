"""What a delegation run's parallel work bought, recorded by close-run as `parallel_metrics` (card C8).

The figures are elapsed time, not working time: from a packet's `created` to its result file's
modification time, so a packet written before it was dispatched, a question and its answer and a
resumed worker all count, and `measure` says so on the record. Every run before this change carries
the same two times, so old and new runs are measured alike.

This module imports `delegation` at module top for `load` and `packet_files` only; delegation.py
imports it inside `cmd_close_run`, and results.py at module top. Standard library only.
"""

from __future__ import annotations

from collections import Counter
from datetime import datetime
from pathlib import Path

from delegation import load, packet_files

MEASURE = "elapsed from packet creation to result file; waiting on dispatch and on questions included"


def _created(packet: Path) -> tuple[dict, datetime | None]:
    """The packet's front matter and its `created` time, or None when either cannot be read or parsed."""
    try:
        meta, _ = load(packet)
    except (OSError, UnicodeDecodeError, ValueError):
        return {}, None
    try:
        created = datetime.fromisoformat(str(meta.get("created")))
    except ValueError:
        return meta, None
    return meta, created if created.tzinfo else created.astimezone()


def _reported(result: Path) -> tuple[bool, datetime | None]:
    """(readable, modification time when the result is no longer pending)."""
    try:
        meta, _ = load(result)
        mtime = result.stat().st_mtime
    except (OSError, UnicodeDecodeError, ValueError):
        return False, None
    if not meta:
        return False, None
    if meta.get("status") == "pending":
        return True, None
    return True, datetime.fromtimestamp(mtime).astimezone()


def _minutes(seconds: float) -> float:
    return round(seconds / 60, 1)


def metrics(run: Path) -> dict:
    """The six figures of C8, in their order, from the run folder's packet and result files."""
    packets = packet_files(run)
    waves: Counter = Counter()
    starts, ends, unreadable = [], [], []
    packet_seconds = 0.0
    for packet in packets:
        meta, created = _created(packet)
        if meta.get("card_wave") is not None:
            waves[str(meta["card_wave"])] += 1
        readable, done = _reported(run / f"{packet.stem}.result.md")
        if created is None or not readable:
            unreadable.append(packet.stem)
            continue
        if done is None:
            continue
        starts.append(created)
        ends.append(done)
        packet_seconds += (done - created).total_seconds()
    return {
        "packets": len(packets),
        "widest_wave": max(waves.values()) if waves else None,
        "elapsed_minutes": _minutes((max(ends) - min(starts)).total_seconds()) if ends else None,
        "packet_elapsed_minutes": _minutes(packet_seconds) if ends else None,
        "measure": MEASURE,
        "unreadable": " ".join(unreadable) or "none",
    }


def _shown(value) -> str:
    return "-" if value is None else str(value)


def metrics_line(m: dict) -> str:
    """The one line `summarise` prints for a closed run's `parallel_metrics`."""
    return (f"metrics: packets {_shown(m.get('packets'))}; widest wave {_shown(m.get('widest_wave'))}; "
            f"elapsed {_shown(m.get('elapsed_minutes'))} min; packet elapsed "
            f"{_shown(m.get('packet_elapsed_minutes'))} min (creation to result, waits included)")


def unreadable_lines(m: dict, run_ref: str) -> list[str]:
    """M01: one warning per short in `unreadable`, printed by `summarise` before the metrics line."""
    shorts = str(m.get("unreadable") or "none").split()
    return [f"WARN metrics: {run_ref}/{short}.result.md could not be read" for short in shorts if short != "none"]
