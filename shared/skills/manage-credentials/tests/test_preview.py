"""The approval preview (design credential-admin-stage-2.md, R3, T; packet 2F): for each action the
before-and-after an administrator sees, in the documents' fixed row order, every changed line marked,
the effective readers or callers through M2's functions (implicit administrators counted), the
delegation note only when a template is attached, the templates by name with their people, the lost
access flagged, and the after that approval writes, which is the preview's own. Pure: documents built
here (test_stage2_requests_unit.Fixture); every key is generated here and every value is fictional."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import copy
import unittest
from unittest import mock

from test_stage2_documents_access import THIRD
from test_stage2_requests_unit import NOW, Fixture

from admin_page import preview  # noqa: E402
from secret_store import access, request  # noqa: E402
from secret_store.errors import SecretStoreError  # noqa: E402
from secret_store.policy import object_hash  # noqa: E402

TEAM_ROWS = ["owner", "co_managers", "people", "templates", "suspended", "readers"]


def rows(shown):
    return {r["field"]: r for r in shown["rows"]}


class PreviewTests(Fixture):
    def setUp(self):
        super().setUp()
        # the drafts are made at the fixture's NOW and expire ten days later: read them at NOW, not today
        patcher = mock.patch.object(request, "_now", lambda now=None: (now or NOW).replace(microsecond=0))
        patcher.start()
        self.addCleanup(patcher.stop)

    def show(self, action, payload, cid="c-1", home="team", person="bob"):
        doc = self.draft(action, payload, cid=cid, home=home, person=person)
        return doc, preview.diff(doc, self.snap)

    def test_every_team_action_has_the_fixed_row_order_and_marks_only_what_changes(self):
        # carol reads c-1 through t-shared already and bob owns it, so neither share changes its readers
        cases = {("share", "person"): ("share", {"person": "carol"}, {"people"}),
                 ("share", "template"): ("share", {"template": "t-ops"}, {"templates"}),
                 ("unshare", "template"): ("unshare", {"template": "t-shared"}, {"templates", "readers"}),
                 ("co-manager", "add"): ("co-manager", {"person": "carol", "add": True}, {"co_managers"}),
                 ("transfer", "to"): ("transfer", {"to": "carol"}, {"owner", "co_managers"})}
        for name, (action, payload, changed) in cases.items():
            with self.subTest(case=name):
                _doc, shown = self.show(action, payload)
                self.assertEqual([r["field"] for r in shown["rows"]], TEAM_ROWS)
                self.assertEqual({r["field"] for r in shown["rows"] if r["changed"]}, changed)
                self.assertIsNone(shown["stale"])
                self.assertIsNone(shown["error"])
                self.assertEqual(shown["name"], "Ops API")
                self.assertEqual(shown["by"], "bob/laptop")

    def test_the_delegation_note_only_when_a_template_is_attached(self):
        self.assertEqual(self.show("share", {"template": "t-ops"})[1]["note"], preview.NOTE)
        self.assertIsNone(self.show("share", {"person": "carol"})[1]["note"])
        self.assertIsNone(self.show("unshare", {"template": "t-shared"})[1]["note"])

    def test_templates_are_listed_by_name_with_their_people(self):
        shown = self.show("share", {"template": "t-ops"})[1]
        self.assertEqual([(t["id"], t["name"], t["people"]) for t in shown["templates"]],
                         [("t-ops", "Ops", ["bob"]), ("t-shared", "Shared", ["carol"])])  # Ops before Shared

    def test_lost_access_is_flagged_and_the_owner_keeps_reading(self):
        shown = self.show("unshare", {"template": "t-shared"})[1]
        self.assertEqual(shown["lost"], ["carol"])
        self.assertEqual(rows(shown)["readers"]["removed"], ["carol"])
        self.assertEqual(rows(shown)["readers"]["after"], ["alice", "bob"])  # the owner and the administrator

    def test_transfer_moves_the_owner_and_keeps_the_old_one_as_co_manager(self):
        shown = self.show("transfer", {"to": "carol"})[1]
        self.assertEqual((rows(shown)["owner"]["before"], rows(shown)["owner"]["after"]), ("bob", "carol"))
        self.assertEqual(rows(shown)["co_managers"]["after"], ["bob"])
        self.assertEqual(shown["lost"], [])

    def test_a_relay_share_counts_the_implicit_administrator_among_the_callers(self):
        shown = self.show("share", {"person": "carol"}, cid="r-1", home="relay")[1]
        callers = rows(shown)["callers"]
        self.assertIn("alice", callers["before"])
        self.assertEqual(callers["added"], ["carol"])
        self.assertEqual(shown["rows"][-1]["field"], "callers")
        self.assertIn("accounts", rows(shown))  # a per-person record shows its account bindings
        self.assertEqual(shown["name"], "workspace")

    def test_an_account_binding_is_one_line_per_person(self):
        shown = self.show("account", {"person": "carol", "account": "carol@example.com"}, cid="r-1", home="relay")[1]
        accounts = rows(shown)["accounts"]
        self.assertTrue(accounts["changed"])
        self.assertIn("carol: carol@example.com", accounts["after"])

    def test_approval_writes_exactly_the_after_the_preview_shows(self):
        for action, payload in (("share", {"template": "t-ops"}), ("co-manager", {"person": "carol", "add": True}),
                                ("transfer", {"to": "carol"}), ("unshare", {"template": "t-shared"})):
            with self.subTest(action=action):
                doc, shown = self.show(action, payload)
                before, after = request.changed_access(doc, self.snap)
                edited = copy.deepcopy(before)
                request.edit(edited, action, payload, self.snap.policy.doc)
                self.assertEqual({k: edited[k] for k in preview.ROWS if k in edited},
                                 {k: after[k] for k in preview.ROWS if k in after})
                for row in shown["rows"]:
                    if row["field"] in after and row["field"] != "templates":
                        want = after[row["field"]]
                        self.assertEqual(row["after"], want if isinstance(want, str) else sorted(want))
                self.assertEqual(rows(shown)["readers"]["after"],
                                 sorted(access.readers_v2(self.snap.policy.doc, after)))
                self.assertEqual(shown["request_hash"], object_hash(doc))

    def test_register_shows_names_only_and_delete_every_object_it_retires(self):
        doc, _staged = self.register()
        shown = preview.diff(doc, self.snap)
        self.assertEqual(shown["register"]["fields"], ["token"])
        self.assertEqual(shown["register"]["owner"], "carol")
        self.assertEqual(shown["register"]["kind"], "static")
        self.assertNotIn(THIRD, repr(shown))
        doc = self.draft("delete", {}, cid="c-3")
        shown = preview.diff(doc, self.snap)
        self.assertEqual([o["id"] for o in shown["delete"]["objects"]], ["o-3", "o-3g"])
        self.assertEqual(shown["delete"]["retire"], "c-3")
        self.assertEqual(shown["lost"], sorted(shown["lost"]))
        self.assertIn("bob", shown["lost"])

    def test_a_request_gone_stale_still_says_why_and_a_foreign_one_is_refused(self):
        doc = self.draft("share", {"person": "carol"})
        moved = dict(self.objects, **{"o-1": {"revision": 2, "hash": "f" * 64}})
        shown = preview.diff(doc, self.snapshot(objects=moved))
        self.assertIsNotNone(shown["stale"])
        foreign = copy.deepcopy(doc)
        foreign["repository"] = "f" * 32
        with self.assertRaises(SecretStoreError):
            preview.diff(foreign, self.snap)


if __name__ == "__main__":
    unittest.main()
