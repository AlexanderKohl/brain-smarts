"""test_shards_read.py reads the runner's verdict for one commit (card C3, tests T14 and T15).

A fake `gh` first on PATH, built as test_ci_status.py builds one, answers from a plan file; every call
is logged, one file per call. Fictional repositories in temporary folders only (SMART-RULE-0008); no
call reaches GitHub and no test touches the real state folder."""
import json
import os
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SCRIPTS))
import test_shards_read  # noqa: E402

READ = SCRIPTS / "test_shards_read.py"
REPO = "example-owner/example"
URL = "https://github.com/example-owner/example/actions/runs/7"
IDENTITY = ["-c", "user.name=Example Writer", "-c", "user.email=writer@example.com"]

FAKE_GH = '''import json, os, sys, time
log = os.environ["FAKE_GH_LOG"]
calls = len(os.listdir(log))
with open(os.path.join(log, "%06d-%d.json" % (calls, os.getpid())), "w", encoding="utf-8") as out:
    json.dump(sys.argv[1:], out)
plan = json.load(open(os.environ["FAKE_GH_PLAN"], encoding="utf-8"))
if plan.get("signed_out"):
    sys.stderr.write("To get started with GitHub CLI, please run:  gh auth login\\n")
    sys.exit(4)
if sys.argv[1:3] == ["run", "list"]:
    done = sum(1 for name in os.listdir(log) if json.load(open(os.path.join(log, name), encoding="utf-8"))[:2] == ["run", "list"])
    lists = plan["lists"]
    print(json.dumps(lists[min(done - 1, len(lists) - 1)]))
elif sys.argv[1:3] == ["run", "download"]:
    folder = sys.argv[sys.argv.index("--dir") + 1]
    if plan.get("summary") is None:
        sys.stderr.write("no artifact matches any of the names or patterns provided\\n")
        sys.exit(1)
    with open(os.path.join(folder, "summary.json"), "w", encoding="utf-8") as out:
        json.dump(plan["summary"], out)
'''


def git(repo: Path, *args: str) -> str:
    return subprocess.run(["git", *IDENTITY, *args], cwd=repo, check=True, capture_output=True,
                          text=True, encoding="utf-8").stdout.strip()


def summary(verdict: str = "passed", files=None, total: int = 2601, **extra) -> dict:
    files = files if files is not None else [
        {"file": "shared/skills/a/tests/test_a.py", "result": "ok", "seconds": 3.0, "tests": 2000, "skipped": 0},
        {"file": "shared/skills/b/tests/test_b.py", "result": "rerun", "seconds": 5.0, "tests": 500, "skipped": 0},
        {"file": "shared/skills/c/tests/test_c.py", "result": "ok", "seconds": 1.0, "tests": 101, "skipped": 6}]
    data = {"commit": "", "where": "runner", "shards": 16, "verdict": verdict, "total_tests": total,
            "total_skipped": 6, "seconds_wall": 250, "seconds_sum": 1540, "files": files,
            "failed_tests": [], "failed_files": [], "rerun_passed": ["shared/skills/b/tests/test_b.py"],
            "not_run": {"excluded": {"shared/skills/d/tests/test_d.py": "binds ctypes.windll at import"},
                        "skipped": [{"file": "shared/skills/c/tests/test_c.py", "test": f"test_{i} (test_c.Case.test_{i})",
                                     "reason": "the tray is a Windows program"} for i in range(6)]},
            "crashed_shards": [], "cache_hit": True, "install_seconds": 4, "per_shard": [], "warnings": []}
    data.update(extra)
    return data


def run_entry(sha: str, status: str = "completed", conclusion: str = "success", run_id: int = 7,
              created: str = "2026-12-10T12:00:00Z") -> dict:
    return {"databaseId": run_id, "status": status, "conclusion": conclusion if status == "completed" else "",
            "headSha": sha, "url": URL, "createdAt": created, "updatedAt": "2026-12-10T12:04:12Z"}


class ReadTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        base = Path(self.tmp.name)
        self.root = base / "brain"
        self.root.mkdir()
        git(self.root, "init", "-q", "-b", "main")
        (self.root / "CONTRACT.md").write_text("fictional contract\n", encoding="utf-8")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "start")
        self.sha = git(self.root, "rev-parse", "HEAD")
        self.state = base / "state"
        self.bin = base / "bin"
        self.bin.mkdir()
        (self.bin / "fake_gh.py").write_text(FAKE_GH, encoding="utf-8")
        if os.name == "nt":
            (self.bin / "gh.cmd").write_text(f'@"{sys.executable}" "%~dp0fake_gh.py" %*\r\n', encoding="utf-8")
        else:
            gh = self.bin / "gh"
            gh.write_text(f'#!/bin/sh\nexec "{sys.executable}" "{self.bin / "fake_gh.py"}" "$@"\n', encoding="utf-8")
            gh.chmod(0o755)
        self.log = base / "gh-calls"
        self.log.mkdir()
        self.plan = base / "plan.json"
        self.env = {**os.environ, "PATH": str(self.bin) + os.pathsep + os.environ["PATH"],
                    "FAKE_GH_LOG": str(self.log), "FAKE_GH_PLAN": str(self.plan)}

    def tearDown(self):
        self.tmp.cleanup()

    def given(self, lists, summary_data=None, signed_out=False):
        self.plan.write_text(json.dumps({"lists": lists, "summary": summary_data, "signed_out": signed_out}),
                             encoding="utf-8")

    def read(self, *extra: str, commit: str | None = None, env: dict | None = None) -> subprocess.CompletedProcess:
        return subprocess.run([sys.executable, str(READ), "--commit", commit or self.sha[:7], "--repo", REPO,
                               "--state-dir", str(self.state), "--root", str(self.root), *extra],
                              capture_output=True, text=True, encoding="utf-8", env=env or self.env, timeout=120)

    def calls(self) -> list[list[str]]:
        return [json.loads(path.read_text(encoding="utf-8")) for path in sorted(self.log.iterdir())]

    def shards_folder(self) -> Path:
        folders = list(self.state.glob("*/shards"))
        self.assertEqual(len(folders), 1, folders)
        return folders[0]

    # T14 (E15, E16)

    def test_a_passed_run_is_read_kept_and_recorded(self):
        self.given([[run_entry("f" * 40, run_id=9, created="2026-12-10T13:00:00Z"), run_entry(self.sha)]],
                   summary())
        done = self.read()
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        lines = done.stdout.splitlines()
        self.assertTrue(lines[0].startswith("tests: passed"), lines)
        self.assertIn(f"commit {self.sha[:7]}  where runner  16 shards  wall 4 min 12 s  (sum 25 min 40 s)", lines[0])
        self.assertEqual(lines[1], "ran 2 601 tests, 6 skipped, 1 excluded; cache warm (install 4 s)")
        self.assertIn("passed when rerun alone (1): shared/skills/b/tests/test_b.py", lines)
        self.assertIn("did not run on the runner (6 tests, 2 files): shared/skills/c/tests/test_c.py: 6 skipped, "
                      "the tray is a Windows program; shared/skills/d/tests/test_d.py: excluded, binds ctypes.windll "
                      "at import", lines)
        self.assertEqual(lines[-1], f"run: {URL}")
        listed, download = self.calls()
        self.assertEqual(listed[:2], ["run", "list"])
        for flag, value in (("--workflow", "tests.yml"), ("--commit", self.sha), ("--repo", REPO), ("--limit", "5")):
            self.assertEqual(listed[listed.index(flag) + 1], value)
        self.assertEqual(download[:3], ["run", "download", "7"])  # the run of this commit, not the newer other one
        self.assertEqual(download[download.index("--name") + 1], "summary")
        folder = self.shards_folder()
        history = [json.loads(line) for line in (folder / "history.jsonl").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(h["file"].split("/")[-1], h["result"], h["where"], h["commit"]) for h in history],
                         [("test_a.py", "ok", "runner", self.sha), ("test_b.py", "rerun", "runner", self.sha),
                          ("test_c.py", "ok", "runner", self.sha)])
        self.assertEqual(json.loads((folder / f"runner-{self.sha}.json").read_text(encoding="utf-8")), summary())
        runner = [json.loads(line) for line in (folder / "last-runner.json").read_text(encoding="utf-8").splitlines()]
        self.assertEqual([(r["commit"], r["where"], r["total_tests"]) for r in runner], [(self.sha, "runner", 2601)])

    def test_a_running_run_is_polled_until_it_completes(self):
        self.given([[run_entry(self.sha, status="in_progress")], [run_entry(self.sha, status="in_progress")],
                    [run_entry(self.sha)]], summary())
        done = self.read("--wait", "60", "--poll", "0.1")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([call[:2] for call in self.calls()], [["run", "list"]] * 3 + [["run", "download"]])

    def test_a_run_still_going_after_the_wait_is_124(self):
        self.given([[run_entry(self.sha, status="in_progress")]], summary())
        done = self.read("--wait", "0.3", "--poll", "0.1")
        self.assertEqual(done.returncode, 124, done.stderr)
        self.assertIn(f"test_shards: read: the run for {self.sha} is still in_progress after 0.3 s: {URL}", done.stderr)
        self.assertNotIn(["run", "download"], [call[:2] for call in self.calls()])
        self.assertFalse(self.state.exists())

    def test_a_failed_verdict_is_1_and_names_the_failures(self):
        files = [{"file": "shared/skills/a/tests/test_a.py", "result": "fail", "seconds": 3.0, "tests": 2, "skipped": 0}]
        self.given([[run_entry(self.sha, conclusion="failure")]], summary(
            "failed", files, total=2, failed_tests=[{"file": "shared/skills/a/tests/test_a.py",
                                                     "test": "test_one (test_a.Case.test_one)"}],
            failed_files=["shared/skills/a/tests/test_a.py"], rerun_passed=[]))
        done = self.read("--commit", self.sha)
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("failed (1): shared/skills/a/tests/test_a.py::test_one (test_a.Case.test_one)",
                      done.stdout.splitlines())

    def test_a_shrinking_suite_and_a_flaky_file_are_warned(self):
        folder = self.state / test_shards_read.full_run.repo_key(self.root.resolve()) / "shards"
        folder.mkdir(parents=True)
        (folder / "last-runner.json").write_text(
            json.dumps({"commit": "a" * 40, "where": "runner", "total_tests": 2700, "time": "earlier"}) + "\n{half",
            encoding="utf-8")
        flaky = "".join(json.dumps({"file": "shared/skills/b/tests/test_b.py", "time": "t", "where": "local",
                                    "commit": "a" * 40, "result": "rerun"}) + "\n" for _ in range(2))
        (folder / "history.jsonl").write_text(flaky, encoding="utf-8")
        self.given([[run_entry(self.sha)]], summary())
        done = self.read("--json")
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertIn("test_shards: warning: the suite ran 2601 tests, 99 fewer than the last recorded run "
                      "(2700, earlier)", done.stderr)
        self.assertIn("test_shards: warning: shared/skills/b/tests/test_b.py passed only when rerun alone in 3 of its "
                      "last 3 runs; report it and fix it", done.stderr)
        self.assertIn("test_shards: last-runner.json line 2 is not JSON and was skipped", done.stderr)
        self.assertEqual(done.stderr.count("99 fewer than the last recorded run"), 1)  # printed once, not twice
        printed = json.loads(done.stdout)
        self.assertEqual((printed["exit"], printed["run"]["url"], printed["summary"]["total_tests"]), (0, URL, 2601))
        self.assertEqual(len((folder / "last-runner.json").read_text(encoding="utf-8").splitlines()), 3)

    def test_the_history_and_the_block_are_the_runners_own(self):
        import test_shards
        for name in ("read_lines", "append_lines", "append_history", "append_last_runner", "shards_folder",
                     "format_block"):
            self.assertIs(getattr(test_shards_read, name), getattr(test_shards, name), name)

    def test_gh_gets_the_environment_latest_run_gives_it(self):
        seen = {}

        def capture(*args, **kwargs):
            seen.update(kwargs["env"])
            raise OSError("stop here")

        with mock.patch.object(test_shards_read.ci_status.subprocess, "Popen", side_effect=capture):
            test_shards_read.ci_status.latest_run("gh", REPO, "main", 1.0)
        mine = test_shards_read.gh_environment()
        for key in ("GH_PROMPT_DISABLED", "GH_NO_UPDATE_NOTIFIER", "NO_COLOR"):
            self.assertEqual(mine[key], seen[key])
        self.assertEqual(set(mine) - set(os.environ), set(seen) - set(os.environ))

    # T15 (E17)

    def test_no_run_for_the_commit_is_2(self):
        self.given([[]], summary())
        done = self.read()
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn(f"test_shards: read: no tests run found for commit {self.sha} in {REPO}", done.stderr)

    def test_a_run_for_another_commit_is_never_taken(self):
        self.given([[run_entry(self.sha[:39] + ("0" if self.sha[-1] != "0" else "1"))]], summary())
        self.assertEqual(self.read().returncode, 2)

    def test_gh_signed_out_is_3(self):
        self.given([[run_entry(self.sha)]], summary(), signed_out=True)
        done = self.read()
        self.assertEqual(done.returncode, 3, done.stderr)
        self.assertIn("test_shards: read: gh is not installed or not signed in; install it and run gh auth login",
                      done.stderr)

    def test_gh_missing_is_3(self):
        empty = Path(self.tmp.name) / "empty"
        empty.mkdir()
        python_only = str(Path(sys.executable).parent) + os.pathsep + str(empty)
        done = self.read(env={**self.env, "PATH": python_only}) if not self._gh_beside_python() else None
        if done is None:
            self.skipTest("a real gh sits beside this Python, so PATH cannot hide it")
        self.assertEqual(done.returncode, 3, done.stderr)
        self.assertIn("gh is not installed or not signed in", done.stderr)
        self.assertEqual(self.calls(), [])

    def _gh_beside_python(self) -> bool:
        import shutil
        return shutil.which("gh", path=str(Path(sys.executable).parent)) is not None

    def test_a_failed_run_without_a_summary_is_1_with_the_conclusion(self):
        self.given([[run_entry(self.sha, conclusion="failure")]], None)
        done = self.read()
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertIn("test_shards: read: the summary artifact of run 7 is missing or unreadable; the run's "
                      "conclusion is failure", done.stderr)
        self.assertFalse(self.state.exists())

    def test_a_cancelled_run_without_a_summary_is_2(self):
        self.given([[run_entry(self.sha, conclusion="cancelled")]], None)
        done = self.read()
        self.assertEqual(done.returncode, 2, done.stderr)
        self.assertIn("the run's conclusion is cancelled", done.stderr)


if __name__ == "__main__":
    unittest.main()
