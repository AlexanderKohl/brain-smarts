"""Jobs, prompts, windows and cancellation of the credential admin page (design credential-admin-page.md
1.1, 1.4, 1.7 and 1.9, "Thinness" and "Cancellation"; packet 1G).

A job runs today's command with exactly the five hooks rebound (allow added by card CARD-20261212-090217
C9, in place of the typed login of invite, add-computer and enrol-approve); a confirm prompt takes only its own
one-use id; an allow prompt takes no answer from the page; rejection returns each callback's own value (ask None, confirm "", display False);
Cancel raises JobCancelled, which no `except Exception` or `except SecretStoreError` in a command
catches, invite_member's retry handler included, and a cancelled invite reports the invitations as
still in effect; Cancel is refused while the command polls on its own; the job as the browser sees it
holds names, states and registered codes only."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import contextlib
import io
import json
import sys
import threading
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(HERE))

import admin_page_fixtures as fx  # noqa: E402
import brain_secrets  # noqa: E402
from admin_page import codes, forms, jobs, windows  # noqa: E402
from admin_page.codes import Refused  # noqa: E402
from secret_store import SecretStoreError, invite  # noqa: E402

JOB = fx.schema("job.json")


def runner_for(main, host=None, **kwargs):
    return jobs.Runner(main=main, host=host if host is not None else fx.FakeHost(), poll=0.01, **kwargs)


def quiet():
    stack = contextlib.ExitStack()
    stack.enter_context(contextlib.redirect_stdout(io.StringIO()))
    stack.enter_context(contextlib.redirect_stderr(io.StringIO()))
    return stack


class Hooks(unittest.TestCase):
    def test_the_command_gets_exactly_the_five_hooks(self):  # card CARD-20261212-090217 C9: allow added
        seen = {}

        def main(argv, **hooks):
            seen.update(argv=argv, hooks=sorted(hooks))
            return 0
        runner = runner_for(main)
        job = runner.join(runner.start("list", ["list"], {})["id"], 10)
        self.assertEqual(seen, {"argv": ["list"], "hooks": ["allow", "ask", "confirm", "display", "event"]})
        self.assertEqual(job["state"], "done")
        self.assertEqual([c["code"] for c in job["codes"]], ["started", "finished"])
        self.assertEqual(job["exit_code"], 0)
        self.assertEqual(fx.validate(job, JOB), [])

    def test_one_job_at_a_time(self):
        release = threading.Event()
        runner = runner_for(lambda argv, **h: release.wait(10) and 0)
        first = runner.start("list", ["list"], {})
        with self.assertRaises(Refused) as caught:
            runner.start("list", ["list"], {})
        self.assertEqual(caught.exception.code, "job-running")
        self.assertTrue(runner.busy)
        release.set()
        runner.join(first["id"], 10)
        self.assertFalse(runner.busy)

    def test_an_unknown_job_and_a_bad_argv(self):
        runner = runner_for(lambda argv, **h: 0)
        for call in (lambda: runner.get("0" * 16), lambda: runner.cancel("nope"), lambda: runner.answer(None, "x", "y")):
            with self.assertRaises(Refused) as caught:
                call()
            self.assertEqual(caught.exception.code, "no-job")
        for argv in ([], "list", [1]):
            with self.assertRaises(Refused):
                runner.start("list", argv, {})

    def test_an_exception_becomes_a_registered_code_and_its_text_stays_in_the_terminal(self):
        def main(argv, **h):
            raise SecretStoreError(fx.SENTINEL + " " + fx.HOSTILE)
        runner = runner_for(main)
        with quiet():
            job = runner.join(runner.start("list", ["list"], {})["id"], 10)
        self.assertEqual(job["state"], "failed")
        self.assertEqual(job["codes"][-1], {"code": "refused", "reason": "SecretStoreError"})
        text = json.dumps(runner.recent())
        self.assertNotIn(fx.SENTINEL, text)
        self.assertNotIn("HOSTILE", text)
        self.assertEqual(fx.validate(job, JOB), [])

    def test_a_hostile_code_attribute_becomes_unregistered(self):
        error = SecretStoreError("x")
        error.code = fx.HOSTILE

        def main(argv, **h):
            raise error
        runner = runner_for(main)
        with quiet():
            job = runner.join(runner.start("list", ["list"], {})["id"], 10)
        self.assertEqual(job["codes"][-1], {"code": "refused", "reason": "unregistered"})

    def test_argparse_refusing_is_a_finished_job_with_its_exit_code(self):
        runner = runner_for(lambda argv, **h: brain_secrets.main(argv, **h))
        with quiet():
            job = runner.join(runner.start("list", ["no-such-command"], {})["id"], 10)
        self.assertEqual((job["state"], job["exit_code"]), ("done", 2))

    def test_no_window_host(self):
        runner = jobs.Runner(main=lambda argv, ask, **h: ask("Store X", ["api_key"]), host=None)
        with quiet():
            job = runner.join(runner.start("put", ["put"], {})["id"], 10)
        self.assertEqual(job["codes"][-1], {"code": "no-window", "reason": "no-window"})

    def test_fields_are_names_and_a_long_value_is_given(self):
        runner = runner_for(lambda argv, **h: 0)
        job = runner.start("relay-record", ["relay-record"], {"credential": "hl", "record": "{" + " " * 400 + "}",
                                                             "flag": True, "groups": ["ops"], 3: "x"})
        self.assertEqual(job["fields"], {"credential": "hl", "record": "(given)", "flag": True, "groups": ["ops"]})


class Prompts(unittest.TestCase):
    def start_confirm(self, answers):
        def main(argv, confirm, **h):
            answers.append(confirm("Type Alpha to delete it: "))
            return 0
        runner = runner_for(main)
        job = runner.start("delete", ["delete", "--entry", "Alpha"], {"entry": "Alpha"})
        fx.wait_for(lambda: runner.get(job["id"])["state"] == "needs-input")
        return runner, runner.get(job["id"])

    def test_only_the_waiting_prompts_id_is_taken_once(self):
        answers = []
        runner, job = self.start_confirm(answers)
        self.assertEqual(job["prompt"]["text"], "Type Alpha to delete it: ")
        self.assertEqual(job["prompt"]["kind"], "confirm")
        self.assertTrue(job["cancellable"])
        with self.assertRaises(Refused) as caught:
            runner.answer(job["id"], "0" * 16, "Alpha")
        self.assertEqual(caught.exception.code, "wrong-prompt")
        self.assertEqual(runner.get(job["id"])["state"], "needs-input")  # still waiting for the right one
        runner.answer(job["id"], job["prompt"]["id"], "Alpha")
        with self.assertRaises(Refused) as caught:  # late: the id is spent
            runner.answer(job["id"], job["prompt"]["id"], "Alpha")
        self.assertEqual(caught.exception.code, "wrong-prompt")
        done = runner.join(job["id"], 10)
        self.assertEqual(answers, ["Alpha"])
        self.assertEqual([c["code"] for c in done["codes"]], ["started", "prompt", "finished"])
        self.assertEqual(fx.validate(done, JOB), [])

    def test_a_rejected_prompt_returns_the_empty_text_and_the_command_declines(self):
        """delete through brain_secrets.main: the typed name is compared exactly as on the command line."""
        class Store:
            def open(self):
                return self

        runner = runner_for(lambda argv, **h: brain_secrets.main(argv, store_factory=Store, **h))
        with quiet():
            job = runner.start("delete-field", ["delete", "--entry", "Alpha", "--field", "oauth"], {"entry": "Alpha"})
            fx.wait_for(lambda: runner.get(job["id"])["state"] == "needs-input")
            runner.answer(job["id"], runner.get(job["id"])["prompt"]["id"], "")
            done = runner.join(job["id"], 10)
        self.assertEqual((done["state"], done["exit_code"]), ("done", 1))

    def test_control_characters_in_a_prompt_are_blanked(self):
        def main(argv, confirm, **h):
            return 0 if confirm("line\nnext\x1b[2J") == "" else 1
        runner = runner_for(main)
        job = runner.start("x", ["x"], {})
        fx.wait_for(lambda: runner.get(job["id"])["state"] == "needs-input")
        self.assertEqual(runner.get(job["id"])["prompt"]["text"], "line next [2J")


class Windows(unittest.TestCase):
    def test_closing_the_masked_window_gives_put_none_and_a_clean_cancel(self):
        class Store:
            def open(self):
                raise AssertionError("nothing is opened when the window is closed")
        host = fx.FakeHost()
        runner = runner_for(lambda argv, **h: brain_secrets.main(argv, store_factory=Store, **h), host)
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            job = runner.start("put", ["put", "--entry", "Alpha", "--secret", "api_key"], {"entry": "Alpha"})
            fx.wait_for(lambda: host.requests)
            self.assertEqual((host.requests[0].kind, host.requests[0].items), ("ask", ["api_key"]))
            host.requests[0].resolve(None)
            done = runner.join(job["id"], 10)
        self.assertEqual((done["state"], done["exit_code"]), ("done", 1))
        self.assertIn("Cancelled; nothing was stored.", out.getvalue())

    def test_closing_the_masked_window_gives_relay_put_none_and_a_clean_cancel(self):
        from team_relay import commands as relay_commands

        class View:
            records = {"hl": {}}
        client = mock.Mock()
        host = fx.FakeHost()
        runner = runner_for(lambda argv, **h: brain_secrets.main(argv, **h), host)
        out = io.StringIO()
        with contextlib.redirect_stdout(out), \
                mock.patch("team_relay.client.for_this_computer", lambda admin=False: (client, (None, View(), None))):
            job = runner.start("relay-put", ["relay-put", "--credential", "hl", "--secret", "api_key"], {})
            fx.wait_for(lambda: host.requests)
            host.requests[0].resolve(None)
            done = runner.join(job["id"], 10)
        self.assertEqual((done["state"], done["exit_code"]), ("done", 1))
        self.assertIn("Cancelled; nothing was sent.", out.getvalue())
        client.admin.assert_not_called()
        self.assertTrue(callable(relay_commands.relay_put))

    def test_values_typed_in_the_window_reach_the_command_and_never_the_job(self):
        got = {}

        def main(argv, ask, **h):
            got["answer"] = ask("Store Alpha", ["api_key"])
            return 0
        host = fx.FakeHost()
        runner = runner_for(main, host)
        job = runner.start("put", ["put"], {})
        fx.wait_for(lambda: runner.get(job["id"])["waiting"] == "window")
        host.requests[0].resolve(({"api_key": fx.SENTINEL}, None))
        done = runner.join(job["id"], 10)
        self.assertEqual(got["answer"], ({"api_key": fx.SENTINEL}, None))
        self.assertNotIn(fx.SENTINEL, json.dumps(done))
        self.assertEqual([c["code"] for c in done["codes"]], ["started", "window-open", "finished"])

    def test_reject_at_the_words_window_is_false(self):
        got = {}

        def main(argv, display, **h):
            got["answer"] = display("Enrolment words: bob/pc", ["xylophone", "yonder", "zealous", "quaver"])
            return 0
        host = fx.FakeHost()
        runner = runner_for(main, host)
        job = runner.start("enrol-approve", ["enrol-approve"], {})
        fx.wait_for(lambda: runner.get(job["id"])["state"] == "needs-input")
        waiting = runner.get(job["id"])
        self.assertEqual(waiting["prompt"]["kind"], "approve")
        self.assertNotIn("xylophone", json.dumps(waiting))  # the words are shown on this computer only
        with self.assertRaises(Refused):
            runner.answer(job["id"], waiting["prompt"]["id"], "maybe")
        runner.answer(job["id"], waiting["prompt"]["id"], "reject")
        runner.join(job["id"], 10)
        self.assertIs(got["answer"], False)
        self.assertTrue(host.requests[0].closed)

    def test_approve_at_the_words_window_is_true(self):
        got = {}

        def main(argv, display, **h):
            got["answer"] = display("Enrolment words: bob/pc", ["xylophone", "yonder", "zealous", "quaver"])
            return 0
        runner = runner_for(main)
        job = runner.start("enrol-approve", ["enrol-approve"], {})
        fx.wait_for(lambda: runner.get(job["id"])["state"] == "needs-input")
        runner.answer(job["id"], runner.get(job["id"])["prompt"]["id"], "approve")
        runner.join(job["id"], 10)
        self.assertIs(got["answer"], True)

    @staticmethod
    def _mismatch_main(got):
        def main(argv, display, **h):  # enrol.approve: anything but True is "the words did not match"
            got["answer"] = display("Enrolment words: bob/pc", ["xylophone", "yonder", "zealous", "quaver"])
            if got["answer"] is not True:
                raise SecretStoreError("the words did not match (1 of 3)")
            return 0
        return main

    def test_approve_is_offered_only_once_the_window_shows_the_words(self):
        got = {}
        host = fx.FakeHost(shown=False)
        runner = runner_for(self._mismatch_main(got), host)
        job = runner.start("enrol-approve", ["enrol-approve"], {})
        fx.wait_for(lambda: host.requests)
        time.sleep(0.1)
        waiting = runner.get(job["id"])
        self.assertEqual((waiting["state"], waiting["prompt"], waiting["waiting"]), ("running", None, "window"))
        self.assertNotIn("window-open", [c["code"] for c in waiting["codes"]])
        host.requests[0].show()
        fx.wait_for(lambda: runner.get(job["id"])["state"] == "needs-input")
        runner.answer(job["id"], runner.get(job["id"])["prompt"]["id"], "approve")
        done = runner.join(job["id"], 10)
        self.assertIs(got["answer"], True)
        self.assertEqual([c["code"] for c in done["codes"]], ["started", "window-open", "approve", "finished"])

    def test_a_words_window_that_cannot_open_fails_the_job_with_no_window_not_a_mismatch(self):
        got = {}
        host = fx.FakeHost(shown=False)
        runner = runner_for(self._mismatch_main(got), host)
        job = runner.start("enrol-approve", ["enrol-approve"], {})
        fx.wait_for(lambda: host.requests)
        host.requests[0].fail(windows.NoWindow())
        with quiet():
            done = runner.join(job["id"], 10)
        self.assertEqual(got, {})  # display never returned, so the command counted no mismatch
        self.assertEqual(done["state"], "failed")
        self.assertEqual(done["codes"][-1], {"code": "no-window", "reason": "no-window"})
        self.assertNotIn("approve", [c["code"] for c in done["codes"]])
        self.assertEqual(fx.validate(done, JOB), [])

    def test_the_window_host_failing_to_open_the_words_gives_no_window(self):
        class Backend:  # windows.Host with a backend whose window cannot open (no display)
            def start(self):
                return True

            def pump(self, tick):
                time.sleep(tick)

            def stop(self):
                pass

            def close(self, pending):
                pass

            def open(self, pending):
                raise windows.NoWindow()
        host = windows.Host(Backend())
        server = threading.Thread(target=host.serve, kwargs={"tick": 0.01}, daemon=True)
        server.start()
        self.addCleanup(server.join, 5)
        self.addCleanup(host.stop)
        fx.wait_for(host._serving.is_set)
        got = {}
        runner = runner_for(self._mismatch_main(got), host)
        with quiet():
            done = runner.join(runner.start("enrol-approve", ["enrol-approve"], {})["id"], 10)
        self.assertEqual(got, {})
        self.assertEqual((done["state"], done["codes"][-1]), ("failed", {"code": "no-window", "reason": "no-window"}))

    def test_cancel_while_the_words_window_opens(self):
        host = fx.FakeHost(shown=False)
        runner = runner_for(self._mismatch_main({}), host)
        job = runner.start("enrol-approve", ["enrol-approve"], {})
        fx.wait_for(lambda: runner.get(job["id"])["cancellable"])
        runner.cancel(job["id"])
        done = runner.join(job["id"], 10)
        self.assertEqual(done["state"], "cancelled")
        self.assertTrue(host.requests[0].closed)


class Cancel(unittest.TestCase):
    def test_cancel_at_the_masked_window(self):
        caught = []

        def main(argv, ask, **h):
            try:
                ask("Store Alpha", ["api_key"])
            except Exception as error:  # noqa: BLE001 - what a command's own handler would do
                caught.append(error)
            return 0
        host = fx.FakeHost()
        runner = runner_for(main, host)
        job = runner.start("put", ["put"], {})
        fx.wait_for(lambda: runner.get(job["id"])["cancellable"])  # the request is made before the job waits
        runner.cancel(job["id"])
        done = runner.join(job["id"], 10)
        self.assertEqual(done["state"], "cancelled")
        self.assertEqual(caught, [])
        self.assertTrue(host.requests[0].closed and host.requests[0].forgotten)

    def test_cancel_at_a_prompt_escapes_except_exception(self):
        def main(argv, confirm, **h):
            try:
                confirm("Type yes to go on: ")
            except Exception:  # noqa: BLE001
                return 9
            return 0
        runner = runner_for(main)
        job = runner.start("relay-signin", ["relay-signin"], {})
        fx.wait_for(lambda: runner.get(job["id"])["state"] == "needs-input")
        runner.cancel(job["id"])
        self.assertEqual(runner.join(job["id"], 10)["state"], "cancelled")

    def test_cancel_is_refused_while_the_command_polls_on_its_own(self):
        release = threading.Event()
        runner = runner_for(lambda argv, **h: release.wait(10) and 0)
        job = runner.start("invite", ["invite"], {})
        self.assertFalse(runner.get(job["id"])["cancellable"])
        with self.assertRaises(Refused) as caught:
            runner.cancel(job["id"])
        self.assertEqual(caught.exception.code, "not-waiting")
        release.set()
        done = runner.join(job["id"], 10)
        with self.assertRaises(Refused):
            runner.cancel(done["id"])

    def _notice_run(self, still_open):
        """An invitation started as the page starts it, by its form's id, up to its first window."""
        answers = []

        def main(argv, allow, **h):
            answers.append(allow(["Person: carol, new in the team", "New computer: mac"], ["one", "two"], None, still_open=still_open))
            return 0
        host = fx.FakeHost()
        runner = runner_for(main, host)
        job = runner.start(forms.get("invitation-continue").id, ["invitation", "continue"], {"id": "0" * 16})
        fx.wait_for(lambda: host.requests)
        return host, runner, job, answers

    def test_an_invitation_shows_its_notice_first_then_the_allow_window(self):
        host, runner, job, answers = self._notice_run(lambda: True)
        self.assertEqual(host.requests[0].kind, "notice")
        self.assertIn("carol's computer is ready to join", host.requests[0].items[0])
        self.assertEqual(answers, [])
        host.requests[0].resolve(True)
        fx.wait_for(lambda: len(host.requests) == 2)
        self.assertEqual(host.requests[1].kind, "allow")
        host.requests[1].resolve(True)
        self.assertEqual(runner.join(job["id"], 10)["state"], "done")
        self.assertEqual(answers, [True])

    def test_a_notice_whose_request_is_gone_closes_and_allows_nothing(self):
        host, runner, job, answers = self._notice_run(lambda: False)
        self.assertEqual(runner.join(job["id"], 15)["state"], "done")
        self.assertEqual((answers, len(host.requests)), ([False], 1))

    def _invite_main(self, approve):
        """invite_member as _invite calls it, with the waiting played: a request already proved."""
        class Policy:
            doc = {"people": {}, "groups": {"ops": []}, "administrators": []}

        class Store:
            policy = Policy()
            team = True  # a team store: invite_member records whether the person is new (card C5)

            def open(self):
                return self

        class Proof:
            def exists(self):
                return True

        def main(argv, display, allow, **h):
            invite.invite_member(Store(), "bob", ["ops"], display, allow=allow, say=lambda line: None,
                                 poll=0.01, wait=30)
            return 0
        patches = [mock.patch.object(invite, "check_can_invite", lambda *a: None),
                   mock.patch.object(invite, "groups_of", lambda *a: []),
                   mock.patch.object(invite, "open_request",  # one request; none newer than it
                                     lambda *a, newer_than=None, **k: None if newer_than else ("0123456789abcdef", "h")),
                   mock.patch.object(invite.enrol, "answer", lambda *a, **k: None),
                   mock.patch.object(invite.enrol, "_load_pending", lambda *a: {"request": "h"}),
                   mock.patch.object(invite, "_read", lambda *a: {"expires": time.time() + 600, "computer": "lap", "login": "bob"}),
                   mock.patch.object(invite, "_request_path", lambda *a: Proof()),
                   mock.patch.object(invite.enrol, "approve", approve)]
        return main, patches

    def run_invite_cancel(self, approve, wait_kind):
        main, patches = self._invite_main(approve)
        with contextlib.ExitStack() as stack:
            for patch in patches:
                stack.enter_context(patch)
            self.host = fx.FakeHost()
            runner = runner_for(main, self.host)
            job = runner.start("invite", ["invite", "--login", "bob", "--group", "ops"], {"login": "bob"})
            fx.wait_for(lambda: (runner.get(job["id"])["prompt"] or {}).get("kind") == wait_kind)
            runner.cancel(job["id"])
            return runner.join(job["id"], 10)

    def test_cancel_at_the_invite_words_window_passes_invite_members_retry_handler(self):
        def approve(store, rid, display, clock=None, say=None, allow=None, **_):
            if display("Enrolment words: bob/lap", ["xylophone", "yonder", "zealous", "quaver"]) is not True:
                raise SecretStoreError("the words did not match (1 of 3)")  # what the retry handler catches
        done = self.run_invite_cancel(approve, "approve")
        self.assertEqual(done["state"], "cancelled")
        self.assertEqual([c["code"] for c in done["codes"]][-2:], ["cancelled", "invitations-in-effect"])
        self.assertEqual(fx.validate(done, JOB), [])

    def test_cancel_at_the_allow_window_passes_invite_members_retry_handler(self):  # card CARD-20261212-090217 T19
        def approve(store, rid, display, clock=None, say=None, allow=None, **_):
            allow(["Person: bob (not an administrator)", "New computer: lap"], ["xylophone", "yonder", "zealous",
                                                                               "quaver"], None)
            raise SecretStoreError("refused in the Allow window; nothing was enrolled")
        done = self.run_invite_cancel(approve, "allow")
        self.assertEqual(done["state"], "cancelled")
        self.assertIn("invitations-in-effect", [c["code"] for c in done["codes"]])
        self.assertEqual([c["code"] for c in done["codes"]][:3], ["started", "window-open", "allow"])
        self.assertNotIn("prompt", [c["code"] for c in done["codes"]])  # no typed login was asked
        request, = self.host.requests
        self.assertEqual(request.kind, windows.ALLOW)
        self.assertTrue(request.closed)  # Cancel closes the Allow window
        self.assertEqual(fx.validate(done, JOB), [])

    def test_reject_at_the_invite_words_window_keeps_todays_mismatch(self):
        calls = []

        def approve(store, rid, display, clock=None, say=None, allow=None, **_):
            calls.append(display("Enrolment words: bob/lap", ["xylophone", "yonder", "zealous", "quaver"]))
            raise SecretStoreError("the words did not match")
        main, patches = self._invite_main(approve)
        with contextlib.ExitStack() as stack:
            for patch in patches:
                stack.enter_context(patch)
            runner = runner_for(main)
            job = runner.start("invite", ["invite"], {})
            for _ in range(2):  # the retry handler asks again after a rejection, as today
                fx.wait_for(lambda: (runner.get(job["id"])["prompt"] or {}).get("kind") == "approve")
                answered = len(calls)
                runner.answer(job["id"], runner.get(job["id"])["prompt"]["id"], "reject")
                fx.wait_for(lambda: len(calls) > answered)
            fx.wait_for(lambda: (runner.get(job["id"])["prompt"] or {}).get("kind") == "approve")
            runner.cancel(job["id"])
            done = runner.join(job["id"], 10)
        self.assertEqual(calls, [False, False])
        self.assertEqual(done["state"], "cancelled")

    def test_job_cancelled_is_a_base_exception(self):
        self.assertTrue(issubclass(jobs.JobCancelled, BaseException))
        self.assertFalse(issubclass(jobs.JobCancelled, Exception))


class Events(unittest.TestCase):
    def test_events_are_checked_and_echoed_to_the_terminal(self):
        echoed = []

        def main(argv, event, **h):
            event("rotate-after-removal", {"login": "bob", "secrets": ["Stripe"]})
            event("invitation", {"login": "bob", "fingerprint": fx.HOSTILE, "address": "x"})
            event(fx.HOSTILE, {"x": fx.SENTINEL})
            return 0
        runner = runner_for(main, echo=lambda kind, params: echoed.append(kind))
        done = runner.join(runner.start("team-remove", ["team-remove"], {})["id"], 10)
        self.assertEqual(done["events"], [{"kind": "rotate-after-removal",
                                           "params": {"login": "bob", "secrets": ["Stripe"], "computer": None}},
                                          {"kind": "unregistered"}, {"kind": "unregistered"}])
        self.assertEqual(len(echoed), 3)
        text = json.dumps(done)
        self.assertNotIn(fx.SENTINEL, text)
        self.assertNotIn("HOSTILE", text)
        self.assertEqual(fx.validate(done, JOB), [])

    def test_stdout_of_a_command_never_reaches_the_job(self):
        def main(argv, **h):
            print(fx.SENTINEL)
            sys.stderr.write(fx.HOSTILE)
            return 0
        runner = runner_for(main)
        with quiet():
            done = runner.join(runner.start("list", ["list"], {})["id"], 10)
        self.assertNotIn(fx.SENTINEL, json.dumps(runner.recent()))
        self.assertTrue(all(c["code"] in codes.REGISTRY for c in done["codes"]))


if __name__ == "__main__":
    unittest.main()
