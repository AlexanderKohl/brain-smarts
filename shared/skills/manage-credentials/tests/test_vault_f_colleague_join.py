"""Card CARD-20261212-090217 (stage 2a), slice S2: the colleague's one join, brain-vault join --login L --team URL
--team-fingerprint F --join ID (C8): no question is asked, the GitHub login is checked first, the join record
checkpoint_dir/enrolment/join-<ID>.json goes open, consumed or cancelled, a stop reports what was granted from the
stores, and the join id reaches invite.join_team through Setup.join. With E19 and E32 on the administrator's side:
an existing person's new computer is answered through the invitation's join id, its words in the Allow window, and
never admitted to a template (C5); ThreeRunsTest plays E19's three runs on one set of stores. A fake Setup or test_setup_store.py's FakeSetup on the joining side; real
throwaway stores on the administrator's side. Every name and value is fictional."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import contextlib
import io
import json
import shutil
import sys
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

from test_secret_store_invite import Clock
from test_secret_store_store import setUpModule, tearDownModule  # noqa: F401
from test_secret_store_team import TeamCase, match
from test_setup_store import FakeGitHub, FakeSetup
from test_stage2_documents_access import THIRD, to_templates
from test_vault_f_allow import JOIN_ID, Spy, _Stop
from test_vault_c_own_computer import NEW as OWN_NEW, PERSON as OWN_PERSON, TeamByInviteCase

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import brain_vault_join  # noqa: E402
import console_check  # noqa: E402
import own_computer  # noqa: E402
import setup_store  # noqa: E402
from secret_store import SecretStoreError, enrol, invite  # noqa: E402
from secret_store import team as team_ops  # noqa: E402
from team_relay import join as relay_join  # noqa: E402

URL, TEAM_FP = "https://github.com/example-org/brain-team-secrets.git", "b" * 64
OTHER_ID = "aaaaaaaaaaaaaaaa"
STEPS = ["login", "personal", "team", "relay", "agent"]
GRANTED_NONE = "Granted so far: personal store yes; team store no; relay no. Paste the same line again to continue."


def line(join_id=JOIN_ID, login="bob"):
    return ["--login", login, "--team", URL, "--team-fingerprint", TEAM_FP, "--join", join_id]


class ColleagueCase(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp())
        self.addCleanup(shutil.rmtree, self.root, ignore_errors=True)
        self.state = self.root / "state"
        self.lines = []
        self.personal_made = False

    def make_setup(self, person="bob", existing=False, own_ready=None):
        """A Setup stand-in: the stores' state folder is self.state, whichever accessor main uses."""
        setup = mock.MagicMock()
        setup.tray = False
        setup.person.return_value = person
        setup.own_store_ready.side_effect = lambda: self.personal_made if own_ready is None else own_ready
        setup.joins_existing_store.return_value = existing
        setup.personal_store.side_effect = lambda *a, **k: setattr(self, "personal_made", True)
        setup.ask.side_effect = AssertionError("a question was asked")
        setup.say.side_effect = self.lines.append
        setup.join.return_value = ["ops"]
        setup.checkpoint_dir = self.state
        config = {"person": person, "computer": "lap"}
        team = types.SimpleNamespace(checkpoint_dir=self.root / "team-state", config=config,
                                     policy=types.SimpleNamespace(computers=set(), doc={"people": {}, "templates": {}}))
        team.open = lambda *a, **k: team
        personal = types.SimpleNamespace(checkpoint_dir=self.state, config=config)
        setup.stores.return_value = (personal, team)
        setup.config.return_value = {"checkpoint_dir": str(self.state)}
        return setup

    def run_main(self, words, setup):
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(console_check, "console_stdin", return_value=True), \
                mock.patch.object(relay_join, "admitted", return_value=False), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = brain_vault_join.main(words, setup=setup)
        return code, "\n".join([*self.lines, out.getvalue(), err.getvalue()])

    def records(self):
        return {p.name: json.loads(p.read_text("utf-8")) for p in self.root.rglob("join-*.json")}

    def record(self, join_id=JOIN_ID):
        found = self.records()
        self.assertIn(f"join-{join_id}.json", found, found)
        path = next(self.root.rglob(f"join-{join_id}.json"))
        self.assertEqual(path.parent.name, "enrolment")
        return found[f"join-{join_id}.json"]


class ColleagueLineTest(ColleagueCase):
    def test_colleague_line_asks_nothing_and_consumes_the_record(self):  # T20, E23
        setup = self.make_setup()
        code, text = self.run_main(line(), setup)
        self.assertEqual(code, 0, text)
        setup.ask.assert_not_called()
        setup.personal_store.assert_called_once()  # the recovery words window
        self.assertEqual(setup.join.call_args.args[:2], (URL, TEAM_FP))
        self.assertEqual(setup.join.call_args.kwargs.get("join_id"), JOIN_ID)
        record = self.record()
        self.assertEqual((record["state"], record["done"]), ("consumed", STEPS))
        self.assertEqual((record["id"], record["login"], record["team"], record["team_fingerprint"]),
                         (JOIN_ID, "bob", URL, TEAM_FP))

        joining = FakeSetup(self.root / "real", github=FakeGitHub(name="bob", writable=True))  # Setup.join itself
        joining.ask = mock.Mock(side_effect=AssertionError("the fingerprint prompt was reached"))
        with mock.patch.object(invite, "join_team", return_value=["ops"]) as join_team, \
                mock.patch.object(relay_join, "join_relay") as join_relay:
            self.assertEqual(joining.join(URL, TEAM_FP, join_id=JOIN_ID), ["ops"])
        self.assertEqual(join_team.call_args.kwargs.get("join_id"), JOIN_ID)
        self.assertEqual(join_relay.call_args.kwargs.get("who"), "the administrator's computer")

    def test_wrong_login_stops_before_anything(self):  # T21, E24, X21
        setup = self.make_setup(person="dan")
        code, text = self.run_main(line(), setup)
        self.assertEqual(code, 1)
        self.assertIn("Join stopped: This computer is signed in to GitHub as dan; this line is for bob. Sign gh in "
                      "as bob (gh auth login) and paste the line again.", text)
        self.assertEqual(self.records(), {})
        setup.switch_on.assert_not_called()
        setup.personal_store.assert_not_called()
        setup.join.assert_not_called()

    def test_failure_reports_granted_so_far_and_resumes(self):  # T22, E25
        setup = self.make_setup()
        setup.join.side_effect = setup_store.SetupError("the team store could not be reached")
        code, text = self.run_main(line(), setup)
        self.assertEqual(code, 1)
        self.assertIn("Join stopped: the team store could not be reached", text)
        self.assertIn(GRANTED_NONE, text)
        self.assertLess(text.index("Join stopped:"), text.index("Granted so far:"))
        record = self.record()
        self.assertEqual((record["state"], record["done"]), ("open", ["login", "personal"]))
        setup.join.side_effect, setup.join.return_value = None, ["ops"]
        setup.personal_store.reset_mock()
        code, text = self.run_main(line(), setup)
        self.assertEqual(code, 0, text)
        setup.personal_store.assert_not_called()  # the personal store is skipped; the team step continues
        self.assertEqual(self.record()["state"], "consumed")

    def test_a_cancelled_line_is_refused_and_the_current_join_stays_open(self):  # review 1, M1
        setup = self.make_setup()
        setup.join.side_effect = setup_store.SetupError("stopped at the team step")
        self.run_main(line(OTHER_ID), setup)  # J1 pasted, stopped
        self.run_main(line(), setup)  # J2 pasted: J1 cancelled
        self.assertEqual(self.record(OTHER_ID)["state"], "cancelled")
        before = (self.state / "enrolment" / f"join-{OTHER_ID}.json").read_bytes()
        current = (self.state / "enrolment" / f"join-{JOIN_ID}.json").read_bytes()
        setup.join.reset_mock()
        code, text = self.run_main(line(OTHER_ID), setup)  # J1 again, from the scroll-back
        self.assertEqual(code, 1)
        self.assertIn(f"Join {OTHER_ID} was replaced by a later invitation; paste the newest line.", text)
        self.assertNotIn("Granted so far", text)
        setup.join.assert_not_called()
        self.assertEqual((self.state / "enrolment" / f"join-{OTHER_ID}.json").read_bytes(), before)
        self.assertEqual((self.state / "enrolment" / f"join-{JOIN_ID}.json").read_bytes(), current)
        self.assertEqual(self.record()["state"], "open")

    def test_the_login_is_compared_without_case(self):  # review 1, L5
        setup = self.make_setup(person="Bob")
        code, text = self.run_main(line(login="bob"), setup)
        self.assertEqual(code, 0, text)
        self.assertNotIn("this line is for", text)
        self.assertEqual(self.record()["state"], "consumed")

    def test_a_consumed_line_says_what_the_stores_hold(self):  # review 1, L7
        setup = self.make_setup()
        self.assertEqual(self.run_main(line(), setup)[0], 0)
        code, text = self.run_main(line(), setup)
        self.assertEqual(code, 0, text)
        self.assertIn(f"Join {JOIN_ID} was completed on this computer. Held now: personal store yes; team store no; "
                      "relay no.", text)
        self.assertIn("brain-vault check", text)
        self.assertNotIn("nothing to do", text)

    def test_done_by_invite_claims_no_relay(self):  # review 1, L7: the relay's relay.json is not read there
        self.assertNotIn("relay", own_computer.DONE_BY_INVITE)

    def test_second_line_cancels_the_open_record_usage_refusals_and_need_personal(self):  # T23, E26, X22, X23
        folder = self.state / "enrolment"
        folder.mkdir(parents=True)
        old = {"id": OTHER_ID, "login": "bob", "team": URL, "team_fingerprint": TEAM_FP, "state": "open",
               "done": ["login"], "started": "2026-12-12T09:00:00+10:00", "updated": "2026-12-12T09:00:00+10:00"}
        (folder / f"join-{OTHER_ID}.json").write_text(json.dumps(old), "utf-8")
        setup = self.make_setup()
        setup.join.side_effect = setup_store.SetupError("stopped at the team step")
        _code, text = self.run_main(line(), setup)
        self.assertIn(f"The earlier join {OTHER_ID} for this team is cancelled; this line's join {JOIN_ID} continues "
                      "from what is done.", text)
        self.assertEqual(self.record(OTHER_ID)["state"], "cancelled")
        self.assertEqual(self.record()["state"], "open")

        for words in (line()[:-2], line("zz"), ["--join", JOIN_ID, "--team", URL, "--team-fingerprint", TEAM_FP]):
            with self.subTest(words=words):
                setup = self.make_setup()
                code, text = self.run_main(words, setup)
                self.assertEqual(code, 2)
                self.assertIn(brain_vault_join.USAGE, text)
                self.assertEqual(setup.method_calls, [])

        shutil.rmtree(self.state)
        self.lines.clear()
        setup = self.make_setup(existing=True, own_ready=False)
        code, text = self.run_main(line(), setup)
        self.assertEqual(code, 1)
        self.assertIn("Your personal store exists on another computer: run brain-vault add-computer there, paste its "
                      "line here first, then paste this one again.", text)
        record = self.record()
        self.assertEqual((record["state"], record["done"]), ("open", ["login"]))


class AdministratorSideCase(TeamCase):
    def player(self, store, pinned):
        rids = {}

        def play(clock):
            if "rid" not in rids:
                rids["rid"] = enrol.request(store, pinned, clock.now, join=JOIN_ID)
                return
            try:
                enrol.prove(store, rids["rid"], display=match, now=clock.now)
            except SecretStoreError:
                pass
            if clock.ticks > 30:
                raise _Stop()
        return play

    def invite(self, admin, pinned, groups):
        clock, said, spy = Clock(self.player(self.member("bob-lap", "bob", "lap"), pinned)), [], Spy()
        with mock.patch.object(invite, "_admit", wraps=invite._admit) as admit:
            computer = invite.invite_member(admin, "bob", groups, match, allow=spy.allow, join_id=JOIN_ID,
                                            say=said.append, clock=clock, sleep=clock.sleep)
        return computer, said, spy, admit


class SecondComputerTest(AdministratorSideCase):
    def test_a_second_computer_pastes_both_lines_and_the_invitation_enrols_it(self):  # T28, E19
        admin, pinned = self.team_setup()
        self.enrol_member(admin, pinned, "bob-pc", "bob", "desk")
        team_ops.admit(admin, "bob", ["ops"])
        computer, said, spy, _admit = self.invite(admin, pinned, ["ops"])
        self.assertEqual(computer, "lap")
        self.assertEqual(len(spy.calls), 1)  # the Allow window carries the words lap shows
        self.assertEqual(len(spy.calls[0][1]), enrol.WORD_COUNT)
        self.assertIn(("bob", "lap"), admin.open().policy.computers)
        self.assertNotIn(invite.NO_JOIN_ID.format(login="bob"), said)

        joining = ColleagueCase("run")  # lap's second paste: the personal store is skipped (own_store_ready)
        joining.setUp()
        self.addCleanup(shutil.rmtree, joining.root, ignore_errors=True)
        setup = joining.make_setup(own_ready=True)
        code, text = joining.run_main(line(), setup)
        self.assertEqual(code, 0, text)
        setup.personal_store.assert_not_called()
        setup.add_this_computer.assert_not_called()
        self.assertEqual(setup.join.call_args.kwargs.get("join_id"), JOIN_ID)
        self.assertEqual(joining.record()["state"], "consumed")


class ThreeRunsTest(TeamByInviteCase):
    def test_e19_three_runs_add_computer_the_invitation_and_the_second_paste(self):  # T28, E19 end to end
        self.first_run()  # run 1, on the first computer: today's line, TEAM_BY_INVITE, the record ["personal"]
        self.assertIn(self.text("TEAM_BY_INVITE"), self.said)
        self.assertNotIn((OWN_PERSON, OWN_NEW), self.team.open().policy.computers)

        rids = {}

        def play(clock):  # the new computer's second paste: a team request with the join id and no root
            if "rid" not in rids:
                rids["rid"] = enrol.request(self.new_team, self.team_pin, clock.now, join=JOIN_ID)
                return
            try:
                enrol.prove(self.new_team, rids["rid"], display=match, now=clock.now)
            except SecretStoreError:
                pass
            if clock.ticks > 30:
                raise _Stop()
        clock, said, spy = Clock(play), [], Spy()
        with mock.patch.object(enrol, "request", wraps=enrol.request) as requested:
            computer = invite.invite_member(self.team, OWN_PERSON, [], match, allow=spy.allow, join_id=JOIN_ID,
                                            say=said.append, clock=clock, sleep=clock.sleep)  # run 2, the invitation
        self.assertEqual(computer, OWN_NEW)
        self.assertEqual(requested.call_args.kwargs.get("join"), JOIN_ID)
        self.assertFalse(requested.call_args.kwargs.get("root", False))
        self.assertEqual(len(spy.calls), 1)  # one Allow window, the words lap shows in it
        self.assertEqual(len(spy.calls[0][1]), enrol.WORD_COUNT)
        self.assertIn((OWN_PERSON, OWN_NEW), self.team.open().policy.computers)

        joining = ColleagueCase("run")  # the joining side of the second paste: the personal store skipped
        joining.setUp()
        self.addCleanup(shutil.rmtree, joining.root, ignore_errors=True)
        setup = joining.make_setup(person=OWN_PERSON, own_ready=True)
        code, text = joining.run_main(line(login=OWN_PERSON), setup)
        self.assertEqual(code, 0, text)
        setup.personal_store.assert_not_called()
        self.assertEqual(joining.record()["state"], "consumed")

        self.said.clear()  # run 3, on the first computer again: the record dropped, DONE_BY_INVITE, 0
        with mock.patch.object(own_computer, "_is_admin", return_value=False):
            self.assertEqual(self.add_allow(Clock()), 0)
        self.assertEqual(self.said, [self.text("DONE_BY_INVITE")])
        self.assertIsNone(self.record())


class NoTemplateTest(AdministratorSideCase):
    def test_a_second_computer_of_a_person_in_no_template_is_enrolled_without_any_admission(self):  # T31, E32
        admin, pinned = self.team_setup()
        self.enrol_member(admin, pinned, "bob-pc", "bob", "desk")  # in no group, so in no template after the move
        to_templates(admin)
        admin.put_entry("meta-token", {"token": THIRD})
        admin.open()
        team_ops.share(admin, admin.policy.credential_of(admin._index()["meta-token"]), person="bob")
        before = json.loads(json.dumps(admin.open().policy.doc))
        computer, said, spy, admit = self.invite(admin, pinned, ["t-ops"])
        self.assertEqual(computer, "lap")
        self.assertEqual(said.count(invite.NO_TEMPLATE_YET.format(login="bob")), 1)
        self.assertIn(invite.KEEPS.format(login="bob"), said)
        admit.assert_not_called()
        self.assertTrue(spy.calls[0][0][4].endswith("no template; 1 credential(s) shared with them directly"),
                        spy.calls[0][0][4])
        after = json.loads(json.dumps(admin.open().policy.doc))
        self.assertEqual(sorted(after["people"]["bob"]["computers"]), ["desk", "lap"])
        self.assertEqual(after["templates"], before["templates"])  # ops unchanged
        for oid, assignment in before["assignments"].items():
            self.assertEqual((after["assignments"][oid]["people"], after["assignments"][oid]["templates"]),
                             (assignment["people"], assignment["templates"]))
        self.assertEqual(set(after["people"]), set(before["people"]))


if __name__ == "__main__":
    unittest.main()
