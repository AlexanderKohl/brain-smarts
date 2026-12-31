"""Small masked windows that ask for the vault passphrase and secrets, so setup never needs a
terminal the person opens. Python standard library only (tkinter); one version for Windows,
macOS and Linux.

Values typed here are returned to the caller and nothing else: never printed, logged, placed in
argv or the environment. Each Entry widget is cleared once read. Python strings cannot be wiped
from memory, so the caller drops its references as soon as the vault has the values.

The checks (length, match, empty) are plain functions the tests call without a display."""

from __future__ import annotations

import sys
from typing import Any, Callable

from portable_vault import CredentialError

MIN_PASSPHRASE_LENGTH = 20
MASK = "*"
NO_WINDOW = (
    "No password window can be shown here: tkinter is missing or there is no display. "
    "Install python-tk (on macOS with Homebrew: brew install python-tk), or run the "
    "terminal command without --window."
)


def check_new_passphrase(first: str, second: str) -> str | None:
    """The problem with a new passphrase typed twice, or None when it is acceptable."""
    if len(first) < MIN_PASSPHRASE_LENGTH:
        return f"The passphrase needs at least {MIN_PASSPHRASE_LENGTH} characters."
    if first != second:
        return "The two passphrases do not match."
    return None


def check_secret_values(values: dict[str, str], fields: list[str]) -> str | None:
    """The first field left empty, as a message, or None when every field has a value."""
    for field in fields:
        if not values.get(field):
            return f"Enter a value for {field}."
    return None


def check_passphrase_given(passphrase: str | None) -> str | None:
    if not passphrase:
        return "Enter the vault passphrase."
    return None


def clean_secret(value: str) -> str:
    """A pasted secret without the line break a copy often carries."""
    return value.strip("\r\n")


def _tk():
    try:
        import tkinter
    except ImportError as exc:
        raise CredentialError(NO_WINDOW) from exc
    try:
        root = tkinter.Tk()
    except tkinter.TclError as exc:
        raise CredentialError(NO_WINDOW) from exc
    return tkinter, root


MAC = sys.platform == "darwin"
REDRAW_MS = (200, 1000)  # after a window opens on a Mac; the second look is for a slow one


def _run(root: Any) -> None:
    """root.mainloop(), with a redraw soon after the window opens on a Mac: there, the second window one program
    opens (the enrolment words after the recovery words) stays empty until something makes Tk draw it. The redraw
    moves, hides and focuses nothing."""
    if MAC:
        for delay in REDRAW_MS:
            root.after(delay, lambda: _redraw(root))
    root.mainloop()


def _redraw(widget: Any) -> None:
    widget.event_generate("<Expose>")
    for child in widget.winfo_children():
        _redraw(child)


def _close(root: Any) -> None:
    """Destroy the window. On a Mac it is taken off the screen first and that is carried out here (update): a program
    that goes on working without a window never does it later, and the window would stand there, frozen, until the
    program ends. update also delivers what was still queued for the window, so each window keeps its first answer."""
    if MAC:
        root.withdraw()
        root.update()
        try:
            root.destroy()
        except Exception as error:  # noqa: BLE001 - only Tk's own error: a queued press closed it during update
            if type(error).__name__ != "TclError":
                raise
        return
    root.destroy()


def _dialog(
    title: str,
    intro: str,
    labels: list[str],
    validate: Callable[[list[str]], str | None],
    clear_on_error: bool = False,
    ready: Callable[[Any, Any], None] | None = None,
) -> list[str] | None:
    """Show one masked field per label; the values in order, or None on Cancel, Esc or close. ready(root, first
    entry), when given, runs once the window exists (vaultctl unlock --window passes activate)."""
    tkinter, root = _tk()
    result: list[list[str]] = []
    answered: list[bool] = []  # the first answer stands (_close)
    try:
        root.title(title)
        root.resizable(False, False)
        frame = tkinter.Frame(root, padx=16, pady=12)
        frame.pack(fill="both", expand=True)
        tkinter.Label(frame, text=intro, justify="left", wraplength=380).grid(
            row=0, column=0, columnspan=2, sticky="w", pady=(0, 8)
        )
        entries = []
        for index, label in enumerate(labels, start=1):
            tkinter.Label(frame, text=label).grid(row=index, column=0, sticky="w", padx=(0, 8), pady=2)
            entry = tkinter.Entry(frame, show=MASK, width=36)
            entry.grid(row=index, column=1, sticky="we", pady=2)
            entries.append(entry)
        message = tkinter.Label(frame, text="", fg="#b00020", justify="left", wraplength=380)
        message.grid(row=len(labels) + 1, column=0, columnspan=2, sticky="w", pady=(6, 0))

        def clear() -> None:
            for entry in entries:
                entry.delete(0, "end")

        def ok(_event=None) -> None:
            if answered:
                return
            values = [entry.get() for entry in entries]
            problem = validate(values)
            if problem:
                message.configure(text=problem)
                if clear_on_error:
                    clear()
                    entries[0].focus_set()
                return
            answered.append(True)
            result.append(values)
            clear()
            _close(root)

        def cancel(_event=None) -> None:
            if answered:
                return
            answered.append(True)
            clear()
            _close(root)

        buttons = tkinter.Frame(frame)
        buttons.grid(row=len(labels) + 2, column=0, columnspan=2, sticky="e", pady=(10, 0))
        tkinter.Button(buttons, text="OK", width=10, command=ok).pack(side="left", padx=4)
        tkinter.Button(buttons, text="Cancel", width=10, command=cancel).pack(side="left")
        root.bind("<Return>", ok)
        root.bind("<KP_Enter>", ok)
        root.bind("<Escape>", cancel)
        root.protocol("WM_DELETE_WINDOW", cancel)
        root.attributes("-topmost", True)
        root.lift()
        root.focus_force()
        if entries:
            entries[0].focus_set()
        if ready is not None:
            ready(root, entries[0] if entries else None)
        _run(root)
    except tkinter.TclError as exc:
        raise CredentialError(NO_WINDOW) from exc
    return result[0] if result else None


def activate(root: Any, entry: Any = None) -> None:
    """Bring a window that exists to the front with the keyboard focus in entry (stage 3 card C6, M5, N4): on macOS
    by Tk's own calls only (no osascript, so no Automation consent), elsewhere nothing more than _dialog does."""
    if sys.platform != "darwin":
        return
    import tkinter

    root.lift()
    root.attributes("-topmost", True)
    try:
        root.tk.call("::tk::unsupported::MacWindowStyle", "style", root, "moveableModal", "none")
    except tkinter.TclError:
        pass
    root.after(100, lambda: (root.focus_force(), entry.focus_set() if entry is not None else None))


def ask_new_passphrase() -> str | None:
    """A new vault passphrase typed twice; None when the person cancels."""
    values = _dialog(
        "New vault passphrase",
        f"Choose a vault recovery passphrase of at least {MIN_PASSPHRASE_LENGTH} characters and "
        "type it twice. Keep it safe outside this computer: there is no reset, and losing it "
        "loses everything in the vault.",
        ["Passphrase", "Repeat passphrase"],
        lambda values: check_new_passphrase(values[0], values[1]),
        clear_on_error=True,
    )
    return None if values is None else values[0]


def ask_secrets(
    title: str, fields: list[str], need_passphrase: bool
) -> tuple[dict[str, str], str | None] | None:
    """(values by field, vault passphrase or None) from one window; None when cancelled.
    The passphrase field is shown only when need_passphrase."""
    labels = list(fields) + (["Vault passphrase"] if need_passphrase else [])

    def split(values: list[str]) -> tuple[dict[str, str], str | None]:
        secrets = {field: clean_secret(value) for field, value in zip(fields, values)}
        return secrets, (values[len(fields)] if need_passphrase else None)

    def validate(values: list[str]) -> str | None:
        secrets, passphrase = split(values)
        problem = check_secret_values(secrets, fields)
        if problem is None and need_passphrase:
            problem = check_passphrase_given(passphrase)
        return problem

    intro = "Paste or type each value. Nothing you enter is shown or printed."
    if need_passphrase:
        intro += " The vault is locked, so its passphrase is needed too."
    values = _dialog(title, intro, labels, validate)
    return None if values is None else split(values)


def check_words_stored(ticked: bool) -> str | None:
    """The problem with closing the recovery-words window, or None once the box is ticked."""
    if not ticked:
        return "Tick the box once the words are written down and stored safely."
    return None


def show_recovery_words(words: list[str]) -> bool:
    """Show the recovery words once, in a local window only: hidden behind the mask until
    "Show words" is pressed, never printed or returned. True only when the person ticks
    "I have stored these words" and presses OK; False on Cancel, Esc or close."""
    tkinter, root = _tk()
    confirmed: list[bool] = []
    answered: list[bool] = []  # the first answer stands (_close)
    try:
        root.title("Recovery words")
        root.resizable(False, False)
        frame = tkinter.Frame(root, padx=16, pady=12)
        frame.pack(fill="both", expand=True)
        tkinter.Label(
            frame,
            text="These 24 words are the only way back to your secrets if every computer is lost. "
            "Write them down in order and keep them somewhere safe, away from this computer. "
            "They are shown here once and never in the chat.",
            justify="left", wraplength=440,
        ).grid(row=0, column=0, columnspan=4, sticky="w", pady=(0, 8))
        labels = []
        for index in range(len(words)):
            label = tkinter.Label(frame, text=f"{index + 1:2d}. {MASK * 6}", font=("Courier", 11),
                                  anchor="w", width=16)
            label.grid(row=1 + index // 4, column=index % 4, sticky="w", padx=4, pady=1)
            labels.append(label)
        rows = 1 + (len(words) + 3) // 4
        shown = [False]
        ticked = tkinter.BooleanVar(master=root, value=False)
        message = tkinter.Label(frame, text="", fg="#b00020", justify="left", wraplength=440)
        buttons = tkinter.Frame(frame)

        def toggle() -> None:
            shown[0] = not shown[0]
            for index, (label, word) in enumerate(zip(labels, words)):
                label.configure(text=f"{index + 1:2d}. {word if shown[0] else MASK * 6}")
            show_button.configure(text="Hide words" if shown[0] else "Show words")

        def changed() -> None:
            ok_button.configure(state="normal" if ticked.get() else "disabled")

        def ok(_event=None) -> None:
            if answered:
                return
            problem = check_words_stored(ticked.get())
            if problem:
                message.configure(text=problem)
                return
            answered.append(True)
            confirmed.append(True)
            _close(root)

        def cancel(_event=None) -> None:
            if answered:
                return
            answered.append(True)
            _close(root)

        tkinter.Checkbutton(frame, text="I have stored these words", variable=ticked,
                            command=changed).grid(row=rows, column=0, columnspan=4, sticky="w", pady=(8, 0))
        message.grid(row=rows + 1, column=0, columnspan=4, sticky="w")
        buttons.grid(row=rows + 2, column=0, columnspan=4, sticky="e", pady=(10, 0))
        show_button = tkinter.Button(buttons, text="Show words", width=12, command=toggle)
        show_button.pack(side="left", padx=4)
        ok_button = tkinter.Button(buttons, text="OK", width=10, command=ok, state="disabled")
        ok_button.pack(side="left", padx=4)
        tkinter.Button(buttons, text="Cancel", width=10, command=cancel).pack(side="left")
        root.bind("<Escape>", cancel)
        root.protocol("WM_DELETE_WINDOW", cancel)
        root.attributes("-topmost", True)
        root.lift()
        root.focus_force()
        _run(root)
    except tkinter.TclError as exc:
        raise CredentialError(NO_WINDOW) from exc
    return bool(confirmed)


STILL_OPEN_POLL_MS = 2000  # how often an open words window asks whether it still stands for its request
COMPARE_WORDS = ("Compare these four words with the words on the other computer's screen. "
                 "They are shown only here, never in the chat.")


def show_words(title: str, words: list[str], intro: str = COMPARE_WORDS, compare: bool = True,
               still_open: Callable[[], bool] | None = None) -> bool:
    """Show the enrolment words on this screen only: never printed, logged or returned. The title,
    which names the login and the computer being enrolled (enrol.identity_lines), is also shown as
    the window's first line, since a title bar may cut it short. True
    when the person presses "They match" after comparing them with the other computer's words;
    False on "They differ", Esc or close. With compare False (the new computer, whose person sends
    the words on by hand) there is one button, "Done", and the result is True. still_open, when
    given, is asked every 2 seconds whether the window still stands for the one request it was
    opened for; once it says False the window closes and the result is False, whatever was pressed
    (design credential-one-command-join.md 10, finding 5: a newer request needs a fresh window)."""
    tkinter, root = _tk()
    matched: list[bool] = []
    answered: list[bool] = []  # the first answer stands (_close)
    closed: list[bool] = []
    try:
        root.title(title)
        root.resizable(False, False)
        frame = tkinter.Frame(root, padx=16, pady=12)
        frame.pack(fill="both", expand=True)
        tkinter.Label(frame, text=title, font=("TkDefaultFont", 11, "bold"), justify="left",
                      wraplength=420).pack(anchor="w", pady=(0, 6))
        tkinter.Label(frame, text=intro, justify="left", wraplength=420).pack(anchor="w", pady=(0, 8))
        tkinter.Label(frame, text="  ".join(words), font=("Courier", 14, "bold")).pack(pady=(0, 10))
        buttons = tkinter.Frame(frame)
        buttons.pack(anchor="e")

        timer: list = [None]  # the pending still_open check, cancelled before the window goes (no Tk after noise)

        def close_window() -> None:
            if timer[0] is not None:
                try:
                    root.after_cancel(timer[0])
                except tkinter.TclError:
                    pass
                timer[0] = None
            _close(root)

        def match(_event=None) -> None:
            if answered:
                return
            answered.append(True)
            matched.append(True)
            close_window()

        def differ(_event=None) -> None:
            if answered:
                return
            answered.append(True)
            close_window()

        if compare:
            tkinter.Button(buttons, text="They match", width=12, command=match).pack(side="left", padx=4)
            tkinter.Button(buttons, text="They differ", width=12, command=differ).pack(side="left")
        else:
            tkinter.Button(buttons, text="Done", width=12, command=match).pack(side="left")
        close = differ if compare else match
        if still_open is not None:
            def check() -> None:
                timer[0] = None  # this one has run
                if still_open():
                    timer[0] = root.after(STILL_OPEN_POLL_MS, check)
                else:
                    closed.append(True)
                    close_window()

            timer[0] = root.after(STILL_OPEN_POLL_MS, check)
        root.bind("<Escape>", close)
        root.protocol("WM_DELETE_WINDOW", close)
        root.attributes("-topmost", True)
        root.lift()
        root.focus_force()
        _run(root)
    except tkinter.TclError as exc:
        raise CredentialError(NO_WINDOW) from exc
    return bool(matched) and not closed


# The Allow window (card CARD-20261212-090217, C2): where a person's login was typed to approve their new computer.
ALLOW_TITLE = "Allow a computer into the team store?"
ALLOW_WORDS = ("Compare these four words with the four words on the new computer's screen (or the ones its person "
               "sends you). Press Allow only when all four are the same, in the same order.")
ALLOW_OWN = "No words this time: this request carries the keys your personal store just enrolled."
ALLOW_HINT = ("Allow becomes available once this window has the focus and you move the pointer over it, after a "
              "moment.")
ALLOW = "Allow"
REFUSE = "Refuse"
ALLOW_ARM_S = 1.5  # the pause after the focus came, before Allow can be pressed
ALLOW_POLL_MS = 200  # how often the window reads where the focus is


class AllowGate:
    """When Allow may be pressed: only while the window has the focus, after a pointer movement made since the focus
    came, and ALLOW_ARM_S after it came. Plain state, no Tk, so it is tested without a display. A window that is
    mapped but never focused is never armed; the click that brings a background window forward cannot arm it."""

    def __init__(self, clock: Callable[[], float] | None = None):
        import time
        self._clock = clock or time.monotonic
        self._focused = False
        self._focus_at: float | None = None
        self._moved = False

    def focus(self, has: bool) -> None:
        if has and not self._focused:
            self._focused, self._focus_at, self._moved = True, self._clock(), False
        elif not has:
            self.reset()

    def moved(self) -> None:
        if self._focused:
            self._moved = True

    def reset(self) -> None:
        self._focused, self._focus_at, self._moved = False, None, False

    @property
    def armed(self) -> bool:
        return (self._focused and self._moved and self._focus_at is not None
                and self._clock() - self._focus_at >= ALLOW_ARM_S)


NOTICE_TITLE = "Someone is ready to join"
OPEN = "Open"


def show_notice(text: str, still_open: Callable[[], bool] | None = None) -> None:
    """A small window before an Allow window that has waited for another person's computer: seen above other windows, never
    given the focus, and granting nothing. It returns once it is opened or closed; the Allow window, which is never on top,
    follows. still_open, once False, closes it."""
    tkinter, root = _tk()
    closed: list[bool] = []
    try:
        root.title(NOTICE_TITLE)
        root.resizable(False, False)
        frame = tkinter.Frame(root, padx=16, pady=12)
        frame.pack(fill="both", expand=True)
        tkinter.Label(frame, text=text, justify="left", wraplength=360).pack(anchor="w", pady=(0, 10))

        def close(_event=None) -> None:
            if not closed:
                closed.append(True)
                _close(root)

        def check() -> None:
            if closed:
                return
            if still_open():
                root.after(STILL_OPEN_POLL_MS, check)
            else:
                close()
        tkinter.Button(frame, text=OPEN, width=12, command=close).pack(anchor="e")
        if still_open is not None:
            root.after(STILL_OPEN_POLL_MS, check)
        root.protocol("WM_DELETE_WINDOW", close)
        root.attributes("-topmost", True)
        _run(root)
    except tkinter.TclError as exc:
        raise CredentialError(NO_WINDOW) from exc


CONNECT_TITLE = "Connect your own account?"
CONNECT_HINT = ("Connect becomes available once this window has the focus and you move the pointer over it, after a "
                "moment. Your browser then opens for the sign-in.")
CONNECT = "Connect"
NOT_NOW = "Not now"


def show_connect(name: str, account: str, disclosure: str) -> bool:
    """The one-line join's window before a sign-in: show_allow's own window and gate, with what connecting means. True only
    for Connect; Not now is the focused default."""
    return show_allow([f"Login: {name}", f"Your account: {account}", "", disclosure], None, None,
                      texts=(CONNECT_TITLE, CONNECT_HINT, NOT_NOW, CONNECT))


def show_allow(body: list[str], words: list[str] | None, note: str | None,
               still_open: Callable[[], bool] | None = None, texts: tuple[str, str, str, str] | None = None) -> bool:
    """One window: ALLOW_TITLE, the body lines (enrol.lines), then the words to compare (ALLOW_WORDS and the words)
    or the note, then ALLOW_HINT, Refuse (the focused default) and Allow (disabled until AllowGate arms it). Enter,
    Escape and the close box refuse; nothing on the keyboard reaches Allow. The window takes no forced focus. Every
    ALLOW_POLL_MS it reads the focus as a Tk path (tk.call("focus", "-displayof", ...), never focus_displayof) and
    counts focus on itself or any of its children; any error there disarms it and the reading goes on. A press of
    Allow reads the focus again the same way and presses nothing unless it is here; <FocusOut> disarms at once
    (review L1: a click that brings a window forward from behind another never presses it). still_open,
    when given, is asked every STILL_OPEN_POLL_MS: once False the window closes and the result is False. True only
    when Allow was pressed while enabled; nothing is printed, logged or returned beyond that. texts: another title,
    hint, refusing and allowing button (show_connect)."""
    title, hint, no, yes = texts or (ALLOW_TITLE, ALLOW_HINT, REFUSE, ALLOW)
    tkinter, root = _tk()
    gate = AllowGate()
    allowed: list[bool] = []
    closed: list[bool] = []
    timers: dict[str, object] = {}
    try:
        root.title(title)
        root.resizable(False, False)
        frame = tkinter.Frame(root, padx=16, pady=12)
        frame.pack(fill="both", expand=True)
        tkinter.Label(frame, text=title, font=("TkDefaultFont", 11, "bold"), justify="left",
                      wraplength=480).pack(anchor="w", pady=(0, 6))
        for line in body:
            tkinter.Label(frame, text=line, justify="left", wraplength=480).pack(anchor="w")
        if words is not None:
            tkinter.Label(frame, text=ALLOW_WORDS, justify="left", wraplength=480).pack(anchor="w", pady=(8, 4))
            tkinter.Label(frame, text="  ".join(words), font=("Courier", 14, "bold")).pack(pady=(0, 6))
        else:
            tkinter.Label(frame, text=note or "", justify="left", wraplength=480).pack(anchor="w", pady=(8, 4))
        tkinter.Label(frame, text=hint, justify="left", wraplength=480).pack(anchor="w", pady=(0, 8))
        buttons = tkinter.Frame(frame)
        buttons.pack(anchor="e")
        state = {"allow": "disabled"}

        def close_window() -> None:
            for name in list(timers):
                try:
                    root.after_cancel(timers.pop(name))
                except tkinter.TclError:
                    pass
            _close(root)

        def refuse(_event=None) -> None:
            closed.append(True)
            close_window()

        def disarm(_event=None) -> None:
            gate.reset()
            try:
                set_allow("disabled")
            except Exception:  # noqa: BLE001
                state["allow"] = "disabled"

        def press_allow() -> None:
            if closed or state["allow"] != "normal" or not gate.armed:
                return
            try:  # the focus now, not as the last poll read it (review L1)
                path = str(root.tk.call("focus", "-displayof", root._w))
                here = path != "" and str(root.tk.call("winfo", "toplevel", path)) == root._w
            except Exception:  # noqa: BLE001 - an error is no focus
                here = False
            if not here:
                disarm()
                return
            allowed.append(True)
            closed.append(True)
            close_window()

        refuse_button = tkinter.Button(buttons, text=no, width=10, command=refuse, default="active")
        refuse_button.pack(side="left", padx=4)
        allow_button = tkinter.Button(buttons, text=yes, width=10, command=press_allow, state="disabled",
                                      takefocus=0)
        allow_button.pack(side="left")

        def set_allow(value: str) -> None:
            if state["allow"] != value:
                state["allow"] = value
                allow_button.config(state=value)

        def poll() -> None:
            timers.pop("poll", None)
            try:
                path = str(root.tk.call("focus", "-displayof", root._w))
                gate.focus(path != "" and str(root.tk.call("winfo", "toplevel", path)) == root._w)
                set_allow("normal" if gate.armed else "disabled")
            except Exception:  # noqa: BLE001 - any error disarms; the loop goes on while the window stands
                disarm()
            finally:
                if not closed:
                    timers["poll"] = root.after(ALLOW_POLL_MS, poll)

        def unmapped(event=None) -> None:
            if event is not None and event.widget is root:
                gate.reset()
                set_allow("disabled")

        def visibility(event=None) -> None:
            if event is not None and event.widget is root and getattr(event, "state", None) != "VisibilityUnobscured":
                gate.reset()
                set_allow("disabled")

        def motion(_event=None) -> None:
            gate.moved()

        if still_open is not None:
            def check() -> None:
                timers.pop("still_open", None)
                if still_open():
                    timers["still_open"] = root.after(STILL_OPEN_POLL_MS, check)
                else:
                    allowed.clear()
                    refuse()

            timers["still_open"] = root.after(STILL_OPEN_POLL_MS, check)
        timers["poll"] = root.after(ALLOW_POLL_MS, poll)
        for key in ("<Return>", "<KP_Enter>", "<Escape>"):
            root.bind(key, refuse)
        root.bind("<Unmap>", unmapped)
        root.bind("<Visibility>", visibility)
        root.bind("<Motion>", motion)
        root.bind("<FocusOut>", disarm)  # only ever disarms; arming is the poll's alone
        root.protocol("WM_DELETE_WINDOW", refuse)
        refuse_button.focus_set()
        _run(root)
    except tkinter.TclError as exc:
        raise CredentialError(NO_WINDOW) from exc
    return bool(allowed)
