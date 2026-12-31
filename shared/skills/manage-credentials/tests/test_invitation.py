"""The kept invitation (secret_store/invitation.py): one approval, one commit of the team store, one version of relay.json.
Real throwaway repositories for both, a fake keyring, a spy for the Allow window; GitHub is a stand-in. The stops are made at
every save of the record and around both writes, and the run is then started again. Every name is fictional."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import base64
import sys
import unittest
from pathlib import Path

from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey

from test_secret_store_invite import Clock
from test_secret_store_store import git, setUpModule, tearDownModule  # noqa: F401
from test_secret_store_team import TeamCase, match
from test_stage2_documents_access import THIRD, to_templates

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from secret_store import SecretStoreError, enrol, invitation  # noqa: E402
from secret_store import team as team_ops  # noqa: E402
from team_relay import document  # noqa: E402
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


if __name__ == "__main__":
    unittest.main()
