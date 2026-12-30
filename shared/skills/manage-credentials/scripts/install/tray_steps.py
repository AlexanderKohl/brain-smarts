"""The tray steps of the move's finish and of the repair install (design credential-admin-stage-4.md 5, step 4;
moved out of install/migrate.py in review round 5, X12, which keeps that file under 800 lines; the names stay
reachable through migrate as before: migrate.stop_tray, migrate.start_tray, migrate.restart_tray, migrate.tray_row,
migrate.launch_tray, migrate.cli_status, migrate.singleton_holder, migrate.agent_running).

  stop_tray      the owner quits the running tray from its icon; returns once its agent no longer answers and its
                 singleton lock is free (review round 3, L6), else the rows old-tray-answering or old-agent-holds-lock
  start_tray     start.py tray started from the root (launch_tray: this environment without PORTABLE_VAULT_PATH, which
                 the installed copy refuses; round 3 U4, round 4 W2), its agent's state file awaited, vaultctl status
                 asked through start.py cli (cli_status); a refusal names tray_row's row: tray-not-answering while the
                 move is pending, verifies-not-starting after a repair of a finished root (round 4, V3 and V10)
  restart_tray   stop_tray, then start_tray (finish runs the resync between the two)
  repair_switch  the end of the repair install (moved here from first.py in stage 3, its 800-line limit)

On a Mac (stage 3, card C10): stop_tray asks nothing. It boots the LaunchAgent's job out (autostart_mac.bootout,
which also ends a job a 2.3.x plist loaded), then sends one SIGTERM (KILL) to the pid the answering agent reports in
its status reply, only once `ps` shows that pid's command line holds start.py or vault_agent (N11; a reused pid is not
signalled and STOP01 is said), then waits as on Windows; the rows are their POSIX text. first.py's umask 077
(private_umask) is restored (restore_umask) just before the tray is launched, so the tray and what it writes later
keep the person's own umask (C2, L12).

Every refusal is migrate.Refused, imported when raised (this module is imported by migrate), and takes its text from
the recovery table (install/recovery.py). No secret is shown or written here.
"""
from __future__ import annotations

import os
import time
from pathlib import Path
from typing import Any, Callable

QUIT_SECONDS = 300.0
RESTART_SECONDS = 120.0
VAULT_PATH_VARIABLE = "PORTABLE_VAULT_PATH"  # as migrate and portable_vault name it
PS = "/bin/ps"
AGENT_COMMANDS = ("start.py", "vault_agent")  # what the command line of the pid signalled must hold (N11)
KILL: Callable[[int, int], None] = os.kill  # the seam a test replaces
PRIVATE_UMASK = 0o077
_former_umasks: list[int] = []  # the umask first.py found (private_umask), until restore_umask


def private_umask() -> None:
    """Off Windows (C2, L12): the umask 077 for everything first.py writes, the former one kept for restore_umask."""
    if os.name != "nt":
        _former_umasks.append(os.umask(PRIVATE_UMASK))


def restore_umask() -> None:
    """The umask private_umask found, restored (before the tray is launched, and when first.py ends); once."""
    while _former_umasks:
        os.umask(_former_umasks.pop())


def _refused(problems: list[str]) -> Exception:
    from install import migrate

    return migrate.Refused(problems)


def _repair(key: str, **values: Any) -> str:
    """A row of the recovery table (install/recovery.py with start.RECOVERY)."""
    from install import recovery

    return recovery.repair(key, **values)


def _environment() -> dict[str, str]:
    """A copy of this process's environment without PORTABLE_VAULT_PATH, for the tray and the status check started
    from the root: the installed copy refuses the variable (review round 3, U4; round 4, W2). Nothing is written."""
    return {key: value for key, value in os.environ.items() if key.upper() != VAULT_PATH_VARIABLE}


def agent_running() -> bool:
    try:
        from vault_broker_client import broker_status

        broker_status()
    except Exception:  # noqa: BLE001 - no answer: no agent
        return False
    return True


def cli_status(root: Path) -> tuple[int, str]:
    """start.py cli vaultctl.py status from the root, by the current version's Python."""
    import agent_update
    import child_process

    done_ = child_process.run(agent_update.entry_command(root, "cli", ["vaultctl.py", "status"]), capture_output=True,
                              text=True, stdin=child_process.DEVNULL, timeout=120, cwd=str(root), env=_environment())
    lines = (done_.stdout or done_.stderr or "").strip().splitlines()
    return done_.returncode, (lines[-1] if lines else f"exit code {done_.returncode}")


def remove_partial(root: Path, name: str) -> None:
    """The partial folder of the offered version, if a former run left one: nothing installed stays."""
    import shutil

    partial = root / "versions" / f"{name}.partial"
    if partial.exists():
        shutil.rmtree(partial, ignore_errors=True)


def launch_tray(root: Path, args: list) -> Any:
    """start.py tray started from the root, detached, as agent_update.launch_tray does, in _environment()."""
    import agent_update
    import child_process

    restore_umask()  # the tray keeps the person's own umask, not first.py's 077 (C2, L12)
    return child_process.popen_detached(agent_update.entry_command(root, "tray", args, windowless=True), cwd=str(root),
                                        env=_environment())


def tray_row(root: Path, why: str) -> str:
    """The row for a tray started from the root that did not answer (start_tray): tray-not-answering while the move
    is pending (first.py again finishes it); verifies-not-starting after a repair of a finished root (round 4, V3)."""
    from vault_agent_runtime import tray_log_path

    from install import migrate

    if migrate.pending(root):
        return _repair("tray-not-answering", why=why, log=tray_log_path())
    return _repair("verifies-not-starting", root=root, log=tray_log_path())


def singleton_holder() -> str | None:
    """Review round 3, L6: None when the agent's singleton lock is free, else its holder (the pid where the file
    can be read; on Windows the held byte cannot). Tried once, never written."""
    from secret_store import fileio
    from vault_agent_runtime import singleton_lock_path

    path = singleton_lock_path()
    try:
        handle = open(path, "rb")
    except FileNotFoundError:
        return None
    except OSError:
        return f"the process that holds {path}"
    with handle:
        if fileio._try_lock(handle):  # the lock the agent takes (msvcrt byte 0, or flock), released at once
            fileio._unlock(handle)
            return None
        pid = (handle.read(16) if os.name != "nt" else b"").decode("ascii", "replace").strip()
    named = f"process {pid}" if pid.isdigit() else "the pythonw.exe process running vault_tray.py or vault_agent.py"
    return f"{named}, which holds {path}"


def stop_tray(root: Path, *, say: Callable[[str], None], ask: Callable[[str], str],
              running: Callable[[], bool] = agent_running, held: Callable[[], str | None] = singleton_holder,
              clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep) -> None:
    """Design 5 step 4, first half: the owner quits the running tray from its icon, and this returns once its
    agent no longer answers and its singleton lock is free (review round 3, L6). On a Mac nothing is asked: the
    LaunchAgent's job is booted out and the answering agent gets one checked SIGTERM (end_on_mac, C10, N11)."""
    if not running() and held() is None:
        return
    if os.name == "nt":
        say("Quit the Vault tray now: right-click its icon and choose Quit (it quits once the agent is idle).")
        ask("Press Enter once the tray icon is gone: ")
    else:
        end_on_mac(say)
    deadline = clock() + QUIT_SECONDS
    while True:
        answering, holder = running(), held()
        if not answering and holder is None:
            return
        if clock() >= deadline:
            if answering:
                raise _refused([f"the old Vault Agent still answers. {_repair('old-tray-answering')}"])
            raise _refused([f"the old Vault Agent no longer answers but still runs: {holder}. "
                           f"{_repair('old-agent-holds-lock', holder=holder)}"])
        sleep(1.0)


def end_on_mac(say: Callable[[str], None]) -> None:
    """launchctl bootout of the login item's job, then, while the agent answers, SIGTERM once to the pid its status
    reply names, after `ps` shows a command line holding start.py or vault_agent (N11); else STOP01 is said and nothing
    is signalled. Never raises: the wait that follows decides."""
    import signal

    from install import autostart_mac, layout

    autostart_mac.bootout()
    try:
        from vault_broker_client import broker_status

        pid = broker_status().get("pid")
    except Exception:  # noqa: BLE001 - no answer now (the bootout ended it), or no pid: the wait decides
        return
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return
    try:
        done = layout.spawn([PS, "-o", "command=", "-p", str(pid)], tools=False, capture_output=True, text=True,
                            timeout=30)
        command = (done.stdout or "").strip() if done.returncode == 0 else ""
    except Exception:  # noqa: BLE001 - ps failed: the pid is not known to be the agent's
        command = ""
    if not any(word in command for word in AGENT_COMMANDS):
        say(f"pid {pid} is not the Vault Agent ({command or 'no command line'}); not signalled")  # STOP01
        return
    try:
        KILL(pid, signal.SIGTERM)
    except OSError:  # gone meanwhile: the wait decides
        pass


def start_tray(root: Path, *, say: Callable[[str], None], launch: Callable[[Path, list], Any] | None = None,
               stamp: Callable[[], Any] | None = None, status: Callable[[Path], tuple[int, str]] = cli_status,
               clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep,
               seconds: float = RESTART_SECONDS) -> str:
    """Design 5 step 4, second half: start.py tray starts from the root (launch_tray: this environment without
    PORTABLE_VAULT_PATH), its agent writes its state file, and vaultctl status answers through start.py cli.
    The status line; a refusal names tray_row's row."""
    import agent_update

    launch = launch or launch_tray
    stamp = stamp or agent_update.state_stamp
    before = stamp()
    launch(root, [])
    say("Starting the Vault tray from the installed copy (unlock it if it asks) ...")
    deadline = clock() + seconds
    while True:
        now = stamp()
        if now is not None and now != before:
            break
        if clock() >= deadline:
            raise _refused([f"the Vault Agent of the installed copy wrote no state file within {seconds:.0f} s. "
                           f"{tray_row(root, 'no state file')}"])
        sleep(0.5)
    code, line = status(root)
    if code != 0:
        raise _refused([f"start.py cli vaultctl.py status failed: {line}. {tray_row(root, 'the status check failed')}"])
    return line


def restart_tray(root: Path, *, say: Callable[[str], None], ask: Callable[[str], str],
                 running: Callable[[], bool] = agent_running, launch: Callable[[Path, list], Any] | None = None,
                 stamp: Callable[[], Any] | None = None, status: Callable[[Path], tuple[int, str]] = cli_status,
                 clock: Callable[[], float] = time.monotonic, sleep: Callable[[float], None] = time.sleep,
                 seconds: float = RESTART_SECONDS) -> str:
    """stop_tray, then start_tray (finish runs the resync between the two), each reached through migrate, so a
    test's stand-in for migrate.stop_tray or migrate.start_tray stands in here too. The status line."""
    from install import migrate

    migrate.stop_tray(root, say=say, ask=ask, running=running, clock=clock, sleep=sleep)
    return migrate.start_tray(root, say=say, launch=launch, stamp=stamp, status=status, clock=clock, sleep=sleep,
                              seconds=seconds)


def repair_switch(root: Path, name: str, *, check: Callable[[], list[str]], ask: Callable[[str], str],
                  say: Callable[[str], None]) -> int:
    """The end of the repair install: the tray of the failing copy quits (its folder cannot move while it
    runs), switch.repair moves the failing copy aside and makes the new one current (reverted whole unless
    start.verify passes on the result, before its journal goes: round 4, V2), a migration still pending is
    finished under the resync rule, else the tray is started and checked. When the autostart failed and the
    marker is pending (V9), the Repaired line names the command that starts the tray once. Moved here from
    first.py in stage 3 (its 800-line limit); first.repair_switch calls it."""
    from install import first, layout, migrate, start, switch

    Refused, rebuilt_row = first.Refused, first.rebuilt_row  # first.py's refusal and row

    try:
        migrate.stop_tray(root, say=say, ask=ask)
    except migrate.Refused as exc:
        raise Refused(exc.problems) from None
    try:
        aside = switch.repair(root, name, check=lambda: start.verify(root))
    except switch.CheckFailed as exc:  # round 5, X3: the switch is undone; the row for what failed follows
        raise Refused([*exc.problems[:10], rebuilt_row(root, name, exc.problems)]) from None
    except switch.SwitchError as exc:
        raise Refused([str(exc)]) from None
    say(f"Repaired {name} in {root}" + (f"; the failing copy is kept {switch.ASIDE_KEPT_DAYS} days as versions\\{aside}."
                                         if aside else "."))
    if switch.autostart_pending(root):
        python = layout.interpreter(switch.python_of(root, name), windowless=True)  # C1: bin/python3.13 -I -S -B on a Mac
        say(f"The autostart could not be rewritten ({root / switch.AUTOSTART_PENDING}); the tray retries it. Start it "
            f"once with: {python} {' '.join(layout.python_flags())} {root / switch.START} tray")
    try:
        if migrate.pending(root):
            say(f"Finishing the move a former run of first.py began ({root / migrate.JOURNAL}) ...")
            migrate.finish(root, check=check, say=say, ask=ask)
        else:
            say(f"start.py cli vaultctl.py status: {migrate.start_tray(root, say=say)}")
    except migrate.Refused as exc:
        raise Refused(exc.problems) from None
    return 0
