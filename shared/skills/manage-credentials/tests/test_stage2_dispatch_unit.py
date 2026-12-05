"""Stage 2 packet 2E, dispatch (design credential-admin-stage-2.md, P, R1 to R7, M3 and M4): the
cross-version credential-id rules of the relay document (R7, as the relay applies them), the cid
bound into the envelopes of relay-put and relay-move, the conditions sent on relay-serve,
relay-delete and relay-revoke-grant, and the brain_secrets.py commands request, template, suspend,
revoke and migrate-templates, with team-groups removed. Stores, the relay and the relay clone are
stand-ins unless a test builds a git clone of its own. Every person, key and value is fictional."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import base64
import contextlib
import io
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey  # noqa: E402

import brain_secrets  # noqa: E402
from secret_store import hpke, migrate_templates  # noqa: E402
from secret_store import request as requests  # noqa: E402
from secret_store import team as team_ops  # noqa: E402
from secret_store.errors import SecretStoreError  # noqa: E402
from secret_store.policy import Policy  # noqa: E402
from team_relay import commands, document, envelope  # noqa: E402
from test_stage2_documents import T_SHARED, Team  # noqa: E402

VALUE = "fictional-dispatch-value-77001-not-a-secret"


def record(cid, **extra):
    base = {"provider": "highlevel", "hosts": ["services.leadconnectorhq.com"], "allow": [], "deny": [],
            "tokens": ["default"], "relayed": True, "cid": cid, "owner": "alice", "co_managers": [], "people": [],
            "templates": [], "suspended": []}
    base.update(extra)
    return base


def run(argv, **hooks):
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = brain_secrets.main(argv, **hooks)
    return code, out.getvalue(), err.getvalue()


class Chain:
    """A schema-2 relay document chain on one schema-2 policy, signed by alice."""

    def __init__(self, **policy_extra):
        self.team = Team()
        self.policy = Policy(self.team.v2(T_SHARED, {}, **policy_extra))
        self.signer = self.team.signers[("alice", "desk")]
        key = base64.b64encode(hpke.public_bytes(X25519PrivateKey.generate().public_key())).decode()
        self.versions = [document.first(self.policy, self.signer, "https://relay.example.com", key, "alice")]

    def add(self, credentials, retired=None):
        def change(doc):
            doc["schema"], doc["applied_requests"] = 2, []
            doc["credentials"] = credentials
        new = document.next_version(self.versions[-1], self.policy, self.signer, change, retired)
        self.versions.append(new)
        return new

    def newest_first(self):
        return list(reversed(self.versions))


class CrossVersionCidTests(unittest.TestCase):
    """R7 on the brain's side, as relay authority._check_schema_2 applies it."""

    def test_a_name_keeps_its_cid(self):
        chain = Chain()
        chain.add({"x": record("c-1")})
        with self.assertRaisesRegex(SecretStoreError, "changed its credential id"):
            chain.add({"x": record("c-2")})

    def test_a_cid_never_moves_to_another_name(self):
        chain = Chain()
        chain.add({"x": record("c-1")})
        with self.assertRaisesRegex(SecretStoreError, "took another record's credential id"):
            chain.add({"y": record("c-1")})
        with self.assertRaisesRegex(SecretStoreError, "changed its credential id"):  # x is judged first
            chain.add({"x": record("c-2"), "y": record("c-1")})

    def test_a_retired_cid_never_returns_across_versions(self):
        chain = Chain()
        chain.add({"x": record("c-1")})
        chain.add({})  # x leaves: c-1 is retired for good
        chain.add({"z": record("c-3")})
        retired = document.retired_along(chain.newest_first())
        self.assertEqual(retired, {"c-1": "x"})
        with self.assertRaisesRegex(SecretStoreError, "reuses a retired credential id"):
            chain.add({"z": record("c-3"), "x": record("c-1")}, retired)
        chain.add({"z": record("c-3"), "x": record("c-9")}, retired)  # the name returns with a new cid

    def test_an_empty_schema_two_version_carries_what_was_retired(self):
        chain = Chain()
        chain.add({"x": record("c-1")})
        chain.add({})
        chain.add({})
        self.assertEqual(document.retired_along(chain.newest_first()), {"c-1": "x"})

    def test_the_link_from_schema_one_retires_nothing(self):
        chain = Chain()
        chain.add({"x": record("c-1")})
        self.assertEqual(document.retired_along(chain.newest_first()), {})
        self.assertEqual(document.check_link(chain.versions[0], chain.versions[1], {"c-0": "old"}), {})

    def test_a_broken_history_refuses(self):
        chain = Chain()
        chain.add({"x": record("c-1")})
        chain.add({"x": record("c-1"), "y": record("c-2")})
        broken = [chain.versions[2], chain.versions[0]]
        with self.assertRaisesRegex(SecretStoreError, "does not chain"):
            document.retired_along(broken)

    def test_a_cid_the_named_policy_retired_is_refused(self):
        chain = Chain(retired_cids=["c-old"])
        with self.assertRaisesRegex(SecretStoreError, "reuses a retired credential id"):
            chain.add({"x": record("c-old")})

    def test_the_policy_check_waits_for_the_policy_the_document_names(self):
        """A newer policy that retired a cid does not make the served document unreadable; the next
        version, which names that policy, must drop the record."""
        chain = Chain()
        doc = chain.add({"x": record("c-1")})
        team = chain.team
        newer = Policy(team.v2(T_SHARED, {}, epoch=2, previous=chain.policy.hash, retired_cids=["c-1"]))
        self.assertEqual(document.verify(doc, newer).schema, 2)
        with self.assertRaisesRegex(SecretStoreError, "reuses a retired credential id"):
            document.next_version(doc, newer, chain.signer, lambda d: None)
        dropped = document.next_version(doc, newer, chain.signer, lambda d: d["credentials"].pop("x"))
        self.assertEqual(dropped["credentials"], {})

    def test_verify_without_previous_is_unchanged(self):
        chain = Chain()
        doc = chain.add({"x": record("c-1")})
        view = document.verify(doc, chain.policy)
        self.assertEqual(view.retired, {})
        self.assertEqual(document.verify(doc, chain.policy, previous=chain.versions[0]).retired, {})


class ChangeUsesHistoryTests(unittest.TestCase):
    """document.change judges the new version against the whole verified chain in the clone."""

    def git(self, cwd, *args):
        subprocess.run(["git", *args], cwd=cwd, check=True, capture_output=True)

    def test_change_refuses_a_cid_retired_two_versions_back(self):
        env = {"GIT_AUTHOR_NAME": "Test", "GIT_AUTHOR_EMAIL": "test@example.com",
               "GIT_COMMITTER_NAME": "Test", "GIT_COMMITTER_EMAIL": "test@example.com"}
        with tempfile.TemporaryDirectory() as tmp, mock.patch.dict(os.environ, env):
            origin, clone = Path(tmp) / "origin.git", Path(tmp) / "clone"
            self.git(tmp, "init", "-q", "--bare", "-b", "main", str(origin))
            self.git(tmp, "clone", "-q", str(origin), str(clone))
            self.git(clone, "checkout", "-q", "-b", "main")
            chain = Chain()
            chain.add({"x": record("c-1")})
            chain.add({})
            for i, doc in enumerate(chain.versions):
                document.write(clone, doc, f"version {i + 1}")

            def back(doc):
                doc["credentials"]["x"] = record("c-1")
            with self.assertRaisesRegex(SecretStoreError, "reuses a retired credential id"):
                document.change(clone, chain.policy, chain.signer, back, "x again")

            def renew(doc):
                doc["credentials"]["x"] = record("c-5")
            self.assertTrue(document.change(clone, chain.policy, chain.signer, renew, "x anew"))
            self.assertEqual(len(document.history(clone)), 4)


class FakeClient:
    def __init__(self, status=None, answers=None):
        self.status = status or {"credentials": [], "grants": []}
        self.answers = answers or {}
        self.calls = []
        self.url = "https://relay.example.com"

    def admin(self, action, payload=None, timeout=None):
        self.calls.append((action, payload))
        if action == "status":
            return self.status
        return self.answers.get(action, {})


class SealedUnderCidTests(unittest.TestCase):
    def setUp(self):
        self.key = X25519PrivateKey.generate()

    def view(self, schema, cid="c-1", provider="highlevel"):
        doc = {"schema": schema, "credentials": {"x": {"provider": provider, **({"cid": cid} if cid else {})}}}
        return document.RelayView(doc, "https://relay.example.com", self.key.public_key())

    def put(self, schema):
        client = FakeClient(answers={"put": {"test": "passed", "state": "serving"}})
        with mock.patch("team_relay.client.for_this_computer", return_value=(client, (None, self.view(schema), None))), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(commands.relay_put("x", ["api_key"], lambda _t, _f: ({"api_key": VALUE},)), 0)
        return next(p for a, p in client.calls if a == "put")

    def test_relay_put_seals_under_the_record_cid_in_schema_two(self):
        sent = self.put(2)
        self.assertEqual(envelope.open_(self.key, "x", 1, sent["envelope"], "c-1"), {"api_key": VALUE})
        with self.assertRaises(SecretStoreError):
            envelope.open_(self.key, "x", 1, sent["envelope"])
        with self.assertRaises(SecretStoreError):
            envelope.open_(self.key, "x", 1, sent["envelope"], "c-2")

    def test_relay_put_seals_without_a_cid_in_schema_one(self):
        sent = self.put(1)
        self.assertEqual(envelope.open_(self.key, "x", 1, sent["envelope"]), {"api_key": VALUE})

    def test_a_schema_two_record_without_a_cid_is_refused(self):
        with self.assertRaisesRegex(SecretStoreError, "no credential id"):
            commands.record_cid(self.view(2, cid=None), "x")

    def test_relay_move_seals_under_the_record_cid(self):
        client = FakeClient(answers={"put": {"test": "passed", "rotated": True, "state": "pending-test"}})
        store = SimpleNamespace(config={"checkpoint_dir": "unused"}, get_record=lambda _e: {"client_id": "app-1"},
                                _identity=lambda: SimpleNamespace(x25519=None))
        store.open = lambda: store

        class Journal:
            def __init__(self, *_a):
                pass

            @contextlib.contextmanager
            def lock(self, _key):
                yield

            def read(self, _key):
                return None

            def set_disabled(self, _key):
                pass
        signin = SimpleNamespace(mine=True, journal_key="k")
        with mock.patch("team_relay.client.for_this_computer", return_value=(client, (None, self.view(2), None))), \
                mock.patch("secret_store.store.SecretStore", return_value=store), \
                mock.patch("secret_store.journal.Journal", Journal), \
                mock.patch("secret_store.oauth_ops.find", return_value=signin), \
                mock.patch("secret_store.oauth_ops.read_shared", return_value={"company_id": "co-1"}), \
                mock.patch("secret_store.oauth_ops.read_grant",
                           return_value={"client_secret": VALUE, "refresh_token": VALUE + "-r"}), \
                contextlib.redirect_stdout(io.StringIO()):
            self.assertEqual(commands.relay_move("x", "ghl", "oauth_token_json", confirm=lambda _p: "x"), 0)
        sent = next(p for a, p in client.calls if a == "put")
        self.assertEqual(envelope.open_(self.key, "x", 1, sent["envelope"], "c-1")["client_id"], "app-1")


STATUS = {"credentials": [{"name": "x", "state": "pending-delete", "revision": 3, "cid": "c-1", "incarnation": 5}],
          "grants": [{"credential": "x", "person": "carol", "incarnation": 2, "revision": 1, "cid": "c-1"},
                     {"credential": "x", "person": "bob", "incarnation": 1, "revision": 4, "cid": "c-1"},
                     {"credential": "y", "person": "bob", "incarnation": 9, "revision": 9, "cid": "c-2"}]}


class ConditionTests(unittest.TestCase):
    """R5, R7, G3, G4: the three relay mutations carry what relay-status showed."""

    def call(self, client, func, *args, **kwargs):
        with mock.patch.object(commands, "_admin_client", return_value=client), \
                contextlib.redirect_stdout(io.StringIO()) as out:
            code = func(*args, **kwargs)
        return code, out.getvalue()

    def test_relay_serve_sends_the_rows_condition(self):
        client = FakeClient(STATUS)
        self.assertEqual(self.call(client, commands.relay_serve, "x")[0], 0)
        self.assertEqual(client.calls[-1], ("advance", {"credential": "x", "to": "serving",
                                                        "condition": {"cid": "c-1", "incarnation": 5, "revision": 3}}))

    def test_a_legacy_row_goes_without_a_condition(self):
        client = FakeClient({"credentials": [{"name": "x", "state": "pending-delete", "revision": 3}], "grants": []})
        self.call(client, commands.relay_serve, "x")
        self.assertEqual(client.calls[-1], ("advance", {"credential": "x", "to": "serving"}))
        client = FakeClient({"credentials": [{"name": "x", "state": "pending-delete", "revision": 3, "cid": None,
                                              "incarnation": 4}], "grants": []})
        self.call(client, commands.relay_serve, "x")
        self.assertNotIn("condition", client.calls[-1][1])

    def test_the_page_condition_is_sent_as_given(self):
        client = FakeClient(STATUS)
        want = {"cid": "c-1", "incarnation": 4, "revision": 3}
        self.call(client, commands.relay_serve, "x", want)
        self.assertEqual(client.calls[-1][1]["condition"], want)

    def test_relay_delete_binds_the_complete_grant_set(self):
        client = FakeClient(STATUS)
        prompts = []
        code, _out = self.call(client, commands.relay_delete, "x", lambda p: prompts.append(p) or "x")
        self.assertEqual(code, 0)
        self.assertEqual(client.calls[-1], ("delete", {
            "credential": "x", "condition": {"cid": "c-1", "incarnation": 5, "revision": 3},
            "grants": [{"person": "bob", "incarnation": 1, "revision": 4},
                       {"person": "carol", "incarnation": 2, "revision": 1}]}))
        self.assertIn("incarnation 5, revision 3", prompts[0])
        self.assertIn("bob, carol", prompts[0])

    def test_relay_delete_without_confirmation_sends_nothing(self):
        client = FakeClient(STATUS)
        self.assertEqual(self.call(client, commands.relay_delete, "x", lambda _p: "y")[0], 1)
        self.assertNotIn("delete", [a for a, _p in client.calls])

    def test_relay_delete_of_a_retired_row_goes_by_name(self):
        client = FakeClient({"credentials": [], "grants": []})
        self.call(client, commands.relay_delete, "x", lambda _p: "x")
        self.assertEqual(client.calls[-1], ("delete", {"credential": "x"}))

    def test_a_page_condition_on_delete_needs_its_grant_set(self):
        client = FakeClient(STATUS)
        with self.assertRaisesRegex(SecretStoreError, "complete grant set"):
            self.call(client, commands.relay_delete, "x", lambda _p: "x", {"cid": "c-1", "incarnation": 5,
                                                                            "revision": 3})

    def test_relay_revoke_grant_sends_the_grants_condition(self):
        client = FakeClient(STATUS, {"revoke-grant": {"revoked": "done"}})
        self.assertEqual(self.call(client, commands.relay_revoke_grant, "x", "bob", lambda _p: "bob")[0], 0)
        self.assertEqual(client.calls[-1], ("revoke-grant", {
            "credential": "x", "person": "bob",
            "condition": {"cid": "c-1", "incarnation": 1, "revision": 4, "person": "bob"}}))

    def test_relay_revoke_is_unchanged(self):
        self.assertIn("relay-revoke", commands.COMMAND_LINE_ONLY)
        self.assertNotIn("condition", commands.relay_revoke.__code__.co_varnames)


class FakeStore:
    team = True
    package_error = None

    def __init__(self, policy_doc=None, by_cid=None):
        self.policy = SimpleNamespace(doc=policy_doc or {"people": {"alice": {}, "bob": {}, "carol": {}},
                                                         "templates": {}, "administrators": ["alice"]},
                                      by_cid=by_cid or {})

    def open(self):
        return self


class FakeRelay:
    def __init__(self, doc=None, status=None):
        self.doc, self._status, self.applied = doc, status, []

    def clone(self):
        return Path("unused-relay-clone")

    def document(self):
        return self.doc

    def history(self):
        return [self.doc] if self.doc else []

    def status(self):
        return self._status

    def check(self):
        return "check"

    def publish(self, _store):
        def publish(apply, message):
            apply(self.doc)
            self.applied.append(message)
        return publish


def snap(names=None, relay=None):
    snapshot = requests.Snapshot(policy=None, objects={}, names=names or {}, relay=relay)
    return mock.patch.object(requests, "snapshot", return_value=snapshot)


class CommandLineTests(unittest.TestCase):
    def test_team_groups_is_gone_and_names_template(self):
        code, _out, err = run(["team-groups", "--create", "ops"])
        self.assertEqual(code, 2)
        self.assertIn("template", err)
        with self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
            brain_secrets._parser().parse_args(["team-groups"])

    def test_the_new_commands_parse(self):
        parse = brain_secrets._parser().parse_args
        self.assertEqual(parse(["request", "make", "--action", "share", "--credential", "m", "--person", "bob"]).step,
                         "make")
        self.assertEqual(parse(["template", "people", "--id", "t-1", "--nobody"]).nobody, True)
        self.assertEqual(parse(["suspend", "--login", "bob", "--cid", "c-1", "--cid", "c-2"]).cid, ["c-1", "c-2"])
        self.assertEqual(parse(["migrate-templates", "finish"]).step, "finish")
        for bad in (["request", "make", "--action", "register", "--cid", "c-1"],
                    ["migrate-templates", "undo"], ["template", "people", "--id", "t-1"]):
            with self.subTest(bad), self.assertRaises(SystemExit), contextlib.redirect_stderr(io.StringIO()):
                parse(bad)

    def test_payloads_follow_r2(self):
        parse = brain_secrets._parser().parse_args
        cases = {("share", "--template", "t-1"): {"template": "t-1"},
                 ("unshare", "--person", "bob"): {"person": "bob"},
                 ("co-manager", "--person", "bob", "--remove"): {"person": "bob", "add": False},
                 ("transfer", "--to", "carol"): {"to": "carol"},
                 ("account", "--person", "bob", "--account", "bob@example.com"): {"person": "bob",
                                                                                  "account": "bob@example.com"},
                 ("account", "--person", "bob", "--remove"): {"person": "bob", "remove": True},
                 ("delete",): {}}
        for (action, *rest), payload in cases.items():
            args = parse(["request", "make", "--cid", "c-1", "--action", action, *rest])
            self.assertEqual(brain_secrets._payload(args), payload)
        for action, *rest in (("share",), ("share", "--person", "bob", "--template", "t-1"), ("co-manager", "--person", "b"),
                              ("transfer",), ("account", "--person", "bob")):
            with self.subTest(action), self.assertRaises(SecretStoreError):
                brain_secrets._payload(parse(["request", "make", "--cid", "c-1", "--action", action, *rest]))

    def test_a_member_writes_a_request(self):
        store = FakeStore()
        with snap({"meta-token": "c-1"}), mock.patch.object(requests, "_is_admin", return_value=False), \
                mock.patch.object(requests, "make", return_value="requests/0123456789abcdef.request.json") as make:
            code, out, _err = run(["request", "make", "--action", "share", "--credential", "meta-token",
                                   "--person", "bob"], team_factory=lambda: store, relay=FakeRelay())
        self.assertEqual(code, 0)
        make.assert_called_once_with(store, "share", {"person": "bob"}, cid="c-1", home="team", relay_doc=None)
        self.assertIn("request approve --id 0123456789abcdef", out)

    def test_a_relay_credential_is_found_by_name(self):
        relay_doc = {"schema": 2, "credentials": {"hl": record("c-9")}}
        with snap({}, relay_doc), mock.patch.object(requests, "_is_admin", return_value=False), \
                mock.patch.object(requests, "make", return_value="requests/0123456789abcdef.request.json") as make:
            run(["request", "make", "--action", "account", "--credential", "hl", "--person", "bob", "--account",
                 "bob@example.com"], team_factory=FakeStore, relay=FakeRelay(relay_doc))
        self.assertEqual(make.call_args.kwargs["home"], "relay")
        self.assertEqual(make.call_args.kwargs["cid"], "c-9")

    def test_an_unknown_credential_is_refused(self):
        with snap({"meta-token": "c-1"}):
            code, _out, err = run(["request", "make", "--action", "share", "--credential", "nope", "--person", "bob"],
                                  team_factory=FakeStore, relay=FakeRelay())
        self.assertEqual(code, 1)
        self.assertIn("no credential nope", err)

    def test_an_administrator_applies_at_once(self):
        with snap({"meta-token": "c-1"}), mock.patch.object(requests, "_is_admin", return_value=True), \
                mock.patch.object(team_ops, "share") as share, mock.patch.object(requests, "make") as make:
            code, out, _err = run(["request", "make", "--action", "share", "--credential", "meta-token",
                                   "--template", "t-1"], team_factory=FakeStore, relay=FakeRelay())
        self.assertEqual(code, 0)
        share.assert_called_once()
        self.assertEqual(share.call_args.kwargs, {"person": None, "template": "t-1", "on": True})
        make.assert_not_called()
        self.assertIn("Applied at once", out)

    def test_an_administrator_changes_a_relay_record_in_one_version(self):
        relay = FakeRelay({"schema": 2, "credentials": {"hl": record("c-9")}})
        with snap({}, relay.doc), mock.patch.object(requests, "_is_admin", return_value=True):
            code, _out, _err = run(["request", "make", "--action", "share", "--credential", "hl", "--person", "bob"],
                                   team_factory=FakeStore, relay=relay)
        self.assertEqual(code, 0)
        self.assertEqual(relay.doc["credentials"]["hl"]["people"], ["bob"])
        self.assertEqual(len(relay.applied), 1)

    def shown(self, home="team", stale=None):
        return {"id": "0123456789abcdef", "action": "share", "cid": "c-1", "name": "meta-token", "home": home,
                "by": "bob/laptop", "created_at": "2026-12-05T09:00:00+10:00", "expires_at": "2026-12-12T09:00:00+10:00",
                "request_hash": "h" * 64, "stale": stale, "error": None,
                "rows": [{"field": "people", "before": [], "after": ["carol"], "changed": True}],
                "lost": [], "note": None, "templates": [], "register": None, "delete": None}

    def approve(self, typed, shown):
        from admin_page import preview
        with snap(), mock.patch.object(requests, "read_request", return_value={}), \
                mock.patch.object(preview, "diff", return_value=shown), \
                mock.patch.object(requests, "approve", return_value={"id": shown["id"], "state": "applied"}) as approve:
            result = run(["request", "approve", "--id", shown["id"]], team_factory=FakeStore, relay=FakeRelay({}),
                         confirm=lambda _p: typed)
        return result, approve

    def test_approve_shows_the_preview_and_binds_its_hash(self):
        (code, out, _err), approve = self.approve("0123456789abcdef", self.shown("relay"))
        self.assertEqual(code, 0)
        self.assertIn("* people: none -> carol", out)
        args, kwargs = approve.call_args
        self.assertEqual(args[1:], ("0123456789abcdef", mock.ANY, "h" * 64))
        self.assertIsNotNone(kwargs["publish"])

    def test_approve_needs_the_typed_id_and_a_fresh_request(self):
        (code, _out, _err), approve = self.approve("no", self.shown())
        self.assertEqual(code, 1)
        approve.assert_not_called()
        (code, out, _err), approve = self.approve("0123456789abcdef", self.shown(stale="expired: make a new request"))
        self.assertEqual(code, 1)
        self.assertIn("Stale: expired", out)
        approve.assert_not_called()

    def test_template_steps_dispatch(self):
        with mock.patch.object(team_ops, "template_create", return_value="t-abc") as create, \
                mock.patch.object(team_ops, "template_people") as people:
            code, out, _err = run(["template", "create", "--name", "Ops", "--person", "bob"], team_factory=FakeStore)
            self.assertEqual(code, 0)
            self.assertIn("t-abc", out)
            run(["template", "people", "--id", "t-abc", "--nobody"], team_factory=FakeStore)
        create.assert_called_once_with(mock.ANY, "Ops", ["bob"])
        people.assert_called_once_with(mock.ANY, "t-abc", [])
        store = FakeStore({"templates": {"t-2": {"name": "beta", "people": [], "retired": True},
                                         "t-1": {"name": "Alpha", "people": ["bob"], "retired": False}}})
        _code, out, _err = run(["template", "list"], team_factory=lambda: store)
        self.assertEqual(out.splitlines(), ["Alpha (t-1): bob", "beta (t-2): none (retired)"])

    def test_suspend_reaches_team_credentials_and_relay_records(self):
        relay = FakeRelay({"schema": 2, "credentials": {"hl": record("c-9")}})
        store = FakeStore(by_cid={"c-1": ["o-1"]})
        with mock.patch.object(team_ops, "suspend") as suspend:
            code, _out, _err = run(["suspend", "--login", "bob", "--cid", "c-1", "--cid", "c-9"],
                                   team_factory=lambda: store, relay=relay)
        self.assertEqual(code, 0)
        suspend.assert_called_once_with(store, "bob", ["c-1"], on=True)
        self.assertEqual(relay.doc["credentials"]["hl"]["suspended"], ["bob"])
        with mock.patch.object(team_ops, "suspend") as suspend:
            code, _out, err = run(["suspend", "--login", "bob", "--cid", "c-404"], team_factory=lambda: store,
                                  relay=relay)
        self.assertEqual(code, 1)
        self.assertIn("c-404", err)
        suspend.assert_not_called()

    def test_revoke_removes_every_source_of_a_relay_record(self):
        relay = FakeRelay({"schema": 2, "credentials": {"hl": record("c-9", people=["bob"], co_managers=["bob"])}})
        code, _out, _err = run(["revoke", "--login", "bob", "--cid", "c-9"], team_factory=FakeStore, relay=relay)
        self.assertEqual(code, 0)
        hl = relay.doc["credentials"]["hl"]
        self.assertEqual((hl["people"], hl["co_managers"], hl["suspended"]), ([], [], ["bob"]))
        code, _out, err = run(["revoke", "--login", "alice", "--cid", "c-9"], team_factory=FakeStore, relay=relay)
        self.assertEqual(code, 1)
        self.assertIn("owns the credential", err)

    def test_migrate_gate_lists_every_problem(self):
        with mock.patch.object(migrate_templates, "gate", return_value=["the relay runs 0.6.0; it needs 0.7.0"]):
            code, out, _err = run(["migrate-templates", "gate"], team_factory=FakeStore, relay=FakeRelay(status={}))
        self.assertEqual(code, 1)
        self.assertIn("Not yet: the relay runs 0.6.0", out)

    def comparison(self):
        return migrate_templates.Comparison(
            [{"what": "call", "credential": "hl", "who": "bob", "before": True, "after": False, "lost": True}],
            41, "p" * 64, 7, "r" * 64, {"t-shared": {"name": "Shared", "people": ["carol"], "retired": False}})

    def test_migrate_publish_needs_the_typed_word_and_reports_the_half_state(self):
        relay = FakeRelay({"schema": 1, "credentials": {}}, status={})
        with mock.patch.object(migrate_templates, "gate", return_value=[]), \
                mock.patch.object(migrate_templates, "compare", return_value=self.comparison()), \
                mock.patch.object(migrate_templates, "publish") as publish:
            code, out, _err = run(["migrate-templates", "publish"], team_factory=FakeStore, relay=relay,
                                  confirm=lambda _p: "yes")
            self.assertEqual(code, 1)
            publish.assert_not_called()
            self.assertIn("LOST call hl bob", out)
            self.assertIn(migrate_templates.NO_UNDO, out)
            publish.side_effect = migrate_templates.HalfPublished("policy epoch 42 is published but relay.json is not")
            code, _out, err = run(["migrate-templates", "publish"], team_factory=FakeStore, relay=relay,
                                  confirm=lambda _p: "migrate")
        self.assertEqual(code, 1)
        self.assertIn("migrate-templates finish", err)
        self.assertEqual(publish.call_args.kwargs["check"], "check")

    def test_migrate_finish_reports_the_state(self):
        with mock.patch.object(migrate_templates, "finish", return_value="a" * 40), \
                mock.patch.object(migrate_templates, "state", return_value={"state": "published", "message": None}):
            code, out, _err = run(["migrate-templates", "finish"], team_factory=FakeStore, relay=FakeRelay(status={}))
        self.assertEqual(code, 0)
        self.assertIn("Finished", out)
        self.assertIn("State: published.", out)


if __name__ == "__main__":
    unittest.main()
