"""A running Vault tray offers a newer credential skill and installs it only when the owner confirms
(design credential-admin-stage-4.md, Stage 4: section 2 steps 1, 2, 9 and decision 3a; packet 4C).

Everything that holds or opens a key runs from the installed copy (install/layout.py: the root), and
every process starts through the root's start.py. This module never runs code from the checkout,
never restarts on the files beside it and never starts a tray by a path relative to itself or to the
current folder:

  - LOADED is the skill version (metadata.version in SKILL.md) this process loaded at start.
  - UpdateWatcher fetches the bare mirror from the pinned origin every FETCH_SECONDS (and at once
    after check_now(), the tray's Check for updates), and looks for an offer every CHECK_SECONDS
    (install/source.offer: a newer version, recorded and fingerprint-correct in the mirror's
    origin/main). A new offer is said once, as a tray balloon; nothing installs and nothing restarts.
  - install(root, offer) runs `start.py install --commit <sha>` from the root with the current
    version's own Python; go_back(root) runs `start.py rollback` with the previous version's own Python
    on the previous version's own start.py (go_back_command), since the current copy may be the reason
    for going back: start.py verifies, takes install.lock and asks for the typed version
    (install_confirm.ask) before anything changes.
  - hand_over(root, args) is the old tray's restart after a switch: it starts `start.py tray` from the
    root and stays until the new agent's state file appears; when none appears within RETURN_SECONDS (two minutes)
    (or the new tray ends first) it ends the new tray, switches current.json back to previous
    (install/switch.rollback, under install.lock: start.py and the autostart included), starts the
    previous tray and says why.
  - hint(message, store_mode) adds to a refusal that a newer version is offered, and what to do.
  - fence_if_idle(agent) fences an idle agent before a restart (unchanged from 1.0.0).

Nothing here reads, passes or logs a credential: the children get no secret, the state file is looked
at by its file times only (never read), and every child goes through child_process.py."""
from __future__ import annotations

import os
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable, Sequence

import child_process
import skill_version

FETCH_SECONDS = 900.0
RETURN_SECONDS = 120.0  # 2.3.0: 30 s went back from copies that were only slow to start (TASK-alec-2026-0509)
REMIND_SECONDS = 86400.0  # Later in the update window asks again a day later
INSTALL_SECONDS = 1800
LOCK_SECONDS = 60.0
INSTALL_LOCK = "install.lock"


def _read() -> str | None:
    try:
        return skill_version.version()
    except (Exception, SystemExit):  # noqa: BLE001 - version() exits on a SKILL.md with no version
        return None


LOADED = _read()
OFFERED: str | None = None  # the version the watcher offers now, for hint; None when nothing is offered


class NotStarted(RuntimeError):
    """This process was not started through the installed copy's start.py; the message names the repair."""


def installed_root(environ: Any = None) -> Path | None:
    """The installed root of this login when an installed copy exists there, else None."""
    from install import layout

    try:
        root = layout.root(os.environ if environ is None else environ)
    except layout.LayoutError:
        return None
    return root if layout.installed(root) else None


def git_env() -> dict[str, str]:
    """The environment handed to the mirror's git: start.py has admitted the proved git, whose own
    environment child_process gives every git child; without an admitted git nothing is fetched."""
    git = child_process.admitted().get("git")
    if not git:
        from install import recovery

        raise NotStarted(f"git is not admitted. {recovery.repair('tools-not-admitted')}")
    return {"PATH": os.path.dirname(git)}


def fetch_mirror(root: Path) -> str | None:
    """Fetch the mirror from the pinned origin (URL and refspec from config\\layout.json); the commit
    at origin/main. Refused by install/mirror names why; the last fetched origin/main then stands."""
    from install import layout, mirror

    paths = layout.paths(root)
    return mirror.fetch(root, paths.origin_url, paths.refspec, git_env())


def read_offer(root: Path) -> Any:
    """install/source.offer at the mirror's origin/main: an Offer, or None."""
    from install import source

    return source.offer(root, git_env())


def previous_version(root: Path | None) -> str | None:
    """The version of current.json's previous copy (for Go back to X), or None."""
    if root is None:
        return None
    from install import switch

    name = switch.previous_name(root)
    return name.split("-", 1)[0] if isinstance(name, str) and name else None


def entry_command(root: Path, entry: str, args: Sequence[str] = (), *, windowless: bool = False) -> list[str]:
    """<root>\\python\\<v>\\python(w).exe -I -B <root>\\start.py <entry> <args>, the Python the current
    version names; never sys.executable, never a file beside this one. On a Mac <v>/bin/python3.13 -I -S -B
    (install/layout.py interpreter and python_flags, stage 3 card C1)."""
    from install import layout, switch

    name = switch.current_name(root, required=True)
    python = layout.interpreter(switch.python_of(root, name), windowless=windowless)
    return [str(python), *layout.python_flags(), str(root / switch.START), entry, *args]


def _run(root: Path, entry: str, command: list[str]) -> tuple[bool, str]:
    try:
        done = child_process.run(command, capture_output=True, text=True, stdin=child_process.DEVNULL,
                                 timeout=INSTALL_SECONDS, cwd=str(root))
    except Exception as error:  # noqa: BLE001 - not started or timed out: nothing was switched by us
        return False, f"start.py {entry} could not run: {type(error).__name__}"
    if done.returncode == 0:
        return True, ""
    last = (done.stderr or done.stdout or "").strip().splitlines()[-1:] or [f"exit code {done.returncode}"]
    return False, last[0][:300]


def _run_entry(root: Path, entry: str, args: Sequence[str]) -> tuple[bool, str]:
    return _run(root, entry, entry_command(root, entry, args))


def install(root: Path, offer: Any, ask_now: bool = False) -> tuple[bool, str]:
    """start.py install --commit <the offered commit>: it verifies, asks (the typed version; with ask_now its
    own Install now / Later window, review 3 H1), installs and switches; (True, "") once the switch is made,
    else (False, why) and nothing changed; why is install_confirm.LATER when the owner chose Later."""
    return _run_entry(root, "install", ["--commit", str(offer.commit), *(["--ask-now"] if ask_now else [])])


def reminder_path() -> Path:
    """Where Later is remembered: beside the tray's log, in this login's runtime folder."""
    from vault_agent_runtime import tray_log_path

    return tray_log_path().parent / "update-reminder.json"


def go_back_command(root: Path) -> list[str]:
    """<previous's Python>\\python.exe -I -B <root>\\versions\\<previous>\\skill\\scripts\\install\\start.py
    rollback: start.py rollback runs on the previous copy's own Python and its own start.py, never the
    current copy's, which may be the reason for going back (review round 1 finding 2)."""
    from install import layout, recovery, switch

    previous = switch.previous_name(root)
    if not isinstance(previous, str) or not previous or not switch.VERSION_NAME.match(previous):
        raise switch.SwitchError(f"current.json names no previous version. {recovery.repair('no-previous')}")
    python = layout.interpreter(switch.python_of(root, previous))
    return [str(python), *layout.python_flags(), str(root / "versions" / previous / switch.VERSION_START), "rollback"]


def state_row(root: Path) -> str:
    """The recovery table's row for the root as it is now, for a hand-over that could not go back (review
    round 3, T3): install/rollback.py root_row, from what start.verify refuses the current copy with (review
    round 5, X4: an outside line or an unproven layout wins, as it does for start.py), else the go-back command
    when previous is there, verifies and can be run, else that nothing is there to go back to and first.py repairs
    the root."""
    from install import rollback, start

    try:
        problems = start.verify(root)
    except Exception as exc:  # noqa: BLE001 - a copy that cannot be verified does not verify
        problems = [f"{root}: the copy cannot be verified ({type(exc).__name__}: {exc})"]
    return rollback.root_row(root, start, problems)


def not_starting_row(root: Path) -> str:
    """The row for a copy that is current and wrote no state file after the hand-over went back to it (review
    round 4, V3): when it verifies, no rebuild and no go-back repairs it, so the final row verifies-not-starting
    (tray.log, a corrected version, start.py install); when it does not, the row for the state (state_row)."""
    from install import recovery, start
    from vault_agent_runtime import tray_log_path

    try:
        verifies = not start.verify(root)
    except Exception:  # noqa: BLE001 - a copy that cannot be verified does not verify
        verifies = False
    if verifies:
        return recovery.repair("verifies-not-starting", root=root, log=tray_log_path())
    return state_row(root)


def go_back(root: Path) -> tuple[bool, str]:
    """start.py rollback (go_back_command): it asks for the typed version, verifies the previous copy and
    switches back; (True, "") once the switch is made, else (False, why) and nothing changed."""
    from install import switch

    try:
        command = go_back_command(root)
    except switch.SwitchError as error:
        return False, str(error)[:300]
    return _run(root, "rollback", command)


def launch_tray(root: Path, args: Sequence[str]) -> Any:
    """Start `start.py tray` from the root, detached, in the root's folder; the process object."""
    return child_process.popen_detached(entry_command(root, "tray", args, windowless=True), cwd=str(root))


def launch_page(root: Path) -> Any:
    """Start `start.py page` from the root, detached and windowless, in the root's folder; the page opens itself
    in the browser with a new one-time address. The process object."""
    return child_process.popen_detached(entry_command(root, "page", windowless=True), cwd=str(root))


def state_stamp() -> tuple[int, int] | None:
    """The agent state file's (modification time, size), or None when there is none. Its content (the
    agent's token and key) is never read here."""
    from vault_agent_runtime import state_path

    try:
        info = os.stat(state_path())
    except OSError:
        return None
    return info.st_mtime_ns, info.st_size


def _plain(text: str) -> str:
    """text with the user part of any URL (https://user:password@host) taken out before it is logged."""
    return re.sub(r"([A-Za-z][A-Za-z0-9+.-]*://)[^/@\s]+@", r"\1", text)


def _end(process: Any) -> None:
    try:
        process.terminate()
        process.wait(timeout=5)
    except Exception:  # noqa: BLE001 - not ended politely: killed
        try:
            process.kill()
        except Exception:  # noqa: BLE001 - already gone
            pass


def _rollback_locked(root: Path) -> str:
    """Under install.lock: a journal the new tray never recovered (the switch's clean-up failed after
    current.json was written, review round 2 finding 10) is completed first, or the go-back would refuse
    it; a journal that recover reverts has undone the switch already, so the copy then current is the
    answer and nothing is switched twice."""
    from install import switch
    from secret_store.repo import repo_lock

    with repo_lock(root / INSTALL_LOCK, timeout=LOCK_SECONDS):
        if switch.recover(root, lock_held=True) == "reverted":
            return switch.current_name(root, required=True)
        return switch.rollback(root)


def hand_over(root: Path, args: Sequence[str], *, log: Callable[[str], None], notify: Callable[[str], None],
              launch: Callable[[Path, Sequence[str]], Any] = launch_tray,
              stamp: Callable[[], Any] = state_stamp,
              rollback: Callable[[Path], str] = _rollback_locked,
              clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep,
              seconds: float = RETURN_SECONDS) -> bool:
    """The old tray's restart on the copy current.json now names; its agent is already fenced and shut
    down. True when the new agent's state file appeared (the old tray may end). False when the new tray
    was ended and the previous copy is current and started again (or could not be: the message names the
    recovery table's row for the state seen, review round 3 T3; the relaunch is watched the same way, and
    a previous that does not start either gets its row, T4). Raises only when the new tray cannot be
    started at all."""
    from install import prune, recovery

    def watch(process: Any, before: Any) -> str | None:
        """None once the agent's state file changed; else why not (the process ended, or the time passed)."""
        deadline = clock() + seconds
        while clock() < deadline:
            now = stamp()
            if now is not None and now != before:
                return None
            code = process.poll()
            if code is not None:
                return f"the new tray ended with exit code {code}"
            sleep(0.2)
        return f"no Vault Agent state file appeared within {seconds:.0f} seconds"
    before = stamp()
    process = launch(root, args)
    why = watch(process, before)
    if why is None:
        log("the new tray's agent wrote its state file; this tray ends")
        return True
    _end(process)
    try:
        name = rollback(root)
    except Exception as error:  # noqa: BLE001 - the switch module names the step that failed
        row = _row(root)
        log(f"the new copy did not start ({why}) and going back failed: {error}. {row}")
        notify(f"The new credential skill did not start ({why}), and going back failed: {error}. {row}")
        return False
    log(f"the new copy did not start ({why}); went back to {name}")
    ran = prune.tray_version(root)
    note = "" if ran in (None, name) else (f" {name} is not the version this tray ran ({ran}). "
                                           f"{recovery.repair('previous-never-ran')}")
    notify(f"The new credential skill did not start ({why}), so the Vault went back to {name.split('-', 1)[0]}.{note} "
           "See tray.log.")
    before = stamp()
    process = launch(root, args)
    why = watch(process, before)
    if why is not None:  # round 4, V3: the copy now current verifies, so the row is the final one, never a go-back
        row = _row(root, not_starting_row)
        log(f"the previous copy {name} did not start either ({why}). {row}")
        notify(f"The previous credential skill {name.split('-', 1)[0]} did not start either ({why}). {row}")
    return False


def _row(root: Path, choose: Callable[[Path], str] = state_row) -> str:
    try:
        return choose(root)
    except Exception as error:  # noqa: BLE001 - the row is the last word; a failure to find it is said
        return f"(the recovery table's row could not be read: {type(error).__name__})"


def hint(message: str, store_mode: bool) -> str:
    """message, with a note when a newer version is offered and not yet installed."""
    newer = OFFERED
    if newer is None or newer == LOADED:
        return message
    then = "choose Install update… in the Vault tray, then try again"
    if not store_mode:
        then += " (the restart asks for the unlock again)"
    return f"{message} (this Vault Agent runs credential skill {LOADED}; {newer} is ready to install: {then})"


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
    """Fetches and offers; never installs, never restarts. The offer is the Offer of install/source
    (version, commit, author, date, changed files) or None."""

    CHECK_SECONDS = 60.0

    def __init__(self, *, root: Path, notify: Callable[[str], None], log: Callable[[str], None],
                 stop: threading.Event, fetch: Callable[[], Any] | None = None,
                 find: Callable[[], Any] | None = None, clock: Callable[[], float] = time.monotonic,
                 ask: Callable[[Any], bool | None] | None = None, wall: Callable[[], float] = time.time,
                 reminder: Path | None = None) -> None:
        self.root = root
        self._ask, self._wall, self._reminder_file = ask, wall, reminder
        self._asked: str | None = None  # the commit last asked about in this tray's run
        self._last_ask = float("-inf")  # wall time of that question
        self._notify, self._log, self._stop, self._clock = notify, log, stop, clock
        self._fetch = fetch or (lambda: fetch_mirror(root))
        self._find = find or (lambda: read_offer(root))
        self._wake = threading.Event()
        self._next_fetch = clock()  # the first look fetches
        self._failed: str | None = None  # the last fetch failure logged, said again only when it changes
        self.offer: Any = None

    def check_now(self) -> None:
        """Check for updates: fetch and look at the next moment, not at the next period."""
        self._next_fetch = self._clock()
        self._wake.set()

    def tick(self) -> None:
        global OFFERED
        if self._stop.is_set():
            return
        if self._clock() >= self._next_fetch:
            self._next_fetch = self._clock() + FETCH_SECONDS
            try:
                self._fetch()
                self._failed = None
            except Exception as error:  # noqa: BLE001 - the last fetched origin/main stands
                text = f"update fetch failed: {type(error).__name__}: {_plain(str(error))}"
                if text != self._failed:
                    self._failed = text
                    self._log(text)
        found = self._find()
        if self._stop.is_set():
            return
        before = self.offer
        if found is None:
            if before is not None:
                self._log(f"the offer of credential skill {before.version} is withdrawn")
            self.offer, OFFERED = None, None
            return
        self.offer, OFFERED = found, found.version
        if self._ask is not None:  # 2.3.0: a window with Yes (install now) and Later (ask again in a day)
            if self._due(found) and self._ask(found) is not False:  # False: not asked now (review 3, M2)
                self._asked, self._last_ask = found.commit, self._wall()
            return
        if before is None or before.commit != found.commit:
            self._notify(f"Credential skill {found.version} is ready to install (this Vault Agent runs {LOADED}). "
                         "Choose Install update… in the Vault tray menu.")

    def _remembered(self) -> dict:
        import json

        try:
            data = json.loads((self._reminder_file or reminder_path()).read_text("utf-8"))
        except (OSError, ValueError):
            return {}
        return data if isinstance(data, dict) else {}

    def _due(self, offer: Any) -> bool:
        """Ask about a commit once per run of this tray; after Later, again once a day has passed."""
        later = self._remembered()
        if later.get("commit") == offer.commit:
            try:
                after = float(later.get("remind_after", 0))
            except (TypeError, ValueError):
                after = 0.0
            if after != after or after > self._wall() + REMIND_SECONDS:  # NaN or past a day (review 3, L2):
                # a day after this run's last question, never longer; at once when this run has not asked yet
                after = self._last_ask + REMIND_SECONDS if self._last_ask != float("-inf") else 0.0
            return self._wall() >= after and self._last_ask < after
        return self._asked != offer.commit

    def later(self, offer: Any) -> None:
        """Later: ask about this commit again after REMIND_SECONDS; a newer commit is asked about at once."""
        import json

        path = self._reminder_file or reminder_path()
        try:
            path.parent.mkdir(parents=True, exist_ok=True)
            temporary = path.with_suffix(".tmp")
            temporary.write_text(json.dumps({"commit": offer.commit, "version": offer.version,
                                             "remind_after": self._wall() + REMIND_SECONDS}), "utf-8")
            os.replace(temporary, path)
        except OSError as error:  # remembered for this run only (review 3, M3)
            self._log(f"the update reminder could not be written: {type(error).__name__}")
        self._asked, self._last_ask = offer.commit, self._wall()

    def run(self) -> None:
        while True:
            deadline = self._clock() + self.CHECK_SECONDS
            while not self._stop.is_set() and not self._wake.is_set() and self._clock() < deadline:
                self._stop.wait(0.5)
            self._wake.clear()
            if self._stop.is_set():
                return
            try:
                self.tick()
            except (Exception, SystemExit) as error:  # noqa: BLE001 - a look that fails is logged, never fatal
                self._log(f"update check failed: {type(error).__name__}: {_plain(str(error))}")

    def start(self) -> Any:
        thread = threading.Thread(target=self.run, name="vault-agent-update", daemon=True)
        thread.start()
        return thread
