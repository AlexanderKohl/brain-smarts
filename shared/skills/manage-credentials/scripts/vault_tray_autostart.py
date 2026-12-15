"""What the tray does once its agent has written its state file (vault_tray.VaultTrayApp._after_start;
stage 4 review round 1 finding 8 and round 2 finding 7). Moved out of vault_tray.py in review round 2.

  write_state_and_prune(root, log)  read the version the tray before this one named in the root's
                                    tray-state.json, write this tray's own, then prune, keeping that version
                                    and its Python (install/prune.py; the old tray may still be ending); an
                                    absent or malformed tray state file prunes nothing; a failure never stops
                                    the tray.
  retry_autostart(root, log, notify)  an autostart a revert could not rewrite (the root's autostart-pending
                                    marker) is retried under install.lock (switch.retry_autostart); while
                                    another process holds the lock it is left to the next start. The owner
                                    is told, as a balloon, only when the retry fails.
  after_start(root, log, notify)    both: the prune, then the retry on a worker thread when the marker
                                    exists (the thread, or None), because the PowerShell takes up to 120 s
                                    and neither the icon nor the old tray's hand-over (agent_update.hand_over,
                                    two minutes) may wait for it. It is the tray that retries, not start.py's tray
                                    entry, for the same reason.

Nothing here reads a secret; log and notify are the tray's own (vault_agent_runtime.log_tray and the
tray balloon)."""
from __future__ import annotations

import threading
from pathlib import Path
from typing import Callable

from install import prune, switch

LOCK_SECONDS = 0.2  # how long the retry waits for install.lock before leaving the marker to the next start


def write_state_and_prune(root: Path, log: Callable[[str], None]) -> None:
    try:
        old = prune.tray_version(root)
        prune.write_tray_state(root, switch.current_name(root, required=True))
        if old is None:
            log("no tray state file from an earlier tray: nothing is pruned at this start")
        elif removed := prune.prune(root, keep=old):
            log(f"removed {len(removed)} copies no kept version needs: " + ", ".join(p.name for p in removed))
    except Exception as exc:  # noqa: BLE001 - pruning never stops the tray
        log(f"old copies were not removed: {type(exc).__name__}: {exc}")


def retry_autostart(root: Path, *, log: Callable[[str], None], notify: Callable[[str], None]) -> str | None:
    """Under install.lock: 'retried', the warning said to the owner when the retry failed, or None when
    there was no marker or another process holds the lock."""
    try:
        with switch.hold_lock(root, LOCK_SECONDS):
            result = switch.retry_autostart(root) if switch.autostart_pending(root) else None
    except switch.InstallRunning:
        log("the autostart retry is left to the next start: an install or a go-back holds install.lock")
        return None
    if result == "retried":
        log("the autostart a revert could not rewrite is rewritten")
    elif result:
        notify(f"The Vault tray's autostart could not be rewritten after a switch: {result}")
    return result


def after_start(root: Path, *, log: Callable[[str], None], notify: Callable[[str], None]) -> threading.Thread | None:
    write_state_and_prune(root, log)
    if not switch.autostart_pending(root):
        return None
    thread = threading.Thread(target=retry_autostart, args=(root,), kwargs={"log": log, "notify": notify},
                              name="vault-autostart-retry", daemon=True)
    thread.start()
    return thread
