"""Card CARD-20261212-090217 (stage 2a: the Allow window and the colleague's one join), slice S1: the approver's
side. One Allow window where a typed login stood (C1, C3), the re-check inside build() after _write's sync (C3, X7,
X17), Refuse (X16), the new person and the personal store without it, enrol-approve without confirm (C9), the join id
in the request and invite_member's choice of request (C5, C10), _invite's join line (C8) and the own path's wording
(C11). Real throwaway stores (bare local repositories, a fake keyring); a spy stands for the window. Every name and
value is fictional."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import builtins
import contextlib
import inspect
import io
import json
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

from test_secret_store_invite import Clock
from test_secret_store_store import setUpModule, tearDownModule  # noqa: F401
from test_secret_store_team import TeamCase, match
from test_stage2_documents_access import THIRD, to_templates

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import brain_secrets  # noqa: E402
import console_check  # noqa: E402
from secret_store import SecretStoreError, accept_rules, canonical, enrol, invite  # noqa: E402
from secret_store import team as team_ops  # noqa: E402

JOIN_ID = "0123456789abcdef"
REFUSED = "refused in the Allow window; nothing was enrolled"
CHANGED = "what this computer would get changed while the window was open; nothing was enrolled; look again"


class Spy:
    """The Allow window and the words window: records what each was given and answers as told."""

    def __init__(self, answer=True, on_allow=None):
        self.answer, self.on_allow, self.calls, self.displays = answer, on_allow, [], []

    def allow(self, body, words, note):
        self.calls.append((list(body), None if words is None else list(words), note))
        if self.on_allow is not None:
            self.on_allow()
        return self.answer

    def display(self, title, words):
        self.displays.append(title)
        return True


def no_input(*_args, **_kwargs):
    raise AssertionError("input() was reached from an enrolment path")


class _Stop(BaseException):
    """Ends an invitation's wait (a BaseException, as Cancel is)."""


class AllowCase(TeamCase):
    """alice administers the team; bob has desk, is in template ops (schema 2) and has meta-token shared directly."""

    def setUp(self):
        super().setUp()
        self.admin, self.pinned = self.team_setup()
        self.enrol_member(self.admin, self.pinned, "tb", "bob", "desk")
        team_ops.admit(self.admin, "bob", ["ops"])
        to_templates(self.admin)
        self.admin.put_entry("meta-token", {"token": THIRD})
        self.admin.open()
        meta = self.admin.policy.credential_of(self.admin._index()["meta-token"])
        team_ops.share(self.admin, meta, person="bob")
        patcher = mock.patch.object(builtins, "input", no_input)
        patcher.start()
        self.addCleanup(patcher.stop)

    def fresh_admin(self):
        return self.member("ta", "alice", "laptop")  # the same computer's store, read again from its folders

    def answered(self, person, computer, name, **request):
        new = self.member(name, person, computer)
        rid = enrol.request(new, self.pinned, **request)
        self.assertEqual(enrol.approve_step(self.fresh_admin(), rid), "answered")
        enrol.prove(new, rid, display=match)
        return rid

    def files_of(self, rid):
        admin = self.fresh_admin().open()
        return [(admin.clone / "requests" / f"{rid}{suffix}.json").exists() for suffix in ("", ".answer", ".proof")]

    def computers(self):
        return self.fresh_admin().open().policy.computers


class ApproveTest(AllowCase):
    def test_existing_person_gets_one_allow_window_with_words_reach_and_direct_count(self):  # T5, E5
        rid, spy = self.answered("bob", "lap", "bob-lap"), Spy()
        enrol.approve(self.fresh_admin(), rid, display=spy.display, allow=spy.allow)
        self.assertEqual(spy.displays, [])  # display decides only whether the words are in the window
        self.assertEqual(len(spy.calls), 1)
        body, words, note = spy.calls[0]
        self.assertEqual(body[:3], ["Person: bob (not an administrator)", "Their computers in the team store now: desk",
                                    "New computer: lap"])
        self.assertTrue(body[3].startswith("Team store: "))
        self.assertTrue(body[4].startswith("It will read everything bob can read: "), body[4])
        self.assertIn("ops", body[4])
        self.assertTrue(body[4].endswith("; 1 credential(s) shared with them directly"), body[4])
        self.assertRegex(body[5], r"^Request [0-9a-f]{16}, valid for \d+ more minute\(s\)$")
        self.assertEqual(len(body), 6)
        self.assertEqual(len(words), enrol.WORD_COUNT)
        self.assertIsNone(note)
        self.assertIn(("bob", "lap"), self.computers())
        self.assertEqual(self.files_of(rid), [False, False, False])

    def test_refuse_ends_the_attempt_without_a_mismatch_and_leaves_the_files(self):  # T6, E6, X16
        rid, spy = self.answered("bob", "lap", "bob-lap"), Spy(answer=False)
        admin = self.fresh_admin()
        before = admin.open().policy.doc
        with self.assertRaises(SecretStoreError) as caught:
            enrol.approve(admin, rid, display=spy.display, allow=spy.allow)
        self.assertEqual(str(caught.exception), REFUSED)
        self.assertNotIn("of 3", str(caught.exception))  # no mismatch counted
        self.assertEqual(enrol.REFUSED, REFUSED)
        self.assertIsNone(enrol._load_pending(self.fresh_admin().open(), rid))
        self.assertEqual(self.fresh_admin().open().policy.doc, before)
        self.assertEqual(self.files_of(rid), [True, True, True])

    def run_with_sync(self, computer, after_sync):
        """approve with the Allow answered True, then after_sync(store, clock) once, right after _write's own sync."""
        rid = self.answered("bob", computer, f"bob-{computer}")
        admin, state = self.fresh_admin(), {"allowed": False, "done": False}
        clock = Clock()
        real = admin._sync

        def sync(*args, **kwargs):
            result = real(*args, **kwargs)
            if state["allowed"] and not state["done"]:
                state["done"] = True
                after_sync(admin, clock)
            return result
        spy = Spy(on_allow=lambda: state.update(allowed=True))
        with mock.patch.object(admin, "_sync", side_effect=sync):
            with self.assertRaises(SecretStoreError) as caught:
                enrol.approve(admin, rid, display=spy.display, allow=spy.allow, clock=clock)
        self.assertTrue(state["done"], "the store was not synced after the window")
        self.assertIsNone(enrol._load_pending(self.fresh_admin().open(), rid))  # the attempt ended
        self.assertNotIn(("bob", computer), self.computers())  # no commit
        return str(caught.exception)

    def test_recheck_inside_build_catches_expiry_removal_suspension_and_share_changes(self):  # T7, E7, E8
        def expire(_store, clock):
            clock.now += enrol.LIFETIME + enrol.SKEW + 60
        self.assertEqual(self.run_with_sync("lap0", expire), enrol.EXPIRED_WORDS)  # X7

        def meta(doc):
            return next(a for a in doc["assignments"].values() if "bob" in a["people"])

        def removed(store, _clock):
            store.policy.doc["people"].pop("bob")

        def suspended(store, _clock):
            store.policy.doc.setdefault("suspended_people", []).append("bob")

        def unshared(store, _clock):
            meta(store.policy.doc)["people"].remove("bob")

        def shared(store, _clock):
            other = next(a for a in store.policy.doc["assignments"].values() if "bob" not in a["people"]
                         and not any("bob" in store.policy.doc["templates"][t]["people"] for t in a["templates"]))
            other["people"].append("bob")
        for name, change in (("lap1", removed), ("lap2", suspended), ("lap3", unshared), ("lap4", shared)):
            with self.subTest(change=change.__name__):
                self.assertEqual(self.run_with_sync(name, change), CHANGED)  # X17
        self.assertEqual(enrol.CHANGED, CHANGED)

    def test_enrol_approve_command_passes_allow_not_confirm(self):  # T9, E10, E11
        for function in (enrol.approve, enrol.approve_step, invite.invite_member, invite.enrol_expected):
            parameters = inspect.signature(function).parameters
            self.assertNotIn("confirm", parameters, function.__name__)
            self.assertIn("allow", parameters, function.__name__)
        self.assertIn("allow", inspect.signature(brain_secrets.main).parameters)
        for name in ("enrol.py", "invite.py"):
            source = (SCRIPTS / "secret_store" / name).read_text("utf-8")
            self.assertIsNone(re.search(r"\bconfirm\b", source), name)
            self.assertIsNone(re.search(r"\binput\(", source), name)

        rid, spy = self.answered("bob", "lap", "bob-lap"), Spy()
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(console_check, "console_stdin", return_value=True), \
                mock.patch.object(enrol, "approve_step", wraps=enrol.approve_step) as step, \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = brain_secrets.main(["enrol-approve", "--team", "--request", rid], team_factory=self.fresh_admin,
                                      allow=spy.allow)
        self.assertEqual(code, 0, err.getvalue())
        self.assertNotIn("confirm", step.call_args.kwargs)
        self.assertEqual(step.call_args.kwargs.get("allow"), spy.allow)
        self.assertEqual(len(spy.calls[0][1]), enrol.WORD_COUNT)  # the words are in the window
        self.assertIn(("bob", "lap"), self.computers())

        rid, spy = self.answered("bob", "pad", "bob-pad"), Spy(answer=False)
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(console_check, "console_stdin", return_value=True), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = brain_secrets.main(["enrol-approve", "--team", "--request", rid], team_factory=self.fresh_admin,
                                      allow=spy.allow)
        self.assertEqual(code, 1)
        self.assertIn(f"Secrets store: {REFUSED}", err.getvalue())
        self.assertNotIn(("bob", "pad"), self.computers())

        def no_store():
            raise AssertionError("a store was made before the console check")
        with mock.patch.object(console_check, "console_stdin", return_value=False), \
                contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(err):  # E11, as today
            self.assertEqual(brain_secrets.main(["enrol-approve", "--team", "--request", rid], team_factory=no_store,
                                                store_factory=no_store), 2)
        self.assertIn(console_check.NOT_A_CONSOLE, err.getvalue())


class NoAllowTest(TeamCase):
    def test_new_person_and_personal_store_never_open_allow(self):  # T8, E9
        admin, pinned = self.team_setup()
        spy = Spy()
        new = self.member("carol-pc", "carol", "desk")
        rid = enrol.request(new, pinned)
        self.assertEqual(enrol.approve_step(admin, rid), "answered")
        enrol.prove(new, rid, display=match)
        enrol.approve(admin, rid, display=spy.display, allow=spy.allow)
        self.assertEqual(spy.calls, [])  # a new person reads only what the admission gives
        self.assertEqual(spy.displays, ["Enrolment words: carol/desk (a new person)"])
        self.assertIn(("carol", "desk"), admin.open().policy.computers)

        first, personal_pin = self.init()
        second = self.personal("b", "desktop")
        rid = enrol.request(second, personal_pin)
        self.assertEqual(enrol.approve_step(self.store("a"), rid), "answered")
        enrol.prove(second, rid, display=match)
        spy = Spy()
        enrol.approve(self.store("a"), rid, display=spy.display, allow=spy.allow)
        self.assertEqual(spy.calls, [])  # a personal store never opens the Allow window
        self.assertEqual(len(spy.displays), 1)


class JoinIdTest(AllowCase):
    def invite(self, play, wait=None, later=0):
        clock, said, spy = Clock(play), [], Spy()
        clock.now += later  # its requests then expire in a later whole second than any an earlier call left open
        kwargs = {"wait": wait} if wait is not None else {}
        try:
            computer = invite.invite_member(self.fresh_admin(), "bob", ["t-ops"], match, allow=spy.allow,
                                            join_id=JOIN_ID, say=said.append, clock=clock, sleep=clock.sleep,
                                            **kwargs)
        except (_Stop, SecretStoreError):
            computer = None
        return computer, said, spy

    def player(self, stores):
        """The joining computers: each makes its request at the first tick, then proves it once answered."""
        rids = {}

        def play(clock):
            for name, (store, request) in stores.items():
                if name not in rids:
                    rids[name] = enrol.request(store, self.pinned, clock.now, **request)
                    continue
                try:
                    enrol.prove(store, rids[name], display=match, now=clock.now)
                except SecretStoreError:
                    pass
            if clock.ticks > 30:
                raise _Stop()
        return play, rids

    def test_invite_member_prefers_the_join_id_falls_back_with_a_line_and_skips_rooted_requests(self):  # T15, E21
        no_join = invite.NO_JOIN_ID.format(login="bob")
        play, _rids = self.player({"with": (self.member("bob-j", "bob", "lapj"), {"join": JOIN_ID}),
                                   "without": (self.member("bob-n", "bob", "lapn"), {})})
        computer, said, spy = self.invite(play)  # (a)
        self.assertEqual(computer, "lapj")
        self.assertNotIn(no_join, said)
        self.assertEqual(len(spy.calls), 1)

        # (b) a 2.2.x joining computer: (a)'s computer without the join id asks again; its open request from (a) is
        # the one invite_member takes up first, and the new one replaces it (same login and computer)
        play, _rids = self.player({"old": (self.member("bob-n", "bob", "lapn"), {})})
        # 60 s on: a request's expires is a whole second and "newer" is strictly later, so the new request must not
        # land in (a)'s second; (a)'s request (LIFETIME 600 s) stays open through (b)'s 30 ticks of POLL
        computer, said, spy = self.invite(play, later=60)
        self.assertEqual(computer, "lapn", said)
        self.assertEqual(said.count(no_join), 1)
        self.assertEqual(len(spy.calls[0][1]), enrol.WORD_COUNT)

        play, rids = self.player({"rooted": (self.member("bob-r", "bob", "lapr"), {"root": True})})
        computer, said, spy = self.invite(play, wait=invite.POLL * 5)  # (c) his own by-key path
        self.assertIsNone(computer)
        self.assertNotIn(no_join, said)
        self.assertEqual(spy.calls, [])
        admin = self.fresh_admin().open()
        self.assertFalse((admin.clone / "requests" / f"{rids['rooted']}.answer.json").exists())

    def test_request_join_field_rules_pending_join_and_lines_placeholder(self):  # T16, E20, E30, X25, X26
        self.assertEqual(enrol.JOIN, "join")
        bob = self.member("bob-j", "bob", "lapj")
        rid = enrol.request(bob, self.pinned, join=JOIN_ID)
        dan = self.member("dan-pc", "dan", "desk")
        enrol.request(dan, self.pinned)
        admin = self.fresh_admin().open()
        planted = admin.clone / "requests" / f"{rid}.json"
        request = canonical.loads(planted.read_bytes())
        self.assertEqual(request["join"], JOIN_ID)
        now = request["expires"] - 60
        enrol.check_request(request, admin.policy.repository, now)  # accepted
        listed = {entry["login"]: entry for entry in enrol.pending(admin, now)}
        self.assertEqual((listed["bob"]["join"], listed["dan"]["join"]), (JOIN_ID, None))
        self.assertEqual([e["login"] for e in enrol.pending(admin, now)], sorted(listed))
        for bad in ("zz", 5):
            with self.subTest(join=bad):
                with self.assertRaisesRegex(SecretStoreError, "enrolment request malformed"):
                    enrol.check_request({**request, "join": bad}, admin.policy.repository, now)
        before = sorted(p.name for p in (admin.clone / "requests").iterdir())
        with self.assertRaisesRegex(SecretStoreError, "a join id is 16 hexadecimal characters"):
            enrol.request(self.member("bob-z", "bob", "lapz"), self.pinned, join="zz")
        self.assertEqual(sorted(p.name for p in (self.fresh_admin().open().clone / "requests").iterdir()), before)

        planted.write_bytes(canonical.dumps({**request, "join": "zz"}))  # E30: a malformed join in the clone
        self.assertNotIn("bob", [e["login"] for e in enrol.pending(admin, now)])
        self.assertIsNone(invite.open_request(admin, "bob", now, join_id=JOIN_ID))

        grant = enrol.Grant(request="ab" * 32, login="b{ob", computer="lap", keys={}, root=None, team="example-org",
                            existing=True, computers=("desk",), administrator=False, suspended=False,
                            templates=("ops",), reads=(), direct=0, expires=int(now) + 600)
        with self.assertRaisesRegex(SecretStoreError, "a window line kept a placeholder"):
            enrol.lines(grant, now)

    def test_a_request_with_join_is_malformed_to_a_2_2_checker_but_accepted_by_split_files(self):  # T25, E22
        rid = enrol.request(self.member("bob-j", "bob", "lapj"), self.pinned, join=JOIN_ID)
        admin = self.fresh_admin().open()
        request = canonical.loads((admin.clone / "requests" / f"{rid}.json").read_bytes())
        with self.assertRaisesRegex(SecretStoreError, "enrolment request malformed"):
            check_request_2_2(request, admin.policy.repository, request["expires"] - 60)
        # accept_rules.split_files admits a requests/<16hex>.json value that is a dict (96-104): the path and the shape
        self.assertTrue(accept_rules._REQUEST_PATH.fullmatch(f"requests/{rid}.json"))
        self.assertIsInstance(request, dict)
        self.assertEqual(json.loads(json.dumps(request))["join"], JOIN_ID)


def check_request_2_2(req, repository, now):
    """enrol.check_request as it is at 5749079 (skill 2.2.x): the shape test a 2.2.x approver runs."""
    if not isinstance(req, dict) or set(req) - {enrol.ROOT} != enrol.REQUEST_FIELDS or req["schema"] != 1 \
            or req["type"] != "enrol-request" or (enrol.ROOT in req and not isinstance(req[enrol.ROOT], str)):
        raise SecretStoreError("enrolment request malformed")
    return enrol.check_request(req, repository, now)


class InviteLineTest(unittest.TestCase):
    def test_invite_prints_the_join_line_and_emits_join_and_command(self):  # T24, E19, C8
        url, fingerprint = "https://github.com/example-org/brain-team-secrets.git", "c" * 64
        opened = mock.Mock(_pinned=fingerprint)
        opened._remote_url.return_value = url
        opened.policy.doc = {"people": {}}  # nobody yet: bob keeps the spelling typed (review 1, L5)
        store = mock.Mock()
        store.open.return_value = opened

        class GitHub:
            GitHubError = type("GitHubError", (Exception,), {})
            invited = []

            @staticmethod
            def repository_of(address):
                return "example-org/brain-team-secrets"

            @classmethod
            def invite(cls, repository, member, permission=None):
                cls.invited.append((repository, member))

            @staticmethod
            def pending(repository):  # the invitations GitHub lists, with its own spelling (review 1, L5)
                return ["bob"]
        events, spy, out = [], Spy(), io.StringIO()
        with mock.patch.object(invite, "check_can_invite"), \
                mock.patch.object(invite, "invite_member", return_value="lap") as member, \
                mock.patch.object(invite, "groups_of", return_value=["ops"]), \
                mock.patch("team_relay.document.clone_path", return_value=Path("/nonexistent-relay")), \
                contextlib.redirect_stdout(out):
            code = brain_secrets._invite(store, "bob", ["ops"], None, github=GitHub, allow=spy.allow,
                                         event=lambda kind, params=None: events.append((kind, params)))
        self.assertEqual(code, 0)
        join_id = member.call_args.kwargs.get("join_id")
        self.assertRegex(join_id or "", r"^[0-9a-f]{16}$")
        self.assertEqual(member.call_args.kwargs.get("allow"), spy.allow)
        self.assertNotIn("confirm", member.call_args.kwargs)
        command = f"brain-vault join --login bob --team {url} --team-fingerprint {fingerprint} --join {join_id}"
        kind, params = events[0]
        self.assertEqual(kind, "invitation")
        self.assertEqual((params["join"], params["command"]), (join_id, command))
        self.assertEqual(params["expect"], brain_secrets._expect())


class OwnWordingTest(unittest.TestCase):
    def test_own_path_lines_name_no_administrator(self):  # T27, E28, C11
        self.assertEqual(invite.OWN_SOURCE, "the four words on your new computer's screen")
        self.assertEqual(invite.SEND_SOURCE, "the four words {login} sends you")
        self.assertEqual(invite.WINDOW_OPEN, "The words window is open for {login}/{computer}: compare it with {source}.")
        self.assertEqual(inspect.signature(invite.invite_member).parameters["source"].default, invite.SEND_SOURCE)
        own = invite.WINDOW_OPEN.format(login="bob", computer="lap", source=invite.OWN_SOURCE)
        self.assertNotIn("sends you", own)
        self.assertNotIn("administrator", own)
        source = (SCRIPTS / "own_computer.py").read_text("utf-8")
        self.assertEqual(source.count("source=invite.OWN_SOURCE"), 2)  # both invite_member calls of add_computer
        brain = (SCRIPTS / "brain_secrets.py").read_text("utf-8")
        self.assertNotIn("OWN_SOURCE", brain)  # _invite passes nothing: SEND_SOURCE


if __name__ == "__main__":
    unittest.main()
