"""Behavioural tests for full_run.py: one full run per machine, its result shared in its folder.

Each test uses a throwaway Git repository and a throwaway state folder; the commands are short
Python one-liners, never a real test suite.

Run from the repository root:
    python -m unittest discover -s shared/skills/delegate-work/scripts/tests -v
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parents[1]
FULL_RUN = SCRIPTS / "full_run.py"
sys.path.insert(0, str(SCRIPTS))

import full_run  # noqa: E402

# Appends "start" and "end" lines to runs.log in the repository, sleeping in between.
SLOW = ("import sys, time; f = open('runs.log', 'a'); f.write('start\\n'); f.flush(); "
        "time.sleep(float(sys.argv[1])); print('\\n'.join(f'line {i}' for i in range(300))); "
        "f.write('end\\n'); f.close(); sys.exit(int(sys.argv[2]))")


class FullRunTestCase(unittest.TestCase):
    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="brain-full-run-"))
        self.repo = self.base / "repo"
        self.state = self.base / "state"
        self.repo.mkdir()
        for args in (("init", "-q"), ("add", "tracked.txt"), ("commit", "-q", "-m", "first")):
            if args[0] == "add":
                (self.repo / "tracked.txt").write_text("one\n", encoding="utf-8")
                (self.repo / ".gitignore").write_text("runs.log\n", encoding="utf-8")
            subprocess.run(["git", "-c", "user.name=Example Tester", "-c", "user.email=tester@example.com",
                            "-C", str(self.repo), *args], check=True, capture_output=True)
        self.children: list[subprocess.Popen] = []

    def tearDown(self) -> None:
        for child in self.children:
            if child.poll() is None:
                child.kill()
            child.communicate()
        shutil.rmtree(self.base, ignore_errors=True)

    def argv(self, *extra: str, seconds: float = 0.0, exit_code: int = 0) -> list[str]:
        return [sys.executable, str(FULL_RUN), "run", "--repo", str(self.repo), "--state-dir", str(self.state),
                "--poll", "0.1", *extra, "--", sys.executable, "-c", SLOW, str(seconds), str(exit_code)]

    def start(self, *extra: str, seconds: float, exit_code: int = 0) -> subprocess.Popen:
        child = subprocess.Popen(self.argv(*extra, seconds=seconds, exit_code=exit_code),
                                 stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
        self.children.append(child)
        lock = self.state / "lock.json"
        deadline = time.monotonic() + 20
        while not (lock.exists() and (self.repo / "runs.log").exists()):
            self.assertLess(time.monotonic(), deadline, "the first run never took the lock")
            time.sleep(0.05)
        return child

    def call(self, *extra: str, seconds: float = 0.0, exit_code: int = 0) -> tuple[int, dict, str]:
        done = subprocess.run(self.argv(*extra, seconds=seconds, exit_code=exit_code),
                              capture_output=True, text=True, encoding="utf-8", timeout=60)
        return done.returncode, json.loads(done.stdout), done.stderr

    def finish(self, child: subprocess.Popen) -> tuple[int, dict]:
        out, _ = child.communicate(timeout=60)
        return child.returncode, json.loads(out)

    def starts(self) -> int:
        return (self.repo / "runs.log").read_text(encoding="utf-8").count("start")

    def test_a_run_records_the_commit_tree_exit_code_and_last_200_lines(self) -> None:
        code, result, _ = self.call("--name", "suite")
        self.assertEqual(code, 0)
        head = subprocess.run(["git", "-C", str(self.repo), "rev-parse", "HEAD"], capture_output=True,
                              text=True).stdout.strip()
        self.assertEqual(result["commit"], head)
        self.assertEqual(result["name"], "suite")
        self.assertEqual(result["exit_code"], 0)
        self.assertFalse(result["shared_with_caller"])
        self.assertEqual(len(result["summary"]), 200)
        self.assertEqual(result["summary"][-1], "line 299")
        self.assertTrue(Path(result["output_file"]).is_file())
        for key in ("repo", "tree", "started", "finished"):
            self.assertTrue(result[key], key)

    def test_one_run_at_a_time_and_the_second_caller_receives_the_first_result(self) -> None:
        first = self.start(seconds=1.5)
        code, received, err = self.call()
        first_code, first_result = self.finish(first)
        self.assertEqual(self.starts(), 1, "the second caller must not start a second run")
        self.assertEqual((code, first_code), (0, 0))
        self.assertTrue(received["shared_with_caller"])
        self.assertTrue(received["same_tree"])
        self.assertEqual(received["run_id"], first_result["run_id"])
        self.assertEqual(received["caller_tree"], first_result["tree"])
        self.assertIn("equals your tree", err)

    def test_a_caller_with_another_tree_is_told_the_result_is_no_verdict_on_its_change(self) -> None:
        first = self.start(seconds=1.5)
        (self.repo / "tracked.txt").write_text("two\n", encoding="utf-8")
        code, received, err = self.call()
        _, first_result = self.finish(first)
        self.assertEqual(self.starts(), 1)
        self.assertEqual(code, full_run.EXIT_OTHER_TREE)
        self.assertFalse(received["same_tree"])
        self.assertNotEqual(received["caller_tree"], first_result["tree"])
        self.assertEqual(received["exit_code"], 0)
        self.assertIn("differs from your tree", err)

    def test_a_failing_run_is_shared_with_its_exit_code(self) -> None:
        first = self.start(seconds=1.5, exit_code=3)
        code, received, _ = self.call()
        first_code, _ = self.finish(first)
        self.assertEqual(self.starts(), 1)
        self.assertEqual((first_code, code), (3, 3))
        self.assertEqual(received["exit_code"], 3)
        self.assertTrue(received["same_tree"])

    def test_a_stale_lock_is_taken_over_with_a_warning(self) -> None:
        gone = subprocess.Popen([sys.executable, "-c", "pass"])
        gone.wait()
        self.state.mkdir()
        (self.state / "lock.json").write_text(json.dumps({"run_id": "stale-run", "pid": gone.pid,
                                                      "started": "2026-01-01T00:00:00+00:00"}), encoding="utf-8")
        code, result, err = self.call()
        self.assertEqual(code, 0)
        self.assertIn("took over a stale lock", err)
        self.assertFalse(result["shared_with_caller"])
        self.assertEqual(self.starts(), 1)
        self.assertFalse((self.state / "lock.json").exists())

    def test_a_waiting_caller_gives_up_after_its_timeout(self) -> None:
        first = self.start(seconds=3)
        code, received, _ = self.call("--timeout", "0.3")
        self.assertEqual(code, full_run.EXIT_TIMEOUT)
        self.assertTrue(received["timed_out"])
        self.finish(first)
        self.assertEqual(self.starts(), 1)

    def test_latest_prints_the_last_result_without_running(self) -> None:
        done = subprocess.run([sys.executable, str(FULL_RUN), "latest", "--repo", str(self.repo),
                               "--state-dir", str(self.state)], capture_output=True, text=True)
        self.assertEqual(done.returncode, 1)
        _, ran, _ = self.call(exit_code=2)
        done = subprocess.run([sys.executable, str(FULL_RUN), "latest", "--repo", str(self.repo),
                               "--state-dir", str(self.state)], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(done.returncode, 0)
        latest = json.loads(done.stdout)
        self.assertEqual(latest["run_id"], ran["run_id"])
        self.assertEqual(latest["exit_code"], 2)
        self.assertTrue(latest["same_tree"])
        self.assertEqual(self.starts(), 1)

    def run_beside(self, other: Path) -> None:
        """A run of `other` asked for during a run of self.repo starts only after that one has ended."""
        stamps = self.base / "stamps.log"
        code = ("import sys, time; f = open(sys.argv[1], 'a'); f.write(sys.argv[2] + ' start\\n'); f.flush(); "
                "time.sleep(1); f.write(sys.argv[2] + ' end\\n'); f.close()")

        def begin(repo: Path, label: str) -> subprocess.Popen:
            child = subprocess.Popen(
                [sys.executable, str(FULL_RUN), "run", "--repo", str(repo), "--state-dir", str(self.state),
                 "--poll", "0.1", "--", sys.executable, "-c", code, str(stamps), label],
                stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
            self.children.append(child)
            return child

        first = begin(self.repo, "first")
        deadline = time.monotonic() + 20
        while not stamps.exists():
            self.assertLess(time.monotonic(), deadline, "the first run never started")
            time.sleep(0.05)
        second = begin(other, "second")
        self.assertIn("our turn, then running", second.stderr.readline())
        (other / "tracked.txt").write_text("changed during the wait\n", encoding="utf-8")
        out, err = second.communicate(timeout=60)
        self.finish(first)
        self.assertEqual(stamps.read_text(encoding="utf-8").splitlines(),
                         ["first start", "first end", "second start", "second end"])
        self.assertEqual(second.returncode, 0)
        self.assertFalse(json.loads(out)["shared_with_caller"], "the second folder gets a run of its own")
        self.assertEqual(json.loads(out)["tree"], full_run.tree_state(other)[1],
                         "the result names the tree that was run, not the one at the time of asking")

    def test_another_worktree_of_the_repository_waits_for_its_turn_and_then_runs(self) -> None:
        other = self.base / "worktree"
        subprocess.run(["git", "-C", str(self.repo), "worktree", "add", "-q", str(other)], check=True,
                       capture_output=True)
        self.run_beside(other)

    def test_another_repository_waits_for_its_turn_and_then_runs(self) -> None:
        other = self.base / "other"
        subprocess.run(["git", "clone", "-q", str(self.repo), str(other)], check=True, capture_output=True)
        self.run_beside(other)

    def hold(self, label: str, *extra: str, seconds: float = 0.5, exit_code: int = 0) -> subprocess.Popen:
        code = ("import sys, time; f = open(sys.argv[1], 'a'); f.write(sys.argv[2] + ' start\\n'); f.flush(); "
                "time.sleep(float(sys.argv[3])); f.write(sys.argv[2] + ' end\\n'); f.close(); print('said', sys.argv[2]); "
                "sys.exit(int(sys.argv[4]))")
        child = subprocess.Popen(
            [sys.executable, str(FULL_RUN), "hold", "--repo", str(self.repo), "--state-dir", str(self.state),
             "--poll", "0.1", *extra, "--", sys.executable, "-c", code, str(self.base / "stamps.log"), label,
             str(seconds), str(exit_code)], stdout=subprocess.PIPE, stderr=subprocess.PIPE, text=True, encoding="utf-8")
        self.children.append(child)
        return child

    def wait_until(self, ready, what: str) -> None:
        deadline = time.monotonic() + 20
        while not ready():
            self.assertLess(time.monotonic(), deadline, what)
            time.sleep(0.05)

    def stamps(self) -> list[str]:
        path = self.base / "stamps.log"
        return path.read_text(encoding="utf-8").splitlines() if path.exists() else []

    def test_hold_passes_output_and_exit_code_through_and_shares_nothing_in_its_own_folder(self) -> None:
        first = self.hold("first", seconds=1, exit_code=3)
        self.wait_until(self.stamps, "the first hold never started")
        second = self.hold("second")
        out, _ = first.communicate(timeout=60)
        self.assertEqual((first.returncode, out.strip()), (3, "said first"))
        out, _ = second.communicate(timeout=60)
        self.assertEqual((second.returncode, out.strip()), (0, "said second"))
        self.assertEqual(self.stamps(), ["first start", "first end", "second start", "second end"])

    def test_a_run_behind_a_hold_of_its_own_folder_runs_for_itself(self) -> None:
        held = self.hold("held", seconds=1)
        self.wait_until(self.stamps, "the hold never started")
        code, result, _ = self.call()
        held.communicate(timeout=60)
        self.assertEqual(code, 0)
        self.assertFalse(result["shared_with_caller"])
        self.assertEqual(self.starts(), 1)

    def test_callers_are_served_in_the_order_they_asked_and_a_first_one_ahead_of_them(self) -> None:
        self.hold("holder", seconds=3)
        self.wait_until(self.stamps, "the holder never started")
        queue = self.state / "queue"
        for count, (label, extra) in enumerate((("one", ()), ("two", ()), ("push", ("--first",))), start=1):
            self.hold(label, *extra, seconds=0.1)
            self.wait_until(lambda: len(list(queue.glob("[0-9]*.json"))) == count, f"{label} took no ticket")
        for child in self.children:
            child.communicate(timeout=60)
        self.assertEqual([s.split()[0] for s in self.stamps() if s.endswith("start")], ["holder", "push", "one", "two"])

    def test_a_waiting_caller_that_was_killed_does_not_hold_up_the_queue(self) -> None:
        self.hold("holder", seconds=2)
        self.wait_until(self.stamps, "the holder never started")
        gone = self.hold("gone")
        self.wait_until(lambda: list((self.state / "queue").glob("[0-9]*.json")), "no ticket was taken")
        gone.kill()
        gone.wait()
        last = self.hold("last", seconds=0.1)
        last.communicate(timeout=60)
        self.assertEqual(last.returncode, 0)
        self.assertNotIn("gone start", self.stamps())

    def test_a_locked_command_inside_a_locked_command_runs_at_once(self) -> None:
        inner = [sys.executable, str(FULL_RUN), "hold", "--repo", str(self.repo), "--timeout", "2", "--",
                 sys.executable, "-c", "print('inner ran')"]
        for action in ("run", "hold"):
            done = subprocess.run([sys.executable, str(FULL_RUN), action, "--repo", str(self.repo), "--state-dir",
                                   str(self.state), "--", *inner], capture_output=True, text=True, timeout=60)
            self.assertEqual(done.returncode, 0, done.stderr)
            self.assertIn("inner ran", done.stdout)

    def test_a_run_inside_a_run_keeps_a_result_of_its_own(self) -> None:
        inner = self.argv(exit_code=3)
        done = subprocess.run([sys.executable, str(FULL_RUN), "run", "--repo", str(self.repo), "--state-dir",
                               str(self.state), "--", *inner], capture_output=True, text=True, timeout=60)
        outer = json.loads(done.stdout)
        results = [json.loads(p.read_text(encoding="utf-8")) for p in self.state.glob("*/results/*.json")]
        self.assertEqual(len({r["run_id"] for r in results}), 2, "a caller waiting for the outer run must not get the inner's")
        self.assertEqual(outer["exit_code"], 3)

    def test_hold_that_never_gets_a_turn_does_not_run(self) -> None:
        self.hold("holder", seconds=3)
        self.wait_until(self.stamps, "the holder never started")
        late = self.hold("late", "--timeout", "0.3")
        late.communicate(timeout=60)
        self.assertEqual(late.returncode, full_run.EXIT_TIMEOUT)
        self.assertNotIn("late start", self.stamps())

    @unittest.skipIf(os.name == "nt", "Windows ends a process without a signal it could pass on")
    def test_a_signal_to_stop_reaches_the_command(self) -> None:
        held = self.hold("held", seconds=30)
        self.wait_until(self.stamps, "the hold never started")
        held.terminate()
        held.communicate(timeout=20)
        self.assertEqual(held.returncode, 128 + 15)
        self.assertFalse((self.state / "lock.json").exists())

    def test_a_lock_file_left_empty_is_taken_over(self) -> None:
        self.state.mkdir()
        lock = self.state / "lock.json"
        lock.write_text("", encoding="utf-8")
        old = time.time() - 2 * full_run.UNREADABLE_SECONDS
        os.utime(lock, (old, old))
        code, _, _ = self.call("--timeout", "5")
        self.assertEqual(code, 0)

    def test_a_lock_whose_process_id_now_belongs_to_another_process_is_taken_over(self) -> None:
        if full_run.process_created(os.getpid()) is None:
            self.skipTest("this platform does not say when a process was created")
        self.state.mkdir()
        (self.state / "lock.json").write_text(json.dumps(
            {"run_id": "before-the-restart", "repo": str(self.repo.resolve()), "pid": os.getpid(),
             "pid_created": "an earlier process", "started": "2026-01-01T00:00:00+00:00"}), encoding="utf-8")
        code, _, err = self.call("--timeout", "5")
        self.assertEqual(code, 0)
        self.assertIn("took over a stale lock", err)
        self.assertEqual(self.starts(), 1)


if __name__ == "__main__":
    unittest.main()
