"""Stage 4 review round 4, packet V, fixes V1 to V10 and L13 (FIXES-round4.md "After the paper check" and
PAPER-CHECK-round4.md; findings M1, M2, L4 to L11, L13): the automated recovery narrowed.

Automation repairs only what a rebuild of a version folder or a private Python folder repairs; every other
state is a final by-hand row of the recovery table naming the exact path and the one thing to do. The rule
added by the paper check: every final row's test carries out the printed step literally on the fixture (copies
the file, runs the icacls line, writes the JSON, removes the folder) and then asserts that
start.py cli brain_secrets --version exits 0 (assertStarts). One test per row added or changed here
(RowTest.test_row_<key>); the static test checks that the union of the rounds' row tests covers the whole
table, that no refusal text outside the table reaches these paths (manifest.py, layout.py, tools.py and prune.py
listed too), and that start.py is under 800 lines.

Since review round 6 (Y3) the row tests run on the real installed root of tests/real_root.py: real children for
the refusal, the step and the start, the checkout's first.py as a child with its prompts on stdin, nothing of
start.py replaced. Every test here failed on the code before the fixes: the rows did not exist, manifest.verify
carried its own repair, the aside folder aged by mtime, the repair was decided before the lock, first.py took the
URL from the failing layout.json, and admit_tools lived in start.py."""
from __future__ import annotations

import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import json
import os
import re
import shutil
import subprocess
import sys
import time
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import test_install_4b_unit as fixtures  # noqa: E402  (temporary folders)
import test_r3_t_recovery as round3  # noqa: E402  (table_text, the round 3 row tests)
import real_root  # noqa: E402  (the real installed root of round 6, Y3)
import agent_update  # noqa: E402
from install import first, layout, manifest, migrate, prune, recovery, rollback, source, start, switch, tools, tray_steps  # noqa: E402

ENTRY = real_root.ENTRY
URL = round3.URL
PLANTED = "https://evil.example.com/other/brain.git"
LISTED = round3.LISTED + [SCRIPTS / "install" / name for name in ("manifest.py", "layout.py", "tools.py", "prune.py")]
NEW_ROWS = ("autostart-pending", "current-json-absent", "layout-unproven", "no-sign-in-folder", "origin-url-bad",
            "repair-journal-left", "rights-outside", "verifies-not-starting", "version-exists", "version-exists-previous")
table_repairs = real_root.table_repairs


class StaticTest(unittest.TestCase):
    """T6 carried on: the table owns every text, every row has a test, start.py is under 800 lines."""

    def test_no_literal_repair_outside_the_table_in_the_listed_files(self):
        for path in LISTED:
            outside, table = round3.table_text(path)
            lines = [line for line in outside.splitlines() if "Repair:" in line]
            self.assertEqual(lines, [], f"{path.name} writes a repair of its own")

    def test_every_row_has_a_test_in_round_3_or_here(self):
        import test_r4_w_migrate as round4_w  # noqa: E402  (here, not at the top: that file imports this one)
        import test_r5_x_fixes as round5  # noqa: E402
        import test_r6_y_fixes as round6  # noqa: E402
        import test_r7_z_fixes as round7  # noqa: E402
        classes = (round3.RowTest, RowTest, round4_w.RowTest, round5.RowTest, round6.RowTest, round7.RowTest)
        tested = {name[len("test_row_"):].replace("_", "-") for cls in classes for name in dir(cls) if name.startswith("test_row_")}
        self.assertEqual(tested, set(recovery.rows(start)))
        for key in NEW_ROWS:
            self.assertIn(key, recovery.rows(start), key)
            self.assertTrue(hasattr(RowTest, "test_row_" + key.replace("-", "_")) or key == "rights-outside", key)
        self.assertEqual(list(recovery.rows(start)), sorted(recovery.rows(start)))

    def test_final_rows_are_by_hand_and_name_their_step(self):
        for key in ("current-json-absent", "no-sign-in-folder", "rights-outside", "verifies-not-starting", "version-exists"):
            row = recovery.rows(start)[key]
            self.assertTrue(row["final"], key)
            values = {name: "x" for name in re.findall(r"{(\w+)}", row["step"])}
            self.assertTrue(recovery.repair(key, start, **values).startswith("Repair: by hand: "), key)
        for key in ("layout-unproven", "repair-journal-left", "version-exists-previous", "origin-url-bad", "autostart-pending"):
            self.assertFalse(recovery.rows(start)[key]["final"], key)
        self.assertIn("repair-journal-left", start.RECOVERY, "printed before any boot: start.py's own data")

    def test_start_py_is_under_800_lines_and_admit_tools_moved_to_tools_py(self):
        for path in sorted((SCRIPTS / "install").glob("*.py")) + [SCRIPTS / "agent_update.py"]:
            self.assertLess(len(path.read_text("utf-8").splitlines()), 800, path.name)
        self.assertTrue((SCRIPTS / "install" / "tools.py").is_file())
        with mock.patch.object(tools, "admit", return_value={"tools": {}}) as admit:
            self.assertEqual(start.admit_tools(Path("C:/r"), environ={"PATH": ""}, tools={"git": "g"}), {"tools": {}})
        self.assertEqual(admit.call_args.args[1], start, "the running start.py is passed, as rollback.py receives it")
        self.assertNotIn("install/tools.py", start.BOOT_MODULES, "imported only after the version folder is verified")

    def test_manifest_problems_carry_path_and_kind_and_no_repair(self):
        folder = fixtures.temporary(self, "r4v-manifest-")
        (folder / "a.txt").write_text("a", "utf-8")
        manifest.write(folder)
        (folder / "a.txt").write_text("b", "utf-8")
        (folder / "extra.txt").write_text("x", "utf-8")
        problems = manifest.verify(folder)
        self.assertEqual([(p.path.name, p.kind) for p in problems], [("a.txt", manifest.CHANGED), ("extra.txt", manifest.EXTRA)])
        self.assertTrue(all(isinstance(p, str) and "Repair" not in p for p in problems))
        self.assertEqual(manifest.verify(folder / "none")[0].kind, manifest.ABSENT)
        (folder / manifest.NAME).write_text("{bad", "utf-8")
        self.assertEqual(manifest.verify(folder)[0].kind, manifest.MANIFEST_UNREADABLE)


class RowTest(real_root.RealRootCase):
    """One test per row added or changed in round 4: the state, the refusal naming the row alone, the printed
    step carried out literally, and a copy that starts; on the real root, with real children."""

    SHORT = "r4v"

    def status(self) -> str:
        done = self.start("status")
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    # -- V1: layout.json unproven -----------------------------------------------------------------------------
    def test_row_layout_unproven(self):
        layout_file = self.root / layout.LAYOUT
        layout_file.write_text(layout_file.read_text("utf-8").replace(self.URL, PLANTED), "utf-8")
        self.assertTrue(switch.layout_problems(self.root))
        self.assertTrue(all(p.path == layout_file for p in switch.layout_problems(self.root)))
        code, err = self.refusal(ENTRY)
        self.assertEqual(code, start.REFUSED)
        self.assertRowAlone(err, "layout-unproven")
        self.assertNotIn(" rollback", err, "a go-back would record the changed file: previous is no way out")
        code, err = self.refusal(["rollback"])  # the go-back itself refuses too, before anything is typed
        self.assertEqual(code, start.REFUSED)
        self.assertIn(recovery.repair("layout-unproven", start), err)
        self.assertEqual(self.current(), (self.second, self.first))
        with self.assertRaises(start.Refused) as caught:
            start.rollback(self.root, confirm=lambda shown: True, say=lambda line: None)
        self.assertIn(recovery.repair("layout-unproven", start), str(caught.exception))
        self.assertTrue(first.repair_needed(self.root), "first.py repairs it although previous verifies")
        code, out = self.run_first(answers=real_root.REPAIR_UNPROVEN)  # the step: first.py, the URL typed back
        self.assertEqual(code, 0, out)
        self.assertIn("Repaired", out)
        self.assertNotIn(PLANTED, out, "no URL is ever taken from the failing file")
        self.assertEqual(layout.paths(self.root).origin_url, self.URL)
        self.assertEqual(json.loads(layout_file.read_text("utf-8"))["vault_data"], str(self.root / "data"), "the constant places")
        self.assertEqual(switch.layout_problems(self.root), [], "the repair switch recorded it in ROOT-MANIFEST.json")
        self.assertEqual(start.verify(self.root), [])
        self.assertStarts()
        layout_file.unlink()  # missing: the same row, the same step
        code, err = self.refusal(ENTRY)
        self.assertRowAlone(err, "layout-unproven")
        code, out = self.run_first(answers=real_root.REPAIR_UNPROVEN)
        self.assertEqual(code, 0, out)
        self.assertEqual(layout.paths(self.root).origin_url, self.URL)
        self.assertStarts()
        (self.root / switch.ROOT_MANIFEST).write_text("{bad", "utf-8")  # the manifest unreadable: nothing is proved
        self.assertTrue(switch.layout_problems(self.root))
        code, err = self.refusal(ENTRY)
        self.assertRowAlone(err, "layout-unproven")
        with self.assertRaises(layout.LayoutError) as caught:
            layout_file.unlink()
            layout.paths(self.root)
        self.assertIn(recovery.repair("layout-unproven", start), str(caught.exception))

    def test_a_repair_with_a_wrong_url_typed_installs_nothing(self):
        (self.root / layout.LAYOUT).unlink()
        code, out = self.run_first(answers=("https://example.com/typed/wrong.git", "version"))
        self.assertEqual(code, first.REFUSED, out)
        self.assertIn("Nothing installed", out)
        self.assertNotIn("Fetching origin", out, "nothing is fetched")
        self.assertFalse((self.root / layout.LAYOUT).exists(), "the layout is written only once the URL is typed back")

    # -- V2: rights outside what a rebuild repairs --------------------------------------------------------------
    def test_a_rights_problem_inside_the_version_folder_is_the_rebuilds(self):
        inside = self.root / "versions" / self.second / "site-packages" / "six.py"
        done = subprocess.run(["icacls", str(inside), "/grant", "*S-1-5-32-545:(M)"], capture_output=True)
        self.assertEqual(done.returncode, 0, done.stdout)
        self.break_previous()
        problems = first.repair_needed(self.root)
        self.assertTrue(problems)
        self.assertEqual(rollback.outside_rights(self.root, start, problems), [])
        code, err = self.refusal(ENTRY)
        self.assertRowAlone(err, "no-copy-starts", why=f"{self.first} fails too, so nothing is there to go back to; ")
        code, out = self.run_first()  # the step: the rebuild repairs it
        self.assertEqual(code, 0, out)
        self.assertIn("Repaired", out)
        self.assertEqual(start.verify(self.root), [])
        self.assertStarts()

    def test_two_repairs_within_one_second_get_different_aside_names(self):
        self.make_partial(self.second)  # first: the copy takes longer than the second the names are taken in
        taken = switch._aside_name(self.root, self.second)
        (self.root / "versions" / taken).mkdir()
        again = switch._aside_name(self.root, self.second)
        self.assertNotEqual(again, taken)
        self.assertTrue(switch.ASIDE_NAME.match(again))
        self.assertEqual(prune.aside_stamp(again), prune.aside_stamp(taken) + 1)
        aside = switch.repair(self.root, self.second)
        self.assertNotEqual(aside, taken, "the rename finds its name free")
        self.assertGreaterEqual(prune.aside_stamp(aside), prune.aside_stamp(again))
        self.assertStarts()

    def test_the_repair_switch_reverts_when_the_new_copy_fails_verify(self):
        self.make_partial(self.second)
        checks = []

        def check():
            checks.append(json.loads((self.root / "current.json").read_text("utf-8")))
            return ["planted: it has changed"]
        with self.assertRaises(switch.SwitchError) as caught:
            switch.repair(self.root, self.second, check=check)
        self.assertIn("does not verify", str(caught.exception))
        self.assertEqual(checks, [{"current": self.second, "previous": self.first}], "checked once current.json was written")
        self.assertFalse((self.root / switch.JOURNAL).exists(), "reverted by the journal, whole")
        self.assertTrue((self.root / "versions" / f"{self.second}.partial").is_dir())
        self.assertFalse(any(switch.ASIDE in p.name for p in (self.root / "versions").iterdir()), "the failing copy is back")
        self.assertEqual(start.verify(self.root), [])
        self.assertStarts()

    # -- V3: a copy that verifies and does not start -----------------------------------------------------------
    def test_row_verifies_not_starting(self):
        prune.write_tray_state(self.root, self.second, pid=1)  # this tray runs 1.1.0; 1.0.0 never ran here
        said, logs = [], []
        clock = [1000.0]

        class Process:
            def poll(self):
                return None

            def terminate(self):
                pass

            def wait(self, timeout=None):
                return 0
        with mock.patch.object(switch, "autostart_problems", return_value=[]):
            done = agent_update.hand_over(self.root, [], log=logs.append, notify=said.append, launch=lambda r, a: Process(),
                                          stamp=lambda: None, clock=lambda: clock[0],
                                          sleep=lambda s: clock.__setitem__(0, clock[0] + s * 10))
        self.assertFalse(done)
        self.assertEqual(self.current(), (self.first, self.second))
        self.assertIn(recovery.repair("previous-never-ran", start), said[0])
        self.assertEqual(len(said), 2, said)
        from vault_agent_runtime import tray_log_path

        row = recovery.repair("verifies-not-starting", start, root=self.root, log=tray_log_path())
        self.assertIn(row, said[1])
        self.assertTrue(row.startswith("Repair: by hand: "))
        self.assertIn(str(tray_log_path()), row)
        self.assertNotIn(" rollback", said[1], "never the go-back that just failed")
        self.assertIn("did not start either", logs[-1])
        self.assertEqual(start.verify(self.root), [], "the copy verifies: no rebuild repairs it")
        self.push_version("1.2.0")  # the step: a corrected version pushed, then start.py install
        done = self.ok("install")
        self.assertEqual(self.current()[0].partition("-")[0], "1.2.0")
        self.assertStarts()

    def test_a_copy_that_does_not_verify_after_the_hand_over_gets_the_state_row(self):
        self.break_current_verify_only()
        row = agent_update.not_starting_row(self.root)
        self.assertEqual(row, recovery.repair("previous-verifies", start, previous=self.first,
                                              command=" ".join(agent_update.go_back_command(self.root))))

    # -- V4: a missing Python folder --------------------------------------------------------------------------
    def test_row_python_folder_bad(self):
        shutil.rmtree(self.python)
        problems = start.check_interpreter(self.root, self.second, executable=sys.executable,
                                           flags=types.SimpleNamespace(isolated=1, dont_write_bytecode=True), modules=["os"])
        self.assertEqual(len(problems), 1)
        self.assertEqual((problems[0].kind, problems[0].path), (manifest.ABSENT, self.python))
        self.assertNotIn("Repair:", problems[0], "the row for the state follows; no python.exe that is not there is named")
        self.assertTrue(first.repair_needed(self.root))
        code, out = self.run_first()  # the step: first.py copies the Python again (no python.exe is left to refuse with)
        self.assertEqual(code, 0, out)
        self.assertIn("Repaired", out)
        self.assertIn("Copying Python", out)
        self.assertEqual(manifest.verify(self.python), [])
        self.assertStarts()
        other = self.root / "python" / "3.12.0"  # previous on a Python of its own: go back first
        shutil.copytree(self.python, other, copy_function=shutil.copyfile)
        manifest.write(other)
        version = self.root / "versions" / self.first
        recorded = manifest.read(version)
        manifest.write(version, version="1.0.0", commit=recorded["commit"], python=other, start=version.joinpath(*start.VERSION_START))
        self.assertEqual(start.verify(self.root, name=self.first), [])
        shutil.rmtree(self.python)
        code, err = self.refusal(ENTRY, python=other / "python.exe")
        self.assertEqual(code, start.REFUSED)
        command = start.go_back_command(self.root, self.first)
        self.assertRowAlone(err, "previous-verifies", previous=self.first, command=command)
        self.assertIn(str(other / "python.exe"), command)
        self.assertEqual(first.repair_needed(self.root), [], "the go-back is the step, not first.py")
        done = self.ok("rollback", python=other / "python.exe", script=self.own_start(self.first))  # the printed step
        self.assertEqual(self.current(), (self.first, self.second))
        self.assertStarts()

    # -- V5: current.json absent, and a version folder in the way ----------------------------------------------
    def test_row_current_json_absent(self):
        (self.root / "current.json").unlink()
        content = first.current_json_to_write(self.root)
        self.assertEqual(json.loads(content), {"current": self.second, "previous": None}, "the copy whose start.py the root holds")
        with self.assertRaises(first.Refused) as caught:
            first.decide_repair(self.root, lambda text: None)
        line = recovery.repair("current-json-absent", start, root=self.root, content=content)
        self.assertIn(line, caught.exception.problems[0])
        self.assertTrue(line.startswith("Repair: by hand: "))
        self.assertEqual(" ".join(caught.exception.problems).count("Repair:"), 1)
        code, err = self.refusal(ENTRY)  # start.py's own pre-boot row for the state, unchanged
        self.assertRowAlone(err, "current-json-unreadable", root=self.root)
        code, out = self.run_first()  # first.py refuses with the row and installs nothing over the whole copy
        self.assertEqual(code, first.REFUSED, out)
        self.assertIn(line, out)
        printed = re.search(r"content: (\{.*?\}), then start again", line).group(1)  # the step: write what is printed
        (self.root / "current.json").write_text(printed, "utf-8")
        self.assertStarts()
        fresh = self.scratch("fresh")  # a .partial alone lets a first install run again
        (fresh / "versions" / "1.0.0-aaaaaaaaaaaa.partial").mkdir(parents=True)
        self.assertIsNone(first.current_json_to_write(fresh))
        with mock.patch.object(first, "repair_needed", return_value=[]):
            self.assertEqual(first.decide_repair(fresh, lambda text: None), [])
        (fresh / "versions" / f"1.0.0-aaaaaaaaaaaa{switch.ASIDE}20261206010203").mkdir()  # an aside folder counts for nothing
        self.assertIsNone(first.current_json_to_write(fresh))

    def test_row_version_exists(self):
        stale = self.make_version("1.2.0", "c" * 40)
        folder = self.root / "versions" / stale
        shutil.copytree(folder.with_name(f"{stale}.partial"), folder)
        with self.assertRaises(switch.SwitchError) as caught:
            switch.apply(self.root, stale)
        line = recovery.repair("version-exists", start, root=self.root, name=stale)
        self.assertIn(line, str(caught.exception))
        self.assertTrue(line.startswith("Repair: by hand: "))
        self.assertNotIn(" rollback", line, "removing it leaves nothing unnamed: it is neither current nor previous")
        command = re.search(r"\((rmdir .*?)\), then", line).group(1)
        self.step(command)  # the printed step, as printed
        self.assertFalse(folder.exists())
        switch.apply(self.root, stale)  # then install again
        self.assertEqual(self.current(), (stale, self.second))
        self.assertStarts()

    def test_row_version_exists_previous(self):
        self.make_partial(self.first, self.first)  # 1.0.0 installed, gone back from, installed again
        with self.assertRaises(switch.SwitchError) as caught:
            switch.apply(self.root, self.first)
        command = switch.go_back_command(self.root, self.first)
        self.assertEqual(command, start.go_back_command(self.root, self.first))
        line = recovery.repair("version-exists-previous", start, root=self.root, name=self.first, command=command)
        self.assertIn(line, str(caught.exception))
        self.assertEqual(str(caught.exception).count("Repair:"), 1)
        self.assertNotIn("rmdir", line, "removing previous by hand would leave previous naming nothing")
        self.assertTrue((self.root / "versions" / self.first).is_dir())
        done = self.ok("rollback", script=self.own_start(self.first))  # the printed step
        self.assertEqual(self.current(), (self.first, self.second))
        self.assertStarts()

    # -- V6, V7: the aside folder's age, the repair decided under the lock ------------------------------------
    def test_the_aside_folder_is_aged_from_the_stamp_in_its_name(self):
        old_stamp = time.strftime("%Y%m%d%H%M%S", time.localtime(time.time() - 15 * 86400))
        aged = self.root / "versions" / f"0.9.0-cccccccccccc{switch.ASIDE}{old_stamp}"
        aged.mkdir()  # a fresh mtime (the rename), an old stamp: removed
        fresh = self.root / "versions" / f"0.8.0-dddddddddddd{switch.ASIDE}{time.strftime('%Y%m%d%H%M%S')}"
        fresh.mkdir()
        month = time.time() - 30 * 86400
        os.utime(fresh, (month, month))  # an old mtime, a fresh stamp: kept
        unreadable = self.root / "python" / f"3.12.0{switch.ASIDE}notastamp0000"
        unreadable.mkdir()
        os.utime(unreadable, (month, month))
        planned = prune.plan(self.root)
        self.assertIn(aged, planned)
        self.assertNotIn(fresh, planned)
        self.assertNotIn(unreadable, planned, "an unreadable stamp means kept")
        self.assertNotIn(unreadable, prune.plan(self.root, now=time.time() + 10 * prune.ASIDE_KEPT_SECONDS))
        self.assertIn(fresh, prune.plan(self.root, now=time.time() + prune.ASIDE_KEPT_SECONDS + 60))
        self.assertIsNone(prune.aside_stamp("1.0.0-aaaaaaaaaaaa.aside.2026120601"))
        self.assertAlmostEqual(prune.aside_stamp(aged.name), time.time() - 15 * 86400, delta=120)

    def test_the_repair_is_decided_under_the_lock_after_recover(self):
        from secret_store.errors import SecretStoreError
        from secret_store.repo import repo_lock

        order = []

        def recover(root, say):
            order.append("recover")

        def repair_needed(root, problems=None):  # round 5: decide_repair passes the verify lines in
            try:
                with repo_lock(root / start.LOCK, timeout=0.1):
                    order.append("unlocked")
            except SecretStoreError:
                order.append("repair_needed under the lock")
            return []
        with mock.patch.dict(os.environ, {"USERPROFILE": str(self.home)}), mock.patch.object(first, "recover_switch", recover), \
                mock.patch.object(first, "repair_needed", repair_needed), self.assertRaises(first.Refused) as caught:
            first.run(self.checkout, {}, first.build_parser().parse_args([]), say=lambda line: None)
        self.assertEqual(order, ["recover", "repair_needed under the lock"])
        self.assertIn(recovery.repair("copy-installed", start, root=self.root), caught.exception.problems[0])
        self.assertStarts()

    # -- V8: a repair's journal left, and nothing boots ----------------------------------------------------------
    def test_row_repair_journal_left(self):
        self.break_current()
        self.break_previous()
        self.make_partial(self.second)
        real_record = switch._record

        def record(root, journal, recorded):
            real_record(root, journal, recorded)
            if recorded == "aside":
                raise RuntimeError("power cut")
        with mock.patch.object(switch, "_record", record), mock.patch.object(switch, "_revert", side_effect=OSError("disk gone")):
            with self.assertRaises(switch.SwitchError) as caught:
                switch.repair(self.root, self.second)
        self.assertIn(recovery.repair("repair-journal-left", start), str(caught.exception), "the undo failed: first.py")
        self.assertNotIn("start.py agent", str(caught.exception))
        self.assertEqual(switch.journal_kind(self.root), "repair")
        with self.assertRaises(switch.SwitchError) as caught:
            switch.apply(self.root, "1.2.0-cccccccccccc")
        self.assertIn(recovery.repair("repair-journal-left", start), str(caught.exception), "a second switch names first.py too")
        code, err = self.refusal(ENTRY)  # nothing boots: the pre-boot row, read from the journal's kind
        self.assertEqual(code, start.REFUSED)
        self.assertRowAlone(err, "repair-journal-left")
        self.assertIn("first.py", err)
        code, out = self.run_first()  # the step: first.py recovers, then repairs
        self.assertEqual(code, 0, out)
        self.assertIn("reverted", out)
        self.assertIn("Repaired", out)
        self.assertFalse((self.root / switch.JOURNAL).exists())
        self.assertEqual(self.current(), (self.second, self.first))
        self.assertEqual(start.verify(self.root), [])
        self.assertStarts()

    def test_an_install_journal_left_keeps_its_own_row(self):
        third = self.make_version("1.2.0", "c" * 40)
        real_record = switch._record

        def record(root, journal, recorded):
            real_record(root, journal, recorded)
            if recorded == "start":
                raise RuntimeError("power cut")
        with mock.patch.object(switch, "_record", record), mock.patch.object(switch, "_revert", side_effect=OSError("disk gone")):
            with self.assertRaises(switch.SwitchError) as caught:
                switch.apply(self.root, third)
        self.assertIn(recovery.repair("switch-undo-failed", start, root=self.root), str(caught.exception))
        self.assertEqual(switch.journal_kind(self.root), "install")

    # -- V9: a failing autostart during a repair ---------------------------------------------------------------
    def test_row_autostart_pending(self):
        self.make_partial(self.second)
        with mock.patch.object(switch, "AUTOSTART", side_effect=RuntimeError("PowerShell refused")):
            aside = switch.repair(self.root, self.second)
        self.assertTrue(aside and switch.ASIDE in aside, "the repair went on")
        self.assertTrue(switch.autostart_pending(self.root))
        self.assertEqual(json.loads((self.root / switch.AUTOSTART_PENDING).read_text("utf-8"))["version"], self.second)
        self.assertEqual(self.current(), (self.second, self.first))
        self.assertEqual(start.verify(self.root), [])
        text = self.status()
        self.assertIn(recovery.repair("autostart-pending", start, root=self.root), text)
        self.assertEqual(text.count("Repair:"), 1)
        (self.root / "autostart-record.json").unlink()
        done = self.start("install")  # the step: an entry that retries it (install; agent and the tray do too)
        self.assertEqual(done.returncode, start.UNCHANGED, done.stdout + done.stderr)
        self.assertFalse(switch.autostart_pending(self.root))
        self.assertEqual(self.autostart_record()["target"], str(self.python / "pythonw.exe"), "registered for the current copy")
        self.assertStarts()

    def test_an_install_whose_autostart_fails_is_still_undone_whole(self):
        third = self.make_version("1.2.0", "c" * 40)
        with mock.patch.object(switch, "AUTOSTART", side_effect=RuntimeError("PowerShell refused")):
            with self.assertRaises(switch.SwitchError):
                switch.apply(self.root, third)
        self.assertEqual(self.current(), (self.second, self.first))
        self.assertTrue((self.root / "versions" / f"{third}.partial").is_dir())
        marker = json.loads((self.root / switch.AUTOSTART_PENDING).read_text("utf-8"))  # the revert's own marker (T4)
        self.assertEqual(marker["version"], self.second, "re-registered for the copy still current, retried later")
        self.assertStarts()

    def test_repaired_names_the_one_time_tray_command_when_the_marker_is_pending(self):
        self.make_partial(self.second)
        said = []
        with mock.patch.object(switch, "AUTOSTART", side_effect=RuntimeError("PowerShell refused")), \
                mock.patch.object(migrate, "stop_tray"), mock.patch.object(migrate, "start_tray", return_value="ok"):
            self.assertEqual(tray_steps.repair_switch(self.root, self.second, check=lambda: [], ask=lambda p: "", say=said.append), 0)
        text = "\n".join(said)
        self.assertIn("Repaired", text)
        self.assertIn(f"{self.python / 'pythonw.exe'} -I -B {self.root / 'start.py'} tray", text)
        self.assertNotIn("Repair:", text)

    # -- V10: the texts, boots but fails verify, an older build as previous ----------------------------------------
    def test_a_copy_that_boots_but_fails_verify_prints_the_row_alone(self):
        self.break_current_verify_only()
        code, err = self.refusal(ENTRY)
        self.assertEqual(code, start.REFUSED)
        command = start.go_back_command(self.root, self.first)
        self.assertRowAlone(err, "previous-verifies", previous=self.first, command=command)
        self.assertNotIn("go back to the previous copy, or install", err, "manifest.py's own text is gone")
        self.break_previous()
        code, err = self.refusal(ENTRY)
        self.assertRowAlone(err, "no-copy-starts", why=f"{self.first} fails too, so nothing is there to go back to; ")

    def test_row_origin_url_bad(self):
        for bad in ("ftp://x", "-c=x", "ext::sh", " https://x.git", ""):
            with self.assertRaises(layout.LayoutError) as caught:
                layout.check_url(bad)
            self.assertIn(recovery.repair("origin-url-bad", start), str(caught.exception))
            self.assertEqual(str(caught.exception).count("Repair:"), 1)
        self.assertEqual(layout.check_url(URL), URL)
        fresh = self.scratch("fresh-profile")  # no root yet: first.py refuses the URL before anything is built
        shutil.copy(self.home / ".gitconfig", fresh / ".gitconfig")
        code, out = self.run_first("--origin", "ftp://x", answers=(), home=fresh)
        self.assertEqual(code, first.REFUSED, out)
        self.assertRowAlone(out, "origin-url-bad")
        self.assertFalse((fresh.joinpath(*layout.ROOT_PARTS) / "python").is_dir() and
                         any((fresh.joinpath(*layout.ROOT_PARTS) / "python").iterdir()), "nothing was copied")
        self.assertStarts()  # the step, first.py with an https address, is the template's own first install

    def test_row_no_sign_in_folder(self):
        with self.assertRaises(layout.LayoutError) as caught:
            layout.root({"USERPROFILE": "relative\\folder"})
        line = recovery.repair("no-sign-in-folder", start)
        self.assertIn(line, str(caught.exception))
        self.assertTrue(line.startswith("Repair: by hand: "))
        code, err = self.refusal(ENTRY, USERPROFILE="relative\\folder")
        self.assertEqual(code, start.REFUSED)
        self.assertRowAlone(err, "no-sign-in-folder")
        self.assertStarts()  # the step: a normal sign-in, USERPROFILE the profile folder again

    def test_layout_paths_names_the_row_once_installed(self):
        (self.root / layout.LAYOUT).write_text(json.dumps({"origin_url": URL, "refspec": "x"}), "utf-8")
        with self.assertRaises(layout.LayoutError) as caught:
            layout.paths(self.root)
        self.assertIn("refspec", str(caught.exception))
        self.assertIn(recovery.repair("layout-unproven", start), str(caught.exception))
        self.assertEqual(str(caught.exception).count("Repair:"), 1)
        (self.root / layout.LAYOUT).write_text(json.dumps({"origin_url": "ftp://x", "refspec": layout.REFSPEC}), "utf-8")
        with self.assertRaises(layout.LayoutError) as caught:
            layout.paths(self.root)
        self.assertEqual(str(caught.exception).count("Repair:"), 1, "one row, not origin-url-bad as well")
        fresh = self.scratch("not-installed")
        with self.assertRaises(layout.NotInstalled):
            layout.paths(fresh)

    def make_older_build(self, version: str, commit: str) -> str:
        """A copy as an older build left it: switch.py without kind repair, start.py without RECOVERY (the names
        round 3 added), its ledger and manifest recorded over the changed files, compiled again."""
        name = self.make_version(version, commit)
        partial = self.root / "versions" / f"{name}.partial"
        install_folder = partial / "skill" / "scripts" / "install"
        old_switch = (install_folder / "switch.py").read_text("utf-8").replace('KINDS = ("install", "repair", "rollback")',
                                                                               'KINDS = ("install", "rollback")')
        self.assertNotEqual(old_switch, (install_folder / "switch.py").read_text("utf-8"))
        (install_folder / "switch.py").write_text(old_switch, "utf-8", newline="\n")
        old_start = (install_folder / "start.py").read_text("utf-8").replace("RECOVERY: dict[str, dict] = {", "RECOVERY_OLD: dict[str, dict] = {")
        old_start = old_start.replace("row = RECOVERY[key]", "row = RECOVERY_OLD[key]")
        self.assertNotIn("RECOVERY: dict", old_start)
        (install_folder / "start.py").write_text(old_start, "utf-8", newline="\n")
        ledger = {"fingerprint": source.fingerprint(partial / "skill"), "version": version}
        (partial / "skill" / "VERSION-LEDGER.json").write_text(json.dumps(ledger), "utf-8", newline="\n")
        manifest.compile(partial, self.python / "python.exe")
        manifest.write(partial, version=version, commit=commit, python=self.python, start=partial.joinpath(*start.VERSION_START))
        return name

    def test_an_older_build_as_previous_is_gone_back_to_by_its_own_start(self):
        older = self.make_older_build("1.2.0", "c" * 40)
        switch.apply(self.root, older)
        newest = self.make_version("1.3.0", "d" * 40)
        switch.apply(self.root, newest)
        self.assertEqual(self.current(), (newest, older))
        self.assertEqual(start.verify(self.root), [])
        self.assertEqual(start.verify(self.root, name=older), [])
        (self.root / "versions" / newest / "site-packages" / "six.py").write_text("# changed\n", "utf-8")
        code, err = self.refusal(ENTRY)
        command = start.go_back_command(self.root, older)
        self.assertRowAlone(err, "previous-verifies", previous=older, command=command)
        self.assertIn(str(self.own_start(older)), command)
        done = self.ok("rollback", script=self.own_start(older))  # the older start.py, as printed
        self.assertEqual(self.current(), (older, newest))
        self.assertStarts()
        journal = {"files": {}, "format": 1, "from": older, "kind": "repair", "steps": ["backup"], "to": older}
        (self.root / switch.JOURNAL).write_text(json.dumps(journal), "utf-8")  # a repair's journal met by the older switch.py
        code, err = self.refusal(ENTRY)  # the older build's own start.py, run by the root: it refuses by hand
        self.assertEqual(code, start.REFUSED)
        self.assertIn("its kind is 'repair'", err)
        self.assertIn(recovery.repair("journal-refused", start), err, "the older build refuses by hand, acting on nothing")
        self.assertTrue((self.root / switch.JOURNAL).exists())


if __name__ == "__main__":
    unittest.main()
