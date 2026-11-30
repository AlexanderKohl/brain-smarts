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
                mock.patch("team_relay.document.write", fake.write):
            join.admit_waiting(self.admin, "bob", "desktop", say=lambda _t: None, wait=1, sleep=lambda _s: None)
        public = keys.public_text(keys.load("bob", "desktop"))
        self.assertEqual(fake.doc["computers"], {"bob": {"desktop": public}})
        self.assertFalse((self.admin.open().clone / path).exists())

    def test_an_enrolment_signed_by_another_key_is_refused(self):
        path = join.leave_enrolment(self.member)
        clone = self.admin.open().clone
        doc = canonical.loads((clone / path).read_bytes())
        doc["relay_key"] = keys.public_text(self._other_key())
        (clone / path).write_bytes(canonical.dumps(doc))
        with mock.patch.object(self.admin, "open", return_value=self.admin):
            with self.assertRaises(SecretStoreError):
                join.admit_waiting(self.admin, "bob", "desktop", say=lambda _t: None, wait=1, sleep=lambda _s: None)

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


if __name__ == "__main__":
    unittest.main()
