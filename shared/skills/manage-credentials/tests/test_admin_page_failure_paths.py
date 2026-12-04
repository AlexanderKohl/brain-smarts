"""The failures of the credential admin page, row by row of design credential-admin-page.md 1.7 (and 1.9;
packet 1G), through the live listener: each ends in a registered code, nothing runs where 1.7 says so,
other homes load, and no command or exception text reaches the browser."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import contextlib
import io
import json
import sys
import threading
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(HERE))

import admin_page_fixtures as fx  # noqa: E402
from admin_page import codes  # noqa: E402
from secret_store import SecretStoreError  # noqa: E402
from team_relay.client import RelayUnreachable  # noqa: E402

MEMBER = {"person": "bob", "computer": "desk", "administrator": False, "member": True, "groups": ["ops"],
          "mode": "member"}


class Run(unittest.TestCase):
    def setUp(self):
        self.ran, self.release = [], threading.Event()

        def main(argv, ask, confirm, **hooks):
            self.ran.append(argv)
            if argv[0] == "wait":
                self.release.wait(10)
            if argv[0] == "put":
                ask("Store Alpha", ["api_key"])
            if argv[0] == "delete":
                confirm("Type Alpha to delete it: ")
            if argv[0] == "list":
                raise SecretStoreError(fx.HOSTILE)
            return 0
        self.live = fx.LiveServer(run_main=main)
        self.addCleanup(self.live.close)
        self.addCleanup(self.release.set)
        self.live.open()

    def test_refusals_before_anything_runs(self):
        cases = [({"form": "relay-move", "fields": {}}, "unknown-form"),
                 ({"form": "relay-delete", "fields": {"credential": "hl"}}, "unknown-form"),
                 ({"form": "get-check", "fields": {"entry": "--all"}}, "bad-field"),
                 ({"form": "get-check", "fields": {"entry": "A", "value": fx.SENTINEL}}, "bad-field"),
                 ({"form": "list", "fields": {}, "argv": ["list"]}, "bad-request")]
        for body, code in cases:
            self.assertEqual(self.live.api("POST", "/api/run", body), (400, {"code": code}), body)
        self.live.sources.identity = MEMBER
        self.live.api("GET", "/api/state")
        self.assertEqual(self.live.run("invite", {"login": "carol", "group": ["ops"]}), (400, {"code": "not-allowed"}))
        self.assertEqual(self.ran, [])

    def test_another_job_is_refused(self):
        self.live.runner._main = lambda argv, **h: self.release.wait(10) and 0
        status, first = self.live.run("grant-scan", {})
        self.assertEqual(status, 200)
        self.assertEqual(self.live.run("grant-scan", {}), (400, {"code": "job-running"}))
        self.release.set()
        self.live.wait_job(first["id"], lambda j: j["state"] == "done")

    def test_an_exception_is_failed_with_its_registered_code(self):
        with contextlib.redirect_stderr(io.StringIO()):
            _s, job = self.live.run("list", {})
            job = self.live.wait_job(job["id"], lambda j: j["state"] == "failed")
        self.assertEqual(job["codes"][-1], {"code": "refused", "reason": "SecretStoreError"})
        self.assertFalse(any(b"HOSTILE" in seen for seen in self.live.seen))

    def test_cancel_during_a_wait(self):
        _s, job = self.live.run("put", {"entry": "Alpha", "secret": ["api_key"]})
        job = self.live.wait_job(job["id"], lambda j: j["waiting"] == "window")
        self.assertEqual(self.live.api("POST", f"/api/jobs/{job['id']}/cancel")[0], 200)
        self.assertEqual(self.live.wait_job(job["id"], lambda j: j["state"] == "cancelled")["state"], "cancelled")
        self.assertEqual(self.live.api("POST", f"/api/jobs/{job['id']}/cancel"), (400, {"code": "not-waiting"}))

    def test_a_window_that_cannot_open(self):
        self.live.runner.host = None
        with contextlib.redirect_stderr(io.StringIO()):
            _s, job = self.live.run("put", {"entry": "Alpha", "secret": ["api_key"]})
            job = self.live.wait_job(job["id"], lambda j: j["state"] == "failed")
        self.assertEqual(job["codes"][-1]["code"], "no-window")

    def test_a_late_or_wrong_prompt_id_is_refused_and_the_job_keeps_waiting(self):
        _s, job = self.live.run("delete", {"entry": "Alpha"})
        job = self.live.wait_job(job["id"], lambda j: j["state"] == "needs-input")
        path = f"/api/jobs/{job['id']}/answer"
        self.assertEqual(self.live.api("POST", path, {"prompt": "0" * 16, "text": "Alpha"}),
                         (400, {"code": "wrong-prompt"}))
        self.assertEqual(self.live.api("POST", path, {"prompt": job["prompt"]["id"]}), (400, {"code": "bad-request"}))
        self.assertEqual(self.live.job(job["id"])["state"], "needs-input")
        self.assertEqual(self.live.api("POST", path, {"prompt": job["prompt"]["id"], "text": "Alpha"})[0], 200)
        self.assertEqual(self.live.api("POST", path, {"prompt": job["prompt"]["id"], "text": "Alpha"}),
                         (400, {"code": "wrong-prompt"}))
        self.live.wait_job(job["id"], lambda j: j["state"] == "done")

    def test_an_unknown_job(self):
        self.assertEqual(self.live.api("GET", "/api/jobs/0123456789abcdef"), (400, {"code": "no-job"}))
        self.assertEqual(self.live.api("GET", "/api/jobs/nope")[0], 404)


class Load(fx.Base):
    def live_with(self, **load):
        live = fx.LiveServer(sources=fx.StubSources(load=lambda: self.load(**load)))
        self.addCleanup(live.close)
        live.open()
        with contextlib.redirect_stderr(io.StringIO()):
            status, state = live.api("GET", "/api/state")
        self.assertEqual(status, 200)
        self.assertNotIn(fx.SENTINEL, json.dumps(state))
        return state["inventory"]

    def test_a_store_that_cannot_be_opened_shows_a_code_and_the_others_load(self):
        data = self.live_with(team_fail=SecretStoreError(fx.SENTINEL))
        self.assertEqual(data["homes"]["team"]["code"], "store-unavailable")
        self.assertIn("python shared\\skills\\manage-credentials\\scripts\\brain_secrets.py", data["homes"]["team"]["command"])
        self.assertEqual(data["homes"]["personal"]["state"], "loaded")

    def test_a_document_that_does_not_verify(self):
        def forged(doc, policy):
            raise SecretStoreError(fx.SENTINEL)
        data = self.live_with(verify=forged)
        self.assertEqual(data["homes"]["relay"]["code"], "verify-failed")

    def test_the_relay_unreachable(self):
        data = self.live_with(client=fx.Client(error=RelayUnreachable(fx.SENTINEL)))
        self.assertEqual((data["relay"]["state"], data["relay"]["code"]), ("not reachable", "relay-not-reachable"))

    def test_a_load_that_raises_is_a_code(self):
        def broken():
            raise RuntimeError(fx.SENTINEL)
        live = fx.LiveServer(sources=fx.StubSources(load=broken))
        self.addCleanup(live.close)
        live.open()
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(live.api("GET", "/api/state"), (400, {"code": "RuntimeError"}))
        self.assertIn("RuntimeError", codes.REGISTRY)


if __name__ == "__main__":
    unittest.main()
