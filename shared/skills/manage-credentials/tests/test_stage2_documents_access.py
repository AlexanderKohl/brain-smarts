"""Stage 2 documents through real team stores (design credential-admin-stage-2.md, R1, R5, L1): a
schema-1 team moved to templates by one administrator commit, lookup through person indexes, direct
shares and templates, suspension and revocation, writers, template upkeep and removal. Bare local
repositories are the remotes; a fake keyring stands in for the keychain. Every value is fictional.

The move to templates here is a test helper, not the migration of packet 2C: it converts the policy
in one administrator commit and leaves the group indexes unassigned instead of retiring them."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import unittest

from test_secret_store_store import OTHER, VALUE, setUpModule, tearDownModule  # noqa: F401
from test_secret_store_team import TeamCase

from secret_store import SecretStoreError  # noqa: E402
from secret_store import team as team_ops  # noqa: E402

THIRD = "fictional-third-M3tq-not-a-secret"


def to_templates(admin):
    """One administrator commit: groups become templates of the same name, every object's credential
    gets the migrating administrator as owner and its group's template."""
    def change(doc):
        groups = doc.pop("groups")
        doc["schema"] = 2
        doc["templates"] = {"t-" + g: {"name": g, "people": sorted(m), "retired": False} for g, m in groups.items()}
        doc["retired_cids"], doc["applied_requests"] = [], []
        for oid, a in list(doc["assignments"].items()):
            doc["assignments"][oid] = {"cid": "c-" + oid[:12], "kind": a["kind"], "owner": admin.config["person"],
                                       "co_managers": [], "people": [], "templates": ["t-" + a["group"]],
                                       "suspended": []}
    team_ops._transact(admin, change)


class Stage2TeamCase(TeamCase):
    def migrated(self):
        admin, pinned = self.team_setup()  # alice; "Ops API" in ops, "Finance API" in finance
        bob = self.enrol_member(admin, pinned, "tb", "bob", "laptop")
        carol = self.enrol_member(admin, pinned, "tc", "carol", "laptop")
        team_ops.admit(admin, "bob", ["ops"])
        self.assertEqual(bob.open().get_fields("Ops API", ["api_key"], group="ops"), {"api_key": VALUE})
        to_templates(admin)
        return admin, bob, carol

    @staticmethod
    def cid(admin, name):
        admin.open()
        return admin.policy.credential_of(admin._index()[name])


class MigrationAndLookupTests(Stage2TeamCase):
    def test_readers_unchanged_and_lookup_through_person_indexes(self):
        admin, bob, carol = self.migrated()
        self.assertEqual(admin.policy.schema, 2)
        self.assertEqual(admin.list_entries(), ["Finance API", "Ops API"])
        bob.open()
        self.assertEqual(bob.policy.schema, 2)
        self.assertEqual(bob.list_entries(), ["Ops API"])
        self.assertEqual(bob.get_fields("Ops API", ["api_key"]), {"api_key": VALUE})
        with self.assertRaises(SecretStoreError):
            bob.get_fields("Finance API", ["api_key"])
        self.assertEqual(carol.open().list_entries(), [])
        held = sorted(p.name for p in (admin.clone / "objects").glob("index-p-*.json"))
        self.assertEqual(held, ["index-p-alice.json", "index-p-bob.json"])  # carol reads nothing: no index
        with self.assertRaisesRegex(SecretStoreError, "templates"):
            team_ops.create_groups(admin, ["later"])
        with self.assertRaisesRegex(SecretStoreError, "templates"):
            team_ops.set_groups(admin, "carol", ["ops"])

    def test_direct_share_and_template_are_found_by_those_people_only(self):
        admin, bob, carol = self.migrated()
        admin.put_entry("meta-token", {"token": THIRD})  # an administrator's new entry: owner alice
        meta = self.cid(admin, "meta-token")
        self.assertEqual(admin.policy.doc["assignments"][admin._index()["meta-token"]]["owner"], "alice")
        shared = team_ops.template_create(admin, "Shared", ["carol"])
        team_ops.share(admin, meta, person="bob")
        team_ops.share(admin, meta, template=shared)
        self.assertEqual(bob.open().get_fields("meta-token", ["token"]), {"token": THIRD})
        self.assertEqual(carol.open().get_fields("meta-token", ["token"]), {"token": THIRD})
        self.assertEqual(carol.list_entries(), ["meta-token"])
        team_ops.share(admin, meta, person="bob", on=False)
        self.assertEqual(bob.open().list_entries(), ["Ops API"])
        self.assertEqual(carol.open().list_entries(), ["meta-token"])


class SuspensionAndWritersTests(Stage2TeamCase):
    def test_suspend_revoke_and_who_may_write(self):
        admin, bob, carol = self.migrated()
        ops = self.cid(admin, "Ops API")
        team_ops.suspend(admin, "bob", [ops])
        self.assertEqual(bob.open().list_entries(), [])
        with self.assertRaises(SecretStoreError):
            bob.get_fields("Ops API", ["api_key"])
        with self.assertRaisesRegex(SecretStoreError, "administrator is never suspended"):
            team_ops.suspend(admin, "alice", [ops])
        team_ops.suspend(admin, "bob", [ops], on=False)
        self.assertEqual(bob.open().get_fields("Ops API", ["api_key"]), {"api_key": VALUE})
        # A co-manager changes the value; a person with access only does not.
        team_ops.co_manager(admin, ops, "bob")
        bob.open().put_entry("Ops API", {"api_key": OTHER})
        self.assertEqual(admin.open().get_fields("Ops API", ["api_key"]), {"api_key": OTHER})
        team_ops.share(admin, ops, person="carol")
        with self.assertRaises(SecretStoreError):
            carol.open().put_entry("Ops API", {"api_key": THIRD})
        self.assertEqual(admin.open().get_fields("Ops API", ["api_key"]), {"api_key": OTHER})
        with self.assertRaisesRegex(SecretStoreError, "administrator's"):
            bob.open().put_entry("Bob's own", {"api_key": THIRD})
        # Revoke: every source this credential names for carol, and a suspension over her templates.
        team_ops.template_people(admin, "t-ops", ["bob", "carol"])
        team_ops.revoke(admin, "carol", ops)
        policy = admin.open().policy
        a = policy.doc["assignments"][admin._index()["Ops API"]]
        self.assertEqual((a["people"], a["suspended"]), ([], ["carol"]))
        self.assertEqual(carol.open().list_entries(), [])
        with self.assertRaisesRegex(SecretStoreError, "owns the credential"):
            team_ops.revoke(admin, "alice", ops)


class TemplateAndRemovalTests(Stage2TeamCase):
    def test_template_upkeep_and_removal_gives_ownership_to_the_administrator(self):
        admin, bob, carol = self.migrated()
        ops = self.cid(admin, "Ops API")
        team_ops.template_rename(admin, "t-ops", "Operations")
        self.assertEqual(admin.policy.doc["templates"]["t-ops"]["name"], "Operations")
        with self.assertRaisesRegex(SecretStoreError, "take it off first"):
            team_ops.template_retire(admin, "t-ops")
        team_ops.transfer(admin, ops, "bob")
        a = admin.policy.doc["assignments"][admin._index()["Ops API"]]
        self.assertEqual((a["owner"], a["co_managers"]), ("bob", ["alice"]))
        team_ops.share(admin, ops, template="t-ops", on=False)
        self.assertEqual(bob.open().list_entries(), ["Ops API"])  # still the owner
        team_ops.template_retire(admin, "t-ops")
        with self.assertRaisesRegex(SecretStoreError, "retired"):
            team_ops.share(admin, ops, template="t-ops")
        exposed = team_ops.remove(admin, "bob")
        self.assertEqual(exposed, ["Ops API"])
        a = admin.open().policy.doc["assignments"][admin._index()["Ops API"]]
        self.assertEqual((a["owner"], a["co_managers"]), ("alice", []))
        self.assertNotIn("bob", admin.policy.doc["people"])
        self.assertEqual(admin.get_fields("Ops API", ["api_key"]), {"api_key": VALUE})
        self.assertEqual(carol.open().list_entries(), [])

    def test_an_administrators_delete_retires_the_credential_id(self):
        admin, _bob, _carol = self.migrated()
        finance = self.cid(admin, "Finance API")
        admin.delete_entry("Finance API")
        policy = admin.open().policy
        self.assertIn(finance, policy.doc["retired_cids"])
        self.assertEqual(admin.list_entries(), ["Ops API"])

    def test_template_operations_need_schema_two(self):
        admin, _pinned = self.team_setup()
        with self.assertRaisesRegex(SecretStoreError, "migrate it to templates first"):
            team_ops.template_create(admin, "Shared")


if __name__ == "__main__":
    unittest.main()
