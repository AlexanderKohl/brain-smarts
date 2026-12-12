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
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
SCRIPTS = SKILL / "scripts"
BRAIN = SKILL.parents[2]
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(HERE))

import admin_page_fixtures as fx  # noqa: E402
import secret_window  # noqa: E402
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
        self.assertNotIn("<FocusOut>", source)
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


def no_stage_2b_words(case, name, text):
    """T29: the interim path only; nothing of stage 2b (brain-vault allow, a tray Allow item, vouch)."""
    case.assertNotIn("brain-vault allow", text, name)
    case.assertNotIn("vouch", text.lower(), name)
    case.assertIsNone(re.search(r"tray[^.\n]{0,40}\bAllow\b", text), name)


class SkillTextTest(unittest.TestCase):
    def test_skill_text_describes_the_interim_path_not_one_click(self):  # T29
        skill = (SKILL / "SKILL.md").read_text("utf-8")
        self.assertRegex(skill, r"(?m)^\s*version:\s*[\"']?2\.3\.0")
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
