"""The page review of 1.3.4 (design credential-page-linked-tools.md): the Groups and Migration screens are gone
for good while the command-line migrate-templates and team-groups stay; every form field naming something
that exists is a choice from the inventory; Kind is shown as Type; the command line on macOS and Linux."""

from __future__ import annotations

import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import ast
import json
import re
import sys
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))

from admin_page import forms  # noqa: E402

PAGE = SKILL / "scripts" / "admin_page"
HTML = (PAGE / "page.html").read_text("utf-8")
PAGE_JS = (PAGE / "static" / "page.js").read_text("utf-8")
SCRIPT = "".join((PAGE / "static" / name).read_text("utf-8") for name in ("page.js", "screens.js", "moves.js"))
EXPLAIN = json.loads((PAGE / "static" / "explain.json").read_text("utf-8"))
FREE_RULES = {"account", "date", "text", "label", "record", "flag", "number", "count"}


class ScreensGone(unittest.TestCase):
    def test_no_groups_or_migration_screen(self):
        for screen in ("groups", "migration"):
            self.assertNotIn(f'data-screen="{screen}"', HTML)
            self.assertNotIn(f'id="screen-{screen}"', HTML)
            self.assertNotIn(f'show("{screen}")', SCRIPT)
        for gone in ("renderGroups", "renderMigration", "Open Migration", "team-groups-create", "team-groups-set",
                     "Migration screen"):
            self.assertNotIn(gone, SCRIPT + json.dumps(EXPLAIN))
        self.assertNotIn("groups", EXPLAIN["later"])

    def test_the_command_line_keeps_migrate_templates_and_team_groups(self):
        scripts = SKILL / "scripts"
        self.assertTrue(list(scripts.rglob("migrate_templates.py")))
        self.assertTrue(any("team-groups" in p.read_text("utf-8", errors="ignore") for p in scripts.rglob("*.py")))
        self.assertIn("migrate-templates", SCRIPT)  # the page names the command for a team still on groups


class Dropdowns(unittest.TestCase):
    def test_every_field_naming_something_that_exists_has_a_choice(self):
        cases = set(re.findall(r'case "([a-z_]+)"', PAGE_JS[PAGE_JS.index("function fieldChoices"):PAGE_JS.index("function openForm")]))
        block = re.search(r"const FREE_NAMES = (\{.*?\});", PAGE_JS).group(1)
        free = {form: re.findall(r'"([a-z_]+)"', names) for form, names in re.findall(r'"?([a-z-]+)"?: \[([^\]]*)\]', block)}
        for form in forms.REGISTRY.values():
            for f in form.fields:
                if f.rule in FREE_RULES or f.name in ("secret", "empty_json") or f.name in free.get(form.id, []):
                    continue
                self.assertIn(f.name, cases, (form.id, f.name))

    def test_a_select_is_read_as_one_value_or_a_list(self):
        self.assertIn('input.tagName === "SELECT"', PAGE_JS)
        self.assertIn('h("select", {multiple: field.list}', PAGE_JS)


class TypeNotKind(unittest.TestCase):
    def test_kind_is_shown_as_type(self):
        for shown in ('"Kind"', "Every kind", "1 Kind", "Three kinds", "home and kind", "What kind"):
            self.assertNotIn(shown, SCRIPT)
        self.assertIn('"Type"', SCRIPT)
        self.assertNotIn(" kind", EXPLAIN["intro"])
        self.assertIn("kind", forms.ACTIONS["move-start"].describe()["fields"][0]["name"])  # internal ids stay


class CommandLine(unittest.TestCase):
    def test_macos_and_linux_use_python3_and_forward_slashes(self):
        for platform in ("darwin", "linux"):
            line = forms.command_line(["list", "--group", "team"], "/srv/example/brain", platform=platform)
            self.assertEqual(line, "cd /srv/example/brain; python3 shared/skills/manage-credentials/scripts/brain_secrets.py "
                                   "list --group team")
            self.assertEqual(forms.command_line(["supersede", "--confirmation", "it's revoked"], "/srv/a b", platform=platform),
                             "cd '/srv/a b'; python3 shared/skills/manage-credentials/scripts/brain_secrets.py supersede "
                             "--confirmation 'it'\\''s revoked'")

    def test_windows_unchanged(self):
        self.assertEqual(forms.command_line(["relay-delete", "--credential", "hl"], r"D:\work\brain", platform="win32"),
                         r"cd D:\work\brain; python shared\skills\manage-credentials\scripts\brain_secrets.py relay-delete --credential hl")


class NoCopyShareOnThePage(unittest.TestCase):
    def test_a_personal_entry_offers_no_share_with_a_member(self):
        screens = (Path(__file__).resolve().parents[1] / "scripts" / "admin_page" / "static" / "screens.js").read_text("utf-8")
        self.assertNotIn('"Share with a member"', screens)


class MainLast(unittest.TestCase):
    def test_every_class_is_defined_before_unittest_main(self):
        # Review round 1: NoCopyShareOnThePage stood after unittest.main(), so a direct run never ran it.
        body = ast.parse(Path(__file__).read_text("utf-8")).body
        self.assertIsInstance(body[-1], ast.If)
        self.assertEqual(ast.unparse(body[-1].test), "__name__ == '__main__'")


if __name__ == "__main__":
    unittest.main()
