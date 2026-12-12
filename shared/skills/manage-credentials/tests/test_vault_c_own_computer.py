"""Packet C of the one-command join (plan credential-one-command-join-stage1-plan.md, sections 1, 5 and 8): the
approver's side of an own second computer, brain-vault add-computer (own_computer.add_computer), and the enrolment
rule it rests on. Real throwaway stores (a personal and a team bare repository, two clones of each, a fake keyring);
the other computer's steps are played in the approver's sleep. One test per finding of plan section 8: a request
without the trust root (skill 2.1.x) still enrols with words and is refused on the silent path; a request naming
another trust root is refused; the answer issued is the one approved; another computer's or another key's request is
never answered on the silent path; resume from the continuation record, and a record of another team store is set
aside; a computer that is not an administrator gets the ordinary words and says which authority is missing. Stage 1
review: only the request checked by key names the trust root (finding 3), and a record whose steps say done is not
enough for the last sentence (finding 4). Every name and value is fictional, and no window is shown."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import contextlib
import io
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

from test_secret_store_store import setUpModule, tearDownModule  # noqa: F401
from test_secret_store_team import match
from test_secret_store_second_computer import SecondComputerCase
from test_secret_store_invite import Clock

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import own_computer  # noqa: E402
from secret_store import SecretStoreError, enrol, invite  # noqa: E402

PERSON, NEW = "tester", "desk"
ALLOWED = []


def allowed(body, words, note):
    """The Allow window (card CARD-20261212-090217 C2) where the login was typed: records and allows."""
    ALLOWED.append((list(body), words, note))
    return True


def signed_with(root):
    """enrol.request as another version writes it: no trust root (root None, skill 2.1.x) or another one."""
    real = enrol.signing.sign

    def sign(body, key):
        body = {k: v for k, v in body.items() if k != enrol.ROOT}
        if root is not None and body.get("type") == "enrol-request":
            body[enrol.ROOT] = root
        return real(body, key)
    return mock.patch.object(enrol.signing, "sign", sign)


class OwnComputerCase(SecondComputerCase):
    def setUp(self):
        super().setUp()
        ALLOWED.clear()
        self.personal, self.pinned, self.team, self.team_pin = self.first_computer()
        self.said, self.windows, self.rids = [], [], {}
        self.new_personal = self.personal_of("b", PERSON, NEW)
        self.new_team = self.member("b", PERSON, NEW)

    def window(self, title, words):
        self.windows.append(title)
        return True

    def play(self, team_too=True):
        """The new computer: its personal request and proof, then, once enrolled there, its team request and proof."""
        def step(_clock):
            for side, store, pin in (("personal", self.new_personal, self.pinned), ("team", self.new_team, self.team_pin)):
                if side == "team" and not team_too:
                    return
                if side not in self.rids:
                    if side == "team" and (PERSON, NEW) not in self.personal.open().policy.computers:
                        return
                    self.rids[side] = enrol.request(store, pin, root=side == "team")
                    return
                if side + "-proved" not in self.rids:
                    try:
                        enrol.prove(store, self.rids[side], display=match)
                    except SecretStoreError:
                        return  # no answer yet
                    self.rids[side + "-proved"] = True
                    return
        return step

    def add(self, clock, **kw):
        kw.setdefault("relay_clone", self.root / "no-relay")
        return own_computer.add_computer(self.personal, self.window, wait=invite.POLL * 20, allow=allowed,
                                         say=self.said.append, team=self.team, clock=clock, sleep=clock.sleep, **kw)

    def record(self):
        return own_computer._load_record(self.personal.open())

    def keys_of(self, store):
        return store.open().policy.doc["people"][PERSON]["computers"][NEW]


class AddComputerTest(OwnComputerCase):
    def test_one_window_then_the_team_by_key_then_the_relay_in_the_same_call(self):
        clock = Clock(self.play())
        with mock.patch.object(own_computer, "_relay_here", return_value=self.root), \
                mock.patch.object(own_computer, "_relay_admin", return_value=True), \
                mock.patch.object(own_computer, "_relay_admitted", return_value=True), \
                mock.patch("team_relay.join.admit_waiting") as admit:
            self.assertEqual(self.add(clock), 0)
        self.assertEqual(len(self.windows), 1)  # the personal words window only
        self.assertEqual(self.keys_of(self.team), self.keys_of(self.personal))
        self.assertEqual(admit.call_args.args[1:3], (PERSON, NEW))
        self.assertEqual(len(ALLOWED), 1)  # one Allow window for the team store, where the login was typed
        self.assertIsNone(ALLOWED[0][1])  # by key: no words in it (a display was supplied for the personal step)
        self.assertIsNone(self.record())  # finished: the continuation record is gone
        command = next(line for line in self.said if "brain-vault join" in line)
        self.assertIn(f"--personal-fingerprint {enrol.root_of(self.pinned)}", command)
        self.assertIn(f"--team-fingerprint {enrol.root_of(self.team_pin)}", command)

    def test_no_relay_here_is_said_and_the_steps_done_are_recorded(self):
        clock = Clock(self.play())
        self.assertEqual(self.add(clock), 1)
        self.assertIn(own_computer.NO_RELAY.format(login=PERSON, computer=NEW), self.said)
        record = self.record()
        self.assertEqual((record["computer"], record["steps"]), (NEW, ["personal", "team"]))
        self.assertEqual(record["keys"], self.keys_of(self.personal))
        self.assertEqual(record["team_fingerprint"], self.team_pin)
        self.assertNotIn("private", json.dumps(record).lower())

    def test_relay_authority_missing_is_named(self):
        clock = Clock(self.play())
        with mock.patch.object(own_computer, "_relay_here", return_value=self.root), \
                mock.patch.object(own_computer, "_relay_admin", return_value=False):
            self.assertEqual(self.add(clock), 1)
        self.assertIn(own_computer.NOT_RELAY_ADMIN.format(login=PERSON, computer=NEW), self.said)
        self.assertIn((PERSON, NEW), self.team.open().policy.computers)

    def test_a_rerun_resumes_from_the_continuation_record_without_a_window(self):
        with self.assertRaises(SecretStoreError):  # the new computer stops before its team request
            self.add(Clock(self.play(team_too=False)))
        self.assertEqual(self.record()["steps"], ["personal"])
        self.windows.clear()
        self.assertEqual(self.add(Clock(self.play())), 1)  # 1: no relay here
        self.assertEqual(self.windows, [])
        self.assertTrue(any(line.startswith(f"Resuming the enrolment of {PERSON}/{NEW}") for line in self.said))
        self.assertIn((PERSON, NEW), self.team.open().policy.computers)

    def test_a_record_of_another_team_store_is_set_aside(self):
        opened = self.personal.open()
        own_computer._save_record(opened, {"login": PERSON, "computer": NEW, "keys": {}, "team_fingerprint": "0" * 64,
                                           "steps": ["personal"]})

        class Stop(Exception):
            pass
        with mock.patch.object(invite, "invite_member", side_effect=Stop):
            with self.assertRaises(Stop):  # the words window of the personal step comes again
                self.add(Clock())
        self.assertIsNone(self.record())
        self.assertTrue(any("set aside" in line for line in self.said))

    def test_not_an_administrator_leaves_the_team_step_to_an_invitation(self):
        with mock.patch.object(own_computer, "_is_admin", return_value=False):
            self.assertEqual(self.add(Clock(self.play(team_too=False))), 1)
        command = next(line for line in self.said if "brain-vault join" in line)
        self.assertNotIn("--team", command)  # the new computer then shows the words (brain_vault_join)
        self.assertIn(own_computer.TEAM_BY_INVITE.format(login=PERSON, computer=NEW), self.said)
        self.assertNotIn((PERSON, NEW), self.team.open().policy.computers)
        self.assertEqual(self.record()["steps"], ["personal"])


class StepsShownTest(OwnComputerCase):
    """Finding 4: a record whose steps say personal, team and relay, with neither store showing them."""
    def test_a_record_saying_every_step_is_done_is_checked_against_the_stores(self):
        self.enrol(self.personal, self.new_personal, self.pinned)
        own_computer._save_record(self.personal.open(), {
            "login": PERSON, "computer": NEW, "keys": self.keys_of(self.personal), "team_fingerprint": self.team_pin,
            "steps": ["personal", "team", "relay"]})
        self.assertEqual(self.add(Clock()), 1)
        self.assertFalse(any(line.startswith("Done:") and "the relay" in line for line in self.said))
        self.assertIn(own_computer.NOT_CONFIRMED.format(missing="team, relay"), self.said)
        self.assertEqual(self.record()["steps"], ["personal"])  # the rerun does the team step again
        self.assertNotIn((PERSON, NEW), self.team.open().policy.computers)

    def test_the_team_keys_alone_are_not_the_relay(self):
        clock = Clock(self.play())
        with mock.patch.object(own_computer, "_relay_here", return_value=self.root), \
                mock.patch.object(own_computer, "_relay_admin", return_value=True), \
                mock.patch("team_relay.join.admit_waiting"):
            self.assertEqual(self.add(clock), 1)  # admit_waiting returned, but relay.json does not name the key
        self.assertIn(own_computer.NOT_CONFIRMED.format(missing="relay"), self.said)
        self.assertEqual(self.record()["steps"], ["personal", "team"])


class RequestShapeTest(OwnComputerCase):
    """Finding 3: only the team request checked by key names the trust root; the rest keep the 2.1.x field set."""
    def fields(self, store, rid):
        return set(enrol._read(store, f"requests/{rid}.json"))

    def test_only_the_request_checked_by_key_names_the_root(self):
        personal = enrol.request(self.new_personal, self.pinned)
        self.assertEqual(self.fields(self.new_personal, personal), set(enrol.REQUEST_FIELDS))
        ordinary = enrol.request(self.new_team, self.team_pin)
        self.assertEqual(self.fields(self.new_team, ordinary), set(enrol.REQUEST_FIELDS))
        by_key = enrol.request(self.new_team, self.team_pin, root=True)
        self.assertEqual(self.fields(self.new_team, by_key), set(enrol.REQUEST_FIELDS) | {enrol.ROOT})

    def test_join_team_names_the_root_only_when_asked(self):
        made = []
        real = enrol.request

        def request(store, fingerprint=None, now=None, root=False, join=None):
            made.append(root)
            raise SecretStoreError("stop here")
        with mock.patch.object(enrol, "request", request):
            for root in (False, True):
                with self.assertRaisesRegex(SecretStoreError, "stop here"):
                    invite.join_team(self.new_team, self.team_pin, match, root=root, say=self.said.append)
        self.assertEqual(made, [False, True])
        self.assertIs(enrol.request, real)


class EnrolmentRuleTest(OwnComputerCase):
    def enrolled_personally(self):
        self.enrol(self.personal, self.new_personal, self.pinned)
        return enrol.Expected(NEW, self.keys_of(self.personal), self.team_pin)

    def test_a_request_without_the_trust_root_enrols_with_words_and_is_refused_silently(self):
        expected = self.enrolled_personally()
        with signed_with(None):
            rid = enrol.request(self.new_team, self.team_pin)
        self.assertIsNone(invite.open_request(self.team.open(), PERSON, Clock()(), expected=expected))
        self.assertEqual(enrol.approve_step(self.team, rid), "answered")
        enrol.prove(self.new_team, rid, display=match)
        with self.assertRaisesRegex(SecretStoreError, "does not name the store's trust root"):
            enrol.approve(self.team, rid, allow=allowed, expected=expected)
        self.assertNotIn((PERSON, NEW), self.team.open().policy.computers)
        self.assertEqual(enrol.approve_step(self.team, rid, display=self.window, allow=allowed), "approved")
        self.assertEqual(len(ALLOWED[-1][1]), enrol.WORD_COUNT)  # the words, as on skill 2.1.x, in the Allow window
        self.assertIn((PERSON, NEW), self.team.open().policy.computers)

    def test_a_request_naming_another_trust_root_is_refused(self):
        self.enrolled_personally()
        with signed_with("0" * 64):
            rid = enrol.request(self.new_team, self.team_pin, root=True)
        with self.assertRaisesRegex(SecretStoreError, enrol.WRONG_ROOT):
            enrol.approve_step(self.team, rid)
        self.assertFalse((self.team.clone / "requests" / f"{rid}.answer.json").exists())

    def test_the_answer_approved_is_the_one_issued(self):
        expected = self.enrolled_personally()
        rid = enrol.request(self.new_team, self.team_pin, root=True)
        enrol.answer(self.team, rid)
        enrol.prove(self.new_team, rid, display=match)
        pending = enrol._load_pending(self.team, rid)
        enrol._save_pending(self.team, rid, {**pending, "answer": "0" * 64})
        with self.assertRaisesRegex(SecretStoreError, "not the one this computer issued"):
            enrol.approve(self.team, rid, allow=allowed, expected=expected)
        self.assertNotIn((PERSON, NEW), self.team.open().policy.computers)

    def test_another_computers_or_another_keys_request_is_never_answered_silently(self):
        self.enrolled_personally()
        lap = self.member("c", PERSON, "lap")
        rids = [enrol.request(self.new_team, self.team_pin, root=True), enrol.request(lap, self.team_pin, root=True)]
        other_keys = self.team.open().policy.doc["people"][PERSON]["computers"]["laptop"]
        for expected in (enrol.Expected(NEW, other_keys, self.team_pin),
                         enrol.Expected("lap", self.keys_of(self.personal), self.team_pin)):
            clock = Clock()
            with self.assertRaisesRegex(SecretStoreError, "finished within"):
                invite.enrol_expected(self.team, PERSON, expected, allow=allowed, say=self.said.append,
                                      wait=invite.POLL * 5, clock=clock, sleep=clock.sleep)
        for rid in rids:
            self.assertFalse((self.team.clone / "requests" / f"{rid}.answer.json").exists())
        self.assertIsNone(enrol._load_pending(self.team, rids[0]))

    def test_silent_approval_checks_the_computer_again_and_counts_a_mismatch(self):
        self.enrolled_personally()
        lap = self.member("c", PERSON, "lap")
        rid = enrol.request(lap, self.team_pin, root=True)
        enrol.answer(self.team, rid)
        enrol.prove(lap, rid, display=match)
        expected = enrol.Expected(NEW, self.keys_of(self.personal), self.team_pin)
        with self.assertRaisesRegex(SecretStoreError, "1 of 3"):
            enrol.approve(self.team, rid, allow=allowed, expected=expected)
        self.assertNotIn((PERSON, "lap"), self.team.open().policy.computers)

    def test_the_own_computer_function_refuses_a_non_administrator_and_another_login(self):
        expected = self.enrolled_personally()
        with self.assertRaisesRegex(SecretStoreError, "your own computers only"):
            invite.enrol_expected(self.team, "bob", expected, say=self.said.append)
        with mock.patch.object(invite.team_ops, "_require_admin",
                               side_effect=SecretStoreError("only an administrator may change the policy")):
            with self.assertRaisesRegex(SecretStoreError, "only an administrator"):
                invite.enrol_expected(self.team, PERSON, expected, say=self.said.append)


class AllowSpy:
    """The Allow window of card CARD-20261212-090217 C2: records body, words and note, answers as told."""
    def __init__(self, answer=True):
        self.answer, self.calls = answer, []

    def __call__(self, body, words, note):
        self.calls.append((list(body), words, note))
        return self.answer


def no_ask(prompt):
    raise AssertionError(f"asked: {prompt}")


class TeamByInviteCase(OwnComputerCase):
    """Card CARD-20261212-090217 C6 and C6a on a computer that is not a team administrator."""
    def add_allow(self, clock, allow=None, **kw):
        kw.setdefault("relay_clone", self.root / "no-relay")
        return own_computer.add_computer(self.personal, self.window, wait=invite.POLL * 20, ask=no_ask,
                                         allow=allow or AllowSpy(), say=self.said.append, team=self.team,
                                         clock=clock, sleep=clock.sleep, **kw)

    def first_run(self):
        with mock.patch.object(own_computer, "_is_admin", return_value=False):
            self.assertEqual(self.add_allow(Clock(self.play(team_too=False))), 1)
        self.assertEqual(self.record()["steps"], ["personal"])

    def text(self, name, **values):
        return getattr(own_computer, name).format(**{"login": PERSON, "computer": NEW, **values})


class TeamByInviteTest(TeamByInviteCase):
    def test_a_computer_outside_the_administrators_says_team_by_invite_and_keeps_todays_line(self):  # T10, E19
        self.first_run()
        command = next(line for line in self.said if "brain-vault join" in line)
        self.assertNotIn("--team", command)  # today's line
        self.assertIn(self.text("TEAM_BY_INVITE"), self.said)
        self.assertFalse(hasattr(own_computer, "NOT_ADMIN"))
        self.assertNotIn((PERSON, NEW), self.team.open().policy.computers)

    def test_a_non_administrator_drops_the_record_only_when_the_team_holds_the_same_keys_and_says_so_first(self):  # T11, E19, E33
        self.first_run()
        x, e = enrol.keys.generate_key_pairs()  # an earlier laptop of the same name: other keys (one fake keyring)
        enrol.keys.store_private_keys(PERSON, NEW, x, e, replace=True)
        other = self.member("c", PERSON, NEW)
        self.enrol(self.team, other, self.team_pin)
        self.assertNotEqual(self.keys_of(self.team), self.record()["keys"])
        self.said.clear()
        with mock.patch.object(own_computer, "_is_admin", return_value=False):
            self.assertEqual(self.add_allow(Clock()), 1)
        kept = self.text("OTHER_KEYS_IN_TEAM")
        self.assertIn(kept, self.said)
        self.assertIn("team-remove", kept)
        join_line = next(i for i, line in enumerate(self.said) if "brain-vault join" in line)
        self.assertLess(self.said.index(kept), join_line)
        self.assertIn(self.text("TEAM_BY_INVITE"), self.said)
        self.assertIn(self.text("TEAM_BY_INVITE_RESUME", remove_command=f"brain-vault add-computer --forget {NEW}"),
                      self.said)
        self.assertEqual(self.record()["steps"], ["personal"])

    def test_the_same_keys_in_the_team_drop_the_record_and_say_done_first(self):  # T11, E19 (last run), E33
        self.first_run()
        self.enrol(self.team, self.new_team, self.team_pin)  # the administrator's invitation went through
        self.assertEqual(self.keys_of(self.team), self.record()["keys"])
        self.said.clear()
        with mock.patch.object(own_computer, "_is_admin", return_value=False):
            self.assertEqual(self.add_allow(Clock()), 0)
        self.assertEqual(self.said, [self.text("DONE_BY_INVITE")])  # the first and only line
        self.assertIsNone(self.record())


class ForgetTest(TeamByInviteCase):
    """C6a, E31: brain-vault add-computer --forget COMPUTER, through own_computer.main with the stores given."""
    def forget(self, words, allow=None, team="team"):
        allow = allow or AllowSpy()
        out, err = io.StringIO(), io.StringIO()
        import console_check
        import portable_vault
        with mock.patch.object(console_check, "console_stdin", return_value=True), \
                mock.patch.object(portable_vault, "guard_checkout"), \
                mock.patch("secret_store.store.SecretStore", return_value=self.personal), \
                mock.patch.object(own_computer, "_team_of", return_value=self.team if team == "team" else None), \
                mock.patch("secret_window.show_allow", allow, create=True), \
                contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
            code = own_computer.main(words)
        return code, out.getvalue() + err.getvalue(), allow

    def personal_has(self, computer):
        return (PERSON, computer) in self.personal.open().policy.computers

    def test_forget_takes_only_a_waiting_computer_after_an_allow_window_and_lists_what_it_read(self):  # T30, E31
        self.first_run()
        for words in (["--forget"], ["--forget", NEW, "extra"]):
            code, text, allow = self.forget(words)
            self.assertEqual(code, 2, words)
            self.assertEqual(allow.calls, [])

        code, text, allow = self.forget(["--forget", NEW], AllowSpy(answer=False))  # X32
        self.assertEqual(code, 1)
        self.assertIn(own_computer.FORGET_REFUSED, text)
        self.assertTrue(self.personal_has(NEW))
        self.assertEqual(self.record()["steps"], ["personal"])

        this = self.personal.open().config["computer"]
        for name in (this, "pad"):  # this computer; a name not in the store
            code, text, allow = self.forget(["--forget", name])
            self.assertEqual(code, 1, name)
            self.assertIn(own_computer.FORGET_ONLY_WAITING.format(waiting=NEW), text)
            self.assertEqual(allow.calls, [])

        code, text, allow = self.forget(["--forget", NEW])  # the happy case, with a record
        self.assertEqual(code, 0, text)
        body, words, note = allow.calls[0]
        self.assertIn(f"Person: {PERSON}", body)
        self.assertIn(f"Computer to forget: {NEW}", body)
        self.assertIn("Not in the team store.", body)
        self.assertIsNone(words)
        self.assertEqual(note, own_computer.FORGET_NOTE)
        self.assertFalse(self.personal_has(NEW))
        self.assertNotIn(NEW, self.personal.open().policy.doc["people"][PERSON].get("disabled_refresher", []))
        self.assertIsNone(self.record())
        self.assertIn(f"{PERSON}/{NEW} is no longer in your personal store", text)
        self.assertIn("brain-vault add-computer now starts fresh.", text)

    def test_forget_without_a_record_and_a_computer_the_team_holds(self):  # T30, E31
        self.first_run()
        own_computer._drop_record(self.personal.open())  # the state folder cleared after the first run
        code, text, allow = self.forget(["--forget", NEW], team=None)  # no team store and no record: none
        self.assertEqual(code, 1)
        self.assertIn(own_computer.FORGET_ONLY_WAITING.format(waiting="none"), text)
        self.assertNotIn("ask an administrator", own_computer.FORGET_ONLY_WAITING)  # paper-check-7: personal store
        self.assertNotIn("admin page", own_computer.FORGET_ONLY_WAITING)

        self.enrol(self.team, self.new_team, self.team_pin)  # now the team holds it: X30
        code, text, allow = self.forget(["--forget", NEW])
        self.assertEqual(code, 1)
        self.assertIn(own_computer.FORGET_TEAM.format(login=PERSON, computer=NEW), text)
        self.assertIn("team-remove", text)
        self.assertEqual(allow.calls, [])
        self.assertTrue(self.personal_has(NEW))


class ForgetRecheckTest(TeamByInviteCase):
    """Review 1, L3: what the Allow window said is checked again at commit; a change while it is open refuses."""
    forget = ForgetTest.forget

    def while_open(self, action):
        """The Allow window: records, lets the change happen while it is open, then allows."""
        spy = AllowSpy()

        def window(body, words, note):
            action()
            return spy(body, words, note)
        window.calls = spy.calls
        return window

    def other_keys(self):
        from secret_store import policy as policy_ops
        from secret_store import team as team_ops
        x, e = enrol.keys.generate_key_pairs()
        keys = policy_ops.public_entry(x.public_key(), e.public_key())

        def change(doc):
            doc["people"][PERSON]["computers"][NEW] = keys
        team_ops._transact(self.personal.open(), change)
        return keys

    def test_keys_replaced_while_the_window_is_open_refuse_and_change_nothing(self):
        self.first_run()
        replaced = []
        code, text, allow = self.forget(["--forget", NEW], self.while_open(lambda: replaced.append(self.other_keys())))
        self.assertEqual(code, 1, text)
        self.assertEqual(len(allow.calls), 1)
        self.assertIn(own_computer.FORGET_OTHER_KEYS.format(login=PERSON, computer=NEW), text)
        self.assertNotIn("\u2014", own_computer.FORGET_OTHER_KEYS)
        self.assertEqual(self.keys_of(self.personal), replaced[0])  # the computer now there stays
        self.assertIsNotNone(self.record())
        self.assertNotIn("is no longer in your personal store: from now on", text)

    def test_the_team_store_holding_it_once_the_window_is_open_refuses_and_change_nothing(self):
        self.first_run()
        before = self.keys_of(self.personal)
        code, text, allow = self.forget(["--forget", NEW],
                                        self.while_open(lambda: self.enrol(self.team, self.new_team, self.team_pin)))
        self.assertEqual(code, 1, text)
        self.assertEqual(len(allow.calls), 1)
        self.assertIn("Not in the team store.", allow.calls[0][0])  # what the window said
        self.assertIn(own_computer.FORGET_NOW_IN_TEAM.format(login=PERSON, computer=NEW), text)
        self.assertNotIn("\u2014", own_computer.FORGET_NOW_IN_TEAM)
        self.assertNotIn("staff", own_computer.FORGET_NOW_IN_TEAM)
        self.assertIn((PERSON, NEW), self.team.open().policy.computers)
        self.assertEqual(self.keys_of(self.personal), before)
        self.assertIsNotNone(self.record())


if __name__ == "__main__":
    unittest.main()
