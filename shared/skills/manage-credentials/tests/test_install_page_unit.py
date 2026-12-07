"""Stage 4 page wiring (design credential-admin-stage-4.md, decision 3a; the page's update offer).

- codes: the update results and refusals registered, in code.json (their group and the install-update event,
  whose patterns are the code's own) and with their text; the event takes only its closed results;
- forms.UPDATE: Install update binds the offer's version and commit, needs no store identity, stays outside
  forms.ACTIONS, and the page's script names the same id;
- operations.Update: the offer is read from launch.update_offer at most once a minute, again when current.json
  names another version, shaped for the browser (an author, a date or a file name without its shape is
  dropped), and matches schemas/inventory.json; nothing is offered where nothing is installed;
- operations.update_main: a held install.lock starts nothing; the result is told by current.json before and
  after and reaches the page as the typed event, the command's own lines stay in the terminal;
- the live page: My computer carries the offer; Install update starts the job only for the offer the page
  showed, refuses another one and a computer without an installed copy, keeps the Stage 1 to 3 checks (host,
  origin, session header, one job at a time); the job is schemas/job.json;
- the copied command lines name the installed start.py once installed (launch.command_line)."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import contextlib
import io
import json
import os
import shutil
import sys
import tempfile
import threading
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(HERE))

import admin_page_fixtures as fx  # noqa: E402
from admin_page import codes, forms, jobs, launch, operations, server  # noqa: E402
from admin_page.codes import Refused  # noqa: E402
from secret_store.repo import repo_lock  # noqa: E402

PAGE = SCRIPTS / "admin_page"
EXPLAIN = json.loads((PAGE / "static" / "explain.json").read_text("utf-8"))
INVENTORY = fx.schema("inventory.json")
JOB = fx.schema("job.json")
OTHERS = {"code.json": fx.schema("code.json")}
HEALTH = {"$ref": "#/$defs/computer_health"}
HOSTILE = fx.HOSTILE
COMMIT = "0123456789abcdef0123456789abcdef01234567"
OLD, NEW = "1.0.0-aaaaaaaaaaaa", "1.1.0-0123456789ab"
WINDOWS = sys.platform == "win32"


def found(version="1.1.0", commit=COMMIT, author="Owner", date="2026-12-05T13:50:50+10:00", files=None):
    files = tuple(f"scripts/f{i:02}.py" for i in range(25)) if files is None else files
    return SimpleNamespace(version=version, commit=commit, author=author, date=date, changed_files=files)


def temporary(case, prefix):
    folder = Path(tempfile.mkdtemp(prefix=prefix))
    case.addCleanup(shutil.rmtree, folder, True)
    return folder


def point(root, name):
    (root / "current.json").write_text(json.dumps({"current": name, "previous": None}), "utf-8")


class Clock:
    def __init__(self):
        self.now = 1000.0

    def __call__(self):
        return self.now


# ---------------------------------------------------------------- codes and the action

class Codes(unittest.TestCase):
    def test_registered_in_the_schema_with_their_text(self):
        schema = fx.schema("code.json")
        self.assertEqual(set(schema["$defs"]["code"]["enum"]), set(codes.REGISTRY))
        self.assertEqual(set(schema["x-groups"]["update"]), set(codes.UPDATE))
        self.assertEqual(set(schema["x-groups"]["event_kinds"]), set(codes.EVENT_KINDS))
        self.assertTrue(set(codes.UPDATE_RESULTS) <= codes.UPDATE <= codes.REGISTRY)
        for code in sorted(codes.UPDATE | {"install-update"}):
            self.assertIn(code, EXPLAIN["codes"], code)

    def test_the_event_takes_only_its_results(self):
        for result in codes.UPDATE_RESULTS:
            self.assertEqual(codes.check_event("install-update", {"result": result, "version": None}),
                             {"kind": "install-update", "params": {"result": result, "version": None}})
        self.assertEqual(codes.check_event("install-update", {"result": "update-installed", "version": "1.1.0"})
                         ["params"]["version"], "1.1.0")
        for params in ({"result": HOSTILE}, {"result": "update-changed"}, {"result": "update-installed", "version": "1.1"},
                       {"result": "update-installed", "extra": "x"}, {"version": "1.1.0"}):
            self.assertEqual(codes.check_event("install-update", params), {"kind": "unregistered"}, params)
        event = codes.check_event("install-update", {"result": "update-installed", "version": "1.1.0"})
        self.assertEqual(fx.validate(event, {"$ref": "code.json#/$defs/event_install-update"}, OTHERS["code.json"], OTHERS), [])

    def test_the_action_binds_version_and_commit_without_a_store(self):
        values = {"version": "1.1.0", "commit": COMMIT}
        self.assertEqual(forms.UPDATE.check(values, None), values)
        self.assertEqual(forms.UPDATE.check({"version": "1.1.0", "commit": "ab" * 32}, None)["commit"], "ab" * 32)
        for bad in ({"version": "1.1.0"}, {"version": "1.1", "commit": COMMIT}, {"version": "1.1.0", "commit": "abc"},
                    {"version": "1.1.0", "commit": COMMIT, "now": True}, {"version": "-1.1.0", "commit": COMMIT}, []):
            with self.assertRaises(Refused) as caught:
                forms.UPDATE.check(bad, None)
            self.assertEqual(caught.exception.code, "bad-field", bad)
        self.assertNotIn(forms.UPDATE.id, forms.ACTIONS)
        self.assertEqual(forms.UPDATE.id, operations.UPDATE_JOB)

    def test_the_script_names_the_same_action(self):
        screens = (PAGE / "static" / "screens.js").read_text("utf-8")
        page = "".join((PAGE / "static" / n).read_text("utf-8") for n in ("page.js", "jobs.js"))  # job rendering is in jobs.js
        self.assertIn(f'const UPDATE_ACTION = "{forms.UPDATE.id}";', screens)
        self.assertIn("act(UPDATE_ACTION, {version: o.version, commit: o.commit})", screens)
        self.assertIn('event.kind === "install-update"', page)
        for name in ("screens.js", "page.js", "jobs.js"):
            text = (PAGE / "static" / name).read_text("utf-8")
            self.assertNotIn("innerHTML", text)
            self.assertNotIn("\u2014", text)  # the banned word is checked over every page file by test_stage3_page_unit


# ---------------------------------------------------------------- the offer

class Offer(unittest.TestCase):
    def setUp(self):
        self.root = temporary(self, "root-page-")
        point(self.root, OLD)
        self.clock, self.calls, self.answer = Clock(), [], found()

        def offer(root, env):
            self.calls.append((root, env))
            if isinstance(self.answer, Exception):
                raise self.answer
            return self.answer
        self.update = operations.Update(self.root, {"PATH": "p"}, offer=offer, clock=self.clock)

    def valid(self, state):
        self.assertEqual(fx.validate({"update": state}, HEALTH, INVENTORY, OTHERS), [])

    def test_nothing_is_offered_where_nothing_is_installed(self):
        update = operations.Update(None, None, offer=mock.Mock(side_effect=AssertionError("read")))
        self.assertEqual(update.state(), {"state": "not-installed"})
        with self.assertRaises(Refused) as caught:
            update.check({"version": "1.1.0", "commit": COMMIT})
        self.assertEqual(caught.exception.code, "no-installed-copy")

    def test_the_offer_is_shaped_and_valid(self):
        state = self.update.state()
        self.assertEqual(state["state"], "offered")
        offer = state["offer"]
        self.assertEqual((offer["version"], offer["commit"], offer["author"], offer["changed"]), ("1.1.0", COMMIT, "Owner", 25))
        self.assertEqual(offer["files"], [f"scripts/f{i:02}.py" for i in range(20)])
        self.assertEqual(self.calls, [(self.root, {"PATH": "p"})])
        self.valid(state)

    def test_parts_without_their_shape_are_dropped(self):
        self.answer = found(author="A\x07lec", date=HOSTILE, files=("ok.py", "../x\x00", "-bad", "a" * 400))
        offer = self.update.state()["offer"]
        self.assertEqual((offer["author"], offer["date"], offer["files"], offer["changed"]), (None, None, ["ok.py"], 4))
        self.assertNotIn(HOSTILE, json.dumps(offer))
        for version, commit in (("1.1", COMMIT), ("1.1.0", "xyz"), ("1.1.0\n", COMMIT)):
            self.assertIsNone(operations.offer_view({"version": version, "commit": commit, "files": []}))

    def test_current_and_unavailable(self):
        self.answer = None
        self.assertEqual(self.update.state(), {"state": "current"})
        self.answer = RuntimeError(HOSTILE)
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            state = self.update.state(fresh=True)
        self.assertEqual(state, {"state": "unavailable"})
        self.assertEqual(err.getvalue(), "")  # the page never writes to the terminal; its state carries the word
        self.valid(state)

    def test_read_at_most_once_a_minute_and_again_on_another_version(self):
        self.update.state()
        self.clock.now += 59
        self.update.state()
        self.assertEqual(len(self.calls), 1)
        self.clock.now += 1
        self.update.state()
        self.assertEqual(len(self.calls), 2)
        point(self.root, NEW)
        self.update.state()
        self.assertEqual(len(self.calls), 3)
        self.update.state()["offer"]["files"].clear()  # a copy: the cache is not changed through it
        self.assertEqual(len(self.update.state()["offer"]["files"]), 20)

    def test_the_job_starts_only_for_the_offer_the_page_showed(self):
        self.update.state()
        self.assertEqual(self.update.check({"version": "1.1.0", "commit": COMMIT}),
                         [operations.UPDATE_JOB, "--commit", COMMIT])
        self.assertEqual(len(self.calls), 2)  # read afresh
        self.answer = found(commit="f" * 40)
        with self.assertRaises(Refused) as caught:
            self.update.check({"version": "1.1.0", "commit": COMMIT})
        self.assertEqual(caught.exception.code, "update-changed")
        self.answer = None
        with self.assertRaises(Refused):
            self.update.check({"version": "1.1.0", "commit": "f" * 40})


# ---------------------------------------------------------------- the job

class UpdateMain(unittest.TestCase):
    def setUp(self):
        self.root = temporary(self, "root-job-")
        point(self.root, OLD)
        self.events = []
        self.hooks = {"ask": None, "confirm": None, "display": None,
                      "event": lambda kind, params=None: self.events.append((kind, params))}

    def main(self, run, lock_free=lambda root: True):
        err = io.StringIO()
        with contextlib.redirect_stderr(err):
            code = operations.update_main([operations.UPDATE_JOB], self.hooks, run, self.root, lock_free=lock_free)
        return code, err.getvalue()

    def test_installed_is_told_by_current_json(self):
        def run(argv, **hooks):
            self.assertEqual(argv, ["install-update"])
            self.assertEqual(set(hooks), {"ask", "confirm", "display", "event"})
            point(self.root, NEW)
            print(HOSTILE)
            return 0
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            code, err = self.main(run)
        self.assertEqual(code, 0)
        self.assertEqual(self.events, [("install-update", {"result": "update-installed", "version": "1.1.0"})])
        self.assertEqual(err, "")  # the page never writes to the terminal; the event's result code is its word
        self.assertNotIn(HOSTILE, json.dumps(self.events))

    def test_not_installed_whatever_the_exit_code(self):
        for returned in (0, 2, None):
            self.events.clear()
            code, _ = self.main(lambda argv, **hooks: returned)
            self.assertEqual(code, returned if isinstance(returned, int) else 0)
            self.assertEqual(self.events, [("install-update", {"result": "update-not-installed", "version": None})])

    def test_a_held_lock_starts_nothing(self):
        run = mock.Mock(side_effect=AssertionError("started"))
        code, err = self.main(run, lock_free=lambda root: False)
        self.assertEqual(code, 1)
        self.assertEqual(self.events, [("install-update", {"result": "install-running", "version": None})])
        held, release = threading.Event(), threading.Event()

        def hold():
            with repo_lock(self.root / launch.INSTALL_LOCK):
                held.set()
                release.wait(10)
        thread = threading.Thread(target=hold)
        thread.start()
        held.wait(10)
        try:
            self.events.clear()
            self.assertEqual(self.main(run, lock_free=None)[0], 1)  # the real install.lock check
        finally:
            release.set()
            thread.join(10)
        self.assertEqual(self.events[0][1]["result"], "install-running")

    def test_page_main_routes_only_the_update_job(self):
        real = mock.Mock(return_value=7)
        with mock.patch.object(operations, "update_main", return_value=0) as job:
            self.assertEqual(server.page_main(real, self.root)(["install-update"], **self.hooks), 0)
            self.assertEqual(job.call_args.args[3], self.root)
            self.assertEqual(server.page_main(real, None)(["install-update"], **self.hooks), 7)
            self.assertEqual(server.page_main(real, self.root)(["install-update", "x"], **self.hooks), 7)
        self.assertEqual(job.call_count, 1)


# ---------------------------------------------------------------- the live page

class LivePage(unittest.TestCase):
    def setUp(self):
        self.root = temporary(self, "root-live-")
        point(self.root, OLD)
        self.answer, self.ran = found(), threading.Event()

        def real(argv, **hooks):
            self.ran.set()
            point(self.root, NEW)
            return 0
        self.live = fx.LiveServer(run_main=server.page_main(real, self.root))
        self.addCleanup(self.live.close)
        self.live.app.update = operations.Update(self.root, {}, offer=lambda root, env: self.answer)
        self.lock = mock.patch.object(launch, "install_lock_free", return_value=True)
        self.lock.start()
        self.addCleanup(self.lock.stop)
        self.live.open()

    def install(self, version="1.1.0", commit=COMMIT, **headers):
        return self.live.api("POST", "/api/act", {"action": "install-update",
                                                  "fields": {"version": version, "commit": commit}}, **headers)

    def test_my_computer_carries_the_offer(self):
        status, state = self.live.api("GET", "/api/state")
        self.assertEqual(status, 200)
        update = state["inventory"]["computer"]["update"]
        self.assertEqual((update["state"], update["offer"]["version"]), ("offered", "1.1.0"))
        self.assertEqual(fx.validate(state["inventory"]["computer"], HEALTH, INVENTORY, OTHERS), [])

    def test_install_update_runs_as_a_job_with_its_result(self):
        status, answer = self.install()
        self.assertEqual((status, answer["result"]), (200, "started"))
        job = self.live.wait_job(answer["job"]["id"], lambda j: j["state"] not in jobs.ACTIVE)
        self.assertTrue(self.ran.is_set())
        self.assertEqual(job["command"], "install-update")
        self.assertEqual(job["fields"], {"version": "1.1.0", "commit": COMMIT})
        self.assertEqual(job["events"], [{"kind": "install-update", "params": {"result": "update-installed",
                                                                              "version": "1.1.0"}}])
        self.assertEqual([c["code"] for c in job["codes"]], ["started", "finished"])
        self.assertEqual(fx.validate(job, JOB, JOB, OTHERS), [])

    def test_another_offer_and_no_installed_copy_are_refused(self):
        with contextlib.redirect_stderr(io.StringIO()):
            self.assertEqual(self.install(commit="f" * 40), (400, {"code": "update-changed"}))
            self.assertEqual(self.install(version="9.9.9"), (400, {"code": "update-changed"}))
            self.live.app.update = operations.Update(None, None)
            self.assertEqual(self.install(), (400, {"code": "no-installed-copy"}))
        self.assertFalse(self.ran.is_set())
        self.assertEqual(self.live.api("GET", "/api/state")[1]["inventory"]["computer"]["update"],
                         {"state": "not-installed"})

    def test_the_stage_1_to_3_checks_hold(self):
        body = json.dumps({"action": "install-update", "fields": {"version": "1.1.0", "commit": COMMIT}})
        port = self.live.port
        base = {"Origin": f"http://127.0.0.1:{port}", "Content-Type": "application/json"}
        cases = [({**base}, "bad-header"), ({**base, "X-Admin-Page": "wrong"}, "bad-header"),
                 ({**base, "X-Admin-Page": self.live.value, "Origin": "http://evil.example"}, "bad-origin"),
                 ({**base, "X-Admin-Page": self.live.value, "Host": "localhost"}, "bad-host")]
        for headers, code in cases:
            status, _h, raw = self.live.request("POST", "/api/act", headers, body)
            self.assertEqual((status, json.loads(raw)["code"]), (403, code), headers)
        self.assertEqual(self.install(**{"Content-Type": "text/plain"})[0], 400)
        self.assertFalse(self.ran.is_set())
        hold, held = threading.Event(), threading.Event()
        self.live.runner._main = lambda argv, **hooks: (held.set(), hold.wait(10), 0)[-1]
        first = self.live.run("list", {})
        self.assertEqual(first[0], 200)
        held.wait(10)
        try:
            self.assertEqual(self.install(), (400, {"code": "job-running"}))
        finally:
            hold.set()
        self.assertFalse(self.ran.is_set())


# ---------------------------------------------------------------- the copied command lines

@unittest.skipUnless(WINDOWS, "Stage 4 is Windows only (decision 6)")
class CommandLines(unittest.TestCase):
    def setUp(self):
        from install import layout
        self.home = temporary(self, "home-page-")
        patcher = mock.patch.dict(os.environ, {"USERPROFILE": str(self.home), "HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.root = layout.root(os.environ)
        self.root.mkdir(parents=True)
        layout.write(self.root, "https://github.com/example/brain.git")
        point(self.root, NEW)
        version = self.root / "versions" / NEW
        version.mkdir(parents=True)
        (version / "MANIFEST.json").write_text(json.dumps({"format": 1, "files": {}, "python": {"name": "3.13.7"}}),
                                               "utf-8")

    def app(self, root):
        runner = jobs.Runner(main=lambda argv, **hooks: 0, host=fx.FakeHost())
        return server.App(fx.StubSources(), runner, "C:/brain", None, operations.Update(root, {}))

    def test_installed_lines_go_through_start_py(self):
        self.assertEqual(operations.installed_root(), self.root)
        python = self.root / "python" / "3.13.7" / "python.exe"
        start = f"& '{python}' -I -B '{self.root / 'start.py'}' cli brain_secrets.py "
        app = self.app(self.root)
        self.assertEqual(app.forms["list"]["command_line"], start + "list")
        self.assertEqual(app.forms["get-check"]["command_line"], start + "get-check --entry ENTRY")
        self.assertTrue(all(item["command_line"].startswith(start) for item in app.not_offered + app.command_line_only))

    def test_before_an_install_the_lines_stay_the_checkout_ones(self):
        app = self.app(None)
        self.assertEqual(app.forms["list"]["command_line"], forms.command_line(["list"], "C:/brain"))
        self.assertTrue(app.forms["list"]["command_line"].startswith("cd "))


class Sizes(unittest.TestCase):
    def test_every_touched_file_stays_under_800_lines(self):
        for path in (PAGE / "server.py", PAGE / "forms.py", PAGE / "operations.py", PAGE / "codes.py",
                     PAGE / "static" / "screens.js", PAGE / "static" / "page.js", Path(__file__)):
            self.assertLess(len(path.read_text("utf-8").splitlines()), 800, path.name)


if __name__ == "__main__":
    unittest.main()
