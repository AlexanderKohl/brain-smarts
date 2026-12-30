"""The listener of the credential admin page (design credential-admin-page.md 1.5, 1.8 row 1D and 1.9,
"Protection" and "Events"; packet 1G), driven live on 127.0.0.1 with a stub command, stub sources and a
fake window host: the one-time token is spent once; no cookie is ever set; the four static assets and
nothing else are served without the session header; a bad header, Host or Origin is 403 and the session
stays; bad requests are rate-limited; the body is guarded; the idle time-out ignores polls and counts a
running job; the relay ticks (POST /api/assign, which replaced team_relay/page.py's own page) are for
administrators only; the page's fixed event texts are the terminal's."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import contextlib
import io
import json
import socket
import sys
import threading
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(HERE))

import admin_page_fixtures as fx  # noqa: E402
import brain_secrets  # noqa: E402
from admin_page import server  # noqa: E402
from secret_store import SecretStoreError  # noqa: E402
from team_relay import commands as relay_commands  # noqa: E402

EXPLAIN = json.loads((SCRIPTS / "admin_page" / "static" / "explain.json").read_text("utf-8"))
TICK = {"kind": "person-group", "login": "bob", "group": "ops", "on": True}


class Live(unittest.TestCase):
    run_main = None
    sources = None

    def setUp(self):
        self.live = fx.LiveServer(run_main=self.run_main, sources=self.sources)
        self.addCleanup(self.live.close)


class Token(Live):
    def test_the_token_is_spent_once_and_no_cookie_is_set(self):
        self.assertEqual(self.live.request("GET", "/")[0], 403)
        self.assertEqual(self.live.request("GET", "/?t=wrong")[0], 403)
        self.assertEqual(self.live.request("GET", "/?t=fictional-t%C3%B6k%C3%A9n")[0], 403)
        status, headers, body = self.live.request("GET", f"/?t={self.live.session.token}")
        self.assertEqual(status, 200)
        self.assertNotIn("Set-Cookie", headers)
        self.assertIn(self.live.session.value.encode(), body)
        self.assertNotIn(self.live.session.token.encode(), body)
        self.assertIn("default-src 'self'", headers["Content-Security-Policy"])
        self.assertEqual(self.live.request("GET", f"/?t={self.live.session.token}")[0], 403)  # spent
        for seen in self.live.seen:
            self.assertNotIn(b"Set-Cookie", seen)

    def test_the_token_is_no_session_value(self):
        self.live.open()
        status, _ = self.live.api("GET", "/api/state", **{"X-Admin-Page": self.live.session.token})
        self.assertEqual(status, 403)


class Header(Live):
    def test_static_assets_without_the_header_and_nothing_else(self):
        for path, (_name, kind) in server.STATIC.items():
            status, headers, _body = self.live.request("GET", path)
            self.assertEqual((status, headers["Content-Type"]), (200, kind), path)
        self.assertEqual(self.live.request("GET", "/static/page.js?x=1")[0], 403)
        self.assertEqual(self.live.request("GET", "/static/../page.html")[0], 403)
        for path in ("/api/state", "/api/jobs/0123456789abcdef", "/page.html", "/static/other.js"):
            self.assertEqual(self.live.request("GET", path)[0], 403, path)

    def test_bad_header_host_and_origin_each_403_and_the_session_stays(self):
        self.live.open()
        good = f"http://127.0.0.1:{self.live.port}"
        cases = [({"X-Admin-Page": "wrong"}, "bad-header"), ({"X-Admin-Page": None}, "bad-header"),
                 ({"Host": "localhost"}, "bad-host"), ({"Host": f"localhost:{self.live.port}"}, "bad-host"),
                 ({"Origin": "https://evil.example.net"}, "bad-origin"), ({"Origin": None}, "bad-origin"),
                 ({"Origin": good + "/"}, "bad-origin")]
        for headers, code in cases:
            with self.subTest(headers=headers):
                status, answer = self.live.api("POST", "/api/assign", TICK, **headers)
                self.assertEqual((status, answer), (403, {"code": code}))
        self.assertEqual(self.live.sources.ticks, [])
        self.assertFalse(self.live.session.ended.is_set())
        self.assertEqual(self.live.api("GET", "/api/state")[0], 200)
        self.assertEqual(self.live.api("POST", "/api/assign", TICK), (200, {"result": "changed"}))

    def test_bad_requests_are_rate_limited_and_the_page_goes_on(self):
        self.live.open()
        statuses = [self.live.api("GET", "/api/state", **{"X-Admin-Page": "wrong"})[0]
                    for _ in range(server.BAD_LIMIT + 2)]
        self.assertEqual(statuses[-1], 429)
        self.assertEqual(self.live.api("GET", "/api/state")[0], 200)

    def test_the_body_is_guarded(self):
        self.live.open()
        big = {"form": "list", "fields": {"x": "y" * (server.RECORD_BODY_LIMIT + 10)}}
        self.assertEqual(self.live.api("POST", "/api/run", big), (400, {"code": "body-too-large"}))
        self.assertEqual(self.live.api("POST", "/api/activity", {"x": 1}), (400, {"code": "bad-request"}))
        status, _h, _b = self.live.request("POST", "/api/activity", {"X-Admin-Page": self.live.value,
                                                                     "Origin": f"http://127.0.0.1:{self.live.port}",
                                                                     "Content-Type": "text/plain"}, "{}")
        self.assertEqual(status, 400)
        self.assertEqual(self.live.api("PUT", "/api/run", {})[0], 405)

    def test_a_slow_connection_is_cut_at_the_deadline(self):
        self.assertEqual(server.SOCKET_DEADLINE, 10)
        sock = socket.create_connection(("127.0.0.1", self.live.port), timeout=30)
        self.addCleanup(sock.close)
        sock.sendall(b"GET /api/state HTTP/1.0\r\n")  # and nothing more
        started = time.monotonic()
        self.assertEqual(sock.recv(100), b"")
        self.assertLess(time.monotonic() - started, 25)


class Idle(unittest.TestCase):
    def test_polls_do_not_count_and_a_running_job_does(self):
        now = [0.0]
        session = server.Session(idle_limit=600, clock=lambda: now[0])
        now[0] = 599
        self.assertFalse(session.idle(busy=False))
        now[0] = 601
        self.assertTrue(session.idle(busy=False))
        self.assertFalse(session.idle(busy=True))  # a running job counts as activity
        now[0] = 1202
        self.assertTrue(session.idle(busy=False))
        session.touch()
        self.assertFalse(session.idle(busy=False))

    def test_only_deliberate_activity_moves_the_clock(self):
        live = fx.LiveServer()
        self.addCleanup(live.close)
        live.open()
        before = live.session.last
        time.sleep(0.05)
        for _ in range(3):
            self.assertEqual(live.api("GET", "/api/state")[0], 200)  # polls
        self.assertEqual(live.session.last, before)
        self.assertEqual(live.api("POST", "/api/activity"), (200, {}))
        self.assertGreater(live.session.last, before)


class Assign(Live):
    def test_a_tick_runs_under_the_inventory_lock(self):
        from admin_page import inventory
        held = []
        self.live.sources.tick = lambda *args: held.append(inventory.LOCK._is_owned()) or "unchanged"
        self.live.open()
        self.assertEqual(self.live.api("POST", "/api/assign", TICK), (200, {"result": "unchanged"}))
        self.assertEqual(held, [True])
        self.assertEqual(self.live.sources.ticks, [("bob", "ops", True)])

    def test_an_unknown_action_is_refused(self):
        self.live.open()
        for body in ({"kind": "export-everything"}, {**TICK, "extra": 1}, {**TICK, "login": "a b"}, {**TICK, "on": 1}):
            self.assertEqual(self.live.api("POST", "/api/assign", body), (400, {"code": "bad-request"}), body)
        self.assertEqual(self.live.sources.ticks, [])

    def test_a_refusal_is_a_registered_code_and_its_text_stays_in_the_terminal(self):
        def refuse(*args):
            raise SecretStoreError(fx.HOSTILE + " " + fx.SENTINEL)
        self.live.sources.tick = refuse
        self.live.open()
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(self.live.api("POST", "/api/assign", TICK),
                             (200, {"result": "refused", "code": "SecretStoreError"}))
        self.assertFalse(any(fx.SENTINEL.encode() in seen or b"HOSTILE" in seen for seen in self.live.seen))

    def test_a_member_cannot_tick(self):
        self.live.sources.identity = {**self.live.sources.identity, "administrator": False, "mode": "member"}
        self.live.open()
        self.assertEqual(self.live.api("POST", "/api/assign", TICK), (400, {"code": "not-allowed"}))


class EventTexts(unittest.TestCase):
    """The page renders each event into fixed text from explain.json; it is the terminal's own text."""

    def test_the_disclosure_is_the_relay_commands_text(self):
        self.assertEqual(EXPLAIN["events"]["signin-disclosure"]["text"], relay_commands.DISCLOSURE)

    def test_the_invitation_lines_are_what_invite_prints(self):
        params = {"login": "carol", "fingerprint": " ".join(["ab12"] * 16),
                  "address": "https://github.com/example-team/brain-team-secrets.git", "expect": "2.5.0:" + "cd" * 32,
                  "command": "brain-vault join --login carol"}
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            brain_secrets.print_event("invitation", params)
        event = EXPLAIN["events"]["invitation"]
        page = [line.replace("{login}", "carol").replace("{words}", "join --login carol").replace("{expect}", params["expect"])
                for line in (event["intro"], *event["lines"], event["version"])]
        self.assertEqual([line for line in printed.getvalue().splitlines() if line.strip()], page)

    def test_the_rotations_text_is_the_terminals(self):
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            brain_secrets.print_event("rotate-after-removal", {"login": "bob", "secrets": ["Stripe", "Mailer"]})
        text = EXPLAIN["events"]["rotate-after-removal"]["text"].format(secrets="Stripe, Mailer")
        self.assertEqual(printed.getvalue().strip(), text)


class Events(Live):
    def run_main(argv, event, confirm, **hooks):  # noqa: N805 - a plain function stored on the class
        if argv[0] == "relay-signin":
            event("signin-disclosure", {"credential": argv[-1]})
            confirm("Type yes to go on: ")
        else:
            print(fx.SENTINEL)  # stdout: the terminal only
            event("rotate-after-removal", {"login": "bob", "secrets": ["Stripe"]})
        return 0
    run_main = staticmethod(run_main)

    def test_the_disclosure_comes_before_the_prompt(self):
        self.live.open()
        status, job = self.live.run("relay-signin", {"credential": "google-mail"})
        self.assertEqual(status, 200, job)
        job = self.live.wait_job(job["id"], lambda j: j["state"] == "needs-input")
        self.assertEqual(job["events"], [{"kind": "signin-disclosure", "params": {"credential": "google-mail"}}])
        self.assertEqual(job["prompt"]["text"], "Type yes to go on: ")
        self.live.api("POST", f"/api/jobs/{job['id']}/answer", {"prompt": job["prompt"]["id"], "text": "no"})
        self.live.wait_job(job["id"], lambda j: j["state"] == "done")

    def test_team_remove_shows_the_rotations_and_no_other_stdout(self):
        self.live.open()
        with contextlib.redirect_stdout(io.StringIO()):
            _status, job = self.live.run("team-remove", {"login": "bob"})
            job = self.live.wait_job(job["id"], lambda j: j["state"] == "done")
        self.assertEqual(job["events"][0]["params"]["secrets"], ["Stripe"])
        self.assertFalse(any(fx.SENTINEL.encode() in seen for seen in self.live.seen))


if __name__ == "__main__":
    unittest.main()
