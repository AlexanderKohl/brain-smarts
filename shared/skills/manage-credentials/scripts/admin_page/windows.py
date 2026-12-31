"""The window host of the admin page (design credential-admin-page.md 1.4): the HTTP server runs in a
background thread, the main thread runs tkinter, one window at a time.

  host = windows.Host()             backend: TkBackend by default, any object with the Backend methods
  host.serve(stop=None)             on the main thread, until host.stop() or the stop event is set
  pending = host.request(kind, title, items)   from a job thread; kind "ask" (items: field names; the
                                    masked window), "words" (items: the enrolment words, shown on
                                    this computer only; the page's Approve and Reject answer them) or
                                    "allow" (items: the Allow window's body, then a blank line and the
                                    words, or the note; only the window's Allow and Refuse answer it)
  pending.wait(timeout) -> bool     True once the window has its answer
  pending.shown                     True once the window is on the screen: the host opened it; a request
                                    that ends without it (pending.error is NoWindow) never showed
  pending.take()                    the answer, once, then forgotten: for "ask" ({field: value}, None)
                                    as secret_window.ask_secrets returns it, or None when the person
                                    closes or cancels the window; for "words" False when the person
                                    closes it (the page's answer is the job's, not the window's); for
                                    "allow" True for Allow, False for Refuse, Return, Escape or closing
  pending.close()                   close the window from the job thread (Cancel, or the page answered)
  pending.forget()                  drop an answer nobody will take

Values typed into the masked window go to the waiting job and nowhere else: never printed, logged,
kept on the host or sent to the browser. No window can be shown (no tkinter, no display): the request
raises NoWindow, whose code is "no-window".
"""

from __future__ import annotations

import queue
import threading
import time
from typing import Any

ASK, WORDS, ALLOW, NOTICE = "ask", "words", "allow", "notice"
WORDS_INTRO = ("Compare these words with the words on the other computer's screen, then press Approve or "
               "Reject on the admin page. They are shown only here, never on the page or in the chat.")


class NoWindow(Exception):
    """No window can be shown here: tkinter is missing or there is no display."""

    code = "no-window"


class Pending:
    """One window request: opened on the main thread, answered by the person or closed by the job."""

    def __init__(self, host: "Host", kind: str, title: str, items: list[str]) -> None:
        self.host, self.kind, self.title, self.items = host, kind, title, list(items)
        self._done = threading.Event()
        self._shown = threading.Event()
        self._answer: Any = None
        self.error: BaseException | None = None
        self.handle: Any = None

    @property
    def reject(self) -> Any:
        """What the callback's callers expect when the window is closed without an answer (1.4)."""
        return None if self.kind == ASK else False

    def resolve(self, answer: Any) -> None:
        """The backend's answer; the first one counts."""
        if not self._done.is_set():
            self._answer = answer
            self._done.set()

    def fail(self, error: BaseException) -> None:
        if not self._done.is_set():
            self.error = error
            self._done.set()

    def wait(self, timeout: float | None = None) -> bool:
        return self._done.wait(timeout)

    def mark_shown(self) -> None:
        """The host's report that the window is on the screen (set once the backend has opened it)."""
        if not self._done.is_set():
            self._shown.set()

    @property
    def shown(self) -> bool:
        return self._shown.is_set()

    @property
    def done(self) -> bool:
        return self._done.is_set()

    def take(self) -> Any:
        if self.error is not None:
            raise self.error
        answer, self._answer = self._answer, None
        return answer

    def forget(self) -> None:
        """Drop an answer nobody will take (the job was cancelled)."""
        self._answer = None

    def close(self) -> None:
        self.host._post(("close", self))


class Host:
    def __init__(self, backend: Any = None) -> None:
        self.backend = backend
        self._queue: "queue.Queue[tuple[str, Pending]]" = queue.Queue()
        self._waiting: list[Pending] = []
        self._open: Pending | None = None
        self._stop = threading.Event()
        self._serving = threading.Event()
        self.available = True

    def request(self, kind: str, title: str, items: list[str]) -> Pending:
        if kind not in (ASK, WORDS, ALLOW, NOTICE):
            raise ValueError("unknown window kind")
        if not self.available or self._stop.is_set():
            raise NoWindow()
        pending = Pending(self, kind, str(title), [str(item) for item in items])
        self._post(("open", pending))
        return pending

    def _post(self, item: tuple[str, Pending]) -> None:
        self._queue.put(item)

    def stop(self) -> None:
        self._stop.set()

    def serve(self, stop: threading.Event | None = None, tick: float = 0.05) -> None:
        """Run the windows on this (the main) thread until stopped; every window still open or waiting
        is closed with its reject value on the way out."""
        backend = self.backend if self.backend is not None else TkBackend()
        self.backend = backend
        self.available = bool(backend.start())
        self._serving.set()
        try:
            while not self._stop.is_set() and not (stop is not None and stop.is_set()):
                self._step(backend)
                backend.pump(tick)
        finally:
            self.available = False
            self._drain(backend)
            backend.stop()
            self._serving.clear()

    def _step(self, backend: Any) -> None:
        while True:
            try:
                action, pending = self._queue.get_nowait()
            except queue.Empty:
                break
            if action == "open":
                self._waiting.append(pending)
            elif pending in self._waiting:
                self._waiting.remove(pending)
                pending.resolve(pending.reject)
            elif pending is self._open:
                backend.close(pending)
                pending.resolve(pending.reject)
        if self._open is not None and self._open.done:
            backend.close(self._open)
            self._open = None
        if self._open is None and self._waiting:
            pending = self._waiting.pop(0)
            if not self.available:
                pending.fail(NoWindow())
                return
            try:
                backend.open(pending)
            except NoWindow as error:
                pending.fail(error)
                return
            self._open = pending
            pending.mark_shown()

    def _drain(self, backend: Any) -> None:
        self._step(backend)
        if self._open is not None:
            backend.close(self._open)
            self._open.resolve(self._open.reject)
            self._open = None
        for pending in self._waiting:
            pending.fail(NoWindow())
        self._waiting.clear()
        while True:
            try:
                _action, pending = self._queue.get_nowait()
            except queue.Empty:
                break
            pending.fail(NoWindow())


class TkBackend:
    """The tkinter windows: one hidden root, each window a Toplevel. Masked fields as in
    secret_window.py, checked with its check_secret_values; every Entry cleared once read."""

    def __init__(self) -> None:
        self.tk: Any = None
        self.root: Any = None

    def start(self) -> bool:
        try:
            import tkinter
            self.tk = tkinter
            self.root = tkinter.Tk()
            self.root.withdraw()
            return True
        except Exception:  # no tkinter, or no display: every request gets NoWindow
            self.root = None
            return False

    def pump(self, tick: float) -> None:
        if self.root is not None:
            try:
                self.root.update()
            except self.tk.TclError:
                self.root = None
        time.sleep(tick)

    def stop(self) -> None:
        if self.root is not None:
            try:
                self.root.destroy()
            except self.tk.TclError:
                pass
            self.root = None

    def close(self, pending: Pending) -> None:
        window, pending.handle = pending.handle, None
        if window is not None:
            clear = getattr(window, "_clear_fields", None)
            if clear is not None:
                clear()
            stop_timers = getattr(window, "_stop_timers", None)  # the Allow window's poll
            if stop_timers is not None:
                stop_timers()
            try:
                window.destroy()
            except self.tk.TclError:
                pass

    def open(self, pending: Pending) -> None:
        if self.root is None:
            raise NoWindow()
        try:
            {ASK: self._ask, ALLOW: self._allow, NOTICE: self._notice}.get(pending.kind, self._words)(pending)
        except self.tk.TclError as error:
            raise NoWindow() from error

    def _window(self, pending: Pending) -> Any:
        window = self.tk.Toplevel(self.root)
        window.title(pending.title)
        window.resizable(False, False)
        window.attributes("-topmost", True)
        pending.handle = window
        return window

    def _ask(self, pending: Pending) -> None:
        from secret_window import MASK, check_secret_values, clean_secret
        tk, fields = self.tk, pending.items
        window = self._window(pending)
        frame = tk.Frame(window, padx=16, pady=12)
        frame.pack(fill="both", expand=True)
        tk.Label(frame, text="Paste or type each value. Nothing you enter is shown or printed.",
                 justify="left", wraplength=380).grid(row=0, column=0, columnspan=2, sticky="w", pady=(0, 8))
        entries = []
        for index, label in enumerate(fields, start=1):
            tk.Label(frame, text=label).grid(row=index, column=0, sticky="w", padx=(0, 8), pady=2)
            entry = tk.Entry(frame, show=MASK, width=36)
            entry.grid(row=index, column=1, sticky="we", pady=2)
            entries.append(entry)
        message = tk.Label(frame, text="", fg="#b00020", justify="left", wraplength=380)
        message.grid(row=len(fields) + 1, column=0, columnspan=2, sticky="w", pady=(6, 0))

        def clear() -> None:
            for entry in entries:
                try:
                    entry.delete(0, "end")
                except tk.TclError:
                    pass

        window._clear_fields = clear

        def ok(_event=None) -> None:
            values = {field: clean_secret(entry.get()) for field, entry in zip(fields, entries)}
            problem = check_secret_values(values, fields)
            if problem:
                message.configure(text=problem)
                return
            clear()
            pending.resolve((values, None))
            del values

        def cancel(_event=None) -> None:
            clear()
            pending.resolve(None)

        buttons = tk.Frame(frame)
        buttons.grid(row=len(fields) + 2, column=0, columnspan=2, sticky="e", pady=(10, 0))
        tk.Button(buttons, text="OK", width=10, command=ok).pack(side="left", padx=4)
        tk.Button(buttons, text="Cancel", width=10, command=cancel).pack(side="left")
        window.bind("<Return>", ok)
        window.bind("<KP_Enter>", ok)
        window.bind("<Escape>", cancel)
        window.protocol("WM_DELETE_WINDOW", cancel)
        window.lift()
        window.focus_force()
        if entries:
            entries[0].focus_set()

    def _words(self, pending: Pending) -> None:
        tk = self.tk
        window = self._window(pending)
        frame = tk.Frame(window, padx=16, pady=12)
        frame.pack(fill="both", expand=True)
        tk.Label(frame, text=WORDS_INTRO, justify="left", wraplength=420).pack(anchor="w", pady=(0, 8))
        tk.Label(frame, text="  ".join(pending.items), font=("Courier", 14, "bold")).pack(pady=(0, 10))

        def closed(_event=None) -> None:  # closing the window without the page's answer rejects
            pending.resolve(False)

        window.bind("<Escape>", closed)
        window.protocol("WM_DELETE_WINDOW", closed)
        window.lift()
        window.update()  # drawn before open() returns, so the host reports it shown only once it is

    def _notice(self, pending: Pending) -> None:
        """secret_window.show_notice in a Toplevel of the host: above other windows, no focus taken, nothing granted.
        Resolves True once it is opened or closed; the Allow window follows."""
        from secret_window import OPEN
        window = self._window(pending)
        frame = self.tk.Frame(window, padx=16, pady=12)
        frame.pack(fill="both", expand=True)
        self.tk.Label(frame, text="\n".join(pending.items), justify="left", wraplength=360).pack(anchor="w", pady=(0, 10))
        self.tk.Button(frame, text=OPEN, width=12, command=lambda: pending.resolve(True)).pack(anchor="e")
        window.protocol("WM_DELETE_WINDOW", lambda: pending.resolve(True))
        window.update()

    def _allow(self, pending: Pending) -> None:
        """The Allow window of secret_window.show_allow in a Toplevel of the host (card stage 2a, C2 and C9): the
        same layout, the same AllowGate, the same focus poll read as a Tk path and the same bindings; no forced
        focus, no -topmost. A press of Allow reads the focus again and presses nothing unless it is here; <FocusOut>
        disarms (review L1). Resolves True on Allow while armed, False on Refuse, Return, Escape or closing."""
        from secret_window import (ALLOW, ALLOW_HINT, ALLOW_POLL_MS, ALLOW_TITLE, ALLOW_WORDS, REFUSE,
                                   AllowGate)
        tk, items = self.tk, pending.items
        words = "" in items  # jobs._allow: the body, "" and the words; or the body and the note
        cut = items.index("") if words else len(items) - 1
        body, rest = items[:cut], items[cut + 1:] if words else items[cut:]
        window = tk.Toplevel(self.root)  # not self._window: no -topmost, no lift, no focus_force
        window.title(pending.title)
        window.resizable(False, False)
        pending.handle = window
        gate = AllowGate()
        timers: dict[str, Any] = {}
        state = {"allow": "disabled", "closed": False}
        frame = tk.Frame(window, padx=16, pady=12)
        frame.pack(fill="both", expand=True)
        tk.Label(frame, text=ALLOW_TITLE, font=("TkDefaultFont", 11, "bold"), justify="left",
                 wraplength=480).pack(anchor="w", pady=(0, 6))
        for line in body:
            tk.Label(frame, text=line, justify="left", wraplength=480).pack(anchor="w")
        if words:  # the words to compare
            tk.Label(frame, text=ALLOW_WORDS, justify="left", wraplength=480).pack(anchor="w", pady=(8, 4))
            tk.Label(frame, text="  ".join(rest), font=("Courier", 14, "bold")).pack(pady=(0, 6))
        else:  # the note (secret_window.ALLOW_OWN)
            tk.Label(frame, text=rest[0] if rest else "", justify="left", wraplength=480).pack(anchor="w", pady=(8, 4))
        tk.Label(frame, text=ALLOW_HINT, justify="left", wraplength=480).pack(anchor="w", pady=(0, 8))
        buttons = tk.Frame(frame)
        buttons.pack(anchor="e")

        def stop_timers() -> None:
            state["closed"] = True
            for name in list(timers):
                try:
                    window.after_cancel(timers.pop(name))
                except tk.TclError:
                    pass

        window._stop_timers = stop_timers

        def refuse(_event=None) -> None:
            stop_timers()
            pending.resolve(False)

        def disarm(_event=None) -> None:
            gate.reset()
            try:
                set_allow("disabled")
            except Exception:  # noqa: BLE001
                state["allow"] = "disabled"

        def press_allow() -> None:
            if state["closed"] or state["allow"] != "normal" or not gate.armed:
                return
            try:  # the focus now, not as the last poll read it (review L1)
                path = str(window.tk.call("focus", "-displayof", window._w))
                here = path != "" and str(window.tk.call("winfo", "toplevel", path)) == window._w
            except Exception:  # noqa: BLE001 - an error is no focus
                here = False
            if not here:
                disarm()
                return
            stop_timers()
            pending.resolve(True)

        refuse_button = tk.Button(buttons, text=REFUSE, width=10, command=refuse, default="active")
        refuse_button.pack(side="left", padx=4)
        allow_button = tk.Button(buttons, text=ALLOW, width=10, command=press_allow, state="disabled", takefocus=0)
        allow_button.pack(side="left")

        def set_allow(value: str) -> None:
            if state["allow"] != value:
                state["allow"] = value
                allow_button.config(state=value)

        def poll() -> None:
            timers.pop("poll", None)
            try:  # focus on this window or any child of it counts, read as a Tk path
                path = str(window.tk.call("focus", "-displayof", window._w))
                gate.focus(path != "" and str(window.tk.call("winfo", "toplevel", path)) == window._w)
                set_allow("normal" if gate.armed else "disabled")
            except Exception:  # noqa: BLE001 - any error disarms; the poll goes on while the window stands
                disarm()
            finally:
                if not state["closed"]:
                    timers["poll"] = window.after(ALLOW_POLL_MS, poll)

        def unmapped(event=None) -> None:
            if event is not None and event.widget is window:
                gate.reset()
                set_allow("disabled")

        def visibility(event=None) -> None:
            if event is not None and event.widget is window and getattr(event, "state", None) != "VisibilityUnobscured":
                gate.reset()
                set_allow("disabled")

        def motion(_event=None) -> None:
            gate.moved()

        timers["poll"] = window.after(ALLOW_POLL_MS, poll)
        for key in ("<Return>", "<KP_Enter>", "<Escape>"):
            window.bind(key, refuse)
        window.bind("<Unmap>", unmapped)
        window.bind("<Visibility>", visibility)
        window.bind("<Motion>", motion)
        window.bind("<FocusOut>", disarm)  # only ever disarms; arming is the poll's alone
        window.protocol("WM_DELETE_WINDOW", refuse)
        refuse_button.focus_set()
        window.update()  # drawn before open() returns, so the host reports it shown only once it is
