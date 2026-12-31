"""Jobs of the admin page (design credential-admin-page.md 1.1 and 1.4): one form submission runs
today's command, brain_secrets.main(argv, ask=, confirm=, display=, allow=, event=), in a job thread, with
the five hooks rebound and the sixth, event, recorded as a typed event.

  runner = jobs.Runner(main=None, host=None, echo=None)
                                    main: brain_secrets.main when None; host: a windows.Host;
                                    echo(kind, params): the terminal printing of an event, when given
  runner.start(command, argv, fields) -> job     one job at a time, else codes.Refused("job-running")
  runner.answer(job_id, prompt_id, text) -> job  only the waiting prompt's one-use id; a late or
                                    mis-addressed answer is codes.Refused("wrong-prompt") and the job
                                    keeps waiting; an approve prompt takes "approve" or "reject"; an
                                    allow prompt takes nothing (codes.Refused("bad-request")): the Allow
                                    window on this computer answers it
  runner.cancel(job_id) -> job      only while the job waits for the page or a window, else
                                    codes.Refused("not-waiting"); the waiting hook raises JobCancelled
  runner.get(job_id) -> job         codes.Refused("no-job") for an unknown id
  runner.recent() -> [job]          newest first; memory only
  runner.busy                       True while a job runs (the idle time-out does not count then)

A job, as the browser sees it, is schemas/job.json: names, states, registered codes, typed events and
the command's own prompt text; never a value, never command output, never exception text (the
terminal has those). Rejection returns each callback's own value: ask None, confirm "", display
False. Cancel raises JobCancelled, a BaseException, so no `except Exception` or `except
SecretStoreError` in a command catches it. The words window offers Approve only once the host reports
the window on the screen; a window that cannot open raises NoWindow, so the job fails with "no-window"
(1.7) and the command never counts it as words that did not match. The allow hook (card stage 2a, C9)
opens the host's Allow window with the window body and the words or the note; the page shows its text
with no button, and only the window's Allow (True) or Refuse (False) answers it. Given still_open, the
hook asks it every still_open_every seconds (secret_window.STILL_OPEN_POLL_MS by default) and closes the
window with the answer False once it says False: a replaced request closes the window (C3, review L6).
"""

from __future__ import annotations

import re
import secrets
import sys
import threading
import time
import traceback
from typing import Any, Callable

from . import codes
from .codes import Refused
from .windows import ALLOW, ASK, NOTICE, WORDS, NoWindow

RUNNING, NEEDS_INPUT, DONE, FAILED, CANCELLED = "running", "needs-input", "done", "failed", "cancelled"
ACTIVE = (RUNNING, NEEDS_INPUT)
KEEP = 20
PROMPT_LIMIT = 2000
ANSWER_LIMIT = 1000
FIELD_LIMIT = 300
_CONTROL = re.compile(r"[\x00-\x1f\x7f]")
ALLOW_PAGE = "Answer Allow or Refuse in the window on this computer."


class JobCancelled(BaseException):
    """The page's Ctrl+C: raised by the hook a job waits in. A BaseException, so a command's
    `except Exception` or `except SecretStoreError` lets it through."""


class _Job:
    def __init__(self, job_id: str, command: str, argv: list[str], fields: dict[str, Any], now: float) -> None:
        self.id, self.command, self.argv, self.fields = job_id, command, list(argv), fields
        self.state, self.codes, self.events = RUNNING, [{"code": "started"}], []
        self.prompt: dict[str, str] | None = None
        self.waiting: str | None = None          # "page" or "window" while a hook waits
        self.exit_code: int | None = None
        self.started, self.ended = now, None
        self.answer: str | None = None
        self.cancel = False
        self.thread: threading.Thread | None = None

    def public(self) -> dict[str, Any]:
        return {"id": self.id, "command": self.command, "fields": dict(self.fields), "state": self.state,
                "codes": [dict(c) for c in self.codes], "events": [dict(e) for e in self.events],
                "prompt": dict(self.prompt) if self.prompt else None, "waiting": self.waiting,
                "cancellable": self.waiting is not None and self.state in ACTIVE,
                "exit_code": self.exit_code, "started": self.started, "ended": self.ended}


def _fields(fields: Any) -> dict[str, Any]:
    """The non-secret fields as the job shows them: forms carry names only; a long value (a pasted
    record) is shown as "(given)"."""
    shown: dict[str, Any] = {}
    for name, value in (fields or {}).items():
        if type(name) is not str:
            continue
        if isinstance(value, bool):
            shown[name] = value
        elif isinstance(value, str):
            shown[name] = value if len(value) <= FIELD_LIMIT else "(given)"
        elif isinstance(value, list) and all(isinstance(v, str) and len(v) <= FIELD_LIMIT for v in value):
            shown[name] = list(value)
        elif value is not None:
            shown[name] = "(given)"
    return shown


def _default_main() -> Callable[..., Any]:
    import brain_secrets
    return brain_secrets.main


class Runner:
    def __init__(self, main: Callable[..., Any] | None = None, host: Any = None,
                 echo: Callable[[str, dict], None] | None = None, clock: Callable[[], float] = time.time,
                 keep: int = KEEP, poll: float = 0.1, still_open_every: float | None = None) -> None:
        self._main, self.host, self.echo, self.clock, self.keep, self.poll = main, host, echo, clock, keep, poll
        self.still_open_every = still_open_every  # seconds; None: secret_window.STILL_OPEN_POLL_MS
        self._lock = threading.Condition()
        self._jobs: list[_Job] = []

    # the page's side

    @property
    def busy(self) -> bool:
        with self._lock:
            return any(job.state in ACTIVE for job in self._jobs)

    def start(self, command: str, argv: list[str], fields: Any) -> dict[str, Any]:
        if not isinstance(argv, list) or not all(isinstance(t, str) for t in argv) or not argv:
            raise Refused("bad-request")
        with self._lock:
            if any(job.state in ACTIVE for job in self._jobs):
                raise Refused("job-running")
            job = _Job(secrets.token_hex(8), str(command), argv, _fields(fields), self.clock())
            self._jobs.insert(0, job)
            del self._jobs[self.keep:]
            job.thread = threading.Thread(target=self._run, args=(job,), name=f"admin-job-{job.id}", daemon=True)
            job.thread.start()
            return job.public()

    def answer(self, job_id: Any, prompt_id: Any, text: Any) -> dict[str, Any]:
        with self._lock:
            job = self._find(job_id)
            if job.prompt is None or type(prompt_id) is not str or job.state != NEEDS_INPUT \
                    or not secrets.compare_digest(prompt_id, job.prompt["id"]):
                raise Refused("wrong-prompt")
            if type(text) is not str or len(text) > ANSWER_LIMIT:
                raise Refused("bad-request")
            if job.prompt["kind"] == "allow":  # only the Allow window on this computer answers it
                raise Refused("bad-request")
            if job.prompt["kind"] == "approve" and text not in ("approve", "reject"):
                raise Refused("bad-request")
            job.prompt, job.answer = None, text     # the id is spent
            self._lock.notify_all()
            return job.public()

    def cancel(self, job_id: Any) -> dict[str, Any]:
        with self._lock:
            job = self._find(job_id)
            if job.state not in ACTIVE or job.waiting is None:
                raise Refused("not-waiting")
            job.cancel = True
            self._lock.notify_all()
            return job.public()

    def get(self, job_id: Any) -> dict[str, Any]:
        with self._lock:
            return self._find(job_id).public()

    def recent(self) -> list[dict[str, Any]]:
        with self._lock:
            return [job.public() for job in self._jobs]

    def join(self, job_id: str, timeout: float | None = None) -> dict[str, Any]:
        """Wait for a job's thread to end (tests and shutdown); the job as it then is."""
        with self._lock:
            thread = self._find(job_id).thread
        if thread is not None:
            thread.join(timeout)
        return self.get(job_id)

    def _find(self, job_id: Any) -> _Job:
        for job in self._jobs:
            if type(job_id) is str and job.id == job_id:
                return job
        raise Refused("no-job")

    # the job thread's side

    def _run(self, job: _Job) -> None:
        hooks = {"ask": lambda title, fields, *_: self._ask(job, title, fields),
                 "confirm": lambda text: self._confirm(job, text),
                 "display": lambda title, words: self._display(job, title, words),
                 "allow": lambda body, words, note, still_open=None: self._allow(job, body, words, note, still_open),
                 "event": lambda kind, params=None: self._event(job, kind, params)}
        main = self._main or _default_main()
        try:
            returned = main(job.argv, **hooks)
            self._end(job, DONE, {"code": "finished"}, returned if isinstance(returned, int) else 0)
        except JobCancelled:
            ended = [{"code": "cancelled"}]
            if job.command == "invite":
                ended.append({"code": "invitations-in-effect"})
            self._end(job, CANCELLED, *ended)
        except SystemExit as stop:  # argparse refused the arguments; it has printed why
            self._end(job, DONE, {"code": "finished"}, stop.code if isinstance(stop.code, int) else 2)
        except BaseException as error:  # the text goes to the terminal only
            traceback.print_exc(file=sys.stderr)
            code = "no-window" if isinstance(error, NoWindow) else "refused"
            self._end(job, FAILED, {"code": code, "reason": codes.of_exception(error)})

    def _end(self, job: _Job, state: str, *ended: Any) -> None:
        with self._lock:
            exit_code = ended[-1] if ended and isinstance(ended[-1], int) else None
            items = [e for e in ended if isinstance(e, dict)]
            if exit_code is not None:
                items[-1]["exit_code"] = exit_code
                job.exit_code = exit_code
            job.codes.extend(items)
            job.state, job.prompt, job.waiting, job.ended = state, None, None, self.clock()
            self._lock.notify_all()

    def _code(self, job: _Job, code: str) -> None:
        job.codes.append({"code": codes.emit(code)})

    def _wait(self, job: _Job, done: Callable[[], bool], timeout: float | None = None) -> bool:
        """Under the lock: wait until done() or Cancel; Cancel raises JobCancelled. With a timeout, False
        once it has passed and done() is still False; True otherwise."""
        end = None if timeout is None else time.monotonic() + timeout
        while not done():
            if job.cancel:
                raise JobCancelled()
            if end is not None and time.monotonic() >= end:
                return False
            self._lock.wait(self.poll)
        if job.cancel and job.answer is None:
            raise JobCancelled()
        return True

    def _window(self, job: _Job, kind: str, title: Any, items: Any):
        if self.host is None:
            raise NoWindow()
        return self.host.request(kind, str(title), [str(item) for item in items])

    def _ask(self, job: _Job, title: Any, fields: Any) -> Any:
        pending = self._window(job, ASK, title, fields)
        with self._lock:
            self._code(job, "window-open")
            job.waiting = "window"
            try:
                self._wait(job, lambda: pending.done)
            except JobCancelled:
                pending.close()
                pending.forget()
                raise
            finally:
                job.waiting = None
        return pending.take()

    def _confirm(self, job: _Job, text: Any) -> str:
        shown = _CONTROL.sub(" ", str(text))[:PROMPT_LIMIT]
        with self._lock:
            self._ask_page(job, "confirm", shown)
            try:
                self._wait(job, lambda: job.answer is not None)
                return job.answer
            finally:
                self._leave_page(job)

    def _display(self, job: _Job, title: Any, words: Any) -> bool:
        pending = self._window(job, WORDS, title, words)
        with self._lock:
            job.waiting = "window"
            try:  # Approve is offered only once the words are on the screen
                self._wait(job, lambda: pending.shown or pending.done)
            except JobCancelled:
                pending.close()
                raise
            finally:
                job.waiting = None
            if not pending.shown:  # the window could not open: no-window (1.7), never a mismatch
                pending.close()
                error = getattr(pending, "error", None)
                raise error if isinstance(error, NoWindow) else NoWindow()
            self._code(job, "window-open")
            self._ask_page(job, "approve", "Compare the words in the window on this computer, then approve or reject.")
            try:
                self._wait(job, lambda: job.answer is not None or pending.done)
                return job.answer == "approve"
            finally:
                self._leave_page(job)
                pending.close()

    def _allow(self, job: _Job, body: Any, words: Any, note: Any,
               still_open: Callable[[], bool] | None = None) -> bool:
        """The Allow window (C9): the body lines, then a blank line and the words, or the note; shown on this
        computer only. The page shows ALLOW_PAGE and cannot answer; True only for the window's Allow. still_open,
        when given, is asked outside the lock (it may pull the team store); once False the window closes and the
        answer is False, whatever the window says (review L6)."""
        from secret_window import ALLOW_TITLE, NOTICE_TITLE, STILL_OPEN_POLL_MS
        if job.command.startswith("invitation-"):  # it may have waited for hours: a notice above other windows first
            import platform

            from secret_store import invitation
            person = str((body or [""])[0]).removeprefix("Person: ").partition(",")[0]
            text = invitation.notice(person, platform.node() or "this computer")
            if not self._window_done(job, self._window(job, NOTICE, NOTICE_TITLE, [text]), still_open):
                return False
        every = self.still_open_every if self.still_open_every is not None else STILL_OPEN_POLL_MS / 1000
        items = [*(body or []), *(["", *words] if words else [note or ""])]
        pending = self._window(job, ALLOW, ALLOW_TITLE, items)
        with self._lock:
            job.waiting = "window"
            try:  # the page says where to answer only once the window is on the screen
                self._wait(job, lambda: pending.shown or pending.done)
            except JobCancelled:
                pending.close()
                raise
            finally:
                job.waiting = None
            if not pending.shown:  # the window could not open: no-window (1.7), nothing allowed
                pending.close()
                error = getattr(pending, "error", None)
                raise error if isinstance(error, NoWindow) else NoWindow()
            self._code(job, "window-open")
            self._ask_page(job, "allow", ALLOW_PAGE)
            try:
                while not self._wait(job, lambda: pending.done, None if still_open is None else every):
                    self._lock.release()
                    try:
                        standing = still_open()
                    finally:
                        self._lock.acquire()
                    if job.cancel:
                        raise JobCancelled()
                    if not standing:  # a newer request replaced this one: close its window (finally)
                        pending.forget()
                        return False
                return pending.take() is True
            finally:
                self._leave_page(job)
                pending.close()

    def _window_done(self, job: _Job, pending: Any, still_open: Callable[[], bool] | None) -> bool:
        """Wait until a window that asks nothing is opened or closed; one that cannot be shown stops nothing. False when
        still_open, asked outside the lock as _allow does, says its request is gone: the window closes."""
        from secret_window import STILL_OPEN_POLL_MS
        every = self.still_open_every if self.still_open_every is not None else STILL_OPEN_POLL_MS / 1000
        with self._lock:
            job.waiting = "window"
            try:
                while not self._wait(job, lambda: pending.done, None if still_open is None else every):
                    self._lock.release()
                    try:
                        standing = still_open()
                    finally:
                        self._lock.acquire()
                    if job.cancel:
                        raise JobCancelled()
                    if not standing:
                        pending.close()
                        pending.forget()
                        return False
                return True
            except BaseException:  # a cancel, or a check that failed: the window never stays behind
                pending.close()
                pending.forget()
                raise
            finally:
                job.waiting = None

    def _ask_page(self, job: _Job, kind: str, text: str) -> None:
        job.answer = None
        job.prompt = {"id": secrets.token_hex(8), "text": text, "kind": kind}
        job.state, job.waiting = NEEDS_INPUT, "page"
        self._code(job, {"confirm": "prompt", "allow": "allow"}.get(kind, "approve"))

    def _leave_page(self, job: _Job) -> None:
        job.prompt, job.answer, job.waiting = None, None, None
        if job.state == NEEDS_INPUT:
            job.state = RUNNING

    def _event(self, job: _Job, kind: Any, params: Any) -> None:
        checked = codes.check_event(kind, params)
        with self._lock:
            job.events.append(checked)
        if self.echo is not None:
            try:
                self.echo(kind, params)
            except Exception:  # the terminal's echo never stops the command
                traceback.print_exc(file=sys.stderr)
