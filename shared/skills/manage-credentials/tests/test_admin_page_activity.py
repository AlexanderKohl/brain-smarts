"""The Activity history and publication status of the admin page (credential skill 1.2.0,
admin_page/activity.py and GET /api/history).

Real local clones of a team policy chain and a relay.json chain: rows from both, newest first by
Git's time; On GitHub read from the branch as last fetched; served only when the relay reports the
epoch or a later one, unknown when it was not reachable or refuses and for an unverified row; a
missing clone is a cut, never a guess; the 100 bound; the shape of schemas/history.json; no value,
exception text or command output in the body; the route needs the session header and refuses with a
code. Every key, name and address is fictional; no network."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import json
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
sys.path.insert(0, str(HERE))

import admin_page_fixtures as fx  # noqa: E402
import history_fixtures as hf  # noqa: E402
from history_fixtures import Team, add_group, admit_bob, commit, git, new_clone, relay_public  # noqa: E402

from admin_page import activity  # noqa: E402
from secret_store import SecretStoreError  # noqa: E402
from secret_store.policy import Policy  # noqa: E402
from secret_store.repo import SecretRepo  # noqa: E402
from team_relay import document  # noqa: E402

HISTORY = fx.schema("history.json")
REACHABLE = {"state": "reachable", "relay_epoch": 1, "served_policy_epoch": 2, "document_epoch": 2}


def setUpModule():
    hf.git_setup()


def tearDownModule():
    hf.git_teardown()


def add_mail(doc):
    doc["credentials"]["mail-api"] = {"groups": ["ops"], "accounts": {"bob": "bob@example.com"}}


class Clones(unittest.TestCase):
    """Team: epochs 1, 2, 3 at times 0, 2, 4; relay: epochs 1, 2 at times 1, 3 (fixture TIMES)."""

    def setUp(self):
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        root = Path(self._tmp.name)
        self.team_clone, self.relay_clone = new_clone(root, "team"), new_clone(root, "relay")
        t = Team()
        self.team_commits = [commit(self.team_clone, {"policy.json": t.root}, "policy", hf.TIMES[0])]
        self.team_commits.append(commit(self.team_clone, {"policy.json": t.next(admit_bob)}, "policy", hf.TIMES[2]))
        self.team_commits.append(commit(self.team_clone, {"policy.json": t.next(add_group)}, "policy", hf.TIMES[4]))
        policy = Policy(t.versions[-1])
        first = document.first(Policy(t.root), t.e, "https://relay.example.com", relay_public(), "alice")
        second = document.next_version(first, Policy(t.versions[1]), t.e, add_mail)
        self.relay_commits = [commit(self.relay_clone, {"relay.json": first}, "relay", hf.TIMES[1]),
                              commit(self.relay_clone, {"relay.json": second}, "relay", hf.TIMES[3])]
        self.relay_doc = second
        self.team = SimpleNamespace(repo=SecretRepo(self.team_clone, "x"), policy=policy)

    def build(self, relay=REACHABLE, **kw):
        return activity.build(self.team, self.relay_clone, self.relay_doc, relay, **kw)

    def test_both_histories_newest_first_and_the_shape(self):
        found = self.build()
        self.assertEqual([(r["repository"], r["epoch"]) for r in found["rows"]],
                         [("team", 3), ("relay", 2), ("team", 2), ("relay", 1), ("team", 1)])
        self.assertEqual(found["cut"], [])
        self.assertTrue(all(r["verified"] for r in found["rows"]))
        self.assertEqual(fx.validate(found, HISTORY), [])
        self.assertNotIn("example.com", json.dumps(found))

    def test_served_compares_each_repository_with_what_the_relay_reports(self):
        served = {(r["repository"], r["epoch"]): r["served"] for r in self.build()["rows"]}
        self.assertEqual(served, {("team", 3): "not-served", ("team", 2): "served", ("team", 1): "served",
                                  ("relay", 2): "not-served", ("relay", 1): "served"})

    def test_served_is_unknown_when_the_relay_cannot_tell(self):
        for relay in (None, {"state": "not reachable", "code": "relay-not-reachable"},
                      {**REACHABLE, "code": "relay-refused"}, {**REACHABLE, "served_policy_epoch": None,
                                                               "relay_epoch": None}):
            self.assertEqual({r["served"] for r in self.build(relay=relay)["rows"]}, {"unknown"}, relay)

    def test_on_github_reads_the_branch_as_last_fetched(self):
        rows = self.build()["rows"]
        self.assertEqual({r["on_github"] for r in rows}, {None})
        git(self.team_clone, "update-ref", "refs/remotes/origin/main", self.team_commits[1])
        git(self.relay_clone, "update-ref", "refs/remotes/origin/main", self.relay_commits[1])
        on = {(r["repository"], r["epoch"]): r["on_github"] for r in self.build()["rows"]}
        self.assertEqual(on, {("team", 3): False, ("team", 2): True, ("team", 1): True,
                              ("relay", 2): True, ("relay", 1): True})
        self.assertEqual(activity.on_github(self.team, self.relay_clone), (False, True))

    def test_an_unverified_row_is_never_served(self):
        self.team.policy = SimpleNamespace(hash="0" * 64)
        found = self.build()
        team = [r for r in found["rows"] if r["repository"] == "team"]
        self.assertEqual([(r["epoch"], r["verified"], r["served"], r["person"]) for r in team],
                         [(3, False, "unknown", None)])
        self.assertIn("history-unverified", found["cut"])
        relay = [(r["epoch"], r["verified"], r["served"]) for r in found["rows"] if r["repository"] == "relay"]
        self.assertEqual(relay, [(2, False, "unknown")])  # no verified policy of the epoch it names

    def test_a_missing_clone_is_a_cut(self):
        found = activity.build(None, None, None, REACHABLE)
        self.assertEqual(found, {"rows": [], "cut": ["relay-unavailable", "team-unavailable"],
                                 "as_of": {"team": None, "relay": None}})
        self.assertEqual(fx.validate(found, HISTORY), [])
        only_team = activity.build(self.team, None, None, REACHABLE)
        self.assertEqual(only_team["cut"], ["relay-unavailable"])
        self.assertEqual({r["repository"] for r in only_team["rows"]}, {"team"})

    def test_the_bound_cuts_the_oldest(self):
        found = self.build(limit=2)
        self.assertEqual([(r["repository"], r["epoch"]) for r in found["rows"]], [("team", 3), ("relay", 2)])
        self.assertIn("limit", found["cut"])

    def test_no_exception_text_or_value_reaches_the_body(self):
        class Broken:
            path = None

            def commits(self, name=None):
                raise SecretStoreError("git failed " + fx.SENTINEL + fx.HOSTILE)
        found = activity.build(SimpleNamespace(repo=Broken(), policy=SimpleNamespace(hash="0" * 64)),
                               None, None, REACHABLE)
        self.assertEqual(found["cut"], ["history-unreadable", "relay-unavailable"])
        text = json.dumps(found)
        self.assertNotIn(fx.SENTINEL, text)
        self.assertNotIn("HOSTILE", text)

    def test_load_opens_the_team_store_verifies_relay_json_and_caches(self):
        opened, verified = [], []
        team = self.team

        class Store:
            config = {"enabled": True, "person": "alice"}
            clone = self.team_clone
            checkpoint_path = pin_path = None

            def open(self):
                opened.append(1)
                return team
        cache = activity._Cache()
        kw = dict(read=document.read, verify=lambda doc, policy: verified.append(doc["epoch"]),
                  names=lambda t, d: {}, cache=cache)
        first = activity.load(Store(), self.relay_clone, REACHABLE, **kw)
        again = activity.load(Store(), self.relay_clone, REACHABLE, **kw)
        self.assertIs(first, again)
        self.assertEqual((len(opened), verified), (2, [2, 2]))
        self.assertEqual(len(first["rows"]), 5)

        def refuse(doc, policy):
            raise SecretStoreError(fx.SENTINEL)
        refused = activity.load(Store(), self.relay_clone, REACHABLE, read=document.read, verify=refuse,
                                names=lambda t, d: {}, cache=activity._Cache())
        self.assertEqual(refused["cut"], ["relay-unavailable"])

        class Failing(Store):
            def open(self):
                raise SecretStoreError(fx.SENTINEL)
        failed = activity.load(Failing(), self.relay_clone, REACHABLE, cache=activity._Cache(), **{
            k: v for k, v in kw.items() if k != "cache"})
        self.assertEqual(failed["cut"], ["relay-unavailable", "team-unavailable"])
        self.assertNotIn(fx.SENTINEL, json.dumps(failed))

    def test_names_come_from_relay_records_only_else_ids(self):
        """Review round 1 of 1.2.0, finding 5: the history opens no team object and decrypts no index."""
        doc = {"credentials": {"mail-api": {"cid": "c1"}}}
        self.assertEqual(activity.names_of(None, doc), {"c1": "mail-api"})
        from secret_store import team as team_ops
        team = SimpleNamespace(policy=SimpleNamespace(doc={"assignments": {"o1": {"cid": "c2"}}}))
        with mock.patch.object(team_ops, "entry_names", return_value={"o1": "billing"}) as entry_names:
            self.assertEqual(activity.names_of(team, doc), {"c1": "mail-api"})
        entry_names.assert_not_called()
        source = (HERE.parent / "scripts" / "admin_page" / "activity.py").read_text("utf-8")
        self.assertNotIn("entry_names", source)
        self.assertNotIn("import team", source)

    def test_no_git_show_runs_while_the_lock_is_held(self):
        """Review round 1 of 1.2.0 (plan B2): the relay versions are read outside inventory.LOCK and
        cached by the relay clone's HEAD."""
        from admin_page import inventory
        from team_relay import history as relay_history
        team = self.team

        class Store:
            config = {"enabled": True, "person": "alice"}
            clone = self.team_clone
            checkpoint_path = pin_path = None

            def open(self):
                return team
        shows, real = [], document._git

        def watched(path, *args, **kw):
            if args and args[0] == "show":
                shows.append(inventory.LOCK._is_owned())
            return real(path, *args, **kw)
        relay_history.CHAIN.key = None
        self.addCleanup(setattr, relay_history.CHAIN, "key", None)
        with mock.patch.object(document, "_git", watched):
            found = activity.load(Store(), self.relay_clone, REACHABLE, read=document.read,
                                  verify=lambda doc, policy: None, names=lambda t, d: {}, cache=activity._Cache())
            self.assertEqual(shows, [False, False])
            self.assertEqual([r["verified"] for r in found["rows"] if r["repository"] == "relay"], [True, True])
            activity.load(Store(), self.relay_clone, {**REACHABLE, "relay_epoch": 2}, read=document.read,
                          verify=lambda doc, policy: None, names=lambda t, d: {}, cache=activity._Cache())
            self.assertEqual(shows, [False, False])  # the same relay HEAD: the chain is not read again

    def test_a_relay_version_too_deep_to_hash_keeps_the_team_rows(self):
        """Review round 2 of 1.2.0, finding 1: a relay.json version that parses but that object_hash
        refuses, on the chain below the current one, cuts the relay history; load still builds."""
        from secret_store.policy import object_hash
        from team_relay import history as relay_history
        from test_team_relay_history import deep
        team = self.team

        class Store:
            config = {"enabled": True, "person": "alice"}
            clone = self.team_clone
            checkpoint_path = pin_path = None

            def open(self):
                return team
        current = dict(self.relay_doc, epoch=3, previous=object_hash(self.relay_doc))  # its parent is unreadable
        clone = new_clone(Path(self._tmp.name), "deep")
        commit(clone, {"relay.json": document.history(self.relay_clone)[-1]}, "relay", hf.TIMES[1])
        deep(clone, hf.TIMES[3])
        commit(clone, {"relay.json": current}, "relay", hf.TIMES[4] + 1)
        relay_history.CHAIN.key = None
        self.addCleanup(setattr, relay_history.CHAIN, "key", None)
        found = activity.load(Store(), clone, REACHABLE, read=document.read, verify=lambda doc, policy: None,
                              names=lambda t, d: {}, cache=activity._Cache())
        self.assertEqual([(r["repository"], r["epoch"], r["verified"]) for r in found["rows"]],
                         [("relay", 3, False), ("team", 3, True), ("team", 2, True), ("team", 1, True)])
        self.assertIn("history-unreadable", found["cut"])

    def test_an_ancestry_check_git_cannot_answer_is_unknown_on_the_page(self):
        """Review round 1 of 1.2.0, finding 4: homes.team.on_github is null, not false."""
        git(self.team_clone, "update-ref", "refs/remotes/origin/main", self.team_commits[1])
        real = self.team.repo._git

        def locked(*args, **kw):
            if args and args[0] == "merge-base":
                return subprocess.CompletedProcess(["git", *args], 128, b"", b"")
            return real(*args, **kw)
        with mock.patch.object(self.team.repo, "_git", locked):
            self.assertEqual(activity.on_github(self.team, None), (None, None))
            team_rows = [r for r in self.build()["rows"] if r["repository"] == "team"]
            self.assertEqual({r["on_github"] for r in team_rows}, {None})
        self.assertEqual(activity.on_github(self.team, None), (False, None))


class Route(unittest.TestCase):
    """GET /api/history: the session header, the relay fields of the last /api/state, refusals as codes."""

    def live(self, history):
        sources = fx.StubSources()
        seen = []
        sources.history = lambda relay: seen.append(relay) or history(relay)
        live = fx.LiveServer(sources=sources)
        self.addCleanup(live.close)
        return live, seen

    def test_the_route_needs_the_session_header_and_hands_on_the_last_relay_fields(self):
        live, seen = self.live(lambda relay: {"rows": [], "cut": ["team-unavailable"], "as_of": {"team": None, "relay": None}})
        self.assertEqual(live.request("GET", "/api/history")[0], 403)
        live.open()
        self.assertEqual(live.api("GET", "/api/history?x=1")[0], 400)
        status, body = live.api("GET", "/api/history")
        self.assertEqual((status, body["cut"]), (200, ["team-unavailable"]))
        live.api("GET", "/api/state")
        live.api("GET", "/api/history")
        self.assertEqual(seen, [None, {"state": "not configured"}])

    def test_a_failure_is_a_code_and_its_text_stays_in_the_terminal(self):
        def fail(relay):
            raise SecretStoreError(fx.SENTINEL + fx.HOSTILE)
        live, _seen = self.live(fail)
        live.open()
        import contextlib
        import io
        with contextlib.redirect_stderr(io.StringIO()):
            status, body = live.api("GET", "/api/history")
        self.assertEqual(status, 400)
        self.assertEqual(set(body), {"code"})
        for seen in live.seen:
            self.assertNotIn(fx.SENTINEL.encode(), seen)
            self.assertNotIn(b"HOSTILE", seen)


class Page(unittest.TestCase):
    """activity.js: served as a fixed asset, loaded before page.js; its texts are explain.json's."""
    PAGE = HERE.parent / "scripts" / "admin_page"

    def test_the_script_is_a_fixed_asset_loaded_before_page_js(self):
        from admin_page import server
        html = (self.PAGE / "page.html").read_text("utf-8")
        self.assertEqual(server.STATIC["/static/activity.js"], ("activity.js", "text/javascript; charset=utf-8"))
        self.assertLess(html.index('src="/static/activity.js"'), html.index('src="/static/page.js"'))
        script = (self.PAGE / "static" / "activity.js").read_text("utf-8")
        self.assertIn("function renderActivity(", script)
        self.assertIn("function renderHelp(", script)
        self.assertIn('api("GET", "/api/history")', script)
        screens = (self.PAGE / "static" / "screens.js").read_text("utf-8")
        self.assertNotIn("function renderActivity(", screens)
        self.assertNotIn("function renderHelp(", screens)
        for text in (script, screens, (self.PAGE / "static" / "page.js").read_text("utf-8")):
            self.assertNotIn("innerHTML", text)
            self.assertNotIn("\u2014", text)

    def test_every_state_the_history_and_the_status_can_show_has_its_text(self):
        explain = json.loads((self.PAGE / "static" / "explain.json").read_text("utf-8"))
        texts = explain["history"]
        self.assertNotIn("activity", explain["later"])
        self.assertNotIn("publication", explain["later"])
        row = HISTORY["$defs"]["row"]["properties"]
        self.assertEqual(set(texts["cut"]), set(HISTORY["properties"]["cut"]["items"]["enum"]))
        self.assertEqual(set(texts["served"]), set(row["served"]["enum"]))
        self.assertEqual(set(texts["on_github"]), {"true", "false", "null"})
        page = (self.PAGE / "static" / "page.js").read_text("utf-8")
        steps = json.loads(page.split("const PUBLICATION = ")[1].split(";")[0])
        self.assertEqual(set(steps), set(texts["status"]))
        self.assertNotIn("\u2014", json.dumps(explain, ensure_ascii=False))

    def test_every_touched_code_file_stays_within_800_lines(self):
        scripts = HERE.parent / "scripts"
        for rel in ("admin_page/activity.py", "admin_page/inventory.py", "admin_page/inventory_relay.py",
                    "admin_page/server.py", "admin_page/sources.py", "admin_page/static/activity.js",
                    "admin_page/static/page.js", "admin_page/static/screens.js", "secret_store/history.py",
                    "secret_store/migrate_templates.py", "secret_store/repo.py", "team_relay/document.py",
                    "team_relay/history.py"):
            self.assertLessEqual(len((scripts / rel).read_text("utf-8").splitlines()), 800, rel)


if __name__ == "__main__":
    unittest.main()
