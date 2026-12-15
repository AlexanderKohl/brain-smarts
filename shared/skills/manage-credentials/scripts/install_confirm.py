"""The confirmation window of an install or a go-back (design credential-admin-stage-4.md, section 2
step 2, decision 3a and section 4; packet 4C).

ask(offer) -> bool opens a small tkinter window, made by the installed code, that shows what would be
installed: the version, the commit, its author and date, and the files changed since the installed
version (a count and the first CHANGED_SHOWN names, in the alphabetical order install/source gives).
The owner types the version number to accept; the Install button is enabled only while the typed text
is exactly that version. Closing the window, Cancel, Escape, other text, a version that is not
plain digits and dots, or a window that cannot be made: False, and nothing is installed.

offer is install/source.Offer or any object with version, commit, author, date and changed_files. The
keyword verb and note serve the go-back (start.py rollback): verb "Go back", and note the warning that
a newer version may have written store records the older one refuses (agent_update.hint's case).
window= replaces the tkinter window in tests: called with (title, text, version, verb), it returns the
typed text or None.

Off Windows (stage 3 card C7) the Tk window runs in a child process of the installer, this very file with
--window (main), started through install/layout.spawn with the scrubbed environment (no TCL_*, TK_*, DYLD_* or
PYTHON* of a caller reaches Tcl), and its answer is read from stdout as one word of a fixed set. When the child
cannot make a window (exit 3, CONF03), aborts, or answers outside the set, the same function shows the native
dialog (osascript, `tell me to activate`, no System Events, the text as arguments). A window that could not be
shown at all is "none", which start.py install --ask-now says last (CONF04), never a silent Later.

Standard library only (tkinter); no credential is shown, typed or kept here."""
from __future__ import annotations

import os
import re
import sys
from pathlib import Path
from typing import Any, Callable

CHANGED_SHOWN = 20
_VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")  # fullmatch: no trailing newline


def accepted(typed: str | None, version: str) -> bool:
    """True only when the typed text, without surrounding spaces, is exactly the version."""
    return isinstance(typed, str) and bool(_VERSION.fullmatch(version or "")) and typed.strip() == version


def summary(offer: Any, *, note: str = "") -> str:
    """The text the window shows: version, commit, author, date, changed files; then the note."""
    changed = list(getattr(offer, "changed_files", ()) or ())
    lines = [f"Credential skill {offer.version}",
             f"Commit: {getattr(offer, 'commit', '') or 'unknown'}",
             f"Author: {getattr(offer, 'author', '') or 'unknown'}",
             f"Date: {getattr(offer, 'date', '') or 'unknown'}",
             f"Files changed since the installed version: {len(changed)}"]
    lines += [f"  {name}" for name in changed[:CHANGED_SHOWN]]
    if len(changed) > CHANGED_SHOWN:
        lines.append(f"  and {len(changed) - CHANGED_SHOWN} more")
    if note:
        lines += ["", note]
    return "\n".join(lines)


def _tk_window(title: str, text: str, version: str, verb: str) -> str | None:
    """The tkinter window; the typed text when the owner pressed the button, else None."""
    import tkinter as tk

    result: dict[str, str | None] = {"typed": None}
    root = tk.Tk()
    root.title(title)
    root.resizable(False, False)
    root.attributes("-topmost", True)
    frame = tk.Frame(root, padx=16, pady=16)
    frame.pack(fill="both", expand=True)
    tk.Label(frame, text=text, justify="left", anchor="w", font=("Consolas", 9)).pack(fill="x")
    tk.Label(frame, text=f"\nType {version} to {verb.lower()} it:", justify="left", anchor="w").pack(fill="x")
    typed = tk.StringVar(master=root)
    entry = tk.Entry(frame, textvariable=typed, width=24)
    entry.pack(anchor="w", pady=(4, 12))
    buttons = tk.Frame(frame)
    buttons.pack(anchor="e")

    def confirm(_event: Any = None) -> None:
        if accepted(typed.get(), version):
            result["typed"] = typed.get()
            root.destroy()

    def cancel(_event: Any = None) -> None:
        result["typed"] = None
        root.destroy()

    button = tk.Button(buttons, text=verb, width=12, command=confirm, state="disabled")
    button.pack(side="left", padx=(0, 8))
    tk.Button(buttons, text="Cancel", width=12, command=cancel).pack(side="left")
    typed.trace_add("write", lambda *_: button.configure(
        state="normal" if accepted(typed.get(), version) else "disabled"))
    root.bind("<Return>", confirm)
    root.bind("<Escape>", cancel)
    root.protocol("WM_DELETE_WINDOW", cancel)
    root.after(100, lambda: (root.lift(), root.focus_force(), entry.focus_set()))
    root.mainloop()
    return result["typed"]


def ask(offer: Any, *, verb: str = "Install", note: str = "",
        window: Callable[[str, str, str, str], str | None] | None = None) -> bool:
    """True only when the owner typed the offered version and pressed the button; never raises."""
    version = str(getattr(offer, "version", "") or "")
    if not _VERSION.fullmatch(version):
        return False
    title = f"{verb} credential skill {version}"
    if window is None and os.name != "nt":
        return _mac_typed(title, summary(offer, note=note), version, verb)
    try:
        typed = (window or _tk_window)(title, summary(offer, note=note), version, verb)
    except Exception:  # noqa: BLE001 - no window, no confirmation
        return False
    return accepted(typed, version)


# -- 2.3.0: the update window (review 3, H1: the installer's own window, so no flag can skip a person) ---------------
LATER = "Later: the owner is asked again tomorrow"  # the last line start.py prints for Later; agent_update reads it
NOT_SHOWN_START = "No window could be shown ("  # CONF04's start: the last line start.py prints for "none" (N4)


def _tk_now(title: str, text: str) -> str | None:
    """Install now / Later, Later the default and the answer to Escape, Return and closing; None when no
    window could be made."""
    import tkinter as tk

    result: dict[str, str] = {"answer": "later"}
    root = tk.Tk()
    root.title(title)
    root.resizable(False, False)
    root.attributes("-topmost", True)
    frame = tk.Frame(root, padx=16, pady=16)
    frame.pack(fill="both", expand=True)
    tk.Label(frame, text=text, justify="left", anchor="w", font=("Consolas", 9)).pack(fill="x")
    tk.Label(frame, text="\nInstall it now? Later asks again tomorrow.", justify="left", anchor="w").pack(fill="x")
    buttons = tk.Frame(frame)
    buttons.pack(anchor="e", pady=(12, 0))

    def answer(value: str) -> None:
        result["answer"] = value
        root.destroy()

    tk.Button(buttons, text="Install now", width=12, takefocus=0, command=lambda: answer("install")).pack(
        side="left", padx=(0, 8))
    later = tk.Button(buttons, text="Later", width=12, command=lambda: answer("later"))
    later.pack(side="left")
    for key in ("<Return>", "<Escape>"):
        root.bind(key, lambda _event: answer("later"))
    root.protocol("WM_DELETE_WINDOW", lambda: answer("later"))
    root.after(100, lambda: (root.lift(), later.focus_set()))
    root.mainloop()
    return result["answer"]


def ask_now(offer: Any, *, window: Callable[[str, str], str | None] | None = None) -> str:
    """The update window: "install" only when the owner pressed Install now; "later" for Later, Escape, Return
    or closing; "none" when no window could be shown or the offer is not a plain version. Never raises."""
    version = str(getattr(offer, "version", "") or "")
    if not _VERSION.fullmatch(version):
        return "none"
    if window is None and os.name != "nt":
        return _mac_now(f"Credential skill {version} is ready", summary(offer), version)
    try:
        answer = (window or _tk_now)(f"Credential skill {version} is ready", summary(offer))
    except Exception:  # noqa: BLE001 - no window: neither an install nor a Later
        return "none"
    return answer if answer in ("install", "later") else "none"


# -- off Windows: the Tk child, then the native dialog (card C7) ------------------------------------------------------
OSASCRIPT = "/usr/bin/osascript"
NO_TK = 3  # the child's exit when Tk cannot make a window (CONF03)


def _spawn(argv: list[str], text: str) -> tuple[int | None, str, str]:
    """(exit code, stdout, stderr) of a child of this installer through layout.spawn: the scrubbed environment,
    no time limit (a person reads it), the text on stdin; (None, "", the reason) when it could not start."""
    from install import layout

    try:
        done = layout.spawn(argv, tools=False, input=text.encode("utf-8"), capture_output=True)
    except OSError as exc:
        return None, "", str(exc)
    decode = (lambda value: value.decode("utf-8", "replace") if isinstance(value, bytes) else (value or ""))
    return done.returncode, decode(done.stdout), decode(done.stderr)


def _tk_child(kind: str, title: str, text: str, version: str, verb: str) -> tuple[int | None, str, str]:
    from install import layout

    argv = [sys.executable, *layout.python_flags(), str(Path(__file__)), "--window", kind, title, version, verb]
    return _spawn(argv, text)


def _native(text: str, title: str, display: str, result: str,
            extra: tuple[str, ...] = ()) -> tuple[str | bool | None, str]:
    """The native dialog: (its one line of stdout, "") or (None for the cancel button, "") or (False, the reason)."""
    script = ["-e", "on run argv", "-e", "tell me to activate", "-e", display, "-e", f"return {result} of result",
              "-e", "end run"]
    code, out, err = _spawn([OSASCRIPT, *script, "--", text, title, *extra], "")
    if code == 0:
        return (out[:-1] if out.endswith("\n") else out), ""
    if code == 1 and "User canceled" in err:
        return None, ""
    lines = [line.strip() for line in err.splitlines() if line.strip()]
    return False, (lines[-1] if lines else f"osascript exit {code}")


def _mac_now(title: str, text: str, version: str) -> str:
    """Install now or Later off Windows: the Tk child, else the native dialog; "none" when neither was shown."""
    code, out, err = _tk_child("now", title, text, version, "Install")
    if code == 0 and out.strip() in ("install", "later"):
        return out.strip()
    display = ('display dialog (item 1 of argv) with title (item 2 of argv) buttons {"Later", "Install now"} '
               'default button "Later" cancel button "Later"')
    answer, reason = _native(text, title, display, "button returned")
    if answer is None or answer == "Later":
        return "later"
    if answer == "Install now":
        return "install"
    print(f"install_confirm: the native dialog was not shown: {reason or 'an answer outside its buttons'}",
          file=sys.stderr)
    return "none"


def _mac_typed(title: str, text: str, version: str, verb: str) -> bool:
    """The typed version off Windows: the Tk child's one line, else the native dialog's typed text, taken whole."""
    code, out, _err = _tk_child("typed", title, text, version, verb)
    if code == 0:
        return accepted(out[:-1] if out.endswith("\n") else out, version)
    display = ('display dialog (item 1 of argv) with title (item 2 of argv) default answer "" '
               'buttons {"Cancel", item 3 of argv} default button (item 3 of argv) cancel button "Cancel"')
    answer, _reason = _native(f"{text}\n\nType {version} to {verb.lower()} it:", title, display, "text returned",
                                   (verb,))
    return isinstance(answer, str) and accepted(answer, version)


def main(argv: list[str] | None = None) -> int:
    """--window now|typed <title> <version> <verb>: the Tk window in this process, the text read from stdin; the
    answer printed on stdout (install or later; the typed text, empty when cancelled), exit 0; exit 3 with one stderr
    line when Tk cannot make a window (CONF03)."""
    words = sys.argv[1:] if argv is None else list(argv)
    if len(words) != 5 or words[0] != "--window" or words[1] not in ("now", "typed"):
        print("usage: install_confirm.py --window now|typed <title> <version> <verb>", file=sys.stderr)
        return 2
    kind, title, version, verb = words[1:]
    text = sys.stdin.buffer.read().decode("utf-8", "replace")
    try:
        if kind == "now":
            answer = _tk_now(title, text) or "later"
        else:
            answer = _tk_window(title, text, version, verb) or ""
    except Exception as exc:  # noqa: BLE001 - ImportError, TclError: no window here; the caller shows the native one
        print(f"no Tk window could be made: {type(exc).__name__}: {exc}", file=sys.stderr)
        return NO_TK
    sys.stdout.buffer.write((answer + "\n").encode("utf-8"))
    sys.stdout.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
