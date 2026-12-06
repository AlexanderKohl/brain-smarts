"""Stage 4 review round 4, packet W (FIXES-round4.md "After the paper check" and PAPER-CHECK-round4.md; findings
M3, L12, and V10's migrate.py texts): the migration rerun narrowed.

W1 (M3): once `layout` is recorded the new places are live. migrate.begin compares the clones and the vault folder
(not the configuration file or brain_root: first.py from another checkout changes those alone) and, when one
differs from the record, refuses with the final by-hand row move-places-differ naming the differing places;
nothing is dropped, copied or removed, and the record keeps its brain_root for `retired`. Before `layout`, U1's
drop still applies.
W2 (L12): while PORTABLE_VAULT_PATH is set, first.old_places takes the folder of the vault it names as the old
vault place (proved like the others), says so naming it and the default folder, and the move copies that vault;
the tray and the status check started from the root get an environment without the variable, which the
installed copy refuses (U4).
V10: the texts of migrate.py that the repair install reaches (stop_tray, start_tray) come from the recovery
table: old-tray-answering, old-agent-holds-lock, tray-not-answering (while the move is pending) and
verifies-not-starting (after a repair of a finished root).

The rule added by the paper check: every final row's test carries out the printed step literally on the fixture
(here: the configuration set back to the recorded places) and then asserts that start.py cli brain_secrets
--version exits 0 (assertStarts: since review round 6, Y3, the real root of tests/real_root.py started as a
child). Every test here failed on the code before the fixes: the rows did not exist (KeyError), begin dropped the
record instead of refusing, old_places had no vault_data and no say, and migrate had no launch_tray, tray_row or
differing_places."""
from __future__ import annotations

import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import inspect
import json
import os
import shutil
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
import test_install_4b_unit as fixtures  # noqa: E402  (temporary folders)
import test_r3_t_recovery as round3  # noqa: E402  (ENTRY, the round 3 row tests)
import test_r4_v_recovery as round4  # noqa: E402  (the round 4 packet V row tests)
import real_root  # noqa: E402  (the real installed root of round 6, Y3)
import agent_update  # noqa: E402
import child_process  # noqa: E402
import portable_vault  # noqa: E402
from install import first, migrate, recovery, start  # noqa: E402
from vault_agent_runtime import tray_log_path  # noqa: E402

ENTRY = round3.ENTRY
URL = round3.URL
NEW_ROWS = ("move-places-differ", "old-agent-holds-lock", "old-tray-answering", "tray-not-answering")
# The functions of migrate.py the repair install reaches (first.repair_switch, and the move's rerun): none may
# write a repair of its own.
REACHED = (migrate.begin, migrate.differing_places, migrate.stop_tray, migrate.start_tray, migrate.restart_tray,
           migrate.tray_row, migrate.launch_tray, migrate.cli_status)
CHANGED = [SCRIPTS / "install" / name for name in ("migrate.py", "first.py", "recovery.py")] + [Path(__file__)]
VAULT = b"ciphertext, never read here"


def write_config(brain: Path, values: dict) -> Path:
    config = brain / first.CONFIG_RELATIVE
    config.parent.mkdir(parents=True, exist_ok=True)
    config.write_text(json.dumps(values), "utf-8")
    return config


class Clock:
    """A clock the tests advance by sleeping."""

    def __init__(self) -> None:
        self.now = 0.0

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


class StaticTest(unittest.TestCase):
    """T6 carried on: every row has a test, the reached functions own no text, the files stay under 800 lines."""

    def test_every_row_has_a_test_in_rounds_3_4_or_here(self):
        import test_r5_x_fixes as round5  # noqa: E402  (here, not at the top: that file imports this one)
        import test_r6_y_fixes as round6  # noqa: E402
        import test_r7_z_fixes as round7  # noqa: E402
        classes = (round3.RowTest, round4.RowTest, RowTest, round5.RowTest, round6.RowTest, round7.RowTest)
        tested = {name[len("test_row_"):].replace("_", "-") for cls in classes for name in dir(cls)
                  if name.startswith("test_row_")}
        self.assertEqual(tested, set(recovery.rows(start)))
        for key in NEW_ROWS:
            self.assertIn(key, recovery.rows(start), key)
            # move-places-differ's row test moved to round 7 (Z4), where it runs through first.py as a child.
            where = round7.RowTest if key == "move-places-differ" else RowTest
            self.assertTrue(hasattr(where, "test_row_" + key.replace("-", "_")), key)
        self.assertEqual(list(recovery.rows(start)), sorted(recovery.rows(start)), "alphabetical by key")

    def test_the_rows_are_as_the_spec_says(self):
        rows = recovery.rows(start)
        self.assertTrue(rows["move-places-differ"]["final"])
        self.assertTrue(recovery.repair("move-places-differ", start, places="x").startswith("Repair: by hand: "))
        for key in ("old-agent-holds-lock", "old-tray-answering", "tray-not-answering"):
            self.assertFalse(rows[key]["final"], key)
            self.assertIn("first.py again", rows[key]["step"], key)
        self.assertEqual(rows["tray-not-answering"]["run_by"], recovery.FIRST)
        self.assertEqual(rows["old-tray-answering"]["run_by"], recovery.OWNER)
        self.assertIn("status check failed", rows["verifies-not-starting"]["state"], "the repair's tray that does not answer")

    def test_the_functions_the_repair_install_reaches_write_no_repair_of_their_own(self):
        for function in REACHED:
            self.assertNotIn("Repair:", inspect.getsource(function), function.__name__)

    def test_the_files_stay_under_800_lines_without_an_em_dash_or_the_word(self):
        for path in CHANGED:
            text = path.read_text("utf-8")
            self.assertLess(len(text.splitlines()), 800, path.name)
            self.assertNotIn("\u2014", text, path.name)
            self.assertNotIn("sta" + "ff", text.lower(), path.name)


class RowTest(real_root.RealRootCase):
    """One test per row added here: the state, the refusal naming the row alone, the printed step carried out,
    and a copy that starts (the real root's start.py as a child)."""

    SHORT = "r4w"

    def make_brain(self, base: Path, name: str, personal: Path) -> Path:
        brain = base / name
        write_config(brain, {"enabled": True, "person": "p", "personal_clone": str(personal)})
        (brain / "memory" / "OWNER.md").write_text(f"---\nbrain_root: {brain}\nproject_repos_root: {base / 'dev'}\n---\n",
                                                  "utf-8")
        (brain / migrate.VAULT_FOLDER).mkdir(parents=True)
        (brain / migrate.VAULT_FOLDER / "credentials.vault").write_bytes(VAULT)
        return brain

    def plan_of(self, brain: Path, lines: list | None = None) -> migrate.Plan:
        places = first.old_places(brain, say=(lines if lines is not None else []).append)
        return migrate.plan(self.root, brain, places, URL)

    def journal_at(self, plan_: migrate.Plan, steps) -> bytes:
        (self.root / migrate.JOURNAL).unlink(missing_ok=True)  # the template's own finished journal
        migrate.begin(plan_, say=lambda line: None)
        for step in steps:
            migrate.record(self.root, step)
        migrate.note(self.root, data=["credentials.vault"], old_hashes={"credentials.vault": "a"},
                     new_hashes={"credentials.vault": "b"}, data_conflict=[])
        (self.root / "data").mkdir(exist_ok=True)  # the data the record says was copied (round 5, X2: data-absent otherwise)
        return (self.root / migrate.JOURNAL).read_bytes()

    # -- W1: the record is live once `layout` is recorded (the row's own test, through first.py as a child, is
    # tests/test_r7_z_fixes.py's since round 7, Z4; this one proves what begin compares and leaves alone) ------------
    def test_w1_begin_compares_the_live_places_and_drops_nothing(self):
        base = fixtures.temporary(self, "r4w-places-")
        recorded_clone = base / "dev" / "brain-secrets"
        brain = self.make_brain(base, "brain", recorded_clone)
        before = self.journal_at(self.plan_of(brain), migrate.BEFORE)
        self.assertEqual(json.loads(before)["brain_root"], str(brain))
        corrected = base / "corrected" / "brain-secrets"
        write_config(brain, {"enabled": True, "person": "p", "personal_clone": str(corrected)})
        said, asked = [], []
        with self.assertRaises(migrate.Refused) as caught:
            migrate.begin(self.plan_of(brain, said), say=said.append)
        text = " ".join(caught.exception.problems)
        line = self.assertRowAlone(text, "move-places-differ", places=f"personal_clone {recorded_clone}")
        self.assertTrue(line.startswith("Repair: by hand: "))
        self.assertIn(f"personal_clone is {corrected} (recorded {recorded_clone})", text)
        self.assertIn(str(self.root / migrate.JOURNAL), text)
        self.assertNotIn("relay_clone", text, "only the differing places are named")
        self.assertEqual(said, [], "nothing is said about dropping")
        self.assertEqual((self.root / migrate.JOURNAL).read_bytes(), before, "nothing is dropped")
        with self.assertRaises(migrate.Refused):  # the move itself refuses before anything is asked, copied or removed
            migrate.move(self.plan_of(brain), check=lambda: [], ask=lambda prompt: asked.append(prompt) or "yes",
                         say=said.append, seconds=0.2)
        self.assertEqual(asked, [])
        self.assertEqual([p.name for p in (self.root / "data").iterdir() if p.name != migrate.VAULT_LOCK], [],
                         "nothing copied (the empty folder is journal_at's; the lock file is the fence's)")
        self.assertEqual((self.root / migrate.JOURNAL).read_bytes(), before)
        # The step, as printed: the configuration set back to the recorded place, then first.py again (begin).
        write_config(brain, {"enabled": True, "person": "p", "personal_clone": str(recorded_clone)})
        migrate.begin(self.plan_of(brain), say=said.append)
        self.assertEqual((self.root / migrate.JOURNAL).read_bytes(), before, "the record stays whole")
        self.assertEqual(said, [])
        # Another checkout (a session copy): the configuration file and brain_root differ alone, and pass.
        session = base / "session"
        shutil.copytree(brain, session)
        (session / migrate.VAULT_FOLDER / "credentials.vault").unlink()  # a worktree holds no vault: OWNER.md's brain_root decides
        migrate.begin(self.plan_of(session), say=said.append)
        data = migrate.journal(self.root)
        self.assertEqual(data["brain_root"], str(brain), "the journal's brain_root stays, for retired")
        self.assertEqual(data["old"]["config"], str(brain / first.CONFIG_RELATIVE))
        self.assertEqual(data["steps"], list(migrate.BEFORE))
        self.assertEqual(data["old_hashes"], {"credentials.vault": "a"})
        # The vault folder is compared too: PORTABLE_VAULT_PATH naming another folder refuses, naming vault_data.
        elsewhere = base / "elsewhere" / "credentials.vault"
        with mock.patch.dict(os.environ, {migrate.VAULT_PATH_VARIABLE: str(elsewhere)}):
            with self.assertRaises(migrate.Refused) as caught:
                migrate.begin(self.plan_of(brain), say=said.append)
        text = " ".join(caught.exception.problems)
        self.assertIn(f"vault_data is {elsewhere.parent} (recorded {brain / migrate.VAULT_FOLDER})", text)
        self.assertNotIn("personal_clone", text)
        self.assertEqual((self.root / migrate.JOURNAL).read_bytes(), before)
        self.assertStarts()

    def test_before_layout_other_places_still_drop_the_record_as_round_3_said(self):
        base = fixtures.temporary(self, "r4w-u1-")
        brain = self.make_brain(base, "brain", base / "dev" / "brain-secrets")
        self.journal_at(self.plan_of(brain), migrate.BEFORE[:6])
        write_config(brain, {"enabled": True, "person": "p", "personal_clone": str(base / "corrected" / "brain-secrets")})
        said = []
        migrate.begin(self.plan_of(brain), say=said.append)
        data = migrate.journal(self.root)
        self.assertEqual(data["steps"], [])
        self.assertNotIn("old_hashes", data)
        self.assertEqual(len(said), 1)
        self.assertIn("differ", said[0])
        self.assertEqual(migrate.differing_places(None, {}), {}, "no record: nothing to compare")

    def test_after_the_switch_differing_places_refuse_too(self):
        base = fixtures.temporary(self, "r4w-switched-")
        brain = self.make_brain(base, "brain", base / "dev" / "brain-secrets")
        before = self.journal_at(self.plan_of(brain), (*migrate.BEFORE, "switched"))
        write_config(brain, {"enabled": True, "person": "p", "personal_clone": str(base / "corrected" / "brain-secrets")})
        with self.assertRaises(migrate.Refused) as caught:
            migrate.begin(self.plan_of(brain), say=lambda line: None)
        self.assertIn(recovery.repair("move-places-differ", start, places=f"personal_clone {base / 'dev' / 'brain-secrets'}"),
                      caught.exception.problems[0])
        self.assertEqual((self.root / migrate.JOURNAL).read_bytes(), before)

    # -- V10: stop_tray's texts ---------------------------------------------------------------------------------
    def stop(self, running: bool, holder: str | None, said: list, asked: list) -> None:
        clock = Clock()
        migrate.stop_tray(self.root, say=said.append, ask=lambda prompt: asked.append(prompt) or "", running=lambda: running,
                          held=lambda: holder, clock=clock.clock, sleep=clock.sleep)

    def test_row_old_tray_answering(self):
        said, asked = [], []
        with self.assertRaises(migrate.Refused) as caught:
            self.stop(True, None, said, asked)
        text = " ".join(caught.exception.problems)
        self.assertIn("the old Vault Agent still answers", text)
        self.assertRowAlone(text, "old-tray-answering")
        self.assertEqual(len(asked), 1)
        self.stop(False, None, said, asked)  # the step: the owner quits the tray; first.py again finds it gone
        self.assertEqual(len(asked), 1, "no second question")
        self.assertStarts()

    def test_row_old_agent_holds_lock(self):
        said, asked = [], []
        holder = f"process 4242, which holds {self.root / 'agent.lock'}"
        with self.assertRaises(migrate.Refused) as caught:
            self.stop(False, holder, said, asked)
        text = " ".join(caught.exception.problems)
        self.assertIn(f"no longer answers but still runs: {holder}", text)
        line = self.assertRowAlone(text, "old-agent-holds-lock", holder=holder)
        self.assertIn("end process 4242", line)
        self.stop(False, None, said, asked)  # the step: the process ended; first.py again finds the lock free
        self.assertStarts()

    # -- V10: start_tray's texts ----------------------------------------------------------------------------------
    def pending_journal(self) -> None:
        """A move whose finish stopped at `launched`: the tray is started, the rerun does not resync."""
        (self.root / migrate.JOURNAL).unlink()  # the template's finished journal: this one stops at launched
        migrate.begin(migrate.Plan(root=self.root, brain_root=Path("C:/brain"), origin_url=URL, old={}, new={}),
                      say=lambda line: None)
        for step in (*migrate.BEFORE, "switched", "resynced", "retired", "autostart", "launched"):
            migrate.record(self.root, step)
        self.assertTrue(migrate.pending(self.root))

    def start_tray_with(self, stamps: list, status: tuple) -> str:
        clock = Clock()
        return migrate.start_tray(self.root, say=lambda line: None, launch=lambda root, args: None,
                                  stamp=lambda: stamps.pop(0) if len(stamps) > 1 else stamps[0],
                                  status=lambda root: status, clock=clock.clock, sleep=clock.sleep, seconds=5)

    def test_row_tray_not_answering(self):
        self.pending_journal()
        with self.assertRaises(migrate.Refused) as caught:
            self.start_tray_with([None], (0, "ok"))
        text = " ".join(caught.exception.problems)
        self.assertIn("wrote no state file within 5 s", text)
        self.assertRowAlone(text, "tray-not-answering", why="no state file", log=tray_log_path())
        self.assertIn(str(tray_log_path()), text)
        self.assertNotIn("Startup shortcut", text, "migrate.py's own text is gone")
        with self.assertRaises(migrate.Refused) as caught:
            self.start_tray_with([None, (1, 2)], (1, "the agent refused"))
        text = " ".join(caught.exception.problems)
        self.assertIn("status failed: the agent refused", text)
        self.assertRowAlone(text, "tray-not-answering", why="the status check failed", log=tray_log_path())
        self.assertTrue(migrate.pending(self.root), "the move is still pending: first.py again finishes it")
        said = []  # the step: first.py again, which finishes the move (migrate.finish) and starts the tray again
        migrate.finish(self.root, check=lambda: [], say=said.append, ask=lambda prompt: "", stop=lambda root, **kw: None,
                       pull=lambda root, say: None, restart=lambda root, **kw: "Vault Agent unlocked")
        self.assertFalse(migrate.pending(self.root))
        self.assertIn("start.py cli vaultctl.py status: Vault Agent unlocked", said)
        self.assertStarts()

    def test_after_a_repair_of_a_finished_root_the_row_is_verifies_not_starting(self):
        self.assertFalse(migrate.pending(self.root))
        with self.assertRaises(migrate.Refused) as caught:
            self.start_tray_with([None], (0, "ok"))
        text = " ".join(caught.exception.problems)
        line = self.assertRowAlone(text, "verifies-not-starting", root=self.root, log=tray_log_path())
        self.assertTrue(line.startswith("Repair: by hand: "))
        self.assertNotIn("first.py", line, "first.py would refuse copy-installed: the copy verifies")
        self.assertEqual(migrate.tray_row(self.root, "x"), line)
        self.push_version("1.2.0")  # the step: a corrected version pushed, then start.py install
        done = self.start("install")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertEqual(self.current()[0].partition("-")[0], "1.2.0")
        self.assertStarts()

    # -- W2: the tray and the status check get no PORTABLE_VAULT_PATH ---------------------------------------------
    def test_the_launched_tray_and_the_status_check_get_no_vault_variable(self):
        done = types.SimpleNamespace(returncode=0, stdout="Vault Agent unlocked\n", stderr="")
        with mock.patch.dict(os.environ, {migrate.VAULT_PATH_VARIABLE: "D:\\secure\\credentials.vault"}), \
                mock.patch.object(child_process, "popen_detached", return_value="process") as popen, \
                mock.patch.object(child_process, "run", return_value=done) as run:
            self.assertEqual(migrate.launch_tray(self.root, []), "process")
            self.assertEqual(migrate.cli_status(self.root), (0, "Vault Agent unlocked"))
            self.assertIn(migrate.VAULT_PATH_VARIABLE, os.environ, "os.environ is not written")
        self.assertEqual(popen.call_args.args[0], agent_update.entry_command(self.root, "tray", [], windowless=True))
        for call in (popen.call_args, run.call_args):
            env = call.kwargs["env"]
            self.assertNotIn(migrate.VAULT_PATH_VARIABLE, {key.upper() for key in env})
            self.assertIn("PATH", {key.upper() for key in env}, "the rest of the environment stays")
            self.assertEqual(call.kwargs["cwd"], str(self.root))
        self.assertIs(migrate.start_tray.__defaults__, None, "launch defaults to launch_tray inside start_tray")
        self.assertIn("launch = launch or launch_tray", inspect.getsource(migrate.start_tray))


class VaultVariable(unittest.TestCase):
    """W2: first.py takes PORTABLE_VAULT_PATH's folder as the old vault place, says so, and the move moves it."""

    def setUp(self):
        self.base = fixtures.temporary(self, "r4w-vault-")
        self.brain = self.base / "brain"
        self.config = write_config(self.brain, {"enabled": True, "person": "p"})
        self.elsewhere = self.base / "elsewhere"
        self.elsewhere.mkdir()
        (self.elsewhere / "credentials.vault").write_bytes(VAULT)
        self.default = self.brain / migrate.VAULT_FOLDER
        self.default.mkdir(parents=True)
        (self.default / "credentials.vault").write_bytes(b"the default folder's vault, not the owner's")
        patcher = mock.patch.dict(os.environ, {migrate.VAULT_PATH_VARIABLE: str(self.elsewhere / "credentials.vault"),
                                               "USERPROFILE": str(self.base / "profile"), "HOME": str(self.base / "profile")})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.root = self.base / "root"
        self.root.mkdir()
        self.said = []

    def places(self) -> dict[str, Path]:
        return first.old_places(self.brain, say=self.said.append)

    def test_the_variables_folder_is_the_old_vault_place_and_both_folders_are_named(self):
        places = self.places()
        self.assertEqual(places["vault_data"], self.elsewhere)
        self.assertEqual(first.variable_vault_folder(self.brain), self.elsewhere)
        self.assertEqual(len(self.said), 1, self.said)
        for named in (migrate.VAULT_PATH_VARIABLE, str(self.elsewhere), str(self.default), "refuses the variable"):
            self.assertIn(named, self.said[0])
        proved = first.clone_paths(places)
        self.assertIn(self.elsewhere, proved, "proved like the others")
        self.assertIn(self.elsewhere / "credentials.vault", proved)
        plan_ = migrate.plan(self.root, self.brain, places, URL)
        self.assertEqual(plan_.old["vault_data"], self.elsewhere)
        shown = "\n".join(migrate.shown_lines(plan_))
        self.assertIn(f"vault data (credentials.vault): {self.elsewhere} to {self.root / 'data'}", shown)

    def test_the_move_moves_that_vault(self):
        plan_ = migrate.plan(self.root, self.brain, self.places(), URL)
        migrate.move(plan_, check=lambda: [], ask=lambda prompt: "yes", say=self.said.append, seconds=0.2)
        self.assertEqual((self.root / "data" / "credentials.vault").read_bytes(), VAULT)
        data = migrate.journal(self.root)
        self.assertEqual(data["old"]["vault_data"], str(self.elsewhere))
        self.assertEqual(data["data"], ["credentials.vault"])
        self.assertEqual((self.elsewhere / "credentials.vault").read_bytes(), VAULT, "nothing is removed from the old place")
        closing = "\n".join(migrate.closing_lines({k: Path(v) for k, v in data["old"].items()}, data["data"]))
        self.assertIn(str(self.elsewhere / "credentials.vault"), closing)

    def test_settled_places_passes_the_variables_folder_on(self):
        proof = types.SimpleNamespace(prove=lambda paths: [])
        places = first.settled_places(self.brain, proof, say=self.said.append)
        self.assertEqual(places["vault_data"], self.elsewhere)
        self.assertEqual(len(self.said), 1)

    def test_without_the_variable_the_default_folder_decides(self):
        with mock.patch.dict(os.environ, {migrate.VAULT_PATH_VARIABLE: ""}):
            os.environ.pop(migrate.VAULT_PATH_VARIABLE)
            places = self.places()
            self.assertNotIn("vault_data", places)
            self.assertIsNone(first.variable_vault_folder(self.brain))
            self.assertEqual(migrate.plan(self.root, self.brain, places, URL).old["vault_data"], self.default)
        self.assertEqual(self.said, [])

    def test_a_relative_value_is_read_from_the_working_folder_as_portable_vault_did(self):
        with mock.patch.dict(os.environ, {migrate.VAULT_PATH_VARIABLE: "secure\\credentials.vault"}):
            self.assertEqual(first.variable_vault_folder(self.brain), Path(os.path.abspath("secure")))

    def test_after_the_install_the_variable_is_refused_as_round_3_said(self):
        layout_ = types.SimpleNamespace(vault_file=lambda name: self.root / "data" / name)
        with mock.patch.object(portable_vault, "installed_layout", return_value=layout_), \
                self.assertRaises(portable_vault.CredentialError) as refused:
            portable_vault.PortableVault()
        self.assertIn(migrate.VAULT_PATH_VARIABLE, str(refused.exception))
        self.assertEqual(portable_vault.VAULT_PATH_VARIABLE, migrate.VAULT_PATH_VARIABLE, "one name, everywhere")


if __name__ == "__main__":
    unittest.main()
