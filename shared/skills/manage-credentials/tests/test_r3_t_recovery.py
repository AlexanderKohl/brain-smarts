"""Stage 4 review round 3, packet T, fixes T1 to T6 (FIXES-round3.md "After the paper check" and
PAPER-CHECK-round3.md; findings M1, L2, L3, L7, L8): the recovery table.

One row of the table (start.RECOVERY for the rows met before any boot, install/recovery.py for the rest) per
failure state of the root, each with the one step out of it, who runs it and with which Python. Every refusal on the
recovery paths takes its text from the table (the static test: no literal "Repair:" in the listed files outside the
table). One test per row (RowTest.test_row_<key>, and a test that no row lacks one): it makes the state with real
files, asserts the refusal names that row's step alone, then runs the printed step and asserts it ends with a copy
that starts, or, for a final row, that the step is the owner's by hand. Since review round 6 (Y3) every row test runs
on the real installed root of tests/real_root.py: the refusal and the start are the root's own start.py run by the
copy's own Python with -I -B as a child, the printed step runs as printed (a command through cmd, previous's own
start.py, the checkout's first.py as a child with its prompts answered on stdin), and nothing of start.py is replaced.
The clone rows make their state with real git; their "then run first.py again" is what first.py checks next
(clone_problems), since a store clone can be moved only with the owner's keychain. Every test here failed on the code
before the fixes (install/recovery.py did not exist)."""
from __future__ import annotations

import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import contextlib
import io
import json
import re
import shutil
import subprocess
import sys
import threading
import time
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import test_install_4b_unit as fixtures  # noqa: E402  (the 4B root: a fake Python, real manifests)
import test_r1_a_start as start_fixtures  # noqa: E402  (Installed: 1.0.0 then 1.1.0 by the real switch)
from test_r2_r_rollback import add_autostart_script  # noqa: E402
import real_root  # noqa: E402  (the real installed root of round 6, Y3)
import agent_update  # noqa: E402
import child_process  # noqa: E402
from admin_page import proof  # noqa: E402
from install import first, layout, manifest, migrate, mirror, prune, recovery, source, start, switch  # noqa: E402

LISTED = [SCRIPTS / "install" / name for name in ("start.py", "rollback.py", "first.py", "switch.py", "recovery.py")] + [SCRIPTS / "agent_update.py"]
TABLE_START, TABLE_END = "# -- the recovery table", "# -- end of the recovery table"
ENTRY = real_root.ENTRY
URL = "https://example.com/owner/brain.git"


class Process:
    """A launched tray that never ends and never writes its state file (agent_update.hand_over's child)."""

    def poll(self):
        return None

    def terminate(self):
        pass

    def wait(self, timeout=None):
        return 0


def table_text(path: Path) -> tuple[str, str]:
    """(the text outside the table, the table) of a listed file: recovery.py is all table."""
    text = path.read_text("utf-8")
    if path.name == "recovery.py":
        return "", text
    if TABLE_START not in text:
        return text, ""
    before, rest = text.split(TABLE_START, 1)
    table, after = rest.split(TABLE_END, 1)
    return before + after, table


class StaticTest(unittest.TestCase):
    """T6: every refusal text on these paths comes from the table."""

    def test_no_literal_repair_outside_the_table_in_the_listed_files(self):
        for path in LISTED:
            outside, table = table_text(path)
            lines = [line for line in outside.splitlines() if "Repair:" in line]
            self.assertEqual(lines, [], f"{path.name} writes a repair of its own")
        self.assertIn("Repair: ", table_text(SCRIPTS / "install" / "start.py")[1])
        self.assertIn("Repair: ", table_text(SCRIPTS / "install" / "recovery.py")[1])

    def test_every_row_names_its_step_who_runs_it_and_its_python(self):
        rows = recovery.rows(start)
        self.assertEqual(list(rows), sorted(rows), "alphabetical by key")
        for key, row in rows.items():
            for field in ("state", "step", "run_by", "python"):
                self.assertTrue(row.get(field), f"{key} lacks {field}")
            self.assertIsInstance(row["final"], bool, key)
            if row["final"]:
                self.assertTrue(recovery.repair(key, start, **{n: "x" for n in re.findall(r"{(\w+)}", row["step"])})
                                .startswith("Repair: by hand: "), key)
        self.assertEqual(set(start.RECOVERY) & set(recovery.ROWS), set(), "a row lives in one place")
        self.assertIn("| Key |", recovery.markdown(start))

    def test_every_row_has_a_test(self):
        import test_r4_v_recovery as round4_v  # noqa: E402  (here, not at the top: that file imports this one)
        import test_r4_w_migrate as round4_w  # noqa: E402
        import test_r5_x_fixes as round5  # noqa: E402
        import test_r6_y_fixes as round6  # noqa: E402
        import test_r7_z_fixes as round7  # noqa: E402
        classes = (RowTest, round4_v.RowTest, round4_w.RowTest, round5.RowTest, round6.RowTest, round7.RowTest)
        tested = {name[len("test_row_"):].replace("_", "-") for cls in classes for name in dir(cls) if name.startswith("test_row_")}
        self.assertEqual(tested, set(recovery.rows(start)))

    def test_recovery_is_a_boot_module_hashed_before_it_is_imported(self):
        self.assertIn("install/recovery.py", start.BOOT_MODULES)


class RowTest(real_root.RealRootCase):
    """One test per row of the table (key with - as _): the state, the refusal naming the row alone, the
    printed step run, the end state; on the real root, with real children."""

    SHORT = "r3t"

    def crash_switching(self, to: str, kind: str, step: str, undo_fails: bool = False):
        """A switch dying right after `step` was recorded, its revert failing when undo_fails."""
        real_record = switch._record

        def record(root, journal, recorded):
            real_record(root, journal, recorded)
            if recorded == step:
                raise RuntimeError("power cut")
        undo = mock.patch.object(switch, "_revert", side_effect=OSError("disk gone")) if undo_fails else contextlib.nullcontext()
        with mock.patch.object(switch, "_record", record), undo, self.assertRaises(switch.SwitchError) as caught:
            {"install": switch.apply, "repair": switch.repair, "rollback": lambda r, t: switch.rollback(r)}[kind](self.root, to)
        return caught.exception

    def status(self) -> str:
        done = self.start("status")
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout

    def refused(self, argv, key: str, **values) -> tuple[str, str]:
        """The root's start.py refuses argv (exit 2) naming row key alone; (its stderr, the row's line)."""
        code, err = self.refusal(argv)
        self.assertEqual(code, start.REFUSED, err)
        return err, self.assertRowAlone(err, key, **values)

    # -- the rows met before any boot (start.RECOVERY) -------------------------------------------------------
    def test_row_previous_verifies(self):
        self.break_current()
        code, err = self.refusal(ENTRY)
        self.assertEqual(code, start.REFUSED)
        command = start.go_back_command(self.root, self.first)
        self.assertEqual(command, f"{self.python / 'python.exe'} -I -B {self.own_start(self.first)} rollback")
        self.assertRowAlone(err, "previous-verifies", previous=self.first, command=command)
        self.assertEqual(err.count(command), 1, "the command is printed once")
        done = self.ok("rollback", script=self.own_start(self.first))  # the printed step, as printed
        self.assertEqual(self.current(), (self.first, self.second))
        self.assertStarts()

    def test_row_no_copy_starts(self):
        self.break_current()
        self.break_previous()
        code, err = self.refusal(ENTRY)
        self.assertEqual(code, start.REFUSED)
        self.assertEqual(err.count("The credential skill does not start:"), 1)
        self.assertRowAlone(err, "no-copy-starts", why=f"{self.first} fails too, so nothing is there to go back to; ")
        self.assertNotIn(" rollback", err, "no go-back that fails is named")
        shutil.rmtree(self.root / "versions" / self.first)  # a previous that is gone counts as tried
        err, _ = self.refused(ENTRY, "no-copy-starts", why=f"{self.first} fails too, so nothing is there to go back to; ")
        self.assertNotIn(" rollback", err)
        (self.root / "current.json").write_text(json.dumps({"current": self.second, "previous": None}), "utf-8")
        err, _ = self.refused(ENTRY, "no-copy-starts", why="nothing is there to go back to; ")
        self.assertIn("first.py", err)
        broken = (self.root / "versions" / self.second / "skill" / "scripts" / "install" / "switch.py").read_bytes()
        self.assertTrue(first.repair_needed(self.root))
        code, out = self.run_first()  # the printed step: first.py from the checkout, the version typed
        self.assertEqual(code, 0, out)
        self.assertIn("Repaired", out)
        aside = [p for p in (self.root / "versions").iterdir() if switch.ASIDE in p.name]
        self.assertEqual(len(aside), 1, out)
        self.assertTrue(switch.ASIDE_NAME.match(aside[0].name))
        self.assertEqual((aside[0] / "skill" / "scripts" / "install" / "switch.py").read_bytes(), broken, "moved, not deleted")
        self.assertEqual(self.current(), (self.second, None), "previous is left as it was")
        self.assertEqual(start.verify(self.root), [])
        self.assertFalse((self.root / switch.JOURNAL).exists())
        self.assertStarts()

    def test_row_current_json_unreadable(self):
        (self.root / "current.json").write_text("{not json", "utf-8")
        err, line = self.refused(ENTRY, "current-json-unreadable", root=self.root)
        self.assertIn("by hand", line)
        self.assertNotIn("status", err, "status cannot run in this state and is not named")
        (self.root / "current.json").write_text(json.dumps({"current": self.second, "previous": self.first}), "utf-8")
        self.assertStarts()

    def test_row_install_running(self):
        from secret_store.repo import repo_lock

        held, release = threading.Event(), threading.Event()

        def hold():
            with repo_lock(self.root / switch.LOCK, timeout=5):
                held.set()
                release.wait(120)
        thread = threading.Thread(target=hold, daemon=True)
        thread.start()
        held.wait(5)
        try:  # previous's own start.py rollback, as the go-back runs: another process (this one) holds the lock
            code, err = self.refusal(["rollback"], script=self.own_start(self.first))
        finally:
            release.set()
            thread.join(5)
        self.assertEqual(code, start.REFUSED, err)
        self.assertRowAlone(err, "install-running")
        self.assertNotIn("first.py", err)
        self.ok("rollback", script=self.own_start(self.first))  # the step: wait, then start again
        self.assertEqual(self.current(), (self.first, self.second))

    def test_row_no_previous(self):
        (self.root / "current.json").write_text(json.dumps({"current": self.second, "previous": None}), "utf-8")
        err, _ = self.refused(["rollback"], "no-previous")
        with self.assertRaises(switch.SwitchError) as caught:
            switch.rollback(self.root)
        self.assertIn(recovery.repair("no-previous", start), str(caught.exception))
        ok, why = agent_update.go_back(self.root)
        self.assertFalse(ok)
        self.assertIn("no previous", why)
        self.assertStarts()  # nothing to go back to, and nothing to go back from

    def test_row_not_isolated(self):
        child = r'''
import importlib.abc, importlib.util, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
from install import start
checkout = sys.argv[1] + "/install/layout.py"
class Redirect(importlib.abc.MetaPathFinder):
    def find_spec(self, name, path, target=None):
        return importlib.util.spec_from_file_location(name, checkout) if name == "install.layout" else None
sys.meta_path.insert(0, Redirect())
try:
    start.boot(Path(sys.argv[2]))
except start.Refused as exc:
    print("\n".join(exc.problems))
'''
        done = subprocess.run([sys.executable, "-I", "-B", "-c", child, str(SCRIPTS), str(self.root / "versions" / self.second)],
                              capture_output=True, text=True, timeout=120)
        self.assertIn(recovery.repair("not-isolated", start, root=self.root), done.stdout, done.stderr)
        self.assertEqual(done.stdout.count("Repair:"), 1)
        self.assertStarts()  # the step: start again with -I -B (the shortcut and the task start that way)

    def test_row_not_windows(self):
        err = io.StringIO()
        with mock.patch.object(start.os, "name", "posix"), contextlib.redirect_stderr(err):
            self.assertEqual(start.main(["agent"], root=self.root), start.REFUSED)
        line = recovery.repair("not-windows", start)
        self.assertIn(line, err.getvalue())
        self.assertTrue(line.startswith("Repair: by hand: "))
        self.assertStarts()  # the step, on this computer: the skill from its checkout; here Windows starts the copy

    # -- the rows met after a boot (install/recovery.py) ----------------------------------------------------
    def test_row_changed_under_lock(self):
        third = "1.2.0-cccccccccccc"
        (self.root / "current.json").write_text(json.dumps({"current": self.second, "previous": third}), "utf-8")
        with self.assertRaises(start.Refused) as caught:  # T5: verified first, previous read again under the lock
            start.rollback(self.root, verified=True, name=self.first, confirm=lambda shown: True, say=lambda line: None)
        self.assertIn(recovery.repair("changed-under-lock", start), str(caught.exception))
        self.assertIn(third, str(caught.exception))
        self.assertEqual(self.current(), (self.second, third), "an unverified name is never made current")
        (self.root / "current.json").write_text(json.dumps({"current": self.second, "previous": self.first}), "utf-8")
        self.ok("rollback", script=self.own_start(self.first))  # the step: start again, which verifies the previous now named
        self.assertEqual(self.current(), (self.first, self.second))

    def test_row_checkout_not_a_brain(self):
        folder = self.scratch("no-brain")  # a copy of the skill with no CONTRACT.md above it
        skill = folder / "shared" / "skills" / "manage-credentials"
        shutil.copytree(self.checkout / "shared" / "skills" / "manage-credentials", skill, ignore=real_root.IGNORED)
        code, out = self.run_first(scripts=skill / "scripts")
        self.assertEqual(code, first.REFUSED, out)
        self.assertRowAlone(out, "checkout-not-a-brain")
        self.assertNotIn("asked", out)
        code, out = self.run_first()  # the step: first.py from a brain checkout (installed and verifying: copy-installed)
        self.assertEqual(code, first.REFUSED, out)
        self.assertIn(recovery.repair("copy-installed", start, root=self.root), out)
        self.assertStarts()

    @real_root.WINDOWS
    def test_row_checkout_not_proving(self):
        folder = self.scratch("open-checkout")
        done = subprocess.run([self.tools["git"], "clone", "--quiet", str(self.origin), str(folder / "checkout")],
                              capture_output=True, text=True, timeout=300)
        self.assertEqual(done.returncode, 0, done.stderr)
        scripts = folder / "checkout" / "shared" / "skills" / "manage-credentials" / "scripts"
        opened = scripts / "install"
        done = subprocess.run(["icacls", str(opened), "/grant", "*S-1-5-32-545:(M)"], capture_output=True)
        self.assertEqual(done.returncode, 0, done.stdout)
        code, out = self.run_first(scripts=scripts)
        self.assertEqual(code, first.REFUSED, out)
        line = self.assertRowAlone(out, "checkout-not-proving")
        self.assertTrue(line.startswith("Repair: by hand: "))
        self.assertIn(str(opened), out)
        self.step(f'icacls "{opened}" /remove:g *S-1-5-32-545')  # the step: the list put right
        code, out = self.run_first(scripts=scripts)  # then first.py again: the proof passes, the root is installed
        self.assertEqual(code, first.REFUSED, out)
        self.assertIn(recovery.repair("copy-installed", start, root=self.root), out)
        self.assertNotIn("checkout-not-proving", out)
        self.assertStarts()

    def test_row_cli_usage(self):
        err, _ = self.refused(["cli", "migrate_to_store"], "cli-usage", root=self.root)
        self.assertNotIn(" rollback", err, "no row for the root's state is added to it")
        self.assertStarts()  # the step: a cli command of the list

    # -- the clone rows: real clones of a local bare repository, checked as first.py checks them ------------------
    def clone_of(self, name: str = "brain-secrets") -> tuple[Path, Path, dict]:
        """A bare origin with one commit and a clone of it; (clone, origin, the git environment of the check)."""
        folder = self.scratch("clones-" + name)
        origin, clone, seed = folder / "origin.git", folder / name, folder / "seed"
        real_root.git("init", "--quiet", "--bare", str(origin))
        real_root.git("init", "--quiet", str(seed))
        (seed / "entry.json").write_text("{}\n", "utf-8")
        real_root.git("add", "-A", cwd=seed)
        real_root.git("commit", "--quiet", "-m", "first", cwd=seed)
        real_root.git("push", "--quiet", str(origin), "HEAD:main", cwd=seed)
        real_root.git("clone", "--quiet", str(origin), str(clone))
        env = {"PATH": str(Path(self.tools["git"]).parent), "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0",
               "SYSTEMROOT": real_root.os.environ.get("SYSTEMROOT", r"C:\Windows")}
        return clone, origin, env

    def clone_problems(self, clone: Path, env: dict) -> list[str]:
        places = {"config": self.row / "none.json", "personal_clone": clone, "relay_clone": self.row / "x",
                  "team_clone": self.row / "y"}
        return first.clone_problems(places, self.tools["git"], env)

    def test_row_clone_ahead(self):
        clone, origin, env = self.clone_of()
        (clone / "more.json").write_text("{}\n", "utf-8")
        real_root.git("add", "-A", cwd=clone)
        real_root.git("commit", "--quiet", "-m", "not pushed", cwd=clone)
        problems = self.clone_problems(clone, env)
        self.assertEqual(len(problems), 1, problems)
        line = self.assertRowAlone(problems[0], "clone-ahead", clone=clone)
        self.assertIn("1 commit(s) are on no branch of origin", problems[0])
        command = re.search(r"(git -C \".*?\" push)", line).group(1)  # the step, as printed
        done = subprocess.run(command, shell=True, capture_output=True, text=True, env=env, timeout=120)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.clone_problems(clone, env), [], "then first.py again: the check passes")
        self.assertStarts()

    def test_row_clone_dirty(self):
        clone, origin, env = self.clone_of()
        (clone / "entry.json").write_text('{"changed": true}\n', "utf-8")
        problems = self.clone_problems(clone, env)
        self.assertEqual(len(problems), 1, problems)
        self.assertRowAlone(problems[0], "clone-dirty", clone=clone)
        self.assertIn("entry.json", problems[0])
        real_root.git("checkout", "--quiet", "--", "entry.json", cwd=clone)  # the step: the change removed by hand
        self.assertEqual(self.clone_problems(clone, env), [])
        self.assertStarts()

    def test_row_clone_status_failed(self):
        clone, origin, env = self.clone_of()
        (clone / ".git" / "HEAD").write_text("not a ref\n", "utf-8")
        problems = self.clone_problems(clone, env)
        self.assertTrue(problems)
        self.assertIn(recovery.repair("clone-status-failed", start), problems[0])
        (clone / ".git" / "HEAD").write_text("ref: refs/heads/main\n", "utf-8")  # the step: the clone repaired by hand
        self.assertEqual(self.clone_problems(clone, env), [])
        self.assertStarts()

    def test_row_clone_compare_failed(self):
        clone, origin, env = self.clone_of()
        seed = origin.parent / "seed"  # origin moves on; the clone's origin/main names a commit it does not hold yet
        (seed / "later.json").write_text("{}\n", "utf-8")
        real_root.git("add", "-A", cwd=seed)
        real_root.git("commit", "--quiet", "-m", "later", cwd=seed)
        real_root.git("push", "--quiet", str(origin), "HEAD:main", cwd=seed)
        remote = clone / ".git" / "refs" / "remotes" / "origin" / "main"
        remote.parent.mkdir(parents=True, exist_ok=True)
        remote.write_text(real_root.git("rev-parse", "HEAD", cwd=seed) + "\n", "utf-8")
        problems = self.clone_problems(clone, env)
        self.assertEqual(len(problems), 1, problems)
        self.assertRowAlone(problems[0], "clone-compare-failed")
        real_root.git("fetch", "--quiet", "origin", cwd=clone)  # the step: fetch in the clone
        self.assertEqual(self.clone_problems(clone, env), [])
        self.assertStarts()

    def test_row_config_unreadable(self):
        brain = self.scratch("brain-config")
        config = brain / first.CONFIG_RELATIVE
        config.parent.mkdir(parents=True)
        config.write_text("{not json", "utf-8")
        with self.assertRaises(first.Refused) as caught:
            first.old_places(brain)
        self.assertRowAlone(caught.exception.problems[0], "config-unreadable")
        config.write_text("[]", "utf-8")
        with self.assertRaises(first.Refused) as caught:
            first.old_places(brain)
        self.assertRowAlone(caught.exception.problems[0], "config-unreadable")
        config.write_text(json.dumps({"enabled": True, "person": "p"}), "utf-8")  # the step: the file corrected
        self.assertEqual(first.old_places(brain)["config"], config)
        self.assertStarts()

    def test_row_copy_installed(self):
        self.assertEqual(first.repair_needed(self.root), [])
        code, out = self.run_first()
        self.assertEqual(code, first.REFUSED, out)
        self.assertRowAlone(out, "copy-installed", root=self.root)
        self.push_version("1.2.0")  # the step: start.py install, which installs what origin offers
        done = self.ok("install")
        self.assertEqual(self.current()[0].partition("-")[0], "1.2.0")
        self.assertStarts()

    def test_row_journal_left(self):
        third = self.make_version("1.2.0", "c" * 40)
        self.crash_switching(third, "install", "renamed", undo_fails=True)
        self.assertTrue((self.root / switch.JOURNAL).exists())
        with self.assertRaises(switch.SwitchError) as caught:
            switch.apply(self.root, third)
        self.assertIn(recovery.repair("journal-left", start, root=self.root), str(caught.exception))
        self.assertIn(recovery.repair("journal-left", start, root=self.root), self.status())
        self.assertStarts()  # the step: start the installed copy, which reverts it first
        self.assertFalse((self.root / switch.JOURNAL).exists())
        self.assertEqual(self.current(), (self.second, self.first))

    def test_row_journal_places_bad(self):
        file = self.root / migrate.JOURNAL
        file.write_text(json.dumps({"steps": [], "old": {"config": "relative\\path"}}), "utf-8")
        with self.assertRaises(first.Refused) as caught:
            first.journal_places(file)
        self.assertRowAlone(caught.exception.problems[0], "journal-places-bad")
        file.write_text(json.dumps({"steps": []}), "utf-8")
        with self.assertRaises(first.Refused) as caught:
            first.journal_places(file)
        self.assertRowAlone(caught.exception.problems[0], "journal-places-bad")
        places = {key: str(self.row / key) for key in ("config", *first.CLONE_NAMES)}
        file.write_text(json.dumps({"steps": [], "old": places}), "utf-8")  # the step: corrected by hand
        self.assertEqual(first.journal_places(file)["config"], self.row / "config")
        file.unlink()
        self.assertStarts()

    def test_row_journal_refused(self):
        journal = {"files": {}, "format": 2, "from": self.first, "kind": "install", "steps": ["backup"], "to": self.second}
        (self.root / switch.JOURNAL).write_text(json.dumps(journal), "utf-8")
        with self.assertRaises(switch.SwitchError) as caught:
            switch.recover(self.root)
        line = recovery.repair("journal-refused", start)
        self.assertIn(line, str(caught.exception))
        self.assertTrue(line.startswith("Repair: by hand: "))
        err, _ = self.refused(ENTRY, "journal-refused")
        self.assertTrue((self.root / switch.JOURNAL).exists(), "nothing is acted on")
        with self.assertRaises(first.Refused) as caught:
            first.recover_switch(self.root, lambda line: None)
        self.assertIn(line, caught.exception.problems[0])
        self.assertEqual(self.current(), (self.second, self.first))  # the step: current.json compared and right
        (self.root / switch.JOURNAL).unlink()  # then switch.json and switch-backup\ removed
        shutil.rmtree(self.root / switch.BACKUP, ignore_errors=True)
        self.assertStarts()

    def test_row_keyring(self):
        from secret_store.errors import SecretStoreError

        with mock.patch("secret_store.keys._backend", side_effect=SecretStoreError("no keyring")):
            problems = start.self_check(self.root)
        self.assertEqual(len(problems), 1)
        line = recovery.repair("keyring", start)
        self.assertIn(line, problems[0])
        self.assertTrue(line.startswith("Repair: by hand: "))
        self.assertStarts()  # the step, this computer's keychain being Windows Credential Manager: the copy starts

    def test_row_no_offer(self):
        self.break_current_verify_only()
        self.break_previous()
        self.push_version("1.1.0", recorded=False)  # origin/main: a version whose ledger does not match its files
        code, out = self.run_first()
        self.assertEqual(code, first.REFUSED, out)
        line = self.assertRowAlone(out, "no-offer")
        self.assertTrue(line.startswith("Repair: by hand: "))
        self.assertIn(self.URL, out)
        self.push_version("1.1.0")  # the step: a recorded version pushed, then first.py again
        code, out = self.run_first()
        self.assertEqual(code, 0, out)
        self.assertIn("Repaired", out)
        self.assertStarts()

    def test_row_no_python_named(self):
        version = self.root / "versions" / self.second
        recorded = manifest.read(version)
        del recorded["python"]
        (version / manifest.NAME).write_text(json.dumps(recorded), "utf-8")
        with self.assertRaises(switch.SwitchError) as caught:
            switch.python_of(self.root, self.second)
        self.assertRowAlone(str(caught.exception), "no-python-named", name=self.second)
        self.assertEqual(start.check_interpreter(self.root, self.second), [str(caught.exception)])
        self.assertEqual(first.repair_needed(self.root), [], "previous verifies: the step is the go-back (its own row)")
        self.break_previous()
        self.assertTrue(first.repair_needed(self.root))
        code, out = self.run_first(answers=real_root.REPAIR)  # the step: first.py builds the copy again
        self.assertEqual(code, 0, out)
        self.assertIn("Repaired", out)
        self.assertStarts()

    def test_row_not_the_root(self):
        other = self.scratch("other-profile")
        code, err = self.refusal(ENTRY, USERPROFILE=str(other))
        self.assertEqual(code, start.REFUSED)
        expected = other.joinpath(*layout.ROOT_PARTS, "start.py")
        self.assertRowAlone(err, "not-the-root", expected=expected)
        self.assertStarts()  # the step: the start.py of this sign-in's root

    def test_row_not_a_version(self):
        for name in ("..\\x-bbbbbbbbbbbb", "1.3.0-dddddddddddd"):
            with self.assertRaises(switch.SwitchError) as caught:
                switch.apply(self.root, name)
            self.assertIn(recovery.repair("not-a-version", start, root=self.root), str(caught.exception))
        self.assertEqual(self.current(), (self.second, self.first))
        third = self.make_version("1.3.0", "d" * 40)  # the step: install the version again
        switch.apply(self.root, third)
        self.assertStarts()

    def test_row_origin_unreachable(self):
        # Round 5, X9: mirror.fetch's own line carries the row; the caller adds none, so one row is printed.
        away = self.origin.with_name("origin-away.git")
        self.origin.rename(away)
        done = self.start("install")
        self.assertEqual(done.returncode, start.REFUSED, done.stdout + done.stderr)
        self.assertRowAlone(done.stderr, "origin-unreachable")
        self.assertNotIn(" rollback", done.stderr)
        away.rename(self.origin)  # the step: the pinned URL reachable again, then try again
        done = self.start("install")
        self.assertEqual(done.returncode, start.UNCHANGED, done.stdout + done.stderr)
        self.assertIn("Nothing newer to install.", done.stdout)
        self.assertStarts()

    def test_row_owner_no_account(self):
        brain = self.scratch("brain-owner")
        with self.assertRaises(first.Refused) as caught:
            first.origin_url(brain, None, None)
        self.assertRowAlone(caught.exception.problems[0], "owner-no-account")
        self.assertEqual(first.origin_url(brain, None, URL), URL)  # the step: --origin <url>
        self.assertStarts()

    def test_row_partial_left(self):
        third = self.make_version("1.2.0", "c" * 40)
        self.assertNotIn(self.root / "versions" / f"{third}.partial", prune.plan(self.root))
        self.assertIn(recovery.repair("partial-left", start), self.status())
        self.assertStarts()
        switch.apply(self.root, third)  # the step: nothing; an install of that name uses it
        self.assertStarts()

    def test_row_previous_never_ran(self):
        prune.write_tray_state(self.root, self.second, pid=1)  # this tray runs 1.1.0; 1.0.0 never ran here
        said, logs = [], []
        clock = [1000.0]

        with mock.patch.object(switch, "autostart_problems", return_value=[]):
            done = agent_update.hand_over(self.root, [], log=logs.append, notify=said.append, launch=lambda r, a: Process(),
                                          stamp=lambda: None, clock=lambda: clock[0],
                                          sleep=lambda s: clock.__setitem__(0, clock[0] + s * 10))
        self.assertFalse(done)
        self.assertEqual(self.current(), (self.first, self.second))
        self.assertIn(recovery.repair("previous-never-ran", start), said[0])
        self.assertIn("1.0.0", said[0])
        self.assertEqual(len(said), 2, said)
        self.assertIn("did not start either", said[1])
        from vault_agent_runtime import tray_log_path
        row = recovery.repair("verifies-not-starting", start, root=self.root, log=tray_log_path())
        self.assertIn(row, said[1], "the row for the state seen: the copy verifies but does not start (round 4, V3)")
        self.assertIn("within 120 seconds", logs[-1])
        self.assertStarts()  # the step: its start is watched; the copy now current starts

    def test_row_python_folder_bad(self):
        (self.python / "Lib" / "os.py").write_text("# changed\n", "utf-8")
        problems = start.check_interpreter(self.root, self.second, executable=str(self.python / "python.exe"),
                                           flags=types.SimpleNamespace(isolated=1, dont_write_bytecode=True), modules=["site"])
        self.assertEqual(len(problems), 1)
        self.assertIn(recovery.repair("python-folder-bad", start), problems[0])
        self.assertTrue(first.repair_needed(self.root), "no copy verifies on a changed Python")
        said = []
        python = first.private_python(self.root, said.append, repairing=True)  # the step's Python part: the real copy
        self.assertEqual(python, self.python)
        self.assertEqual(manifest.verify(python), [])
        aside = [p for p in (self.root / "python").iterdir() if switch.ASIDE in p.name]
        self.assertEqual(len(aside), 1)
        self.assertEqual((aside[0] / "Lib" / "os.py").read_text("utf-8"), "# changed\n", "moved, not deleted")
        self.assertNotIn(aside[0], prune.plan(self.root), "kept for the stated time")
        self.assertIn(aside[0], prune.plan(self.root, now=time.time() + prune.ASIDE_KEPT_SECONDS + 60))
        self.assertEqual(start.verify(self.root), [], "the copies run on the Python copied again")
        self.assertStarts()

    def test_row_switch_backup_alone(self):
        (self.root / switch.BACKUP).mkdir()
        (self.root / switch.BACKUP / "current.json").write_text("{}", "utf-8")
        self.assertIn(recovery.repair("switch-backup-alone", start), self.status())
        self.assertStarts()  # the step: nothing; the next start removes it
        self.assertFalse((self.root / switch.BACKUP).exists())

    def test_row_switch_undo_failed(self):
        third = self.make_version("1.2.0", "c" * 40)
        error = self.crash_switching(third, "install", "start", undo_fails=True)
        self.assertIn(recovery.repair("switch-undo-failed", start, root=self.root), str(error))
        self.assertTrue((self.root / switch.JOURNAL).exists())
        self.assertStarts()  # the step: start the installed copy, which reverts it
        self.assertEqual(self.current(), (self.second, self.first))
        self.assertTrue((self.root / "versions" / f"{third}.partial").is_dir())

    @real_root.WINDOWS
    def test_row_tools_failing(self):
        opened = self.scratch("open-tools")  # a tool whose folder others may change, first on PATH
        shutil.copy2(self.bin / "gh.exe", opened / "gh.exe")
        done = subprocess.run(["icacls", str(opened), "/grant", "*S-1-5-32-545:(M)"], capture_output=True)
        self.assertEqual(done.returncode, 0, done.stdout)
        path = f"{opened}{real_root.os.pathsep}{self.bin}{real_root.os.pathsep}{real_root.os.pathsep.join(real_root.system_path())}"
        code, err = self.refusal(ENTRY, PATH=path)
        self.assertEqual(code, start.REFUSED, err)
        line = self.assertRowAlone(err, "tools-failing")
        self.assertTrue(line.startswith("Repair: by hand: "))
        self.assertIn(str(opened), err)
        self.assertNotIn(" rollback", err, "going back repairs no tool")
        self.step(f'icacls "{opened}" /remove:g *S-1-5-32-545')  # the step: the folder's list put right
        done = self.ok(*ENTRY, env={"PATH": path})  # then start again, with the same tools
        self.assertStarts()

    def test_row_tools_not_admitted(self):
        with mock.patch.object(child_process, "admitted", return_value={}):
            with self.assertRaises(agent_update.NotStarted) as caught:
                agent_update.git_env()
        self.assertIn(recovery.repair("tools-not-admitted", start), str(caught.exception))
        (self.root / start.RUNTIME / "gitconfig").unlink()
        self.assertStarts()  # the step: through the installed start.py, which admits the tools first
        self.assertTrue((self.root / start.RUNTIME / "gitconfig").is_file(), "the admitted configuration was written")

    def test_row_tray_running(self):
        self.make_partial(self.second)  # the repaired copy, built and checked
        real_rename = real_root.os.rename

        def rename(src, dst):
            if switch.ASIDE in str(dst):
                raise PermissionError(32, "The process cannot access the file because it is being used by another process")
            real_rename(src, dst)
        with mock.patch.object(switch.os, "rename", rename):
            with self.assertRaises(switch.SwitchError) as caught:
                switch.repair(self.root, self.second)
        self.assertIn(recovery.repair("tray-running", start), str(caught.exception))
        self.assertFalse((self.root / switch.JOURNAL).exists(), "reverted whole")
        self.assertTrue((self.root / "versions" / f"{self.second}.partial").is_dir())
        self.assertEqual(self.current(), (self.second, self.first))
        aside = switch.repair(self.root, self.second)  # the step: the tray quit, first.py (its switch) again
        self.assertTrue(aside and switch.ASIDE in aside)
        self.assertEqual(self.current(), (self.second, self.first))
        self.assertStarts()

    def test_row_version_exists(self):
        self.make_partial(self.second)
        with self.assertRaises(switch.SwitchError) as caught:
            switch.apply(self.root, self.second)
        self.assertIn(recovery.repair("version-exists", start, root=self.root, name=self.second), str(caught.exception))
        shutil.rmtree(self.root / "versions" / f"{self.second}.partial")  # the step: remove it (it is current already)
        self.assertStarts()

    def test_row_wrong_interpreter(self):
        own = self.own_start(self.first)  # T3: a rollback on the root's start.py is not previous's own
        done = self.start("rollback")  # root\start.py rollback (L3), as a child
        self.assertEqual(done.returncode, start.REFUSED, done.stdout + done.stderr)
        self.assertIn(f"{self.python / 'python.exe'} -I -B {own} rollback", done.stderr)
        self.assertEqual(self.current(), (self.second, self.first), "nothing switched")
        self.ok("rollback", script=own)  # the printed step
        self.assertEqual(self.current(), (self.first, self.second))
        self.assertStarts()


class HandOverTest(start_fixtures.Installed):
    """T3 and T4: the hand-over prints the row for the state seen, and goes back through the checked script."""

    def hand_over(self, rollback=None, stamps=None, tray_state=None):
        said, logs, clock, stamps = [], [], [1000.0], list(stamps or [None])
        done = agent_update.hand_over(self.root, [], log=logs.append, notify=said.append, launch=lambda r, a: Process(),
                                      stamp=lambda: stamps.pop(0) if len(stamps) > 1 else stamps[0], clock=lambda: clock[0],
                                      sleep=lambda s: clock.__setitem__(0, clock[0] + s * 10), **({"rollback": rollback} if rollback else {}))
        return done, said, logs

    def test_a_failed_go_back_prints_the_row_for_the_state_not_always_the_command(self):
        (self.root / "current.json").write_text(json.dumps({"current": self.second, "previous": None}), "utf-8")
        done, said, logs = self.hand_over(rollback=mock.Mock(side_effect=RuntimeError("switch.json exists")))
        self.assertFalse(done)
        self.assertIn(recovery.repair("no-copy-starts", start, why="nothing is there to go back to; "), said[0])
        self.assertNotIn("rollback", said[0])
        (self.root / "current.json").write_text(json.dumps({"current": self.second, "previous": self.first}), "utf-8")
        done, said, logs = self.hand_over(rollback=mock.Mock(side_effect=RuntimeError("install.lock held")))
        command = " ".join(agent_update.go_back_command(self.root))
        self.assertIn(recovery.repair("previous-verifies", start, previous=self.first, command=command), said[0])
        self.assertIn("start.py rollback", said[0])

    def test_going_back_runs_the_checked_autostart_script_or_writes_the_marker_and_goes_on(self):
        registered = []
        with mock.patch.object(switch, "AUTOSTART", lambda root, name: registered.append(name)):
            (self.root / "versions" / self.first / "skill" / "scripts" / "install_vault_agent_login.ps1").unlink()
            done, said, logs = self.hand_over()
        self.assertFalse(done)
        self.assertEqual(self.current(), (self.first, self.second), "the switch back is made all the same")
        self.assertEqual(registered, [], "a script that fails its manifest does not run")
        self.assertTrue(switch.autostart_pending(self.root))
        self.assertEqual(json.loads((self.root / switch.AUTOSTART_PENDING).read_text("utf-8"))["version"], self.first)
        switch.rollback(self.root)  # 1.1.0 current again
        add_autostart_script(self.root, self.first)  # the script back and recorded: going back runs it
        with mock.patch.object(switch, "AUTOSTART", lambda root, name: registered.append(name)):
            switch.rollback(self.root)
        self.assertEqual(registered, [self.first])
        self.assertFalse(switch.autostart_pending(self.root))

    def test_a_previous_that_does_not_start_either_gets_its_row(self):
        done, said, logs = self.hand_over()
        self.assertFalse(done)
        self.assertEqual(len(said), 2)
        self.assertIn("1.0.0 did not start either", said[1])
        self.assertIn("Repair:", said[1])
        self.assertIn("did not start either", logs[-1])
        done, said, logs = self.hand_over(stamps=[None, None, (5, 120)])  # the state file appears: nothing more said
        self.assertTrue(done)
        self.assertEqual(said, [])


class RepairSwitchTest(start_fixtures.Installed):
    """T1: the repair switch's journal, its revert, previous, prune and the offer of the same version."""

    def test_a_crash_after_the_move_aside_puts_the_failing_copy_back(self):
        fixtures.make_partial(self.root, "1.1.0", commit="b" * 40)
        before = (self.root / "versions" / self.second / "skill" / "scripts" / "install" / "switch.py").read_bytes()
        real_record = switch._record

        def record(root, journal, recorded):
            real_record(root, journal, recorded)
            if recorded == "start":
                raise RuntimeError("power cut")
        with mock.patch.object(switch, "_record", record), mock.patch.object(switch, "_revert", side_effect=RuntimeError("x")):
            with self.assertRaises(switch.SwitchError):
                switch.repair(self.root, self.second)
        journal = json.loads((self.root / switch.JOURNAL).read_text("utf-8"))
        self.assertEqual(journal["kind"], "repair")
        self.assertEqual(journal["steps"], ["backup", "aside", "renamed", "start"])
        self.assertTrue(switch.ASIDE_NAME.match(journal["aside"]))
        self.assertEqual(switch.journal_problems(journal), [])
        self.assertEqual(switch.recover(self.root), "reverted")
        self.assertEqual((self.root / "versions" / self.second / "skill" / "scripts" / "install" / "switch.py").read_bytes(), before)
        self.assertTrue((self.root / "versions" / f"{self.second}.partial").is_dir())
        self.assertFalse(any(switch.ASIDE in p.name for p in (self.root / "versions").iterdir()))
        self.assertEqual(self.current(), (self.second, self.first))
        self.assertEqual(start.verify(self.root), [])

    def test_a_planted_aside_name_is_refused(self):
        journal = {"files": {}, "format": 1, "from": self.first, "kind": "repair", "steps": ["backup", "aside"],
                   "to": self.second, "aside": "..\\other"}
        self.assertTrue(any("aside" in line for line in switch.journal_problems(journal)))
        journal["aside"] = f"{self.second}.aside.20261206003352"
        self.assertEqual(switch.journal_problems(journal), [])

    def test_the_repair_keeps_previous_and_never_names_the_failing_copy(self):
        fixtures.make_partial(self.root, "1.1.0", commit="b" * 40)
        aside = switch.repair(self.root, self.second)
        self.assertEqual(self.current(), (self.second, self.first))
        self.assertTrue((self.root / "versions" / aside).is_dir())
        self.assertFalse((self.root / "versions" / f"{self.second}.partial").exists())
        self.assertIsNone(start._version_name(aside), "no start boots the aside folder")
        self.assertEqual(start.verify(self.root), [])
        self.assertNotIn(self.root / "versions" / aside, prune.plan(self.root))
        self.assertIn(self.root / "versions" / aside, prune.plan(self.root, now=time.time() + prune.ASIDE_KEPT_SECONDS + 60))
        out = io.StringIO()
        with mock.patch.object(start, "BOOT", lambda version: None), contextlib.redirect_stdout(out):
            start.main(["status"], root=self.root)
        self.assertIn(f"{aside}: a failing copy a repair moved aside", out.getvalue())

    def test_the_offer_allows_the_installed_version_for_a_repair_only(self):
        ledger = json.dumps({"version": "1.1.0", "fingerprint": "f" * 64}).encode()
        skill_md = b"---\nname: x\nmetadata:\n  version: 1.1.0\n---\n"
        blobs = {"shared/skills/manage-credentials/SKILL.md": skill_md, "shared/skills/manage-credentials/VERSION-LEDGER.json": ledger}
        patches = [mock.patch.object(mirror, "check", return_value=self.root / "mirror" / "brain.git"),
                   mock.patch.object(mirror, "head", side_effect=lambda root, env, ref="x": "b" * 40),
                   mock.patch.object(source, "_blob", side_effect=lambda repo, commit, relative, env: blobs.get(relative)),
                   mock.patch.object(source, "commit_fingerprint", return_value="f" * 64),
                   mock.patch.object(mirror, "run", return_value=(0, "Someone\x002026-12-06", ""))]
        with contextlib.ExitStack() as stack:
            for patcher in patches:
                stack.enter_context(patcher)
            self.assertIsNone(source.offer(self.root, {}), "an install wants something newer")
            offer = source.offer(self.root, {}, repair=True)
            self.assertEqual((offer.version, offer.name), ("1.1.0", self.second))
            (self.root / "current.json").write_text(json.dumps({"current": "1.2.0-cccccccccccc", "previous": None}), "utf-8")
            self.assertIsNone(source.offer(self.root, {}, repair=True), "never an older version")

    def test_repair_needed_only_when_current_fails_and_no_previous_verifies(self):
        self.assertEqual(first.repair_needed(self.root), [])
        self.break_current()
        self.assertEqual(first.repair_needed(self.root), [], "previous verifies: start.py rollback is the way")
        path = self.root / "versions" / self.first / "site-packages" / "dependency.py"
        path.write_text("VALUE = 2\n", "utf-8")
        self.assertTrue(first.repair_needed(self.root))
        shutil.rmtree(self.root / "python" / self.python.name)  # previous's Python gone: it cannot run
        path.write_text("VALUE = 1\n", "utf-8")
        self.assertTrue(first.repair_needed(self.root))


if __name__ == "__main__":
    unittest.main()
