"""Stage 4 review round 9, packet BB: Low 1 to 5 of CHECK-round8.md (the targeted check of packet AA).

BB1 (AA3): on a root the Vault already ran from (migration.json holds `launched`) without current.json, guard_checkout
refuses with the row first.py prints there (layout.relaunch_refusal, the reader's relaunch_problem) also when
config\\layout.json can be read, the usual case after current-json-no-copy's del; never installed_command, which names a
start.py and a Python that are not there. BB2 (AA1(a)): migration.json is read as layout.json_text reads (UTF-8 with or
without a byte-order mark, UTF-16 with one, as Windows PowerShell 5.1's `>` and Out-File write it), by migrate.journal and
rollback's two readers; a file that is there and does not parse is said to be there ("cannot be read"), not "does not
exist". BB3 (AA1(b)): copy_config refuses to replace a config\\secret-store.json that holds another configuration,
naming both files and the differing keys (move_guards.replace_guard), with layout-before-data's finished variant. BB4:
migrate.finish with again records `data` from what data\\ holds when the journal records none (the one written by hand),
so data-absent fires afterwards. BB5 (AA4): first.py calls layout_recorded before check_places, so a `layout` it records
for a crashed move is checked before the fetch and the build.

Every test here failed on the code before the fixes. The row tests run on the real root (tests/real_root.py) with real
children and carry out the printed step as printed; admit_tools, BOOT, check_interpreter, RUN_ENTRY and verify are never
replaced."""
from __future__ import annotations

import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import base64
import inspect
import json
import os
import re
import shutil
import subprocess
import sys
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import test_install_4b_unit as fixtures  # noqa: E402  (temporary folders)
import real_root  # noqa: E402  (the real installed root, Y3)
import portable_vault  # noqa: E402
from install import first, layout, migrate, move_guards, recovery, rollback, start  # noqa: E402
from secret_store import store_ops  # noqa: E402

ENTRY = real_root.ENTRY
VAULT = b"ciphertext, never read here"
LIVE_CONFIG = {"computer": "fixture-pc", "enabled": True, "person": "fixture",
               "personal_repo_url": "https://example.com/owner/brain-secrets.git",
               "team_repo_url": "https://example.com/team/brain-team-secrets.git"}  # fictional
OLD_CONFIG = {key: value for key, value in LIVE_CONFIG.items() if key != "team_repo_url"}  # the copy a session holds
CHANGED = [SCRIPTS / "install" / name for name in ("first.py", "layout.py", "migrate.py", "move_guards.py", "rollback.py")]
CHANGED += [SCRIPTS / "portable_vault.py", HERE / "test_r8_aa_fixes.py", Path(__file__)]
POWERSHELL_51 = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "System32" / "WindowsPowerShell" / "v1.0" / "powershell.exe"


def powershell_51_write(content: str, path: Path) -> bytes:
    """content written to path by Windows PowerShell 5.1's `>`, as the owner would type it; the bytes written."""
    script = f"'{content.replace(chr(39), chr(39) * 2)}' > '{str(path).replace(chr(39), chr(39) * 2)}'"
    done = subprocess.run([str(POWERSHELL_51), "-NoProfile", "-NonInteractive", "-EncodedCommand",
                           base64.b64encode(script.encode("utf-16-le")).decode("ascii")],
                          capture_output=True, text=True, timeout=120)
    if done.returncode != 0:
        raise AssertionError(f"Windows PowerShell 5.1 did not write {path}: {done.stdout}{done.stderr}")
    return path.read_bytes()


def plan_for(root: Path, source: Path, config: dict) -> migrate.Plan:
    """A move whose old configuration file is source holding config (copy_config reads nothing else)."""
    return migrate.Plan(root=root, brain_root=root / "checkout", origin_url="file:///C:/origin.git",
                        old={"config": source}, new={}, config=dict(config))


class StaticTest(unittest.TestCase):
    """The units of BB1 to BB5, and the files under 800 lines."""

    def test_the_files_stay_under_800_lines_without_an_em_dash_or_the_word(self):
        for path in CHANGED:
            text = path.read_text("utf-8")
            self.assertLess(len(text.splitlines()), 800, path.name)
            self.assertNotIn("\u2014", text, path.name)
            self.assertNotIn("sta" + "ff", text.lower(), path.name)

    def test_bb1_relaunch_refusal_only_on_a_launched_root_without_current_json(self):
        root = fixtures.temporary(self, "r9bb-relaunch-")
        self.assertIsNone(layout.relaunch_refusal(root), "nothing there")
        (root / migrate.JOURNAL).write_text(migrate.LAUNCHED_JOURNAL, "utf-8")
        self.assertEqual(layout.relaunch_refusal(root), layout.relaunch_problem(root))
        (root / layout.CURRENT).write_text(json.dumps({"current": "1.0.0-" + "a" * 12}), "utf-8")
        self.assertIsNone(layout.relaunch_refusal(root), "installed: installed_command is the step")
        self.assertIn("layout.relaunch_refusal(paths.root)", inspect.getsource(portable_vault.guard_checkout))

    def test_bb2_the_journal_is_read_with_a_byte_order_mark_and_as_utf_16(self):
        root = fixtures.temporary(self, "r9bb-journal-")
        file = root / migrate.JOURNAL
        for encoding in ("utf-8-sig", "utf-16", "utf-16-le", "utf-16-be"):
            text = migrate.LAUNCHED_JOURNAL + "\r\n"
            raw = text.encode(encoding)
            if encoding == "utf-16-le":
                raw = b"\xff\xfe" + raw
            elif encoding == "utf-16-be":
                raw = b"\xfe\xff" + raw
            file.write_bytes(raw)
            self.assertEqual(migrate.journal(root), {"steps": ["launched"]}, encoding)
            self.assertTrue(layout.vault_lives(root), encoding)
            self.assertTrue(migrate.done(root, "launched"), encoding)
        file.write_bytes(json.dumps({"steps": ["data"], "old": {"vault_data": str(root / "old")}}).encode("utf-16"))
        self.assertEqual(rollback._journal_old(root), {"vault_data": root / "old"}, "rollback reads it as migrate does")
        file.write_bytes(b"\x80\x81 not json")
        self.assertIsNone(migrate.journal(root))
        with self.assertRaises(ValueError):
            layout.json_text(file)

    def test_bb2_a_journal_that_is_there_and_does_not_parse_is_said_so(self):
        root = fixtures.temporary(self, "r9bb-unread-")
        (root / "data").mkdir()
        (root / "data" / "credentials.vault").write_bytes(VAULT)
        with self.assertRaises(migrate.Refused) as caught:
            migrate.first_install_guard(root)
        self.assertIn(f"{root / migrate.JOURNAL} does not exist (", str(caught.exception))
        (root / migrate.JOURNAL).write_bytes(b"\x00{bad")
        with self.assertRaises(migrate.Refused) as caught:
            migrate.first_install_guard(root)
        self.assertIn(f"{root / migrate.JOURNAL} cannot be read (", str(caught.exception))
        self.assertNotIn("does not exist (", str(caught.exception))
        source = root / "checkout-secret-store.json"
        source.write_text(json.dumps(store_ops.RETIRED_CONFIG), "utf-8")
        (root / "config").mkdir()
        (root / "config" / "secret-store.json").write_text(json.dumps(LIVE_CONFIG), "utf-8")
        with self.assertRaises(migrate.Refused) as caught:
            migrate.retired_source_guard(root, source)
        self.assertIn(f"{root / migrate.JOURNAL} cannot be read while the Vault already ran from {root}", str(caught.exception))
        (root / migrate.JOURNAL).write_bytes(migrate.LAUNCHED_JOURNAL.encode("utf-16"))
        self.assertIsNone(migrate.retired_source_guard(root, source), "the journal written in PowerShell 5.1 is followed")

    def test_bb3_copy_config_never_replaces_another_configuration(self):
        root = fixtures.temporary(self, "r9bb-config-")
        source = root / "checkout" / "secret-store.json"
        source.parent.mkdir()
        source.write_text(json.dumps({**OLD_CONFIG, "personal_clone": str(root / "old")}), "utf-8")
        target = root / "config" / "secret-store.json"
        plan_ = plan_for(root, source, {**OLD_CONFIG, "personal_clone": str(root / "old")})
        self.assertEqual(migrate.copy_config(plan_), target, "no target: copied")
        self.assertEqual(json.loads(target.read_text("utf-8")), OLD_CONFIG, "without the clone keys")
        self.assertEqual(migrate.copy_config(plan_), target, "the same configuration (a rerun): copied again")
        for held, keys in ((LIVE_CONFIG, "the keys team_repo_url differ"),
                           ({**OLD_CONFIG, "person": "changed"}, "the keys person differ")):
            target.write_text(json.dumps(held, indent=2) + "\n", "utf-8")
            before = target.read_bytes()
            with self.assertRaises(migrate.Refused) as caught:
                migrate.copy_config(plan_)
            text = str(caught.exception)
            self.assertIn(f"{target} holds another configuration than the one the move would copy over it from {source} "
                          f"({keys})", text)
            self.assertTrue(text.endswith(move_guards.finished_row(root)), text)
            self.assertEqual(text.count("Repair:"), 1)
            self.assertNotIn("fixture-pc", text, "no value is shown")
            self.assertEqual(target.read_bytes(), before, "nothing is touched")
        target.write_bytes(b"{not json")
        with self.assertRaises(migrate.Refused) as caught:
            migrate.copy_config(plan_)
        self.assertIn("(it cannot be read as an object)", str(caught.exception))
        self.assertEqual(target.read_bytes(), b"{not json")

    def test_bb5_first_py_records_layout_before_it_checks_the_places(self):
        text = inspect.getsource(first.install_and_move)
        self.assertLess(text.index("migrate.layout_recorded(move)"), text.index("migrate.check_places(move)"))
        self.assertLess(text.index("migrate.check_places(move)"), text.index("private_python(root, say"), "before the build")


class RowTest(real_root.RealRootCase):
    """BB1 to BB5 on the real root, each through first.py or start.py as a child, the printed step as printed."""

    SHORT = "r9bb"

    def not_installed(self) -> None:
        """As test_r8_aa_fixes.RowTest.not_installed: no copy installed, both version folders .partial, one removed."""
        (self.root / layout.CURRENT).unlink()
        for name in (self.first, self.second):
            os.rename(self.root / "versions" / name, self.root / "versions" / f"{name}.partial")
        real_root.remove_tree(self.root / "versions" / f"{self.first}.partial")

    def empty_held(self) -> None:
        for item in (self.root / "data").iterdir() if (self.root / "data").is_dir() else []:
            if item.is_file():
                item.unlink()
        real_root.remove_tree(self.root / "clones")

    def checkout_config(self, config: dict) -> Path:
        source = self.checkout / first.CONFIG_RELATIVE
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text(json.dumps(config) + "\n", "utf-8")
        return source

    def finished_refusal(self) -> tuple[str, Path, Path]:
        """AA1's state (the checkout's file retired, the root's live, the journal deleted by hand) through first.py: the
        finished variant printed; (its line, the checkout's file, the root's file)."""
        self.not_installed()
        (self.root / migrate.JOURNAL).unlink()
        source = self.checkout_config(store_ops.RETIRED_CONFIG)
        target = self.root / "config" / "secret-store.json"
        target.write_text(json.dumps(LIVE_CONFIG, indent=2) + "\n", "utf-8")
        self.empty_held()
        code, out = self.run_first(answers=real_root.FIRST)
        self.assertEqual(code, first.REFUSED, out)
        line = self.assertRowAlone(out, "layout-before-data", variant="finished", path=self.root / layout.LAYOUT,
                                   journal=self.root / migrate.JOURNAL, content=migrate.LAUNCHED_JOURNAL)
        return line, source, target

    def printed_content(self, line: str) -> str:
        return re.search(r"content: (\{.*?\}), then run first.py again", line).group(1)

    def assertInstalledAgain(self, out: str) -> None:
        self.assertIn(f"Installed {self.second}", out)
        self.assertIn("holds `launched`: the migration is over", out)
        self.assertIn("finished", migrate.journal(self.root)["steps"])

    # -- BB1 --------------------------------------------------------------------------------------------------------
    def test_bb1_the_checkout_guard_names_current_json_when_the_layout_can_be_read(self):
        (self.root / layout.CURRENT).unlink()  # current-json-no-copy's del: config\layout.json stays readable
        self.assertIsNotNone(layout.paths(self.root))
        environ = self.environment(self.home)
        content = first.current_json_to_write(self.root)
        with self.assertRaises(portable_vault.CredentialError) as caught:
            portable_vault.guard_checkout("brain_secrets.py", ["status"], environ=environ,
                                          here=self.checkout_scripts() / "brain_secrets.py")
        line = str(caught.exception)
        self.assertIn(recovery.repair("current-json-absent", start, root=self.root, content=content), line)
        self.assertEqual(real_root.table_repairs(line), 1, line)
        self.assertNotIn("start.py' cli", line, "not installed_command: no current copy is there to run it")
        printed = re.search(r"content: (\{.*?\}), then start again", line).group(1)
        (self.root / layout.CURRENT).write_text(printed, "utf-8")  # the step, as printed
        self.assertStarts()
        (self.root / "brain-vault.cmd").unlink(missing_ok=True)  # the switch writes it; first the case without it
        with self.assertRaises(portable_vault.CredentialError) as caught:
            portable_vault.guard_checkout("brain_secrets.py", ["status"], environ=environ,
                                          here=self.checkout_scripts() / "brain_secrets.py")
        line = str(caught.exception)
        self.assertIn("Run: brain-vault brain_secrets.py status", line)
        self.assertIn(portable_vault.installed_command(self.root, ["brain_secrets.py", "status"]), line,
                      "the long line while brain-vault.cmd does not exist yet")
        (self.root / "brain-vault.cmd").write_text("rem launcher", "utf-8")  # launcher exists: short brain-vault line
        with self.assertRaises(portable_vault.CredentialError) as caught:
            portable_vault.guard_checkout("brain_secrets.py", ["status"], environ=environ,
                                          here=self.checkout_scripts() / "brain_secrets.py")
        line = str(caught.exception)
        self.assertIn("Run: brain-vault brain_secrets.py status", line)
        self.assertNotIn("start.py' cli", line)

    # -- BB2 --------------------------------------------------------------------------------------------------------
    def test_bb2_the_journal_written_by_windows_powershell_5_1_is_followed(self):
        line, source, target = self.finished_refusal()
        before = (target.read_bytes(), source.read_bytes())
        raw = powershell_51_write(self.printed_content(line), self.root / migrate.JOURNAL)  # the step, in PowerShell 5.1
        self.assertTrue(raw.startswith(b"\xff\xfe"), raw[:8])
        code, out = self.run_first(answers=real_root.LAUNCHED)
        self.assertEqual(code, 0, out)
        self.assertNotIn("does not exist while the Vault already ran", out)
        self.assertInstalledAgain(out)
        self.assertEqual((target.read_bytes(), source.read_bytes()), before, "nothing of the move runs")
        self.assertStarts()

    # -- BB3 --------------------------------------------------------------------------------------------------------
    def test_bb3_an_old_checkout_configuration_never_replaces_the_live_one(self):
        self.not_installed()
        (self.root / migrate.JOURNAL).unlink()  # M1's state, from a session copy whose secret-store.json is not retired
        (self.root / layout.LAYOUT).unlink()
        self.empty_held()
        source = self.checkout_config(OLD_CONFIG)
        target = self.root / "config" / "secret-store.json"
        target.write_text(json.dumps(LIVE_CONFIG, indent=2) + "\n", "utf-8")
        before = target.read_bytes()
        code, out = self.run_first(answers=real_root.FIRST)
        self.assertEqual(code, first.REFUSED, out)
        line = self.assertRowAlone(out, "layout-before-data", variant="finished", path=self.root / layout.LAYOUT,
                                   journal=self.root / migrate.JOURNAL, content=migrate.LAUNCHED_JOURNAL)
        self.assertIn(f"{target} holds another configuration than the one the move would copy over it from {source} "
                      "(the keys team_repo_url differ)", out)
        self.assertEqual(target.read_bytes(), before, "the live configuration stands")
        (self.root / migrate.JOURNAL).write_text(self.printed_content(line), "utf-8")  # the step, as printed
        code, out = self.run_first(answers=real_root.LAUNCHED)
        self.assertEqual(code, 0, out)
        self.assertInstalledAgain(out)
        self.assertEqual(target.read_bytes(), before)
        self.assertStarts()

    # -- BB4 --------------------------------------------------------------------------------------------------------
    def test_bb4_the_journal_written_by_hand_records_the_data_so_data_absent_fires(self):
        line, _source, _target = self.finished_refusal()
        vault = self.root / "data" / "credentials.vault"
        vault.write_bytes(VAULT)
        (self.root / migrate.JOURNAL).write_text(self.printed_content(line), "utf-8")  # the step, as printed
        code, out = self.run_first(answers=real_root.LAUNCHED)
        self.assertEqual(code, 0, out)
        self.assertInstalledAgain(out)
        self.assertEqual(migrate.journal(self.root)["data"], ["credentials.vault"])
        saved = self.scratch("saved")
        shutil.copy2(vault, saved / "credentials.vault")
        real_root.remove_tree(self.root / "data")
        code, err = self.refusal(ENTRY)
        self.assertEqual(code, start.REFUSED, err)
        self.assertRowAlone(err, "data-absent", path=self.root / "data", old="the old vault folder")
        (self.root / "data").mkdir()  # the step: the vault data copied back by hand, then start again
        shutil.copy2(saved / "credentials.vault", vault)
        self.assertStarts()
        self.assertEqual(vault.read_bytes(), VAULT)

    # -- BB5 --------------------------------------------------------------------------------------------------------
    def test_bb5_places_that_differ_from_a_crashed_moves_record_refuse_before_the_build(self):
        self.not_installed()
        data = migrate.journal(self.root)
        recorded = data["old"]["personal_clone"]
        data = {key: value for key, value in data.items() if key not in migrate.RECORDED_DATA and key != "finished"}
        data["steps"] = list(migrate.BEFORE[:7])  # a crash after the data step and layout.write, before record("layout")
        data["data"] = []
        (self.root / migrate.JOURNAL).write_text(json.dumps(data, indent=2), "utf-8")
        self.assertTrue((self.root / layout.LAYOUT).is_file())
        elsewhere = self.scratch("elsewhere") / "brain-secrets"
        source = self.checkout_config({"personal_clone": str(elsewhere)})
        code, out = self.run_first(answers=real_root.FIRST)
        self.assertEqual(code, first.REFUSED, out)
        self.assertRowAlone(out, "move-places-differ", places=f"personal_clone {recorded}")
        self.assertNotIn("Fetching origin", out, "met before the fetch")
        self.assertNotIn("Building", out, "and before the build")
        self.assertIn("layout", migrate.journal(self.root)["steps"], "the crash's layout.json counts as recorded")
        source.write_text(json.dumps({"personal_clone": recorded}) + "\n", "utf-8")  # the step: the recorded place back
        code, out = self.run_first(answers=real_root.FIRST)
        self.assertEqual(code, 0, out)
        self.assertIn(f"Installed {self.second}", out)
        self.assertStarts()


if __name__ == "__main__":
    unittest.main()
