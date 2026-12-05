"""The permission matrix with managers (design credential-admin-stage-2.md, R5, T "Matrix"; packet 2F):
every cell of R5 checked against the code that enforces it, on documents built here. Reading a team
value (Policy.readers_for), calling through the relay (access.granted, the function the relay runs),
changing a value (Policy.may_write), the refresher who publishes its paired OAuth revision and
nothing else, a manager's replace-signin answered with AdministratorStep, relay-record refused to a
manager, sharing and its kin applied at once for an administrator and by request for an owner or
co-manager, template, suspension and person operations for administrators only, the relay mutations
the page offers and the ones it does not, deletion by request, and suspension above every source.
The relay's own per-resource gate is tested in brain-relay. Every key is generated here."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import contextlib
import copy
import inspect
import unittest
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace
from unittest import mock

from test_stage2_documents import REPO, Team, assignment, entry
from test_stage2_requests_unit import relay_key

from admin_page import forms  # noqa: E402
from secret_store import accept, access, replace_ops, request, signing  # noqa: E402
from secret_store import team as team_ops  # noqa: E402
from secret_store.errors import SecretStoreError  # noqa: E402
from secret_store.policy import Policy  # noqa: E402
from team_relay import commands as relay_commands  # noqa: E402
from team_relay import document  # noqa: E402

NOW = datetime(2026, 12, 5, 9, 12, tzinfo=timezone(timedelta(hours=10)))
EVERYONE = ("alice", "bob", "carol", "dave", "erin", "frank")


class Crew(Team):
    """Team's alice (administrator), bob and carol, with dave, erin and frank (a laptop each)."""

    def __init__(self):
        super().__init__()
        for person in ("dave", "erin", "frank"):
            public, signer = entry()
            self.people[person] = {"computers": {"laptop": public}, "disabled_refresher": []}
            self.signers[(person, "laptop")] = signer


def access_fields(owner, co=(), people=(), templates=(), suspended=()):
    return {"owner": owner, "co_managers": list(co), "people": list(people), "templates": list(templates),
            "suspended": list(suspended)}


class Matrix(unittest.TestCase):
    """c-1 (static): owner bob, co-manager dave, erin directly, carol through t-shared; frank nothing.
    c-2 (a sign-in): owner alice, bob and carol directly, carol's laptop refreshes it.
    c-3 (static): owner bob, carol directly, bob suspended on it."""

    def setUp(self):
        self.team = Crew()
        templates = {"t-shared": {"name": "Shared", "people": ["carol"], "retired": False}}
        c2 = {"owner": "alice", "people": ["bob", "carol"], "provider": "highlevel"}
        self.policy = Policy(self.team.v2(templates, {
            "o-1": assignment("c-1", owner="bob", co=["dave"], people=["erin"], templates=["t-shared"]),
            "o-2": assignment("c-2", kind="oauth", **c2), "o-2g": assignment("c-2", kind="grant", **c2),
            "o-3": assignment("c-3", owner="bob", people=["carol"], suspended=["bob"])},
            refreshers={"o-2g": {"person": "carol", "computer": "laptop", "oauth": "o-2"}}))
        self.objects = {oid: {"revision": 1, "hash": f"{i:064x}"} for i, oid in enumerate(
            ["o-1", "o-2", "o-2g", "o-3"] + [f"index-p-{p}" for p in EVERYONE], start=1)}
        self.snap = request.Snapshot(self.policy, self.objects, {"Ops API": "c-1", "ghl": "c-2", "Old API": "c-3"},
                                     None, frozenset())

    def sid(self, person, computer="laptop"):
        return self.team.sign_id(person, computer)

    def draft(self, person, action, payload, cid="c-1"):
        return request.draft(self.snap, (person, "laptop"), self.team.signers[(person, "laptop")], action, payload,
                             cid, "team", NOW)

    # read a team-vault value; call through the relay
    def test_read_owner_co_manager_people_templates_and_administrators_minus_suspended(self):
        self.assertEqual(access.vault_reader_people(self.policy, "o-1"), {"alice", "bob", "carol", "dave", "erin"})
        self.assertEqual(access.vault_reader_people(self.policy, "o-3"), {"alice", "carol"})  # bob suspended
        self.assertIn(self.policy.recovery[0], self.policy.readers_for("o-1"))
        self.assertEqual(set(self.policy.readers_for("o-1")) - {self.policy.recovery[0]},
                         self.team.enc_ids(self.policy, "alice", "bob", "carol", "dave", "erin"))

    def test_call_through_the_relay_counts_every_administrator_and_every_source(self):
        record = access_fields("bob", co=["dave"], people=["erin"], templates=["t-shared"])
        for person in EVERYONE:
            with self.subTest(person=person):
                self.assertEqual(access.granted(self.policy, person, record), person != "frank")  # alice implicit
        self.assertEqual(access.callers(self.policy, record), {"alice", "bob", "carol", "dave", "erin"})
        suspended = access_fields("bob", people=["carol"], suspended=["bob"])
        self.assertEqual(access.callers(self.policy, suspended), {"alice", "carol"})

    # change the value: put, relay-put, relay-connect, relay-test
    def test_change_the_value_administrator_and_own_credential_only(self):
        expected = {"alice": True, "bob": True, "dave": True, "carol": False, "erin": False, "frank": False}
        for person, allowed in expected.items():
            with self.subTest(person=person):
                self.assertEqual(self.policy.may_write(self.sid(person), "o-1"), allowed)
        self.assertTrue(self.policy.may_write(self.sid("alice", "desk"), "o-1"))
        self.assertFalse(self.policy.may_write(self.sid("bob"), "o-3"), "a suspended owner changes nothing")
        self.assertEqual(self.policy.managers("o-1"), {"bob", "dave"})

    # publish a refresh: the designated refresher computer only (F7)
    def test_the_refresher_publishes_its_paired_oauth_revision_and_nothing_else(self):
        carol = self.sid("carol")
        self.assertTrue(self.policy.may_write(carol, "o-2"))
        self.assertTrue(self.policy.refresher_only(carol, "o-2"), "carol's only authority is the refresh")
        self.assertTrue(self.policy.may_write(carol, "o-2g"))
        self.assertFalse(self.policy.may_write(carol, "o-1"), "a reader through a template writes nothing")
        self.assertFalse(self.policy.may_write(self.sid("bob"), "o-2"), "a person with access is no refresher")
        self.assertFalse(self.policy.may_write(self.sid("alice", "desk"), "o-2g"), "a grant is the refresher's")
        self.assertFalse(self.policy.refresher_only(self.sid("alice", "desk"), "o-2"))
        self.assertEqual(set(self.policy.readers_for("o-2g")),
                         {self.policy.recovery[0], self.policy.computers[("carol", "laptop")][0]})

    # replace-signin: today's administrator-assisted workflow (F12)
    def test_a_managers_replace_signin_gets_administrator_step(self):
        signin = SimpleNamespace(refresher=("bob", "laptop"), mine=True, journal_key="k", field="oauth_token_json",
                                 group="c-1")
        journal = mock.Mock(lock=mock.Mock(return_value=contextlib.nullcontext()),
                            read=mock.Mock(return_value={"state": "calling"}))
        store = SimpleNamespace(policy=self.policy, _identity=lambda: SimpleNamespace(
            ed25519=self.team.signers[("bob", "laptop")]))
        with mock.patch.object(replace_ops, "discard_retired"), \
                mock.patch.object(replace_ops, "_choose", return_value=signin), \
                mock.patch.object(replace_ops, "delete_command", return_value="delete --entry ghl"), \
                mock.patch.object(replace_ops, "_keep") as keep, mock.patch.object(replace_ops, "_delete") as delete:
            with self.assertRaises(replace_ops.AdministratorStep):
                replace_ops.replace(store, "ghl", journal=journal)
        keep.assert_not_called()
        delete.assert_not_called()

    # relay-record (hosts, paths): administrator signature only (F13)
    def test_relay_record_is_refused_to_a_manager(self):
        alice = self.team.signers[("alice", "desk")]
        first = document.first(self.policy, alice, "https://relay.example.com", relay_key(), "alice")
        with self.assertRaisesRegex(SecretStoreError, "not signed by an administrator"):
            document.next_version(first, self.policy, self.team.signers[("bob", "laptop")],
                                  lambda d: d["credentials"].update({"hl": {"provider": "highlevel"}}))
        by_bob = copy.deepcopy({k: v for k, v in first.items() if k != "signature"})
        by_bob["writer"] = self.sid("bob")
        with self.assertRaisesRegex(SecretStoreError, "not signed by an administrator"):
            document.verify(signing.sign(by_bob, self.team.signers[("bob", "laptop")]), self.policy)
        with self.assertRaises(SecretStoreError):
            request.draft(self.snap, ("bob", "laptop"), self.team.signers[("bob", "laptop")], "relay-record",
                          {"hosts": []}, "c-1", "team", NOW)

    # share, unshare, co-manager, transfer, account: instant for an administrator, request for a manager
    def test_sharing_is_a_request_for_owner_and_co_manager_and_refused_to_others(self):
        for person in ("bob", "dave"):
            with self.subTest(person=person):
                doc = self.draft(person, "share", {"person": "frank"})
                self.assertEqual(doc["by"], [person, "laptop"])
        for person, payload in (("erin", {"person": "frank"}), ("carol", {"template": "t-shared"}),
                                ("frank", {"person": "frank"})):
            with self.subTest(person=person), self.assertRaisesRegex(SecretStoreError, "owner or co-manager"):
                self.draft(person, "share", payload)
        for action, payload in (("co-manager", {"person": "erin", "add": True}), ("transfer", {"to": "erin"}),
                                ("unshare", {"person": "erin"})):
            with self.subTest(action=action):
                self.draft("dave", action, payload)
                with self.assertRaises(SecretStoreError):
                    self.draft("erin", action, payload)

    def test_an_administrators_own_change_needs_no_request(self):
        store = SimpleNamespace(policy=self.policy, _identity=lambda: SimpleNamespace(
            person="alice", ed25519=self.team.signers[("alice", "desk")]))
        with self.assertRaisesRegex(SecretStoreError, "applied at once"):
            request.make(store, "share", {"person": "frank"}, cid="c-1")
        for function in (team_ops.share, team_ops.co_manager, team_ops.transfer):
            self.assertIn("change_access", inspect.getsource(function))
        self.assertIn("_transact", inspect.getsource(team_ops.change_access))

    # template people, create, rename, retire; revoke, suspend, remove: administrators only
    def test_templates_suspension_and_people_are_administrator_only(self):
        self.assertIn("_require_admin(store)", inspect.getsource(team_ops._transact))
        for function in (team_ops.template_create, team_ops.template_rename, team_ops.template_retire,
                         team_ops.template_people, team_ops.suspend, team_ops.remove):
            self.assertIn("_transact(", inspect.getsource(function), function.__name__)
        self.assertIn("change_access", inspect.getsource(team_ops.revoke))
        for person, computer, allowed in (("alice", "desk", True), ("bob", "laptop", False), ("dave", "laptop", False)):
            store = SimpleNamespace(policy=self.policy, _identity=lambda p=person, c=computer: SimpleNamespace(
                ed25519=self.team.signers[(p, c)]))
            if allowed:
                team_ops._require_admin(store)
            else:
                with self.assertRaisesRegex(SecretStoreError, "only an administrator"):
                    team_ops._require_admin(store)
        for action in ("template-create", "template-rename", "template-people", "template-retire", "suspend",
                       "unsuspend", "remove-access"):
            self.assertEqual(forms.action(action).who, "administrator")

    # relay-serve, relay-delete (per credential, conditional); relay-revoke (command line only);
    # relay-revoke-grant and the person-wide relay operations (administrators)
    def test_the_relay_mutations_by_scope(self):
        for action in ("relay-serve", "relay-delete"):
            self.assertEqual(forms.action(action).who, "member")  # the relay gate decides per credential
        self.assertEqual(forms.action("relay-revoke-grant").who, "administrator")
        self.assertIn("relay-revoke", forms.NOT_OFFERED)
        self.assertNotIn("relay-revoke", forms.ACTIONS)
        self.assertIn("relay-revoke", relay_commands.COMMAND_LINE_ONLY)
        relay_forms = {f.command: f.who for f in forms.REGISTRY.values() if f.home == "relay"}
        for command in ("relay-disable", "relay-enable", "relay-record", "relay-account"):
            self.assertEqual(relay_forms.get(command), "administrator", command)

    # use another person's per-person grant: own grant only (the account a person may connect is theirs)
    def test_a_per_person_account_is_the_persons_own(self):
        record = {"per_person": True, "accounts": {"bob": "Bob@Example.com"}}
        self.assertEqual(access.account_requirement(record, "bob"), "bob@example.com")
        self.assertIsNone(access.account_requirement(record, "dave"), "a manager gets no one else's account")
        self.assertIsNone(access.account_requirement({"accounts": {"bob": "b@example.com"}}, "bob"))

    # delete, move: an administrator at once; an owner or co-manager by request (R4)
    def test_delete_is_a_request_for_managers_and_immediate_for_administrators(self):
        doc = self.draft("dave", "delete", {})
        self.assertEqual(sorted(t["id"] for t in doc["base"]["targets"]), ["o-1"])
        with self.assertRaisesRegex(SecretStoreError, "owner or co-manager"):
            self.draft("erin", "delete", {})
        self.assertIn("only an administrator may delete an object", inspect.getsource(accept._structural))

    # suspension takes precedence over every source and over management
    def test_suspension_outranks_every_source_and_management(self):
        with self.assertRaisesRegex(SecretStoreError, "owner or co-manager"):
            self.draft("bob", "share", {"person": "frank"}, cid="c-3")
        self.assertNotIn("bob", access.managers_v2(self.policy.doc, self.policy.doc["assignments"]["o-3"]))
        doc = copy.deepcopy(self.policy.doc)
        doc["assignments"]["o-1"]["suspended"] = ["alice"]
        with self.assertRaises(SecretStoreError):
            Policy({k: v for k, v in doc.items()})  # an administrator is never suspended (2A)
        self.assertEqual(REPO, self.policy.repository)


if __name__ == "__main__":
    unittest.main()
