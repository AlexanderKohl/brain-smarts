"""The running invite of the credential admin page shows as an overlay across the page in four stages, each
read from the job itself: 1 before the command has the invitation, 2 once it waits with the message given, 3
once the words window is open, 4 once the job has ended. Other jobs keep the panel at the bottom right. The
stages are taken from real jobs.Runner snapshots of a command that calls its hooks in invite's order; the
overlay's pure part (INVITE_STAGES in static/jobs.js) runs under Node, and without Node those tests are skipped
and say so."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import contextlib
import io
import json
import re
import shutil
import subprocess
import sys
import threading
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import admin_page_fixtures as fx  # noqa: E402
import brain_secrets  # noqa: E402
from admin_page import forms, jobs, server  # noqa: E402
from secret_store.errors import SecretStoreError  # noqa: E402

PAGE = SCRIPTS / "admin_page"
JOBS_JS = PAGE / "static" / "jobs.js"
NODE = shutil.which("node")
# Fictional invitation parameters, in the forms codes.check_event accepts.
INVITATION = {"login": "ann-example", "fingerprint": " ".join(["ab12"] * 16),
              "address": "https://github.com/example-team/example-store.git", "join": "0123456789abcdef",
              "expect": "2.5.0:" + "cd" * 32}
INVITATION["command"] = (f"brain-vault join --login {INVITATION['login']} --team {INVITATION['address']} "
                         f"--team-fingerprint {'ab12' * 16} --join {INVITATION['join']}")


def stages_block() -> str:
    text = JOBS_JS.read_text("utf-8")
    block = text.split("// INVITE_STAGES: start")[1].split("// INVITE_STAGES: end")[0]
    return block[block.index("const INVITE_STAGES"):]  # the marker's comment line is left out


def active() -> list:
    page = (PAGE / "static" / "page.js").read_text("utf-8")
    return json.loads(re.search(r"const ACTIVE = (\[[^\]]*\]);", page).group(1))


def run_node(calls: list) -> list:
    """Each call [name, *args] on INVITE_STAGES(ACTIVE); the results in order."""
    script = (stages_block() + "\nconst stages = INVITE_STAGES(" + json.dumps(active()) + ");\n"
              "const calls = " + json.dumps(calls) + ";\n"
              "process.stdout.write(JSON.stringify(calls.map(([name, ...args]) => stages[name](...args))));\n")
    done = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, encoding="utf-8", timeout=60)
    if done.returncode != 0:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


class InviteRun:
    """A jobs.Runner running a command that calls its hooks in _invite's order: the invitation event, a
    wait of its own for the person's computer, then the words window (a new person), or, for a person
    already in the team store (card CARD-20261212-090217 C3), the one Allow window with the words in it
    where the typed login stood; the end."""

    def __init__(self, existing=False):
        self.host = fx.FakeHost()
        self.arrived = threading.Event()

        def main(argv, ask=None, confirm=None, display=None, allow=None, event=None, **_):
            event("invitation", dict(INVITATION))
            self.arrived.wait(10)  # the command waits by itself: no hook, not cancellable
            words = ["alpha", "bravo", "charlie", "delta"]
            if existing:
                if allow(["Person: ann-example (not an administrator)", "New computer: laptop"], words, None) \
                        is not True:
                    raise SecretStoreError("refused in the Allow window; nothing was enrolled")
            elif display("ann-example / laptop", words) is not True:
                raise SecretStoreError("the words did not match")
            return 0

        self.runner = jobs.Runner(main=main, host=self.host, poll=0.01)
        self.job = self.runner.start("invite", ["invite", "--login", "ann-example"], {"login": "ann-example"})

    def get(self):
        return self.runner.get(self.job["id"])


@unittest.skipUnless(NODE, "Node is not installed: the invite overlay's stages are not tested here")
class Stages(unittest.TestCase):
    def test_a_running_invite_goes_through_the_four_stages_from_its_own_job(self):
        run = InviteRun()
        snapshots = {}
        fx.wait_for(lambda: run.get()["events"])
        snapshots[2] = run.get()
        self.assertFalse(snapshots[2]["cancellable"])  # Cancel keeps its rule: off while the command waits by itself
        run.arrived.set()
        fx.wait_for(lambda: run.get()["state"] == "needs-input")
        snapshots["words"] = run.get()
        self.assertEqual(snapshots["words"]["prompt"]["kind"], "approve")
        run.runner.answer(run.job["id"], snapshots["words"]["prompt"]["id"], "approve")
        fx.wait_for(lambda: run.get()["state"] not in jobs.ACTIVE)
        snapshots[4] = run.get()
        allowed = InviteRun(existing=True)  # a person already in the team store: the Allow window is stage 3
        fx.wait_for(lambda: allowed.get()["events"])
        allowed.arrived.set()
        fx.wait_for(lambda: (allowed.get()["prompt"] or {}).get("kind") == "allow")
        snapshots["allow"] = allowed.get()
        allowed.host.requests[0].resolve(True)  # the host window's Allow
        fx.wait_for(lambda: allowed.get()["state"] not in jobs.ACTIVE)
        self.assertEqual(allowed.get()["exit_code"], 0)
        before = dict(snapshots[2], events=[])  # the same job before the command had the invitation
        got = run_node([["stage", before], ["stage", snapshots[2]], ["stage", snapshots["words"]],
                        ["stage", snapshots["allow"]], ["stage", snapshots[4]],
                        ["login", before], ["login", snapshots[2]], ["succeeded", snapshots[4]],
                        ["ending", snapshots[4]], ["overlay", snapshots[2]]])
        self.assertEqual(got[:5], [1, 2, 3, 3, 4])
        self.assertEqual(got[5:8], ["ann-example", "ann-example", True])
        self.assertEqual(got[8], [{"code": "finished", "exit_code": 0}])
        self.assertTrue(got[9])

    def test_a_refused_comparison_ends_in_stage_four_with_the_refusal(self):
        run = InviteRun()
        fx.wait_for(lambda: run.get()["events"])
        run.arrived.set()
        fx.wait_for(lambda: run.get()["state"] == "needs-input")
        run.runner.answer(run.job["id"], run.get()["prompt"]["id"], "reject")
        fx.wait_for(lambda: run.get()["state"] not in jobs.ACTIVE)
        ended = run.get()
        stage, succeeded, ending = run_node([["stage", ended], ["succeeded", ended], ["ending", ended]])
        self.assertEqual((stage, succeeded), (4, False))
        self.assertEqual([c["code"] for c in ending], ["refused"])

    def test_the_message_is_the_one_the_terminal_prints(self):
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            brain_secrets.print_event("invitation", INVITATION)
        terminal = printed.getvalue().rstrip().splitlines()[2:]
        explain = json.loads((PAGE / "static" / "explain.json").read_text("utf-8"))
        message, = run_node([["message", INVITATION, explain["events"]["invitation"]]])
        self.assertEqual(message.split("\n"), terminal)
        self.assertIn(INVITATION["fingerprint"].replace(" ", ""), message)
        self.assertIn("first.py --expect " + INVITATION["expect"], message)

    def test_other_jobs_keep_the_panel(self):
        jobs_seen = [{"command": name, "state": "running", "codes": [], "events": []}
                     for name in ("enrol-approve-team", "install-update", "list", "team-admit", "team-remove")]
        for form in ("invitation-new", "invitation-continue"):  # a job's command is its form's id (server.App.run)
            self.assertIn(form, forms.REGISTRY)
            running = {"command": form, "state": "running", "codes": [], "events": [], "fields": {}}
            self.assertEqual(run_node([["overlay", running], ["stage", running]]), [True, 1 if form == "invitation-new" else 2])
        self.assertEqual(run_node([["overlay", job] for job in jobs_seen] + [["overlay", None]]), [False] * 6)


class Assets(unittest.TestCase):
    def test_jobs_js_is_a_fixed_asset_loaded_before_page_js_with_the_overlay_element(self):
        html = (PAGE / "page.html").read_text("utf-8")
        self.assertEqual(server.STATIC["/static/jobs.js"], ("jobs.js", "text/javascript; charset=utf-8"))
        self.assertLess(html.index('src="/static/jobs.js"'), html.index('src="/static/page.js"'))
        self.assertIn('id="job-overlay"', html)
        self.assertIn('id="job"', html)  # the panel stays for every other job
        paths = (HERE.parent / "CREDENTIAL-PATHS.md").read_text("utf-8")
        self.assertIn("`/static/jobs.js`", paths)

    def test_the_texts_use_no_em_dash_and_name_the_real_word_count(self):
        explain = json.loads((PAGE / "static" / "explain.json").read_text("utf-8"))
        texts = explain["invite_job"]
        self.assertEqual(len(texts["steps"]), 4)
        for text in (JOBS_JS.read_text("utf-8"), json.dumps(texts, ensure_ascii=False)):
            self.assertNotIn("\u2014", text)
            self.assertNotIn("innerHTML", text)
        count = brain_secrets._word_count()
        self.assertIn(count + " words", texts["waiting_line"])
        self.assertIn(count + " words", texts["compare_line"])

    def test_the_page_files_stay_within_800_lines(self):
        for name in ("jobs.js", "page.js"):
            self.assertLessEqual(len((PAGE / "static" / name).read_text("utf-8").splitlines()), 800, name)


class JoinCommandTest(unittest.TestCase):
    """Card CARD-20261212-090217 C8, T19: the invitation event carries the join id and the colleague's one line,
    and the overlay shows that line."""
    JOIN = "0123456789abcdef"

    def command(self):
        return (f"brain-vault join --login {INVITATION['login']} --team {INVITATION['address']} --team-fingerprint "
                f"{INVITATION['fingerprint'].replace(' ', '')} --join {self.JOIN}")

    def test_the_event_accepts_join_and_command(self):
        from admin_page import codes
        params = {**INVITATION, "join": self.JOIN, "command": self.command()}
        checked = codes.check_event("invitation", params)
        self.assertEqual(checked["kind"], "invitation")
        self.assertEqual((checked["params"]["join"], checked["params"]["command"]), (self.JOIN, self.command()))
        self.assertEqual(codes.check_event("invitation", {**params, "join": "zz"})["kind"], codes.UNREGISTERED)

    @unittest.skipUnless(NODE, "node is not installed")
    def test_the_overlay_shows_the_command(self):
        explain = json.loads((PAGE / "static" / "explain.json").read_text("utf-8"))
        params = {**INVITATION, "join": self.JOIN, "command": self.command()}
        message, = run_node([["message", params, explain["events"]["invitation"]]])
        self.assertEqual(message.count(self.command().removeprefix("brain-vault ")), 2)  # a Mac's line and Windows'

    def test_the_version_sentence_is_the_terminals(self):  # review 1, L4: the same words as JOIN_LINE's
        explain = json.loads((PAGE / "static" / "explain.json").read_text("utf-8"))
        self.assertEqual(explain["events"]["invitation"]["version"], brain_secrets.JOIN_VERSION)

    @unittest.skipUnless(NODE, "node is not installed")
    def test_the_overlay_says_which_version_the_line_needs(self):  # review 1, L4
        explain = json.loads((PAGE / "static" / "explain.json").read_text("utf-8"))
        params = {**INVITATION, "join": self.JOIN, "command": self.command()}
        message, = run_node([["message", params, explain["events"]["invitation"]]])
        self.assertTrue(message.endswith("\n\n" + brain_secrets.JOIN_VERSION), message)


if __name__ == "__main__":
    unittest.main()
