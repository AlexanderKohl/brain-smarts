"""Task numbers are claimed atomically: concurrent creators never share one.

`SessionCopiesTest` runs it for real (SMART-RULE-0022): a throwaway brain with local bare remotes, two
session copies made by `session.py start`, and processes of their own that claim at the same moment in
both. It proves that the copies of one computer never give out a number twice; two computers still can,
and the preflight's duplicate check catches that.
"""
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from unittest import mock

from brainfix import SCRIPTS, Brain, git

import task_new  # noqa: E402

SESSION = Path(__file__).resolve().parents[3] / "repository-preflight" / "scripts" / "session.py"
WAIT_SECONDS = 60
# Says it is ready, waits for the gate, then claims: every process starts claiming at the same moment.
CLAIMER = """import sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import task_new
root, gate, ready = Path(sys.argv[2]), Path(sys.argv[3]), Path(sys.argv[4])
ready.write_text("ready")
while not gate.exists():
    time.sleep(0.005)
for _ in range(int(sys.argv[5])):
    print(task_new.claim_id(root, "sam", 2026))
"""


class ClaimTest(unittest.TestCase):
    def setUp(self) -> None:
        self.brain = Brain()

    def tearDown(self) -> None:
        self.brain.close()

    def test_concurrent_claims_are_distinct(self):
        with ThreadPoolExecutor(max_workers=16) as pool:
            ids = list(pool.map(lambda _: task_new.claim_id(self.brain.root, "sam", 2026), range(48)))
        self.assertEqual(len(ids), len(set(ids)))
        self.assertEqual(sorted(ids)[0], "TASK-sam-2026-0001")

    def test_claims_are_ignored_by_git_and_count_toward_the_next_number(self):
        task_new.claim_id(self.brain.root, "sam", 2026)
        claims = self.brain.store / ".claims"
        self.assertEqual((claims / ".gitignore").read_text(encoding="utf-8"), "*\n")
        self.assertEqual(task_new.next_id(self.brain.root, "sam", 2026), "TASK-sam-2026-0002")
        self.assertEqual(task_new.next_id(self.brain.root, "bob", 2026), "TASK-bob-2026-0001")


@unittest.skipUnless(shutil.which("git"), "git is not installed")
class SessionCopiesTest(unittest.TestCase):
    """One brain, its shared checkout and two session copies, as session.py makes them. They are made
    once for the class, because that takes seconds; each test starts without a claim."""

    @classmethod
    def setUpClass(cls) -> None:
        cls.brain = Brain()
        cls.addClassCleanup(cls.brain.close)
        cls.brain.add("open", "TASK-sam-2026-0007-water-the-ferns",
                       "---\nid: TASK-sam-2026-0007\ntype: task\nauthor: sam\n---\n")
        (cls.brain.root / ".gitignore").write_text("memory/\nlibrary/\n", encoding="utf-8")
        for name, repo in (("mechanics", cls.brain.root), ("memory", cls.brain.root / "memory")):
            origin = cls.brain.tmp / f"{name}.git"
            git(cls.brain.tmp, "init", "-q", "--bare", str(origin))
            git(repo, "init", "-q")
            git(repo, "add", "-A")
            git(repo, "commit", "-q", "-m", "start")
            git(repo, "remote", "add", "origin", str(origin))
            git(repo, "push", "-q", "-u", "origin", "main")
        cls.alpha, cls.beta = cls.start("alpha"), cls.start("beta")
        cls.shared_claims = cls.brain.store / ".claims"

    @classmethod
    def start(cls, name: str) -> Path:
        folder = cls.brain.tmp / "sessions"
        done = subprocess.run([sys.executable, str(SESSION), "--root", str(cls.brain.root), "start", name,
                               "--sessions", str(folder)], capture_output=True, text=True, encoding="utf-8")
        if done.returncode:
            raise RuntimeError(done.stdout + done.stderr)
        return folder / name

    def tearDown(self) -> None:
        for root in (self.brain.root, self.alpha, self.beta):
            shutil.rmtree(root / "memory" / "tasks" / ".claims", ignore_errors=True)

    def test_two_copies_claiming_at_the_same_moment_get_different_numbers(self):
        gate, each, running = self.brain.tmp / "gate", 4, []
        for n, root in enumerate((self.alpha, self.beta, self.alpha, self.beta)):
            ready = self.brain.tmp / f"ready-{n}"
            running.append((ready, subprocess.Popen(
                [sys.executable, "-c", CLAIMER, str(SCRIPTS), str(root), str(gate), str(ready), str(each)],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True)))
        deadline = time.monotonic() + WAIT_SECONDS
        while not all(ready.exists() for ready, _ in running) and time.monotonic() < deadline:
            time.sleep(0.02)
        gate.write_text("go", encoding="utf-8")
        ids = []
        for _ready, process in running:
            out, err = process.communicate(timeout=WAIT_SECONDS)
            self.assertEqual(process.returncode, 0, err)
            ids += out.split()
        self.assertEqual(sorted(ids), [f"TASK-sam-2026-{n:04d}" for n in range(8, 8 + 4 * each)])

    def test_a_number_claimed_in_one_copy_is_taken_in_the_other_and_in_the_shared_checkout(self):
        self.assertEqual(task_new.claim_id(self.alpha, "sam", 2026), "TASK-sam-2026-0008")
        for root in (self.beta, self.brain.root):
            self.assertEqual(task_new.next_id(root, "sam", 2026), "TASK-sam-2026-0009")
        self.assertTrue((self.shared_claims / "TASK-sam-2026-0008").is_file())
        self.assertFalse((self.alpha / "memory" / "tasks" / ".claims").exists())
        for repo in (self.brain.root / "memory", self.alpha / "memory"):
            self.assertEqual(git(repo, "status", "--porcelain"), "")      # no session leaves changes there

    def test_a_brain_without_git_inside_another_brain_claims_in_its_own_memory(self):
        inner = self.brain.root / "temp" / "trial"
        (inner / "memory" / "tasks").mkdir(parents=True)
        self.addCleanup(shutil.rmtree, self.brain.root / "temp", ignore_errors=True)
        (inner / "CONTRACT.md").write_text("---\nid: contract\n---\n", encoding="utf-8")
        self.assertEqual(task_new.claim_id(inner, "sam", 2026), "TASK-sam-2026-0001")
        self.assertTrue((inner / "memory" / "tasks" / ".claims" / "TASK-sam-2026-0001").is_file())
        self.assertFalse(self.shared_claims.exists())

    def test_without_the_shared_checkout_a_copy_claims_in_its_own_folder(self):
        import session
        nowhere = Path(tempfile.gettempdir()) / "no-brain-is-here"
        for found in ({"return_value": None}, {"return_value": nowhere}, {"side_effect": FileNotFoundError("git")}):
            with self.subTest(found), mock.patch.object(session, "shared_root", **found):
                taken = task_new.claim_id(self.alpha, "sam", 2026)
                self.assertTrue((self.alpha / "memory" / "tasks" / ".claims" / taken).is_file())
        self.assertFalse(self.shared_claims.exists())
        # Found again: the numbers the copy took on its own still count in it.
        self.assertEqual(task_new.claim_id(self.alpha, "sam", 2026), "TASK-sam-2026-0011")


if __name__ == "__main__":
    unittest.main()
