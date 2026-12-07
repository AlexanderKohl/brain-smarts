"""Copy-only moves (design credential-move-fix.md, skill 2.0.0), with the stand-ins of
test_stage3_move_unit.py: a move copies, verifies, switches and stops, never retiring its source; one run
lock from the reread to the result, with the stage rechecked before each publication; resume and drop by
operation id only; a drop only at copied or verified, only of this move's own copy, and nothing at all
when the source no longer resolves; a 1.4.0 record at a retire stage finished without retiring, its own
open delete request declined; the handover's retire files one request when the lock is lost; and the
other-copy warning of an ordinary delete. Every value is fictional."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import contextlib
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_stage3_move_unit import CID, CRED, NAME, VALUES, MoveCase  # noqa: E402

from secret_store import SecretStoreError, delete_ops, fileio, move, move_warning, request  # noqa: E402

RID, OTHER_RID = "00000000000000aa", "00000000000000ab"


class Held(Exception):
    pass


class Case(MoveCase):
    def stopped_before_the_put(self):
        """A move whose first run died before its copy was written: copied, nothing recorded."""
        source = self.personal.add(NAME, VALUES)
        with mock.patch.object(move, "_copy", side_effect=KeyboardInterrupt):
            with self.assertRaises(KeyboardInterrupt):
                move.to_team(self.homes, NAME)
        return source, [o for o in self.ops() if o["source"]["id"] == source][-1]["operation"]

    def at(self, stage, kind="to-team", request_id=None, copy=True):
        """A record at stage, as an earlier run (or 1.4.0) left it, with the source and its copy."""
        src_home, dest_home = ("personal", "team") if kind == "to-team" else ("team", "personal")
        src_store, dest_store = self.homes.store(src_home), self.homes.store(dest_home)
        source = src_store.add(NAME, VALUES)
        if copy:
            dest_store.add(NAME, VALUES)
        record = move._new(kind, move._side(src_store, src_home, NAME, None), move._side(dest_store, dest_home, NAME, None))
        self.homes.ready().operations.write({**record, "stage": stage, "request": request_id})
        return source, record["operation"]


class Vault(Case):
    def test_drop_at_copied_and_verified_removes_only_this_moves_copy_and_refuses_from_switched_on(self):
        # verified, at the relay: the row this move made is deleted by its condition; the source stays
        source = self.personal.add(NAME, VALUES)
        self.relay.refuse_advance = "not-admin"
        verified = move.to_relay(self.homes, NAME, CRED, private=False)
        self.assertEqual(verified.stage, "verified")
        self.assertEqual(move.drop(verified.operation, self.homes).stage, "dropped")
        self.assertNotIn(CRED, self.relay.rows)
        self.assertTrue(delete_ops.live(self.personal.policy, source))
        # every stage from switched on refuses, and a dropped move says so
        for stage in ("switched", "finished", "retire-committed", "retire-on-GitHub"):
            with self.subTest(stage=stage):
                self.tearDown_records()
                _src, operation = self.at(stage)
                with self.assertRaisesRegex(SecretStoreError, "switched readers to the new copy"):
                    move.drop(operation, self.homes)
                self.assertTrue(all(delete_ops.live(self.team.policy, o) for o in self.team.names.values()))
        with self.assertRaisesRegex(SecretStoreError, "dropped already"):
            move.drop(verified.operation, self.homes)

    def tearDown_records(self):
        self.personal.names.clear()
        self.team.names.clear()

    def test_drop_removes_its_recorded_copy_by_id(self):
        self.personal.add(NAME, VALUES)
        get = self.team.get_typed
        self.team.get_typed = mock.Mock(side_effect=KeyboardInterrupt)  # killed before the verification
        with self.assertRaises(KeyboardInterrupt):
            move.to_team(self.homes, NAME)
        self.team.get_typed = get
        (op,) = self.ops()
        copy_id = op["destination"]["id"]
        self.assertEqual(move.drop(op["operation"], self.homes).stage, "dropped")
        self.assertFalse(delete_ops.live(self.team.policy, copy_id))

    def test_drop_with_the_source_gone_removes_nothing_writes_dropped_and_names_what_is_left(self):
        with self.subTest("a recorded copy that did not verify"):
            source = self.personal.add(NAME, VALUES)
            self.team.corrupt = True
            first = move.to_team(self.homes, NAME)
            self.team.corrupt = False
            copy_id = self.ops()[0]["destination"]["id"]
            self.personal.gone(source)
            dropped = move.drop(first.operation, self.homes)
            self.assertEqual(dropped.stage, "dropped")
            self.assertIn("nothing is removed; left: the recorded copy at team/" + NAME + " (not verified)", dropped.message)
            self.assertTrue(delete_ops.live(self.team.policy, copy_id))
        with self.subTest("an open register request"):
            self.team.admin = False
            source = self.personal.add("b", VALUES)
            with mock.patch.object(request, "make", return_value=f"requests/{RID}.request.json"):
                first = move.to_team(self.homes, "b")
            self.personal.gone(source)
            with mock.patch.object(request, "_existing", side_effect=lambda store, r: [r]), \
                    mock.patch.object(request, "decline") as decline:
                dropped = move.drop(first.operation, self.homes)
            decline.assert_not_called()
            self.assertIn(f"left: the open register request {RID}", dropped.message)
        with self.subTest("neither"):
            self.tearDown_records()
            source, operation = self.stopped_before_the_put()
            self.personal.gone(source)
            dropped = move.drop(operation, self.homes)
            self.assertIn("left: nothing", dropped.message)
            self.assertEqual(self.homes.operations.read(operation)["stage"], "dropped")

    def test_drop_leaves_an_unrecorded_copy_and_says_so(self):
        self.personal.add(NAME, VALUES)
        put = self.team.put_entry

        def put_then_die(*args, **kwargs):
            put(*args, **kwargs)
            raise KeyboardInterrupt  # between the put and the record write
        self.team.put_entry = put_then_die
        with self.assertRaises(KeyboardInterrupt):
            move.to_team(self.homes, NAME)
        (op,) = self.ops()
        unrecorded = self.team.names[NAME]
        dropped = move.drop(op["operation"], self.homes)
        self.assertIn("that this move did not record as its copy; it remains", dropped.message)
        self.assertTrue(delete_ops.live(self.team.policy, unrecorded))

    def test_copy_records_no_foreign_entry_of_the_destination_name(self):
        _source, operation = self.stopped_before_the_put()
        foreign = self.team.add(NAME, {"api_key": "fictional-hand-put"})
        result = move.resume(operation, self.homes)
        self.assertEqual(result.stage, "copied")
        self.assertIn("that this move did not write", result.message)
        self.assertIsNone(self.ops()[0]["destination"]["id"])
        self.assertEqual(self.team.get_typed(NAME)[0], {"api_key": "fictional-hand-put"})
        self.assertEqual(move.drop(operation, self.homes).stage, "dropped")
        self.assertTrue(delete_ops.live(self.team.policy, foreign))

    def test_an_entry_pushed_before_the_put_is_never_recorded_or_retired(self):
        """MOVE8: put_entry updates an existing name in place; a revision other than 1 is not this move's."""
        self.personal.add(NAME, VALUES)
        holder = {}

        def put_over_a_foreign_entry(name, values, field_kinds=None, group=None):
            holder["oid"] = self.team.add(name, {"api_key": "fictional-pushed-meanwhile"})
            self.team.values[holder["oid"]] = (dict(values), "static")  # updated in place by this put
            self.team.checkpoint.objects[holder["oid"]]["revision"] = 2
        self.team.put_entry = put_over_a_foreign_entry
        result = move.to_team(self.homes, NAME)
        self.assertEqual(result.stage, "copied")
        self.assertIn("that this move did not write", result.message)
        self.assertIsNone(self.ops()[0]["destination"]["id"])
        move.drop(result.operation, self.homes)
        self.assertTrue(delete_ops.live(self.team.policy, holder["oid"]))

    def test_resume_verifies_the_copy_an_earlier_run_of_the_move_recorded(self):
        self.personal.add(NAME, VALUES)
        self.team.corrupt = True
        first = move.to_team(self.homes, NAME)
        copy_id = self.ops()[0]["destination"]["id"]
        self.assertEqual((first.stage, self.ops()[0]["request"]), ("copied", None))
        self.team.values[copy_id] = (dict(VALUES), "static")  # the copy is right after all
        again = move.resume(first.operation, self.homes)
        self.assertEqual(again.stage, "finished")
        self.assertNotIn("did not write", again.message)
        self.assertEqual(self.team.writes, 1)

    def test_a_finished_move_whose_old_copy_changed_says_so_and_deletes_nothing(self):
        source = self.personal.add(NAME, VALUES)
        switch = move._switch

        def switch_then_rotate(homes, record):
            out = switch(homes, record)
            self.personal.values[source] = ({"api_key": "fictional-key-2"}, "static")
            self.personal.checkpoint.objects[source]["revision"] = 2
            return out
        with mock.patch.object(move, "_switch", side_effect=switch_then_rotate):
            result = move.to_team(self.homes, NAME)
        self.assertEqual(result.stage, "finished")
        self.assertIn("The old copy changed after it was copied (revision 1 is now 2)", result.message)
        self.assertTrue(delete_ops.live(self.personal.policy, source))
        self.assertEqual(self.team.get_typed(NAME)[0], VALUES)

    def test_finish_with_a_copy_deleted_by_hand_writes_finished_without_comparing(self):
        source, operation = self.at("switched")
        self.personal.gone(source)
        with mock.patch.object(move, "_drift", side_effect=AssertionError("compared")):
            result = move.resume(operation, self.homes)
        self.assertEqual(result.stage, "finished")
        self.assertIn("The old copy in your personal vault no longer resolves", result.message)
        self.tearDown_records()
        _source, operation = self.at("switched")
        self.team.gone(self.team.names[NAME])
        with mock.patch.object(move, "_drift", side_effect=AssertionError("compared")):
            result = move.resume(operation, self.homes)
        self.assertEqual(result.stage, "finished")
        self.assertIn("that copy no longer resolves", result.message)


class Legacy(Case):
    def test_a_1_4_0_record_at_a_retire_stage_is_finished_without_retiring_and_names_its_open_request(self):
        for stage in ("retire-committed", "retire-on-GitHub"):
            with self.subTest(stage=stage):
                self.tearDown_records()
                self.team.admin = False
                source, operation = self.at(stage, kind="to-personal", request_id=RID)
                with mock.patch.object(delete_ops, "retire", side_effect=AssertionError("retired")), \
                        mock.patch.object(request, "_existing", side_effect=lambda store, r: [r]), \
                        mock.patch.object(request, "decline"):
                    result = move.resume(operation, self.homes)
                self.assertEqual(result.stage, "finished")
                self.assertIn(f"the delete request {RID} this move wrote under the earlier version is withdrawn",
                              result.message)
                self.assertTrue(delete_ops.live(self.team.policy, source))
        self.tearDown_records()
        source, operation = self.at("retire-on-GitHub", kind="to-personal")
        self.team.gone(source)  # the 1.4.0 retire reached GitHub before the update
        result = move.resume(operation, self.homes)
        self.assertEqual(result.stage, "finished")
        self.assertIn("already retired by the earlier version", result.message)

    def tearDown_records(self):
        self.personal.names.clear()
        self.team.names.clear()

    def test_a_legacy_finish_declines_the_moves_own_open_delete_request_and_no_other(self):
        self.team.admin = False
        _source, operation = self.at("retire-committed", kind="to-personal", request_id=RID)
        with mock.patch.object(request, "_existing", side_effect=lambda store, r: [r]), \
                mock.patch.object(request, "decline") as decline:
            move.resume(operation, self.homes)
        decline.assert_called_once_with(self.team, RID)  # never OTHER_RID, never anything else
        self.assertIsNone(self.homes.operations.read(operation)["request"])
        self.tearDown_records()
        _source, operation = self.at("switched", kind="to-personal", request_id=None)
        with mock.patch.object(request, "decline") as decline:
            move.resume(operation, self.homes)
        decline.assert_not_called()


class Lock(Case):
    def test_resume_and_drop_take_ids_only_and_refuse_a_stage_changed_under_the_lock(self):
        source, operation = self.stopped_before_the_put()
        record = self.homes.operations.read(operation)
        for bad in (record, operation.upper(), "x" * 16, None):
            for step in (move.resume, move.drop):
                with self.assertRaisesRegex(SecretStoreError, "operation id"):
                    step(bad, self.homes)
        values = move._values

        def another_runner_moves_it_on(store, name, group):
            canonical = self.homes.operations._read_unlocked(operation)
            self.homes.operations._record_unlocked({**canonical, "stage": "dropped"})
            return values(store, name, group)
        with mock.patch.object(move, "_values", side_effect=another_runner_moves_it_on):
            with self.assertRaisesRegex(SecretStoreError, "the move changed under this step"):
                move.resume(operation, self.homes)
        self.assertEqual(self.team.writes, 0)  # the put was never made
        self.assertTrue(delete_ops.live(self.personal.policy, source))

    def test_start_writes_its_record_under_the_lock_before_the_first_publication(self):
        self.personal.add(NAME, VALUES)
        seen = []
        put = self.team.put_entry

        def put_checking(*args, **kwargs):
            ops = self.homes.operations
            seen.append([r["stage"] for r in ops.all()])
            with self.assertRaises(Held):
                with fileio.locked(ops._lock_path, 0.2, Held):
                    pass
            return put(*args, **kwargs)
        self.team.put_entry = put_checking
        self.assertEqual(move.to_team(self.homes, NAME).stage, "finished")
        self.assertEqual(seen, [["copied"]])

    def test_a_run_never_takes_the_lock_twice(self):
        held = []
        real = fileio.locked

        @contextlib.contextmanager
        def once(path, timeout, error):
            if held:
                raise AssertionError("the operations lock was taken twice")
            held.append(path)
            try:
                with real(path, timeout, error):
                    yield
            finally:
                held.pop()
        self.personal.add(NAME, VALUES)
        self.personal.add("b", VALUES)
        with mock.patch.object(fileio, "locked", side_effect=once):
            self.assertEqual(move.to_team(self.homes, NAME).stage, "finished")
            self.relay.refuse_advance = "not-admin"
            verified = move.to_relay(self.homes, "b", CRED, private=False)
            self.assertEqual(move.resume(verified.operation, self.homes).stage, "verified")
            self.assertEqual(move.drop(verified.operation, self.homes).stage, "dropped")

    def test_handover_retire_files_one_delete_request_when_the_lock_is_lost(self):
        self.team.admin = False
        grant = self.team.add("ghl", {"t": "x"}, kind="grant")
        ops = self.homes.ready().operations
        made, open_ = [], set()

        def make(*args, **kwargs):
            rid = f"00000000000000{'b' if not made else 'c'}{len(made)}"
            made.append(rid)
            open_.add(rid)
            return f"requests/{rid}.request.json"
        refuse = [SecretStoreError("another process holds the move operations; try again")]
        set_request = ops.set_request

        def set_request_once_refused(key, rid):
            if refuse:
                raise refuse.pop()
            return set_request(key, rid)
        record = {"operation": "0123456789abcdef", "key": f"ghl#oauth_token_json @ r1/{grant}",
                  "source": {"repository": "r1"}}
        with mock.patch.object(request, "make", side_effect=make), \
                mock.patch.object(request, "_existing", side_effect=lambda store, r: [r] if r in open_ else []), \
                mock.patch.object(request, "decline", side_effect=lambda store, r: open_.discard(r)) as decline, \
                mock.patch.object(ops, "set_request", side_effect=set_request_once_refused):
            retire = move.handover_retire(self.team, ops)
            with self.assertRaisesRegex(SecretStoreError, "another process holds the move operations"):
                retire(record)
            decline.assert_called_once_with(self.team, made[0])
            self.assertFalse(retire(record))
            self.assertFalse(retire(record))
        self.assertEqual(len(made), 2)
        self.assertEqual(open_, {made[1]})  # one open request, recorded
        self.assertEqual(ops.request_of(record["operation"]), made[1])


class DeleteWarning(Case):
    def test_delete_of_a_moved_entry_warns_when_the_other_copy_does_not_serve(self):
        # open, vault side: a copy at copied that did not verify does not serve, so deleting the source warns
        self.personal.add(NAME, VALUES)
        self.team.corrupt = True
        open_move = move.to_team(self.homes, NAME)
        prompt = move_warning.prompt(self.homes, "personal", NAME)
        self.assertIn(f"{NAME} is being moved by {open_move.operation}", prompt)
        self.assertIn("Type DELETE ANYWAY to continue", prompt)
        self.assertIsNone(move_warning.prompt(self.homes, "personal", "unrelated"))
        # finished, vault side: both serve, no warning; the source gone by hand, the copy warns
        self.tearDown_records()
        self.team.corrupt = False
        source = self.personal.add("b", VALUES)
        finished = move.to_team(self.homes, "b")
        self.assertIsNone(move_warning.prompt(self.homes, "team", "b"))
        self.personal.gone(source)
        warned = move_warning.prompt(self.homes, "team", "b")
        self.assertIn(f"b was moved by {finished.operation} on ", warned)
        self.assertIn("its other copy at personal/b does not serve now", warned)
        # the relay side: a row that is not serving warns for the vault copy, and the vault copy gone warns
        # for the relay copy
        source = self.personal.add("c", VALUES)
        to_relay = move.to_relay(self.homes, "c", CRED, private=False)
        self.assertIsNone(move_warning.prompt(self.homes, "personal", "c"))
        self.relay.rows[CRED]["state"] = "pending-delete"
        self.assertIn(f"was moved by {to_relay.operation}", move_warning.prompt(self.homes, "personal", "c"))
        self.relay.rows[CRED]["state"] = "serving"
        self.personal.gone(source)
        self.assertIn("its other copy at personal/c does not serve now", move_warning.prompt(self.homes, "relay", CRED))
        # a dropped move never warns
        self.homes.operations.write({**self.homes.operations.read(open_move.operation), "stage": "dropped"})
        self.assertIsNone(move_warning.prompt(self.homes, "personal", NAME))

    def tearDown_records(self):
        self.personal.names.clear()
        self.team.names.clear()

    def test_the_command_line_delete_asks_for_delete_anyway_only_when_warned(self):
        import brain_secrets
        store = mock.Mock(team=False)
        with mock.patch.object(brain_secrets, "_move_warning", return_value="warned: Type DELETE ANYWAY: "):
            self.assertFalse(brain_secrets._delete(store, NAME, None, None, lambda text: NAME))
            store.delete_entry.assert_not_called()
            self.assertTrue(brain_secrets._delete(store, NAME, None, None, lambda text: "DELETE ANYWAY"))
            store.delete_entry.assert_called_once_with(NAME, None)


class CommandLine(Case):
    def side(self):
        return mock.Mock(homes=lambda: self.homes)

    def test_move_drop_on_the_command_line_and_the_start_prompt(self):
        import brain_secrets
        import brain_secrets_relay
        self.personal.add(NAME, VALUES)
        asked = []
        start = brain_secrets._parser().parse_args(["move", "start", "--name", NAME, "--to", "team"])
        self.assertEqual(brain_secrets_relay.move_step(start, None, lambda text: asked.append(text) or "", self.side()), 1)
        self.assertIn("the old copy stays until you delete it", asked[0])
        self.assertNotIn("retired", asked[0])
        _source, operation = self.stopped_before_the_put()
        drop = brain_secrets._parser().parse_args(["move", "drop", "--operation", operation])
        self.assertEqual(brain_secrets_relay.move_step(drop, None, None, self.side()), 0)
        self.assertEqual(self.homes.operations.read(operation)["stage"], "dropped")

    def test_relay_delete_asks_for_delete_anyway_when_the_vault_copy_does_not_serve(self):
        from team_relay import commands
        self.personal.add(NAME, VALUES)
        self.relay.rows[CRED] = {"name": CRED, "cid": CID, "incarnation": 1, "revision": 1, "state": "serving"}
        client = mock.Mock(admin=lambda action, args=None: self.relay.admin(action, args or {}))
        asked = []
        with mock.patch.object(commands, "_admin_client", return_value=client),                 mock.patch.object(move_warning, "local_homes", return_value=self.homes),                 mock.patch.object(move_warning, "prompt", return_value="warned; Type DELETE ANYWAY to continue: "):
            self.assertEqual(commands.relay_delete(CRED, lambda text: asked.append(text) or CRED), 1)
            self.assertIn(CRED, self.relay.rows)
            self.assertEqual(commands.relay_delete(CRED, lambda text: asked.append(text) or "DELETE ANYWAY"), 0)
        self.assertNotIn(CRED, self.relay.rows)
        self.assertEqual(asked[0], "warned; Type DELETE ANYWAY to continue: ")


class PageRelayDelete(Case):
    def test_the_pages_relay_delete_is_refused_with_a_code_until_delete_anyway_is_confirmed(self):
        from admin_page import codes, forms, operations
        self.relay.rows[CRED] = {"name": CRED, "cid": CID, "incarnation": 1, "revision": 1, "state": "serving"}
        page = operations.Operations.__new__(operations.Operations)
        page.team_ops = None
        page.client = lambda: mock.Mock(admin=lambda action, args=None: self.relay.admin(action, args or {}))
        values = {"credential": CRED, "cid": CID, "incarnation": 1, "revision": 1, "grants": []}
        self.assertIn("confirmation", {f.name for f in forms.action("relay-delete").fields})
        self.assertIn("other-copy-not-serving", codes.REGISTRY)
        with mock.patch.object(move_warning, "local_homes", return_value=self.homes),                 mock.patch.object(move_warning, "prompt", return_value="warned") as prompt:
            with self.assertRaises(codes.Refused) as refused:
                page.run("relay-delete", values, {"administrator": True})
            self.assertEqual(refused.exception.code, "other-copy-not-serving")
            prompt.assert_called_once_with(self.homes, "relay", CRED)
            self.assertIn(CRED, self.relay.rows)
            answer = page.run("relay-delete", {**values, "confirmation": "DELETE ANYWAY"}, {"administrator": True})
        self.assertEqual(answer, {"result": "changed"})
        self.assertNotIn(CRED, self.relay.rows)


class Preview(Case):
    def test_a_delete_request_a_move_wrote_names_the_move_and_its_new_copy(self):
        import brain_secrets_relay
        from admin_page import inventory, preview
        self.team.admin = False
        _source, operation = self.at("retire-committed", kind="to-personal", request_id=RID)
        record = self.homes.operations.read(operation)
        cid = record["source"]["cid"]
        found = preview._move_line(self.ops(), cid)
        self.assertEqual(found, {"operation": operation, "home": "personal", "name": NAME})
        self.assertIsNone(preview._move_line(self.ops(), "c-another"))
        self.homes.operations.write({**record, "stage": "dropped"})
        self.assertIsNone(preview._move_line(self.ops(), cid))
        shown = {"id": RID, "action": "delete", "name": NAME, "cid": cid, "home": "team", "by": "bob/c1",
                 "created_at": "t", "expires_at": "t", "stale": None, "error": None, "rows": [], "lost": [],
                 "note": None, "templates": [], "register": None, "delete": {"retire": cid, "objects": [], "indexes": [], "move": found}}
        lines = brain_secrets_relay._preview_lines(shown)
        self.assertIn(f"This delete request was written by move {operation}; its new copy is personal/{NAME}.", lines)
        page = inventory._preview({**shown, "request_hash": "a" * 64})
        self.assertEqual(page["delete"]["move"], found)


class Sources(MoveCase):
    def test_an_unverified_relay_destination_keeps_the_source_and_a_drop_deletes_it_by_condition(self):
        source = self.personal.add(NAME, VALUES)
        self.relay.test_passes = False
        result = move.to_relay(self.homes, NAME, CRED, private=False)
        self.assertEqual(result.stage, "copied")
        self.assertIn("the source is kept", result.message)
        self.assertEqual(move.drop(result.operation, self.homes).stage, "dropped")
        delete = next(a for action, a in self.relay.calls if action == "delete")
        self.assertEqual(delete["condition"], {"cid": CID, "incarnation": 1, "revision": 1})
        self.assertNotIn(CRED, self.relay.rows)
        self.assertTrue(delete_ops.live(self.personal.policy, source))
        self.assertEqual(self.homes.operations.open(), [])

    def test_only_a_team_to_personal_move_carries_the_privacy_note(self):
        self.personal.add(NAME, VALUES)
        there = move.to_team(self.homes, NAME)
        self.team.add("shared", VALUES)
        back = move.to_personal(self.homes, "shared")
        self.assertIn(move.PRIVACY_NOTE, back.message)
        rotate = {o["operation"]: o["rotate"] for o in self.ops()}
        self.assertEqual((rotate[there.operation], rotate[back.operation]), (False, True))
        self.assertNotIn(move.PRIVACY_NOTE, there.message)


class OffTheRelay(MoveCase):
    def test_a_move_off_the_relay_finishes_with_the_row_untouched(self):
        self.relay.rows[CRED] = {"name": CRED, "cid": CID, "incarnation": 2, "revision": 4, "state": "serving"}
        self.homes.test = lambda home, name: True
        result = move.to_personal(self.homes, CRED, source="relay", values=VALUES)
        self.assertEqual(result.stage, "finished")
        self.assertEqual(self.relay.rows[CRED]["revision"], 4)
        self.assertNotIn("delete", [action for action, _a in self.relay.calls])

    def test_a_members_copy_to_the_team_is_one_register_request_until_approved(self):
        self.team.admin = False
        source = self.personal.add(NAME, VALUES)
        made, approved = [], []
        with mock.patch.object(request, "make", side_effect=lambda store, action, payload, **k: made.append(
                (action, payload, k["values"])) or "requests/00000000000000cc.request.json"), \
                mock.patch.object(request, "_existing", side_effect=lambda store, rid: [] if approved else [rid]), \
                mock.patch.object(request, "team_applied", return_value={"00000000000000cc"}):
            first = move.to_team(self.homes, NAME)
            self.assertEqual(first.stage, "copied")
            self.assertEqual(made, [("register", {"name": NAME, "kind": "static"}, VALUES)])
            self.assertEqual(move.resume(first.operation, self.homes).stage, "copied")  # waits; no second request
            self.team.add(NAME, VALUES)  # the administrator's approval commit
            approved.append(True)
            done = move.resume(first.operation, self.homes)
        self.assertEqual((done.stage, len(made)), ("finished", 1))
        self.assertTrue(delete_ops.live(self.personal.policy, source))
        self.assertEqual(self.team.writes, 0)  # the member never wrote the team vault itself


if __name__ == "__main__":
    unittest.main()
