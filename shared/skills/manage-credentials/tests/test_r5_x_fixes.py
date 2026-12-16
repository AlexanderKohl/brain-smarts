"""Stage 4 review round 5, packet X, fixes X1 to X12 (FIXES-round5.md "After the paper check" and
PAPER-CHECK-round5.md; findings M1, L2 to L12): the last fixes before 4H.

X1: on an installed root whose config\\layout.json is unproven, first.py shows the URL, has it typed back and writes
layout.json before the tools are admitted (they read it), after decide_repair's final rows; config\\ gone whole is
the final row config-absent. X2: the proof's lines carry their kind (absent, link, owner, list) and the trustee of
a list line; first.py creates python\\ and versions\\ before it classifies; the outside rows by kind and path:
rights-outside (list), rights-owner, rights-link (rmdir), versions-absent, python-folder-bad, start-absent,
data-absent, clone-absent. X3: a repair undone by its check prints the outside row or the final row
rebuilt-copy-fails. X4: status names the repair row for a repair's journal; agent_update.state_row is root_row. X5:
PORTABLE_VAULT_PATH naming another file is refused (case folded); the closing lines repeat the reminder with the
command. X6: move-places-differ is checked before the Python copy, the fetch and the build. X7: an existing
layout.json counts as `layout` only when the journal holds `data`, else layout-before-data. X8: current fails and
previous verifies: first.py prints the go-back row. X9: mirror.py and acl.py texts come from the table; a failed
fetch prints one row. X10: /remove:g names the trustee; the owner's account only in the owner's own grant. X11: an
unreadable current.json gets the absent row, or current-json-no-copy; the lock is checked first. X12: migrate.py
under 800 lines (install/tray_steps.py).

The rule of the paper checks, since round 6 (Y3) on the real root of tests/real_root.py: no row test stubs
admit_tools, BOOT, check_interpreter, RUN_ENTRY or verify; every final row's test carries out the printed step
literally and runs start.py cli brain_secrets --version as a child (assertStarts). The rows round 6 changed
(clone-absent, rights-owner) are tested in tests/test_r6_y_fixes.py, those round 7 changed or made literal
(current-json-no-copy, layout-before-data, mirror-bad, move-places-differ, root-acl-failed) in tests/test_r7_z_fixes.py.
Every test here failed on the code before the fixes: the rows did not exist (KeyError),
the proof's lines were plain strings, first.py admitted the tools before the URL, and migrate.py held the tray
steps."""
from __future__ import annotations

import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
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
import test_r3_t_recovery as round3  # noqa: E402  (table_text)
import test_r4_v_recovery as round4  # noqa: E402  (LISTED, PLANTED)
import real_root  # noqa: E402  (the real installed root of round 6, Y3)
import agent_update  # noqa: E402
from admin_page import proof  # noqa: E402
from install import first, layout, manifest, migrate, mirror, recovery, rollback, start, switch, tray_steps  # noqa: E402

ENTRY = real_root.ENTRY
PLANTED = round4.PLANTED
NEW_ROWS = ("clone-absent", "config-absent", "current-json-no-copy", "data-absent", "layout-before-data", "mirror-bad",
            "mirror-fetch-refused", "rebuilt-copy-fails", "rights-link", "rights-owner", "root-acl-failed", "start-absent",
            "vault-variable-other-file", "versions-absent")
LISTED = round4.LISTED + [SCRIPTS / "install" / name for name in ("mirror.py", "acl.py", "tray_steps.py")]
CHANGED = [SCRIPTS / "install" / name for name in ("first.py", "migrate.py", "tray_steps.py", "rollback.py", "recovery.py",
                                                    "start.py", "switch.py", "mirror.py", "acl.py")]
CHANGED += [SCRIPTS / "agent_update.py", SCRIPTS / "admin_page" / "proof.py", Path(__file__)]
USERS = "*S-1-5-32-545"
WINDOWS = real_root.WINDOWS


class StaticTest(unittest.TestCase):
    """T6 carried on: the table owns every text, every row has a test, the files stay under 800 lines."""

    def test_no_literal_repair_outside_the_table_in_the_listed_files(self):
        for path in LISTED:
            outside, table = round3.table_text(path)
            lines = [line for line in outside.splitlines() if "Repair:" in line]
            self.assertEqual(lines, [], f"{path.name} writes a repair of its own")

    def test_every_row_has_a_test_in_rounds_3_4_5_6(self):
        import test_r4_w_migrate as round4_w  # noqa: E402  (here, not at the top: that file imports round 4)
        import test_r6_y_fixes as round6  # noqa: E402
        import test_r7_z_fixes as round7  # noqa: E402
        classes = (round3.RowTest, round4.RowTest, round4_w.RowTest, RowTest, round6.RowTest, round7.RowTest)
        tested = {name[len("test_row_"):].replace("_", "-") for cls in classes for name in dir(cls) if name.startswith("test_row_")}
        self.assertEqual(tested, set(recovery.rows(start)))
        for key in NEW_ROWS:
            self.assertIn(key, recovery.rows(start), key)
            name = "test_row_" + key.replace("-", "_")
            self.assertTrue(hasattr(RowTest, name) or hasattr(round6.RowTest, name) or hasattr(round7.RowTest, name), key)
        self.assertEqual(list(recovery.rows(start)), sorted(recovery.rows(start)), "alphabetical by key")
        self.assertIn("versions-absent", start.RECOVERY, "printed before any boot: start.py's own data")

    def test_the_final_rows_are_by_hand_and_the_others_name_first_py(self):
        rows = recovery.rows(start)
        for key in NEW_ROWS:
            values = {name: "x" for name in re.findall(r"{(\w+)}", rows[key]["step"])}
            line = recovery.repair(key, start, **values)
            if key in ("mirror-fetch-refused", "start-absent", "versions-absent"):
                self.assertFalse(rows[key]["final"], key)
                self.assertEqual(rows[key]["run_by"], recovery.FIRST, key)
            else:
                self.assertTrue(rows[key]["final"], key)
                self.assertTrue(line.startswith("Repair: by hand: "), key)

    @unittest.skipUnless(os.name == "nt", "rmdir and del: the Windows line, chosen by the host; off Windows it is rm")
    def test_x2_a_folder_link_is_removed_by_rmdir_never_rd_s(self):
        folder = fixtures.temporary(self, "r5x-link-cmd-")
        self.assertEqual(rollback.link_command(folder), f'rmdir "{folder}"')
        self.assertNotIn("rd /s", recovery.repair("rights-link", start, path=folder, command=rollback.link_command(folder)))

    def test_x12_the_files_stay_under_800_lines_without_an_em_dash_or_the_word(self):
        for path in CHANGED:
            text = path.read_text("utf-8")
            self.assertLess(len(text.splitlines()), 800, path.name)
            self.assertNotIn("\u2014", text, path.name)
            self.assertNotIn("sta" + "ff", text.lower(), path.name)
        self.assertTrue((SCRIPTS / "install" / "tray_steps.py").is_file(), "the tray steps moved out of migrate.py")
        for name in ("stop_tray", "start_tray", "restart_tray", "tray_row", "launch_tray", "cli_status", "singleton_holder"):
            self.assertIs(getattr(migrate, name), getattr(tray_steps, name), name)
        self.assertEqual(migrate.VAULT_PATH_VARIABLE, tray_steps.VAULT_PATH_VARIABLE, "one name, defined once")

    def test_x2_the_proof_lines_carry_their_kind_path_and_trustee(self):
        folder = fixtures.temporary(self, "r5x-proof-")
        lines = proof.prove([folder / "missing"])
        self.assertEqual([(line.kind, line.path, line.above) for line in lines[:1]], [(proof.ABSENT, folder / "missing", False)])
        self.assertTrue(all(isinstance(line, str) for line in lines))
        problems = rollback.proved([folder / "missing"])
        self.assertEqual((problems[0].kind, problems[0].path, problems[0].trustee), (manifest.ABSENT, folder / "missing", None))
        plain = ["X: Modify for Users"]  # a test's stand-in: a plain string counts as a list line, path from the text
        with mock.patch.object(proof, "prove", return_value=plain):
            problems = rollback.proved([Path("X")])
        self.assertEqual((problems[0].kind, str(problems[0].path)), (manifest.RIGHTS, "X"))

    @WINDOWS
    def test_x10_a_list_line_names_the_trustee_and_never_the_owner(self):
        folder = fixtures.temporary(self, "r5x-trustee-")
        self.assertEqual(subprocess.run(["icacls", str(folder), "/grant", f"{USERS}:(M)"], capture_output=True).returncode, 0)
        lines = [line for line in proof.prove([folder]) if line.path == folder]
        self.assertEqual((lines[0].kind, lines[0].trustee), (proof.LIST, USERS))
        self.assertIsNone(lines[0].inherited_from, "an entry of the folder's own")
        root = folder / "root"
        self.assertEqual(rollback.rights_command(folder, root, lines[0].trustee), f'icacls "{folder}" /remove:g {USERS}')
        self.assertNotIn(proof.current_user_sid(), rollback.rights_command(folder, root, lines[0].trustee))
        self.assertEqual(rollback.rights_command(root / "x", root, lines[0].trustee), f'icacls "{root / "x"}" /reset')
        self.assertNotIn("/setowner", rollback.owner_command(folder, root), "measured: /setowner locked the owner out")


class RowTest(real_root.RealRootCase):
    """One test per row added or changed here: the state, the refusal naming the row alone, the printed step
    carried out literally, and a copy that starts; on the real root, with real children."""

    SHORT = "r5x"

    def decide(self) -> list[str]:
        with self.assertRaises(first.Refused) as caught:
            first.decide_repair(self.root, lambda text: None)
        return caught.exception.problems

    def git_env(self) -> dict[str, str]:
        return {"PATH": str(Path(self.tools["git"]).parent), "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0",
                "SYSTEMROOT": os.environ.get("SYSTEMROOT", r"C:\Windows")}

    # -- X1: the layout written before the tools are admitted; config\ gone whole --------------------------------
    def test_x1_the_url_is_typed_and_the_layout_written_before_the_real_tools_admit(self):
        for make_unproven in ((self.root / layout.LAYOUT).unlink,
                              lambda: (self.root / layout.LAYOUT).write_text("{bad", "utf-8"),
                              lambda: (self.root / switch.ROOT_MANIFEST).write_text("{bad", "utf-8")):
            make_unproven()
            self.assertTrue(switch.layout_problems(self.root))
            shutil.rmtree(self.root / start.RUNTIME)  # admitting the tools writes it again
            code, out = self.run_first(answers=("https://example.com/wrong.git", "version"))
            self.assertEqual(code, first.REFUSED, out)
            self.assertIn("Nothing installed", out)
            self.assertFalse((self.root / start.RUNTIME).exists(), "a wrong URL: nothing admitted, nothing written")
            self.assertFalse(switch.layout_problems(self.root) == [], "the layout is written only once the URL is typed back")
            code, out = self.run_first(answers=real_root.REPAIR_UNPROVEN)
            self.assertEqual(code, 0, out)
            self.assertIn("Repaired", out)
            self.assertTrue((self.root / start.RUNTIME / "gitconfig").is_file(), "the real tools.admit ran")
            self.assertNotIn(PLANTED, out)
            self.assertEqual(layout.paths(self.root).origin_url, self.URL)
            self.assertEqual(switch.layout_problems(self.root), [])
            self.assertStarts()

    def test_row_config_absent(self):
        old = self.scratch("old-config")
        checkout = old / "secret-store.json"
        checkout.write_text(json.dumps({"enabled": True}), "utf-8")  # retired: the values are gone from it
        places = {key: str(old / key) for key in first.CLONE_NAMES}
        self.journal((*migrate.BEFORE, *migrate.AFTER), old={"config": str(checkout), **places}, finished="2026-12-06T04:01:00+10:00")
        kept = json.dumps({"enabled": True, "person": "p", "personal_repo_url": "https://example.com/o/s.git"})
        (self.root / "config" / "secret-store.json").write_text(kept, "utf-8")
        self.assertIsNone(first.config_absent(self.root), "config\\ whole: nothing is missing")
        shutil.rmtree(self.root / "config")
        self.assertTrue(switch.layout_problems(self.root))
        problems = self.decide()
        target = self.root / "config" / "secret-store.json"
        line = self.assertRowAlone(" ".join(problems), "config-absent", path=target)
        self.assertTrue(line.startswith("Repair: by hand: "))
        code, out = self.run_first(answers=real_root.REPAIR_UNPROVEN)
        self.assertEqual(code, first.REFUSED, out)
        self.assertIn(line, out, "first.py refuses before the URL is asked")
        self.assertNotIn("Type the URL back", out)
        target.parent.mkdir()  # the step: the configuration written again by hand, then first.py
        target.write_text(kept, "utf-8")
        code, out = self.run_first(answers=real_root.REPAIR_UNPROVEN)
        self.assertEqual(code, 0, out)
        self.assertIn("Repaired", out)
        self.assertEqual(layout.paths(self.root).origin_url, self.URL)
        self.assertEqual(target.read_text("utf-8"), kept)
        self.assertStarts()

    # -- X2: the kinds and the outside rows ---------------------------------------------------------------------
    @WINDOWS
    def test_row_rights_link(self):
        elsewhere = self.scratch("link-target")
        (elsewhere / "kept.txt").write_text("the target stays", "utf-8")
        clone = layout.paths(self.root).personal_clone
        clone.parent.mkdir(parents=True, exist_ok=True)
        done = subprocess.run(f'mklink /J "{clone}" "{elsewhere}"', shell=True, capture_output=True)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        problems = start.verify(self.root)
        self.assertEqual([(p.kind, p.path) for p in rollback.outside_problems(self.root, start, problems)], [(manifest.LINK, clone)])
        code, err = self.refusal(ENTRY)
        self.assertEqual(code, start.REFUSED)
        command = rollback.link_command(clone)
        self.assertRowAlone(err, "rights-link", path=clone, command=command)
        self.assertEqual(command, f'rmdir "{clone}"')
        self.assertNotIn("/reset", err, "a link is not a rights problem: /reset would not replace it")
        self.step(command)  # the printed step, as printed
        self.assertFalse(clone.exists())
        self.assertTrue((elsewhere / "kept.txt").is_file(), "what the link pointed to is untouched")
        self.assertEqual(rollback.link_command(elsewhere / "kept.txt"), f'del "{elsewhere / "kept.txt"}"')
        self.assertStarts()

    def test_row_versions_absent(self):
        shutil.rmtree(self.root / "versions")
        code, err = self.refusal(ENTRY)
        self.assertEqual(code, start.REFUSED)
        self.assertRowAlone(err, "versions-absent")
        self.assertNotIn(" rollback", err)
        code, out = self.run_first()  # the step: first.py builds the copy again
        self.assertEqual(code, 0, out)
        self.assertIn("Repaired", out)
        self.assertEqual(self.current(), (self.second, self.first))
        self.assertEqual(start.verify(self.root), [])
        self.assertStarts()

    def test_x2_the_python_folder_gone_whole_is_created_and_copied_again(self):
        shutil.rmtree(self.root / "python")
        self.assertTrue(first.decide_repair(self.root, lambda text: None), "first.py repairs it instead of refusing")
        code, out = self.run_first()  # the step: first.py creates python\ and copies the Python again
        self.assertEqual(code, 0, out)
        self.assertIn("Repaired", out)
        self.assertNotIn("/reset", out, "before: rights-outside with icacls /reset on a folder not there")
        self.assertEqual(manifest.verify(self.python), [])
        self.assertStarts()

    def test_row_start_absent(self):
        (self.root / start.START).unlink()
        row = agent_update.state_row(self.root)
        command = start.go_back_command(self.root, self.first)
        self.assertEqual(row, recovery.repair("previous-verifies", start, previous=self.first, command=command),
                         "previous verifies: the go-back writes start.py again")
        self.break_previous()
        self.assertTrue(first.decide_repair(self.root, lambda text: None), "first.py repairs it instead of refusing")
        code, out = self.run_first()  # the step: first.py builds the copy again and writes start.py
        self.assertEqual(code, 0, out)
        self.assertTrue((self.root / start.START).is_file())
        self.assertStarts()

    def test_row_data_absent(self):
        old = self.scratch("old-data")
        (old / "credentials.vault").write_bytes(b"ciphertext, never read here")
        self.journal((*migrate.BEFORE, *migrate.AFTER), old={"vault_data": str(old)}, data=["credentials.vault"])
        data = layout.paths(self.root).vault_data
        shutil.rmtree(data, ignore_errors=True)
        problems = rollback.moved_absent(self.root)
        self.assertEqual([(p.kind, p.path) for p in problems], [(manifest.ABSENT, data)])
        code, err = self.refusal(ENTRY)
        self.assertEqual(code, start.REFUSED)
        line = self.assertRowAlone(err, "data-absent", path=data, old=old)
        self.assertIn(line, self.decide()[-1])
        shutil.copytree(old, data)  # the step: the vault data copied back from the old place
        self.assertEqual(rollback.moved_absent(self.root), [])
        self.assertStarts()
        self.journal(migrate.BEFORE[:6], old={"vault_data": str(old)})  # no data recorded: nothing to miss
        shutil.rmtree(data)
        self.assertEqual(rollback.moved_absent(self.root), [])
        self.assertStarts()

    # -- X3: a repair undone by its check ------------------------------------------------------------------------
    def test_row_rebuilt_copy_fails(self):
        self.break_current_verify_only()
        self.break_previous()
        self.push_version("1.1.0", planted=True)  # origin/main: a copy whose autostart writes into its own folder
        code, out = self.run_first()
        self.assertEqual(code, first.REFUSED, out)
        line = self.assertRowAlone(out, "rebuilt-copy-fails")
        self.assertIn("planted-by-autostart.txt", out)
        self.assertEqual(self.current(), (self.second, self.first), "undone whole by the journal")
        self.assertFalse((self.root / switch.JOURNAL).exists())
        self.assertFalse(any(switch.ASIDE in p.name for p in (self.root / "versions").iterdir()), "the failing copy is back")
        self.assertTrue(line.startswith("Repair: by hand: "))
        self.push_version("1.1.0")  # the step: a corrected version pushed to origin, then first.py again
        code, out = self.run_first()
        self.assertEqual(code, 0, out)
        self.assertIn("Repaired", out)
        self.assertStarts()

    def test_x3_a_repair_undone_for_an_outside_reason_prints_the_outside_row(self):
        self.make_partial(self.second)
        outside = self.root / "versions"
        failing = [manifest.Problem(f"{outside}: Users holds a right to change it", outside, manifest.RIGHTS)]
        with self.assertRaises(switch.CheckFailed) as caught:
            switch.repair(self.root, self.second, check=lambda: failing)
        command = rollback.rights_command(outside, self.root)
        row = first.rebuilt_row(self.root, self.second, caught.exception.problems)
        self.assertRowAlone(row, "rights-outside", path=outside, command=command, source="")
        self.assertEqual(self.current(), (self.second, self.first), "undone whole")
        self.assertStarts()

    # -- X4: the repair journal in status; state_row through root_row --------------------------------------------
    def test_x4_status_names_the_repair_row_for_a_repair_journal(self):
        journal = {"files": {}, "format": 1, "from": self.second, "kind": "repair", "steps": ["backup"], "to": self.second}
        (self.root / switch.JOURNAL).write_text(json.dumps(journal), "utf-8")
        said = []
        rollback.status(self.root, start, say=said.append)
        text = "\n".join(said)
        self.assertIn(recovery.repair("repair-journal-left", start), text)
        self.assertNotIn("start.py agent", text, "an agent start would refuse: nothing boots past a repair's journal")
        self.assertEqual(switch.journal_row(self.root), recovery.repair("repair-journal-left", start))
        journal["kind"] = "install"
        (self.root / switch.JOURNAL).write_text(json.dumps(journal), "utf-8")
        self.assertEqual(switch.journal_row(self.root), recovery.repair("journal-left", start, root=self.root))

    def test_x4_state_row_is_root_row(self):
        layout_file = self.root / layout.LAYOUT
        recorded = layout_file.read_bytes()
        layout_file.write_text(layout_file.read_text("utf-8").replace(self.URL, PLANTED), "utf-8")
        self.assertEqual(agent_update.state_row(self.root), recovery.repair("layout-unproven", start),
                         "before: a go-back that layout-unproven then refuses")
        layout_file.write_bytes(recorded)  # byte for byte: write_text would change the line ends
        self.break_current_verify_only()
        command = " ".join(agent_update.go_back_command(self.root))
        self.assertEqual(agent_update.state_row(self.root), recovery.repair("previous-verifies", start, previous=self.first, command=command))

    # -- X5: PORTABLE_VAULT_PATH naming another file; the reminder repeated --------------------------------------
    def test_row_vault_variable_other_file(self):
        base = self.scratch("vault-variable")
        other = base / "other.vault"
        other.write_bytes(b"x")
        with mock.patch.dict(os.environ, {migrate.VAULT_PATH_VARIABLE: str(other)}):
            with self.assertRaises(first.Refused) as caught:
                first.variable_vault_folder(base)
            with self.assertRaises(first.Refused):
                first.old_places(base, say=lambda line: None)
        text = " ".join(caught.exception.problems)
        line = self.assertRowAlone(text, "vault-variable-other-file", name="other.vault", command=recovery.REMOVE_VAULT_VARIABLE)
        self.assertIn(str(other), text)
        self.assertIn('[Environment]::SetEnvironmentVariable("PORTABLE_VAULT_PATH", $null, "User")', line)
        with mock.patch.dict(os.environ, {migrate.VAULT_PATH_VARIABLE: str(base / "Credentials.Vault")}):
            self.assertEqual(first.variable_vault_folder(base), base, "the name compared case folded")
        with mock.patch.dict(os.environ, {migrate.VAULT_PATH_VARIABLE: str(base / "credentials.vault")}):  # the step
            self.assertEqual(first.variable_vault_folder(base), base)
            closing = "\n".join(migrate.closing_lines({}))
        self.assertIn(recovery.REMOVE_VAULT_VARIABLE, closing, "the reminder is repeated, with the command")
        self.assertIn("Remove-Item Env:PORTABLE_VAULT_PATH", closing)
        self.assertNotIn(recovery.REMOVE_VAULT_VARIABLE, "\n".join(migrate.closing_lines({}, variable_set=False)))
        self.assertStarts()

    # -- X6: the places checked before anything is built -----------------------------------------------------------
    def test_x6_differing_places_refuse_before_the_python_copy_the_fetch_and_the_build(self):
        fresh = self.scratch("fresh-profile")  # no copy yet; a journal that records layout.json written at other places
        shutil.copy(self.home / ".gitconfig", fresh / ".gitconfig")
        root = fresh.joinpath(*layout.ROOT_PARTS)
        root.mkdir(parents=True)
        places = first.old_places(self.checkout, say=lambda line: None)
        recorded = {**{key: str(path) for key, path in places.items()}, "personal_clone": str(fresh / "recorded" / "brain-secrets"),
                    "vault_data": str(migrate.old_vault_folder(self.checkout))}
        (root / migrate.JOURNAL).write_text(json.dumps({"steps": list(migrate.BEFORE), "old": recorded}), "utf-8")
        code, out = self.run_first(answers=real_root.FIRST, home=fresh)
        self.assertEqual(code, first.REFUSED, out)
        self.assertIn(recovery.repair("move-places-differ", start, places=f"personal_clone {fresh / 'recorded' / 'brain-secrets'}"), out)
        self.assertNotIn("the old layout keeps working", out)
        self.assertNotIn("Copying Python", out, "refused before the Python copy")
        self.assertNotIn("Fetching origin", out, "before the fetch")
        self.assertNotIn("Building", out, "before the build")
        self.assertStarts()

    # -- X8: current fails, previous verifies ------------------------------------------------------------------------
    def test_x8_first_py_prints_the_go_back_row_when_previous_verifies(self):
        self.break_current_verify_only()
        self.assertEqual(first.repair_needed(self.root), [])
        problems = self.decide()
        command = start.go_back_command(self.root, self.first)
        self.assertRowAlone(" ".join(problems), "previous-verifies", previous=self.first, command=command)
        self.assertNotIn("start.py install", " ".join(problems), "copy-installed would refuse: the copy does not verify")
        code, out = self.run_first()
        self.assertEqual(code, first.REFUSED, out)
        self.assertIn(command, out)
        done = self.ok("rollback", script=self.own_start(self.first))  # the printed step
        self.assertEqual(self.current(), (self.first, self.second))
        self.assertStarts()

    # -- X9: mirror.py and acl.py texts from the table; one row for a failed fetch ------------------------------------
    def test_x9_mirror_check_names_its_row(self):
        """mirror.check's text comes from the table (the row's own test, its step as printed through start.py install,
        is tests/test_r7_z_fixes.py's since round 7, Z2)."""
        bad = mirror.path(self.root)
        real_root.remove_tree(bad)
        bad.mkdir(parents=True)
        (bad / "stray").write_text("x", "utf-8")
        with self.assertRaises(mirror.Refused) as caught:
            mirror.check(self.root, self.git_env())
        self.assertRowAlone(str(caught.exception), "mirror-bad", mirror=bad, root=self.root)

    def test_row_mirror_fetch_refused(self):
        with self.assertRaises(mirror.Refused) as caught:
            mirror.fetch(self.root, self.URL, "+refs/heads/main:refs/remotes/origin/main", self.git_env())
        self.assertRowAlone(str(caught.exception), "mirror-fetch-refused")
        with self.assertRaises(mirror.Refused) as caught:
            mirror.fetch(self.root, PLANTED, layout.REFSPEC, self.git_env())
        self.assertRowAlone(str(caught.exception), "mirror-fetch-refused")
        self.assertIn(PLANTED, str(caught.exception))
        head = mirror.fetch(self.root, self.URL, layout.REFSPEC, self.git_env())  # the step: the pinned origin, the one refspec
        self.assertEqual(head, self.commit_b)
        self.assertStarts()

    def test_x9_a_failed_fetch_prints_one_row(self):
        version = self.offered()
        away = self.origin.with_name("origin-away.git")
        self.origin.rename(away)
        try:
            with self.assertRaises(mirror.Refused) as caught:
                mirror.fetch(self.root, self.URL, layout.REFSPEC, self.git_env())
            self.assertRowAlone(str(caught.exception), "origin-unreachable")
            self.break_current_verify_only()
            self.break_previous()
            code, out = self.run_first(version=version)  # first.py's repair install: the one row, not a second one
            self.assertEqual(code, first.REFUSED, out)
            self.assertRowAlone(out, "origin-unreachable")
        finally:
            away.rename(self.origin)

    # -- X10: the trustee in /remove:g, from the real proof -----------------------------------------------------------
    @WINDOWS
    def test_x10_the_remove_line_names_the_trustee_the_proof_objects_to(self):
        above = self.root.parent  # .portable-ai-brain, a folder above the root: it keeps its own list
        done = subprocess.run(["icacls", str(above), "/grant", f"{USERS}:(D)"], capture_output=True)
        self.assertEqual(done.returncode, 0, done.stdout)
        problems = start.verify(self.root)
        outside = rollback.outside_problems(self.root, start, problems)
        self.assertEqual([(p.path, p.kind, p.trustee, p.inherited_from) for p in outside], [(above, manifest.RIGHTS, USERS, None)])
        code, err = self.refusal(ENTRY)
        self.assertEqual(code, start.REFUSED)
        command = f'icacls "{above}" /remove:g {USERS}'
        self.assertRowAlone(err, "rights-outside", path=above, command=command, source="")
        self.assertNotIn(proof.current_user_sid(), err, "never the owner's own account")
        self.step(command)  # the printed step, as printed
        self.assertEqual(start.verify(self.root), [])
        self.assertStarts()

    # -- X11: an unreadable current.json ---------------------------------------------------------------------------------
    def test_x11_an_unreadable_current_json_gets_the_absent_row_and_no_repair(self):
        for bad in ("{bad", json.dumps({"current": "..\\x", "previous": None}), json.dumps(["list"])):
            (self.root / "current.json").write_text(bad, "utf-8")
            self.assertEqual(first.current_json_state(self.root), "unreadable")
            content = first.current_json_to_write(self.root)
            self.assertEqual(json.loads(content)["current"], self.second)
            problems = self.decide()
            line = self.assertRowAlone(" ".join(problems), "current-json-absent", root=self.root, content=content)
            code, out = self.run_first()
            self.assertEqual(code, first.REFUSED, out)
            self.assertIn(line, out, "the repair install never runs on it")
            self.assertFalse(any(switch.ASIDE in p.name for p in (self.root / "versions").iterdir()))
            printed = re.search(r"content: (\{.*?\}), then start again", line).group(1)  # the step
            (self.root / "current.json").write_text(printed, "utf-8")
            self.assertStarts()
        from secret_store.repo import repo_lock

        (self.root / "current.json").write_text("{bad", "utf-8")
        held = repo_lock(self.root / start.LOCK, timeout=1.0)
        held.__enter__()
        try:
            self.assertTrue(start.lock_held(self.root))
            code, err = self.refusal(ENTRY)  # the lock is this process's: another process holds it
            self.assertRowAlone(err, "install-running")
            self.assertNotIn("overwrite", err)
        finally:
            held.__exit__(None, None, None)
        self.assertFalse(start.lock_held(self.root))
        code, err = self.refusal(ENTRY)
        self.assertRowAlone(err, "current-json-unreadable", root=self.root)


if __name__ == "__main__":
    unittest.main()
