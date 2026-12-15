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

Standard library only (tkinter); no credential is shown, typed or kept here."""
from __future__ import annotations

import re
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
    try:
        typed = (window or _tk_window)(title, summary(offer, note=note), version, verb)
    except Exception:  # noqa: BLE001 - no window, no confirmation
        return False
    return accepted(typed, version)


# -- 2.3.0: the update window (review 3, H1: the installer's own window, so no flag can skip a person) ---------------
LATER = "Later: the owner is asked again tomorrow"  # the last line start.py prints for Later; agent_update reads it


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
    try:
        answer = (window or _tk_now)(f"Credential skill {version} is ready", summary(offer))
    except Exception:  # noqa: BLE001 - no window: neither an install nor a Later
        return "none"
    return answer if answer in ("install", "later") else "none"
