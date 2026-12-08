"""Stage 3 handover payload and envelope (design credential-admin-stage-3.md, H2 and T): the HighLevel
payload equals what relay_move built before Stage 3 (its body is kept below as the reference); a missing or
disallowed field, a field that is not text and a provider without a handover stop before anything is
fenced, naming the field (paper check 5); the envelope is bound to name, revision and cid, and the one the
relay stores opens with exactly the name, revision and cid its next refresh uses. The store and the relay
are stand-ins (tests/handover_fixtures.py); every value is fictional."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from handover_fixtures import CID, CREDENTIAL, ENTRY, FIELD, OLD, HandoverCase, Side, retire_patch  # noqa: E402

from secret_store import SecretStoreError, oauth_ops  # noqa: E402
from team_relay import commands, envelope, handover, payload, revoke  # noqa: E402

REQUIRED = ("client_id", "client_secret", "refresh_token", "company_id")


def relay_move_fields(store, entry, field):
    """The fields relay_move sealed before Stage 3 (team_relay/commands.py at the Stage 2 release), and
    its own refusal of an empty field: the reference the Stage 3 payload must equal."""
    signin = oauth_ops.find(store, entry, field)
    shared, grant = oauth_ops.read_shared(store, signin), oauth_ops.read_grant(store, signin)
    fields = {"client_id": str(store.get_record(entry).get("client_id", "")),
              "client_secret": str(revoke.find_token(grant, "client_secret") or ""),
              "refresh_token": str(revoke.find_token(grant, "refresh_token") or ""),
              "company_id": str(revoke.find_token(shared, "company_id") or ""),
              "scope": str(revoke.find_token(shared, "scope") or ""),
              "redirect_uri": os.environ.get("GHL_REDIRECT_URI", "").strip() or "http://localhost:8766/oauth/callback"}
    missing = sorted(k for k, v in fields.items() if not v and k != "scope")
    if missing:
        raise SecretStoreError(f"{entry} lacks " + ", ".join(missing))
    return fields


class Payload(HandoverCase):
    def build(self):
        return payload.build(self.store, self.store.signin(), "highlevel")

    def assert_nothing_fenced(self):
        self.assertFalse(self.journal.disabled(self.key))
        self.assertIsNone(self.records.read(self.key))
        self.assertEqual(self.puts(), [])

    def test_the_payload_equals_what_relay_move_built(self):
        self.assertEqual(self.build(), relay_move_fields(self.store, ENTRY, FIELD))
        with mock.patch.dict(os.environ, {"GHL_REDIRECT_URI": " https://example.com/callback "}):
            self.assertEqual(self.build(), relay_move_fields(self.store, ENTRY, FIELD))
            self.assertEqual(self.build()["redirect_uri"], "https://example.com/callback")
        self.store.shared.pop("scope")  # the scope may be empty, in both
        self.assertEqual(self.build(), relay_move_fields(self.store, ENTRY, FIELD))
        self.assertEqual(self.build()["scope"], "")

    def test_the_required_fields_are_those_relay_move_required(self):
        rule = payload.PUT_RULES["highlevel"]
        self.assertEqual(sorted(rule["required"]), sorted(REQUIRED))
        self.assertEqual(set(self.build()), rule["fields"])
        self.assertTrue(rule["rotates"])

    def test_each_missing_field_stops_the_handover_before_fencing_and_names_it(self):
        drops = {"client_id": lambda s: s.static.pop("client_id"),
                 "client_secret": lambda s: s.grant["fields"].pop("client_secret"),
                 "refresh_token": lambda s: s.grant["token"].pop("refresh_token"),
                 "company_id": lambda s: s.shared.pop("company_id")}
        for field, drop in drops.items():
            with self.subTest(field=field):
                self.setUp()
                drop(self.store)
                with self.assertRaisesRegex(SecretStoreError, f"lacks {field}; nothing was fenced"):
                    handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
                with self.assertRaisesRegex(SecretStoreError, f"lacks {field}"):
                    relay_move_fields(self.store, ENTRY, FIELD)  # relay_move refused the same
                self.assert_nothing_fenced()

    def test_a_disallowed_field_stops_the_handover_before_fencing(self):
        """Paper check 5, second half: the payload's keys are checked by the relay's put-field rule."""
        builder = payload.BUILDERS["highlevel"]
        with mock.patch.dict(payload.BUILDERS, {"highlevel": lambda s, si: {**builder(s, si), "user_token": "x"}}):
            with self.assertRaisesRegex(SecretStoreError, "does not take the field user_token for highlevel"):
                handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        self.assert_nothing_fenced()

    def test_a_field_that_is_not_text_and_an_empty_payload_are_refused(self):
        fields = self.build()
        with self.assertRaisesRegex(SecretStoreError, "not text"):
            payload.check_put("highlevel", {**fields, "scope": 3})
        for empty in ({}, None, []):
            with self.assertRaisesRegex(SecretStoreError, "empty"):
                payload.check_put("highlevel", empty)

    def test_a_provider_without_a_handover_is_refused_before_fencing(self):
        for provider, text in ((None, "no handover"), ("zoho", "no handover"), ("xero", payload.PER_PERSON),
                               ("google-ads", payload.KEEPS_TOKEN), ("google-workspace", payload.KEEPS_TOKEN)):
            with self.subTest(provider=provider):
                with self.assertRaises(SecretStoreError) as caught:
                    handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks(provider))
                self.assertIn(text, str(caught.exception))
        self.assert_nothing_fenced()
        self.assertEqual(self.relay.calls, [])

    def test_the_xero_rule_takes_the_client_only_rotates_and_is_never_moved(self):
        """Design credential-xero-relay-per-person.md 3.5: the relay app's client is put; no refresh token is
        ever put for a per-person sign-in; rotates keeps relay-put's operation rule; movable is False."""
        rule = payload.PUT_RULES["xero"]
        self.assertEqual(rule["fields"], frozenset({"client_id", "client_secret"}))
        self.assertEqual(rule["required"], frozenset({"client_id", "client_secret"}))
        self.assertIs(rule["rotates"], True)
        self.assertIs(rule["movable"], False)
        for provider in ("google-ads", "google-workspace", "highlevel"):
            self.assertIsNot(payload.PUT_RULES[provider].get("movable", True), False)  # unchanged
        with self.assertRaises(SecretStoreError) as caught:
            payload.check_provider("xero")
        self.assertEqual(str(caught.exception), payload.PER_PERSON)
        self.assertIn("relay-signin", payload.PER_PERSON)

    def test_relay_move_of_xero_is_refused_per_person_before_the_builders_are_read(self):
        """F6: relay-move --credential xero stops in check_provider, before anything is asked, fenced, put or
        built, so BUILDERS (which names HighLevel alone) is never read and no KeyError is reached."""
        class Unread(dict):
            def __getitem__(self, key):
                raise AssertionError(f"BUILDERS[{key!r}] was read")

            def get(self, key, default=None):
                raise AssertionError(f"BUILDERS.get({key!r}) was read")

        def confirm(_prompt):
            raise AssertionError("the person was asked to confirm a move that is refused")
        with retire_patch(self), mock.patch.object(payload, "BUILDERS", Unread()):
            with self.assertRaises(SecretStoreError) as caught:
                commands.relay_move(CREDENTIAL, ENTRY, FIELD, confirm=confirm, side=Side(self, provider="xero"))
            self.assertEqual(str(caught.exception), payload.PER_PERSON)
            with self.assertRaises(SecretStoreError) as caught:
                handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks("xero"))
            self.assertEqual(str(caught.exception), payload.PER_PERSON)
        self.assert_nothing_fenced()
        self.assertEqual(self.relay.calls, [])

    def test_the_digest_names_the_payload_and_nothing_else(self):
        fields = self.build()
        self.assertRegex(payload.digest(fields), r"^[0-9a-f]{64}$")
        self.assertEqual(payload.digest(fields), payload.digest(dict(sorted(fields.items(), reverse=True))))
        for key in fields:
            with self.subTest(changed=key):
                self.assertNotEqual(payload.digest({**fields, key: fields[key] + "x"}), payload.digest(fields))
        self.assertNotIn(OLD, payload.digest(fields))

    def test_the_client_material_holds_no_token(self):
        fields = self.build()
        self.assertEqual(payload.client_fields(fields), {k: v for k, v in fields.items() if k != "refresh_token"})


class Envelope(HandoverCase):
    def test_bound_to_name_revision_and_cid(self):
        fields = payload.build(self.store, self.store.signin(), "highlevel")
        sealed = envelope.seal(self.relay.key.public_key(), CREDENTIAL, 1, fields, CID)
        self.assertEqual(envelope.open_(self.relay.key, CREDENTIAL, 1, sealed, CID), fields)
        for name, revision, cid in ((CREDENTIAL + "-2", 1, CID), (CREDENTIAL, 2, CID), (CREDENTIAL, 1, "c-other"),
                                    (CREDENTIAL, 1, None)):
            with self.subTest(name=name, revision=revision, cid=cid), self.assertRaises(SecretStoreError):
                envelope.open_(self.relay.key, name, revision, sealed, cid)

    def test_the_stored_envelope_opens_with_what_the_next_refresh_uses(self):
        """The put's envelope is the record's (a retry sends the same bytes) and opens with the name,
        revision and cid the relay keeps on the row, which its next refresh reseals with."""
        self.relay.unreachable_once.add("put")
        handover.run(CREDENTIAL, ENTRY, FIELD, self.hooks())
        record = self.records.read(self.key)
        (put,) = self.puts()
        self.assertEqual(put["envelope"], record["envelope"])
        opened = envelope.open_(self.relay.key, put["credential"], put["revision"], put["envelope"], put["cid"])
        self.assertEqual(opened, payload.build(self.store, self.store.signin(), "highlevel"))
        self.assertEqual(payload.digest(opened), put["digest"])
        self.assertEqual((put["credential"], put["revision"], put["cid"]),
                         (record["target"]["name"], record["target"]["revision"], record["cid"]))
        self.assertEqual(self.relay.rows[CREDENTIAL]["cid"], CID)


if __name__ == "__main__":
    unittest.main()
