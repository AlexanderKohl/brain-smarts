"""The forms of the credential admin page (design credential-admin-page.md 1.1, 1.3, 1.6 and 1.9,
"Thinness" and "Not offered"; packet 1G).

For every form the argv built is today's command line, accepted by today's own parser; each field
takes only what the command's own rule takes and nothing else; no form has a field for a value; the
four relay mutations of 1.3 have no form, only their command lines or a conditional page action; relay-move
has no form either: since Stage 3 it is an alias of handover start, which the page runs as the action
handover-start; who may run a form follows today's enforcement."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import contextlib
import io
import json
import re
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import brain_secrets  # noqa: E402
from admin_page import forms  # noqa: E402
from admin_page.codes import Refused  # noqa: E402
from team_relay import commands as relay_commands  # noqa: E402

ADMIN = {"administrator": True, "member": True, "groups": []}
MEMBER = {"administrator": False, "member": True, "groups": ["ops"]}
OUTSIDER = {"administrator": False, "member": False, "groups": []}
SAMPLE = {"name": "Alpha", "id": "0123456789abcdef", "target": "alice/laptop", "account": "a.person@example.com",
          "date": "2026-12-01", "share-path": "requests/0123456789abcdef.share.json", "text": "revoked at the provider",
          "flag": True, "record": '{"provider": "highlevel", "groups": ["ops"]}'}
# Words that would name a value field: no form may have one.
VALUE_WORDS = re.compile(r"(value|password|passphrase|token|key|secret_value|words)$", re.I)


def sample_fields(form):
    fields = {}
    for f in form.fields:
        if f.name == "group":
            fields[f.name] = ["ops"] if f.many else "ops"
        elif f.many:
            fields[f.name] = [SAMPLE[f.rule], "Beta"] if f.rule == "name" else [SAMPLE[f.rule]]
        else:
            fields[f.name] = SAMPLE[f.rule]
    return fields


def spool(text):
    json.loads(text)
    return "C:/spool/record.json"


def parse(argv):
    """argv through today's own parser: brain_secrets' or, for relay-*, the relay commands'."""
    err = io.StringIO()
    with contextlib.redirect_stderr(err):
        try:
            if argv[0].startswith("relay-"):
                return relay_commands.parser().parse_args(argv)
            return brain_secrets._parser().parse_args(argv)
        except SystemExit as stop:
            raise AssertionError(f"{argv}: refused by the parser ({stop.code}): {err.getvalue()}") from None


class EveryForm(unittest.TestCase):
    def test_every_form_builds_a_command_line_todays_parser_accepts(self):
        for form_id, form in sorted(forms.REGISTRY.items()):
            with self.subTest(form=form_id):
                argv = form.argv(sample_fields(form), ADMIN, spool=spool)
                self.assertEqual(argv[0], form.command)
                parsed = parse(argv)
                self.assertEqual(parsed.command, form.command)

    def test_the_documented_command_lines(self):
        cases = [
            ("put", {"entry": "Alpha", "secret": ["api_key", "account"]},
             ["put", "--entry", "Alpha", "--secret", "api_key", "--secret", "account"]),
            ("put-group-new", {"entry": "Alpha", "secret": ["api_key"], "group": "ops"},
             ["put", "--entry", "Alpha", "--secret", "api_key", "--group", "ops"]),
            ("delete-group-field", {"entry": "Alpha", "field": "oauth", "group": "ops"},
             ["delete", "--entry", "Alpha", "--field", "oauth", "--group", "ops"]),
            ("enrol-approve-team", {"request": "0123456789abcdef"},
             ["enrol-approve", "--team", "--request", "0123456789abcdef"]),
            ("invite", {"login": "carol", "group": ["ops", "sales"]},
             ["invite", "--login", "carol", "--group", "ops", "--group", "sales"]),
            ("team-admit", {"login": "carol", "group": ["ops"]}, ["team-admit", "--login", "carol", "--group", "ops"]),
            ("team-remove-computer", {"login": "carol", "computer": "pc"},
             ["team-remove", "--login", "carol", "--computer", "pc"]),
            ("relay-admit-waiting", {"waiting": "carol/pc"}, ["relay-admit", "--waiting", "carol/pc"]),
            ("relay-signin", {"credential": "google-mail"}, ["relay-signin", "--credential", "google-mail"]),
            ("relay-record", {"credential": "hl", "record": '{"provider": "highlevel"}'},
             ["relay-record", "--credential", "hl", "--file", "C:/spool/record.json"]),
            ("replace-signin", {"entry": "Alpha", "even_if_working": True}, ["replace-signin", "Alpha", "--even-if-working"]),
            ("unfinished-team-discard", {"discard": "0123456789abcdef"},
             ["unfinished", "--team", "--discard", "0123456789abcdef"]),
            ("relay-account-remove", {"credential": "gw", "person": "carol", "remove": True},
             ["relay-account", "--credential", "gw", "--person", "carol", "--remove"]),
        ]
        for form_id, fields, expected in cases:
            with self.subTest(form=form_id):
                self.assertEqual(forms.get(form_id).argv(fields, ADMIN, spool=spool), expected)
                parse(expected)

    def test_no_form_has_a_field_for_a_value(self):
        for form_id, form in forms.REGISTRY.items():
            for f in form.fields:
                self.assertNotIn(f.rule, ("value", "secret-value"), form_id)
                if f.name == "secret":  # a field NAME typed into the window later, never its value
                    self.assertEqual(f.rule, "name", form_id)
                else:
                    self.assertIsNone(VALUE_WORDS.search(f.name), (form_id, f.name))

    def test_the_hooks_a_form_declares_are_the_commands_own(self):
        for form_id, form in forms.REGISTRY.items():
            self.assertTrue(set(form.hooks) <= {"allow", "ask", "confirm", "display", "event"}, form_id)
        self.assertEqual(forms.get("put").hooks, ("ask",))
        self.assertEqual(forms.get("invite").hooks, ("display", "allow", "event"))  # card CARD-20261212-090217 C9
        self.assertEqual(forms.get("relay-signin").hooks, ("confirm", "event"))
        self.assertEqual(forms.get("team-remove").hooks, ("event",))


class FieldRules(unittest.TestCase):
    def refused(self, form_id, fields, identity=ADMIN, code="bad-field"):
        with self.assertRaises(Refused) as caught:
            forms.get(form_id).argv(fields, identity, spool=spool)
        self.assertEqual(caught.exception.code, code)

    def test_anything_but_the_commands_rule_is_refused(self):
        self.refused("get-check", {"entry": "--group"})                  # an option, not a value
        self.refused("get-check", {"entry": "-x"})
        self.refused("get-check", {"entry": "a b"})
        self.refused("get-check", {"entry": " Alpha"})
        self.refused("get-check", {"entry": "A" * 129})
        self.refused("get-check", {"entry": "Alpha", "group": "ops"})     # a key the form does not have
        self.refused("get-check", {})                                     # a required field missing
        self.refused("get-check", {"entry": ["Alpha"]})
        self.refused("get-check", {"entry": 5})
        self.refused("enrol-approve", {"request": "0123456789ABCDEF"})
        self.refused("relay-admit-waiting", {"waiting": "carol"})
        self.refused("relay-account", {"credential": "gw", "person": "carol", "account": "not-an-address"})
        self.refused("replace-signin", {"entry": "Alpha", "even_if_working": "yes"})
        self.refused("put", {"entry": "Alpha"})                           # neither --secret nor --empty-json
        self.refused("put", {"entry": "Alpha", "secret": ["x"] * 51})
        self.refused("relay-record", {"credential": "hl", "record": "[1]"})
        self.refused("relay-record", {"credential": "hl", "record": "not json"})
        self.refused("relay-record", {"credential": "hl", "record": "{" + " " * (64 * 1024) + "}"})
        self.refused("supersede", {"entry": "A", "to": "a/b", "confirmation": "line\nbreak"})

    def test_a_pasted_record_needs_the_spool(self):
        with self.assertRaises(Refused) as caught:
            forms.get("relay-record").argv({"credential": "hl", "record": "{}"}, ADMIN)
        self.assertEqual(caught.exception.code, "no-spool")

    def test_an_unknown_form(self):
        for form_id in ("relay-move", "relay-delete", "nothing", None, 3):
            with self.assertRaises(Refused) as caught:
                forms.get(form_id)
            self.assertEqual(caught.exception.code, "unknown-form")


class NotOffered(unittest.TestCase):
    # Stage 2 (credential-admin-stage-2.md, R5): relay-serve, relay-delete and relay-revoke-grant come to
    # the page as conditional actions (forms.ACTIONS, POST /api/act); relay-revoke stays on the command
    # line. Stage 3 (credential-admin-stage-3.md, K, 3D and 3E): relay-move is an alias of handover start,
    # on the page as the action handover-start. None of the five is a command form.
    ON_THE_PAGE = ("relay-delete", "relay-revoke-grant", "relay-serve")
    COMMAND_LINE = ("relay-move", "relay-revoke")

    def test_relay_move_and_relay_revoke_are_no_command_form(self):
        commands = {form.command for form in forms.REGISTRY.values()}
        for command in self.ON_THE_PAGE + self.COMMAND_LINE:
            self.assertNotIn(command, commands)
        self.assertIn("relay-revoke", forms.NOT_OFFERED)
        self.assertTrue(forms.NOT_OFFERED["relay-revoke"]["template"].startswith("relay-revoke "))
        self.assertIn("relay-revoke", relay_commands.COMMAND_LINE_ONLY)
        self.assertEqual(relay_commands.NOT_OFFERED, {})  # relay-move runs on the command line now

    def test_relay_move_is_on_the_page_as_handover_start(self):
        action = forms.action("handover-start")
        self.assertEqual(action.who, "administrator")
        self.assertEqual({f.name for f in action.fields}, {"credential", "entry", "field", "home", "group"})
        self.assertIn("handover-start", forms.STAGE3_ACTIONS)

    def test_the_three_conditional_mutations_are_page_actions(self):
        for command in self.ON_THE_PAGE:
            with self.subTest(command=command):
                action = forms.action(command)
                names = {f.name for f in action.fields}
                self.assertLessEqual({"credential", "cid", "incarnation", "revision"}, names)
                self.assertNotIn(command, forms.NOT_OFFERED)
        self.assertIn("grants", {f.name for f in forms.action("relay-delete").fields})
        self.assertIn("person", {f.name for f in forms.action("relay-revoke-grant").fields})
        self.assertEqual(forms.action("relay-revoke-grant").who, "administrator")
        for command in self.COMMAND_LINE:
            with self.assertRaises(Refused) as caught:
                forms.action(command)
            self.assertEqual(caught.exception.code, "unknown-action")

    def test_relay_move_on_the_command_line_is_handover_start(self):
        import brain_secrets_relay
        quiet = contextlib.ExitStack()
        quiet.enter_context(contextlib.redirect_stderr(io.StringIO()))
        quiet.enter_context(contextlib.redirect_stdout(io.StringIO()))
        with quiet, mock.patch.object(brain_secrets_relay, "handover_start", return_value=0) as start:
            code = relay_commands.main(["relay-move", "--credential", "hl", "--entry", "HighLevel"])
        self.assertEqual(code, 0)
        self.assertEqual(start.call_args.args[:4], ("hl", "HighLevel", "oauth_token_json", None))

    def test_the_exact_command_line_to_copy(self):
        line = forms.command_line(["relay-delete", "--credential", "hl"], r"D:\work\brain")
        self.assertEqual(line, r"cd D:\work\brain; python shared\skills\manage-credentials\scripts\brain_secrets.py "
                               "relay-delete --credential hl")
        quoted = forms.command_line(["supersede", "--confirmation", "it's revoked"], r"C:\My Brain")
        self.assertTrue(quoted.startswith("cd 'C:\\My Brain'; python "))
        self.assertTrue(quoted.endswith(" --confirmation 'it''s revoked'"))


class Who(unittest.TestCase):
    def test_who_follows_todays_enforcement(self):
        self.assertEqual(forms.get("list").argv({}, OUTSIDER), ["list"])
        for form_id in ("invite", "team-admit", "put-group-new", "delete-group", "relay-status", "relay-log",
                        "handover-accept", "supersede", "enrol-approve-team", "delete-field", "replace-signin"):
            with self.subTest(form=form_id):
                self.assertEqual(forms.get(form_id).who, "administrator")
                with self.assertRaises(Refused) as caught:
                    forms.get(form_id).argv(sample_fields(forms.get(form_id)), MEMBER, spool=spool)
                self.assertEqual(caught.exception.code, "not-allowed")
        update = forms.get("put-group-update")
        self.assertEqual(update.argv({"entry": "A", "secret": ["k"], "group": "ops"}, MEMBER),
                         ["put", "--entry", "A", "--secret", "k", "--group", "ops"])
        with self.assertRaises(Refused):
            update.argv({"entry": "A", "secret": ["k"], "group": "sales"}, MEMBER)
        with self.assertRaises(Refused):
            forms.get("relay-signin").argv({"credential": "gw"}, OUTSIDER)
        self.assertEqual(forms.get("relay-signin").argv({"credential": "gw"}, MEMBER),
                         ["relay-signin", "--credential", "gw"])
        with self.assertRaises(Refused):
            forms.get("list").argv({}, None)

    def test_describe_holds_no_value(self):
        for form in forms.REGISTRY.values():
            described = json.dumps(form.describe())
            self.assertEqual(json.loads(described)["id"], form.id)


if __name__ == "__main__":
    unittest.main()
