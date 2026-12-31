"""The form dialog of the credential admin page: Invite a person and Admit a person show the login as
GitHub user and, under templates, offer the live templates by name plus New template...; the command line
in the dialog is filled in as the values are typed, quoted as the server quotes its own line, so it is the
line Run runs. The dialog's pure part (FORM_LINE in static/page.js) runs under Node; without Node those
tests are skipped and say so."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import admin_page_fixtures as fx  # noqa: E402
from admin_page import forms, jobs, launch, server  # noqa: E402
from install import launcher  # noqa: E402
from secret_store import team as team_ops  # noqa: E402
from secret_store.errors import SecretStoreError  # noqa: E402
from secret_store.policy import SCHEMA_2  # noqa: E402

PAGE_JS = SCRIPTS / "admin_page" / "static" / "page.js"
ADMIN = {"administrator": True, "member": True, "groups": []}
NODE = shutil.which("node")
# Fictional templates as the inventory lists them: live ones, a retired one and a malformed one.
TEMPLATES = [
    {"id": "t-sales", "name": "Sales", "people": [], "retired": False},
    {"id": "t-admin", "name": "admin tools", "people": [], "retired": False},
    {"id": "t-old", "name": "Old", "people": [], "retired": True},
    {"id": "t-odd", "name": "Odd", "people": []},
]


def form_line_block() -> str:
    text = PAGE_JS.read_text("utf-8")
    block = text.split("// FORM_LINE: start")[1].split("// FORM_LINE: end")[0]
    return block[block.index("const FORM_LINE"):]  # the marker's comment line is left out


def run_node(calls: list) -> list:
    """Each call [name, *args] on FORM_LINE; the results in order."""
    script = (form_line_block() + "\nconst calls = " + json.dumps(calls) + ";\n"
              "process.stdout.write(JSON.stringify(calls.map(([name, ...args]) => FORM_LINE[name](...args))));\n")
    done = subprocess.run([NODE, "-"], input=script, capture_output=True, text=True, encoding="utf-8", timeout=60)
    if done.returncode != 0:
        raise AssertionError(done.stderr)
    return json.loads(done.stdout)


def described(form_id: str, root: Path) -> dict:
    """The form as App sends it: describe(), its placeholder line and the quoting of that line."""
    form = forms.get(form_id)
    return {**form.describe(), "command_line": server._template(form, root), "plain": launch.plain_pattern(root),
            "quoting": launch.quoting(root)}


class Roots(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.checkout = Path(self.temp.name) / "brain folder"
        self.installed = Path(self.temp.name) / "install's root"
        self.checkout.mkdir()
        self.installed.mkdir()
        (self.installed / "current.json").write_text("{}", "utf-8")

    def tearDown(self):
        self.temp.cleanup()


@unittest.skipUnless(NODE, "Node is not installed: the form dialog's line is not tested here")
class LiveLine(Roots):
    def test_the_line_shown_is_the_line_run_runs(self):
        cases = [("invite", {"login": "ann-example", "group": ["t-sales", "t-admin"]}),
                 ("team-admit", {"login": "ann-example", "group": ["t-sales"]}),
                 ("relay-log", {}), ("relay-log", {"person": "ann-example", "since": "2026-12-01"}),
                 ("relay-account-remove", {"credential": "Alpha", "person": "ann-example", "remove": True})]
        for root in (self.checkout, self.installed):
            calls, expected = [], []
            for form_id, values in cases:
                form = described(form_id, root)
                calls.append(["fill", form["command_line"], form["fields"], values, form["plain"], form["quoting"]])
                expected.append(launch.command_line(forms.get(form_id).argv(values, ADMIN), root))
            self.assertEqual(run_node(calls), expected, root.name)

    def test_an_empty_required_field_keeps_its_placeholder_and_a_new_template_shows_as_such(self):
        form = described("invite", self.checkout)
        empty, fresh = run_node([["fill", form["command_line"], form["fields"], {}, form["plain"], form["quoting"]],
                                 ["fill", form["command_line"], form["fields"],
                                  {"login": "ann-example", "group": ["t-sales", "NEW_TEMPLATE"]}, form["plain"],
                                  form["quoting"]]])
        self.assertEqual(empty, form["command_line"])
        self.assertTrue(empty.endswith(" invite --login LOGIN --group GROUP"))
        self.assertTrue(fresh.endswith(" invite --login ann-example --group t-sales --group NEW_TEMPLATE"))

    def test_tokens_are_quoted_as_each_line_quotes_them(self):
        # Each line as the server writes it (launch.command_line): PowerShell on Windows, sh elsewhere (a ' inside
        # doubled there, written '\'' here), for the checkout and the installed copy alike.
        tokens = ["plain", "a b", "it's", "C:\\x", "a@b", "k=v", "", "t-1.2/x:y", "50%+1,2"]
        for root in (self.checkout, self.installed):
            got = run_node([["quote", t, launch.plain_pattern(root), launch.quoting(root)] for t in tokens])
            prefix = launch.command_line(["x"], root) + " "
            self.assertEqual(got, [launch.command_line(["x", t], root)[len(prefix):] for t in tokens], root.name)


@unittest.skipUnless(NODE, "Node is not installed: the templates offered are not tested here")
class TemplatesOffered(unittest.TestCase):
    def test_only_live_templates_by_name_retired_and_unknown_never(self):
        (choices,) = run_node([["templateChoices", TEMPLATES]])
        self.assertEqual(choices, [{"value": "t-admin", "label": "admin tools"}, {"value": "t-sales", "label": "Sales"}])
        offered = {c["value"] for c in choices}
        self.assertNotIn("t-old", offered)       # retired
        self.assertNotIn("t-odd", offered)       # no retired state: not known to be live
        self.assertNotIn("t-unknown", offered)   # not in the inventory
        self.assertEqual(run_node([["templateChoices", None], ["templateChoices", []]]), [[], []])

    def test_the_created_template_is_the_one_new_live_one_of_that_name(self):
        before = ["t-sales", "t-admin"]
        new = {"id": "t-new", "name": "Sales", "people": [], "retired": False}
        twin = {"id": "t-twin", "name": "Sales", "people": [], "retired": False}
        got = run_node([["createdId", before, TEMPLATES + [new], "Sales"],
                        ["createdId", before, TEMPLATES + [new, twin], "Sales"],
                        ["createdId", before, TEMPLATES + [{**new, "retired": True}], "Sales"],
                        ["createdId", before, TEMPLATES, "Sales"]])
        self.assertEqual(got, ["t-new", None, None, None])


class TheCommandRefuses(unittest.TestCase):
    """The page offers only live templates; the command stays the last word on any id sent."""

    def test_a_retired_or_unknown_template_is_refused(self):
        doc = {"schema": SCHEMA_2, "groups": {}, "templates": {
            "t-sales": {"name": "Sales", "people": [], "retired": False},
            "t-old": {"name": "Old", "people": [], "retired": True}}}
        team_ops._check_groups(doc, ["t-sales"])
        for bad in (["t-old"], ["t-unknown"], ["t-sales", "t-old"]):
            with self.assertRaises(SecretStoreError):
                team_ops._check_groups(doc, bad)


class TheDialog(Roots):
    def test_every_form_carries_the_quoting_of_its_line(self):
        checkout = (forms._PLAIN.pattern, "powershell") if sys.platform == "win32" else (forms._POSIX_PLAIN.pattern, "sh")
        installed = (launch.INSTALLED_PLAIN, "powershell") if os.name == "nt" else (launcher._SH_PLAIN.pattern, "sh")
        for root, quoting in ((self.checkout, checkout), (self.installed, installed)):
            app = server.App(fx.StubSources(), jobs.Runner(main=lambda argv, **hooks: 0, host=fx.FakeHost()), root, None)
            self.assertEqual({(f["plain"], f["quoting"]) for f in app.forms.values()}, {quoting}, root.name)
            self.assertEqual(app.forms["invite"], described("invite", root))

    def test_github_user_and_the_template_field(self):
        script = PAGE_JS.read_text("utf-8")
        self.assertIn('if (field.name === "login") return "GitHub user"', script)
        self.assertIn('const TEMPLATE_FORMS = ["invite", "invitation-new", "team-admit"];', script)
        self.assertIn('field.name === "group" && TEMPLATE_FORMS.includes(id) && schema2()', script)
        self.assertIn("New template\u2026", script)
        self.assertIn('act("template-create", {name})', script)
        self.assertNotIn("\u2014", script)
        for form_id in ("invite", "team-admit"):
            self.assertEqual([(f.name, f.flag, f.many) for f in forms.get(form_id).fields],
                             [("login", "--login", False), ("group", "--group", True)])
        self.assertLessEqual(len(script.splitlines()), 800)


if __name__ == "__main__":
    unittest.main()
