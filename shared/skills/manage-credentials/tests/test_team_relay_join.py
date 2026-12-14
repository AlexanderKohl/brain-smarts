"""One-command join's relay part (design team-credential-relay.md, 8.7), against real throwaway team
stores: the new member's computer leaves its relay enrolment in the team repository, which acceptance
takes like the other request files; the administrator's side checks it against the policy, adds the
key to relay.json and removes the file. relay.json's repository is a stand-in; every name is fictional."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import unittest
from pathlib import Path
from unittest import mock

from test_secret_store_store import setUpModule, tearDownModule  # noqa: F401
from test_secret_store_team import TeamCase

from secret_store import SecretStoreError, canonical  # noqa: E402
from team_relay import join, keys  # noqa: E402


class FakeDocument:
    """brain-team-relay in memory: relay.json and the writes made to it."""

    def __init__(self):
        self.doc = {"computers": {}, "credentials": {}, "epoch": 1}
        self.written = []

    def clone_path(self, *_args):
        return Path("unused")

    def pull(self, _clone):
        pass

    def read(self, _clone):
        return self.doc

    def next_version(self, current, policy, signer, change):
        new = {**current, "computers": {k: dict(v) for k, v in current["computers"].items()}}
        change(new)
        return new

    def write(self, _clone, new, message):
        self.doc = new
        self.written.append(message)
        return "commit"


class JoinTests(TeamCase):
    def setUp(self):
        super().setUp()
        self.admin, pinned = self.team_setup()
        self.member = self.enrol_member(self.admin, pinned, "tb", "bob", "desktop")

    def test_the_enrolment_file_is_accepted_checked_admitted_and_removed(self):
        path = join.leave_enrolment(self.member)
        self.assertEqual(path, join.request_path("bob", "desktop"))
        self.assertTrue((self.admin.open().clone / path).exists())  # acceptance took the .relay file
        fake = FakeDocument()
        with mock.patch("team_relay.document.clone_path", fake.clone_path), \
                mock.patch("team_relay.document.pull", fake.pull), mock.patch("team_relay.document.read", fake.read), \
                mock.patch("team_relay.document.next_version", fake.next_version), \
                mock.patch("team_relay.document.write", fake.write),                 mock.patch("team_relay.document.verify"):
            join.admit_waiting(self.admin, "bob", "desktop", say=lambda _t: None, wait=1, sleep=lambda _s: None)
        public = keys.public_text(keys.load("bob", "desktop"))
        self.assertEqual(fake.doc["computers"], {"bob": {"desktop": public}})
        self.assertFalse((self.admin.open().clone / path).exists())

    def test_leaving_the_same_enrolment_again_is_done_not_an_error(self):
        # The rehearsal of stage 1: brain-vault join leaves it before the team wait and join_relay leaves it again.
        path = join.leave_enrolment(self.member)
        head = self.member.open().repo.head()
        self.assertEqual(join.leave_enrolment(self.member), path)
        self.assertEqual(self.member.open().repo.head(), head)  # nothing written the second time

    def test_another_enrolment_at_that_path_is_not_taken_as_done(self):
        path = join.leave_enrolment(self.member)
        me = self.member.open()._identity()
        mine = canonical.dumps(keys.enrolment(self.member.policy.repository, "bob", "desktop",
                                              keys.load("bob", "desktop"), me.ed25519))
        other = keys.enrolment(self.member.policy.repository, "bob", "desktop", self._other_key(), me.ed25519)
        self.member._write(lambda: ({path: other}, "update"))  # another relay key's enrolment, committed there
        self.assertNotEqual((self.member.open().clone / path).read_bytes(), mine)
        self.assertEqual(join.leave_enrolment(self.member), path)  # written over: this computer's own enrolment
        self.assertEqual((self.member.open().clone / path).read_bytes(), mine)

    def test_a_relay_document_that_does_not_verify_is_not_signed(self):
        path = join.leave_enrolment(self.member)
        fake = FakeDocument()
        with mock.patch("team_relay.document.clone_path", fake.clone_path),                 mock.patch("team_relay.document.pull", fake.pull), mock.patch("team_relay.document.read", fake.read),                 mock.patch("team_relay.document.write", fake.write):
            with self.assertRaises(SecretStoreError):  # the stand-in is signed by nobody
                join.admit_waiting(self.admin, "bob", "desktop", say=lambda _t: None, wait=1, sleep=lambda _s: None)
        self.assertEqual(fake.written, [])
        self.assertTrue((self.admin.open().clone / path).exists())  # left for the next invite

    def test_the_member_does_not_take_an_unsigned_document_as_admission(self):
        public = keys.public_text(keys.create_relay_key("bob", "laptop2"))
        fake = FakeDocument()
        fake.doc["computers"] = {"bob": {"laptop2": public}}
        with mock.patch("team_relay.document.pull", fake.pull), mock.patch("team_relay.document.read", fake.read):
            self.assertFalse(join.admitted(Path("unused"), "bob", "laptop2", public, self.member.open().policy))

    def test_an_enrolment_signed_by_another_key_is_refused(self):
        path = join.leave_enrolment(self.member)
        clone = self.admin.open().clone
        # a whole enrolment for bob/desktop, signed by a store key that is not bob/desktop's
        forged = keys.enrolment(self.admin.policy.repository, "bob", "desktop", self._other_key(), self._other_key())
        (clone / path).write_bytes(canonical.dumps(forged))
        said, ticks = [], iter(range(0, 100, 10))
        with mock.patch.object(self.admin, "open", return_value=self.admin):
            with self.assertRaises(SecretStoreError):
                join.admit_waiting(self.admin, "bob", "desktop", say=said.append, wait=15,
                                   clock=lambda: next(ticks), sleep=lambda _s: None)
        self.assertEqual(len([t for t in said if "was refused" in t]), 1)  # refused, said once, waited on
        self.assertTrue((clone / path).exists())  # left in place

    def _other_key(self):
        from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey
        return Ed25519PrivateKey.generate()

    def test_no_file_in_time_is_named(self):
        ticks = iter(range(0, 100, 10))
        with self.assertRaises(SecretStoreError):
            join.admit_waiting(self.admin, "bob", "desktop", say=lambda _t: None, wait=5,
                               clock=lambda: next(ticks), sleep=lambda _s: None)

    def test_a_team_without_a_relay_is_skipped_on_the_members_side(self):
        github = mock.Mock(repository_of=lambda url: "example-org/brain-team-secrets",
                           can_read=lambda repo: False, accept=lambda repo: False)
        said = []
        join.join_relay(self.member, github, "https://github.com/example-org/brain-team-secrets",
                        Path(self.root / "relay-clone"), say=said.append)
        self.assertIn("offers no credential relay", said[0])


class InviteTests(unittest.TestCase):
    """brain_secrets.py invite: with a relay document checked out, the read-only relay invitation goes
    out with the team one and the member's relay key is admitted after their store enrolment; without
    one, neither happens."""

    def setUp(self):
        import tempfile
        self._tmp = tempfile.mkdtemp()

    def _run(self, has_relay: bool, typed: str = "carol", pending=(), people=None, seen=None):
        import brain_secrets
        from team_relay import document, join as relay_join
        calls = []
        github = mock.Mock(GitHubError=RuntimeError, repository_of=lambda url: "example-org/brain-team-secrets")
        github.invite.side_effect = lambda repo, member, **kw: calls.append(("invite", repo, kw.get("permission")))
        github.pending.return_value = list(pending)
        opened = mock.Mock(_pinned="fingerprint", policy=mock.Mock(doc={"people": people or {}}))
        opened._remote_url.return_value = "https://github.com/example-org/brain-team-secrets"
        store = mock.Mock(open=lambda: opened)
        clone = Path(self._tmp) / "brain-team-relay"
        if has_relay:
            (clone / ".git").mkdir(parents=True)
        seen = seen if seen is not None else {}
        with mock.patch.object(document, "clone_path", lambda *_a: clone), \
                mock.patch.object(document, "pull", lambda _c: calls.append(("pull",))), \
                mock.patch.object(document, "read", lambda _c: {"computers": {}} if has_relay else None), \
                mock.patch("secret_store.invite.check_can_invite"), \
                mock.patch("secret_store.invite.invite_member",
                           side_effect=lambda _s, member, *_a, **_k: seen.setdefault("member", member) and "laptop"), \
                mock.patch("secret_store.invite.groups_of", return_value=["shared"]), \
                mock.patch.object(relay_join, "admit_waiting",
                                  lambda *a, **k: calls.append(("admit",) + a[1:])), \
                mock.patch("builtins.print", lambda *a, **_k: seen.setdefault("printed", []).append(" ".join(a))):
            self.assertEqual(brain_secrets._invite(store, typed, ["shared"], None, github=github,
                                                   event=lambda _k, p: seen.setdefault("event", p)), 0)
        return calls

    def test_the_line_names_the_version_the_colleague_needs(self):  # review 1, L4
        import brain_secrets
        seen = {}
        self._run(False, seen=seen)
        line = next(p for p in seen["printed"] if "brain-vault join --login" in p)
        self.assertIn(brain_secrets.JOIN_VERSION, line)
        self.assertEqual(brain_secrets.JOIN_VERSION, "Their brain-vault must be at 2.3.0 or later (the tray offers "
                         "the update); if it prints a usage line, update it and paste the line again.")

    def test_a_login_typed_in_another_case_takes_githubs_spelling(self):  # review 1, L5
        for pending, people in ((["carol"], None), ([], {"carol": {"computers": {"desk": {}}}})):
            seen = {}
            self._run(False, typed="Carol", pending=pending, people=people, seen=seen)
            line = next(p for p in seen["printed"] if "brain-vault join --login" in p)
            self.assertIn("--login carol ", line)
            self.assertIn("--login carol ", seen["event"]["command"])
            self.assertEqual((seen["event"]["login"], seen["member"]), ("carol", "carol"))

    def test_a_login_github_does_not_list_is_kept_as_typed(self):
        seen = {}
        self._run(False, typed="Carol", pending=["dave"], seen=seen)
        self.assertEqual(seen["member"], "Carol")

    def test_a_team_with_a_relay_invites_read_only_and_admits_the_key(self):
        self.assertEqual(self._run(True), [("pull",), ("invite", "example-org/brain-team-relay", "pull"),
                                           ("invite", "example-org/brain-team-secrets", None),
                                           ("admit", "carol", "laptop")])

    def test_a_team_without_a_relay_sends_only_the_team_invitation(self):
        self.assertEqual(self._run(False), [("invite", "example-org/brain-team-secrets", None)])


class RelayWaitLineTest(unittest.TestCase):
    def test_the_relay_wait_line_names_who_adds_the_key(self):  # card CARD-20261212-090217 T27, E28, C11
        import inspect
        self.assertEqual(join.RELAY_WAIT, "This computer's relay key is made; waiting for {who} to add it.")
        self.assertEqual(inspect.signature(join.join_relay).parameters["who"].default, "the administrator's computer")
        source = inspect.getsource(join.join_relay)
        self.assertIn("RELAY_WAIT.format(who=who)", source)
        self.assertNotIn("waiting for the administrator's computer to add it", source)


if __name__ == "__main__":
    unittest.main()
