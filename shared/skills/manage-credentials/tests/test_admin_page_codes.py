"""Registered codes and typed events of the credential admin page (design credential-admin-page.md 1.1
and 1.9, "No value and no foreign text" and "Events"; packet 1G).

Every code emitted is an exact member of codes.REGISTRY, else "unregistered" with nothing of the
original kept; a relay's hostile refused text becomes "unregistered"; each event parameter is checked
by its own pattern; the invitation the page shows carries exactly what _invite prints; the code schema
is generated from the registry."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import contextlib
import io
import json
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import brain_secrets  # noqa: E402
from admin_page import codes  # noqa: E402
from secret_store import accept_rules  # noqa: E402
from team_relay import commands as relay_commands  # noqa: E402
from team_relay.client import RelayRefused, RelayUnreachable  # noqa: E402

HOSTILE = "SENTINEL-HOSTILE-7c1e <script>alert(1)</script>"
FINGERPRINT = " ".join(["ab12"] * 16)
ADDRESS = "https://github.com/example-team/brain-team-secrets.git"


class Emit(unittest.TestCase):
    def test_exact_members_pass_and_everything_else_is_unregistered(self):
        for code in sorted(codes.REGISTRY):
            self.assertEqual(codes.emit(code), code)
        for value in (HOSTILE, "Started", "started ", "", None, 3, b"started", ["started"], "unknown-thing"):
            self.assertEqual(codes.emit(value), "unregistered", repr(value))

    def test_a_relay_refusal_with_a_hostile_code_is_unregistered_and_the_text_is_dropped(self):
        error = RelayRefused(HOSTILE, HOSTILE)
        self.assertEqual(codes.of_exception(error), "unregistered")
        self.assertEqual(codes.of_exception(RelayRefused("commit-shape", HOSTILE)), "commit-shape")

    def test_class_names_are_registered_only_when_listed(self):
        self.assertEqual(codes.of_exception(RelayUnreachable(HOSTILE)), "RelayUnreachable")
        self.assertEqual(codes.of_exception(ValueError(HOSTILE)), "ValueError")
        self.assertEqual(codes.of_exception(SystemExit(HOSTILE)), "SystemExit")
        foreign = type("HostileError", (Exception,), {})(HOSTILE)
        self.assertEqual(codes.of_exception(foreign), "unregistered")

    def test_refused_carries_only_a_registered_code(self):
        self.assertEqual(str(codes.Refused("job-running")), "job-running")
        self.assertEqual(codes.Refused(HOSTILE).code, "unregistered")
        self.assertNotIn(HOSTILE, str(codes.Refused(HOSTILE)))

    def test_commit_refusals_are_the_stores_own_list(self):
        self.assertEqual(codes.COMMIT_REFUSALS, frozenset(accept_rules.REFUSAL_CODES))

    def test_the_code_schema_names_every_registered_code(self):
        schema = json.loads((SCRIPTS / "admin_page" / "schemas" / "code.json").read_text("utf-8"))
        named = set()

        def walk(node):
            if isinstance(node, dict):
                for key in ("enum",):
                    if isinstance(node.get(key), list):
                        named.update(v for v in node[key] if isinstance(v, str))
                if isinstance(node.get("const"), str):
                    named.add(node["const"])
                for value in node.values():
                    walk(value)
            elif isinstance(node, list):
                for value in node:
                    walk(value)
        walk(schema.get("$defs", {}))
        self.assertTrue(codes.REGISTRY <= named, sorted(codes.REGISTRY - named))


class Events(unittest.TestCase):
    def test_each_kind_with_good_parameters(self):
        good = {
            "invitation": {"login": "alice", "fingerprint": FINGERPRINT, "address": ADDRESS},
            "signin-disclosure": {"credential": "google-mail"},
            "rotate-after-removal": {"login": "bob", "secrets": ["Stripe", "HighLevel#oauth_token_json"]},
        }
        for kind, params in good.items():
            checked = codes.check_event(kind, params)
            self.assertEqual(checked["kind"], kind)
        self.assertEqual(codes.check_event("rotate-after-removal", {"login": "bob", "secrets": [], "computer": "pc"}),
                         {"kind": "rotate-after-removal", "params": {"login": "bob", "secrets": [], "computer": "pc"}})

    def test_a_parameter_failing_its_pattern_gives_unregistered(self):
        bad = [
            ("invitation", {"login": "alice", "fingerprint": HOSTILE, "address": ADDRESS}),
            ("invitation", {"login": "alice", "fingerprint": FINGERPRINT, "address": "https://evil.example/x"}),
            ("invitation", {"login": "-alice", "fingerprint": FINGERPRINT, "address": ADDRESS}),
            ("invitation", {"login": "alice", "fingerprint": FINGERPRINT}),  # missing
            ("invitation", {"login": "alice", "fingerprint": FINGERPRINT, "address": ADDRESS, "extra": "x"}),
            ("signin-disclosure", {"credential": HOSTILE}),
            ("rotate-after-removal", {"login": "bob", "secrets": [HOSTILE]}),
            ("rotate-after-removal", {"login": "bob", "secrets": "Stripe"}),
            ("rotate-after-removal", {"login": "bob", "secrets": ["x"] * 201}),
            (HOSTILE, {}),
            ("invitation", None),
        ]
        for kind, params in bad:
            self.assertEqual(codes.check_event(kind, params), {"kind": "unregistered"}, (kind, params))

    def test_every_address_team_github_takes_reaches_the_page(self):
        """The invitation's address pattern accepts what team_github.repository_of accepts: a team
        whose remote URL ends in "/" or ".git/" still shows the join command on the page."""
        import team_github
        for address in ("https://github.com/example-team/brain-team-secrets",
                        "https://github.com/example-team/brain-team-secrets/",
                        "https://github.com/example-team/brain-team-secrets.git",
                        "https://github.com/example-team/brain-team-secrets.git/",
                        "https://github.com/a/b.c_d-e/"):
            with self.subTest(address=address):
                team_github.repository_of(address)  # the invite itself takes it
                params = {"login": "alice", "fingerprint": FINGERPRINT, "address": address}
                self.assertEqual(codes.check_event("invitation", params), {"kind": "invitation", "params": params})
        for address in ("https://github.com/example-team/brain-team-secrets//",
                        "https://github.com/example-team/brain-team-secrets/x"):
            self.assertEqual(codes.check_event("invitation", {"login": "alice", "fingerprint": FINGERPRINT,
                                                              "address": address}), {"kind": "unregistered"})

    def test_every_store_name_reaches_the_rotation_list(self):
        """Store names may start with "-" (secret_store/policy.py NAME); removing a person who could read
        such an entry still shows the provider secrets to change on the page."""
        from secret_store import policy
        params = {"login": "-bob", "secrets": ["-legacy", "Stripe", "-legacy#-field", "_x", "Ops API",
                                               "ghl#refresh_token#g1"], "computer": "-pc"}
        for name in ("-bob", "-legacy", "-pc", "_x", "-" * 128):
            self.assertTrue(policy.NAME.fullmatch(name))
        self.assertEqual(codes.check_event("rotate-after-removal", params),
                         {"kind": "rotate-after-removal", "params": params})
        for bad in ("-" * 129, "x#", "#x", "   ", "a#b#c#d", "bad\x07x", HOSTILE):
            self.assertEqual(codes.check_event("rotate-after-removal", {"login": "bob", "secrets": [bad]}),
                             {"kind": "unregistered"}, bad)

    def test_the_code_schema_patterns_are_the_events_own(self):
        schema = json.loads((SCRIPTS / "admin_page" / "schemas" / "code.json").read_text("utf-8"))
        for kind, specs in codes.EVENTS.items():
            properties = schema["$defs"]["event_" + kind]["properties"]["params"]["properties"]
            for name, spec in specs.items():
                node = properties[name]
                node = node["items"] if spec["list"] else node["anyOf"][0] if spec["optional"] else node
                self.assertEqual(node["pattern"], "^(" + spec["pattern"] + ")$", (kind, name))

    def test_the_invitation_carries_exactly_what_invite_prints(self):
        """The page renders its invitation from the event's parameters; the terminal prints the same
        parameters through print_event. Both are fed by one call in _invite (brain_secrets.py)."""
        params = {"login": "alice", "fingerprint": FINGERPRINT, "address": ADDRESS, "join": "0" * 16,
                  "command": f"brain-vault join --login alice --team {ADDRESS} --team-fingerprint "
                             f"{FINGERPRINT.replace(' ', '')} --join {'0' * 16}", "expect": "2.5.0:" + "a" * 64}
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            brain_secrets.print_event("invitation", params)
        text = printed.getvalue()
        for value in (params["login"], params["command"].removeprefix("brain-vault "), params["expect"]):
            self.assertIn(value, text)
        self.assertEqual(codes.check_event("invitation", params)["params"], params)

    def test_the_disclosure_is_the_relay_commands_own_text(self):
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            brain_secrets.print_event("signin-disclosure", {"credential": "google-mail"})
        self.assertEqual(printed.getvalue().strip(), relay_commands.DISCLOSURE)

    def test_rotations_are_printed_as_named(self):
        printed = io.StringIO()
        with contextlib.redirect_stdout(printed):
            brain_secrets.print_event("rotate-after-removal", {"login": "bob", "secrets": ["Stripe", "Mailer"]})
        self.assertIn("Stripe, Mailer", printed.getvalue())

    def test_an_unknown_event_is_refused_by_the_printer(self):
        with self.assertRaises(ValueError):
            brain_secrets.print_event(HOSTILE, {})


if __name__ == "__main__":
    unittest.main()
