#!/usr/bin/env python3
"""The computer-wide processor load of SMART-RULE-0037: one sampler per computer, its reading and
the wait before work starts. Card CARD-20261215-083935, contract C1, C2, C3 and C7.

  python shared/skills/delegate-work/scripts/processor_load.py read [--dir DIR] [--no-start]
  python shared/skills/delegate-work/scripts/processor_load.py sample [--seconds N]
  python shared/skills/delegate-work/scripts/processor_load.py serve [--dir DIR]

The sampler (`serve`) is started on demand by the first reader, keeps a one-minute average of the
processors' busy share in `processor-load.json` in a per-user folder under the system temp folder
(`BRAIN_MACHINE_DIR` overrides it), and exits once no reader has asked for SAMPLER_IDLE_SECONDS. A
reading older than FRESH_SECONDS, or none, is replaced by a fresh SAMPLE_SECONDS sample. Work starts
only below START_THRESHOLD; `wait_for_processors` waits up to WAIT_SECONDS for that, and the caller
turns a failed wait into its own refusal. The time readers came here from test_shards_local.py
unchanged (GetSystemTimes on Windows, /proc/stat on Linux). Standard library only.
"""

from __future__ import annotations

import argparse
import getpass
import json
import os
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from typing import Callable

START_THRESHOLD = 0.75
WINDOW_SECONDS = 60
FRESH_SECONDS = 10
SAMPLE_SECONDS = 5
SAMPLER_TICK_SECONDS = 5
SAMPLER_IDLE_SECONDS = 180
WAIT_SECONDS = 600
WAIT_POLL_SECONDS = 10
WAIT_SAY_SECONDS = 30

READING_FILE = "processor-load.json"
ASK_FILE = "processor-load.ask"
PID_FILE = "sampler.pid"
READING_KEYS = ("busy", "window_seconds", "samples", "measured_at", "pid", "started_at")
STILL_ACTIVE = 259
PROCESS_QUERY_LIMITED_INFORMATION = 0x1000

pause = time.sleep  # a seam: looked up on the module at call time, so tests patch it
_start_warned = False  # L07 is printed once per process


class Unsampled(Exception):
    """The processor load could not be sampled; the message says why (TS18)."""


# -- the time readers, moved from test_shards_local.py unchanged ----------------------------------------
def times_from_filetimes(idle: int, kernel: int, user: int) -> tuple[int, int]:
    """GetSystemTimes: the kernel time includes the idle time, so the total is kernel + user."""
    return idle, kernel + user


def times_from_proc_stat(text: str) -> tuple[int, int]:
    """The first `cpu` line of /proc/stat: idle is idle + iowait, the total the sum of all fields."""
    for line in text.splitlines():
        fields = line.split()
        if fields and fields[0] == "cpu":
            values = [int(v) for v in fields[1:]]
            if len(values) < 4:
                raise Unsampled("the cpu line of /proc/stat has fewer than four fields")
            return values[3] + (values[4] if len(values) > 4 else 0), sum(values)
    raise Unsampled("/proc/stat has no cpu line")


def read_times() -> tuple[int, int]:
    """The cumulative idle and total processor times of this computer."""
    if sys.platform == "win32":
        import ctypes
        idle, kernel, user = ctypes.c_ulonglong(), ctypes.c_ulonglong(), ctypes.c_ulonglong()
        if not ctypes.windll.kernel32.GetSystemTimes(ctypes.byref(idle), ctypes.byref(kernel), ctypes.byref(user)):
            raise Unsampled("GetSystemTimes failed")
        return times_from_filetimes(idle.value, kernel.value, user.value)
    if sys.platform.startswith("linux"):
        try:
            text = Path("/proc/stat").read_text(encoding="ascii")
        except OSError as exc:
            raise Unsampled(f"/proc/stat cannot be read: {exc}") from None
        return times_from_proc_stat(text)
    raise Unsampled(f"no load reading on {sys.platform}")


def busy_between(first: tuple[int, int], second: tuple[int, int]) -> float:
    idle, total = second[0] - first[0], second[1] - first[1]
    if total <= 0:
        raise Unsampled("the processor times did not move")
    return min(max(1.0 - idle / total, 0.0), 1.0)


def _wrapped(exc: Exception) -> Unsampled:
    return Unsampled(str(exc) or type(exc).__name__)


def sample_load(seconds: float = SAMPLE_SECONDS, pause: Callable[[float], None] | None = None) -> float:
    """busy = 1 - idle delta / total delta over `seconds`; Unsampled when it cannot be taken."""
    wait = pause if pause is not None else _module_pause()
    try:
        first = _module_read()()
        wait(seconds)
        return busy_between(first, _module_read()())
    except Unsampled:
        raise
    except (OSError, ValueError, AttributeError, TypeError) as exc:
        raise _wrapped(exc) from None


def _module_pause() -> Callable[[float], None]:
    return globals()["pause"]


def _module_read() -> Callable[[], tuple[int, int]]:
    return globals()["read_times"]


# -- the folder, the reading file and the sampler's pid ----------------------------------------------
def default_dir() -> Path:
    """$BRAIN_MACHINE_DIR, else one per-user folder under the system temp folder (one per computer)."""
    override = os.environ.get("BRAIN_MACHINE_DIR")
    if override:
        return Path(override)
    try:
        user = getpass.getuser()
    except Exception:  # no login name on this platform: still one folder per account
        user = str(os.getuid()) if hasattr(os, "getuid") else "user"
    safe = "".join(ch if ch.isalnum() else "-" for ch in user.lower())
    return Path(tempfile.gettempdir()) / f"brain-machine-{safe}"


def _touch(path: Path) -> None:
    try:
        with open(path, "a", encoding="utf-8"):
            pass
        os.utime(path, None)
    except OSError:
        pass  # a read-only temp folder: the sampler exits after `idle` and the next reader restarts it


def read_reading(directory: Path, now: float) -> dict | None:
    """C2's reading when it parses, carries every key and is no older than FRESH_SECONDS; else None (L06)."""
    try:
        data = json.loads((directory / READING_FILE).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    if not isinstance(data, dict) or any(key not in data for key in READING_KEYS):
        return None
    busy, window, measured = data["busy"], data["window_seconds"], data["measured_at"]
    if not all(isinstance(v, (int, float)) and not isinstance(v, bool) for v in (busy, window, measured)):
        return None
    if now - measured > FRESH_SECONDS:
        return None
    return data


def _read_pid(directory: Path) -> int | None:
    try:
        return int((directory / PID_FILE).read_text(encoding="utf-8").strip())
    except (OSError, ValueError):
        return None


def _pid_alive(pid: int) -> bool:
    if pid <= 0:
        return False
    if sys.platform == "win32":
        import ctypes
        from ctypes import wintypes
        kernel32 = ctypes.windll.kernel32
        kernel32.OpenProcess.restype = wintypes.HANDLE
        kernel32.OpenProcess.argtypes = (wintypes.DWORD, wintypes.BOOL, wintypes.DWORD)
        handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
        if not handle:
            return False
        try:
            code = wintypes.DWORD()
            if not kernel32.GetExitCodeProcess(handle, ctypes.byref(code)):
                return False
            return code.value == STILL_ACTIVE
        finally:
            kernel32.CloseHandle(handle)
    try:
        os.kill(pid, 0)
    except PermissionError:
        return True  # the process exists under another account
    except OSError:
        return False
    return True


def sampler_alive(directory: Path) -> bool:
    """`sampler.pid` holds an integer and that process is alive; false on any error."""
    try:
        pid = _read_pid(Path(directory))
        return pid is not None and _pid_alive(pid)
    except Exception:
        return False


def _warn_start(error: object, say: Callable[[str], None] | None) -> None:
    global _start_warned
    if _start_warned:
        return
    _start_warned = True
    message = f"warning: the processor sampler could not be started ({error}); readings are fresh samples"
    if say is not None:
        say(message)
    else:
        print(message, file=sys.stderr, flush=True)


def start_sampler(directory: Path, say: Callable[[str], None] | None = None) -> int | None:
    """Start `serve` detached from this process; its pid, or None after L07 when it cannot start.

    The sampler works in its own folder, not the caller's: on Windows a process's working folder
    cannot be deleted while it runs, so a sampler started from a session copy would hold that copy
    until it went idle."""
    command = [sys.executable, str(Path(__file__).resolve()), "serve", "--dir", str(directory)]
    options: dict = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL,
                     "stderr": subprocess.DEVNULL, "close_fds": True, "cwd": str(directory)}
    if sys.platform == "win32":
        options["creationflags"] = subprocess.DETACHED_PROCESS | subprocess.CREATE_NEW_PROCESS_GROUP
    else:
        options["start_new_session"] = True
    try:
        return subprocess.Popen(command, **options).pid
    except OSError as exc:
        _warn_start(exc, say)
        return None


def current_load(directory: Path | None = None, start: bool = True, now: Callable[[], float] = time.time) -> dict:
    """The sampler's fresh reading, else a fresh sample (starting the sampler when none is alive)."""
    folder = Path(directory) if directory is not None else default_dir()
    made = True
    try:
        folder.mkdir(parents=True, exist_ok=True)
    except OSError as exc:
        made = False
        if start:
            _warn_start(exc, None)
    moment = now()
    if made:
        _touch(folder / ASK_FILE)
        reading = read_reading(folder, moment)
        if reading is not None:
            return {"busy": float(reading["busy"]), "window_seconds": int(reading["window_seconds"]),
                    "measured_at": float(reading["measured_at"]), "source": "sampler"}
        if start and not sampler_alive(folder):
            start_sampler(folder)
    busy = sample_load()
    return {"busy": busy, "window_seconds": SAMPLE_SECONDS, "measured_at": moment, "source": "fresh"}


# -- the sampler -------------------------------------------------------------------------------------
def _write_reading(directory: Path, data: dict) -> None:
    target = directory / READING_FILE
    temporary = directory / f"{READING_FILE}.{os.getpid()}.tmp"
    temporary.write_text(json.dumps(data), encoding="utf-8")
    os.replace(temporary, target)


def _asked_within(directory: Path, idle: float, moment: float) -> bool:
    try:
        return moment - (directory / ASK_FILE).stat().st_mtime <= idle
    except OSError:
        return False


def _remove_own_pid(directory: Path) -> None:
    try:
        if _read_pid(directory) == os.getpid():
            (directory / PID_FILE).unlink()
    except OSError:
        pass


def serve(directory: Path, tick: float = SAMPLER_TICK_SECONDS, idle: float = SAMPLER_IDLE_SECONDS,
          window: float = WINDOW_SECONDS, pause: Callable[[float], None] | None = None,
          now: Callable[[], float] = time.time, read: Callable[[], tuple[int, int]] | None = None) -> int:
    """The sampler's loop: a rolling mean of `window // tick` ticks written to C2 until no one asks."""
    folder = Path(directory)
    wait = pause if pause is not None else _module_pause()
    reader = read if read is not None else _module_read()
    other = _read_pid(folder)
    if other is not None and other != os.getpid() and sampler_alive(folder):
        return 0  # one sampler per computer
    try:
        folder.mkdir(parents=True, exist_ok=True)
        (folder / PID_FILE).write_text(str(os.getpid()), encoding="utf-8")
    except OSError:
        return 1
    keep = max(1, int(window // tick)) if tick > 0 else 1
    samples: list[float] = []
    started = now()
    code = 0
    try:
        try:
            previous = reader()
        except (OSError, ValueError, AttributeError, TypeError) as exc:
            raise _wrapped(exc) from None
        while folder.is_dir():
            wait(tick)
            try:
                current = reader()
            except (OSError, ValueError, AttributeError, TypeError) as exc:
                raise _wrapped(exc) from None
            samples.append(busy_between(previous, current))
            previous = current
            del samples[:-keep]
            moment = now()
            span = len(samples) * tick
            try:
                _write_reading(folder, {"busy": sum(samples) / len(samples),
                                        "window_seconds": int(span) if float(span).is_integer() else span,
                                        "samples": len(samples), "measured_at": moment, "pid": os.getpid(),
                                        "started_at": started})
            except OSError:
                break  # the folder is gone or cannot be written: nothing to keep
            if not _asked_within(folder, idle, moment):
                break
    except Unsampled:
        code = 1
    finally:
        _remove_own_pid(folder)
    return code


# -- the wait ----------------------------------------------------------------------------------------
def percent(busy: float) -> float:
    return round(busy * 100.0, 1)


def _figures(reading: dict | None, waited: float, unmeasured: str | None, passed: bool) -> dict:
    return {"busy_percent": percent(reading["busy"]) if reading else None,
            "window_seconds": int(reading["window_seconds"]) if reading else None,
            "source": reading.get("source") if reading else None,
            "waited_seconds": int(round(waited)), "unmeasured": unmeasured, "passed": passed}


def unmeasured_message(why: object) -> str:
    return f"warning: processor load could not be measured ({why}); the processor check of SMART-RULE-0037 is skipped"


def waiting_message(label: str, reading: dict, waited: float, timeout: float) -> str:
    return (f"{label}: waiting for the processors: {percent(reading['busy']):g} % busy over the last "
            f"{int(reading['window_seconds'])} s, the start threshold is 75 % (SMART-RULE-0037); "
            f"waited {int(round(waited))} s of {int(round(timeout))} s")


def override_message(reading: dict) -> str:
    return (f"warning: processors {percent(reading['busy']):g} % busy over {int(reading['window_seconds'])} s, "
            f"above the 75 % start threshold; owner override recorded")


def refusal_message(label: str, figures: dict, way_out: str, timeout: float = WAIT_SECONDS) -> str:
    """L02, for the caller that turns `passed: False` into its refusal (`way_out`: e.g. --owner-override)."""
    return (f"error: {label} refused: the processors stayed at or above 75 % for {int(round(timeout))} s "
            f"(last reading {figures['busy_percent']:g} % over {figures['window_seconds']} s); "
            f"wait for the load to drop, or {way_out} REASON")


def dry_run_message(reading: dict) -> str:
    """L08, for `next-wave --dry-run`."""
    return (f"next-wave --dry-run: processors {percent(reading['busy']):g} % busy over "
            f"{int(reading['window_seconds'])} s, at or above the 75 % start threshold; the real call would wait")


def wait_for_processors(label: str, say: Callable[[str], None], override: str | None = None,
                        directory: Path | None = None, timeout: float = WAIT_SECONDS,
                        now: Callable[[], float] = time.monotonic, pause: Callable[[float], None] | None = None,
                        reading: dict | None = None) -> dict:
    """The one gate: passes below START_THRESHOLD, under an override, or unmeasured; else waits up to `timeout`."""
    wait = pause if pause is not None else _module_pause()
    began = now()
    try:
        current = reading if reading is not None else current_load(directory)
    except Unsampled as exc:
        say(unmeasured_message(exc))
        return _figures(None, 0, str(exc), True)
    if current["busy"] < START_THRESHOLD:
        return _figures(current, 0, None, True)
    if override:
        say(override_message(current))
        return _figures(current, 0, None, True)
    said: float | None = None
    while True:
        waited = now() - began
        if current["busy"] < START_THRESHOLD:
            return _figures(current, waited, None, True)
        if waited >= timeout:
            return _figures(current, waited, None, False)
        if said is None or waited - said >= WAIT_SAY_SECONDS:
            say(waiting_message(label, current, waited, timeout))
            said = waited
        wait(min(WAIT_POLL_SECONDS, timeout - waited))
        try:
            current = current_load(directory)
        except Unsampled as exc:
            say(unmeasured_message(exc))
            return _figures(None, now() - began, str(exc), True)


# -- the command line --------------------------------------------------------------------------------
def reading_line(reading: dict) -> str:
    return f"processors: {percent(reading['busy']):g} % busy over {reading['window_seconds']:g} s ({reading['source']})"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="The computer-wide processor load (SMART-RULE-0037).")
    commands = parser.add_subparsers(dest="command", required=True)
    read = commands.add_parser("read", help="print the current reading, starting the sampler when needed")
    read.add_argument("--dir", help="the reading folder (default: the per-user temp folder)")
    read.add_argument("--no-start", action="store_true", help="do not start the sampler")
    sample = commands.add_parser("sample", help="take one fresh sample")
    sample.add_argument("--seconds", type=float, default=SAMPLE_SECONDS)
    run = commands.add_parser("serve", help="the sampler itself (started by the readers)")
    run.add_argument("--dir", help="the reading folder (default: the per-user temp folder)")
    run.add_argument("--tick", type=float, default=SAMPLER_TICK_SECONDS, help=argparse.SUPPRESS)
    run.add_argument("--idle", type=float, default=SAMPLER_IDLE_SECONDS, help=argparse.SUPPRESS)
    run.add_argument("--window", type=float, default=WINDOW_SECONDS, help=argparse.SUPPRESS)
    args = parser.parse_args(argv)
    if args.command == "serve":
        return serve(Path(args.dir) if args.dir else default_dir(), tick=args.tick, idle=args.idle, window=args.window)
    try:
        if args.command == "read":
            reading = current_load(Path(args.dir) if args.dir else None, start=not args.no_start)
        else:
            reading = {"busy": sample_load(args.seconds), "window_seconds": args.seconds, "source": "fresh"}
    except Unsampled as exc:
        print(f"error: processor load could not be measured ({exc})", file=sys.stderr)
        return 1
    print(reading_line(reading))
    return 0


if __name__ == "__main__":
    sys.exit(main())
