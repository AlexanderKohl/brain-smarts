"""Card CARD-20261211-054345 (own second computer joins the team store with no typed login), tests T1-T8 and
T13-T23 (T9 is in test_secret_window.py, T7 in test_vault_c_rerun.py; T10-T12 are existing files). The rule (C8):
the team step is silent only inside the same add_computer call in which this skill's own words window, with the
team reach in its body, returned True for these keys; every resume, rerun, supplied display and reach-None path is
today's, with the Allow window where the login was typed (card CARD-20261212-090217, C3, C6). Real throwaway stores (test_vault_c_own_computer.py's case), the other computer's
steps played in the approver's sleep; invite._show is replaced by a recorder, so no window is ever shown. Every
name and value is fictional."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import ast
import contextlib
import inspect
import time
import unittest
from pathlib import Path
from unittest import mock

from test_secret_store_store import setUpModule, tearDownModule  # noqa: F401
from test_secret_store_team import match
from test_secret_store_invite import Clock, InviteCase
from test_vault_c_own_computer import NEW, PERSON, SCRIPTS, OwnComputerCase, signed_with
import test_vault_c_rerun as rerun

import brain_vault_join  # noqa: E402 (scripts on the path through test_vault_c_own_computer)
import own_computer  # noqa: E402
from secret_store import SecretStoreError, enrol, invite  # noqa: E402

FIVE = {"login", "computer", "keys", "team_fingerprint", "steps"}
OLD_ENDED = "The enrolment request ended without enrolling this computer; making a new one (new words)."


def need(case, module, *names):
    """The card's new names, as an assertion (a failure that names the contract item), not an AttributeError."""
    for name in names:
        case.assertTrue(hasattr(module, name), f"{module.__name__}.{name} is missing (card C1/C4/C8)")
    return [getattr(module, name) for name in names]


def needs_keyword(case, function, name):
    case.assertIn(name, inspect.signature(function).parameters,
                  f"{function.__qualname__} has no keyword {name} (card C1/C2/C2a)")


class Stop(Exception):
    pass


def requests_in(store):
    """The request ids in a store's clone, oldest name first (request files only, not answers or proofs)."""
    store.open()
    folder = store.clone / "requests"
    return sorted(p.stem for p in folder.glob("*.json") if "." not in p.stem) if folder.is_dir() else []


class OwnLoginCase(OwnComputerCase):
    def setUp(self):
        super().setUp()
        self.events, self.intros, self.prompts = [], [], []

    def say(self, line):
        self.said.append(line)
        self.events.append(("say", line))

    def no_login(self, body, words, note):
        raise AssertionError(f"the silent cell opened the Allow window: {body}")

    def no_ask(self, prompt):
        raise AssertionError(f"asked: {prompt}")

    def allowing(self, answer):
        """The Allow window where the login was typed (card CARD-20261212-090217): records and answers."""
        def allow(body, words, note):
            self.prompts.append((list(body), words, note))
            return answer
        return allow

    def own_windows(self, answer=True):
        """invite._show replaced: records the intro of our own words window and answers for it."""
        def show(intro, compare, still_open=None):
            self.intros.append(intro)

            def display(title, words):
                self.windows.append(title)
                self.events.append(("window", intro))
                return answer
            return display
        return mock.patch.object(invite, "_show", show)

    def team_only(self):
        """The new computer, already in the personal store: its team request, then its proof."""
        def step(_clock):
            if "team" not in self.rids:
                self.rids["team"] = enrol.request(self.new_team, self.team_pin, root=True)
            elif "team-proved" not in self.rids:
                try:
                    enrol.prove(self.new_team, self.rids["team"], display=match)
                except SecretStoreError:
                    return
                self.rids["team-proved"] = True
        return step

    def run_add(self, display, allow, clock, answer=True, team=None):
        """add_computer with our own window recorded (display None) or the given display; enrol_expected wrapped."""
        with contextlib.ExitStack() as stack:
            stack.enter_context(self.own_windows(answer))
            stack.enter_context(mock.patch("secret_window.show_words",
                                           side_effect=AssertionError("a real window would open")))
            stack.enter_context(mock.patch("secret_window.show_allow",
                                           side_effect=AssertionError("a real Allow window would open")))
            self.by_key = stack.enter_context(mock.patch.object(invite, "enrol_expected",
                                                                wraps=invite.enrol_expected))
            return own_computer.add_computer(self.personal, display, wait=invite.POLL * 20, ask=self.no_ask,
                                             allow=allow,
                                             say=self.say, team=self.team if team is None else team,
                                             relay_clone=self.root / "no-relay", clock=clock, sleep=clock.sleep)

    def team_has_new(self):
        return (PERSON, NEW) in self.team.open().policy.computers

    def no_new_line(self):
        no_question = getattr(own_computer, "NO_QUESTION", None)
        self.assertFalse(any("Enrolling your computer" in line for line in self.said), self.said)
        self.assertNotIn(no_question, self.said)

    def save_five(self, **extra):
        own_computer._save_record(self.personal.open(), {
            "login": PERSON, "computer": NEW, "keys": self.keys_of(self.personal),
            "team_fingerprint": self.team_pin, "steps": ["personal"], **extra})


class SilentCellTest(OwnLoginCase):
    def test_terminal_first_run_shows_reach_then_silent_team_step(self):  # T1, E1
        team_reach, no_question, admin_clause = need(self, own_computer, "TEAM_REACH", "NO_QUESTION", "ADMIN_CLAUSE")
        (own_reach,) = need(self, enrol, "OWN_REACH")
        team_opened = self.team.open()
        self.assertIn(PERSON, team_opened.policy.doc["administrators"])  # the fixture: the person administers it
        reach = team_reach.format(repository=own_computer.team_name(team_opened), login=PERSON,
                                  admin=admin_clause.format(login=PERSON))
        self.assertEqual(self.run_add(None, self.no_login, Clock(self.play())), 1)  # 1: no relay here
        self.assertEqual(self.intros, [invite.CHECK_WORDS + " " + reach])
        self.assertIn(f"({PERSON} is an administrator of it)", self.intros[0])
        self.assertNotIn("{", self.intros[0])
        self.assertNotIn("}", self.intros[0])
        self.assertLess(self.events.index(("say", reach)), self.events.index(("window", self.intros[0])))
        self.assertEqual(len(self.windows), 1)  # one window in all
        kwargs = self.by_key.call_args.kwargs
        self.assertIs(kwargs.get("informed"), True)
        self.assertIsNone(kwargs.get("display"))
        self.assertEqual(kwargs.get("allow"), self.no_login)  # a bound method: equal, never the same object
        line = own_reach.format(computer=NEW, login=PERSON, mark="an administrator")
        self.assertLess(self.said.index(no_question), self.said.index(line))
        self.assertTrue(self.team_has_new())
        self.assertEqual(self.keys_of(self.team), self.keys_of(self.personal))
        record = self.record()
        self.assertEqual(set(record), FIVE)
        self.assertEqual(record["steps"], ["personal", "team"])

    def test_non_administrator_mark_in_both_texts(self):  # T2, E2
        team_reach, = need(self, own_computer, "TEAM_REACH")
        (own_reach,) = need(self, enrol, "OWN_REACH")
        real_open = self.team.open
        policy_type = type(real_open().policy)  # this computer's key stays an administrator's (enrol._check_approver)

        def open_without_admin(*args, **kwargs):  # the person is not in administrators; this computer still is one
            result = real_open(*args, **kwargs)
            doc = self.team.policy.doc
            doc["administrators"] = [name for name in doc["administrators"] if name != PERSON]
            return result
        with mock.patch.object(self.team, "open", side_effect=open_without_admin), \
                mock.patch.object(own_computer, "_is_admin", return_value=True), \
                mock.patch.object(invite.team_ops, "_require_admin", return_value=None), \
                mock.patch.object(policy_type, "is_admin_key", return_value=True):
            repository = own_computer.team_name(self.team.open())
            self.run_add(None, self.no_login, Clock(self.play()))
        reach = team_reach.format(repository=repository, login=PERSON, admin="")
        self.assertEqual(self.intros, [invite.CHECK_WORDS + " " + reach])
        self.assertNotIn("is an administrator of it", self.intros[0])
        self.assertIn(own_reach.format(computer=NEW, login=PERSON, mark="not an administrator"), self.said)
        self.assertTrue(self.team_has_new())

    def test_terminal_first_run_window_false_enrols_nothing_and_informs_nothing(self):  # T13, E4
        with self.assertRaises(SecretStoreError):
            self.run_add(None, self.no_login, Clock(self.play()), answer=False)
        self.assertTrue(any("the words did not match (1 of 3)" in line for line in self.said), self.said)
        self.assertNotIn((PERSON, NEW), self.personal.open().policy.computers)
        self.assertFalse(self.team_has_new())
        self.by_key.assert_not_called()  # no team step runs
        self.no_new_line()


    def test_a_computer_already_named_without_a_window_is_not_informed(self):  # review finding 1 of 9d9f79a
        self.enrol(self.personal, self.new_personal, self.pinned)  # NEW is named; the team store lacks it
        seen = {}

        def early_return(*args, **kwargs):  # invite_member's early return: a named computer, no window, no approve
            return NEW

        def team_step(*args, **kwargs):
            seen.update(kwargs)
            raise Stop()
        with mock.patch.object(own_computer, "_personal_not_team", return_value=[]), \
                mock.patch.object(invite, "invite_member", side_effect=early_return), \
                mock.patch.object(invite, "enrol_expected", side_effect=team_step):
            with self.assertRaises(Stop):
                own_computer.add_computer(self.personal, None, wait=invite.POLL * 20, allow=self.no_login,
                                          say=self.say, team=self.team, relay_clone=self.root / "no-relay",
                                          clock=Clock(self.team_only()), sleep=lambda s: None)
        self.assertIn("informed", seen)
        self.assertIs(seen["informed"], False)
        self.assertNotIn(own_computer.NO_QUESTION, self.said)


class SignatureTest(OwnLoginCase):
    def test_informed_needs_expected_and_signatures(self):  # T4, E1, X15
        needs_keyword(self, enrol.approve, "informed")
        needs_keyword(self, invite.enrol_expected, "informed")
        needs_keyword(self, invite.enrol_expected, "allow")
        needs_keyword(self, invite.invite_member, "intro")
        self.assertIs(inspect.signature(enrol.approve).parameters["informed"].default, False)
        self.assertIs(inspect.signature(invite.enrol_expected).parameters["informed"].default, False)
        self.assertIsNone(inspect.signature(invite.invite_member).parameters["intro"].default)
        with self.assertRaisesRegex(ValueError, "^informed needs expected$"):
            enrol.approve(self.team, "fictional-request", informed=True)

    def test_informed_true_has_exactly_one_caller(self):  # T22
        found, literal = [], []
        for path in sorted(SCRIPTS.rglob("*.py")):
            tree = ast.parse(path.read_text("utf-8"))
            definitions = {(path.name, "approve"), (path.name, "enrol_expected")} & {
                ("enrol.py", "approve"), ("invite.py", "enrol_expected")}
            for function in [n for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)] + [tree]:
                inside = (path.name, getattr(function, "name", "")) in definitions
                for call in ast.walk(function):
                    if not isinstance(call, ast.Call):
                        continue
                    for keyword in call.keywords:
                        if keyword.arg != "informed":
                            continue
                        if isinstance(keyword.value, ast.Constant) and keyword.value.value is True:
                            literal.append((path.name, call.lineno))
                        if not inside:
                            name = getattr(call.func, "attr", getattr(call.func, "id", ""))
                            found.append((path.name, name, call.lineno))
        found = sorted(set(found))
        outside = [f for f in found if not any(
            f[0] == d[0] and f[2] in self._lines_of(d) for d in (("enrol.py", "approve"), ("invite.py", "enrol_expected")))]
        self.assertEqual(literal, [], "no scripts/ file passes informed=True literally")
        self.assertEqual(len(outside), 1, f"informed= as a call argument: {outside}")
        self.assertEqual(outside[0][:2], ("own_computer.py", "enrol_expected"))

    @staticmethod
    def _lines_of(definition):
        file, name = definition
        path = next(SCRIPTS.rglob(file))
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(node, ast.FunctionDef) and node.name == name:
                return range(node.lineno, node.end_lineno + 1)
        return range(0)


class KeyChecksTest(OwnLoginCase):
    def enrolled_personally(self):
        self.enrol(self.personal, self.new_personal, self.pinned)
        return enrol.Expected(NEW, self.keys_of(self.personal), self.team_pin)

    def test_other_keys_computer_or_root_are_never_approved(self):  # T5, E5, E6
        needs_keyword(self, invite.enrol_expected, "informed")
        expected = self.enrolled_personally()
        lap = self.member("c", PERSON, "lap")
        rids = [enrol.request(lap, self.team_pin, root=True)]
        with signed_with(None):
            rids.append(enrol.request(self.new_team, self.team_pin))
        with signed_with("0" * 64):
            rids.append(enrol.request(self.new_team, self.team_pin, root=True))
        clock = Clock()
        with self.assertRaisesRegex(SecretStoreError, "finished within"):
            invite.enrol_expected(self.team, PERSON, expected, allow=self.no_login, say=self.say, informed=True,
                                  wait=invite.POLL * 5, clock=clock, sleep=clock.sleep)
        for rid in rids:
            self.assertFalse((self.team.clone / "requests" / f"{rid}.answer.json").exists())
        rid = enrol.request(lap, self.team_pin, root=True)  # one that reaches approve: X3, nothing enrolled
        enrol.answer(self.team, rid)
        enrol.prove(lap, rid, display=match)
        with self.assertRaisesRegex(SecretStoreError, "1 of 3"):
            enrol.approve(self.team, rid, allow=self.no_login, say=self.say, expected=expected, informed=True)
        self.assertNotIn((PERSON, "lap"), self.team.open().policy.computers)
        self.assertFalse(self.team_has_new())
        with signed_with("0" * 64):
            rid = enrol.request(self.new_team, self.team_pin, root=True)
        with self.assertRaisesRegex(SecretStoreError, enrol.WRONG_ROOT):  # X4
            enrol.approve_step(self.team, rid)

    def test_expiry_sentence_names_the_path(self):  # T6, E7, X6, X7
        silent, words = need(self, enrol, "EXPIRED_SILENT", "EXPIRED_WORDS")
        needs_keyword(self, enrol.approve, "informed")
        self.assertEqual(words, "the enrolment request expired while the words were compared; start a new one")
        expected = self.enrolled_personally()
        cases = ((dict(informed=True, allow=self.no_login), silent),  # the silent cell
                 (dict(allow=self.allowing(True)), silent),  # a resume: the Allow window, no words in it
                 (dict(display=match, allow=self.allowing(True)), words))  # the words were in the window
        for kwargs, sentence in cases:
            rid = enrol.request(self.new_team, self.team_pin, root=True)
            enrol.answer(self.team, rid)
            enrol.prove(self.new_team, rid, display=match)
            expires = enrol._read(self.new_team, f"requests/{rid}.json")["expires"]
            times = iter([time.time()] + [expires + 1] * 20)  # valid at the proof, past it before the commit
            with self.assertRaises(SecretStoreError) as caught:
                enrol.approve(self.team, rid, clock=lambda: next(times), say=self.say, expected=expected, **kwargs)
            self.assertEqual(str(caught.exception), sentence)
            self.assertIsNone(enrol._load_pending(self.team, rid))  # the attempt ended
            self.assertFalse(self.team_has_new())


class ReachLineTest(OwnLoginCase):
    def test_reach_line_reads_signed_policy_only_and_the_window_intro_carries_it(self):  # T16, E17
        (reach_line,) = need(self, own_computer, "reach_line")
        team_reach, admin_clause = need(self, own_computer, "TEAM_REACH", "ADMIN_CLAUSE")

        class Verified:
            def __init__(self, administrators):
                self.policy = type("Policy", (), {"repository": "fictional-team-repo",
                                                  "doc": {"administrators": administrators, "people": {}}})()

            config = {}  # no team_repo_url: the name falls back to the signed policy's repository id

            @property
            def clone(self):
                raise AssertionError("reach_line read the clone")

        with mock.patch.object(own_computer, "_is_admin", return_value=True):
            self.assertEqual(reach_line(Verified([PERSON]), PERSON), team_reach.format(
                repository="fictional-team-repo", login=PERSON, admin=admin_clause.format(login=PERSON)))
            self.assertEqual(reach_line(Verified([]), PERSON),
                             team_reach.format(repository="fictional-team-repo", login=PERSON, admin=""))
            self.assertIsNone(reach_line(None, PERSON))
        with mock.patch.object(own_computer, "_is_admin", return_value=False):
            self.assertIsNone(reach_line(Verified([PERSON]), PERSON))
        named = Verified([PERSON])
        named.config = {"team_repo_url": "https://github.com/fictional-owner/brain-team-secrets.git"}
        with mock.patch.object(own_computer, "_is_admin", return_value=True):  # the name is display only
            self.assertEqual(reach_line(named, PERSON), team_reach.format(
                repository="fictional-owner/brain-team-secrets", login=PERSON,
                admin=admin_clause.format(login=PERSON)))
        for url in ("git@github.com:fictional-owner/brain-team-secrets.git",
                    "C:\\fictional\\fictional-owner\\brain-team-secrets.git"):
            named.config = {"team_repo_url": url}
            self.assertEqual(own_computer.team_name(named), "fictional-owner/brain-team-secrets")
        self.run_add(None, self.no_login, Clock(self.play()))
        self.assertEqual(self.intros[0], invite.CHECK_WORDS + " " + reach_line(self.team.open(), PERSON))

    def test_an_unverifiable_team_store_stops_before_the_reach_and_the_window(self):  # T17, E18
        class Unverifiable:
            def open(self):
                raise SecretStoreError("fictional: the team policy chain does not verify")
        with mock.patch.object(own_computer, "reach_line", side_effect=AssertionError("reach_line called"),
                               create=True):
            with self.assertRaisesRegex(SecretStoreError, "does not verify"):
                self.run_add(None, self.no_login, Clock(self.play()), team=Unverifiable())
        self.assertEqual(self.intros, [])
        self.assertEqual(self.windows, [])
        self.assertIsNone(self.record())

    def test_reach_none_means_plain_intro_and_no_team_line(self):  # T19, E20
        with mock.patch.object(own_computer, "_is_admin", return_value=False):
            self.assertEqual(self.run_add(None, self.no_login, Clock(self.play(team_too=False))), 1)
        self.assertEqual(self.intros, [invite.CHECK_WORDS])
        self.assertIn(own_computer.TEAM_BY_INVITE.format(login=PERSON, computer=NEW), self.said)
        self.assertFalse(any("also enrols this computer in the team store" in line for line in self.said))
        self.assertEqual(set(self.record()), FIVE)
        self.no_new_line()


class NoTeamStoreTest(OwnLoginCase):
    def test_reach_none_without_a_team_store(self):  # T19, E20 (no team store configured)
        clock = Clock(self.play(team_too=False))
        with self.own_windows(True), mock.patch.object(own_computer, "_team_of", return_value=None):
            self.assertEqual(own_computer.add_computer(self.personal, None, wait=invite.POLL * 20,
                                                       allow=self.no_login, say=self.say,
                                                       relay_clone=self.root / "no-relay", clock=clock,
                                                       sleep=clock.sleep), 0)
        self.assertEqual(self.intros, [invite.CHECK_WORDS])
        self.assertFalse(any("team store" in line for line in self.said), self.said)
        self.assertIsNone(self.record())


class TodaysPathsTest(OwnLoginCase):
    def test_terminal_no_record_rerun_is_todays_window_and_the_allow(self):  # T3, E3; card CARD-20261212-090217 X16
        self.enrol(self.personal, self.new_personal, self.pinned)
        with self.assertRaisesRegex(SecretStoreError, enrol.REFUSED):
            self.run_add(None, self.allowing(False), Clock(self.team_only()))
        self.assertIn(invite.OWN_TEAM_CHECK, self.said)
        self.assertTrue(self.intros)
        self.assertEqual(set(self.intros), {invite.OWN_TEAM_CHECK})
        self.assertTrue(self.prompts)
        self.assertIsNot(self.by_key.call_args.kwargs.get("informed", False), True)
        self.assertFalse(self.team_has_new())
        self.rids.clear()
        self.run_add(None, self.allowing(True), Clock(self.team_only()))
        self.assertTrue(self.team_has_new())
        self.no_new_line()

    def test_terminal_resume_shows_the_allow_window(self):  # T18, E16, E23, E25; card CARD-20261212-090217 E13
        self.enrol(self.personal, self.new_personal, self.pinned)
        self.save_five()  # E1's run died after the press: the record says ["personal"]
        with self.assertRaisesRegex(SecretStoreError, enrol.REFUSED):
            self.run_add(None, self.allowing(False), Clock(self.team_only()))
        self.assertTrue(any(line.startswith(f"Resuming the enrolment of {PERSON}/{NEW}") for line in self.said))
        self.assertEqual(self.intros, [])  # no words window
        self.assertTrue(self.prompts)  # the Allow window
        self.assertFalse(self.team_has_new())
        self.no_new_line()
        self.rids.clear()
        self.run_add(None, self.allowing(True), Clock(self.team_only()))
        self.assertTrue(self.team_has_new())
        self.no_new_line()

    def test_no_file_content_makes_the_team_step_silent(self):  # T20, E19; card CARD-20261212-090217 T14, E29
        self.enrol(self.personal, self.new_personal, self.pinned)
        for extra in ({}, {"reach_shown": True}, {"informed": True}):
            for display in (None, self.window):
                self.save_five(**extra)
                self.rids.clear()
                allow = AllowSpy(answer=False)
                with self.assertRaises(SecretStoreError):
                    self.run_allow(display, allow, Clock(self.team_only()))
                self.assertEqual(len(allow.calls), 1, (extra, display))  # the Allow window, never silent
                self.assertIsNot(self.by_key.call_args.kwargs.get("informed", False), True)
                self.assertFalse(self.team_has_new(), (extra, display))
                self.no_new_line()

    def test_page_style_first_run_is_todays_run(self):  # T21, E21, E25
        self.assertEqual(self.run_add(self.window, self.allowing(True), Clock(self.play())), 1)
        self.assertEqual(len(self.windows), 1)
        self.assertTrue(self.windows[0].endswith("another computer of yours"))
        self.assertEqual(self.intros, [])
        self.assertEqual(len(self.prompts), 1)
        self.assertTrue(self.team_has_new())
        self.no_new_line()
        self.assertFalse(any("also enrols this computer" in line for line in self.said))

    def test_page_style_first_run_with_a_refusal_enrols_nothing(self):  # T21, E22; card CARD-20261212-090217 X16
        with self.assertRaisesRegex(SecretStoreError, enrol.REFUSED):
            self.run_add(self.window, self.allowing(False), Clock(self.play()))
        self.assertFalse(any("(1 of 3)" in line for line in self.said), self.said)  # no mismatch counted
        self.assertFalse(self.team_has_new())
        self.no_new_line()


class OwnFollowTest(OwnComputerCase):
    def join(self, step):
        lines = []
        clock = Clock(step)
        with self.assertRaises(Stop):
            invite.join_team(self.new_team, self.team_pin, match, root=True, after_words=None, say=lines.append,
                             clock=clock, sleep=clock.sleep)
        return lines

    def test_follow_says_answered_and_ended_without_new_words_when_no_window(self):  # T8, E10
        answered, ended_answered = need(self, invite, "ANSWERED", "ENDED_ANSWERED")
        seen = {}

        def step(clock):
            rids = requests_in(self.team)
            if "answered" not in seen:
                seen["answered"] = rids[-1]
                enrol.answer(self.team, rids[-1], clock.now)
            elif "expired" not in seen:
                seen["expired"] = True
                clock.now += enrol.LIFETIME + 1  # the request expires unapproved
            elif set(rids) - {seen["answered"]}:  # ids are random: the new one need not sort last
                seen["new"] = sorted(set(rids) - {seen["answered"]})[0]
                raise Stop
        lines = self.join(step)
        self.assertEqual(lines.count(answered), 1)
        self.assertIn(ended_answered, lines)
        self.assertLess(lines.index(answered), lines.index(ended_answered))
        self.assertFalse(any("new words" in line for line in lines), lines)
        self.assertIn(enrol.ROOT, enrol._read(self.new_team, f"requests/{seen['new']}.json"))

    def test_first_observation_with_answer_present_says_ended_answered(self):  # T15, E15, X11
        ended_answered, ended_unanswered = need(self, invite, "ENDED_ANSWERED", "ENDED_UNANSWERED")
        seen = {}

        def step(clock):
            rids = requests_in(self.team)
            if "first" not in seen:
                seen["first"] = rids[-1]
                enrol.answer(self.team, rids[-1], clock.now)
                clock.now += enrol.LIFETIME + 1  # first observation: already expired, the answer present
            elif set(rids) - {seen["first"]}:  # ids are random: the new one need not sort last
                raise Stop
        lines = self.join(step)
        self.assertIn(ended_answered, lines)
        self.assertNotIn(ended_unanswered, lines)

        def join_own(setup):
            for line in lines:
                setup.say("    " + line)
            return ["ops"]
        code, said, _err = rerun.OlderVersionTest("run_main").run_main(join_own)
        self.assertEqual(code, 0)
        self.assertFalse(any(brain_vault_join.OLDER_VERSION in line for line in said))


class ColleagueJoinTest(InviteCase):
    def test_a_colleague_join_says_todays_lines_only(self):  # T14, E14
        rid = {}

        def play(clock):
            self.admin.open()
            if "id" not in rid:
                found = invite.open_request(self.admin, "bob", clock.now)
                if found:
                    rid["id"] = found[0]
                    enrol.answer(self.admin, found[0], clock.now)
            elif "done" not in rid and (self.admin.clone / "requests" / f"{rid['id']}.proof.json").exists():
                enrol.approve(self.admin, rid["id"], match, clock.now)
                invite._admit(self.admin, "bob", ["ops"], self.said.append)
                rid["done"] = True
        lines, clock = [], Clock(play)
        member = self.member("bob-pc", "bob", "desk")
        invite.join_team(member, self.pinned, match, say=lines.append, clock=clock, sleep=clock.sleep)
        self.assertEqual(lines[:2], [invite.REQUESTED, invite.SEND_AFTER])
        self.assertNotIn(getattr(invite, "ANSWERED", None), lines)
        self.assertFalse(any("ended" in line for line in lines), lines)

    def test_a_colleague_ended_request_says_the_whole_new_sentence(self):  # T23, E26, X10
        ended_unanswered, = need(self, invite, "ENDED_UNANSWERED")
        member, seen, lines = self.member("bob-pc", "bob", "desk"), {}, []

        def play(clock):
            rids = requests_in(self.admin)
            if "first" not in seen:
                seen["first"] = rids[-1]
                clock.now += enrol.LIFETIME + 1  # ended before any answer
            elif set(rids) - {seen["first"]}:  # ids are random: the new one need not sort last
                raise Stop
        clock = Clock(play)
        with self.assertRaises(Stop):
            invite.join_team(member, self.pinned, match, say=lines.append, clock=clock, sleep=clock.sleep)
        whole = ended_unanswered + " It will show new words."
        self.assertEqual(whole, "The enrolment request ended before any computer answered it; making a new one. "
                                "It will show new words.")
        self.assertIn(whole, lines)
        self.assertNotIn(OLD_ENDED, lines)
        self.assertNotIn(getattr(invite, "ANSWERED", None), lines)


class AllowSpy:
    """Card CARD-20261212-090217 C2's window: records body, words and note, answers as told."""
    def __init__(self, answer=True):
        self.answer, self.calls = answer, []

    def __call__(self, body, words, note):
        self.calls.append((list(body), None if words is None else list(words), note))
        return self.answer


def _run_allow(self, display, allow, clock, team=None):
    """add_computer with allow= and ask= (card CARD-20261212-090217 C6): no confirm, no input."""
    def no_ask(prompt):
        raise AssertionError(f"asked: {prompt}")
    with contextlib.ExitStack() as stack:
        stack.enter_context(self.own_windows(True))
        stack.enter_context(mock.patch("secret_window.show_words",
                                       side_effect=AssertionError("a real window would open")))
        stack.enter_context(mock.patch("secret_window.show_allow", create=True,
                                       side_effect=AssertionError("a real Allow window would open")))
        self.by_key = stack.enter_context(mock.patch.object(invite, "enrol_expected", wraps=invite.enrol_expected))
        return own_computer.add_computer(self.personal, display, wait=invite.POLL * 20, ask=no_ask, allow=allow,
                                         say=self.say, team=self.team if team is None else team,
                                         relay_clone=self.root / "no-relay", clock=clock, sleep=clock.sleep)


OwnLoginCase.run_allow = _run_allow
PERSONAL_SENTENCE = "Your computers all read the same entries; nothing more to do here."


class AllowPathsTest(OwnLoginCase):
    """Card CARD-20261212-090217 T12: E12 (the silent cell unchanged), E13 and E14 (a resume: one Allow window, no
    words), E15 (the ordinary rerun: one Allow window with the words)."""
    def test_terminal_resume_and_ordinary_rerun_show_the_allow_window(self):  # T12, E12-E15
        import secret_window
        allow = AllowSpy()
        self.assertEqual(self.run_allow(None, allow, Clock(self.play())), 1)  # E12: the silent cell
        self.assertEqual(allow.calls, [])
        self.assertIn(PERSONAL_SENTENCE, self.said)
        self.assertNotIn(invite.KEEPS.format(login=PERSON), self.said)
        self.assertTrue(self.team_has_new())

    def test_a_resume_shows_one_allow_window_without_words_and_a_refusal_keeps_the_record(self):  # T12, E13, E14
        import secret_window
        self.enrol(self.personal, self.new_personal, self.pinned)
        self.save_five()
        refused = AllowSpy(answer=False)
        with self.assertRaisesRegex(SecretStoreError, "refused in the Allow window; nothing was enrolled"):
            self.run_allow(None, refused, Clock(self.team_only()))  # E14
        self.assertEqual(len(refused.calls), 1)
        self.assertEqual(self.record()["steps"], ["personal"])
        self.assertFalse(self.team_has_new())
        self.rids.clear()
        allow = AllowSpy()
        self.run_allow(None, allow, Clock(self.team_only()))  # E13: the rerun shows the window again
        self.assertEqual(len(allow.calls), 1)
        body, words, note = allow.calls[0]
        self.assertIsNone(words)
        self.assertEqual(note, secret_window.ALLOW_OWN)
        self.assertEqual(body[0], f"Person: {PERSON} (an administrator of the team store)")
        kwargs = self.by_key.call_args.kwargs
        self.assertIsNone(kwargs.get("display"))
        self.assertIsNot(kwargs.get("informed", False), True)
        self.assertEqual(self.windows, [])  # no words window
        self.assertTrue(self.team_has_new())
        self.no_new_line()  # OWN_REACH and NO_QUESTION are not said

    def test_an_ordinary_rerun_shows_one_allow_window_with_the_words(self):  # T12, E15
        self.enrol(self.personal, self.new_personal, self.pinned)
        allow = AllowSpy()
        self.run_allow(None, allow, Clock(self.team_only()))
        self.assertIn(invite.OWN_TEAM_CHECK, self.said)
        self.assertEqual(len(allow.calls), 1)
        body, words, note = allow.calls[0]
        self.assertEqual(len(words), enrol.WORD_COUNT)
        self.assertIsNone(note)
        self.assertEqual(self.windows, [])  # the words are in the Allow window: _show's window is never called
        self.assertTrue(self.team_has_new())
        self.no_new_line()


if __name__ == "__main__":
    unittest.main()
