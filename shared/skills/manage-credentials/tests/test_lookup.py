"""Lookup independent of templates (design credential-admin-stage-2.md, L1, T "Lookup"; packet 2F): a
credential shared directly with bob and on a template that gives it to carol is found by both of them
and by the administrator, and by nobody else; each person's index is read by that person's computers,
the administrators and the recovery key; when the template stops giving it to carol, bob still finds it
through the direct share; when the template gives it to dave, he finds it. The first class is pure; the
second runs real team stores on bare local repositories with a fake keyring. Every value is fictional."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import unittest

from test_secret_store_store import VALUE, setUpModule, tearDownModule  # noqa: F401
from test_stage2_documents import T_SHARED, Team, assignment
from test_stage2_documents_access import THIRD, Stage2TeamCase, to_templates

from secret_store import access  # noqa: E402
from secret_store import team as team_ops  # noqa: E402
from secret_store.errors import SecretStoreError  # noqa: E402
from secret_store.policy import Policy  # noqa: E402


class IndexReadersTests(unittest.TestCase):
    def setUp(self):
        self.team = Team()
        self.policy = Policy(self.team.v2(T_SHARED, {
            "o-1": assignment("c-1", owner="alice", people=["bob"], templates=["t-shared"]),
            "o-2": assignment("c-2", owner="alice")}))

    def test_a_direct_share_and_a_template_give_the_credential_to_those_people_only(self):
        self.assertEqual(access.vault_reader_people(self.policy, "o-1"), {"alice", "bob", "carol"})
        self.assertEqual(access.vault_reader_people(self.policy, "o-2"), {"alice"})

    def test_each_person_index_is_read_by_its_person_and_the_administrators(self):
        for person in ("bob", "carol"):
            with self.subTest(person=person):
                readers = set(self.policy.readers_for(access.person_index_id(person)))
                self.assertEqual(readers, self.team.enc_ids(self.policy, person, "alice") | {self.policy.recovery[0]})
        self.assertEqual(access.person_index_id("bob"), "index-p-bob")
        self.assertFalse(self.policy.may_write(self.team.sign_id("bob"), "index-p-bob"), "administrators write it")
        self.assertTrue(self.policy.may_write(self.team.sign_id("alice", "desk"), "index-p-bob"))


class LookupThroughPersonIndexesTests(Stage2TeamCase):
    def test_shared_directly_and_on_a_template_found_by_those_people_only(self):
        admin, pinned = self.team_setup()  # alice; "Ops API" in ops, "Finance API" in finance
        bob = self.enrol_member(admin, pinned, "tb", "bob", "laptop")
        carol = self.enrol_member(admin, pinned, "tc", "carol", "laptop")
        dave = self.enrol_member(admin, pinned, "td", "dave", "laptop")
        team_ops.admit(admin, "bob", ["ops"])
        to_templates(admin)
        admin.put_entry("meta-token", {"token": THIRD})
        meta = self.cid(admin, "meta-token")
        shared = team_ops.template_create(admin, "Shared", ["carol"])
        team_ops.share(admin, meta, person="bob")
        team_ops.share(admin, meta, template=shared)

        self.assertEqual(admin.open().list_entries(), ["Finance API", "Ops API", "meta-token"])
        self.assertEqual(bob.open().list_entries(), ["Ops API", "meta-token"])
        self.assertEqual(carol.open().list_entries(), ["meta-token"])
        self.assertEqual(dave.open().list_entries(), [])
        self.assertEqual(bob.get_fields("meta-token", ["token"]), {"token": THIRD})
        self.assertEqual(carol.get_fields("meta-token", ["token"]), {"token": THIRD})
        with self.assertRaises(SecretStoreError):
            dave.get_fields("meta-token", ["token"])
        self.assertEqual(bob.get_fields("Ops API", ["api_key"]), {"api_key": VALUE})

        team_ops.template_people(admin, shared, [])  # the template gives it to nobody: the direct share stays
        self.assertEqual(bob.open().list_entries(), ["Ops API", "meta-token"])
        self.assertEqual(carol.open().list_entries(), [])
        with self.assertRaises(SecretStoreError):
            carol.get_fields("meta-token", ["token"])

        team_ops.template_people(admin, shared, ["dave"])  # a template's new person finds it at once
        self.assertEqual(dave.open().list_entries(), ["meta-token"])
        self.assertEqual(dave.get_fields("meta-token", ["token"]), {"token": THIRD})
        held = sorted(p.name for p in (admin.clone / "objects").glob("index-p-*.json"))
        self.assertEqual(held, ["index-p-alice.json", "index-p-bob.json", "index-p-carol.json", "index-p-dave.json"])


if __name__ == "__main__":
    unittest.main()
