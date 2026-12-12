"""No value and no foreign text (design credential-admin-page.md 1.1 and 1.9; packet 1G): through the
live listener, with stub stores holding sentinel values and a stub relay answering hostile refused,
error and message texts, every form is run and every prompt and window answered; neither the sentinel
nor any text of a command or an exception appears in any HTTP status line, header or body, and every
code the page emits is an exact member of codes.REGISTRY, a hostile refused value becoming
"unregistered"."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import contextlib
import io
import json
import re
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(HERE))

import admin_page_fixtures as fx  # noqa: E402
from admin_page import codes, forms  # noqa: E402
from team_relay.client import RelayRefused  # noqa: E402
from test_admin_page_forms import sample_fields  # noqa: E402

TERMINAL = ("done", "failed", "cancelled")


def hostile_main(argv, ask, confirm, display, event, allow=None):
    """Every hook the command may call, then output and a refusal carrying the sentinel and hostile text."""
    print(fx.SENTINEL, fx.HOSTILE)
    sys.stderr.write(fx.SENTINEL + fx.HOSTILE)
    form = argv[0]
    if form in ("put", "relay-put"):
        answer = ask("Store " + fx.HOSTILE, ["api_key"])
        assert answer is None or answer[0]["api_key"] == fx.SENTINEL
    if form in ("delete", "invite", "relay-signin", "unfinished", "enrol-approve"):
        confirm("Type the name again to go on: ")  # the command's own prompt text is shown, by design
    if form in ("invite", "enrol-approve", "add-computer"):
        display("Enrolment words", ["xylophone", "yonder", "zealous", "quaver"])
        allow(["Person: " + fx.HOSTILE], ["xylophone", "yonder", "zealous", "quaver"], None)  # the Allow window (C9)
    if form in ("invite", "team-remove", "relay-signin"):
        event("invitation", {"login": fx.SENTINEL, "fingerprint": fx.HOSTILE, "address": fx.HOSTILE})
    if len(argv) % 2:
        raise RelayRefused(fx.HOSTILE, fx.SENTINEL)
    return 0


class NoValue(fx.Base):
    def setUp(self):
        super().setUp()
        self.live = fx.LiveServer(run_main=hostile_main, sources=fx.StubSources(load=self.load),
                                 spool_dir=self.folder / "spool")
        self.addCleanup(self.live.close)
        self.live.open()

    def drive(self, job_id):
        """Answer every prompt and window until the job ends."""
        answered = set()
        while True:
            job = self.live.job(job_id)
            if job["state"] in TERMINAL:
                return job
            for pending in self.live.host.requests:
                if id(pending) not in answered and not pending.done:
                    answered.add(id(pending))
                    pending.resolve(({"api_key": fx.SENTINEL}, None) if pending.kind == "ask" else False)
            prompt = job.get("prompt")
            if prompt and prompt["id"] not in answered:
                answered.add(prompt["id"])
                text = "approve" if prompt["kind"] == "approve" else "yes"
                self.live.api("POST", f"/api/jobs/{job_id}/answer", {"prompt": prompt["id"], "text": text})

    def test_every_form_through_the_listener(self):
        status, state = self.live.api("GET", "/api/state")
        self.assertEqual(status, 200)
        ended = []
        with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(io.StringIO()):
            for form_id, form in sorted(forms.REGISTRY.items()):
                fields = sample_fields(form)
                status, job = self.live.run(form_id, fields)
                self.assertEqual(status, 200, (form_id, job))
                ended.append(self.drive(job["id"]))
                self.live.api("GET", "/api/state")
        self.assertEqual({job["state"] for job in ended}, {"done", "failed"})
        refused = [c for job in ended for c in job["codes"] if c["code"] == "refused"]
        self.assertTrue(refused)
        self.assertEqual({c["reason"] for c in refused}, {"unregistered"})  # a hostile refused value
        self.assertTrue(all(e == {"kind": "unregistered"} for job in ended for e in job["events"]))
        self.check_everything_seen()

    def check_everything_seen(self):
        seen = b"\n".join(self.live.seen)
        self.assertNotIn(fx.SENTINEL.encode(), seen)
        self.assertNotIn(b"HOSTILE", seen)
        self.assertNotIn(b"Traceback", seen)
        for raw in self.live.seen:
            body = raw.split(b"\n", 1)[1]
            try:
                data = json.loads(body.decode("utf-8")) if body.startswith((b"{", b"[")) else None
            except ValueError:
                data = None
            for code in self.codes_in(data):
                self.assertIn(code, codes.REGISTRY)

    def codes_in(self, data):
        found = []
        if isinstance(data, dict):
            for key, value in data.items():
                if key in ("code", "reason") and isinstance(value, str):
                    found.append(value)
                found += self.codes_in(value)
        elif isinstance(data, list):
            for value in data:
                found += self.codes_in(value)
        return found

    def test_the_state_holds_no_value(self):
        _status, state = self.live.api("GET", "/api/state")
        text = json.dumps(state)
        self.assertNotIn(fx.SENTINEL, text)
        self.assertNotIn("does not open", text)  # a relay status text the inventory does not show
        self.assertTrue(re.search(r'"api_key"', text))  # field names are shown
        self.check_everything_seen()


class SharesHoldNoValue(fx.Base):
    def test_a_waiting_share_carries_names_only(self):
        doc = {"entry": "Bank", "from": "member-b", "object": {"sealed": fx.SENTINEL}, "signature": fx.SENTINEL}
        data = self.load(shares=lambda team: ([("requests/" + "a" * 16 + ".share.json", doc)],
                                              [("requests/" + "b" * 16 + ".share.json", "a share file is malformed")]))
        self.assertNotIn(fx.SENTINEL, json.dumps(data))
        self.assertEqual(set(data["shares"][0]), {"path", "entry", "from", "taken"})


if __name__ == "__main__":
    unittest.main()
