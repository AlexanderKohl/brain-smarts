"""A running Vault Agent picks up a newer credential skill without anyone restarting it.

The agent runs for days, so the rules it loaded at start can fall behind the skill on disk: a
store commit that a newer version allows (a new request file, a new record) is then refused by
the running agent while a fresh process accepts it. This module notices that and acts:

  - LOADED is the skill version (metadata.version in SKILL.md) this process loaded at start.
  - stale() is the version on disk when it differs from LOADED, else None.
  - ready(version): the skill on disk is that version and complete – VERSION-LEDGER.json records
    it with the fingerprint of the files as they are now – so a checkout still being written, or a
    change not yet recorded, is never started.
  - hint(message, store_mode) adds to a refusal that the agent is behind, and what happens next.
  - UpdateWatcher looks every CHECK_SECONDS. Once the same newer version has been seen on two looks
    in a row and is ready, it checks that the new code starts (a child process runs the tray's
    --self-check, which reads no credential), then:
      - store mode (no passphrase held): when the agent is idle (no request in flight, no refresh
        between its begin and its end), it fences the agent at once and the tray restarts on the
        new code; while busy it waits for a later look;
      - vault mode: it only says so, because a restart would drop the unlock the owner typed.
    New code that does not start leaves the running agent as it is, says why, and is tried again
    only when its files change.

Nothing here reads, passes or logs a credential: the children get no secret, and every child goes
through child_process.py."""
from __future__ import annotations

import os
import sys
import threading
from pathlib import Path
from typing import Any, Callable

import child_process
import skill_version

TRAY = Path(__file__).resolve().parent / "vault_tray.py"
SELF_CHECK_SECONDS = 120


def _read() -> str | None:
    try:
        return skill_version.version()
    except (Exception, SystemExit):  # noqa: BLE001 - version() exits on a SKILL.md with no version
        return None


LOADED = _read()
# What a refusal may promise (hint): set by a watcher that restarts by itself, and the newer
# version whose self-check failed, if any.
AUTO = False
FAILED: str | None = None


def stale(loaded: str | None = None) -> str | None:
    """The version on disk when it is not the loaded one; None when equal or either is unknown."""
    loaded = LOADED if loaded is None else loaded
    disk = _read()
    return disk if disk and loaded and disk != loaded else None


def fingerprint() -> str | None:
    try:
        return skill_version.fingerprint()
    except (Exception, SystemExit):  # noqa: BLE001 - a file vanishing mid-checkout
        return None


def ready(version: str) -> str | None:
    """The files' fingerprint when the skill on disk is `version`, complete and recorded; else None."""
    try:
        ledger = skill_version.recorded()
    except (Exception, SystemExit):  # noqa: BLE001 - a ledger being written
        return None
    now = fingerprint()
    if not isinstance(ledger, dict) or ledger.get("version") != version or not now or ledger.get("fingerprint") != now:
        return None
    return now


def hint(message: str, store_mode: bool) -> str:
    """message, with a note when this agent runs an older skill than the one on disk."""
    newer = stale()
    if newer is None:
        return message
    if FAILED == newer:
        then = "that version does not start (see tray.log), so the agent stays on this one"
    elif AUTO and store_mode and ready(newer):
        then = "it restarts itself on the new version within a few minutes; try again then"
    elif AUTO and store_mode:
        then = ("its files do not match VERSION-LEDGER.json yet (a checkout in progress, or a change not "
                "recorded), so it waits; it restarts itself once they do")
    elif store_mode:
        then = "restart the Vault Agent (the tray, or vault_agent.py serve)"
    else:
        then = "quit the Vault tray, start it again and unlock it"
    return f"{message} (this Vault Agent runs credential skill {LOADED}, the skill on disk is {newer}: {then})"


def _python(windowless: bool) -> str:
    """python.exe for a child whose output is read, pythonw.exe for the tray; sys.executable otherwise."""
    folder = Path(sys.executable).parent
    name = ("pythonw.exe" if windowless else "python.exe") if os.name == "nt" else Path(sys.executable).name
    return str(folder / name) if (folder / name).is_file() else sys.executable


def self_check(args: list[str] | None = None) -> tuple[bool, str]:
    """Whether the tray on disk starts: its --self-check in a child process, no credential involved."""
    try:
        done = child_process.run([_python(False), str(TRAY), "--self-check", *(args or [])], capture_output=True,
                                 text=True, timeout=SELF_CHECK_SECONDS, cwd=os.getcwd())
    except Exception as error:  # noqa: BLE001 - not started or timed out: the agent stays
        return False, f"the self-check could not run: {type(error).__name__}"
    if done.returncode == 0:
        return True, ""
    last = (done.stderr or done.stdout or "").strip().splitlines()[-1:] or [f"exit code {done.returncode}"]
    return False, last[0][:300]


def relaunch(args: list[str]) -> Any:
    """Start the tray on the code on disk, detached, in this process's folder, with the same arguments."""
    return child_process.popen_detached([_python(True), str(TRAY), *args], cwd=os.getcwd())


def fence_if_idle(agent: Any) -> bool:
    """Fence the agent (no request admitted from now on) only when it is idle: nothing in flight and
    no refresh between begin_refresh and its end. Under the agent's barrier, which admission takes
    too, so no request can slip in between the look and the fence; a refresh's state changes only
    inside an admitted request. True when fenced; False leaves the agent serving."""
    store = getattr(agent, "_store", None)
    # The store's own lock, not waited for: the recovery-package timer pulls and rebuilds under it
    # outside any request, so a held lock counts as busy. Taken before the barrier, never while it is
    # held; a timer tick that begins after the fence is cut short by the shutdown that follows, which
    # the store survives as it survives any stopped process.
    store_lock = getattr(store, "_lock", None)
    if store_lock is not None and not store_lock.acquire(blocking=False):
        return False
    try:
        with agent._barrier:
            if agent._in_flight or agent._fenced() or (store is not None and getattr(store, "_pending", None)):
                return False
            agent._shutdown_requested.set()
            return True
    finally:
        if store_lock is not None:
            store_lock.release()


class UpdateWatcher:
    CHECK_SECONDS = 60.0

    def __init__(self, *, restarts: Callable[[], bool], restart: Callable[[str], bool],
                 notify: Callable[[str], None], log: Callable[[str], None], stop: threading.Event,
                 check: Callable[[], tuple[bool, str]] = self_check,
                 newer: Callable[[], str | None] = stale,
                 complete: Callable[[str], str | None] = ready) -> None:
        self._restarts, self._restart, self._notify, self._log = restarts, restart, notify, log
        self._stop, self._check, self._newer, self._complete = stop, check, newer, complete
        self._seen: str | None = None  # the newer version seen on the last look
        self._said: str | None = None  # vault mode: the version already announced
        self._waiting: str | None = None  # the version already logged as not matching its ledger
        self._failed: tuple[str, str] | None = None  # (version, fingerprint) whose self-check failed

    def tick(self) -> None:
        global FAILED
        newer = self._newer()
        if newer is None or newer != self._seen:
            self._seen = newer  # first sight of a version: acted on only if the next look agrees
            return
        if self._stop.is_set():
            return
        files = self._complete(newer)
        if files is None:  # still being written, or changed without its ledger: looked at again later
            if self._waiting != newer:
                self._waiting = newer
                self._log(f"credential skill {newer} is on disk, but its files do not match VERSION-LEDGER.json; "
                          "waiting for them to")
            return
        if not self._restarts():
            if self._said != newer:
                self._said = newer
                self._notify(f"Credential skill {newer} is on disk; this Vault Agent runs {LOADED}. "
                             "Quit the tray, start it again and unlock it to use the new version.")
            return
        if self._failed == (newer, files):
            return  # tried and failed on these very files; a change to them is tried again
        ok, why = self._check()
        if self._stop.is_set():
            return  # the tray was told to stop while the self-check ran: nothing more is said or done
        if not ok:
            self._failed, FAILED = (newer, files), newer
            self._notify(f"Credential skill {newer} is on disk but does not start, so the Vault Agent "
                         f"stays on {LOADED}: {why}")
            return
        FAILED = None
        if self._restart(newer):
            self._log(f"restarted on credential skill {newer} (was {LOADED})")

    def run(self) -> None:
        while not self._stop.wait(self.CHECK_SECONDS):
            try:
                self.tick()
            except (Exception, SystemExit) as error:  # noqa: BLE001 - a look that fails is logged, never fatal
                self._log(f"update check failed: {type(error).__name__}")

    def start(self) -> Any:
        global AUTO
        AUTO = bool(self._restarts())
        thread = threading.Thread(target=self.run, name="vault-agent-update", daemon=True)
        thread.start()
        return thread
