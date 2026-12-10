"""test_shards.py: T1-T10, T18, T19 (the contained half), T22-T25 of CARD-20261210-210340.

Every fixture is a throwaway brain in a temporary folder with invented test files; the script runs as
a child process with --root FIXTURE. T1 also lists the real tree's shards (read only, runs nothing).
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1]
SCRIPT = SCRIPTS / "test_shards.py"
BRAIN = SCRIPTS.parents[3]
CREDENTIAL_TESTS = BRAIN / "shared" / "skills" / "manage-credentials" / "tests"
sys.path.insert(0, str(SCRIPTS))

import full_run  # noqa: E402
import test_shards  # noqa: E402

PASS = "import unittest\n\nclass Case(unittest.TestCase):\n" + "".join(
    f"    def test_{i}(self):\n        self.assertTrue(True)\n\n" for i in range(3))
SKIPPING = textwrap.dedent("""
    import unittest

    class Case(unittest.TestCase):
        def test_runs(self):
            self.assertTrue(True)

        @unittest.skipUnless(False, "a reason")
        def test_skipped(self):
            pass
""")
FAIL = "import unittest\n\nclass Case(unittest.TestCase):\n    def test_broken(self):\n        self.fail('always')\n"
# Counts its runs in a file beside it; fails on the first run only.
FLAKY = textwrap.dedent("""
    import unittest
    from pathlib import Path

    class Case(unittest.TestCase):
        def test_second_time_lucky(self):
            counter = Path(__file__).with_name("flaky.count")
            runs = len(counter.read_text().splitlines()) if counter.exists() else 0
            counter.write_text("x\\n" * (runs + 1))
            if runs == 0:
                self.fail("first run")
""")
COUNTED_FAIL = textwrap.dedent("""
    import unittest
    from pathlib import Path

    class Case(unittest.TestCase):
        def test_broken(self):
            with Path(__file__).with_name("bad.count").open("a") as handle:
                handle.write("x\\n")
            self.fail("always")
""")
# A contained file: imports the stand-in hermetic first, records how it was started.
CONTAINED = textwrap.dedent("""
    import hermetic  # noqa: F401
    import json, os, sys, unittest
    from pathlib import Path

    record = Path(os.environ["FIXTURE_RECORD"]) / (Path(__file__).stem + ".json")
    record.write_text(json.dumps({"argv": sys.argv[1:], "cwd": os.getcwd(),
                                  "container": os.environ.get("BRAIN_TEST_CONTAINER")}))

    class Case(unittest.TestCase):
        def test_inside(self):
            self.assertTrue(True)
    {extra}
""")
CONTAINED_EXTRA = textwrap.dedent("""
    class More(unittest.TestCase):
        def test_fails_inside(self):
            self.fail("contained failure")

        @unittest.skipUnless(False, "a contained reason")
        def test_skipped_inside(self):
            pass
""")
CONFIG = {"runner_shards": 2, "runner_jobs": 2, "runner_python": "3.13",
          "contained": ["shared/skills/manage-credentials/tests"], "serial": [], "runner_excluded": {},
          "shard_cost_mb": 558, "rerun_limit": 5, "file_timeout_seconds": 120, "shard_margin_seconds": 300,
          "weights": {}}


def git(root: Path, *args: str) -> str:
    return subprocess.run(["git", "-c", "user.name=t", "-c", "user.email=t@example.com",
                           "-c", "core.hooksPath=" + str(root / ".no-hooks"), *args], cwd=root,
                          capture_output=True, text=True, check=True).stdout.strip()


class Fixture:
    def __init__(self, test: unittest.TestCase, files: dict[str, str], config: dict | None = None,
                 contained: bool = False) -> None:
        tmp = tempfile.TemporaryDirectory()
        test.addCleanup(tmp.cleanup)
        self.tmp = Path(tmp.name)
        self.root = self.tmp / "brain"
        self.out = self.tmp / "out"
        self.state = self.tmp / "state"
        self.record = self.tmp / "record"
        self.record.mkdir()
        (self.root / "shared" / "skills").mkdir(parents=True)
        (self.root / "CONTRACT.md").write_text("fixture\n", "utf-8")
        if contained:
            tests = self.root / "shared" / "skills" / "manage-credentials" / "tests"
            tests.mkdir(parents=True)
            shutil.copy2(CREDENTIAL_TESTS / "run_all.py", tests / "run_all.py")
            shutil.copytree(CREDENTIAL_TESTS / "hermetic_site", tests / "hermetic_site",
                            ignore=shutil.ignore_patterns("__pycache__"))
            (tests / "hermetic.py").write_text("# stand-in\n", "utf-8")
        for name, body in files.items():
            path = self.root / name
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(body, "utf-8")
        self.write_config(config or CONFIG)
        git(self.root, "init", "-q")
        git(self.root, "add", "-A")
        git(self.root, "commit", "-q", "-m", "fixture")
        self.head = git(self.root, "rev-parse", "HEAD")

    def write_config(self, config: dict) -> None:
        path = self.root / "shared" / "skills" / "delegate-work" / "config" / "test-shards.json"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(json.dumps(config, indent=2) + "\n", "utf-8")

    def run(self, *args: str, root: bool = True) -> subprocess.CompletedProcess:
        env = dict(os.environ, FIXTURE_RECORD=str(self.record), TMP=str(self.tmp), TEMP=str(self.tmp),
                   TMPDIR=str(self.tmp), PYTHONIOENCODING="utf-8")
        extra = ["--root", str(self.root)] if root else []
        return subprocess.run([sys.executable, str(SCRIPT), *args, *extra], capture_output=True, text=True,
                              encoding="utf-8", env=env, timeout=600)

    def result(self, name: str) -> dict:
        return json.loads((self.out / name).read_text("utf-8"))


def plain(folder: str, name: str) -> str:
    return f"shared/skills/{folder}/tests/{name}"


class PlanTests(unittest.TestCase):
    def test_t1_lpt_sharding_with_the_serial_shard_last_and_median_weights(self) -> None:
        names = [plain(f"s{i % 4}", f"test_f{i:02d}.py") for i in range(20)]
        serial = [names[3], names[11]]
        weights = {n: float(5 + (i * 7) % 23) for i, n in enumerate(names[:17])}  # three without a weight
        config = dict(CONFIG, contained=[], serial=serial, weights=weights)
        fx = Fixture(self, {n: PASS for n in names}, config)
        first = fx.run("list", "--shards", "5", "--json")
        self.assertEqual(first.returncode, 0, first.stderr)
        plan = json.loads(first.stdout)["plan"]
        self.assertEqual(plan[-1]["files"], sorted(serial))
        spread = [f for p in plan[:-1] for f in p["files"]]
        self.assertEqual(sorted(spread), sorted(set(names) - set(serial)))
        loads = [p["weight"] for p in plan[:-1]]
        median = sorted(weights.values())[len(weights) // 2]
        heaviest = max(max(weights.values()), median)
        self.assertLessEqual(max(loads) - min(loads), heaviest)
        self.assertEqual(fx.run("list", "--shards", "5", "--json").stdout, first.stdout)
        one = json.loads(fx.run("list", "--shards", "1", "--json").stdout)["plan"]
        self.assertEqual(len(one), 1)
        self.assertEqual(one[0]["files"][-2:], sorted(serial))
        self.assertEqual(len(one[0]["files"]), 20)

    def test_t1_the_real_tree_on_the_runner(self) -> None:
        done = subprocess.run([sys.executable, str(SCRIPT), "list", "--shards", "16", "--where", "runner",
                               "--json"], capture_output=True, text=True, encoding="utf-8")
        self.assertEqual(done.returncode, 0, done.stderr)
        listed = json.loads(done.stdout)
        config = json.loads((SCRIPTS.parent / "config" / "test-shards.json").read_text("utf-8"))
        self.assertEqual(len(listed["plan"]), 16)
        self.assertEqual(listed["plan"][-1]["files"], sorted(config["serial"]))
        everything = [f for p in listed["plan"] for f in p["files"]]
        self.assertEqual(len(everything), len(set(everything)))
        self.assertIn("shared/skills/manage-credentials/tests/test_secret_store_round9.py", config["runner_excluded"])
        for excluded in config["runner_excluded"]:
            self.assertTrue((BRAIN / excluded).is_file(), excluded)
            self.assertIn(excluded, listed["excluded"])
            self.assertNotIn(excluded, everything)

    def test_t25_only_with_list_and_run_and_a_stranger_refused(self) -> None:
        nine = [plain("nine", f"test_n{i}.py") for i in range(9)]
        fx = Fixture(self, {**{n: PASS for n in nine}, plain("other", "test_other.py"): PASS},
                     dict(CONFIG, contained=[]))
        listed = fx.run("list", "--shards", "4", "--only", *nine, "--json")
        plan = json.loads(listed.stdout)["plan"]
        self.assertEqual(sorted(f for p in plan for f in p["files"]), sorted(nine))
        self.assertEqual(plan[3]["files"], [])
        self.assertIn("shard 4/4: 0 files, 0 s by weight (empty)", fx.run("list", "--shards", "4", "--only", *nine).stdout)
        done = fx.run("run", "--shard", "2", "--shards", "4", "--only", *nine, "--out", str(fx.out))
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([e["file"] for e in fx.result("shard-2-of-4.json")["files"]], plan[1]["files"])
        stranger = fx.run("list", "--only", plain("nine", "test_none.py"))
        self.assertEqual(stranger.returncode, 2)
        self.assertIn("test_shards: not a test file of the suite", stranger.stderr)


class RunTests(unittest.TestCase):
    def test_t2_plain_and_contained_files_in_one_shard(self) -> None:
        files = {plain("a", "test_one.py"): PASS, plain("a", "test_two.py"): SKIPPING,
                 plain("b", "test_three.py"): PASS,
                 "shared/skills/manage-credentials/tests/test_c1.py": CONTAINED.replace("{extra}", ""),
                 "shared/skills/manage-credentials/tests/test_c2.py": CONTAINED.replace("{extra}", "")}
        fx = Fixture(self, files, contained=True)
        done = fx.run("run", "--shard", "1", "--shards", "2", "--where", "local", "--jobs", "2", "--out", str(fx.out))
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        result = fx.result("shard-1-of-2.json")
        entries = {e["file"]: e for e in result["files"]}
        self.assertEqual(sorted(entries), sorted(files))
        self.assertTrue(all(e["passed"] and e["seconds"] >= 0 for e in entries.values()))
        self.assertEqual(entries[plain("a", "test_two.py")]["skips"][0]["reason"], "a reason")
        self.assertEqual(entries[plain("a", "test_two.py")]["skipped"], 1)
        self.assertEqual(result["total_tests"], sum(e["tests"] for e in entries.values()))
        self.assertEqual(result["total_tests"], 3 + 2 + 3 + 1 + 1)
        self.assertEqual((result["commit"], result["crashed"], result["jobs"]), (fx.head, False, 2))
        containers = {json.loads((fx.record / f"test_c{i}.json").read_text())["container"] for i in (1, 2)}
        self.assertEqual(len(containers), 1)
        self.assertFalse(Path(containers.pop()).exists())

    def test_t3_a_failed_file_is_rerun_once_alone_and_run_writes_no_history(self) -> None:
        bad, flaky = plain("a", "test_bad.py"), plain("a", "test_flaky.py")
        fx = Fixture(self, {bad: COUNTED_FAIL, flaky: FLAKY}, dict(CONFIG, contained=[]))
        fx.state.mkdir()
        done = fx.run("run", "--files", bad, flaky, "--where", "local", "--out", str(fx.out),
                      "--state-dir", str(fx.state))
        self.assertEqual(done.returncode, 1, done.stderr)
        result = fx.result("files.json")
        entries = {e["file"]: e for e in result["files"]}
        self.assertEqual(result["failed"], [bad])
        self.assertEqual(entries[bad]["rerun"], "failed")
        self.assertEqual(entries[bad]["failed_tests"], ["test_broken (test_bad.Case.test_broken)"])
        self.assertEqual(entries[flaky]["rerun"], "passed")
        self.assertIn("first run", entries[flaky]["first_output"])
        self.assertEqual(result["rerun_passed"], [flaky])
        for counter in ("bad.count", "flaky.count"):
            self.assertEqual(len((fx.root / "shared/skills/a/tests" / counter).read_text().splitlines()), 2)
        self.assertEqual(list(fx.state.rglob("history.jsonl")), [])

    def test_t4_more_failures_than_the_limit_are_not_rerun(self) -> None:
        names = [plain("a", f"test_bad{i}.py") for i in range(6)]
        fx = Fixture(self, {n: FAIL for n in names}, dict(CONFIG, contained=[]))
        done = fx.run("run", "--shard", "1", "--shards", "2", "--rerun-limit", "5", "--jobs", "3", "--out", str(fx.out))
        self.assertEqual(done.returncode, 1)
        self.assertIn("test_shards: 6 files failed, more than the rerun limit 5; none rerun", done.stderr)
        self.assertTrue(all(e["rerun"] is None for e in fx.result("shard-1-of-2.json")["files"]))

    def test_t5_argument_and_discovery_refusals(self) -> None:
        fx = Fixture(self, {plain("a", "test_one.py"): PASS}, dict(CONFIG, contained=[]))
        for args, text in ((["--shard", "3", "--shards", "2"], "--shard 3 is not within 1..2"),
                           (["--shard", "1", "--shards", "0"], "--shards 0 is below 1"),
                           (["--shard", "1", "--shards", "2", "--files", plain("a", "test_one.py")], "--files"),
                           (["--rerun-pass"], "--rerun-pass needs --files")):
            done = fx.run("run", *args, "--out", str(fx.out))
            self.assertEqual(done.returncode, 2, args)
            self.assertIn(text, done.stderr)
        self.assertFalse(fx.out.exists())
        empty = Fixture(self, {"shared/skills/a/notes.txt": "no tests"}, dict(CONFIG, contained=[]))
        done = empty.run("list")
        self.assertEqual(done.returncode, 2)
        self.assertIn("test_shards: no test files found under", done.stderr)

    def test_t6_an_unreadable_config_is_refused_by_every_command(self) -> None:
        fx = Fixture(self, {plain("a", "test_one.py"): PASS})
        config = fx.root / "shared/skills/delegate-work/config/test-shards.json"
        config.write_text("{not json", "utf-8")
        for args in (["list"], ["run", "--shard", "1", "--shards", "1"], ["summarise", str(fx.out), "--shards", "1"],
                     ["weigh", str(fx.tmp / "summary.json")]):
            done = fx.run(*args)
            self.assertEqual(done.returncode, 2, args)
            self.assertIn(f"the config {config} cannot be read: ", done.stderr)

    def test_t19_a_contained_file_gives_failed_tests_and_skips(self) -> None:
        name = "shared/skills/manage-credentials/tests/test_mixed.py"
        fx = Fixture(self, {name: CONTAINED.replace("{extra}", CONTAINED_EXTRA)}, contained=True)
        done = fx.run("run", "--files", name, "--where", "local", "--no-rerun", "--out", str(fx.out))
        self.assertEqual(done.returncode, 1, done.stderr)
        entry = fx.result("files.json")["files"][0]
        self.assertEqual(entry["failed_tests"], ["test_fails_inside (test_mixed.More.test_fails_inside)"])
        self.assertEqual(entry["skips"], [{"test": "test_skipped_inside (test_mixed.More.test_skipped_inside)",
                                           "reason": "a contained reason"}])
        self.assertEqual((entry["tests"], entry["skipped"], entry["rerun"]), (3, 1, None))
        record = json.loads((fx.record / "test_mixed.json").read_text())
        self.assertEqual(record["argv"], ["-v", "test_mixed"])
        self.assertTrue(Path(record["cwd"]).is_relative_to(Path(record["container"])))

    def test_the_serial_shard_records_jobs_1_whatever_jobs_was_given(self) -> None:
        names = [plain("a", "test_one.py"), plain("a", "test_two.py"), plain("b", "test_three.py")]
        fx = Fixture(self, {n: PASS for n in names}, dict(CONFIG, contained=[], serial=names[:2]))
        done = fx.run("run", "--shard", "2", "--shards", "2", "--jobs", "2", "--out", str(fx.out))
        self.assertEqual(done.returncode, 0, done.stderr)
        result = fx.result("shard-2-of-2.json")
        self.assertEqual(([e["file"] for e in result["files"]], result["jobs"]), (sorted(names[:2]), 1))
        self.assertIn(", 1 at once)", done.stdout)
        done = fx.run("run", "--shard", "1", "--shards", "2", "--jobs", "2", "--out", str(fx.out))
        self.assertEqual((done.returncode, fx.result("shard-1-of-2.json")["jobs"]), (0, 2), done.stderr)

    def test_t22_the_rerun_pass_runs_each_file_once(self) -> None:
        bad = plain("a", "test_bad.py")
        fx = Fixture(self, {bad: COUNTED_FAIL}, dict(CONFIG, contained=[]))
        done = fx.run("run", "--files", bad, "--rerun-pass", "--out", str(fx.out))
        self.assertEqual(done.returncode, 1)
        self.assertEqual(len((fx.root / "shared/skills/a/tests/bad.count").read_text().splitlines()), 1)
        self.assertEqual(fx.result("rerun-pass.json")["failed"], [bad])


def shard(k: int, n: int, files: list[dict], where: str = "runner", **extra) -> dict:
    base = {"shard": k, "shards": n, "where": where, "commit": "c0ffee1234", "tree_dirty": False,
            "started": f"2026-12-10T21:50:0{k}.000+10:00", "finished": f"2026-12-10T21:5{k}:00.000+10:00",
            "seconds": 100.0 * (k or 1), "crashed": False, "cache_hit": True, "install_seconds": 4, "jobs": 1,
            "files": files, "excluded": {}, "failed": [e["file"] for e in files if not e["passed"]],
            "rerun_passed": [e["file"] for e in files if e["rerun"] == "passed"], "warnings": [],
            "total_tests": sum(e["tests"] for e in files), "total_skipped": sum(e["skipped"] for e in files)}
    base.update(extra)
    return base


def entry(name: str, passed: bool = True, rerun=None, tests: int = 2, skips=(), failed=()) -> dict:
    return {"file": f"shared/skills/x/tests/{name}", "tests": tests, "skipped": len(skips), "seconds": 1.5,
            "passed": passed, "why": "" if passed else "exit 1", "rerun": rerun, "failed_tests": list(failed),
            "skips": [{"test": t, "reason": r} for t, r in skips]}


class SummariseTests(unittest.TestCase):
    def setUp(self) -> None:
        self.fx = Fixture(self, {plain("x", "test_any.py"): PASS})
        self.dir = self.fx.tmp / "shards"
        self.dir.mkdir()

    def put(self, name: str, data: dict) -> None:
        (self.dir / name).write_text(json.dumps(data), "utf-8")

    def summarise(self, n: int = 2) -> tuple[subprocess.CompletedProcess, dict | None]:
        out = self.fx.tmp / "S" / "summary.json"
        done = self.fx.run("summarise", str(self.dir), "--shards", str(n), "--out", str(out),
                           "--state-dir", str(self.fx.state))
        return done, (json.loads(out.read_text("utf-8")) if out.exists() else None)

    def shards_folder(self) -> Path:
        return self.fx.state / full_run.repo_key(self.fx.root.resolve()) / "shards"

    def test_t7_merge_verdict_not_run_per_shard_wall_and_last_runner(self) -> None:
        self.put("shard-1-of-2.json", shard(1, 2, [
            entry("test_a.py", False, failed=["test_one (test_a.Case.test_one)"]),
            entry("test_b.py", skips=[("test_s (test_b.Case.test_s)", "the tray is a Windows program")])]))
        self.put("shard-2-of-2.json", shard(2, 2, [entry("test_c.py", rerun="passed")]))
        done, summary = self.summarise()
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertEqual(summary["verdict"], "failed")
        self.assertEqual(summary["failed_tests"], [{"file": "shared/skills/x/tests/test_a.py",
                                                    "test": "test_one (test_a.Case.test_one)"}])
        self.assertEqual(summary["not_run"]["skipped"][0]["reason"], "the tray is a Windows program")
        self.assertEqual(summary["rerun_passed"], ["shared/skills/x/tests/test_c.py"])
        self.assertEqual(len(summary["per_shard"]), 2)
        self.assertEqual(summary["seconds_wall"], 119.0)  # 21:50:01 to 21:52:00
        lines = done.stdout.splitlines()
        self.assertTrue(lines[0].startswith("tests: failed  commit c0ffee1  where runner  2 shards  wall 1 min 59 s"))
        self.assertEqual(lines[1], "ran 6 tests, 1 skipped, 0 excluded; cache warm (install 4 s)")
        self.assertIn("failed (1): shared/skills/x/tests/test_a.py::test_one (test_a.Case.test_one)", done.stdout)
        self.assertIn("passed when rerun alone (1): shared/skills/x/tests/test_c.py", done.stdout)
        self.assertIn("did not run on the runner (1 tests, 1 files): shared/skills/x/tests/test_b.py: 1 skipped, "
                      "the tray is a Windows program", done.stdout)
        runner_lines = (self.shards_folder() / "last-runner.json").read_text().splitlines()
        self.assertEqual(len(runner_lines), 1)
        self.assertEqual(json.loads(runner_lines[0])["total_tests"], 6)

    def test_t8_t24_a_missing_shard_and_a_leftover_of_another_count(self) -> None:
        self.put("shard-1-of-2.json", shard(1, 2, [entry("test_a.py")]))
        done, summary = self.summarise()
        self.assertEqual(done.returncode, 2)
        self.assertIn("test_shards: summarise: shard 2 of 2 is missing from", done.stderr)
        self.assertIsNone(summary)
        self.put("shard-2-of-2.json", shard(2, 2, [entry("test_b.py")]))
        self.put("shard-3-of-8.json", shard(3, 8, [entry("test_old.py", False)]))
        done, summary = self.summarise()
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual([f["file"].rsplit("/", 1)[1] for f in summary["files"]], ["test_a.py", "test_b.py"])

    def test_t9_a_shrinking_count_warns(self) -> None:
        folder = self.shards_folder()
        folder.mkdir(parents=True)
        (folder / "last-runner.json").write_text(json.dumps(
            {"commit": "old", "where": "runner", "total_tests": 2601, "time": "2026-12-09T10:00:00.000+10:00"})
            + "\nnot json\n", "utf-8")
        self.put("shard-1-of-1.json", shard(1, 1, [entry("test_a.py", tests=2500)]))
        done, summary = self.summarise(1)
        self.assertEqual(done.returncode, 0, done.stderr)
        text = ("warning: the suite ran 2500 tests, 101 fewer than the last recorded run "
                "(2601, 2026-12-09T10:00:00.000+10:00)")
        self.assertIn(text, done.stdout)
        self.assertIn(text, done.stderr)
        self.assertTrue(any("line 2 is not JSON" in w for w in summary["warnings"]))
        self.assertEqual(len((folder / "last-runner.json").read_text().splitlines()), 3)

    def test_t18_the_merge_rule_with_the_rerun_pass(self) -> None:
        self.put("shard-1-of-2.json", shard(1, 2, [entry("test_a.py", False), entry("test_c.py")], where="local"))
        self.put("shard-2-of-2.json", shard(2, 2, [entry("test_b.py", False)], where="local"))
        self.put("rerun-pass.json", shard(None, None, [entry("test_a.py"), entry("test_b.py", False)], where="local"))
        done, summary = self.summarise()
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertEqual([(f["file"][-9:], f["result"]) for f in summary["files"]],
                         [("test_a.py", "rerun"), ("test_b.py", "fail"), ("test_c.py", "ok")])
        self.assertEqual((summary["verdict"], summary["shards"]), ("failed", 2))
        self.assertEqual(summary["rerun_passed"], ["shared/skills/x/tests/test_a.py"])
        history = [json.loads(line) for line in (self.shards_folder() / "history.jsonl").read_text().splitlines()]
        self.assertEqual(sorted(h["result"] for h in history), ["fail", "ok", "rerun"])
        self.assertTrue(all(h["where"] == "local" and h["commit"] == "c0ffee1234" for h in history))

    def test_a_half_written_last_line_does_not_swallow_the_next_record(self) -> None:
        folder = self.shards_folder()
        folder.mkdir(parents=True)
        half = '{"file": "shared/skills/x/tests/test_old.py", "time": "t", "wh'
        (folder / "history.jsonl").write_text(half, "utf-8")
        (folder / "last-runner.json").write_text('{"commit": "old", "where": "run', "utf-8")
        self.put("shard-1-of-1.json", shard(1, 1, [entry("test_a.py"), entry("test_b.py")], where="local"))
        done, summary = self.summarise(1)
        self.assertEqual(done.returncode, 0, done.stderr)
        history = (folder / "history.jsonl").read_text("utf-8").splitlines()
        self.assertEqual(history[0], half)
        self.assertEqual([json.loads(line)["file"][-9:] for line in history[1:]], ["test_a.py", "test_b.py"])
        self.assertTrue(any("history.jsonl line 1 is not JSON" in w for w in summary["warnings"]))
        self.put("shard-1-of-1.json", shard(1, 1, [entry("test_a.py")]))
        done, summary = self.summarise(1)
        self.assertEqual(done.returncode, 0, done.stderr)
        runner = (folder / "last-runner.json").read_text("utf-8").splitlines()
        self.assertEqual((len(runner), json.loads(runner[1])["total_tests"]), (2, 2))

    def test_t9_history_names_a_file_that_keeps_passing_only_when_rerun(self) -> None:
        for _ in range(3):
            self.put("shard-1-of-1.json", shard(1, 1, [entry("test_a.py", rerun="passed")], where="local"))
            done, summary = self.summarise(1)
        self.assertIn("passed only when rerun alone in 3 of its last 3 runs; report it and fix it", done.stderr)
        self.assertTrue(any(w.startswith("TS09") for w in summary["warnings"]))

    def test_t23_a_crashed_shard(self) -> None:
        self.put("shard-1-of-2.json", shard(1, 2, [entry("test_one.py"), entry("test_two.py")], where="local",
                                             commit="<sha>"))
        crashed = json.loads("""{"shard": 2, "shards": 2, "where": "local", "commit": "<sha>", "crashed": true,
         "seconds": 3.0,
         "files": [{"file": "shared/skills/x/tests/test_done.py", "tests": 2, "skipped": 0, "seconds": 0.4,
                    "passed": true, "why": "", "rerun": null, "failed_tests": [], "skips": []},
                   {"file": "shared/skills/x/tests/test_hang.py", "tests": 0, "skipped": 0, "seconds": 0.0,
                    "passed": false, "why": "shard killed at its deadline", "rerun": null, "failed_tests": [],
                    "skips": []}],
         "excluded": {}, "failed": ["shared/skills/x/tests/test_hang.py"], "rerun_passed": [], "warnings": [],
         "total_tests": 2, "total_skipped": 0}""")
        self.put("shard-2-of-2.json", crashed)
        done, summary = self.summarise()
        self.assertEqual(done.returncode, 1, done.stderr)
        self.assertEqual(summary["crashed_shards"],
                         [{"shard": 2, "files_without_result": ["shared/skills/x/tests/test_hang.py"]}])
        results = {f["file"][-12:]: f["result"] for f in summary["files"]}
        self.assertEqual((results["test_done.py"], results["test_hang.py"]), ("ok", "fail"))
        self.assertIn("crashed: shard 2 was killed at its deadline", done.stdout)


class WeighTests(unittest.TestCase):
    def test_t10_weigh_sets_the_mean_and_changes_nothing_else(self) -> None:
        fx = Fixture(self, {plain("x", "test_any.py"): PASS},
                     dict(CONFIG, weights={"shared/skills/z/tests/test_z.py": 3.0}))
        paths = []
        for i, seconds in enumerate((10.0, 14.0)):
            path = fx.tmp / f"S{i}.json"
            path.write_text(json.dumps({"files": [{"file": "shared/skills/x/tests/test_a.py", "seconds": seconds}]}))
            paths.append(str(path))
        config_path = fx.root / "shared/skills/delegate-work/config/test-shards.json"
        before = json.loads(config_path.read_text("utf-8"))
        done = fx.run("weigh", *paths)
        self.assertEqual(done.returncode, 0, done.stderr)
        self.assertEqual(done.stdout.strip(), "1 weight changed")
        after = json.loads(config_path.read_text("utf-8"))
        self.assertEqual(after["weights"], {"shared/skills/x/tests/test_a.py": 12.0,
                                            "shared/skills/z/tests/test_z.py": 3.0})
        self.assertEqual(list(after["weights"]), sorted(after["weights"]))
        self.assertEqual({k: v for k, v in after.items() if k != "weights"},
                         {k: v for k, v in before.items() if k != "weights"})
        self.assertEqual(list(after), list(before))


# The shape of the first runner run (test_r1_a_recovery.py, test_r1_a_start.py, test_r3_t_recovery.py):
# a test wrote to stderr on its verbose line, so FAIL or ERROR stands alone on the next line.
STDERR_SHAPE = textwrap.dedent("""\
    test_first (m.Case.test_first) ... ok
    test_planted (m.Case.test_planted) ... Stage 4 installs the credential skill on Windows only. Repair: by hand
    FAIL
    test_noisy_but_fine (m.Case.test_noisy_but_fine) ... a warning
    ok
    test_two_lines (m.Case.test_two_lines) ... first stderr line
    second stderr line
    ERROR
    test_same_line (m.Case.test_same_line) ... FAIL
    test_documented (m.Case.test_documented)
    A docstring. ... text on stderr
    FAIL
    test_last_ok (m.Case.test_last_ok) ... ok

    ======================================================================
    FAIL: test_planted (m.Case.test_planted)
    ----------------------------------------------------------------------
    FAIL
    ----------------------------------------------------------------------
    Ran 7 tests in 0.010s

    FAILED (failures=3, errors=1)
""")
STDERR_FAIL = textwrap.dedent("""
    import sys, unittest

    class Case(unittest.TestCase):
        def test_ok(self):
            pass

        def test_noisy_failure(self):
            sys.stderr.write("text on stderr\\n")
            sys.stderr.flush()
            self.fail("after stderr")
""")


class ParseOutputTests(unittest.TestCase):
    def test_fail_or_error_on_the_line_after_stderr_text_is_named(self) -> None:
        parsed = test_shards.parse_output(STDERR_SHAPE)
        self.assertEqual(parsed["failed_tests"], ["test_documented (m.Case.test_documented)",
                                                  "test_planted (m.Case.test_planted)",
                                                  "test_same_line (m.Case.test_same_line)",
                                                  "test_two_lines (m.Case.test_two_lines)"])
        self.assertEqual(parsed["tests"], 7)

    def test_a_real_verbose_run_with_stderr_before_the_failure(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            Path(tmp, "test_noisy.py").write_text(STDERR_FAIL, "utf-8")
            done = subprocess.run([sys.executable, "-m", "unittest", "-v", "test_noisy"], cwd=tmp,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True, encoding="utf-8")
        self.assertIn("text on stderr\nFAIL\n", done.stdout)
        self.assertEqual(test_shards.parse_output(done.stdout)["failed_tests"],
                         ["test_noisy_failure (test_noisy.Case.test_noisy_failure)"])


class ContainedCommandTests(unittest.TestCase):
    """The verbose run of a contained file is test_shards.py's own: -v after unittest, in the folder."""

    def test_the_command_cwd_and_environment(self) -> None:
        seen: list[tuple[list[str], dict]] = []

        class Done:
            stdout, returncode = "Ran 1 test in 0.001s\n\nOK\n", 0

        def fake_run(command, **options):
            seen.append((command, options))
            return Done()

        env = {"BRAIN_TEST_CONTAINER": "c"}
        with mock.patch.object(test_shards.subprocess, "run", fake_run):
            code, output, _seconds = test_shards.run_contained(Path("folder"), "test_x.py", 5.0, env)
        self.assertEqual((code, output), (0, Done.stdout))
        command, options = seen[0]
        self.assertEqual(command, [sys.executable, "-m", "unittest", "-v", "test_x"])
        self.assertEqual((options["cwd"], options["env"], options["timeout"]), (Path("folder"), env, 5.0))
        self.assertEqual(options["stderr"], subprocess.STDOUT)

    def test_no_result_within_the_timeout_is_code_none(self) -> None:
        def fake_run(command, **options):
            raise subprocess.TimeoutExpired(command, 5.0, output="partial")

        with mock.patch.object(test_shards.subprocess, "run", fake_run):
            code, output, _seconds = test_shards.run_contained(Path("folder"), "test_x.py", 5.0, {})
        self.assertEqual((code, output), (None, "partial"))


if __name__ == "__main__":
    unittest.main()
