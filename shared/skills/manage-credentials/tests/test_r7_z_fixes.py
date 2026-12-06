"""Stage 4 review round 7, packet Z, fixes Z1 to Z9 (FIXES-round7.md "After the paper check" and
PAPER-CHECK-round7.md; findings M1 and L2 to L10 of REVIEW-round6.md).

Z1 (M1, L7): once migration.json holds `launched` the migration is over: first.py reads and proves no old place, calls
neither migrate.plan, check_places nor move, only names PORTABLE_VAULT_PATH, writes config\\layout.json from the typed
URL and the constant places before the fetch, and runs migrate.finish(again=True) after the switch; with no journal at
all, files in data\\ or a clone in clones\\ refuse a first install with layout-before-data, whatever else exists. Z2
(L2): start.py install makes the mirror again when it is gone; mirror-bad's step ends with start.py install. Z3 (L3):
begin writes built: [], U1's drop resets it, a journal without the key reads as []. Z4 (L4): the row tests of
current-json-no-copy, layout-before-data, move-places-differ and root-acl-failed carry out their printed step through
first.py or start.py on the real root (they moved here from rounds 4 and 6); root-acl-failed's state is made without
elevation with an OWNER RIGHTS entry, and its two elevated lines are the owner's, once by hand. Z5 (L5): above the
profile folder the owner row prints takeown /A alone. Z6 (L6): layout-before-data's step says how the saved files go
back, a saved clone replacing its folder whole. Z7 (L8): the self-check with no current.json uses the constant data
place, never the layout; the tools read no layout before an install either. Z8 (L9): the fixture sweeps old
<short>-<hex> roots and never the wheelhouse; finish looks the stop_tray stand-in up when it runs. Z9 (L10): a refusal
after a wheelhouse install names CREDENTIAL_WHEELHOUSE.

Every test here failed on the code before the fixes, except the row test of root-acl-failed, whose refusal first.py
printed the same way before: the static test of Z4 is the one that failed for it, since the test of round 6 set the
list in this process (acl.protect) instead of running first.py. The elevated lines of that row cannot run here (the
test runs as the owner without elevation): they are asserted as text and the owner runs them once by hand."""
from __future__ import annotations

import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import inspect
import json
import os
import re
import shutil
import subprocess
import sys
import time
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import test_install_4b_unit as fixtures  # noqa: E402  (temporary folders)
import test_r3_t_recovery as round3  # noqa: E402
import test_r4_v_recovery as round4  # noqa: E402
import test_r4_w_migrate as round4_w  # noqa: E402
import test_r5_x_fixes as round5  # noqa: E402
import test_r6_y_fixes as round6  # noqa: E402
import real_root  # noqa: E402  (the real installed root, Y3)
from admin_page import proof  # noqa: E402
from install import deps, first, layout, migrate, recovery, rollback, start, switch  # noqa: E402

ENTRY = real_root.ENTRY
WINDOWS = real_root.WINDOWS
VAULT = b"ciphertext, never read here"
OWNER_RIGHTS = f"*{proof.OWNER_RIGHTS}"
CHANGED = [SCRIPTS / "install" / name for name in ("first.py", "migrate.py", "rollback.py", "recovery.py", "deps.py", "mirror.py",
                                                    "layout.py")]
CHANGED += [HERE / "real_root.py", Path(__file__)]
MOVED = ("current-json-no-copy", "layout-before-data", "mirror-bad", "move-places-differ", "root-acl-failed")
# What a row test moved here may not do in place of the printed step (Z4): make its state with the move's own calls or on
# a scratch root, set the root's list itself, or decide in this process what the child first.py prints.
UNPRINTED = re.compile(r"migrate\.(begin|move|plan|finish|check_places)\(|acl\.protect\(|self\.scratch\(|self\.decide\(|"
                       r"first\.decide_repair\(|first\.old_places\(")


def row_classes() -> tuple:
    return round3.RowTest, round4.RowTest, round4_w.RowTest, round5.RowTest, round6.RowTest, RowTest


class StaticTest(unittest.TestCase):
    """The table owns every text, every row has one test, the moved row tests are literal, the files stay under 800
    lines, and the units of Z2, Z3, Z5 to Z9."""

    def test_every_row_has_a_test_in_rounds_3_to_7_and_the_moved_ones_are_here_alone(self):
        tested = {name[len("test_row_"):].replace("_", "-") for cls in row_classes() for name in dir(cls) if name.startswith("test_row_")}
        self.assertEqual(tested, set(recovery.rows(start)))
        for key in MOVED:
            name = "test_row_" + key.replace("-", "_")
            self.assertEqual([cls.__module__ for cls in row_classes() if name in cls.__dict__], [__name__], key)

    def test_z4_the_moved_row_tests_carry_out_the_printed_step_through_first_py_or_start_py(self):
        for key in MOVED:
            name = "test_row_" + key.replace("-", "_")
            found = [cls for cls in row_classes() if name in cls.__dict__]
            self.assertEqual(len(found), 1, key)
            source = inspect.getsource(found[0].__dict__[name])
            self.assertIsNone(UNPRINTED.search(source), f"{key}: {UNPRINTED.search(source) and UNPRINTED.search(source).group(0)}")
            self.assertTrue("self.run_first(" in source or "self.start(" in source, f"{key}: the step runs as a child")

    def test_the_files_stay_under_800_lines_without_an_em_dash_or_the_word(self):
        for path in CHANGED:
            text = path.read_text("utf-8")
            self.assertLess(len(text.splitlines()), 800, path.name)
            self.assertNotIn("\u2014", text, path.name)
            self.assertNotIn("sta" + "ff", text.lower(), path.name)

    # -- Z2: mirror-bad ends with start.py install ------------------------------------------------------------------------
    def test_z2_the_mirror_bad_step_ends_with_start_py_install(self):
        row = recovery.rows(start)["mirror-bad"]
        # Round 8, AA2: the ending is the table's default unless the caller gives one (first.py does); start.py install stays
        self.assertTrue(row["step"].endswith("then {ending}"), row["step"])
        self.assertEqual(row["defaults"]["ending"], "{root}\\start.py install")
        line = recovery.repair("mirror-bad", start, mirror=Path("C:/r/mirror/brain.git"), root=Path("C:/r"))
        self.assertEqual(line, 'Repair: by hand: remove it (rmdir /s /q "C:\\r\\mirror\\brain.git"), then C:\\r\\start.py install')
        self.assertNotIn("first.py", row["step"])

    # -- Z3: built is written by begin, reset by the drop, read as [] when missing ----------------------------------------
    def test_z3_begin_writes_built_the_drop_resets_it_and_a_missing_key_reads_as_empty(self):
        root = fixtures.temporary(self, "r7z-built-")
        plan_ = migrate.Plan(root=root, brain_root=root / "brain", origin_url=round3.URL, old={"personal_clone": root / "a"}, new={})
        migrate.begin(plan_, say=lambda line: None)
        self.assertEqual(migrate.journal(root)["built"], [], "a new journal holds built: []")
        migrate.note(root, built=["personal_clone"])
        migrate.record(root, "shown")
        plan_.old["personal_clone"] = root / "b"
        said = []
        migrate.begin(plan_, say=said.append)  # U1's drop: before `layout`, the places configured now win
        self.assertEqual(len(said), 1, said)
        self.assertEqual((migrate.journal(root)["steps"], migrate.journal(root)["built"]), ([], []))
        layout.write(root, round3.URL)
        old = root / "old" / "brain-secrets"
        (old / ".git").mkdir(parents=True)
        clone = layout.paths(root).personal_clone
        journal = {"steps": ["shown", "checked", "config", "personal"], "old": {"personal_clone": str(old)}}
        (root / migrate.JOURNAL).write_text(json.dumps(journal), "utf-8")
        self.assertEqual(rollback.moved_absent(root), [], "a journal without the key: nothing built, nothing absent")
        (root / migrate.JOURNAL).write_text(json.dumps({**journal, "built": ["personal_clone"]}), "utf-8")
        self.assertEqual([problem.path for problem in rollback.moved_absent(root)], [clone], "the record decides")

    # -- Z5: above the profile folder, takeown alone ----------------------------------------------------------------------
    def test_z5_above_the_profile_folder_the_owner_row_prints_takeown_alone(self):
        root = Path("C:/") / "Users" / "someone" / ".portable-ai-brain" / "vault"
        sid = "S-1-5-21-9-9-9-1001"
        for above in (Path(r"C:\Users"), Path("C:/")):
            self.assertTrue(rollback.above_profile(above, root), above)
            command = rollback.owner_command(above, root, sid=sid)
            self.assertEqual(command, f'from an elevated prompt: takeown /F "{above}" /A')
            row = recovery.repair("rights-owner", start, path=above, command=command)
            self.assertNotIn("/grant", row)
            self.assertNotIn(sid, row, "the owner's account gains nothing on a folder shared with other accounts")
        profile = root.parent.parent
        for below in (profile, root.parent, root, root / "versions"):
            self.assertFalse(rollback.above_profile(below, root), below)
            self.assertIn(f'icacls "{below}" /grant *{sid}:(OI)(CI)F', rollback.owner_command(below, root, sid=sid))
        self.assertFalse(rollback.above_profile(Path(r"C:\Users"), None), "without a root nothing is above the profile")

    # -- Z6: the saved files go back -------------------------------------------------------------------------------------
    def test_z6_layout_before_data_says_how_the_saved_files_go_back(self):
        self.assertEqual(migrate.held_values([]), {"kept": "", "back": ""})
        values = migrate.held_values(["data\\ (credentials.vault)", "clones\\ (brain-secrets)"])
        self.assertIn("copy what you want out of data\\ (credentials.vault) and clones\\ (brain-secrets)", values["kept"])
        line = recovery.repair("layout-before-data", start, path=Path("C:/r/config/layout.json"), **values)
        self.assertIn("then quit the Vault tray, copy the saved files back into the named folders", line)
        self.assertIn("a saved clone replaces its folder whole", line)
        self.assertTrue(line.endswith("and start again"), line)
        plain = recovery.repair("layout-before-data", start, path=Path("C:/r/config/layout.json"), **migrate.held_values([]))
        self.assertTrue(plain.endswith("copies the data again"), "nothing held: nothing to copy back")
        self.assertIn("{back}", recovery.rows(start)["layout-before-data"]["step"])

    # -- Z7: the self-check's vault with no current.json -------------------------------------------------------------------
    def test_z7_the_self_check_vault_with_no_current_json_is_the_constant_place(self):
        root = fixtures.temporary(self, "r7z-self-check-")
        constant = str(root / "data" / "credentials.vault")
        self.assertEqual(rollback.self_check_vault(root), constant)
        (root / layout.LAYOUT).parent.mkdir()
        (root / layout.LAYOUT).write_text("{bad", "utf-8")
        self.assertEqual(rollback.self_check_vault(root), constant, "an unreadable layout.json in a root not installed decides nothing")
        (root / layout.CURRENT).write_text(json.dumps({"current": "1.0.0-" + "a" * 12}), "utf-8")
        self.assertIsNone(rollback.self_check_vault(root), "installed and unproven: default_vault_path refuses with its row")
        layout.write(root, round3.URL, vault_data=root / "elsewhere")
        self.assertEqual(rollback.self_check_vault(root), str(root / "elsewhere" / "credentials.vault"))
        self.assertIsNone(rollback.self_check_vault(None))
        (root / layout.CURRENT).unlink()
        self.assertEqual(layout.paths(root).vault_data, root / "elsewhere", "readable before an install: followed, as before")
        for wrong in ("{bad", json.dumps({"origin_url": round3.URL, "refspec": "+refs/*:refs/*"})):
            (root / layout.LAYOUT).write_text(wrong, "utf-8")
            with self.assertRaises(layout.NotInstalled):  # the one rule, in layout.paths: every reader follows it
                layout.paths(root)
            self.assertEqual(rollback.self_check_vault(root), constant)
        (root / layout.CURRENT).write_text(json.dumps({"current": "1.0.0-" + "a" * 12}), "utf-8")
        with self.assertRaises(layout.LayoutError) as caught:
            layout.paths(root)
        self.assertNotIsInstance(caught.exception, layout.NotInstalled, "installed: layout-unproven, as before")
        self.assertIn(recovery.repair("layout-unproven", start), str(caught.exception))

    # -- Z8: the sweep, and the stand-in reaches finish -------------------------------------------------------------------
    def test_z8_the_sweep_removes_old_module_roots_and_never_the_wheelhouse(self):
        folder = fixtures.temporary(self, "r7z-sweep-")
        old, fresh = folder / "r6y-ab12", folder / "r7z-cd34"
        wheelhouse, partial = folder / "wheelhouse", folder / "wheelhouse.4321"
        for item in (old, fresh, wheelhouse, partial):
            item.mkdir()
            (item / "kept.txt").write_text("x", "utf-8")
        ago = time.time() - 2 * real_root.SWEEP_SECONDS
        for item in (old, wheelhouse, partial):
            os.utime(item, (ago, ago))
        self.assertEqual(real_root.sweep_old_roots(folder), [old])
        self.assertFalse(old.exists())
        for item in (fresh, wheelhouse, partial):
            self.assertTrue((item / "kept.txt").is_file(), item.name)
        self.assertEqual(real_root.sweep_old_roots(folder / "none"), [])
        self.assertIn("sweep_old_roots(folder)", inspect.getsource(real_root.RealRootCase.setUpClass))

    def test_z8_finish_uses_the_stand_in_set_on_migrate_for_stop_tray(self):
        root = fixtures.temporary(self, "r7z-finish-")
        old = root / "old"
        old.mkdir()
        (root / "data").mkdir()
        (root / migrate.JOURNAL).write_text(json.dumps({"steps": list(migrate.BEFORE), "old": {"vault_data": str(old)},
                                                        "new": {"vault_data": str(root / "data")}}), "utf-8")
        (root / layout.CURRENT).write_text(json.dumps({"current": "1.0.0-" + "a" * 12}), "utf-8")
        self.assertIsNone(inspect.signature(migrate.finish).parameters["stop"].default)
        stops = []
        with mock.patch.object(migrate, "stop_tray", lambda r, **kw: stops.append(r)), \
                mock.patch.object(switch, "AUTOSTART", lambda r, name: None):
            migrate.finish(root, check=lambda: [], say=lambda line: None, ask=lambda prompt: "", pull=lambda r, say: None,
                           restart=lambda r, **kw: "ok", seconds=0.2)
        self.assertEqual(stops, [root], "the stand-in on the module is the one finish calls")
        self.assertIn("finished", migrate.journal(root)["steps"])

    # -- Z9: the refusal names the wheelhouse -----------------------------------------------------------------------------
    def test_z9_a_refusal_after_a_wheelhouse_install_names_the_variable(self):
        folder = fixtures.temporary(self, "r7z-wheels-")
        network = "check the network; a hash mismatch means the lock or the package index changed"
        self.assertEqual(deps.install_repair({}), network)
        with self.assertRaises(deps.Refused):  # round 8, AA5: a folder that is not there refuses, naming it (test_r8_aa_fixes.py)
            deps.install_repair({deps.WHEELHOUSE_VARIABLE: str(folder / "none")})
        line = deps.install_repair({deps.WHEELHOUSE_VARIABLE: str(folder)})
        self.assertIn(f"{deps.WHEELHOUSE_VARIABLE} is set, so pip read {folder} and no index", line)
        self.assertNotIn("network", line)
        self.assertEqual(deps.wheelhouse_folder({deps.WHEELHOUSE_VARIABLE: str(folder)}), str(folder))
        lock = folder / "requirements.lock"
        lock.write_text("six==1.16.0 \\\n    --hash=sha256:" + "0" * 64 + "\n", "utf-8")
        failed = subprocess.CompletedProcess([], 1, b"", b"ERROR: no matching distribution")
        with mock.patch.dict(os.environ, {deps.WHEELHOUSE_VARIABLE: str(folder)}), mock.patch.object(deps, "_pip", return_value=failed):
            with self.assertRaises(deps.Refused) as caught:
                deps.install(lock, folder / "dest", None)
        text = str(caught.exception)
        self.assertIn("no matching distribution", text)
        self.assertIn(f"Repair: {deps.WHEELHOUSE_VARIABLE} is set, so pip read {folder}", text)
        self.assertFalse((folder / "dest" / "site-packages").exists())


class RowTest(real_root.RealRootCase):
    """The row tests moved here (Z4), each through first.py or start.py as a child with the printed step as printed, and
    the real-root tests of Z1 and Z7; on the real root, with real children."""

    SHORT = "r7z"

    # -- the states -----------------------------------------------------------------------------------------------------
    def not_installed(self) -> None:
        """The template root with no copy installed: current.json gone, both version folders .partial (a first install
        builds the offered one again; the other is a partial a former run left), the root's other files as they are."""
        (self.root / layout.CURRENT).unlink()
        for name in (self.first, self.second):
            os.rename(self.root / "versions" / name, self.root / "versions" / f"{name}.partial")
        real_root.remove_tree(self.root / "versions" / f"{self.first}.partial")

    def journal_before(self, steps) -> None:
        """The template's journal cut back to steps, as a crash before the switch leaves it (nothing of the data step)."""
        data = migrate.journal(self.root)
        data = {key: value for key, value in data.items() if key not in migrate.RECORDED_DATA and key != "finished"}
        data["steps"] = list(steps)
        (self.root / migrate.JOURNAL).write_text(json.dumps(data, indent=2), "utf-8")

    def make_clone(self, folder: Path) -> Path:
        """A real clone with a commit at folder (git init and commit); what clones\\ may hold."""
        real_root.git("init", "--quiet", str(folder))
        (folder / "entry.json").write_text("{}\n", "utf-8")
        real_root.git("add", "-A", cwd=folder)
        real_root.git("commit", "--quiet", "-m", "first", cwd=folder)
        return folder

    def empty_held(self, *folders: Path) -> None:
        """The step's 'empty them': every file of data\\ removed, clones\\ removed whole."""
        for folder in folders:
            if folder.name == "data":
                for item in folder.iterdir() if folder.is_dir() else []:
                    if item.is_file():
                        item.unlink()
            else:
                real_root.remove_tree(folder)

    def copy_back(self, saved: Path, root: Path) -> None:
        """The step's way back (Z6): the saved vault into data\\, a saved clone replacing its folder whole."""
        shutil.copy2(saved / "credentials.vault", root / "data" / "credentials.vault")
        clone = root / "clones" / "brain-secrets"
        real_root.remove_tree(clone)
        shutil.copytree(saved / "brain-secrets", clone)

    def unreadable_current(self, root: Path, name: str) -> None:
        """current-json-no-copy's state: current.json present but not JSON, and no whole copy in versions\\."""
        (root / layout.CURRENT).write_text("{bad", "utf-8")
        os.rename(root / "versions" / name, root / "versions" / f"{name}.partial")

    def assertStartsAt(self, home: Path) -> None:
        """assertStarts for another profile's root."""
        root = home.joinpath(*layout.ROOT_PARTS)
        python = switch.python_of(root, start._name(root)) / "python.exe"
        done = self._start(home, python, ENTRY)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn(f"manage-credentials {(start._name(root) or '').partition('-')[0]}", done.stdout)

    # -- Z1: the launched root, through first.py --------------------------------------------------------------------------
    def test_z1_settled_places_is_none_once_launched_and_the_variable_is_only_named(self):
        said = []
        with mock.patch.dict(os.environ, {"USERPROFILE": str(self.home)}):
            os.environ.pop(migrate.VAULT_PATH_VARIABLE, None)
            self.assertIsNone(first.settled_places(self.checkout, proof, say=said.append))
            self.assertEqual(said, [])
            with mock.patch.dict(os.environ, {migrate.VAULT_PATH_VARIABLE: str(self.row / "elsewhere" / "other.txt")}):
                self.assertIsNone(first.settled_places(self.checkout, proof, say=said.append), "another file name: not refused")
            self.assertEqual(len(said), 1, said)
            self.assertIn("neither followed nor refused", said[0])
            self.assertIn(recovery.REMOVE_VAULT_VARIABLE, said[0])
            data = migrate.journal(self.root)  # before `launched` the journal decides, as round 2 said
            data["steps"] = [step for step in data["steps"] if step not in ("launched", "restarted", "finished")]
            (self.root / migrate.JOURNAL).write_text(json.dumps(data), "utf-8")
            self.assertEqual(first.settled_places(self.checkout, proof, say=said.append), first.journal_places(self.root / migrate.JOURNAL))

    def test_row_current_json_no_copy(self):
        # The move made for real from a PORTABLE_VAULT_PATH folder into a second profile's root, by the checkout's first.py.
        old = self.row / "old-vault"
        old.mkdir()
        (old / "credentials.vault").write_bytes(VAULT)
        home = self.make_home(self.row / "profile-moved")
        root = home.joinpath(*layout.ROOT_PARTS)
        code, out = self.run_first(answers=real_root.FIRST, home=home, PORTABLE_VAULT_PATH=str(old / "credentials.vault"))
        self.assertEqual(code, 0, out)
        self.assertIn(f"is set: the vault data is moved from {old}", out)
        vault = root / "data" / "credentials.vault"
        self.assertEqual(vault.read_bytes(), VAULT)
        journal = migrate.journal(root)
        self.assertEqual(journal["old"]["vault_data"], str(old))
        self.assertIn("launched", journal["steps"])
        real_root.remove_tree(old)  # the old files deleted, after the week
        (root / "autostart-record.json").unlink()
        for variable in ({migrate.VAULT_PATH_VARIABLE: str(old / "credentials.vault")}, {}):  # set, then unset
            self.unreadable_current(root, self.second)
            code, out = self.run_first(answers=real_root.LAUNCHED, home=home, **variable)
            self.assertEqual(code, first.REFUSED, out)
            line = self.assertRowAlone(out, "current-json-no-copy", root=root)
            self.assertTrue(line.startswith("Repair: by hand: "))
            command = re.search(r"\((del .*?)\), then", line).group(1)
            self.step(command)  # the printed step, as printed
            self.assertEqual(first.current_json_state(root), "absent")
            code, out = self.run_first(answers=real_root.LAUNCHED, home=home, **variable)  # then first.py from the checkout
            self.assertEqual(code, 0, out)
            self.assertIn(f"Installed {self.second}", out)
            self.assertIn("holds `launched`: the migration is over", out)
            self.assertNotIn("a fresh clone of", out, "L7: the move is never shown again")
            self.assertNotIn("Type yes to move them", out)
            self.assertNotIn("(recorded ", out, "no place is compared: move-places-differ never")
            self.assertEqual(vault.read_bytes(), VAULT, "M1: data\\ is not touched")
            self.assertEqual(start._name(root), self.second)
            self.assertEqual(layout.paths(root).origin_url, self.URL, "the layout written from the typed URL")
            self.assertEqual(layout.paths(root).vault_data, root / "data")
            self.assertEqual(json.loads((root / "autostart-record.json").read_text("utf-8-sig"))["target"],
                             str(switch.python_of(root, self.second) / "pythonw.exe"), "the autostart ran again")
            self.assertIn("stand-in of tests/real_root.py", out, "the tray was started again")
            self.assertIn("finished", migrate.journal(root)["steps"])
            self.assertEqual(migrate.journal(root)["old"]["vault_data"], str(old), "the record stays")
            if variable:
                self.assertIn("neither followed nor refused", out)
                self.assertIn(f"{migrate.VAULT_PATH_VARIABLE} is still set", out)
            else:
                self.assertNotIn(migrate.VAULT_PATH_VARIABLE, out)
            self.assertStartsAt(home)
            (root / "autostart-record.json").unlink()
        self.assertStarts()

    def test_z1_no_journal_with_held_places_refuses_whatever_else_exists(self):
        self.not_installed()
        (self.root / migrate.JOURNAL).unlink()
        (self.root / layout.LAYOUT).unlink()
        (self.root / "data").mkdir(exist_ok=True)
        vault = self.root / "data" / "credentials.vault"
        vault.write_bytes(VAULT)
        clone = self.make_clone(self.root / "clones" / "brain-secrets")
        held = migrate.held_places(self.root)
        self.assertEqual(len(held), 2, held)
        for make_layout in (None, lambda: layout.write(self.root, self.URL)):  # whatever else exists
            if make_layout:
                make_layout()
            code, out = self.run_first(answers=real_root.FIRST)
            self.assertEqual(code, first.REFUSED, out)
            variant = None if make_layout else "no-layout"  # round 8, AA4: with no layout.json the step has no del
            line = self.assertRowAlone(out, "layout-before-data", variant=variant, path=self.root / layout.LAYOUT,
                                       **migrate.held_values(held))
            self.assertIn(f"{self.root / migrate.JOURNAL} does not exist", out)
            self.assertNotIn("Type the URL back", out, "refused before anything is asked or built")
            self.assertNotIn("Building", out)
            self.assertEqual(vault.read_bytes(), VAULT)
            self.assertTrue((clone / "entry.json").is_file())
        saved = self.row / "saved"  # the step: copy out, empty them, del as printed, first.py again
        saved.mkdir()
        shutil.copy2(vault, saved / "credentials.vault")
        shutil.copytree(clone, saved / "brain-secrets")
        self.empty_held(self.root / "data", self.root / "clones")
        command = re.search(r"\((del .*?)\), then", line).group(1)
        self.step(command)
        code, out = self.run_first(answers=real_root.FIRST)
        self.assertEqual(code, 0, out)
        self.assertIn(f"Installed {self.second}", out)
        self.copy_back(saved, self.root)  # then the way back (Z6): the tray is not running here; the saved files go back
        self.assertEqual(vault.read_bytes(), VAULT)
        self.assertStarts()

    # -- Z7: an unreadable layout.json in a root not installed decides nothing ---------------------------------------------
    def test_z7_a_first_install_over_an_unreadable_layout_passes_its_self_check(self):
        self.not_installed()
        (self.root / migrate.JOURNAL).unlink()
        (self.root / layout.LAYOUT).write_text("{bad", "utf-8")
        self.empty_held(self.root / "data", self.root / "clones")
        self.assertEqual(migrate.held_places(self.root), [])
        code, out = self.run_first(answers=real_root.FIRST)
        self.assertEqual(code, first.REFUSED, out)
        self.assertIn("Building", out, "the tools admitted and the new copy's self-check passed on the constant place")
        line = self.assertRowAlone(out, "layout-before-data", path=self.root / layout.LAYOUT, **migrate.held_values([]))
        self.assertNotIn("layout-unproven", out)
        command = re.search(r"\((del .*?)\), then", line).group(1)
        self.step(command)  # the printed step, as printed, then first.py again
        code, out = self.run_first(answers=real_root.FIRST)
        self.assertEqual(code, 0, out)
        self.assertStarts()

    # -- Z4, Z6: layout-before-data through first.py, the step and the way back as printed ---------------------------------
    def test_row_layout_before_data(self):
        self.not_installed()
        self.journal_before(migrate.BEFORE[:6])  # a crash after the clones, before the data step; layout.json already there
        self.assertTrue((self.root / layout.LAYOUT).is_file())
        (self.root / "data").mkdir(exist_ok=True)
        vault = self.root / "data" / "credentials.vault"
        vault.write_bytes(VAULT)
        clone = self.make_clone(self.root / "clones" / "brain-secrets")
        held = migrate.held_places(self.root)
        before = (self.root / migrate.JOURNAL).read_bytes()
        code, out = self.run_first(answers=real_root.FIRST)
        self.assertEqual(code, first.REFUSED, out)
        line = self.assertRowAlone(out, "layout-before-data", path=self.root / layout.LAYOUT, **migrate.held_values(held))
        self.assertTrue(line.startswith("Repair: by hand: "))
        self.assertIn("hold files a rerun would overwrite", out)
        self.assertIn("copy the saved files back", line)
        self.assertEqual((self.root / migrate.JOURNAL).read_bytes(), before, "nothing is touched")
        self.assertEqual(vault.read_bytes(), VAULT)
        self.assertTrue((clone / "entry.json").is_file(), "nothing is removed")
        saved = self.row / "saved"  # the step, as printed: copy what you want out, empty them, del, first.py again
        saved.mkdir()
        shutil.copy2(vault, saved / "credentials.vault")
        shutil.copytree(clone, saved / "brain-secrets")
        self.empty_held(self.root / "data", self.root / "clones")
        command = re.search(r"\((del .*?)\), then", line).group(1)
        self.step(command)
        self.assertFalse((self.root / layout.LAYOUT).exists())
        code, out = self.run_first(answers=real_root.FIRST)
        self.assertEqual(code, 0, out)
        self.assertIn(f"Installed {self.second}", out)
        self.assertEqual(start._name(self.root), self.second)
        # Then quit the Vault tray (never started here), copy the saved files back into the named folders, the saved clone
        # replacing its folder whole, and start again.
        (self.root / "clones" / "brain-secrets").mkdir(parents=True, exist_ok=True)
        (self.root / "clones" / "brain-secrets" / "new-file").write_text("x", "utf-8")
        self.copy_back(saved, self.root)
        self.assertEqual(vault.read_bytes(), VAULT)
        self.assertFalse((clone / "new-file").exists(), "replaced whole, never merged")
        self.assertTrue((clone / "entry.json").is_file())
        self.assertStarts()

    # -- Z4: move-places-differ through first.py --------------------------------------------------------------------------
    def test_row_move_places_differ(self):
        self.not_installed()
        self.journal_before(migrate.BEFORE)  # a crash after `layout`, before the switch: the recorded places are live
        recorded = Path(migrate.journal(self.root)["old"]["vault_data"])
        before = (self.root / migrate.JOURNAL).read_bytes()
        elsewhere = self.row / "elsewhere"
        elsewhere.mkdir()
        (elsewhere / "credentials.vault").write_bytes(VAULT)
        code, out = self.run_first(answers=real_root.FIRST, PORTABLE_VAULT_PATH=str(elsewhere / "credentials.vault"))
        self.assertEqual(code, first.REFUSED, out)
        line = self.assertRowAlone(out, "move-places-differ", places=f"vault_data {recorded}")
        self.assertTrue(line.startswith("Repair: by hand: "))
        self.assertIn(f"vault_data is {elsewhere} (recorded {recorded})", out)
        self.assertNotIn("personal_clone", out.split("Repair:")[0], "only the differing places are named")
        self.assertNotIn("Building", out, "refused before the Python copy, the fetch and the build")
        self.assertEqual((self.root / migrate.JOURNAL).read_bytes(), before, "nothing is dropped")
        self.assertEqual([p.name for p in (self.root / "data").iterdir() if p.name != migrate.VAULT_LOCK], [], "nothing copied")
        # The step, as printed: PORTABLE_VAULT_PATH set back to the recorded vault folder, then first.py again.
        code, out = self.run_first(answers=real_root.FIRST, PORTABLE_VAULT_PATH=str(recorded / "credentials.vault"))
        self.assertEqual(code, 0, out)
        self.assertIn(f"Installed {self.second}", out)
        self.assertEqual(migrate.journal(self.root)["old"]["vault_data"], str(recorded), "the record stays whole")
        self.assertIn("finished", migrate.journal(self.root)["steps"])
        self.assertStarts()

    # -- Z2: mirror-bad through start.py install, the step as printed -------------------------------------------------------
    def test_row_mirror_bad(self):
        bad = self.root / layout.MIRROR
        real_root.remove_tree(bad)  # the mirror alone is broken: both copies verify
        bad.mkdir(parents=True)
        (bad / "stray").write_text("x", "utf-8")
        code, err = self.refusal(["install"])
        self.assertEqual(code, start.REFUSED)
        line = self.assertRowAlone(err, "mirror-bad", mirror=bad, root=self.root)
        self.assertTrue(line.endswith(f"then {self.root}\\start.py install"))
        command = re.search(r"\((rmdir .*?)\), then", line).group(1)
        self.step(command)  # the printed step, as printed
        self.assertFalse(bad.exists())
        done = self.start("install")  # then start.py install, which makes the mirror again and fetches; "Nothing newer" exits 1
        self.assertNotIn("Repair:", done.stdout + done.stderr)
        self.assertTrue((bad / "HEAD").is_file(), done.stdout + done.stderr)
        self.assertEqual(real_root.git("--git-dir", str(bad), "rev-parse", "refs/remotes/origin/main"), self.commit_b, "fetched")
        self.assertEqual(self.current(), (self.second, self.first))
        self.assertStarts()

    # -- Z4: root-acl-failed through first.py, the state made without elevation --------------------------------------------
    @WINDOWS
    def test_row_root_acl_failed(self):
        sid = proof.current_user_sid()
        # The state, made unelevated (measured in round 7): a deny entry for OWNER RIGHTS on changing the access list takes
        # the owner's implicit right to set it away, while the owner's own entry keeps everything else, so the list cannot
        # be set but the row can still be removed afterwards; the proof credits no deny entry and stays silent.
        done = subprocess.run(["icacls", str(self.root), "/deny", f"{OWNER_RIGHTS}:(WDAC)"], capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual([line for line in proof.prove([self.root]) if line.path == self.root], [], "the proof is silent: the owner's own")
        code, out = self.run_first(answers=real_root.FIRST)
        self.assertEqual(code, first.REFUSED, out)
        command = rollback.owner_command(self.root, self.root, reset=False)
        line = self.assertRowAlone(out, "root-acl-failed", root=self.root, command=command)
        self.assertTrue(line.startswith("Repair: by hand: "))
        self.assertIn("the access list cannot be set", out)
        self.assertIn("elevated", line)
        self.assertEqual(command, f'from an elevated prompt: takeown /F "{self.root}" /A, then icacls "{self.root}" /grant *{sid}:(OI)(CI)F')
        self.assertNotIn("/reset", command, "first.py sets the root's list")
        self.assertNotIn("Type the URL back", out, "refused before anything is asked, admitted or built")
        # The two elevated lines cannot run here (the test runs as the owner, unelevated): the owner runs them once by
        # hand, then first.py again, which sets the list. The row's folder is removed by tearDown through the entry kept.


if __name__ == "__main__":
    unittest.main()
