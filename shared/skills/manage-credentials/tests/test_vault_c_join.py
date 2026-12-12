"""Packet C of the one-command join (plan credential-one-command-join-stage1-plan.md, sections 1, 2 and 5): the new
computer's side, brain-vault join (brain_vault_join.main) and setup_store.py's Setup.add_this_computer(fingerprint=)
and Setup.join_own. With test_setup_store.py's fakes: a stdin that is not a console refuses before anything opens;
the personal fingerprint from the command line asks no question and one words window opens; the relay enrolment is
left before the team request is made; the team step shows no words only for the explicit --team continuation (plan 8,
finding 5); a rerun after the team enrolment opens no second window and still joins the relay. Stage 1 review: with
--team and --team-words the request names the trust root and the window says what to compare (finding 1); the
ordinary words request does not name it (finding 3); team_repo_url is kept only once the fingerprint is accepted
(finding 5). Every name is fictional."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import sys
import unittest
from pathlib import Path
from unittest import mock

from test_setup_store import URL, FakeSetup, FakeStore, SetupCase

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import brain_vault_join  # noqa: E402
import console_check  # noqa: E402
from secret_store import invite  # noqa: E402
from team_relay import join as relay_join  # noqa: E402

PERSONAL, TEAM = "a" * 64, "b" * 64


class OpeningStore(FakeStore):
    def open(self, fingerprint=None):
        self.opened_with = fingerprint
        return self


class JoinSetup(FakeSetup):
    def __init__(self, root, **kw):
        super().__init__(root, **kw)
        self.team = OpeningStore(root, "team")
        self.team.config = {"person": "alex-example", "computer": "lap"}
        self.ask = self.refuse

    def refuse(self, prompt):
        raise AssertionError(f"asked: {prompt}")


class JoinOwnTest(SetupCase):
    def setUp(self):
        super().setUp()
        self.setup = JoinSetup(self.root)
        self.order = []
        for name, target, value in (("leave", relay_join, "leave_enrolment"), ("relay", relay_join, "join_relay")):
            patcher = mock.patch.object(target, value, side_effect=lambda *a, _n=name, **k: self.order.append(_n))
            patcher.start()
            self.addCleanup(patcher.stop)

        def join_team(store, fingerprint, display, say=print, root=False, **_kw):
            self.order.append("request")
            self.displays.append(display)
            self.roots.append(root)
            return ["ops"]
        self.displays, self.roots = [], []
        patcher = mock.patch.object(invite, "join_team", side_effect=join_team)
        patcher.start()
        self.addCleanup(patcher.stop)

    def test_the_relay_enrolment_is_left_before_the_team_request_and_no_words_show(self):
        self.assertEqual(self.setup.join_own(URL, TEAM), ["ops"])
        self.assertEqual(self.order, ["leave", "request", "relay"])
        self.assertEqual(self.setup.team.opened_with, TEAM)
        self.assertTrue(self.displays[0]("title", ["fictional"] * 4))  # accepts without a window
        self.assertTrue(any("Team words are not shown" in line for line in self.setup.lines))
        self.assertEqual(self.roots, [True])  # the silent path's request names the trust root

    def test_with_words_the_ordinary_window_is_used(self):
        self.setup.join_own(URL, TEAM, words=True)
        self.assertEqual(self.displays, [None])  # invite.join_team's own words window
        self.assertEqual(self.roots, [False])  # the 2.1.x request: a 2.1.x approver still accepts it

    def test_words_checked_by_key_name_the_root_and_say_what_to_compare(self):
        self.setup.join_own(URL, TEAM, words=True, by_key=True)
        self.assertEqual(self.roots, [True])
        self.assertIsNotNone(self.displays[0])
        self.assertTrue(any(invite.OWN_TEAM_WORDS in line for line in self.setup.lines))

    def test_a_fingerprint_refused_leaves_no_team_address(self):
        def refuse(fingerprint=None):
            raise brain_vault_join.setup_store.SetupError("the team store's trust root is not the one given")
        self.setup.team.open = refuse
        with self.assertRaises(brain_vault_join.setup_store.SetupError):
            self.setup.join_own(URL, TEAM)
        self.assertNotIn("team_repo_url", self.setup.config())
        self.setup.team.open = lambda fingerprint=None: self.setup.team
        self.assertEqual(self.setup.join_own("https://github.com/example-owner/real-team.git", TEAM), ["ops"])

    def refuse_after_cloning(self, clone):
        def refuse(fingerprint=None):
            clone.mkdir(parents=True, exist_ok=True)  # team.open clones before the fingerprint is checked
            (clone / ".git").mkdir(exist_ok=True)
            raise brain_vault_join.setup_store.SetupError("the team store's trust root is not the one given")
        return refuse

    def test_a_clone_made_by_the_refused_run_is_deleted_so_the_real_address_proceeds(self):
        clone = Path(self.setup.team.clone)
        self.setup.team.open = self.refuse_after_cloning(clone)
        with self.assertRaises(brain_vault_join.setup_store.SetupError):
            self.setup.join_own("https://github.com/example-owner/wrong-team.git", TEAM)
        self.assertNotIn("team_repo_url", self.setup.config())
        self.assertFalse(clone.exists())
        self.setup.team.open = lambda fingerprint=None: self.setup.team
        self.assertEqual(self.setup.join_own(URL, TEAM), ["ops"])

    def test_a_clone_that_existed_before_the_run_is_never_deleted(self):
        clone = Path(self.setup.team.clone)
        (clone / ".git").mkdir(parents=True)
        self.setup.team.open = self.refuse_after_cloning(clone)
        with self.assertRaises(brain_vault_join.setup_store.SetupError):
            self.setup.join_own(URL, TEAM)
        self.assertTrue((clone / ".git").is_dir())

    def test_the_address_is_removed_only_while_it_still_holds_this_runs_url(self):
        def refuse(fingerprint=None):
            self.setup.set_config(team_repo_url="https://github.com/example-owner/other-team.git")
            raise brain_vault_join.setup_store.SetupError("stopped")
        self.setup.team.open = refuse
        with self.assertRaises(brain_vault_join.setup_store.SetupError):
            self.setup.join_own(URL, TEAM)
        self.assertEqual(self.setup.config().get("team_repo_url"), "https://github.com/example-owner/other-team.git")

    def test_a_clone_that_cannot_be_deleted_names_its_folder(self):
        clone = Path(self.setup.team.clone)
        self.setup.team.open = self.refuse_after_cloning(clone)
        with mock.patch("secret_store.recovery_package._remove_tree", side_effect=OSError("in use")):
            with self.assertRaises(brain_vault_join.setup_store.SetupError):
                self.setup.join_own(URL, TEAM)
        self.assertTrue(any(str(clone) in line and "remove the folder" in line for line in self.setup.lines))

    def test_a_rerun_after_the_team_enrolment_opens_no_second_window(self):
        self.setup.team.policy.computers.add(("alex-example", "lap"))
        with mock.patch.object(invite, "groups_of", return_value=["ops"]):
            self.assertEqual(self.setup.join_own(URL, TEAM), ["ops"])
        self.assertEqual(self.order, ["relay"])
        self.assertEqual(self.displays, [])

    def test_another_team_store_is_refused(self):
        self.setup.set_config(team_repo_url="https://github.com/example-owner/other-team.git")
        with self.assertRaises(brain_vault_join.setup_store.SetupError):
            self.setup.join_own(URL, TEAM)
        self.assertEqual(self.order, [])


class AddThisComputerTest(SetupCase):
    def test_the_fingerprint_given_asks_nothing_and_one_window_opens(self):
        setup = JoinSetup(self.root)
        with mock.patch.object(invite, "join_team", return_value=["personal"]) as join:
            setup.add_this_computer("alex-example/brain-secrets", fingerprint=PERSONAL)
        self.assertEqual(join.call_count, 1)
        self.assertEqual(join.call_args.args[1], PERSONAL)
        self.assertIsNotNone(join.call_args.args[2])  # the one words window (OWN_WORDS)

    def test_without_it_the_prompt_stays(self):
        setup = FakeSetup(self.root)
        with mock.patch.object(invite, "join_team", return_value=["personal"]) as join:
            setup.add_this_computer("alex-example/brain-secrets")
        self.assertEqual(join.call_args.args[1], "ab" * 32)


class MainTest(SetupCase):
    def run_main(self, words, console=True):
        setup = mock.MagicMock()
        setup.tray = False
        setup.own_store_ready.return_value = True
        setup.config.return_value = {"team_repo_url": URL}
        setup.join_own.return_value = ["ops"]
        with mock.patch.object(console_check, "console_stdin", return_value=console):
            code = brain_vault_join.main(words, setup=setup)
        return code, setup

    def test_a_stdin_that_is_not_a_console_refuses_first(self):
        code, setup = self.run_main([], console=False)
        self.assertEqual(code, 2)
        self.assertEqual(setup.method_calls, [])
        self.assertIn(console_check.NOT_A_CONSOLE, self.err.getvalue())

    def test_the_team_line_is_silent_and_a_configured_team_shows_words(self):
        _code, setup = self.run_main(["--team", URL, "--team-fingerprint", TEAM])
        setup.join_own.assert_called_once_with(URL, TEAM, words=False, by_key=True)
        _code, setup = self.run_main([])
        setup.join_own.assert_called_once_with(URL, None, words=True, by_key=False)
        _code, setup = self.run_main(["--team", URL, "--team-fingerprint", TEAM, "--team-words"])
        setup.join_own.assert_called_once_with(URL, TEAM, words=True, by_key=True)

    def test_a_personal_store_already_here_is_skipped_and_the_agent_restarts(self):
        code, setup = self.run_main(["--personal-fingerprint", PERSONAL])
        self.assertEqual(code, 0)
        setup.add_this_computer.assert_not_called()
        setup.restart_agent.assert_called_once_with(team=True)

    def test_words_that_are_not_the_command_give_the_usage(self):
        for words in (["--team", URL], ["--team-fingerprint"], ["extra"]):
            code, setup = self.run_main(words)
            self.assertEqual(code, 2)
            self.assertEqual(setup.method_calls, [])


class StageTwoATest(SetupCase):
    """Card CARD-20261212-090217 (stage 2a): the reworded OLDER_VERSION after a request carrying root or join (T25,
    E22, X10, X12), and join_own's relay line naming the computer that approves (T27, E28)."""
    OLDER = ("If the approving computer runs an older Vault version, update it there first (the tray offers the "
             "update), then run this again.")

    def test_older_version_after_a_root_or_join_request(self):  # T25, E22
        self.assertEqual(brain_vault_join.OLDER_VERSION, self.OLDER)
        setup = mock.MagicMock()
        setup.tray = False
        setup.person.return_value = "bob"
        setup.own_store_ready.return_value = True
        setup.checkpoint_dir = self.root / "state"
        setup.config.return_value = {"checkpoint_dir": str(self.root / "state")}
        lines = []
        setup.say.side_effect = lines.append

        def join(url, fingerprint, join_id=None, **_kw):
            setup.say("    " + invite.ENDED_UNANSWERED)
            raise brain_vault_join.setup_store.SetupError("no enrolment did not finish within 120 minutes")
        setup.join.side_effect = join
        words = ["--login", "bob", "--team", URL, "--team-fingerprint", TEAM, "--join", "0123456789abcdef"]
        with mock.patch.object(console_check, "console_stdin", return_value=True), \
                mock.patch.object(relay_join, "admitted", return_value=False):
            self.assertEqual(brain_vault_join.main(words, setup=setup), 1)
        said = "\n".join(lines) + "\n" + self.err.getvalue()
        self.assertEqual(said.count(self.OLDER), 1)
        self.assertLess(said.index(invite.ENDED_UNANSWERED), said.index(self.OLDER))

    def test_join_own_tells_the_relay_line_the_computer_that_approves(self):  # T27, E28
        setup = JoinSetup(self.root)
        with mock.patch.object(relay_join, "leave_enrolment"), \
                mock.patch.object(relay_join, "join_relay") as join_relay, \
                mock.patch.object(invite, "join_team", return_value=["ops"]):
            setup.join_own(URL, TEAM)
        self.assertEqual(join_relay.call_args.kwargs.get("who"), "the computer that approves this join")


if __name__ == "__main__":
    unittest.main()
