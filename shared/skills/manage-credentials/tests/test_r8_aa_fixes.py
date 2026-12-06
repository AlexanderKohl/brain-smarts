"""Stage 4 review round 8, packet AA, fixes AA1 to AA5 (FIXES-round8.md "After the paper check" and
PAPER-CHECK-round8.md; findings M1 and L2 to L5 of REVIEW-round7.md).

AA1 (M1): when the checkout's secret-store.json is the retired {"enabled": true} while the root's config\\secret-store.json
holds the configuration (the Vault already ran from this root), a first install that would copy the one over the other
(copy_config, until `layout` is recorded) refuses before the build, beside first_install_guard, with layout-before-data's
`finished` variant: the exact migration.json to write by hand (steps holding `launched`), then first.py, which takes Z1's
path and copies nothing; copy-out-and-empty stays the step for a move that never finished. AA2 (L2): mirror-bad's ending
comes from the caller: first.py passes "run first.py again", callers that pass none (start.py install, the tray's watcher,
the page's offer) get the table's default "<root>\\start.py install". AA3 (L3): layout.vault_lives(root), current.json or
a journal holding `launched` (an unreadable journal reads as not launched), used by the three readers alone
(portable_vault.installed_layout, store_ops.installed_layout, tools.admit), never by layout.installed or first.py: on such
a root without current.json a checkout command refuses with the row first.py prints there (current-json-absent with its
file when versions\\ holds a whole copy, else layout-unproven), not installed_command. AA4 (L4): with no layout.json the
guard prints the row's `no-layout` variant, without a del; with a journal the row is met before the build (first.py calls
layout_recorded after check_places). AA5 (L5): CREDENTIAL_WHEELHOUSE naming a folder that is not there refuses, naming
both; an empty value counts as unset.

Every test here failed on the code before the fixes. The row tests run on the real root (tests/real_root.py) with real
children and carry out the printed step as printed; admit_tools, BOOT, check_interpreter, RUN_ENTRY and verify are never
replaced."""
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
import real_root  # noqa: E402  (the real installed root, Y3)
import agent_update  # noqa: E402
import portable_vault  # noqa: E402
from install import deps, first, layout, migrate, mirror, recovery, rollback, start, tools  # noqa: E402
from secret_store import store_ops  # noqa: E402
from secret_store.errors import SecretStoreError  # noqa: E402

ENTRY = real_root.ENTRY
WINDOWS = real_root.WINDOWS
VAULT = b"ciphertext, never read here"
LIVE_CONFIG = {"computer": "fixture-pc", "enabled": True, "person": "fixture",
               "personal_repo_url": "https://example.com/owner/brain-secrets.git"}  # fictional, as store_values reads it
CHANGED = [SCRIPTS / "install" / name for name in ("first.py", "migrate.py", "mirror.py", "recovery.py", "layout.py", "deps.py",
                                                    "tools.py")]
CHANGED += [SCRIPTS / "portable_vault.py", SCRIPTS / "secret_store" / "store_ops.py", HERE / "test_r7_z_fixes.py", Path(__file__)]
NETWORK = "check the network; a hash mismatch means the lock or the package index changed"
# The checkout's admit_tools as a child (AA3): the real tools.admit through start.admit_tools, nothing replaced.
ADMIT_DRIVER = r'''
import sys
scripts, root = sys.argv[1], sys.argv[2]
sys.path.insert(0, scripts)
from install import start
try:
    start.admit_tools(root)
except start.Refused as exc:
    print("\n".join(exc.problems))
    sys.exit(start.REFUSED)
print("admitted")
'''


def launched_root(case, prefix: str) -> Path:
    """A temporary root whose migration.json holds `launched` and nothing else of an install."""
    root = fixtures.temporary(case, prefix)
    (root / migrate.JOURNAL).write_text(migrate.LAUNCHED_JOURNAL, "utf-8")
    return root


class StaticTest(unittest.TestCase):
    """The units of AA1 to AA5, the callers read from the source, and the files under 800 lines."""

    def test_the_files_stay_under_800_lines_without_an_em_dash_or_the_word(self):
        for path in CHANGED:
            text = path.read_text("utf-8")
            self.assertLess(len(text.splitlines()), 800, path.name)
            self.assertNotIn("\u2014", text, path.name)
            self.assertNotIn("sta" + "ff", text.lower(), path.name)

    # -- AA1: the retired source over a live target -------------------------------------------------------------------------
    def test_aa1_a_retired_source_over_a_live_target_refuses_with_the_finished_variant_before_any_copy(self):
        root = fixtures.temporary(self, "r8aa-retired-")
        source = root / "checkout" / "secret-store.json"
        source.parent.mkdir()
        target = root / "config" / "secret-store.json"
        target.parent.mkdir()
        self.assertFalse(migrate.retired_source(root, source), "neither file: nothing to compare")
        source.write_text(json.dumps(store_ops.RETIRED_CONFIG), "utf-8")
        self.assertFalse(migrate.retired_source(root, source), "no target: a first install is not hurt")
        target.write_text(json.dumps(store_ops.RETIRED_CONFIG), "utf-8")
        self.assertFalse(migrate.retired_source(root, source), "a retired target holds nothing to lose")
        target.write_text(json.dumps(LIVE_CONFIG), "utf-8")
        self.assertTrue(migrate.retired_source(root, source))
        self.assertFalse(migrate.retired_source(root, None))
        source.write_text(json.dumps({"enabled": True, "person": "fixture"}), "utf-8")
        self.assertFalse(migrate.retired_source(root, source), "a source that names a person is live: copied, as before")
        source.write_text(json.dumps(store_ops.RETIRED_CONFIG), "utf-8")
        with self.assertRaises(migrate.Refused) as caught:
            migrate.retired_source_guard(root, source)
        text = str(caught.exception)
        line = recovery.repair("layout-before-data", start, variant="finished", path=root / layout.LAYOUT,
                               journal=root / migrate.JOURNAL, content=migrate.LAUNCHED_JOURNAL)
        self.assertIn(line, text)
        self.assertEqual(text.count("Repair:"), 1)
        self.assertIn(f"{root / migrate.JOURNAL} does not exist while the Vault already ran from {root}", text)
        self.assertIn('{"steps": ["launched"]}', line)
        self.assertNotIn("del ", line)
        self.assertNotIn("copy what you want out", line)
        self.assertEqual(json.loads(target.read_text("utf-8")), LIVE_CONFIG, "nothing is touched")
        (root / migrate.JOURNAL).write_text(json.dumps({"steps": ["shown", "checked"]}), "utf-8")
        with self.assertRaises(migrate.Refused) as caught:  # a journal before `layout`: copy_config would still run
            migrate.retired_source_guard(root, source)
        self.assertIn("does not record config\\layout.json", str(caught.exception))
        for steps in (list(migrate.BEFORE), ["launched"]):  # no copy follows: nothing refused
            (root / migrate.JOURNAL).write_text(json.dumps({"steps": steps}), "utf-8")
            self.assertIsNone(migrate.retired_source_guard(root, source), steps)
        self.assertEqual(json.loads(migrate.LAUNCHED_JOURNAL), {"steps": ["launched"]})
        text = inspect.getsource(first.install_and_move)
        self.assertLess(text.index("migrate.retired_source_guard(root, brain_root / CONFIG_RELATIVE)"),
                        text.index("migrate.first_install_guard(root)"), "checked beside the guard, the source first")
        self.assertLess(text.index("migrate.first_install_guard(root)"), text.index("Fetching origin"), "before the build")

    # -- AA2: the ending comes from the caller --------------------------------------------------------------------------------
    def test_aa2_mirror_bad_ends_with_the_callers_ending_or_the_tables_default(self):
        bad, root = Path("C:/r/mirror/brain.git"), Path("C:/r")
        self.assertEqual(recovery.repair("mirror-bad", start, mirror=bad, root=root),
                         'Repair: by hand: remove it (rmdir /s /q "C:\\r\\mirror\\brain.git"), then C:\\r\\start.py install')
        self.assertEqual(recovery.repair("mirror-bad", start, mirror=bad, root=root, ending=mirror.FIRST_AGAIN),
                         'Repair: by hand: remove it (rmdir /s /q "C:\\r\\mirror\\brain.git"), then run first.py again')
        self.assertEqual(mirror.FIRST_AGAIN, "run first.py again")
        self.assertIn("(ending unless given: {root}\\start.py install)", recovery.markdown(start), "the default is in the table")
        for function in (mirror.check, mirror.create, mirror.fetch):
            self.assertIsNone(inspect.signature(function).parameters["ending"].default, function.__name__)
        text = inspect.getsource(first.install_and_move)
        self.assertIn("mirror.create(root, git_env, ending=mirror.FIRST_AGAIN)", text)
        self.assertIn("mirror.fetch(root, url, layout.REFSPEC, git_env, ending=mirror.FIRST_AGAIN)", text)
        self.assertNotIn("ending=", inspect.getsource(rollback.install_locked), "start.py install passes none: the default")
        self.assertNotIn("ending=", inspect.getsource(agent_update), "the tray's watcher and the page's offer pass none")

    # -- AA3: vault_lives, for the readers alone ----------------------------------------------------------------------------
    def test_aa3_vault_lives_reads_current_json_or_a_launched_journal_and_an_unreadable_journal_as_not_launched(self):
        root = fixtures.temporary(self, "r8aa-lives-")
        self.assertFalse(layout.vault_lives(root))
        (root / migrate.JOURNAL).write_text("{bad", "utf-8")
        self.assertFalse(layout.vault_lives(root), "an unreadable journal reads as not launched")
        (root / migrate.JOURNAL).write_text(json.dumps({"steps": list(migrate.BEFORE) + ["switched", "resynced", "retired"]}), "utf-8")
        self.assertFalse(layout.vault_lives(root), "before `launched` nothing changes")
        (root / migrate.JOURNAL).write_text(migrate.LAUNCHED_JOURNAL, "utf-8")
        self.assertTrue(layout.vault_lives(root))
        self.assertFalse(layout.installed(root), "installed stays on current.json: first.py's branches are unchanged")
        with self.assertRaises(layout.NotInstalled):
            layout.paths(root)
        (root / migrate.JOURNAL).unlink()
        (root / layout.CURRENT).write_text(json.dumps({"current": "1.0.0-" + "a" * 12}), "utf-8")
        self.assertTrue(layout.vault_lives(root))
        self.assertNotIn("vault_lives", inspect.getsource(first), "never first.py")
        self.assertNotIn("vault_lives", inspect.getsource(layout.installed))
        for reader in (portable_vault.installed_layout, store_ops.installed_layout, tools.admit):
            self.assertIn("layout.vault_lives(root)", inspect.getsource(reader), reader.__module__)

    def test_aa3_on_a_launched_root_without_current_json_the_readers_refuse_with_the_row_first_py_prints(self):
        root = launched_root(self, "r8aa-relaunch-")
        line = layout.relaunch_problem(root)
        self.assertIn(f"{root / layout.CURRENT} is absent while {root / migrate.JOURNAL} holds `launched`", line)
        self.assertTrue(line.endswith(recovery.repair("layout-unproven", start)), "no whole copy: first.py from the checkout")
        self.assertEqual(line.count("Repair:"), 1)
        (root / "versions" / ("1.0.0-" + "a" * 12)).mkdir(parents=True)
        content = first.current_json_to_write(root)
        self.assertIsNotNone(content)
        line = layout.relaunch_problem(root)
        self.assertTrue(line.endswith(recovery.repair("current-json-absent", start, root=root, content=content)), line)
        self.assertNotIn("start.py' cli", line, "never installed_command: no python and no start.py are there")

    # -- AA4: the variant without del, inside the table ---------------------------------------------------------------------
    def test_aa4_the_no_layout_variant_has_no_del_and_the_row_is_met_before_the_build(self):
        held = migrate.held_values(["data\\ (credentials.vault)"])
        plain = recovery.repair("layout-before-data", start, path=Path("C:/r/config/layout.json"), **held)
        without = recovery.repair("layout-before-data", start, variant="no-layout", path=Path("C:/r/config/layout.json"), **held)
        self.assertIn('del "C:\\r\\config\\layout.json"', plain)
        self.assertNotIn("del ", without)
        self.assertNotIn("layout.json", without)
        self.assertTrue(without.startswith("Repair: by hand: copy what you want out of data\\ (credentials.vault) and empty them, then run first.py again"))
        self.assertTrue(without.endswith("and start again"), "the way back stays")
        self.assertIn("no-layout", recovery.rows(start)["layout-before-data"]["variants"], "inside the table")
        self.assertIn("(variant no-layout: ", recovery.markdown(start))
        root = fixtures.temporary(self, "r8aa-guard-")
        (root / "data").mkdir()
        (root / "data" / "credentials.vault").write_bytes(VAULT)
        with self.assertRaises(migrate.Refused) as caught:
            migrate.first_install_guard(root)
        self.assertIn("does not exist either", str(caught.exception))
        self.assertNotIn("del ", str(caught.exception))
        layout.write(root, round3.URL)
        with self.assertRaises(migrate.Refused) as caught:
            migrate.first_install_guard(root)
        self.assertIn(f'del "{root / layout.LAYOUT}"', str(caught.exception))
        text = inspect.getsource(first.install_and_move)
        self.assertLess(text.index("migrate.layout_recorded(move)"), text.index("migrate.check_places(move)"), "round 9, BB5")
        self.assertLess(text.index("migrate.check_places(move)"), text.index("private_python(root, say"), "before the Python copy, the fetch and the build")
        self.assertIn("layout_recorded(plan_)", inspect.getsource(migrate.move), "and still at the move")

    # -- AA5: a wheelhouse that is not there --------------------------------------------------------------------------------
    def test_aa5_a_wheelhouse_that_is_not_there_refuses_naming_it_and_an_empty_value_is_unset(self):
        folder = fixtures.temporary(self, "r8aa-wheels-")
        missing = folder / "none"
        for environ in ({}, {deps.WHEELHOUSE_VARIABLE: ""}):
            self.assertIsNone(deps.wheelhouse_folder(environ), environ)
            self.assertEqual(deps.wheelhouse_arguments(environ), [], environ)
            self.assertEqual(deps.install_repair(environ), NETWORK, environ)
        self.assertEqual(deps.wheelhouse_folder({deps.WHEELHOUSE_VARIABLE: str(folder)}), str(folder))
        for function in (deps.wheelhouse_folder, deps.wheelhouse_arguments, deps.install_repair):
            with self.assertRaises(deps.Refused) as caught:
                function({deps.WHEELHOUSE_VARIABLE: str(missing)})
            self.assertIn(f"{deps.WHEELHOUSE_VARIABLE} names {missing}, which is not a folder", str(caught.exception), function.__name__)
            self.assertNotIn("network", str(caught.exception))
        lock = folder / "requirements.lock"
        lock.write_text("six==1.16.0 \\\n    --hash=sha256:" + "0" * 64 + "\n", "utf-8")
        previous = folder / "previous"  # the same lock: the copy path, which needs no wheel; still refused, before any copy
        (previous / "skill").mkdir(parents=True)
        shutil.copyfile(lock, previous / "skill" / "requirements.lock")
        (previous / "site-packages").mkdir()
        (previous / "site-packages" / "six.py").write_text("# six\n", "utf-8")
        with mock.patch.dict(os.environ, {deps.WHEELHOUSE_VARIABLE: str(missing)}):
            with self.assertRaises(deps.Refused) as caught:
                deps.install(lock, folder / "dest", previous)
        self.assertIn(f"{deps.WHEELHOUSE_VARIABLE} names {missing}", str(caught.exception))
        self.assertFalse((folder / "dest").exists(), "nothing copied")
        with mock.patch.dict(os.environ, {deps.WHEELHOUSE_VARIABLE: ""}):
            self.assertEqual(deps.install(lock, folder / "dest", previous), folder / "dest" / "site-packages", "empty: unset; the copy")
        self.assertTrue((folder / "dest" / "site-packages" / "six.py").is_file())


class RowTest(real_root.RealRootCase):
    """AA1 to AA5 on the real root, each through first.py or start.py as a child, the printed step as printed."""

    SHORT = "r8aa"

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

    def empty_held(self, *folders: Path) -> None:
        """The step's 'empty them': every file of data\\ removed, clones\\ removed whole."""
        for folder in folders:
            if folder.name == "data":
                for item in folder.iterdir() if folder.is_dir() else []:
                    if item.is_file():
                        item.unlink()
            else:
                real_root.remove_tree(folder)

    def retire_source(self) -> tuple[Path, Path]:
        """AA1's state: the checkout's secret-store.json retired, the root's holding the configuration; (source, target)."""
        source = self.checkout / first.CONFIG_RELATIVE
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text(json.dumps(store_ops.RETIRED_CONFIG) + "\n", "utf-8")
        target = self.root / "config" / "secret-store.json"
        target.write_text(json.dumps(LIVE_CONFIG, indent=2) + "\n", "utf-8")
        return source, target

    def admit_as_child(self) -> subprocess.CompletedProcess:
        """The checkout's start.admit_tools(root) as a child of this interpreter with the row's environment."""
        return subprocess.run([sys.executable, "-I", "-B", "-c", ADMIT_DRIVER, str(self.checkout_scripts()), str(self.root)],
                              capture_output=True, text=True, encoding="utf-8", errors="replace", timeout=300,
                              cwd=str(self.home), env=self.environment(self.home))

    def assertReadersRefuse(self, expected_row: str) -> str:
        """The three readers of the layout refuse with the one row (AA3); the line the checkout command prints."""
        environ = self.environment(self.home)
        with self.assertRaises(portable_vault.CredentialError) as caught:
            portable_vault.guard_checkout("brain_secrets.py", ["status"], environ=environ,
                                          here=self.checkout_scripts() / "brain_secrets.py")
        line = str(caught.exception)
        self.assertIn(expected_row, line)
        self.assertEqual(real_root.table_repairs(line), 1, line)
        self.assertIn(f"{self.root / layout.CURRENT} is absent while {self.root / migrate.JOURNAL} holds `launched`", line)
        self.assertNotIn("start.py' cli", line, "not installed_command: no python and no start.py are there")
        self.assertNotIn(portable_vault.FROM_CHECKOUT, line)
        with self.assertRaises(SecretStoreError) as caught:
            store_ops.installed_layout(environ)
        self.assertEqual(str(caught.exception), line)
        done = self.admit_as_child()
        self.assertEqual(done.returncode, start.REFUSED, done.stdout + done.stderr)
        self.assertIn(line, done.stdout)
        self.assertEqual(real_root.table_repairs(done.stdout), 1, done.stdout)
        return line

    # -- AA1: the retired source, through first.py ------------------------------------------------------------------------
    def test_aa1_a_retired_source_over_the_live_configuration_prints_the_journal_to_write_and_first_py_copies_nothing(self):
        self.not_installed()
        (self.root / migrate.JOURNAL).unlink()  # the guard's state: a journal deleted by hand after the move finished
        source, target = self.retire_source()
        before = (target.read_bytes(), source.read_bytes())
        self.empty_held(self.root / "data", self.root / "clones")
        self.assertEqual(migrate.held_places(self.root), [])
        code, out = self.run_first(answers=real_root.FIRST)  # AA1(b): nothing held, and still refused
        self.assertEqual(code, first.REFUSED, out)
        line = self.assertRowAlone(out, "layout-before-data", variant="finished", path=self.root / layout.LAYOUT,
                                   journal=self.root / migrate.JOURNAL, content=migrate.LAUNCHED_JOURNAL)
        self.assertIn(f"the Vault already ran from {self.root}: {source} is retired to enabled alone and {target} holds", out)
        self.assertNotIn("Type the URL back", out, "refused before anything is asked or built")
        self.assertNotIn("copy what you want out", out)
        (self.root / "data").mkdir(exist_ok=True)
        vault = self.root / "data" / "credentials.vault"
        vault.write_bytes(VAULT)  # AA1(a): a finished move's files held too: the same variant, never copy-out-and-empty
        code, out = self.run_first(answers=real_root.FIRST)
        self.assertEqual(code, first.REFUSED, out)
        self.assertEqual(self.assertRowAlone(out, "layout-before-data", variant="finished", path=self.root / layout.LAYOUT,
                                             journal=self.root / migrate.JOURNAL, content=migrate.LAUNCHED_JOURNAL), line)
        self.assertNotIn("copy what you want out", out)
        self.assertEqual((target.read_bytes(), source.read_bytes()), before, "nothing is touched")
        self.assertEqual(vault.read_bytes(), VAULT)
        # The step, as printed: the journal written by hand with the printed content, then first.py again (Z1's path).
        printed = re.search(r"content: (\{.*?\}), then run first.py again", line).group(1)
        (self.root / migrate.JOURNAL).write_text(printed, "utf-8")
        code, out = self.run_first(answers=real_root.LAUNCHED)
        self.assertEqual(code, 0, out)
        self.assertIn(f"Installed {self.second}", out)
        self.assertIn("holds `launched`: the migration is over", out)
        self.assertNotIn("a fresh clone of", out, "nothing of the move runs")
        self.assertNotIn("secret-store.json:", out, "the configuration is not copied")
        self.assertEqual((target.read_bytes(), source.read_bytes()), before, "the live configuration stands; the retired file too")
        self.assertEqual(vault.read_bytes(), VAULT)
        self.assertIn("finished", migrate.journal(self.root)["steps"])
        self.assertEqual(start._name(self.root), self.second)
        self.assertStarts()

    # -- AA2: mirror-bad from first.py, the step as printed --------------------------------------------------------------------
    def test_aa2_mirror_bad_from_first_py_ends_with_first_py_again(self):
        self.not_installed()  # no copy, so no start.py install can run; the journal holds `launched` (Z1's path)
        bad = self.root / layout.MIRROR
        real_root.remove_tree(bad)
        bad.mkdir(parents=True)
        (bad / "stray").write_text("x", "utf-8")
        code, out = self.run_first(answers=real_root.LAUNCHED)
        self.assertEqual(code, first.REFUSED, out)
        line = self.assertRowAlone(out, "mirror-bad", mirror=bad, root=self.root, ending=mirror.FIRST_AGAIN)
        self.assertTrue(line.endswith("then run first.py again"), line)
        self.assertNotIn("start.py install", out)
        command = re.search(r"\((rmdir .*?)\), then", line).group(1)
        self.step(command)  # the printed step, as printed
        self.assertFalse(bad.exists())
        code, out = self.run_first(answers=real_root.LAUNCHED)  # then first.py again, which makes the mirror and fetches
        self.assertEqual(code, 0, out)
        self.assertIn(f"Installed {self.second}", out)
        self.assertTrue((bad / "HEAD").is_file())
        self.assertEqual(real_root.git("--git-dir", str(bad), "rev-parse", "refs/remotes/origin/main"), self.commit_b, "fetched")
        self.assertStarts()

    # -- AA3: the readers on a launched root without current.json ---------------------------------------------------------------
    def test_aa3_readers_refuse_on_a_launched_root_without_current_json_and_a_whole_copy_names_the_file_to_write(self):
        (self.root / layout.CURRENT).unlink()
        (self.root / layout.LAYOUT).unlink()  # L3's state: a wrong or absent layout once read as no install at all
        self.assertTrue(layout.vault_lives(self.root))
        content = first.current_json_to_write(self.root)
        self.assertEqual(json.loads(content), {"current": self.second, "previous": None})
        line = self.assertReadersRefuse(recovery.repair("current-json-absent", start, root=self.root, content=content))
        # The step, as printed: current.json written by hand with the printed content, then start again.
        printed = re.search(r"content: (\{.*?\}), then start again", line).group(1)
        (self.root / layout.CURRENT).write_text(printed, "utf-8")
        code, err = self.refusal(ENTRY)  # the start then meets the layout, which is gone: its own row, first.py
        self.assertEqual(code, start.REFUSED, err)
        self.assertRowAlone(err, "layout-unproven")
        code, out = self.run_first(answers=real_root.REPAIR_UNPROVEN)  # that row's step: the URL typed back, the layout written
        self.assertEqual(code, 0, out)
        self.assertEqual(layout.paths(self.root).origin_url, self.URL)
        self.assertEqual(self.current()[0], self.second)
        self.assertIsNotNone(portable_vault.installed_layout(self.environment(self.home)), "the readers follow the layout again")
        self.assertStarts()

    def test_aa3_readers_refuse_on_a_launched_root_without_current_json_and_no_whole_copy_names_first_py(self):
        self.not_installed()
        (self.root / layout.LAYOUT).write_text("{bad", "utf-8")  # a wrong layout: as if absent (Z7), and still refused here
        self.assertTrue(layout.vault_lives(self.root))
        self.assertIsNone(first.current_json_to_write(self.root))
        self.assertReadersRefuse(recovery.repair("layout-unproven", start))
        code, out = self.run_first(answers=real_root.LAUNCHED)  # the step: first.py from the checkout, which takes Z1's path
        self.assertEqual(code, 0, out)
        self.assertIn(f"Installed {self.second}", out)
        self.assertIn("holds `launched`: the migration is over", out)
        self.assertEqual(layout.paths(self.root).origin_url, self.URL)
        self.assertStarts()

    # -- AA4: no layout.json, no del; with a journal, before the build --------------------------------------------------------
    def test_aa4_with_no_layout_json_the_guard_prints_no_del_and_the_step_works_as_printed(self):
        self.not_installed()
        (self.root / migrate.JOURNAL).unlink()
        (self.root / layout.LAYOUT).unlink()
        (self.root / "data").mkdir(exist_ok=True)
        vault = self.root / "data" / "credentials.vault"
        vault.write_bytes(VAULT)
        held = migrate.held_places(self.root)
        self.assertTrue(held)
        code, out = self.run_first(answers=real_root.FIRST)
        self.assertEqual(code, first.REFUSED, out)
        line = self.assertRowAlone(out, "layout-before-data", variant="no-layout", path=self.root / layout.LAYOUT,
                                   **migrate.held_values(held))
        self.assertIn(f"({self.root / layout.LAYOUT} does not exist either)", out)
        self.assertNotIn("del ", line)
        self.assertNotIn("remove ", line)
        self.assertEqual(vault.read_bytes(), VAULT)
        saved = self.row / "saved"  # the step, as printed: copy what you want out, empty them, first.py again
        saved.mkdir()
        shutil.copy2(vault, saved / "credentials.vault")
        self.empty_held(self.root / "data", self.root / "clones")
        code, out = self.run_first(answers=real_root.FIRST)
        self.assertEqual(code, 0, out)
        self.assertIn(f"Installed {self.second}", out)
        shutil.copy2(saved / "credentials.vault", vault)  # then the way back: the tray is not running here
        self.assertEqual(vault.read_bytes(), VAULT)
        self.assertStarts()

    def test_aa4_with_a_journal_layout_before_data_is_met_before_the_fetch_and_the_build(self):
        self.not_installed()
        self.journal_before(migrate.BEFORE[:6])  # a crash after the clones, before the data step; layout.json already there
        self.assertTrue((self.root / layout.LAYOUT).is_file())
        (self.root / "data").mkdir(exist_ok=True)
        vault = self.root / "data" / "credentials.vault"
        vault.write_bytes(VAULT)
        held = migrate.held_places(self.root)
        before = (self.root / migrate.JOURNAL).read_bytes()
        code, out = self.run_first(answers=real_root.FIRST)
        self.assertEqual(code, first.REFUSED, out)
        line = self.assertRowAlone(out, "layout-before-data", path=self.root / layout.LAYOUT, **migrate.held_values(held))
        self.assertIn("Type the URL back", out, "the URL is typed first, as before")
        self.assertNotIn("Fetching origin", out, "met before the fetch")
        self.assertNotIn("Building", out, "and before the build")
        self.assertNotIn("Type yes to move them", out)
        self.assertEqual((self.root / migrate.JOURNAL).read_bytes(), before, "nothing is touched")
        saved = self.row / "saved"  # the step, as printed: copy out, empty them, del, first.py again
        saved.mkdir()
        shutil.copy2(vault, saved / "credentials.vault")
        self.empty_held(self.root / "data", self.root / "clones")
        command = re.search(r"\((del .*?)\), then", line).group(1)
        self.step(command)
        self.assertFalse((self.root / layout.LAYOUT).exists())
        code, out = self.run_first(answers=real_root.FIRST)
        self.assertEqual(code, 0, out)
        self.assertIn(f"Installed {self.second}", out)
        shutil.copy2(saved / "credentials.vault", vault)
        self.assertStarts()

    # -- AA5: a wheelhouse that is not there, through start.py install ---------------------------------------------------------
    def test_aa5_start_py_install_refuses_a_wheelhouse_that_is_not_there_naming_it(self):
        commit = self.push_version("1.2.0")
        missing = self.row / "no-wheelhouse"
        self.assertFalse(missing.exists())
        code, err = self.refusal(["install"], **{deps.WHEELHOUSE_VARIABLE: str(missing)})
        self.assertEqual(code, start.REFUSED, err)
        self.assertIn(f"{deps.WHEELHOUSE_VARIABLE} names {missing}, which is not a folder", err)
        self.assertNotIn("check the network", err)
        self.assertEqual(self.current(), (self.second, self.first), "nothing installed")
        done = self.ok("install")  # the fixture's wheelhouse, named by the variable: the install goes through
        self.assertIn(f"Installed 1.2.0-{commit[:12]}", done.stdout)
        self.assertEqual(self.current(), (f"1.2.0-{commit[:12]}", self.second))
        self.assertStarts()


if __name__ == "__main__":
    unittest.main()
