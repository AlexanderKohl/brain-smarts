"""Stand-ins shared by the Stage 3 handover tests (design credential-admin-stage-3.md, H and T):
test_handover_states.py, test_handover_crashes.py, test_payload.py, and the relay-move tests of
test_team_relay.py and test_stage2_dispatch_unit.py. Built on packet 3A's FakeStore, StubRelay and Base
(test_stage3_handover_unit.py), with the relay behaviours those files need and the one-refresher check of
H6. Every key is generated here and every value is fictional; nothing is secret."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_stage3_handover_unit import (  # noqa: E402,F401
    CID, CREDENTIAL, ENTRY, FIELD, NEW, OLD, Base, FakeStore, StubRelay)

import brain_secrets_relay  # noqa: E402
from secret_store import move  # noqa: E402
from team_relay import document  # noqa: E402
from team_relay.client import RelayRefused  # noqa: E402

RELAY_X25519 = "cmVsYXkta2V5LWZpY3Rpb25hbA=="  # the relay.json key text of _key_id: fictional


class Crash(BaseException):
    """The process killed at a boundary: no `except Exception` catches it and nothing after it runs."""


class Relay(StubRelay):
    """StubRelay (relay 0.8.0's handover surface) with what the crash and state tests add:

    - mode "passed-unrotated": the test passed but no rotation was recorded (what a provider that keeps its
      refresh token would leave), so no advance to pending-delete may follow;
    - unsettled_once: the first put of an operation stops at stage `rotated` (the relay crashed after
      `journal_answered`); an identical retry continues it to `settled`;
    - lost_before: actions whose call is lost before the relay receives it (the caller crashed sending);
    - refuse_once: action -> code, refused before the relay does anything (a condition that moved);
    - retest_fails: a retest of a failed-rotated row fails again, the row kept."""

    def __init__(self, mode="passed"):
        super().__init__(mode)
        self.unsettled_once, self.lost_before, self.refuse_once, self.retest_fails = False, set(), {}, False

    def admin(self, action, args=None):
        args = {} if args is None else args
        if action in self.lost_before:
            self.lost_before.discard(action)
            raise Crash(f"killed while sending {action}")
        if action in self.refuse_once:
            self.calls.append((action, dict(args)))
            raise RelayRefused(self.refuse_once.pop(action), "fictional")
        if action == "test" and self.retest_fails:
            self.calls.append((action, dict(args)))
            return {"test": "failed", "state": self.rows[args["credential"]]["state"]}
        return super().admin(action, args)

    def _put(self, args):
        operation = args.get("operation")
        if operation is None:
            return super()._put(args)
        known = self.ops.get(operation)
        if known is not None and known.get("held_back") and known["digest"] == args["digest"]:
            known.pop("held_back")
            known["stage"] = "settled"  # the identical retry continues the unfinished stage (H4)
            return dict(known)
        unrotated = self.mode == "passed-unrotated" and known is None
        if unrotated:
            self.mode = "passed"
        try:
            answer = super()._put(args)
        finally:
            if unrotated:
                self.mode = "passed-unrotated"
        op = self.ops[operation]
        if unrotated:
            op.update(rotated=False, rotated_revision=None)
            answer = dict(op)
        if known is None and self.unsettled_once:
            self.unsettled_once = False
            op.update(stage="rotated", held_back=True)
            answer = {k: v for k, v in op.items() if k not in ("held_back", "outcome")}
        return answer


class HandoverCase(Base):
    """Base with the Relay above and the H6 check: at most one authorised refresher."""

    def setUp(self):
        super().setUp()
        self.relay = Relay()

    def refreshers(self) -> set:
        """Who may refresh the sign-in now (H6, last column): this computer while its disabled flag is
        absent; the relay while it holds a row with the token and its journal is not left calling (an
        `uncertain` settlement refuses every refresh at the relay)."""
        who = set()
        if self.store.present and not self.journal.disabled(self.key):
            who.add("source")
        row = self.relay.rows.get(CREDENTIAL)
        uncertain = any(o["outcome"] == "uncertain" for o in self.relay.ops.values())
        if row is not None and "refresh_token" in self.relay.held.get(CREDENTIAL, {}) and not uncertain:
            who.add("relay")
        return who

    def assert_refreshers(self, expected: set) -> None:
        found = self.refreshers()
        self.assertLessEqual(len(found), 1, f"two refreshers: {sorted(found)}")
        self.assertEqual(found, expected)

    def state(self):
        record = self.records.read(self.key)
        return None if record is None else record["state"]


class Side(brain_secrets_relay.Stage3Side):
    """Stage3Side over a HandoverCase: its store, its stand-in relay with a schema-2 relay.json whose record
    names the cid and provider, and its handover records. Use it inside retire_patch()."""

    def __init__(self, case, provider="highlevel", cid=CID, credential=CREDENTIAL):
        self.case = case
        doc = {"schema": 2, "relay": {"x25519": RELAY_X25519},
               "credentials": {credential: {"provider": provider, **({"cid": cid} if cid else {})}}}
        self.view = document.RelayView(doc, "https://relay.example.com", case.relay.key.public_key())

    def store(self, group):
        return self.case.store

    def relay(self):
        return SimpleNamespace(admin=self.case.relay.admin), self.view

    def records(self, store):
        return self.case.records


def retire_patch(case):
    """Step 7's retire for a stand-in store (the real one is secret_store/move.handover_retire, tested in
    test_stage3_move_unit.py): records the operation and answers case.on_github."""
    def retire(record):
        case.retired.append(record["operation"])
        return case.on_github
    return mock.patch.object(move, "handover_retire", lambda store, operations: retire)
