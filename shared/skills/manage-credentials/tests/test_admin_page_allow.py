"""Card CARD-20261212-090217 (stage 2a), slice S3: the admin page's Allow (C9). The command's allow hook opens an
ALLOW window in the host with the window body and the words or the note; the page shows the text with no button
and cannot answer it; a window that cannot open ends the job no-window; the host window reads the focus as a Tk
path, never through focus_displayof(). With the skill text and the release note of the interim path (T29). Fake
hosts, no window is shown; every name and word is fictional."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import contextlib
import io
import re
import sys
import threading
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
SCRIPTS = SKILL / "scripts"
BRAIN = SKILL.parents[2]
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(HERE))

import admin_page_fixtures as fx  # noqa: E402
import secret_window  # noqa: E402
import test_secret_window as harness  # noqa: E402 (the fake Tk root of show_allow's tests, review M2)
from admin_page import codes, forms, jobs, windows  # noqa: E402
from admin_page.codes import Refused  # noqa: E402

JOB = fx.schema("job.json")
BODY = ["Person: fictional-bob (not an administrator)", "Their computers in the team store now: desk",
        "New computer: lap", "Team store: example-org/brain-team-secrets",
        "It will read everything fictional-bob can read: ops; 0 credential(s) shared with them directly",
        "Request 0123456789abcdef, valid for 9 more minute(s)"]
WORDS = ["xylophone", "yonder", "zealous", "quaver"]
PAGE_TEXT = "Answer Allow or Refuse in the window on this computer."
RELEASE_NOTE = BRAIN / "memory" / "projects" / "brain-development" / "release-notes" / "unreleased" / \
    "allow-window-replaces-the-typed-login.md"


def runner_for(main, host=None):
    return jobs.Runner(main=main, host=host if host is not None else fx.FakeHost(), poll=0.01)


def quiet():
    stack = contextlib.ExitStack()
    stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
    stack.enter_context(contextlib.redirect_stderr(io.StringIO()))
    return stack


class PageAllowTest(unittest.TestCase):
    def run_allow(self, words, note, form="invite", argv=("invite",)):
        got, host = {}, fx.FakeHost()

        def main(argv, allow, **h):
            got["answer"] = allow(list(BODY), words, note)
            return 0
        runner = runner_for(main, host)
        job = runner.start(form, list(argv), {})
        fx.wait_for(lambda: runner.get(job["id"])["state"] == "needs-input")
        waiting = runner.get(job["id"])
        self.assertEqual((waiting["prompt"]["kind"], waiting["prompt"]["text"]), ("allow", PAGE_TEXT))
        for word in WORDS:
            self.assertNotIn(word, str(waiting))  # the words are shown on this computer only
        with self.assertRaises(Refused):  # the page offers no button: it cannot answer an allow
            runner.answer(job["id"], waiting["prompt"]["id"], "approve")
        request = host.requests[0]
        request.resolve(True)  # the host window's Allow
        done = runner.join(job["id"], 10)
        self.assertIs(got["answer"], True)
        self.assertEqual(fx.validate(done, JOB), [])
        return request, done

    def test_page_add_computer_and_invite_use_the_allow_kind_and_host_window(self):  # T17, E16, E18
        self.assertEqual(forms.get("add-computer").hooks, ("display", "allow"))
        self.assertEqual(forms.get("enrol-approve").hooks, ("display", "allow"))
        self.assertEqual(forms.get("enrol-approve-team").hooks, ("display", "allow"))
        self.assertEqual(forms.get("invite").hooks, ("display", "allow", "event"))
        self.assertIn("allow", codes.LIFECYCLE)
        self.assertEqual(windows.ALLOW, "allow")

        request, done = self.run_allow(WORDS, None)  # E18: words in the one Allow window
        self.assertEqual((request.kind, request.title), (windows.ALLOW, secret_window.ALLOW_TITLE))
        self.assertEqual(request.items, [*BODY, "", *WORDS])
        self.assertEqual([c["code"] for c in done["codes"]], ["started", "window-open", "allow", "finished"])
        self.assertNotIn("prompt", [c["code"] for c in done["codes"]])  # no confirm prompt was ever emitted

        request, _done = self.run_allow(None, secret_window.ALLOW_OWN, "add-computer", ("add-computer",))  # E16
        self.assertEqual(request.items, [*BODY, secret_window.ALLOW_OWN])

        source = (SCRIPTS / "admin_page" / "windows.py").read_text("utf-8")
        allow_source = source[source.index("def _allow"):]
        self.assertIn('tk.call("focus", "-displayof"', allow_source)
        self.assertIn('"winfo", "toplevel"', allow_source)  # card 7242de675ce6066d: the toplevel of the focus path
        self.assertIn("AllowGate", allow_source)
        self.assertNotIn("focus_displayof", source)
        self.assertNotIn("<FocusIn>", source)
        self.assertIn("<FocusOut>", allow_source)  # review L1: it only disarms (HostAllowTest)
        for event in ("<Unmap>", "<Visibility>", "<Motion>"):
            self.assertIn(event, allow_source)

    def test_no_window_ends_allow_as_no_window(self):  # T18, E17
        got, host = {}, fx.FakeHost(shown=False)

        def main(argv, allow, **h):
            got["answer"] = allow(list(BODY), None, secret_window.ALLOW_OWN)
            return 0
        runner = runner_for(main, host)
        job = runner.start("add-computer", ["add-computer"], {})
        fx.wait_for(lambda: host.requests)
        self.assertEqual(host.requests[0].kind, windows.ALLOW)
        host.requests[0].fail(windows.NoWindow())
        with quiet():
            done = runner.join(job["id"], 10)
        self.assertEqual(got, {})  # allow never returned: nothing enrolled
        self.assertEqual(done["state"], "failed")
        self.assertEqual(done["codes"][-1], {"code": "no-window", "reason": "no-window"})
        self.assertNotIn("allow", [c["code"] for c in done["codes"]])

        script = (SCRIPTS / "admin_page" / "static" / "jobs.js").read_text("utf-8")
        self.assertIn('prompt.kind === "allow"', script)
        self.assertRegex(script, r'const WORDS = [^;]*"allow"')
        branch = script[script.index('prompt.kind === "allow"'):][:400]
        self.assertNotIn("Approve", branch.split("}")[0])  # the allow branch renders the text alone


class PageAllowStillOpenTest(unittest.TestCase):
    """Review L6: the allow hook takes still_open; once it says False the job closes the host window and the hook
    answers False, as show_words does on the terminal."""

    def run_still_open(self, answers):
        got, host, asked = {}, fx.FakeHost(), []

        def still_open():
            asked.append(True)
            return answers()

        def main(argv, allow, **h):
            got["answer"] = allow(list(BODY), WORDS, None, still_open=still_open)
            return 0
        runner = jobs.Runner(main=main, host=host, poll=0.01, still_open_every=0.01)
        job = runner.start("invite", ["invite"], {})
        fx.wait_for(lambda: runner.get(job["id"])["state"] == "needs-input")
        return runner, job, host, got, asked

    def test_a_replaced_request_closes_the_allow_window(self):
        replaced = threading.Event()
        runner, job, host, got, asked = self.run_still_open(lambda: not replaced.is_set())
        fx.wait_for(lambda: asked)
        self.assertFalse(host.requests[0].closed)  # still the request it was opened for
        replaced.set()
        done = runner.join(job["id"], 10)
        self.assertIs(got["answer"], False)
        self.assertTrue(host.requests[0].closed)
        self.assertEqual(done["state"], "done")
        self.assertEqual(fx.validate(done, JOB), [])

    def test_allow_still_answers_while_the_request_stands(self):
        runner, job, host, got, asked = self.run_still_open(lambda: True)
        fx.wait_for(lambda: len(asked) >= 2)
        host.requests[0].resolve(True)
        runner.join(job["id"], 10)
        self.assertIs(got["answer"], True)


class HostAllowTest(unittest.TestCase):
    """Review M2: TkBackend._allow, the admin page's copy of show_allow, driven on show_allow's fake Tk root
    (tests/test_secret_window.py AllowRoot and AllowWidget) and resolving a real windows.Pending. No window is shown;
    every name and word is fictional."""

    def setUp(self):
        harness.AllowWidget.made = []
        self.windows, self.clock = [], harness.FakeClock()
        module = types.ModuleType("tkinter")
        module.TclError = type("TclError", (Exception,), {})
        module.Frame = module.Label = module.Button = harness.AllowWidget

        def toplevel(_parent=None, **_):
            window = harness.AllowRoot()
            self.windows.append(window)
            return window
        module.Toplevel = toplevel
        self.tkinter = module
        real_gate = secret_window.AllowGate
        gate = mock.patch.object(secret_window, "AllowGate", lambda clock=None: real_gate(clock=self.clock))
        gate.start()
        self.addCleanup(gate.stop)
        self.backend = windows.TkBackend()
        self.backend.tk, self.backend.root = module, object()

    def open(self, words=WORDS, note=None):
        items = [*BODY, *(["", *words] if words else [note or ""])]
        pending = windows.Pending(windows.Host(self.backend), windows.ALLOW, secret_window.ALLOW_TITLE, items)
        self.backend.open(pending)
        return pending, self.windows[-1]

    # the verbs, as in test_secret_window.ShowAllowTest
    def button(self, text):
        return next(w for w in harness.AllowWidget.made if w.kwargs.get("text") == text and "command" in w.kwargs)

    def click(self, text):
        widget = self.button(text)
        widget.clicks.append(widget.kwargs.get("state", "normal"))
        if widget.kwargs.get("state", "normal") != "disabled":
            widget.kwargs["command"]()

    def allow_state(self):
        return self.button(secret_window.ALLOW).kwargs.get("state")

    def poll(self, window):
        for timer, (_ms, callback) in list(window.pending.items()):
            if timer in window.pending:
                del window.pending[timer]
                callback()

    def fire(self, window, sequence, **event):
        callback = window.binds.get(sequence)
        self.assertIsNotNone(callback, sequence)
        callback(types.SimpleNamespace(widget=window, **event))

    def child(self):
        return self.button(secret_window.REFUSE)._w

    def arm(self, window):
        window.focus_path = self.child()  # the default button: a child of the window
        self.poll(window)
        self.fire(window, "<Motion>")
        self.clock.now += secret_window.ALLOW_ARM_S + 0.1
        self.poll(window)
        self.assertEqual(self.allow_state(), "normal")

    def common(self, window):
        refuse, allow = self.button(secret_window.REFUSE), self.button(secret_window.ALLOW)
        self.assertEqual(refuse.kwargs.get("default"), "active")
        self.assertTrue(refuse.focused)
        self.assertEqual(allow.kwargs.get("takefocus"), 0)
        self.assertEqual(window.forbidden, [])  # no -topmost, lift, focus_force or focus_displayof
        self.assertNotIn("<FocusIn>", window.binds)
        for key in ("<Return>", "<KP_Enter>", "<Escape>", "<Unmap>", "<Visibility>", "<Motion>", "<FocusOut>"):
            self.assertIn(key, window.binds)

    def test_return_escape_and_close_refuse(self):
        for action in ("<Return>", "<KP_Enter>", "<Escape>", "close"):
            with self.subTest(action=action):
                harness.AllowWidget.made = []
                pending, window = self.open()
                self.arm(window)  # even armed, the keyboard and the close box only refuse
                if action == "close":
                    window.protocols["WM_DELETE_WINDOW"]()
                else:
                    self.fire(window, action)
                self.assertTrue(pending.done)
                self.assertIs(pending.take(), False)
                self.assertEqual(window.pending, {})  # the poll stopped
                self.common(window)

    def test_allow_with_focus_on_a_child_after_motion_and_pause(self):
        pending, window = self.open(words=None, note=secret_window.ALLOW_OWN)
        self.click(secret_window.ALLOW)  # disabled at first: the click is ignored
        self.assertFalse(pending.done)
        self.arm(window)
        self.click(secret_window.ALLOW)
        self.assertIs(pending.take(), True)
        self.assertEqual(window.pending, {})
        self.assertIn("after_cancel", [event[0] for event in window.events])
        self.common(window)

    def test_no_focus_focus_elsewhere_unmap_and_obscured_never_allow(self):
        def no_focus(window):
            window.focus_path = ""
            self.poll(window)
            self.fire(window, "<Motion>")
            self.clock.now += secret_window.ALLOW_ARM_S + 1
            self.poll(window)

        def focus_elsewhere(window):
            self.arm(window)
            window.focus_path = ".!toplevel2"
            self.poll(window)

        def unmapped(window):
            self.arm(window)
            self.fire(window, "<Unmap>")

        def obscured(window):
            self.arm(window)
            self.fire(window, "<Visibility>", state="VisibilityPartiallyObscured")

        def focus_out(window):  # review L1
            self.arm(window)
            self.fire(window, "<FocusOut>")
            self.poll(window)  # focus back: the pause and the movement start again

        def gone_since_the_poll(window):  # review L1: the click reads the focus itself
            self.arm(window)
            window.focus_path = ".!toplevel2"

        for script in (no_focus, focus_elsewhere, unmapped, obscured, focus_out, gone_since_the_poll):
            with self.subTest(case=script.__name__):
                harness.AllowWidget.made = []
                pending, window = self.open()
                script(window)
                self.click(secret_window.ALLOW)
                self.assertFalse(pending.done)
                self.assertEqual(self.allow_state(), "disabled")
                self.common(window)

    def test_a_poll_error_disarms_and_the_poll_goes_on(self):
        pending, window = self.open()
        self.arm(window)
        window.focus_error = self.tkinter.TclError("bad window path name")
        self.poll(window)
        self.assertEqual(self.allow_state(), "disabled")
        self.click(secret_window.ALLOW)
        self.assertFalse(pending.done)
        window.focus_error = None
        before = window.tk.focus_calls
        self.poll(window)
        self.clock.now += secret_window.ALLOW_ARM_S + 1
        self.poll(window)
        self.assertEqual(window.tk.focus_calls, before + 2)  # the loop went on after the raise
        self.assertEqual(self.allow_state(), "disabled")  # no fresh movement: it has to arm afresh
        self.fire(window, "<Motion>")
        self.clock.now += secret_window.ALLOW_ARM_S + 0.1
        self.poll(window)
        self.click(secret_window.ALLOW)
        self.assertIs(pending.take(), True)

    def test_closing_from_the_job_stops_the_poll(self):
        pending, window = self.open()
        self.backend.close(pending)
        self.assertEqual(window.pending, {})
        self.assertIn("destroy", [event[0] for event in window.events])
        self.assertIsNone(pending.handle)


def no_stage_2b_words(case, name, text):
    """T29: the interim path only; nothing of stage 2b (brain-vault allow, a tray Allow item, vouch)."""
    case.assertNotIn("brain-vault allow", text, name)
    case.assertNotIn("vouch", text.lower(), name)
    case.assertIsNone(re.search(r"tray[^.\n]{0,40}\bAllow\b", text), name)


class SkillTextTest(unittest.TestCase):
    def test_skill_text_describes_the_interim_path_not_one_click(self):  # T29
        skill = (SKILL / "SKILL.md").read_text("utf-8")
        self.assertRegex(skill, r"(?m)^\s*version:\s*[\"']?2\.([3-9]|[1-9][0-9])\.[0-9]+")  # 2.3.0 or later in the 2.x line
        no_stage_2b_words(self, "SKILL.md", skill)
        self.assertIn("brain-vault add-computer --forget", skill)
        self.assertIn("Refuse, Enter, Escape or closing the window enrols nothing", skill)
        self.assertIn("--join", skill)
        interim = skill[skill.index("A colleague's second computer (until stage 2b)"):][:900]
        for part in ("brain-vault add-computer", "brain-vault invite --login", "Allow", "stage 2b", "--forget"):
            self.assertIn(part, interim)

    # The release note is in the memory layer, which tests/run_all.py never copies into its throwaway brain (plan
    # R24): this half runs only where the note is present, and says so where it is not.
    @unittest.skipUnless(RELEASE_NOTE.exists(), "no memory folder in the throwaway brain (run_all, plan R24)")
    def test_release_note_describes_the_interim_path_not_one_click(self):  # T29
        note = RELEASE_NOTE.read_text("utf-8")
        no_stage_2b_words(self, RELEASE_NOTE.name, note)
        self.assertIn("One click for a colleague's second computer comes with the next version.", note)


if __name__ == "__main__":
    unittest.main()
