"""Who may run what (design credential-admin-page.md 1.6 and 1.9, "Matrix"; packet 1G): every row of the
table, asserted against the enforcing code it names and against the page's forms, which are shown only
where the row allows. A row the code contradicts is corrected in the plan, not in the code: a failure
here names the row. Found by this test: handover-accept and supersede are enforced by
policy.is_admin_key inside handover.accept and handover.supersede, not by replace_ops._require_admin
as the plan's row names (the plan is to be corrected)."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import inspect
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

from admin_page import forms  # noqa: E402
from admin_page import operations as page_operations  # noqa: E402
from admin_page import server  # noqa: E402
from secret_store import access, delete_ops, enrol, handover, invite, migrate_templates, replace_ops, store_ops  # noqa: E402
from secret_store import move  # noqa: E402
from secret_store import request as requests  # noqa: E402
from secret_store import team as team_ops  # noqa: E402
from secret_store.policy import Policy  # noqa: E402
from team_relay import client as relay_client  # noqa: E402
from team_relay import commands as relay_commands  # noqa: E402
from team_relay import handover as relay_handover  # noqa: E402
from team_relay import page as relay_page  # noqa: E402

# Row of 1.6 -> (forms and the `who` each must carry, [(enforcing function, tokens its source holds)]).
ROWS = {
    "personal store, the person's own computers": (
        {f: "own" for f in ("list", "get-check", "put", "delete", "unfinished", "unfinished-apply",
                            "unfinished-discard", "grant-scan", "recovery-package", "share", "share-accept",
                            "share-accept-list", "add-computer", "enrol-approve", "handover-release")},
        [(handover.release, ("signin.mine", "refuse_other"))]),
    "personal replace-signin: an administrator whose computer is the refresher": (
        {"replace-signin": "administrator"},
        [(replace_ops.replace, ("_is_admin(store)", "signin.mine", "even_if_working and not admin"))]),
    "team store read: members of the group and administrators": (
        {"list-group": "group-member", "get-check-group": "group-member"},
        [(Policy.members, ("administrators",))]),
    "team store update of an existing entry: members of the group (may_write)": (
        {"put-group-update": "group-member", "replace-signin-group": "administrator"},
        [(Policy.may_write, ()), (replace_ops.replace, ("_is_admin(store)", "signin.mine"))]),
    "team handover-release: the current refresher computer, administrator or not": (
        {"handover-release-group": "group-member"},
        [(handover.release, ("signin.mine",))]),
    "team create, delete, delete --field: administrators": (
        {"put-group-new": "administrator", "delete-group": "administrator", "delete-group-field": "administrator",
         "delete-field": "administrator"},
        [(store_ops.build_put, ("next_policy",)), (delete_ops._tombstone_commit, ("retire",))]),
    "unfinished, grant-scan, recovery-package --team: any member computer": (
        {"unfinished-team": "member", "unfinished-team-apply": "member", "unfinished-team-discard": "member",
         "grant-scan-team": "member", "recovery-package-team": "member"},
        []),
    # Stage 2 (credential-admin-stage-2.md, P): team-groups is gone, so its two forms are; templates are
    # page actions (ACTION_ROWS below)
    "invite, team-admit, team-remove, enrol-approve --team, handover-accept, supersede: administrators": (
        {f: "administrator" for f in ("invite", "invitation-new", "invitation-continue", "invitation-cancel", "team-admit", "team-remove",
                                      "team-remove-computer", "enrol-approve-team", "handover-accept", "supersede",
                                      "supersede-all")},
        [(invite.check_can_invite, ("_require_admin",)), (team_ops._require_admin, ("administrator",)),
         (enrol._check_approver, ("is_admin_key",)), (handover.accept, ("is_admin_key", "only an administrator")),
         (handover.supersede, ("is_admin_key", "only an administrator"))]),
    "every relay administrator command, the ticks, relay-account, relay-log, relay-status: administrators": (
        {f.id: "administrator" for f in forms.REGISTRY.values()
         if f.home == "relay" and f.command not in ("relay-signin", "relay-signout")},
        [(relay_commands._admin_client, ("admin=True",)), (relay_client.RelayClient.admin, ("store key",)),
         (relay_page.for_this_computer, ("administrators",))]),
    "relay-signin, relay-signout: any member, own account": (
        {"relay-signin": "member", "relay-signout": "member"},
        [(relay_commands.relay_signin, ("_member_client",)), (relay_commands.relay_signout, ("_member_client",))]),
}


# Stage 2 (R5): the page's actions (forms.ACTIONS, POST /api/act) -> (the `who` each carries, [(enforcing
# function, tokens its source holds)]). The action's `who` only decides whether the page offers it; the
# store and the relay are the authority, so a member's sharing change becomes a request (R2) whose maker
# must be owner or co-manager and not suspended, and only an administrator approves it.
ACTION_ROWS = {
    "templates: create, rename, people, retire: administrators": (
        {a: "administrator" for a in ("template-create", "template-rename", "template-people", "template-retire")},
        [(team_ops._transact, ("_require_admin",)), (team_ops.template_create, ("_transact",))]),
    "share, unshare, co-manager, transfer, account, delete: owner or co-manager by request, administrator at once": (
        {a: "member" for a in ("share", "unshare", "co-manager-add", "co-manager-remove", "transfer", "account",
                               "delete-request")},
        [(server.Operations.run, ("if not admin:", "self._ask(")), (server.Operations._share, ('identity.get("administrator")',)),
         (requests.make, ("an administrator's own change is applied at once",)),
         (access.managers_v2, ("suspended",)), (requests.approve, ("_require_admin",))]),
    "register a static credential: any enrolled person, by request (G6)": (
        {"register-request": "member"},
        [(requests.make, ('payload["kind"] == "static"',)), (server.App.act, ('identity.get("administrator")',))]),
    "remove all access, suspend, clear a suspension: administrators": (
        {a: "administrator" for a in ("remove-access", "suspend", "unsuspend")},
        [(team_ops.suspend, ("_transact",)), (team_ops.revoke, ("change_access",))]),
    "approve, decline: administrators; withdraw, accept a transfer: the person themselves": (
        {"request-approve": "administrator", "request-decline": "administrator", "request-withdraw": "own",
         "transfer-accept": "own", "request-cleanup": "member"},
        [(requests.approve, ("_require_admin", "shown_hash")), (requests.decline, ("administrator",))]),
    "the migration: gate, compare, publish, finish: administrators, no undo": (
        {a: "administrator" for a in ("migration-gate", "migration-compare", "migration-publish", "migration-finish")},
        [(migrate_templates.gate, ("only an administrator migrates the team",)),
         (migrate_templates.publish, ("_require_admin",)), (migrate_templates.finish, ("_require_admin",))]),
    "relay-serve, relay-delete: administrator, or own credential with its condition (R5, R7)": (
        {"relay-serve": "member", "relay-delete": "member"},
        [(server.Operations.run, ('"condition": _condition(values)',))]),
    "relay-revoke-grant: administrators (person scope)": (
        {"relay-revoke-grant": "administrator"},
        [(server.Operations.run, ('"revoke-grant"',))]),
    # Stage 3 (credential-admin-stage-3.md, V, V1, H, P; packet 3D): the page offers each step, and
    # secret_store/move.py, team_relay/handover.py, the stores and the relay decide. A member's copy into
    # the team vault is a register request and their retire a delete request; a private move is the
    # owner's own; only an administrator hands a sign-in over, and never a provider that keeps its token
    "moves: start, resume, drop: any member; a member's team copy and retire are requests (V)": (
        {a: "member" for a in ("move-start", "move-resume", "move-drop")},
        [(page_operations.Moves.run, ("move.to_relay", "move.resume", "move.drop")),
         (move._copy, ("delete_ops._is_admin(dest)", '"register"')),
         (move.to_relay, ("not yours", "comes from the personal vault"))]),
    "handover: start, resume, recover: administrators; a provider that keeps its token refused (V, H)": (
        {a: "administrator" for a in ("handover-start", "handover-resume", "handover-recover")},
        [(page_operations.Moves.hooks, ('"not-rotating"', '"no-handover"')),
         (relay_handover.run, ("check_provider", "refuse_other"))]),
}


class Matrix(unittest.TestCase):
    def test_every_row_against_its_forms_and_its_enforcing_code(self):
        for row, (who, enforcing) in ROWS.items():
            with self.subTest(row=row):
                for form_id, expected in who.items():
                    self.assertEqual(forms.get(form_id).who, expected, f"{row}: form {form_id}")
                for function, tokens in enforcing:
                    source = inspect.getsource(function)
                    for token in tokens:
                        self.assertIn(token, source, f"{row}: {function.__qualname__} lacks {token!r}")

    def test_every_stage_2_action_against_its_row_and_its_enforcing_code(self):
        for row, (who, enforcing) in ACTION_ROWS.items():
            with self.subTest(row=row):
                for action_id, expected in who.items():
                    self.assertEqual(forms.action(action_id).who, expected, f"{row}: action {action_id}")
                for function, tokens in enforcing:
                    source = inspect.getsource(function)
                    for token in tokens:
                        self.assertIn(token, source, f"{row}: {function.__qualname__} lacks {token!r}")

    def test_every_stage_2_and_stage_3_action_is_in_a_row(self):
        covered = {action_id for who, _ in ACTION_ROWS.values() for action_id in who}
        self.assertEqual(sorted(set(forms.ACTIONS) ^ covered), [])

    def test_no_team_groups_form_is_left(self):
        self.assertEqual([f for f in forms.REGISTRY.values() if f.command == "team-groups"], [])

    def test_every_form_is_in_a_row(self):
        covered = {form_id for who, _ in ROWS.values() for form_id in who}
        self.assertEqual(sorted(set(forms.REGISTRY) - covered), [])

    def test_relay_log_has_no_member_form(self):
        self.assertEqual({f.who for f in forms.REGISTRY.values() if f.command == "relay-log"}, {"administrator"})

    def test_the_page_is_never_the_authority(self):
        """A form the row allows still runs today's command, whose own refusal is the last word: the
        form carries no identity into the argv."""
        for form in forms.REGISTRY.values():
            fields = {f.name: (["ops"] if f.many else True if f.rule == "flag" else
                               "0123456789abcdef" if f.rule == "id" else "a/b" if f.rule == "target" else
                               "a@example.com" if f.rule == "account" else "2026-01-01" if f.rule == "date" else
                               "requests/0123456789abcdef.share.json" if f.rule == "share-path" else
                               "{}" if f.rule == "record" else "ops") for f in form.fields}
            argv = form.argv(fields, {"administrator": True, "person": "alice"}, spool=lambda text: "spool.json")
            self.assertNotIn("alice", argv)
            self.assertNotIn("--administrator", argv)


if __name__ == "__main__":
    unittest.main()
