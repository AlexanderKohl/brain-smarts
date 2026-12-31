"""The kept invitation (secret_store/invitation.py): one approval, one commit of the team store, one version of relay.json.
Real throwaway repositories for both, a fake keyring, a spy for the Allow window; GitHub is a stand-in. The stops are made at
every save of the record and around both writes, and the run is then started again. Every name is fictional."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import base64
import sys
import unittest
from pathlib import Path
from unittest import mock

from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

from test_secret_store_invite import Clock
from test_secret_store_store import git, setUpModule, tearDownModule  # noqa: F401
from test_secret_store_team import TeamCase, match
from test_stage2_documents_access import THIRD, to_templates

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from secret_store import SecretStoreError, enrol, invitation, invite  # noqa: E402
from secret_store import team as team_ops  # noqa: E402
from team_relay import document, keys  # noqa: E402
from team_relay import join as relay_join  # noqa: E402

RELAY_PUBLIC = base64.b64encode(X25519PrivateKey.generate().public_key().public_bytes_raw()).decode("ascii")
GOOGLE, CRM, ADDRESS = "c-google", "c-crm", "carol@example.com"


class Stop(BaseException):
    """The computer went off at this moment."""


class Side:
    """brain_secrets_relay.RelaySide over a local repository, without the relay's own check."""

    def __init__(self, clone):
        self.path, self.before, self.after = clone, None, None

    def present(self):
        return self.path is not None

    def document(self):
        document.pull(self.path)
        return document.read(self.path)

    def history(self):
        return document.history(self.path)

    def change(self, store, apply, message):
        if self.before:
            self.before()
        commit = document.change(self.path, store.policy, store._identity().ed25519, apply, message)
        if self.after:
            self.after()
        return commit


class GitHub:
    class GitHubError(Exception):
        pass

    def __init__(self, members=()):
        self.members, self.calls, self.broken = set(members), [], set()

    def has_access(self, repository, member):
        return (repository, member) in self.members

    def invite(self, repository, member, permission="push"):
        self.members.add((repository, member))
        self.calls.append(("invite", repository, permission))

    def withdraw(self, repository, member):
        if repository in self.broken:
            raise self.GitHubError("no answer")
        self.members.discard((repository, member))
        self.calls.append(("withdraw", repository))


class InvitationCase(TeamCase):
    """alice administers; bob is in template t-ops with the computer desk; carol is new."""

    def setUp(self):
        super().setUp()
        self.admin, self.pinned = self.team_setup()
        self.enrol_member(self.admin, self.pinned, "tb", "bob", "desk")
        team_ops.admit(self.admin, "bob", ["ops"])
        to_templates(self.admin)
        self.admin.put_entry("meta-token", {"token": THIRD})
        self.admin.open()
        self.meta = self.admin.policy.credential_of(self.admin._index()["meta-token"])
        bare = self.root / "relay.git"
        git("init", "--quiet", "--bare", "--initial-branch=main", str(bare), cwd=self.root)
        self.relay = Side(self.root / "relay")
        git("clone", "--quiet", str(bare), str(self.relay.path), cwd=self.root)
        signer = self.admin._identity().ed25519
        first = document.first(self.admin.policy, signer, "https://relay.example.com", RELAY_PUBLIC, "alice")
        document.write(self.relay.path, first, "first")
        plain = {"owner": "alice", "co_managers": [], "people": [], "templates": [], "suspended": []}

        def records(doc):
            doc.update(schema=2, applied_requests=[])
            doc["credentials"] = {"google-workspace": {**plain, "cid": GOOGLE, "provider": "google-workspace", "per_person": True,
                                                       "templates": ["t-ops"], "accounts": {}},
                                  "highlevel": {**plain, "cid": CRM, "provider": "highlevel"}}
        document.write(self.relay.path, document.next_version(first, self.admin.policy, signer, records), "records")
        self.said, self.windows, self.answer = [], [], True

    def new(self, login="carol", **what):
        what = what or {"templates": ["t-ops"], "team": [self.meta], "relay": [CRM], "accounts": {GOOGLE: ADDRESS}}
        self.admin.open()
        return invitation.new(self.admin, self.relay.document(), login, **what)

    def allow(self, body, words, note):
        self.windows.append((list(body), words, note))
        return self.answer

    def joiner(self, login, computer, join_id):
        """The new person's computer, a step at every sleep of the administrator's: ask, prove, leave the relay key."""
        store, state = self.member(f"{login}-{computer}", login, computer), {}

        def step(clock):
            if "rid" not in state:
                state["rid"] = enrol.request(store, self.pinned, clock(), join=join_id)
                return
            store.open()
            if (login, computer) in store.policy.computers:
                if not state.get("key") and not (store.clone / relay_join.request_path(login, computer)).exists():
                    relay_join.leave_enrolment(store)
                    state["key"] = True
            elif not state.get("proved") and (store.clone / "requests" / f"{state['rid']}.answer.json").exists():
                enrol.prove(store, state["rid"], display=match, now=clock())
                state["proved"] = True
        self.joining = store
        return step

    def run_it(self, record, step=None, later=0, **more):
        clock = Clock(step)
        clock.now += later  # a run started again later: a request made in it is newer than one left by the first
        return invitation.run(self.member("ta", "alice", "laptop"), record["id"], self.relay, allow=self.allow,
                              say=self.said.append, clock=clock, sleep=clock.sleep, **more)

    def has(self, login, computer):
        """(templates, reads the team login, relay people, account, relay key) as the repositories hold them now."""
        doc = self.member("ta", "alice", "laptop").open().policy.doc
        relayed = self.relay.document()
        crm, google = relayed["credentials"]["highlevel"], relayed["credentials"]["google-workspace"]
        meta = next(a for a in doc["assignments"].values() if a["cid"] == self.meta)
        return ([t for t, v in sorted(doc["templates"].items()) if login in v["people"]], login in meta["people"],
                login in crm["people"], google["accounts"].get(login),
                relayed["computers"].get(login, {}).get(computer) is not None)

    ALL = (["t-ops"], True, True, ADDRESS, True)
    NOTHING = ([], False, False, None, False)


class OneApprovalTest(InvitationCase):
    def test_a_new_person_gets_everything_from_one_window_and_one_commit(self):
        record, before = self.new(), self.admin.policy.epoch
        done = self.run_it(record, self.joiner("carol", "mac", record["id"]))
        self.assertEqual(done["state"], invitation.FINISHED)
        self.assertEqual(len(self.windows), 1)
        body, words, _note = self.windows[0]
        self.assertEqual(len(words), enrol.WORD_COUNT)
        text = "\n".join(body)
        for part in ("carol, new in the team", "New computer: mac", "Template: ops", "Login: highlevel", "Login: meta-token",
                     f"May connect: {ADDRESS} for google-workspace"):
            self.assertIn(part, text)
        self.assertEqual(self.has("carol", "mac"), self.ALL)
        self.assertEqual(self.member("ta", "alice", "laptop").open().policy.epoch, before + 1)  # one policy change
        reader = self.member("carol-mac", "carol", "mac").open()
        self.assertEqual(reader.get_fields("meta-token", ["token"]), {"token": THIRD})
        self.assertFalse((reader.clone / relay_join.request_path("carol", "mac")).exists())
        self.assertEqual(self.run_it(record)["state"], invitation.FINISHED)  # again: nothing more happens
        self.assertEqual(len(self.windows), 1)

    def test_single_logins_only_do_not_wait_for_a_template(self):
        record = self.new(relay=[CRM])
        self.assertEqual(self.run_it(record, self.joiner("carol", "mac", record["id"]))["state"], invitation.FINISHED)
        self.assertEqual(self.has("carol", "mac"), ([], False, True, None, True))

    def test_an_existing_person_keeps_and_gains(self):
        record = self.new("bob", team=[self.meta])
        self.run_it(record, self.joiner("bob", "lap", record["id"]))
        self.assertIn("Keeps: ops", "\n".join(self.windows[0][0]))
        self.assertEqual(self.has("bob", "lap"), (["t-ops"], True, False, None, True))

    def test_refuse_gives_nothing_and_takes_the_github_access_back(self):
        github, record = GitHub(), self.new()
        invitation.open_doors(self.admin, record, github, [("org/team", "push"), ("org/relay", "pull")])
        self.answer = False
        done = self.run_it(record, self.joiner("carol", "mac", record["id"]), github=github)
        self.assertEqual((done["state"], done["github"]), (invitation.REFUSED, []))
        self.assertEqual(self.has("carol", "mac"), self.NOTHING)
        self.assertEqual(github.members, set())

    def test_only_the_request_of_this_invitation_is_answered(self):
        record = self.new()
        for join_id in (None, "f" * 16):
            stranger = self.joiner("carol", "mac", join_id)
            with self.assertRaises(SecretStoreError):
                self.run_it(record, stranger, wait=30)
        self.assertEqual(self.windows, [])
        self.assertEqual(self.has("carol", "mac"), self.NOTHING)


class ChangedMeanwhileTest(InvitationCase):
    def other_admin(self):
        return self.member("ta", "alice", "laptop").open()

    def test_a_template_retired_while_the_window_is_open_gives_nothing(self):
        record = self.new(templates=["t-finance"])
        ask = self.allow

        def allow(*args):
            team_ops.template_retire(self.other_admin(), "t-finance")
            return ask(*args)
        self.allow = allow
        with self.assertRaises(SecretStoreError):
            self.run_it(record, self.joiner("carol", "mac", record["id"]), wait=30)
        self.assertEqual(self.has("carol", "mac"), self.NOTHING)

    def test_a_relay_login_changed_after_the_approval_is_shown_again(self):
        for answer, state in ((False, invitation.CANCELLED), (True, invitation.FINISHED)):
            person = "carol" if answer else "dave"
            record, first = self.new(person, relay=[CRM]), []

            def changed():
                if not first:
                    first.append(True)
                    store = self.other_admin()
                    document.change(self.relay.path, store.policy, store._identity().ed25519, lambda doc: doc["credentials"]
                                    ["highlevel"].update(note=f"changed for {person}"), "another change")
            self.relay.before, self.windows = changed, []
            ask = InvitationCase.allow
            self.allow = lambda body, words, note: ask(self, body, words, note) and (words is not None or answer)
            self.assertEqual(self.run_it(record, self.joiner(person, "mac", record["id"]))["state"], state)
            self.assertEqual([words is None for _body, words, _note in self.windows], [False, True])
            self.assertEqual(self.has(person, "mac")[2], answer)
            self.assertEqual(self.has(person, "mac")[4], answer)

    def test_a_computer_removed_before_the_second_write_gets_nothing_more(self):
        record = self.new()
        step = self.joiner("carol", "mac", record["id"])
        with mock.patch.object(relay_join, "waiting_key", side_effect=Stop):
            with self.assertRaises(Stop):
                self.run_it(record, step)
        team_ops.remove(self.other_admin(), "carol", "mac")
        with mock.patch.object(relay_join, "waiting_key", return_value="B" * 43 + "="):
            with self.assertRaises(SecretStoreError) as caught:
                self.run_it(record)
        self.assertIn("removed from the team", str(caught.exception))
        self.assertEqual(invitation.load(self.admin, record["id"])["state"], invitation.CANCELLED)
        self.assertEqual(self.has("carol", "mac")[2:], (False, None, False))

    def test_a_relay_key_removed_after_the_end_is_never_given_again(self):
        record = self.new()
        self.relay.after = mock.Mock(side_effect=Stop)  # off right after the version landed
        with self.assertRaises(Stop):
            self.run_it(record, self.joiner("carol", "mac", record["id"]))
        self.relay.after, store = None, self.other_admin()
        document.change(self.relay.path, store.policy, store._identity().ed25519,
                        lambda doc: doc["computers"].pop("carol"), "taken away")
        self.assertEqual(self.run_it(record)["state"], invitation.FINISHED)
        self.assertFalse(self.has("carol", "mac")[4])


class TheRecordTest(InvitationCase):
    def test_what_cannot_be_given_is_refused_before_anything_is_sent(self):
        team_ops.share(self.admin, self.meta, person="bob")
        for what, why in (({"templates": ["t-none"]}, "no template"), ({"team": ["c-none"]}, "no login"),
                          ({"relay": ["c-none"]}, "no credential"), ({}, "at least one"),
                          ({"relay": [CRM], "accounts": {GOOGLE: ADDRESS}}, "does not give"),
                          ({"relay": [CRM], "accounts": {CRM: ADDRESS}}, "no account of a person"),
                          ({"templates": ["t-ops"], "accounts": {GOOGLE: "nobody"}}, "not an e-mail")):
            with self.assertRaises(SecretStoreError) as caught:
                invitation.new(self.admin.open(), self.relay.document(), "carol", **what)
            self.assertIn(why, str(caught.exception))
        self.assertEqual(invitation.kept(self.admin), [])

    def test_a_suspended_login_is_not_given_silently(self):
        team_ops.change_access(self.admin, self.meta, lambda access, _doc: access["suspended"].append("bob"))
        with self.assertRaises(SecretStoreError) as caught:
            self.new("bob", team=[self.meta])
        self.assertIn("suspended", str(caught.exception))

    def test_one_open_invitation_for_each_person(self):
        self.new()
        with self.assertRaises(SecretStoreError):
            self.new("Carol")

    def test_only_an_unapproved_invitation_runs_out(self):
        waiting = self.new()
        later = waiting["expires"] + 1
        approved = invitation.save(self.admin, {**waiting, "id": "a" * 16, "login": "dave"}, state=invitation.RELAY)
        states = {r["id"]: r["state"] for r in invitation.kept(self.admin, later)}
        self.assertEqual(states, {waiting["id"]: invitation.EXPIRED, approved["id"]: invitation.RELAY})

    def test_a_record_of_another_shape_is_named_and_never_run(self):
        record = self.new()
        path = invitation._path(self.admin, record["id"])
        path.write_text(path.read_text("utf-8").replace('"waiting"', '"given"'), "utf-8")
        self.assertEqual(invitation.kept(self.admin)[0]["state"], "unreadable")
        with self.assertRaises(SecretStoreError):
            self.run_it(record)

    def test_one_window_at_a_time_works_on_an_invitation(self):
        record = self.new()
        with invitation._alone(self.admin, record):
            with self.assertRaises(SecretStoreError) as caught:
                self.run_it(record)
        self.assertEqual(str(caught.exception), invitation.BUSY)


class GitHubAccessTest(InvitationCase):
    def test_cancelling_takes_back_only_what_this_invitation_gave_and_tries_again(self):
        github, record = GitHub([("org/relay", "carol")]), self.new()
        invitation.open_doors(self.admin, record, github, [("org/team", "push"), ("org/relay", "pull")])
        self.assertEqual(record["github"], ["org/team"])
        github.broken = {"org/team"}
        invitation.cancel(self.admin, record, self.relay, github, self.said.append)
        self.assertEqual((record["state"], record["github"]), (invitation.CANCELLED, ["org/team"]))
        github.broken = set()
        self.assertTrue(invitation.take_back(self.admin, record, github))
        self.assertEqual(github.members, {("org/relay", "carol")})

    def test_nothing_is_taken_back_from_a_person_in_the_team(self):
        github, record = GitHub(), self.new("bob", relay=[CRM])
        invitation.open_doors(self.admin, record, github, [("org/team", "push")])
        invitation.cancel(self.admin, record, self.relay, github, self.said.append)
        self.assertEqual(github.members, {("org/team", "bob")})


class NoticeTest(InvitationCase):
    def test_without_a_page_the_notice_comes_before_the_window_and_decides_nothing(self):
        import secret_window
        order = []
        with mock.patch.object(secret_window, "show_notice", lambda text, _open: order.append(text)), \
                mock.patch.object(secret_window, "show_allow", lambda body, *_rest: order.append("allow") or False):
            self.assertFalse(invitation._noticed(self.admin, "carol")(["body"], ["one"], None))
        self.assertEqual(order[1:], ["allow"])
        self.assertIn("carol's computer is ready to join", order[0])
        self.assertIn("on laptop", order[0])


class SwitchTest(unittest.TestCase):
    def test_it_is_off_until_the_trial_has_passed(self):
        self.assertFalse(invitation.offered({}))
        self.assertTrue(invitation.offered({invitation.SWITCH: "1"}))


if __name__ == "__main__":
    unittest.main()
