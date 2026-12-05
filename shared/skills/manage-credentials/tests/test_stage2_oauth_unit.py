"""A new sign-in under a schema-2 policy (design credential-admin-stage-2.md, R1, R4, R5, L1):
oauth_ops._new_signin_files writes one credential id and the access shape on the oauth and grant
ids, a static object beside it is a credential of its own, the person indexes travel with the
commit, only an administrator creates one, and schema 1 keeps its group shape. Bare local
repositories are the remotes; a fake keyring stands in for the keychain. Every value is fictional."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import unittest

from test_secret_store_store import setUpModule, tearDownModule  # noqa: F401
from test_stage2_documents_access import Stage2TeamCase

from secret_store import SecretStoreError  # noqa: E402
from secret_store import oauth_ops  # noqa: E402
from secret_store import team as team_ops  # noqa: E402
from secret_store.access import ACCESS_FIELDS  # noqa: E402
from secret_store.policy import Policy  # noqa: E402

FIELD = oauth_ops.DEFAULT_FIELD
ENTRY = "ghl-agency-oauth"
TOKEN = {"access_token": "fictional-access-Q7", "refresh_token": "fictional-refresh-Q7", "token_type": "Bearer"}


def access_of(policy, oid):
    a = policy.doc["assignments"][oid]
    return {f: a[f] for f in ACCESS_FIELDS}


class NewSigninSchema2Tests(Stage2TeamCase):
    def test_new_signin_carries_one_cid_and_the_owner_as_its_only_source(self):
        admin, bob, carol = self.migrated()
        oauth_ops.put_signin(admin, ENTRY, FIELD, TOKEN)
        signin = oauth_ops.find(admin.open(), ENTRY, FIELD)
        policy = admin.policy
        oauth, grant = policy.doc["assignments"][signin.oauth_id], policy.doc["assignments"][signin.grant_id]
        self.assertEqual(policy.schema, 2)
        self.assertEqual(oauth["cid"], grant["cid"])
        self.assertTrue(oauth["cid"].startswith("c-"))
        self.assertEqual(sorted(policy.by_cid[oauth["cid"]]), sorted([signin.oauth_id, signin.grant_id]))
        self.assertEqual((oauth["kind"], grant["kind"]), ("oauth", "grant"))
        expected = {"owner": "alice", "co_managers": [], "people": [], "templates": [], "suspended": []}
        self.assertEqual(access_of(policy, signin.oauth_id), expected)
        self.assertEqual(access_of(policy, signin.grant_id), expected)
        self.assertNotIn("group", oauth)
        self.assertEqual(oauth.get("provider"), grant.get("provider"))
        self.assertEqual(policy.refresher(signin.grant_id), ("alice", "laptop"))
        self.assertTrue(signin.mine)
        self.assertEqual(oauth_ops.read(admin, signin)["refresh_token"], TOKEN["refresh_token"])
        # The grant keeps its exception: the refresher computer and the recovery key only.
        self.assertEqual(set(policy.readers_for(signin.grant_id)),
                         {policy.computers[("alice", "laptop")][0], policy.recovery[0]})
        # The person index of the owner names it; bob and carol neither read nor find it.
        self.assertIn(f"{ENTRY}#{FIELD}", admin.list_entries())
        self.assertIsNone(oauth_ops.find(bob.open(), ENTRY, FIELD))
        self.assertIsNone(oauth_ops.find(carol.open(), ENTRY, FIELD))

    def test_a_shared_signin_is_found_through_the_person_index_only_by_its_people(self):
        admin, bob, carol = self.migrated()
        oauth_ops.put_signin(admin, ENTRY, FIELD, TOKEN)
        cid = self.cid(admin, f"{ENTRY}#{FIELD}")
        team_ops.share(admin, cid, person="bob")
        found = oauth_ops.find(bob.open(), ENTRY, FIELD)
        self.assertIsNotNone(found)
        self.assertFalse(found.mine)
        self.assertEqual(oauth_ops.read(bob, found)["access_token"], TOKEN["access_token"])
        self.assertNotIn("refresh_token", oauth_ops.read(bob, found))  # the grant stays the refresher's
        self.assertIsNone(oauth_ops.find(carol.open(), ENTRY, FIELD))

    def test_an_access_handed_in_is_written_on_both_ids(self):
        admin, bob, carol = self.migrated()
        given = {"owner": "bob", "co_managers": ["alice"], "people": ["carol"], "templates": ["t-ops"],
                 "suspended": []}
        oauth_ops.put_signin(admin, ENTRY, FIELD, TOKEN, access=given)
        signin = oauth_ops.find(admin.open(), ENTRY, FIELD)
        self.assertEqual(access_of(admin.policy, signin.oauth_id), given)
        self.assertEqual(access_of(admin.policy, signin.grant_id), given)
        self.assertIsNotNone(oauth_ops.find(bob.open(), ENTRY, FIELD))
        self.assertIsNotNone(oauth_ops.find(carol.open(), ENTRY, FIELD))
        with self.assertRaisesRegex(SecretStoreError, "access names exactly"):
            oauth_ops.put_signin(admin.open(), "other-signin", FIELD, TOKEN, access={"owner": "alice"})

    def test_put_fields_creates_a_static_credential_and_a_signin_credential(self):
        admin, _bob, _carol = self.migrated()
        oauth_ops.put_fields(admin, "xero-demo", {"note": "fictional-note"}, {"client_secret": "fictional-cs-Q7"})
        admin.open()
        index = admin._index()
        static_id, oauth_id = index["xero-demo"], index[f"xero-demo#{FIELD}"]
        grant_id = index[f"xero-demo#{FIELD}#grant"]
        policy = admin.policy
        static_cid = policy.credential_of(static_id)
        self.assertNotEqual(static_cid, policy.credential_of(oauth_id))
        self.assertEqual(policy.credential_of(oauth_id), policy.credential_of(grant_id))
        self.assertEqual(policy.by_cid[static_cid], [static_id])
        self.assertEqual(access_of(policy, static_id), access_of(policy, oauth_id))
        self.assertEqual(admin.get_fields("xero-demo", ["note"]), {"note": "fictional-note"})
        signin = oauth_ops.find(admin, "xero-demo", FIELD)
        self.assertEqual(oauth_ops.read_grant(admin, signin)["fields"], {"client_secret": "fictional-cs-Q7"})
        # A second put with a new plain field revises both credentials without a new policy.
        oauth_ops.put_fields(admin, "xero-demo", {"more": "fictional-more"}, {"client_id": "fictional-id"})
        self.assertEqual(admin.open().policy.epoch, policy.epoch)

    def test_put_fields_adds_a_static_beside_an_existing_signin(self):
        admin, _bob, _carol = self.migrated()
        oauth_ops.put_signin(admin, "xero-demo", FIELD, TOKEN)
        oauth_ops.put_fields(admin.open(), "xero-demo", {"note": "fictional-note"}, {"client_id": "fictional-id"})
        admin.open()
        self.assertEqual(admin.get_fields("xero-demo", ["note"]), {"note": "fictional-note"})
        self.assertNotEqual(admin.policy.credential_of(admin._index()["xero-demo"]),
                            admin.policy.credential_of(admin._index()[f"xero-demo#{FIELD}"]))

    def test_only_an_administrator_creates_a_signin(self):
        admin, bob, _carol = self.migrated()
        epoch = admin.policy.epoch
        with self.assertRaisesRegex(SecretStoreError, "created by an administrator"):
            oauth_ops.put_signin(bob.open(), "bobs-signin", FIELD, TOKEN)
        with self.assertRaisesRegex(SecretStoreError, "created by an administrator"):
            oauth_ops.put_fields(bob.open(), "bobs-entry", {"note": "fictional"}, {"client_id": "fictional-id"})
        self.assertEqual(admin.open().policy.epoch, epoch)

    def test_a_name_already_held_is_refused(self):
        admin, _bob, _carol = self.migrated()
        oauth_ops.put_signin(admin, ENTRY, FIELD, TOKEN)
        with self.assertRaisesRegex(SecretStoreError, "already holds"):
            oauth_ops.put_signin(admin.open(), ENTRY, FIELD, TOKEN)
        admin.open()
        with self.assertRaisesRegex(SecretStoreError, "already holds"):
            oauth_ops._new_signin_files(admin, ENTRY, FIELD, {}, {"token": {}, "fields": {}}, admin._group(None))

    def test_the_refresher_publishes_a_revision_of_its_new_signin(self):
        admin, _bob, _carol = self.migrated()
        oauth_ops.put_signin(admin, ENTRY, FIELD, TOKEN)
        signin = oauth_ops.find(admin.open(), ENTRY, FIELD)
        operation = oauth_ops.new_operation()
        answer = {"access_token": "fictional-access-R8", "refresh_token": "fictional-refresh-R8"}
        oauth_ops.publish(admin, signin, answer, operation)
        self.assertTrue(oauth_ops.is_published(admin.open(), signin, operation, answer))


def to_templates_paired(admin):
    """test_stage2_documents_access.to_templates, with a sign-in's oauth and grant ids on one
    credential id (R4): the old refresher stays the refresher, the administrator becomes the owner."""
    def change(doc):
        groups = doc.pop("groups")
        doc["schema"] = 2
        doc["templates"] = {"t-" + g: {"name": g, "people": sorted(m), "retired": False} for g, m in groups.items()}
        doc["retired_cids"], doc["applied_requests"] = [], []
        paired = {gid: r["oauth"] for gid, r in doc["refreshers"].items()}
        for oid, a in list(doc["assignments"].items()):
            new = {"cid": "c-" + paired.get(oid, oid)[:12], "kind": a["kind"], "owner": admin.config["person"],
                   "co_managers": [], "people": [], "templates": ["t-" + a["group"]], "suspended": []}
            if "provider" in a:
                new["provider"] = a["provider"]
            doc["assignments"][oid] = new
    team_ops._transact(admin, change)


class RefresherOnlyTests(Stage2TeamCase):
    """Review finding 1: a refresher who is neither an owner, a co-manager nor an administrator
    publishes token fields under its operation id and nothing else (R5, F7)."""

    def refresher_bob(self):
        admin, pinned = self.team_setup()
        bob = self.enrol_member(admin, pinned, "tb", "bob", "laptop")
        team_ops.admit(admin, "bob", ["ops"])
        oauth_ops.put_signin(admin, ENTRY, FIELD, {**TOKEN, "client_id": "fictional-client-A"}, group="ops")
        from secret_store import handover  # the refresher moves to bob's computer (design section 9)
        handover.release(admin, ENTRY, "bob/laptop", group="ops")
        handover.accept(admin, ENTRY, group="ops")
        to_templates_paired(admin)
        signin = oauth_ops.find(bob.open(), ENTRY, FIELD)
        policy = bob.policy
        self.assertEqual(policy.schema, 2)
        self.assertEqual(policy.refresher(signin.grant_id), ("bob", "laptop"))
        bob_sid = oauth_ops.key_id(bob._identity().ed25519.public_key())
        self.assertTrue(policy.refresher_only(bob_sid, signin.oauth_id))
        return admin, bob, signin

    def test_a_token_refresh_is_accepted(self):
        admin, bob, signin = self.refresher_bob()
        answer = {"access_token": "fictional-access-R9", "expires_in": 3600}
        operation = oauth_ops.new_operation()
        oauth_ops.publish(bob, signin, answer, operation)
        self.assertTrue(oauth_ops.is_published(bob.open(), signin, operation, answer))
        shared = oauth_ops.read_shared(admin.open(), oauth_ops.find(admin, ENTRY, FIELD))
        self.assertEqual((shared["access_token"], shared["client_id"]), ("fictional-access-R9", "fictional-client-A"))

    def test_a_client_id_change_under_an_operation_id_is_refused(self):
        admin, bob, signin = self.refresher_bob()
        head = bob.repo.head()
        with self.assertRaises(SecretStoreError) as caught:
            oauth_ops.publish(bob, signin, {"access_token": "fictional-access-R9", "client_id": "fictional-client-B"},
                              oauth_ops.new_operation())
        self.assertEqual(getattr(caught.exception, "code", None), "object-authority")
        self.assertEqual(bob.open().repo.head(), head)
        shared = oauth_ops.read_shared(admin.open(), oauth_ops.find(admin, ENTRY, FIELD))
        self.assertEqual((shared["access_token"], shared["client_id"]), (TOKEN["access_token"], "fictional-client-A"))

    def test_an_owner_refresher_may_still_change_other_fields(self):
        admin, _bob, _carol = self.migrated()
        oauth_ops.put_signin(admin, ENTRY, FIELD, {**TOKEN, "client_id": "fictional-client-A"})
        signin = oauth_ops.find(admin.open(), ENTRY, FIELD)
        oauth_ops.publish(admin, signin, {"client_id": "fictional-client-B"}, oauth_ops.new_operation())
        self.assertEqual(oauth_ops.read_shared(admin.open(), signin)["client_id"], "fictional-client-B")


class NewSigninSchema1Tests(Stage2TeamCase):
    def test_schema_one_keeps_the_group_shape(self):
        admin, _pinned = self.team_setup()
        oauth_ops.put_signin(admin, ENTRY, FIELD, TOKEN, group="ops", access={"owner": "ignored"})
        signin = oauth_ops.find(admin.open(), ENTRY, FIELD, "ops")
        policy = admin.policy
        self.assertEqual(policy.schema, 1)
        for oid, kind in ((signin.oauth_id, "oauth"), (signin.grant_id, "grant")):
            a = policy.doc["assignments"][oid]
            self.assertEqual({k: a[k] for k in ("group", "kind")}, {"group": "ops", "kind": kind})
            self.assertNotIn("cid", a)
        self.assertIn(f"{ENTRY}#{FIELD}", admin.list_entries("ops"))


class SigninAccessTests(unittest.TestCase):
    def test_signin_access_shapes(self):
        from test_stage2_documents import Team
        team = Team()
        policy = Policy(team.v2({}, {}))
        self.assertEqual(oauth_ops.signin_access(policy, "alice"),
                         {"owner": "alice", "co_managers": [], "people": [], "templates": [], "suspended": []})
        with self.assertRaisesRegex(SecretStoreError, "created by an administrator"):
            oauth_ops.signin_access(policy, "bob")
        given = {"owner": "bob", "co_managers": ("carol",), "people": [], "templates": [], "suspended": []}
        self.assertEqual(oauth_ops.signin_access(policy, "alice", given)["co_managers"], ["carol"])
        with self.assertRaisesRegex(SecretStoreError, "access names exactly"):
            oauth_ops.signin_access(policy, "alice", {**given, "incarnation": 1})


if __name__ == "__main__":
    unittest.main()
