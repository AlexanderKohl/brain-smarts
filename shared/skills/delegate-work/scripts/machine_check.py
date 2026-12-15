#!/usr/bin/env python3
"""The machine check of new-run (SMART-RULE-0037): measure this computer, read its recorded
session cost from /memory/OWNER.md, and refuse more workers than it can carry; then wait, through
processor_load.wait_for_processors, until the computer's processors are below the start threshold.

Used by delegation.py; tests inject the measurement by patching measure_machine here, and the
processor reading by patching processor_load.current_load. Standard library only, Windows and POSIX.
"""

from __future__ import annotations

import ctypes
import os
import socket
import sys
from pathlib import Path

import processor_load


def unquote(value: str) -> str:
    if len(value) >= 2 and value[0] == value[-1] and value[0] in "'\"":
        return value[1:-1]
    return value


# The rule's figures: keep back 20 % of free memory for the owner's own work, at least 300 MB,
# and allow at most one session per two logical processors, always at least one.
MARGIN_SHARE = 0.20
MARGIN_MIN_MB = 300
PROCESSORS_PER_SESSION = 2


def measure_machine() -> dict:
    """Free memory in MB, logical processors and hostname of the computer in use.

    Windows: GlobalMemoryStatusEx through ctypes. POSIX: MemAvailable in /proc/meminfo, else
    os.sysconf. free_mb is None when it cannot be measured.
    """
    free_mb = None
    if os.name == "nt":
        class MemoryStatusEx(ctypes.Structure):
            _fields_ = [("dwLength", ctypes.c_ulong), ("dwMemoryLoad", ctypes.c_ulong),
                        ("ullTotalPhys", ctypes.c_ulonglong), ("ullAvailPhys", ctypes.c_ulonglong),
                        ("ullTotalPageFile", ctypes.c_ulonglong), ("ullAvailPageFile", ctypes.c_ulonglong),
                        ("ullTotalVirtual", ctypes.c_ulonglong), ("ullAvailVirtual", ctypes.c_ulonglong),
                        ("ullAvailExtendedVirtual", ctypes.c_ulonglong)]
        status = MemoryStatusEx()
        status.dwLength = ctypes.sizeof(MemoryStatusEx)
        if ctypes.windll.kernel32.GlobalMemoryStatusEx(ctypes.byref(status)):
            free_mb = status.ullAvailPhys // (1024 * 1024)
    else:
        try:
            with open("/proc/meminfo", encoding="ascii") as handle:
                for line in handle:
                    if line.startswith("MemAvailable:"):
                        free_mb = int(line.split()[1]) // 1024
                        break
        except OSError:
            pass
        if free_mb is None:
            try:
                free_mb = os.sysconf("SC_AVPHYS_PAGES") * os.sysconf("SC_PAGE_SIZE") // (1024 * 1024)
            except (ValueError, OSError, AttributeError):
                free_mb = None
    return {"free_mb": free_mb, "logical_processors": os.cpu_count() or 1,
            "hostname": socket.gethostname()}


def recorded_session_cost(root: Path, hostname: str) -> int | None:
    """agent_session_cost_mb of the /memory/OWNER.md `machines` row whose hostname matches."""
    owner = root / "memory" / "OWNER.md"
    if not owner.is_file():
        return None
    text = owner.read_text(encoding="utf-8")
    if not text.startswith("---"):
        return None
    end = text.find("\n---", 3)
    rows: list[dict] = []
    inside = False
    for line in text[3:end if end != -1 else None].splitlines():
        if not line.strip():
            continue
        if not line.startswith(" ") and not line.startswith("-"):
            inside = line.split(":", 1)[0].strip() == "machines"
            continue
        if not inside:
            continue
        stripped = line.strip()
        if stripped.startswith("- "):
            rows.append({})
            stripped = stripped[2:]
        if rows and ":" in stripped:
            key, _, value = stripped.partition(":")
            rows[-1][key.strip()] = unquote(value.strip())
    wanted = hostname.split(".")[0].lower()
    for row in rows:
        if str(row.get("hostname", "")).split(".")[0].lower() == wanted:
            try:
                return int(float(row.get("agent_session_cost_mb")))
            except (TypeError, ValueError):
                return None
    return None


def machine_capacity(free_mb: int, logical: int, cost_mb: int) -> dict:
    """SMART-RULE-0037's formula: the sessions this machine can carry, with the figures."""
    margin = max(int(free_mb * MARGIN_SHARE), MARGIN_MIN_MB)
    by_memory = max(free_mb - margin, 0) // cost_mb if cost_mb > 0 else 0
    by_processors = max(logical // PROCESSORS_PER_SESSION, 1)
    allowed = max(min(by_memory, by_processors), 1)
    return {"free_mb": free_mb, "margin_mb": margin, "session_cost_mb": cost_mb,
            "logical_processors": logical, "by_memory": by_memory, "by_processors": by_processors,
            "allowed": allowed, "tight": by_memory < 1}


def _say(message: str) -> None:
    print(message, file=sys.stderr)


def processor_gate(override: str | None) -> dict:
    """SMART-RULE-0037's processor check for new-run (card C4): wait until the processors are below the
    start threshold, or refuse naming the figures. Returns the four processor fields of the figures."""
    processors = processor_load.wait_for_processors("new-run", _say, override)
    if not processors["passed"]:
        raise SystemExit(processor_load.refusal_message("new-run", processors, "--owner-override"))
    return {"processor_busy_percent": processors["busy_percent"],
            "processor_window_seconds": processors["window_seconds"],
            "processor_waited_seconds": processors["waited_seconds"],
            "processor_unmeasured": processors["unmeasured"]}


def machine_check(root: Path, workers: int, override: str | None) -> dict:
    """Refuse a run of more workers than this machine can carry, naming the figures; then wait for
    the processors (a run refused by memory never waits).

    Returns the figures to record in the run. --owner-override REASON proceeds past a refusal.
    """
    measured = measure_machine()
    host = measured["hostname"]
    cost = recorded_session_cost(root, host)
    if measured["free_mb"] is None or cost is None:
        missing = ("free memory could not be measured" if measured["free_mb"] is None else
                   f"/memory/OWNER.md records no agent_session_cost_mb for hostname {host} under machines")
        figures = {"hostname": host, "free_mb": measured["free_mb"],
                   "logical_processors": measured["logical_processors"], "session_cost_mb": cost,
                   "allowed": None}
        if workers > 1 and not override:
            raise SystemExit(f"error: new-run refused: {missing}, so the machine check of SMART-RULE-0037 "
                             f"cannot allow {workers} workers. Record the machine and its measured session "
                             "cost first, or --max-workers 1, or --owner-override REASON.")
        if workers > 1:
            print(f"warning: machine check skipped ({missing}); owner override recorded", file=sys.stderr)
        return {**figures, **processor_gate(override)}
    figures = machine_capacity(int(measured["free_mb"]), int(measured["logical_processors"]), cost)
    figures = {"hostname": host, **figures}
    detail = (f"{figures['free_mb']} MB free, {figures['margin_mb']} MB kept back, "
              f"{cost} MB per session gives {figures['by_memory']} by memory; "
              f"{figures['logical_processors']} logical processors give {figures['by_processors']}; "
              f"allowed {figures['allowed']}")
    if workers > figures["allowed"]:
        if not override:
            raise SystemExit(f"error: new-run refused: {workers} workers is more than this machine "
                             f"({host}) can carry under SMART-RULE-0037: {detail}. Use --max-workers "
                             f"{figures['allowed']}, wait for memory to free up, or --owner-override REASON.")
        print(f"warning: {workers} workers is more than this machine can carry ({detail}); "
              "owner override recorded", file=sys.stderr)
    elif figures["tight"]:
        print(f"warning: even one session is tight on this machine ({detail})", file=sys.stderr)
    return {**figures, **processor_gate(override)}
