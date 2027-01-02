"""Background jobs (background.py) and `session.py finish --background`, with real processes.

Every job here is a real process of its own, started the way a session starts one, in throwaway
folders and throwaway repositories with local bare remotes (SMART-RULE-0022, *Run it for real*).
What the tests prove: the command returns before the work is done; the work then finishes on its
own and reaches `origin`; a failure is reported once with the end of its output; a job that is
running, or whose process is gone, is told apart from one that ended; a commit beside a running
finish is refused. What they do not prove: that a host passes the report to the model, and that a
job outlives the host's own shell on every host (run for real on Windows, 24 November 2026).
"""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import background  # noqa: E402
import hooks  # noqa: E402
import test_session  # noqa: E402  (the module, not its test class: a class named here would run twice)
from test_session import cli, commit_all, write  # noqa: E402

WAIT_SECONDS = 180


def wait_for_end(root: Path, kind: str, name: str) -> dict:
    """The job's record once it no longer runs; fails the test when it runs past the limit."""
    path = background.record_path(root, kind, name)
    deadline = time.monotonic() + WAIT_SECONDS
    while time.monotonic() < deadline:
        record = background.read(path)
        if record is not None and background.state(record) != "running":
            return record
        time.sleep(0.2)
    raise AssertionError(f"{kind} of {name} still running after {WAIT_SECONDS} s")


def end_with_children(pid: int) -> None:
    """End a job's process and the command it runs, as a crash or a restart of the computer would."""
    if os.name == "nt":
        subprocess.run(["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True)
    else:
        os.killpg(pid, signal.SIGKILL)


class JobTests(unittest.TestCase):
    def setUp(self):
        self.folder = tempfile.TemporaryDirectory(prefix="background-")
        self.root = Path(self.folder.name)

    def tearDown(self):
        self.folder.cleanup()

    def job(self, name: str, code: str) -> Path:
        return background.start(self.root, "job", name, [sys.executable, "-c", code], self.root)

    def test_a_job_that_ends_well_says_nothing_and_leaves_no_record(self):
        path = self.job("fine", "print('all merged')")
        record = wait_for_end(self.root, "job", "fine")
        self.assertEqual((record["state"], record["exit"]), ("done", 0))
        self.assertIn("all merged", Path(record["log"]).read_text(encoding="utf-8"))
        self.assertEqual(background.report(self.root), "")
        self.assertFalse(path.exists())

    def test_a_failed_job_is_reported_once_with_the_end_of_its_output(self):
        path = self.job("broken", "import sys; print('push refused: origin moved on'); sys.exit(3)")
        wait_for_end(self.root, "job", "broken")
        told = background.report(self.root)
        self.assertIn("JOB OF `BROKEN` FAILED", told)
        self.assertIn("exit code 3", told)
        self.assertIn("push refused: origin moved on", told)
        self.assertIn("Tell the owner", told)
        self.assertIn("run it again in the foreground: ", told)
        self.assertNotIn("--background", told)                       # the job's own command is the one to repeat
        self.assertEqual(background.report(self.root), "")          # once, not at every prompt
        self.assertTrue(path.exists())                               # kept for `list`
        self.assertIn("failed", background.listing(self.root))

    def test_a_running_job_is_named_and_cannot_be_started_twice(self):
        self.job("slow", "import time; time.sleep(60)")
        deadline = time.monotonic() + 30
        while background.read(background.record_path(self.root, "job", "slow")).get("pid") is None:
            self.assertLess(time.monotonic(), deadline, "the job never wrote its process id")
            time.sleep(0.1)
        self.assertTrue(background.running(self.root, "job", "slow"))
        self.assertIn("still running", background.report(self.root))
        with self.assertRaises(RuntimeError):
            self.job("slow", "print('second')")
        # Its process disappears without writing a result: that is a failure, told as one.
        end_with_children(background.read(background.record_path(self.root, "job", "slow"))["pid"])
        wait_for_end(self.root, "job", "slow")
        self.assertIn("stopped without a result", background.report(self.root))

    def test_the_job_and_its_children_carry_the_job_variable(self):
        self.job("env", f"import os; print(os.environ.get('{background.JOB_ENV}'))")
        record = wait_for_end(self.root, "job", "env")
        self.assertIn("job-env.json", Path(record["log"]).read_text(encoding="utf-8"))

    def test_a_record_without_a_live_process_is_not_believed(self):
        path = background.record_path(self.root, "job", "ghost")
        background.write(path, {"kind": "job", "name": "ghost", "state": "running", "started": background.now(),
                                "pid": 2 ** 22 + 12345, "command": ["x"], "log": str(path.with_suffix(".log"))})
        self.assertFalse(background.running(self.root, "job", "ghost"))
        self.assertIn("stopped without a result", background.report(self.root))

    def running_record(self, name: str, thread: str | None) -> Path:
        path = background.record_path(self.root, "finish", name)
        background.write(path, {"kind": "finish", "name": name, "state": "running", "started": background.now(),
                                "pid": os.getpid(), "command": ["x"], "log": str(path.with_suffix(".log")),
                                "thread": thread})
        return path

    def test_a_running_job_is_named_only_to_the_thread_that_started_it(self):
        self.running_record("mine", "thread-a")
        self.assertIn("finish of `mine` is still running", background.report(self.root, "thread-a"))
        self.assertEqual(background.report(self.root, "thread-b"), "")              # another thread: nothing
        self.assertIn("still running", background.report(self.root))                # a host that names no thread
        self.running_record("old", None)                                            # a record that names no thread
        self.assertIn("finish of `old` is still running", background.report(self.root, "thread-b"))

    def test_a_failed_job_is_told_to_whichever_thread_prompts_next(self):
        path = self.running_record("gone", "thread-a")
        record = background.read(path)
        record.update(state="failed", exit=1, finished=background.now())
        background.write(path, record)
        self.assertIn("FINISH OF `GONE` FAILED", background.report(self.root, "thread-b"))
        self.assertEqual(background.report(self.root, "thread-a"), "")              # once in all

    def test_a_job_records_the_thread_that_started_it(self):
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "thread-a"}):
            path = self.job("named", "print('x')")
        self.assertEqual(background.read(path)["thread"], "thread-a")
        wait_for_end(self.root, "job", "named")

    def test_the_report_notes_the_thread_it_is_called_for(self):
        """The note is what tells `session.py finish` that a failed job would be reported to someone."""
        self.assertFalse(background.prompted(self.root, "thread-a"))
        self.assertEqual(background.report(self.root, "thread-a"), "")
        self.assertTrue(background.prompted(self.root, "thread-a"))
        self.assertFalse(background.prompted(self.root, "thread-b"))
        self.assertFalse(background.prompted(self.root, None))
        self.assertFalse(background.prompted(self.root, "../outside", note=True))      # never a path
        self.assertEqual(background.report(self.root), "")                             # a host that names no thread
        old = self.root / background.PROMPTED / "thread-old"
        old.touch()
        os.utime(old, (0, 0))
        background.report(self.root, "thread-c")                                       # a new note clears old ones
        self.assertFalse(old.exists())
        self.assertTrue(background.prompted(self.root, "thread-a"))

    def sync_record(self, code: int, thread: str | None, said: str) -> Path:
        path = background.record_path(self.root, "sync", "shared-checkout")
        log = path.with_suffix(".log")
        background.write(path, {"kind": "sync", "name": "shared-checkout", "state": "failed" if code == 1 else "ended", "exit": code,
                                "started": background.now(), "finished": background.now(), "pid": None,
                                "command": ["python", "shared_sync.py"], "log": str(log), "thread": thread})
        log.write_text(said + "\n", encoding="utf-8")
        return path

    def test_a_sync_that_needs_attention_is_told_in_its_own_words_to_whichever_thread_prompts(self):
        self.sync_record(3, "thread-a", "mechanics: diverged – 1 local and 1 remote commits; not merged")
        told = background.report(self.root, "thread-b")
        self.assertIn("needs attention (SMART-RULE-0034)", told)
        self.assertIn("Diverged: run sync.py, which merges it.", told)
        self.assertIn("change nothing and tell the owner", told)
        self.assertIn("work on only after the owner agrees", told)
        self.assertIn("    mechanics: diverged", told)
        for wrong in ("FAILED", "fix the cause", "shared_sync.py", "committed locally"):
            self.assertNotIn(wrong, told)
        self.assertEqual(background.report(self.root, "thread-a"), "")              # once in all
        self.assertIn("sync shared-checkout: needs attention", background.listing(self.root))

    def test_a_fast_forward_is_told_once_to_the_thread_that_started_the_sync(self):
        self.sync_record(4, "thread-a", "mechanics: updated – fast-forwarded 2 commit(s)")
        self.assertEqual(background.report(self.root, "thread-b"), "")              # not another thread's news
        told = background.report(self.root, "thread-a")
        self.assertIn("re-read any brain file you read before this prompt", told)
        self.assertIn("    mechanics: updated – fast-forwarded 2 commit(s)", told)
        self.assertNotIn("FAILED", told)
        self.assertEqual(background.report(self.root, "thread-a"), "")              # once
        self.sync_record(1, "thread-a", "Traceback: the job itself broke")
        self.assertIn("BACKGROUND SYNC OF `SHARED-CHECKOUT` FAILED", background.report(self.root, "thread-b"))

    def test_a_name_that_could_leave_the_folder_is_refused(self):
        with self.assertRaises(ValueError):
            background.record_path(self.root, "job", "../outside")


class BackgroundFinishTests(unittest.TestCase):
    """`finish --background` on a throwaway brain with local bare remotes (test_session's own)."""

    setUp = test_session.SessionTests.setUp
    tearDown = test_session.SessionTests.tearDown
    start = test_session.SessionTests.start
    on_origin = test_session.SessionTests.on_origin

    def background_finish(self, name: str) -> tuple[int, str]:
        return cli("--root", str(self.shared), "finish", name, "--sessions", str(self.sessions),
                   "--background", "--keep", "--answered")

    def test_the_command_returns_at_once_and_the_work_reaches_origin_on_its_own(self):
        copy = self.start("later")
        write(copy / "memory" / "later.md", "committed before the reply\n")
        commit_all(copy / "memory", "work of the turn")
        code, out = self.background_finish("later")
        self.assertEqual(code, 0, out)
        self.assertIn("started in the background", out)
        record = wait_for_end(self.shared, "finish", "later")
        self.assertEqual(record["state"], "done", Path(record["log"]).read_text(encoding="utf-8"))
        self.assertEqual(self.on_origin("memory", "later.md").strip(), "committed before the reply")
        self.assertEqual((self.shared / "memory" / "later.md").read_text(encoding="utf-8"),
                         "committed before the reply\n")                 # the shared checkout follows
        self.assertEqual(background.report(self.shared), "")

    def finish_with(self, name: str, *flags: str) -> tuple[int, str]:
        return cli("--root", str(self.shared), "finish", name, "--sessions", str(self.sessions), "--keep",
                   "--no-preflight", "--answered", *flags)

    def test_in_a_thread_the_prompt_hook_runs_for_a_finish_without_a_flag_is_a_background_job(self):
        copy = self.start("plain")
        write(copy / "memory" / "plain.md", "committed before the reply\n")
        commit_all(copy / "memory", "work of the turn")
        background.report(self.shared, "thread-a")                       # what the per-prompt hook does
        with mock.patch.dict(os.environ, {"CLAUDE_CODE_SESSION_ID": "thread-a"}):
            code, out = self.finish_with("plain")
        self.assertEqual(code, 0, out)
        self.assertIn("started in the background", out)
        self.assertIn("released or ready to pull, this is not enough", out)
        started = background.read(background.record_path(self.shared, "finish", "plain"))
        self.assertIn("--foreground", started["command"])                # or the job would start a job again
        self.assertIn("--answered", started["command"])                  # the questions were asked before the job
        self.assertIn("--no-preflight", started["command"])              # what was asked is what the job runs
        self.assertEqual(started["thread"], "thread-a")
        record = wait_for_end(self.shared, "finish", "plain")
        self.assertEqual(record["state"], "done", Path(record["log"]).read_text(encoding="utf-8"))
        self.assertEqual(self.on_origin("memory", "plain.md").strip(), "committed before the reply")

    def test_where_no_prompt_hook_runs_for_the_thread_a_finish_without_a_flag_waits_and_says_why(self):
        """A terminal (no thread), and a host thread the per-prompt hook never ran for: one opened outside
        the brain folder where no user-level settings hold the hook, or on a host the brain does not wire."""
        for name, thread in (("terminal", None), ("elsewhere", "thread-x")):
            with self.subTest(name=name):
                copy = self.start(name)
                write(copy / "memory" / f"{name}.md", "typed by hand\n")
                commit_all(copy / "memory", "by hand")
                with mock.patch.dict(os.environ):
                    os.environ.pop("CLAUDE_CODE_SESSION_ID", None)
                    if thread:
                        os.environ["CLAUDE_CODE_SESSION_ID"] = thread
                    code, out = self.finish_with(name)
                self.assertEqual(code, 0, out)
                self.assertIn("finishing in the foreground: the per-prompt hook has not run for a thread here", out)
                self.assertIn("memory: pushed to main", out)             # done when the command returns
                self.assertFalse(background.record_path(self.shared, "finish", name).exists())

    def test_foreground_waits_in_a_host_thread_and_a_job_never_starts_a_job(self):
        background.report(self.shared, "thread-a")                       # the per-prompt hook runs for this thread
        for name, env, flags in (("asked", {"CLAUDE_CODE_SESSION_ID": "thread-a"}, ("--foreground",)),
                                 ("inside", {"CLAUDE_CODE_SESSION_ID": "thread-a", background.JOB_ENV: "a-record"}, ())):
            with self.subTest(name=name):
                copy = self.start(name)
                write(copy / "memory" / f"{name}.md", "x\n")
                commit_all(copy / "memory", name)
                with mock.patch.dict(os.environ, env):
                    code, out = self.finish_with(name, *flags)
                self.assertEqual(code, 0, out)
                self.assertNotIn("started in the background", out)
                self.assertIn("memory: pushed to main", out)
        self.assertEqual(self.finish_with("asked", "--foreground", "--background")[0], 1)

    def test_uncommitted_work_is_refused_at_once_and_nothing_starts(self):
        copy = self.start("dirty")
        write(copy / "memory" / "half.md", "not committed\n")
        code, out = self.background_finish("dirty")
        self.assertEqual(code, 1, out)
        self.assertIn("uncommitted changes", out)
        self.assertFalse(background.record_path(self.shared, "finish", "dirty").exists())

    def test_a_commit_beside_a_running_finish_is_refused_and_the_finish_s_own_commit_passes(self):
        copy = self.start("busy")
        path = background.record_path(self.shared, "finish", "busy")
        background.write(path, {"kind": "finish", "name": "busy", "state": "running", "started": background.now(),
                                "pid": os.getpid(), "command": ["x"], "log": str(path.with_suffix(".log"))})
        for repo in (copy, copy / "memory", copy / "library"):
            self.assertIn("still running in the background", hooks.finish_running(repo) or "", repo)
        with mock.patch.dict(os.environ, {background.JOB_ENV: str(path)}):
            self.assertIsNone(hooks.finish_running(copy / "memory"))
        self.assertIsNone(hooks.finish_running(self.shared / "memory"))  # not a session copy
        path.unlink()
        self.assertIsNone(hooks.finish_running(copy / "memory"))         # no finish running


if __name__ == "__main__":
    unittest.main()
