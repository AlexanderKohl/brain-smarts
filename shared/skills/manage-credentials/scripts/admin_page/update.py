"""Stage 4 of the admin page (design credential-admin-stage-4.md, decision 3a), split out of operations.py
to keep each file under the size limit (SMART-RULE-0041); moved unchanged. operations.py imports these
names back, so everything that uses operations sees the same names.

  installed_root(), Update (.state() for My computer, .check(values) for the job) and update_main, the
  Install update job.
"""

from __future__ import annotations

import json
import re
import threading
import time
from pathlib import Path
from typing import Any, Callable

from . import forms
from .codes import Refused


# ---------------------------------------------------------------- Stage 4: the update offer (decision 3a)

UPDATE_JOB = "install-update"   # brain_secrets.py install-update: launch.install_update, the installed start.py install
UPDATE_SECONDS = 60             # the offer is read again at most once a minute, as the tray reads its mirror
_AUTHOR = re.compile(r"[^\x00-\x1f\x7f]{1,128}")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(Z|[+-][0-9]{2}:[0-9]{2})")
_FILE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_./ -]{0,299}")


def installed_root() -> Path | None:
    """This login's installed root, or None before an install, off Windows or with a broken layout (the page
    then shows no offer; it never writes to the terminal, start.py status names the fault)."""
    try:
        import portable_vault

        paths = portable_vault.installed_layout()
    except Exception:  # noqa: BLE001 - None: the page shows no offer
        return None
    return None if paths is None else Path(paths.root)


def current_name(root: Any) -> str | None:
    """The version folder current.json names, or None; read as data, never trusted beyond the comparison."""
    try:
        data = json.loads((Path(root) / "current.json").read_text("utf-8"))
    except (OSError, ValueError, TypeError):
        return None
    name = data.get("current") if isinstance(data, dict) else None
    return name if type(name) is str and len(name) <= 200 else None


def offer_view(found: Any) -> dict | None:
    """launch.update_offer's dict as the page shows it: None unless version and commit have their shape; an
    author or a date without its shape is null, a file name without its shape is left out."""
    if not (isinstance(found, dict) and all(type(found.get(k)) is str and re.fullmatch(forms.RULES[k], found[k])
                                            for k in ("version", "commit"))):
        return None
    files = [f for f in found.get("files") or [] if type(f) is str and _FILE.fullmatch(f)]
    changed, author, date = found.get("changed"), found.get("author"), found.get("date")
    return {"version": found["version"], "commit": found["commit"],
            "author": author if type(author) is str and _AUTHOR.fullmatch(author) else None,
            "date": date if type(date) is str and _DATE.fullmatch(date) else None,
            "changed": changed if type(changed) is int and changed >= 0 else len(files), "files": files[:20]}


class Update:
    """The offer of this login's installed copy: git on its mirror only (install/source.offer), at most once a
    minute or when current.json names another version; never an install. root None: nothing is installed."""

    def __init__(self, root: Path | None, git_env: dict | None, *, offer: Callable[..., Any] | None = None,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.root, self.git_env, self._offer, self.clock = root, dict(git_env or {}), offer, clock
        self._seen, self._at, self._name = None, 0.0, None
        self._lock = threading.Lock()

    def _read(self) -> dict:
        from . import launch

        try:
            found = offer_view(launch.update_offer(self.root, self.git_env, offer=self._offer))
        except Exception:  # noqa: BLE001 - the page says the offer could not be read; no terminal line
            return {"state": "unavailable"}
        return {"state": "offered", "offer": found} if found is not None else {"state": "current"}

    def state(self, fresh: bool = False) -> dict:
        """{"state": "not-installed" | "current" | "offered" | "unavailable", "offer": {...} when offered}."""
        if self.root is None:
            return {"state": "not-installed"}
        with self._lock:
            now, name = self.clock(), current_name(self.root)
            if fresh or self._seen is None or name != self._name or now - self._at >= UPDATE_SECONDS:
                self._seen, self._at, self._name = self._read(), now, name
            return json.loads(json.dumps(self._seen))

    def check(self, values: dict) -> list[str]:
        """The job's argv once the offer read afresh is the one the page showed; else Refused, nothing starts."""
        if self.root is None:
            raise Refused("no-installed-copy")
        offer = self.state(fresh=True).get("offer") or {}
        if offer.get("version") != values.get("version") or offer.get("commit") != values.get("commit"):
            raise Refused("update-changed")
        return [UPDATE_JOB, "--commit", offer["commit"]]


def update_main(argv: list[str], hooks: dict, run: Callable[..., Any], root: Path,
                lock_free: Callable[[Path], bool] | None = None) -> int:
    """The Install update job: brain_secrets.py install-update (run), the installed start.py install, whose typed
    confirmation window is the last word. The result, told by current.json before and after, goes to the page
    as the typed event install-update, whose result code is the page's only word on it."""
    from .launch import install_lock_free

    before = current_name(root)
    if not (lock_free or install_lock_free)(root):
        result, code = "install-running", 1
    else:
        returned = run(argv, **hooks)
        code = returned if isinstance(returned, int) else 0
        result = "update-installed" if current_name(root) not in (None, before) else "update-not-installed"
    version = str(current_name(root)).split("-", 1)[0] if result == "update-installed" else None
    hooks["event"](UPDATE_JOB, {"result": result, "version": version})
    return code
