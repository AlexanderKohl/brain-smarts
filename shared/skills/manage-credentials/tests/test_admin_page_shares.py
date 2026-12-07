"""Logins shared with you appear by themselves (design credential-page-linked-tools.md): the inventory
lists the waiting shares of the person on this computer, names only, with the unchecked files apart;
Credentials shows one Accept each; the List button shows them instead of a job whose output the page
never receives. Every person and value is fictional."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import sys
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))

import admin_page_fixtures as fx  # noqa: E402

STATIC = SKILL / "scripts" / "admin_page" / "static"
SCREENS = (STATIC / "screens.js").read_text("utf-8")
PAGE = (STATIC / "page.js").read_text("utf-8")
GOOD = "requests/" + "a" * 16 + ".share.json"
SECOND = "requests/" + "c" * 16 + ".share.json"
BAD = "requests/" + "b" * 16 + ".share.json"


def source(found=(), failed=()):
    return lambda team: (list(found), list(failed))


class Inventory(fx.Base):
    def test_a_share_appears_with_its_path_entry_and_sharer(self):
        data = self.load(shares=source([(SECOND, {"entry": "Zeta", "from": "member-b"}),
                                        (GOOD, {"entry": "Ads", "from": "member-c"})]))
        self.assertEqual(data["shares"], [{"path": GOOD, "entry": "Ads", "from": "member-c", "taken": False},
                                          {"path": SECOND, "entry": "Zeta", "from": "member-b", "taken": False}])
        self.assertTrue(data["shares_read"])

    def test_a_name_the_personal_store_holds_is_marked(self):
        data = self.load(shares=source([(GOOD, {"entry": "Bank", "from": "member-b"})]))
        self.assertTrue(data["shares"][0]["taken"])

    def test_an_unchecked_file_is_apart_and_hides_nothing(self):
        data = self.load(shares=source([(GOOD, {"entry": "Ads", "from": "member-b"})], [(BAD, "a share file is malformed")]))
        self.assertEqual([s["path"] for s in data["shares"]], [GOOD])
        self.assertEqual(data["shares_unchecked"], [{"path": BAD, "problem": "a share file is malformed"}])

    def test_unreadable_shares_leave_the_rest(self):
        def broken(team):
            raise OSError("no clone")
        data = self.load(shares=broken)
        self.assertEqual((data["shares"], data["shares_unchecked"], data["shares_read"]), ([], [], False))
        self.assertTrue(data["credentials"])

    def test_no_team_store_no_shares(self):
        data = self.load(team=False, shares=source([(GOOD, {"entry": "Ads", "from": "member-b"})]))
        self.assertEqual(data["shares"], [])


class Page(unittest.TestCase):
    def test_credentials_shows_one_accept_per_share(self):
        self.assertIn('action("share-accept", {file: s.path}, "Accept")', SCREENS)
        self.assertIn('action("share-accept", {file: s.path}, "Accept under another name")', SCREENS)
        self.assertIn("sharesWaiting(),", SCREENS)

    def test_no_accept_while_a_share_file_cannot_be_checked(self):
        # Review round 1, finding 2: share-accept refuses every share while one file fails its check.
        self.assertIn("const blocked = unchecked.length > 0;", SCREENS)
        self.assertIn('h("td", {}, blocked ? h("span", {class: "muted small"}, "Blocked by the share file below") : s.taken ?', SCREENS)
        self.assertIn('"A share file that cannot be checked blocks taking any share until it is removed: " + unchecked.map((u) => u.path).join(", ")', SCREENS)

    def test_the_overview_says_a_failed_read(self):
        # Review round 1, finding 3: a failed read was shown as no waiting shares.
        self.assertIn('data.shares_read === false ? h("p", {class: "bad"}, "The logins shared with you could not be read.")', PAGE)

    def test_the_overview_counts_waiting_shares(self):
        self.assertIn('"Shared with you, waiting"', PAGE)
        self.assertIn("data.shares.length", PAGE)

    def test_the_list_button_shows_the_inventory_not_a_job(self):
        # Before: the button ran share-accept-list as a job, whose printed list never reaches the page.
        self.assertNotIn('action("share-accept-list"', SCREENS)
        self.assertIn('onclick: async () => { await load(); show("credentials"); }}, "List logins shared with me")', SCREENS)


if __name__ == "__main__":
    unittest.main()
