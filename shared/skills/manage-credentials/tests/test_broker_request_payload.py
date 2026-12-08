"""vault_broker_client.broker_request as a real client calls it: the request it puts on the pipe.

Every other test stands in for broker_request with its own function, so the real one's signature
was never met: a refresh passes the journal's operation id as the payload key "operation", which
collided with the function's own first parameter and raised TypeError on a real Vault Agent (found
by the rehearsal with a real agent process). The connection here is an in-memory fake."""

import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import sys
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import portable_vault  # noqa: E402
import vault_broker_client  # noqa: E402


class FakeConnection:
    def __init__(self, reply: dict) -> None:
        self.reply, self.sent, self.closed = reply, [], False

    def send(self, request: dict) -> None:
        self.sent.append(request)

    def recv(self) -> dict:
        return self.reply

    def close(self) -> None:
        self.closed = True


class BrokerRequestPayload(unittest.TestCase):
    def _call(self, *args, **payload):
        connection = FakeConnection({"ok": True, "result": {"saved": True}})
        with mock.patch.object(vault_broker_client, "_connect", return_value=(connection, "session-token")):
            result = vault_broker_client.broker_request(*args, **payload)
        self.assertTrue(connection.closed)
        return result, connection.sent[0]

    def test_a_payload_key_named_operation_reaches_the_agent(self) -> None:
        result, request = self._call("set_json", entry="demo", field="oauth_token_json", value={},
                                     operation="journal-operation-1")
        self.assertEqual(result, {"saved": True})
        self.assertEqual(request["op"], "set_json")
        self.assertEqual(request["operation"], "journal-operation-1")
        self.assertEqual(request["token"], "session-token")

    def test_the_refresh_endings_send_their_operation_id(self) -> None:
        for how in ("abort_refresh", "release_refresh"):
            _result, request = self._call(how, entry="demo", field="oauth_token_json", operation="journal-operation-2")
            self.assertEqual((request["op"], request["operation"]), (how, "journal-operation-2"))

    def test_a_payload_cannot_replace_the_request_own_fields(self) -> None:
        for key in ("v", "id", "token", "op"):
            with self.assertRaises(TypeError):
                self._call("status", **{key: "from-the-caller"})



class WholeEntryRequests(unittest.TestCase):
    """The whole-entry operations of the store wrapper (design credential-xero-relay-per-person.md, 4; build
    plan interface 1) as the real broker_request puts them on the pipe: entry_fields and delete_entry carry the
    entry's name and nothing else; client_id asks for the one field client_id, after entry_fields."""

    def setUp(self):
        self.sent, self.answers = [], {"status": {"unlocked": True}, "ping": {"pong": True}}

        def connect():
            case = self

            class Connection(FakeConnection):
                def recv(self):
                    op = self.sent[-1]["op"]
                    case.sent.append(self.sent[-1])
                    answer = case.answers[op]
                    return answer if isinstance(answer, dict) and "ok" in answer else {"ok": True, "result": answer}
            return Connection({}), "session-token"
        for patcher in (mock.patch.object(vault_broker_client, "_connect", side_effect=connect),
                        mock.patch.object(portable_vault, "secret_store_enabled", return_value=False)):
            patcher.start()
            self.addCleanup(patcher.stop)

    def wrapper(self):
        store = portable_vault.PortableVaultJsonStore("demo-entry", path=Path("fictional.vault"))
        self.sent.clear()
        return store

    def requests(self):
        return [{k: v for k, v in r.items() if k not in ("v", "id", "token")} for r in self.sent]

    def test_entry_fields_sends_the_entry_alone_and_returns_names(self):
        self.answers["entry_fields"] = ["client_id", "oauth_token_json"]
        self.assertEqual(self.wrapper().entry_fields(), ["client_id", "oauth_token_json"])
        self.assertEqual(self.requests(), [{"op": "entry_fields", "entry": "demo-entry"}])

    def test_delete_entry_sends_the_entry_alone_and_returns_each_outcome(self):
        for answer in ({"status": "deleted"}, {"status": "requested", "request_id": "r-fictional-1"},
                       {"status": "absent"}):
            with self.subTest(answer=answer):
                self.answers["delete_entry"] = answer
                self.assertEqual(self.wrapper().delete_entry(), answer)
                self.assertEqual(self.requests(), [{"op": "delete_entry", "entry": "demo-entry"}])

    def test_client_id_reads_the_one_field_and_none_when_absent(self):
        self.answers.update(entry_fields=["client_id", "client_secret"], get_fields={"client_id": "fictional-id"})
        self.assertEqual(self.wrapper().client_id(), "fictional-id")
        self.assertEqual(self.requests(), [{"op": "entry_fields", "entry": "demo-entry"},
                                           {"op": "get_fields", "entry": "demo-entry", "fields": ["client_id"]}])
        self.answers["entry_fields"] = ["oauth_token_json"]
        self.assertIsNone(self.wrapper().client_id())
        self.assertEqual(self.requests(), [{"op": "entry_fields", "entry": "demo-entry"}])
        self.answers["entry_fields"] = []
        self.assertIsNone(self.wrapper().client_id())

    def test_a_malformed_answer_is_refused(self):
        for op, answer in (("entry_fields", {"names": []}), ("entry_fields", ["ok", 3]),
                           ("delete_entry", {"status": "gone"}), ("delete_entry", {"status": "requested"}),
                           ("delete_entry", ["deleted"])):
            with self.subTest(op=op, answer=answer):
                self.answers[op] = answer
                with self.assertRaises(portable_vault.CredentialError):
                    getattr(self.wrapper(), op)()
        self.answers.update(entry_fields=["client_id"], get_fields={"client_id": 7})
        with self.assertRaises(portable_vault.CredentialError):
            self.wrapper().client_id()

    def test_an_agent_older_than_the_build_is_named_and_nothing_else_is_sent(self):
        for op in ("entry_fields", "delete_entry", "client_id"):
            with self.subTest(op=op):
                name = "entry_fields" if op == "client_id" else op
                self.answers[name] = {"ok": False, "error": f"Unsupported broker operation: {name}"}
                with self.assertRaisesRegex(portable_vault.CredentialError, "Unsupported broker operation"):
                    getattr(self.wrapper(), op)()
                self.assertEqual([r["op"] for r in self.requests()], [name])


if __name__ == "__main__":
    unittest.main()
