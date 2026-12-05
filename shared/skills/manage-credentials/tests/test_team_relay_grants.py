"""Per-person grants on the brain's side (design team-credential-relay.md, 16): a member's own requests
name no person and are signed with the relay key; relay-signin asks before the first sign-in, opens the
one-time address and never prints it unless no browser opens; sign-out and the administrator's
revoke-grant say each revocation outcome; relay-account names a person's one account in relay.json and
relay-record keeps those accounts. The relay is a stand-in; every name and value is fictional."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import base64
import contextlib
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey  # noqa: E402

from secret_store import SecretStoreError, canonical  # noqa: E402
from team_relay import client, commands  # noqa: E402

START = "https://relay.example.com/v1/connect/start?t=fictional-start-55501"


class MemberRequests(unittest.TestCase):
    def test_a_member_request_names_the_credential_only_and_is_signed_with_the_relay_key(self):
        sent = []
        key = Ed25519PrivateKey.generate()

        def opener(request, timeout):
            sent.append(request)
            return 200, json.dumps({"start": START, "expires_in": 300}).encode()
        relay = client.RelayClient("https://relay.example.com", "bob", "desktop", relay_key=key, opener=opener)
        self.assertEqual(relay.signin("google-workspace")["start"], START)
        relay.signin_status("google-workspace")
        relay.signout("google-workspace")
        self.assertEqual([r.full_url.rsplit("/v1", 1)[1] for r in sent], ["/signin", "/signin/status", "/signout"])
        for request in sent:
            key.public_key().verify(base64.b64decode(request.get_header("Relay-signature")), request.data)
            self.assertEqual(set(canonical.loads(request.data)), {"credential", "computer", "time", "nonce"})

    def test_no_relay_key_no_request(self):
        relay = client.RelayClient("https://relay.example.com", "bob", "desktop")
        with self.assertRaises(SecretStoreError):
            relay.signin("google-workspace")


class FakeMember:
    url = "https://relay.example.com"  # the relay's own address (view.url): a sign-in address must lie under it

    def __init__(self, statuses, revoked="done"):
        self.statuses, self.revoked, self.signins = list(statuses), revoked, 0

    def signin_status(self, credential):
        return self.statuses.pop(0) if len(self.statuses) > 1 else self.statuses[0]

    def signin(self, credential):
        self.signins += 1
        return {"start": START, "expires_in": 300}

    def signout(self, credential):
        return {"revoked": self.revoked}


def run(function, *args, **kwargs):
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        code = function(*args, **kwargs)
    return code, out.getvalue()


class SignIn(unittest.TestCase):
    def test_nothing_happens_without_yes_to_the_notice(self):
        member = FakeMember([{"state": "not-connected", "account": "bob@example.com"}])
        with mock.patch.object(commands, "_member_client", return_value=member):
            code, said = run(commands.relay_signin, "google-workspace", False, opener=lambda _u: True,
                             confirm=lambda _q: "no", sleep=lambda _s: None)
        self.assertEqual((code, member.signins), (1, 0))
        self.assertIn("could read the mail", said)

    def test_the_address_opens_in_the_browser_and_is_not_printed(self):
        member = FakeMember([{"state": "not-connected", "account": "bob@example.com"},
                             {"state": "serving", "account": "bob@example.com", "revision": 1}])
        opened = []
        with mock.patch.object(commands, "_member_client", return_value=member):
            code, said = run(commands.relay_signin, "google-workspace", False, opener=lambda u: opened.append(u) or True,
                             confirm=lambda _q: "yes", sleep=lambda _s: None)
        self.assertEqual((code, opened), (0, [START]))
        self.assertNotIn("fictional-start-55501", said)
        self.assertIn("Connected", said)

    def test_with_no_browser_the_address_is_printed_once(self):
        member = FakeMember([{"state": "serving", "account": "bob@example.com", "revision": 3},
                             {"state": "serving", "account": "bob@example.com", "revision": 4}])
        with mock.patch.object(commands, "_member_client", return_value=member):
            code, said = run(commands.relay_signin, "google-workspace", True, opener=lambda _u: False,
                             sleep=lambda _s: None)
        self.assertEqual(code, 0)
        self.assertEqual(said.count("fictional-start-55501"), 1)

    def test_an_old_grant_is_not_taken_for_a_new_sign_in(self):
        member = FakeMember([{"state": "serving", "account": "bob@example.com", "revision": 3}])
        with mock.patch.object(commands, "_member_client", return_value=member):
            code, said = run(commands.relay_signin, "google-workspace", True, opener=lambda _u: True,
                             sleep=lambda _s: None)
        self.assertEqual(code, 1)
        self.assertIn("No finished sign-in", said)


class Revocation(unittest.TestCase):
    def test_each_outcome_is_said(self):
        for outcome, code, words in (("done", 0, "revoked at the provider"), ("not-sent", 1, "could not be reached"),
                                     ("refused", 1, "switched off at the relay"), ("uncertain", 1, "Remove the app")):
            with mock.patch.object(commands, "_member_client", return_value=FakeMember([{}], revoked=outcome)):
                self.assertEqual(run(commands.relay_signout, "google-workspace")[0], code)
                self.assertIn(words, run(commands.relay_signout, "google-workspace")[1])

    def test_revoke_grant_asks_for_the_login_typed_again(self):
        # Stage 2 (R7): once the login is typed again, relay-status is read for the grant's condition,
        # then revoke-grant is sent with it; nothing reaches the relay before the login is typed.
        status = {"credentials": [], "grants": [
            {"credential": "google-workspace", "person": "bob", "cid": "c-1", "incarnation": 4, "revision": 2},
            {"credential": "google-workspace", "person": "carol", "cid": "c-1", "incarnation": 5, "revision": 1}]}
        admin = mock.Mock(admin=mock.Mock(side_effect=lambda op, *_a: status if op == "status" else {"revoked": "done"}))
        with mock.patch.object(commands, "_admin_client", return_value=admin):
            self.assertEqual(run(commands.relay_revoke_grant, "google-workspace", "bob", lambda _q: "alice")[0], 1)
            admin.admin.assert_not_called()
            self.assertEqual(run(commands.relay_revoke_grant, "google-workspace", "bob", lambda _q: "bob")[0], 0)
        self.assertEqual(admin.admin.call_args_list, [
            mock.call("status"),
            mock.call("revoke-grant", {"credential": "google-workspace", "person": "bob", "condition":
                                       {"cid": "c-1", "incarnation": 4, "revision": 2, "person": "bob"}})])

    def test_revoke_grant_without_a_reported_incarnation_sends_no_condition(self):
        admin = mock.Mock(admin=mock.Mock(side_effect=lambda op, *_a: {"grants": [
            {"credential": "google-workspace", "person": "bob", "revision": 1}]} if op == "status"
            else {"revoked": "done"}))
        with mock.patch.object(commands, "_admin_client", return_value=admin):
            self.assertEqual(run(commands.relay_revoke_grant, "google-workspace", "bob", lambda _q: "bob")[0], 0)
        admin.admin.assert_called_with("revoke-grant", {"credential": "google-workspace", "person": "bob"})

    def test_revoke_grant_sends_the_condition_the_page_read(self):
        shown = {"cid": "c-1", "person": "bob", "incarnation": 4, "revision": 2}
        admin = mock.Mock(admin=mock.Mock(return_value={"revoked": "done"}))
        with mock.patch.object(commands, "_admin_client", return_value=admin):
            self.assertEqual(run(commands.relay_revoke_grant, "google-workspace", "bob", lambda _q: "bob",
                                 shown)[0], 0)
        admin.admin.assert_called_once_with("revoke-grant", {"credential": "google-workspace", "person": "bob",
                                                             "condition": shown})


class Accounts(unittest.TestCase):
    def setUp(self):
        self.doc = {"credentials": {"google-workspace": {"provider": "google-workspace", "per_person": True,
                                                         "accounts": {"bob": "bob@example.com"}},
                                    "google-ads": {"provider": "google-ads"}}}

        def change(_check, apply, _message):
            apply(self.doc)
            return "c0ffee55501"
        self.patches = [mock.patch.object(commands, "_admin_client", return_value=mock.Mock()),
                        mock.patch.object(commands, "_change_document", side_effect=change)]
        for p in self.patches:
            p.start()
            self.addCleanup(p.stop)

    def test_an_account_is_set_and_removed(self):
        run(commands.relay_account, "google-workspace", "carol", "carol@example.com")
        self.assertEqual(self.doc["credentials"]["google-workspace"]["accounts"],
                         {"bob": "bob@example.com", "carol": "carol@example.com"})
        run(commands.relay_account, "google-workspace", "bob", None)
        self.assertEqual(self.doc["credentials"]["google-workspace"]["accounts"], {"carol": "carol@example.com"})

    def test_what_the_relay_would_refuse_is_never_signed(self):
        for person, account in (("bob/x", "bob@example.com"), ("carol", "not-an-address"),
                                ("carol", "BOB@example.com")):  # bob's address, in other case
            with self.assertRaises(SecretStoreError):
                commands.relay_account("google-workspace", person, account)
        self.assertEqual(self.doc["credentials"]["google-workspace"]["accounts"], {"bob": "bob@example.com"})

    def test_only_a_per_person_record_takes_accounts(self):
        with self.assertRaises(SecretStoreError):
            commands.relay_account("google-ads", "bob", "bob@example.com")

    def test_a_new_record_file_keeps_the_accounts(self):
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "record.json"
            path.write_text(json.dumps({"provider": "google-workspace", "per_person": True, "tokens": ["own"]}))
            run(commands.relay_record, "google-workspace", str(path), False)
        self.assertEqual(self.doc["credentials"]["google-workspace"]["accounts"], {"bob": "bob@example.com"})


if __name__ == "__main__":
    unittest.main()
