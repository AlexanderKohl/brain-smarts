"""Opens the named windows one after the other as the vault does, closes each by a timer, then works on without
handling window events, as a join does. Only invented words. See README.md."""
import sys
import time
import tkinter

sys.path.insert(0, "shared/skills/manage-credentials/scripts")
kinds = sys.argv[1].split("+")
opened = [0]
real_loop = tkinter.Tk.mainloop


def loop(self, n=0):
    opened[0] += 1
    last = opened[0] == len(kinds)
    if last:
        print("OPEN", flush=True)
    self.after(6000 if last else 1500, lambda: self.tk.call(self.protocol("WM_DELETE_WINDOW")))
    real_loop(self, n)


tkinter.Tk.mainloop = loop
import secret_window as windows  # noqa: E402

FOUR = ["alpha", "bravo", "charlie", "delta"]
SHOW = {
    "allow": lambda: windows.show_allow(["A line about the person", "Another line"], FOUR, None),
    "connect": lambda: windows.show_connect("Google", "person@example.com", "What connecting means, in a few lines. " * 6),
    "compare": lambda: windows.show_words("Enrolment words", FOUR, still_open=lambda: True),
    "dialog": lambda: windows._dialog("A masked field", "Type it", ["Value"], lambda values: None),
    "notice": lambda: windows.show_notice("A computer is ready to join. Open the window here."),
    "recovery": lambda: windows.show_recovery_words([f"word{number}" for number in range(24)]),
    "words": lambda: windows.show_words("Enrolment words", FOUR, "Send these four words", False),
}
for index, kind in enumerate(kinds):
    if index:
        time.sleep(4)
    SHOW[kind]()
print("RETURNED", flush=True)
time.sleep(5)
