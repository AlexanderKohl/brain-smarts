"""Stage 4 review round 6, packet Y, fixes Y1 to Y8 (FIXES-round6.md "After the paper check" and
PAPER-CHECK-round6.md; findings M1, M2, L3 to L8 of CHECK-round5-fixes.md).

Y1 (M1): once migration.json holds `launched`, the move builds no clone, removes none and skips the data step, so a
first install over a finished root (current-json-no-copy's step) leaves data\\ as it is; that install runs the
autostart and the tray start again. Y2, Y6, Y8 (M2, L6, L8): every owner row prints two elevated lines, takeown /F
"<path>" /A then icacls "<path>" /grant *<own SID>:(OI)(CI)F (:F for a file), and for the root and below an
ordinary icacls /reset after them; acl.protect prints the owner row when the list is set but the owner is foreign.
Y3 (L3): every row test runs on the real installed root of tests/real_root.py, the printed step as printed and the
start as a child, with no stub of admit_tools, BOOT, check_interpreter, RUN_ENTRY or verify. Y4 (L4): the move records
the clones it built; clone-absent reads that record. Y5 (L5): layout-before-data refuses while data\\ holds files or
clones\\ holds a clone, naming them, and the step is to copy out what is wanted and empty them first. Y7 (L7): for an
inherited entry the row names the folder it comes from and the step acts on the path (/inheritance:d, then
/remove:g).

The elevated line (takeown /A) cannot run in a test, which runs as the owner without elevation: it is asserted as
text, and the owner runs it once by hand (the result of the packet names the step). Every test here failed on the
code before the fixes."""
from __future__ import annotations

import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import inspect
import json
import os
import re
import shutil
import subprocess
import sys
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
import real_root  # noqa: E402  (the real installed root, Y3)
from admin_page import proof  # noqa: E402
from install import acl, deps, first, layout, manifest, migrate, recovery, rollback, start, switch  # noqa: E402

ENTRY = real_root.ENTRY
USERS = "*S-1-5-32-545"
OTHER = "S-1-5-21-1-1-1-1001"
WINDOWS = real_root.WINDOWS
# The owner and rights commands follow the host: takeown and icacls on Windows, chown and chmod elsewhere
# (tests/test_mac_ground.py, T4).
ICACLS = "takeown and icacls: the Windows commands, chosen by the host"
CHANGED = [SCRIPTS / "install" / name for name in ("first.py", "migrate.py", "rollback.py", "recovery.py", "acl.py", "deps.py",
                                                    "start.py")]
CHANGED += [SCRIPTS / "admin_page" / "proof.py", HERE / "real_root.py", Path(__file__)]
# The names no row test may stand in for (the paper checks of rounds 4 to 6), and how a test would.
FORBIDDEN = ("admit_tools", "BOOT", "check_interpreter", "RUN_ENTRY", "verify")
STUB = re.compile(r'patch\.object\(\s*start\s*,\s*"(%s)"|\bstart\.(%s)\s*=[^=]|run_main\(' % ("|".join(FORBIDDEN), "|".join(FORBIDDEN)))


def owner_line(path: Path, above: bool) -> proof.Line:
    """A proof line of kind OWNER for path, as the proof writes one for a folder another account owns."""
    where = " (a folder above a required path)" if above else ""
    return proof.Line(f"{path}{where}: its owner is OTHER\\someone ({OTHER}), who may change its access list. "
                      f"Repair: {proof.REPAIR_RIGHTS}", path, proof.OWNER, above, f"*{OTHER}")


class StaticTest(unittest.TestCase):
    """The table owns every text, every row has a test, no row test stands in for the start, the files stay under
    800 lines, and the commands read as the paper check asks."""

    def test_every_row_has_a_test_in_rounds_3_to_7(self):
        import test_r7_z_fixes as round7  # noqa: E402  (here, not at the top: that file imports this one)
        classes = (round3.RowTest, round4.RowTest, round4_w.RowTest, round5.RowTest, RowTest, round7.RowTest)
        tested = {name[len("test_row_"):].replace("_", "-") for cls in classes for name in dir(cls) if name.startswith("test_row_")}
        self.assertEqual(tested, set(recovery.rows(start)))
        for key in ("clone-absent", "rights-outside", "rights-owner"):
            self.assertTrue(hasattr(RowTest, "test_row_" + key.replace("-", "_")), key)
            self.assertFalse(hasattr(round5.RowTest, "test_row_" + key.replace("-", "_")), f"{key}: tested once, here")
        for key in ("current-json-no-copy", "layout-before-data", "root-acl-failed"):  # round 7, Z4: literal, through first.py
            self.assertTrue(hasattr(round7.RowTest, "test_row_" + key.replace("-", "_")), key)
            self.assertFalse(hasattr(RowTest, "test_row_" + key.replace("-", "_")), f"{key}: tested once, in round 7")

    def test_no_row_test_stands_in_for_the_start_and_every_row_class_is_the_real_root(self):
        import test_r7_z_fixes as round7  # noqa: E402
        for cls in (round3.RowTest, round4.RowTest, round4_w.RowTest, round5.RowTest, RowTest, round7.RowTest):
            self.assertTrue(issubclass(cls, real_root.RealRootCase), cls.__module__)
            for line in inspect.getsource(cls).splitlines():
                self.assertIsNone(STUB.search(line), f"{cls.__module__}: {line.strip()}")
        for name in FORBIDDEN:
            self.assertNotIn(f'"{name}"', inspect.getsource(real_root), f"the fixture stands in for {name}")
        self.assertIn("install_confirm", real_root.CONFIRM_STAND_IN, "the one fake allowed, by name")

    def test_the_files_stay_under_800_lines_without_an_em_dash_or_the_word(self):
        for path in CHANGED:
            text = path.read_text("utf-8")
            self.assertLess(len(text.splitlines()), 800, path.name)
            self.assertNotIn("\u2014", text, path.name)
            self.assertNotIn("sta" + "ff", text.lower(), path.name)

    @unittest.skipUnless(os.name == "nt", ICACLS)
    def test_y2_the_owner_command_is_two_elevated_lines_and_the_reset_inside_the_root_only(self):
        root = Path("C:/") / "Users" / "someone" / ".portable-ai-brain" / "vault"
        sid = "S-1-5-21-9-9-9-1001"
        above = root.parent
        self.assertEqual(rollback.owner_command(above, root, sid=sid),
                         f'from an elevated prompt: takeown /F "{above}" /A, then icacls "{above}" /grant *{sid}:(OI)(CI)F')
        inside = root / "versions"
        self.assertEqual(rollback.owner_command(inside, root, sid=sid),
                         f'from an elevated prompt: takeown /F "{inside}" /A, then icacls "{inside}" /grant *{sid}:(OI)(CI)F; '
                         f'then, from an ordinary prompt: icacls "{inside}" /reset')
        self.assertEqual(rollback.owner_command(root, root, sid=sid, reset=False),
                         f'from an elevated prompt: takeown /F "{root}" /A, then icacls "{root}" /grant *{sid}:(OI)(CI)F',
                         "the root: first.py sets its list")
        folder = fixtures.temporary(self, "r6y-owner-")
        (folder / "file.txt").write_text("x", "utf-8")
        self.assertIn(f'/grant *{sid}:F', rollback.owner_command(folder / "file.txt", folder, sid=sid), ":F alone for a file")
        self.assertNotIn("/setowner", rollback.owner_command(folder, folder, sid=sid))
        for key in ("rights-owner", "root-acl-failed"):
            self.assertIn("elevated", recovery.rows(start)[key]["step"], key)
            self.assertTrue(recovery.rows(start)[key]["final"], key)

    @unittest.skipUnless(os.name == "nt", ICACLS)
    def test_y7_the_rights_command_for_an_inherited_entry_acts_on_the_path(self):
        root = Path("C:/") / "Users" / "someone" / ".portable-ai-brain" / "vault"
        above = root.parent
        self.assertEqual(rollback.rights_command(above, root, USERS, inherited=True),
                         f'icacls "{above}" /inheritance:d, then icacls "{above}" /remove:g {USERS}')
        self.assertEqual(rollback.rights_command(above, root, USERS), f'icacls "{above}" /remove:g {USERS}')
        self.assertIn("{source}", recovery.rows(start)["rights-outside"]["step"])
        line = recovery.repair("rights-outside", start, path=above, source=f" (the entry is inherited from {above.parent})",
                               command=rollback.rights_command(above, root, USERS, inherited=True))
        self.assertIn(f"inherited from {above.parent}", line)
        self.assertNotIn(str(above.parent) + '"', line, "the step never acts on the folder it comes from")

    def test_y3_the_wheelhouse_arguments(self):
        folder = fixtures.temporary(self, "r6y-wheels-")
        self.assertEqual(deps.wheelhouse_arguments({}), [])
        with self.assertRaises(deps.Refused):  # round 8, AA5: a folder that is not there refuses, naming it (test_r8_aa_fixes.py)
            deps.wheelhouse_arguments({deps.WHEELHOUSE_VARIABLE: str(folder / "none")})
        self.assertEqual(deps.wheelhouse_arguments({deps.WHEELHOUSE_VARIABLE: str(folder)}), ["--no-index", "--find-links", str(folder)])

    def test_y5_the_held_places_are_named(self):
        root = fixtures.temporary(self, "r6y-held-")
        self.assertEqual(migrate.held_places(root), [])
        (root / "data").mkdir()
        (root / "clones" / "brain-secrets").mkdir(parents=True)
        self.assertEqual(migrate.held_places(root), ["clones\\ (brain-secrets)"])
        (root / "data" / "credentials.vault").write_bytes(b"x")
        (root / "data" / "token-relay.json").write_text("{}", "utf-8")
        self.assertEqual(migrate.held_places(root), ["data\\ (credentials.vault, token-relay.json)", "clones\\ (brain-secrets)"])

    @WINDOWS
    def test_y8_acl_protect_prints_the_owner_row_when_the_owner_is_foreign(self):
        folder = fixtures.temporary(self, "r6y-acl-")
        real = proof.prove
        with mock.patch.object(proof, "prove", side_effect=lambda paths: real(paths) + [owner_line(folder, False)]):
            with self.assertRaises(acl.AclError) as caught:
                acl.protect(folder)
        text = str(caught.exception)
        self.assertEqual(real_root.table_repairs(text), 1, text)
        self.assertIn(recovery.repair("root-acl-failed", start, root=folder, command=rollback.owner_command(folder, folder, reset=False)), text)
        self.assertIn(f'takeown /F "{folder}" /A', text)
        self.assertNotIn("/reset", text, "first.py sets the root's list")
        acl.protect(folder)  # the list set and the owner this user: no row
        self.assertEqual([line for line in proof.prove([folder]) if line.path == folder], [])


class RowTest(real_root.RealRootCase):
    """One test per row changed here: the state, the refusal naming the row alone, the printed step carried out as
    far as an ordinary prompt can carry it, and a copy that starts; on the real root, with real children."""

    SHORT = "r6y"

    def decide(self) -> list[str]:
        with self.assertRaises(first.Refused) as caught:
            first.decide_repair(self.root, lambda text: None)
        return caught.exception.problems

    def test_y3_the_template_was_built_by_the_real_first_py_and_start_py_install(self):
        self.assertEqual(self.current(), (self.second, self.first))
        done = self.start("status")
        self.assertEqual(done.returncode, 0, done.stderr)
        for name in (self.first, self.second):
            self.assertIn(f"  {name}: verifies", done.stdout)
        self.assertEqual(layout.paths(self.root).origin_url, self.URL)
        self.assertTrue((self.root / layout.MIRROR / "HEAD").is_file(), "the mirror, made by git init --bare and fetched")
        self.assertTrue((self.root / start.RUNTIME / "gitconfig").is_file(), "the real tools were admitted")
        self.assertEqual(self.autostart_record()["target"], str(self.python / "pythonw.exe"), "the autostart ran at the install")
        journal = migrate.journal(self.root)
        self.assertIn("finished", journal["steps"])
        self.assertEqual(journal.get("built", []), [], "no old clone: nothing built, nothing to miss")
        stand_in = (self.root / "versions" / self.second / "skill" / "scripts" / "install_confirm.py").read_text("utf-8")
        self.assertIn("Stand-in of tests/real_root.py", stand_in, "the one fake, in the copy, by name")
        self.assertEqual(manifest.verify(self.root / "versions" / self.second), [])
        self.assertStarts()

    # -- Y1: a first install over a launched root leaves data\ alone and runs the autostart and the tray again: the row
    # test of current-json-no-copy is tests/test_r7_z_fixes.py's since round 7 (Z1, Z4), through first.py as a child.
    # The resync rule alone would remove the vault file (M1, measured on a copy): the reason the move is never run again.
    def test_y1_the_resync_rule_alone_would_remove_the_vault_file(self):
        data = self.scratch("resync-data")
        vault = data / "credentials.vault"
        vault.write_bytes(b"ciphertext, never read here")
        old = self.scratch("resync-old")  # the old folder kept, its files deleted after the week (closing lines)
        hashes = migrate.data_hashes(data)
        self.assertEqual(migrate.resync_data(old, data, hashes, hashes, ask=lambda p: "", asked=False), {"credentials.vault": "removed"})
        self.assertFalse(vault.exists())

    # -- Y2, Y6: the owner row, two elevated lines, no reset above the root -----------------------------------------------
    @WINDOWS
    def test_row_rights_owner(self):
        above = self.home  # a stand-in for the profile folder: above the root, owned by the user
        problem = manifest.Problem(owner_line(above, True), above, manifest.OWNER)
        problem.trustee = f"*{OTHER}"
        key, row = rollback.outside_key_row(self.root, start, [problem])
        self.assertEqual(key, "rights-owner")
        sid = proof.current_user_sid()
        command = rollback.owner_command(above, self.root)
        self.assertEqual(command, f'from an elevated prompt: takeown /F "{above}" /A, then icacls "{above}" /grant *{sid}:(OI)(CI)F')
        self.assertRowAlone(row, "rights-owner", path=above, command=command)
        self.assertIn("elevated", row)
        self.assertNotIn("/reset", row, "M2: above the root nothing is reset; the profile folder keeps its list")
        self.assertNotIn(OTHER, row.split("Repair:")[-1], "the other account is never the one set")
        self.assertNotIn("/remove:g", row)
        self.assertEqual(rollback.root_row(self.root, start, [problem]), row)
        inside = self.root / "versions"
        self.assertTrue(rollback.owner_command(inside, self.root).endswith(f'; then, from an ordinary prompt: icacls "{inside}" /reset'),
                        "the root and below: the reset follows, unelevated")
        # The step, as far as this test can carry it: the /A line needs an elevated prompt (asserted above, hand-run by the
        # owner); the /grant line runs on the stand-in the user owns, the proof stays silent, and the owner still writes.
        grant = re.search(r"then (icacls .*?/grant \S+)$", command).group(1)
        self.step(grant)
        self.assertEqual([line for line in proof.prove([above]) if line.path == above], [], "the entry is the owner's own")
        (above / "written-by-the-owner.txt").write_text("still writes", "utf-8")
        self.assertStarts()
        self.step(f'icacls "{inside}" /reset')  # the reset line, for a path inside the root
        self.assertEqual(start.verify(self.root), [])
        self.assertStarts()

    # -- Y8: the root's list set, its owner foreign (the row's own test, its state made without elevation and its refusal
    # printed by first.py as a child, is tests/test_r7_z_fixes.py's since round 7, Z4) ---------------------------------------
    @WINDOWS
    def test_y8_acl_protect_prints_the_owner_row_for_a_missing_root_and_a_foreign_owner(self):
        missing = self.root / "not-there"
        with self.assertRaises(acl.AclError) as caught:
            acl.protect(missing)
        command = rollback.owner_command(missing, missing, reset=False)
        line = self.assertRowAlone(str(caught.exception), "root-acl-failed", root=missing, command=command)
        self.assertIn(f'takeown /F "{missing}" /A', command)
        self.assertNotIn("/reset", command, "first.py sets the root's list")
        self.assertIn("elevated", line)
        real = proof.prove
        with mock.patch.object(proof, "prove", side_effect=lambda paths: real(paths) + [owner_line(self.root, False)]):
            with self.assertRaises(acl.AclError) as caught:  # Y8: the list is set, the owner is foreign
                acl.protect(self.root)
        command = rollback.owner_command(self.root, self.root, reset=False)
        self.assertRowAlone(str(caught.exception), "root-acl-failed", root=self.root, command=command)
        self.assertIn(OTHER, str(caught.exception).split("Repair:")[0])
        grant = re.search(r"then (icacls .*?/grant \S+)$", command).group(1)  # the step's /grant line, on the root the user owns
        self.step(grant)
        acl.protect(self.root)  # then first.py again, which sets the list
        self.assertEqual(start.verify(self.root), [])
        self.assertStarts()

    # -- Y4: clone-absent reads the clones the move built ---------------------------------------------------------------
    def test_row_clone_absent(self):
        old = self.scratch("old-clones") / "brain-secrets"
        real_root.git("init", "--quiet", str(old))
        (old / "entry.json").write_text("{}\n", "utf-8")
        real_root.git("add", "-A", cwd=old)
        real_root.git("commit", "--quiet", "-m", "first", cwd=old)
        clone = layout.paths(self.root).personal_clone
        self.journal(("shown", "checked", "config", "personal"), old={"personal_clone": str(old)}, built=["personal_clone"])
        code, err = self.refusal(ENTRY)
        self.assertEqual(code, start.REFUSED)
        line = self.assertRowAlone(err, "clone-absent", path=clone, old=old)
        self.assertTrue(line.startswith("Repair: by hand: "))
        self.assertIn(line, self.decide()[-1])
        shutil.copytree(old, clone)  # the step: the old clone copied whole
        self.assertEqual(rollback.moved_absent(self.root), [])
        self.assertStarts()
        real_root.remove_tree(clone)
        empty = self.scratch("empty-clone") / "brain-secrets"  # Y4: an old clone without a commit: nothing was built
        real_root.git("init", "--quiet", str(empty))
        self.journal(("shown", "checked", "config", "personal"), old={"personal_clone": str(empty)}, built=[])
        self.assertEqual(rollback.moved_absent(self.root), [], "not reported absent: the record names no clone built")
        self.assertStarts()
        self.journal(("shown", "checked", "config", "personal"), old={"personal_clone": str(old)})  # a journal without the key
        self.assertEqual(rollback.moved_absent(self.root), [], "round 7, Z3: a journal without the key reads as built: []")
        self.journal(("shown", "checked", "config", "personal"), old={"personal_clone": str(old)}, built=["personal_clone"])
        self.assertEqual([p.path for p in rollback.moved_absent(self.root)], [clone], "the record decides")
        real_root.remove_tree(old)  # the old place gone too (after the week): the store clones again; no row
        self.assertEqual(rollback.moved_absent(self.root), [])
        self.assertStarts()

    def test_y4_the_move_records_a_built_clone_before_its_step_and_none_for_an_empty_one(self):
        base = self.scratch("move-record")
        old = base / "old" / "brain-secrets"
        real_root.git("init", "--quiet", str(old))
        (old / "entry.json").write_text("{}\n", "utf-8")
        real_root.git("add", "-A", cwd=old)
        real_root.git("commit", "--quiet", "-m", "first", cwd=old)
        root = base / "root"
        root.mkdir()
        new = {key: root / "clones" / name for key, name in migrate.CLONE_FOLDERS.items()}
        plan_ = migrate.Plan(root=root, brain_root=base, origin_url=self.URL, old={"personal_clone": old}, new=new,
                             urls={"personal_clone": str(old)}, config={"enabled": True, "person": "p"})

        def opener(kind, overrides):  # the store's clone_or_open, stood in for by git itself: a real clone, verified below
            real_root.git("clone", "--quiet", str(old), str(plan_.new["personal_clone"]))
            head = migrate.head(plan_.new["personal_clone"])
            return head, head
        recorded = []
        real_record = migrate.record
        with mock.patch.object(migrate, "record", side_effect=lambda r, step, **v: recorded.append((step, (migrate.journal(r) or {}).get("built")))
                               or real_record(r, step, **v)):
            migrate.build_clone(plan_, "personal", opener=opener, relay=lambda clone, url: None, say=lambda line: None)
            migrate.record(root, "personal")
        self.assertEqual(recorded, [("personal", ["personal_clone"])], "built is recorded before the step is")
        empty = base / "old" / "brain-team-secrets"
        real_root.git("init", "--quiet", str(empty))
        plan_.old["team_clone"], plan_.urls["team_clone"] = empty, str(empty)
        said = []
        migrate.build_clone(plan_, "team", opener=opener, relay=lambda clone, url: None, say=said.append)
        self.assertIn("the old clone has no commit; nothing to move", said[-1])
        self.assertEqual(migrate.journal(root)["built"], ["personal_clone"], "nothing built for the empty clone")

    # -- Y5: layout-before-data names what a rerun would overwrite (the row's own test, through first.py as a child with
    # the step as printed, is tests/test_r7_z_fixes.py's since round 7, Z4; this one proves what the move refuses and
    # leaves alone) -----------------------------------------------------------------------------------------------------
    def test_y5_the_move_refuses_naming_the_held_places_and_touches_nothing(self):
        fresh = self.scratch("fresh-root")
        plan_ = migrate.Plan(root=fresh, brain_root=Path("C:/brain"), origin_url=self.URL, old={}, new={})
        migrate.begin(plan_, say=lambda line: None)
        for step in migrate.BEFORE[:6]:
            migrate.record(fresh, step)
        layout.write(fresh, self.URL)
        (fresh / "data").mkdir()
        vault = fresh / "data" / "credentials.vault"
        vault.write_bytes(b"ciphertext, never read here")
        (fresh / "clones" / "brain-secrets" / ".git").mkdir(parents=True)
        before = (fresh / migrate.JOURNAL).read_bytes()
        asked = []
        with self.assertRaises(migrate.Refused) as caught:
            migrate.move(plan_, check=lambda: [], ask=lambda prompt: asked.append(prompt) or "yes", say=lambda line: None)
        text = " ".join(caught.exception.problems)
        held = ["data\\ (credentials.vault)", "clones\\ (brain-secrets)"]
        self.assertRowAlone(text, "layout-before-data", path=fresh / layout.LAYOUT, **migrate.held_values(held))
        self.assertIn("hold files a rerun would overwrite", text)
        self.assertEqual(asked, [])
        self.assertEqual((fresh / migrate.JOURNAL).read_bytes(), before, "nothing is touched")
        self.assertTrue(vault.is_file() and (fresh / "clones" / "brain-secrets").is_dir(), "nothing is removed")
        self.assertFalse(migrate.done(fresh, "layout"))
        vault.unlink()
        shutil.rmtree(fresh / "clones")
        with self.assertRaises(migrate.Refused) as caught:  # empty folders: the plain step, as round 5 printed it
            migrate.move(plan_, check=lambda: [], ask=lambda prompt: asked.append(prompt) or "yes", say=lambda line: None)
        text = " ".join(caught.exception.problems)
        self.assertRowAlone(text, "layout-before-data", path=fresh / layout.LAYOUT, **migrate.held_values([]))
        self.assertNotIn("copy what you want", text)
        (fresh / layout.LAYOUT).unlink()
        migrate.begin(plan_, say=lambda line: None)
        migrate.record(fresh, "data")  # a crash between layout.write and record("layout"): counts as recorded
        layout.write(fresh, self.URL)
        migrate.layout_recorded(plan_)
        self.assertTrue(migrate.done(fresh, "layout"))

    # -- Y7: an inherited entry names its source; the step acts on the path --------------------------------------------------
    @WINDOWS
    def test_row_rights_outside(self):
        target = self.root / "versions"  # inside the root: /reset, as round 4
        done = subprocess.run(["icacls", str(target), "/grant", f"{USERS}:(M)"], capture_output=True)
        self.assertEqual(done.returncode, 0, done.stdout)
        code, err = self.refusal(ENTRY)
        self.assertEqual(code, start.REFUSED)
        command = rollback.rights_command(target, self.root)
        self.assertEqual(command, f'icacls "{target}" /reset /t')
        self.assertRowAlone(err, "rights-outside", path=target, command=command, source="")
        self.assertNotIn(" rollback", err, "an outside line wins: previous shares the root and cannot repair it")
        self.step(command)  # the printed step, as printed
        self.assertEqual(start.verify(self.root), [])
        self.assertStarts()
        # Y7: an entry the folder above the root inherits from the profile folder.
        source, above = self.home, self.root.parent
        done = subprocess.run(["icacls", str(source), "/grant", f"{USERS}:(OI)(CI)(M)"], capture_output=True)
        self.assertEqual(done.returncode, 0, done.stdout)
        lines = [line for line in proof.prove([self.root]) if line.path == above]
        self.assertEqual((lines[0].kind, lines[0].trustee, lines[0].inherited_from), (proof.LIST, USERS, source))
        self.assertIn(f"inherited from {source}", lines[0])
        code, err = self.refusal(ENTRY)
        self.assertEqual(code, start.REFUSED)
        command = rollback.rights_command(above, self.root, USERS, inherited=True)
        self.assertEqual(command, f'icacls "{above}" /inheritance:d, then icacls "{above}" /remove:g {USERS}')
        row = self.assertRowAlone(err, "rights-outside", path=above, command=command,
                                  source=f" (the entry is inherited from {source})")
        self.assertIn(f"inherited from {source}", row)
        self.assertNotIn(proof.current_user_sid(), err, "never the owner's own account")
        for step in command.split(", then "):  # the printed steps, as printed: on the path, never on the source
            self.step(step)
        self.assertEqual([line for line in proof.prove([self.root]) if line.path == above], [])
        code, err = self.refusal(ENTRY)  # the source itself still holds the entry of its own: its row, then
        self.assertEqual(code, start.REFUSED)
        command = rollback.rights_command(source, self.root, USERS)
        self.assertRowAlone(err, "rights-outside", path=source, command=command, source="")
        self.step(command)
        self.assertEqual(start.verify(self.root), [])
        self.assertStarts()


if __name__ == "__main__":
    unittest.main()
