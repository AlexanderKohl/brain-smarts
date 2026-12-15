"""Tests of test_shards_local.py (card CARD-20261210-210340, T11-T13, T17, T20 and T21).

Every run calls the real test_shards.py on a fixture brain in a temporary folder; full_run.py is a
stub on the fixture's expected path that records its call and runs its command, and the processor
reading is patched (card CARD-20261215-083935, C8): processor_load's read_times and pause, its folder
a temp folder of the fixture, and no sampler is started; T14, T15 and T17 of that card are here. The one stand-in for test_shards.py is E25's hanging child (--scripts-dir).
"""

from __future__ import annotations

import functools
import io
import json
import re
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import full_run  # noqa: E402
import test_shards_local as local  # noqa: E402

STUB_FULL_RUN = '''import json, subprocess, sys
from pathlib import Path
here = Path(__file__).resolve().parent
args = sys.argv[1:]
cut = args.index("--")
with open(here / "full_run_calls.jsonl", "a", encoding="utf-8") as h:
    h.write(json.dumps({"args": args[:cut], "command": args[cut + 1:]}) + "\\n")
repo = args[args.index("--repo") + 1]
done = subprocess.run(args[cut + 1:], cwd=repo, stdout=subprocess.PIPE, stderr=subprocess.STDOUT,
                      text=True, encoding="utf-8", errors="replace")
with open(here / "full_run_output.txt", "a", encoding="utf-8") as h:
    h.write(done.stdout + "\\n=====\\n")
with open(here / "full_run_calls.jsonl", "a", encoding="utf-8") as h:
    h.write(json.dumps({"exited": done.returncode}) + "\\n")
sys.stdout.write(done.stdout)
sys.exit(done.returncode)
'''

PASS = "import unittest\n\n\nclass Case(unittest.TestCase):\n    def test_one(self):\n        pass\n\n    def test_two(self):\n        pass\n"
SKIPS = ("import unittest\n\n\nclass Case(unittest.TestCase):\n    def test_one(self):\n        pass\n\n"
         "    @unittest.skipUnless(False, 'a reason')\n    def test_skip(self):\n        pass\n")
FLAKY = ("import unittest\nfrom pathlib import Path\nMARK = Path(__file__).with_name('flaky.marker')\n\n\n"
         "class Case(unittest.TestCase):\n    def test_flaky(self):\n        if not MARK.exists():\n"
         "            MARK.write_text('x')\n            self.fail('the first run fails')\n")
SERIAL = '''import json, time, unittest
from pathlib import Path
ME = Path(__file__).with_name("{me}.running")
OTHER = Path(__file__).with_name("{other}.running")
LOG = Path(__file__).with_name("serial.log")


class Case(unittest.TestCase):
    def test_alone(self):
        began = time.time()
        ME.write_text("x")
        try:
            time.sleep(0.5)
            self.assertFalse(OTHER.exists(), "the other serial file runs at the same time")
        finally:
            ME.unlink()
            with LOG.open("a") as handle:
                handle.write(json.dumps(["{me}", began, time.time()]) + "\\n")
'''

A1, A2 = "shared/skills/a/tests/test_a1.py", "shared/skills/a/tests/test_a2.py"
B1, FL = "shared/skills/b/tests/test_b1.py", "shared/skills/b/tests/test_flaky.py"
S1, S2 = "shared/skills/s/tests/test_s1.py", "shared/skills/s/tests/test_s2.py"
QUIET = ((0, 0), (100, 100))          # 0 % busy
HALF = ((0, 0), (50, 100))            # 50 % busy

STAND_IN = '''import json, os, subprocess, sys, time
from pathlib import Path
REAL = {real!r}
args = sys.argv[1:]
if "run" in args and "--shard" in args and args[args.index("--shard") + 1] == "2":
    entry = {{"file": "shared/skills/x/tests/test_done.py", "tests": 2, "skipped": 0, "seconds": 0.4,
             "passed": True, "why": "", "rerun": None, "failed_tests": [], "skips": []}}
    print("file-result " + json.dumps(entry), flush=True)
    child = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(120)"])
    Path(__file__).with_name("pids.json").write_text(json.dumps({{"shard": os.getpid(), "child": child.pid}}))
    time.sleep(120)
    sys.exit(0)
sys.exit(subprocess.run([sys.executable, REAL, *args]).returncode)
'''

CRASHED = {"shard": 2, "shards": 2, "where": "local", "commit": "<sha>", "crashed": True, "seconds": 3.0,
           "files": [{"file": "shared/skills/x/tests/test_done.py", "tests": 2, "skipped": 0, "seconds": 0.4,
                      "passed": True, "why": "", "rerun": None, "failed_tests": [], "skips": []},
                     {"file": "shared/skills/x/tests/test_hang.py", "tests": 0, "skipped": 0, "seconds": 0.0,
                      "passed": False, "why": "shard killed at its deadline", "rerun": None, "failed_tests": [],
                      "skips": []}],
           "excluded": {}, "failed": ["shared/skills/x/tests/test_hang.py"], "rerun_passed": [], "warnings": [],
           "total_tests": 2, "total_skipped": 0}


class Fixture(unittest.TestCase):
    def setUp(self) -> None:
        self.base = Path(tempfile.mkdtemp(prefix="shards-local-")).resolve()
        self.root = self.base / "brain"
        self.out = self.base / "out"
        self.state = self.base / "state"
        self.scripts = self.root / "shared/skills/delegate-work/scripts"

    def tearDown(self) -> None:
        shutil.rmtree(self.base, ignore_errors=True)

    def build(self, files: dict[str, str], serial=(S1, S2), timeout=60, margin=60) -> None:
        (self.root / "CONTRACT.md").parent.mkdir(parents=True)
        (self.root / "CONTRACT.md").write_text("fixture\n", encoding="utf-8")
        config = {"runner_shards": 4, "runner_jobs": 1, "contained": [], "serial": list(serial),
                  "runner_excluded": {}, "shard_cost_mb": 558, "rerun_limit": 5,
                  "file_timeout_seconds": timeout, "shard_margin_seconds": margin, "weights": {}}
        self.write("shared/skills/delegate-work/config/test-shards.json", json.dumps(config, indent=2))
        self.write("shared/skills/delegate-work/scripts/full_run.py", STUB_FULL_RUN)
        for name, text in files.items():
            self.write(name, text)
        git = ["git", "-c", "user.name=fixture", "-c", "user.email=fixture@example.com"]
        for command in (["init", "-q"], ["add", "-A"], ["commit", "-q", "-m", "fixture"]):
            subprocess.run(git + command, cwd=self.root, check=True, capture_output=True)
        self.head = subprocess.run(["git", "rev-parse", "HEAD"], cwd=self.root, capture_output=True,
                                   text=True, check=True).stdout.strip()

    def standard(self, **kwargs) -> None:
        self.build({A1: PASS, A2: SKIPS, B1: PASS, FL: FLAKY,
                    S1: SERIAL.format(me="s1", other="s2"), S2: SERIAL.format(me="s2", other="s1")}, **kwargs)

    def write(self, name: str, text: str) -> None:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def machine_dir(self) -> Path:
        """The fixture's processor folder: no reading file unless a test writes one."""
        folder = self.base / "machine"
        folder.mkdir(exist_ok=True)
        return folder

    def processor_patches(self, readings):
        """C8: the readers and the pause of processor_load, its folder, and no sampler start."""
        return (mock.patch.object(local.processor_load, "read_times", side_effect=readings),
                mock.patch.object(local.processor_load, "pause"),
                mock.patch.object(local.processor_load, "default_dir", return_value=self.machine_dir()),
                mock.patch.object(local.processor_load, "start_sampler", return_value=None))

    def run_local(self, *argv: str, free=13678, logical=16, readings=QUIET):
        measured = {"free_mb": free, "logical_processors": logical, "hostname": "fixture-host"}
        out, err = io.StringIO(), io.StringIO()
        times, paused, folder, sampler = self.processor_patches(readings)
        with mock.patch.object(local.machine_check, "measure_machine", return_value=measured), \
                times, paused, folder, sampler, redirect_stdout(out), redirect_stderr(err):
            code = local.main(["--root", str(self.root), "--out", str(self.out), "--state-dir", str(self.state),
                               *argv])
        return code, out.getvalue(), err.getvalue()

    def calls(self) -> list[dict]:
        path = self.scripts / "full_run_calls.jsonl"
        if not path.exists():
            return []
        return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]

    def run_folders(self) -> list[Path]:
        return sorted(p for p in self.out.glob("run-*") if p.is_dir()) if self.out.exists() else []

    def only_folder(self) -> Path:
        folders = self.run_folders()
        self.assertEqual(len(folders), 1, folders)
        return folders[0]

    def load(self, path: Path) -> dict:
        return json.loads(path.read_text(encoding="utf-8"))


class LocalRun(Fixture):
    def test_e11_eight_shards_under_the_lock_with_the_rerun_after_every_shard(self) -> None:
        self.standard()
        code, out, err = self.run_local()
        folder = self.only_folder()
        self.assertIn("shards: 8 (by memory 19: 13678 MB free, 2735 MB kept back, 558 MB per shard; "
                      "by processors 8: 16 logical; by idle processors 8: 0 % busy over 5 s, 16 idle; "
                      "decided by processors)", out)
        under = out.split("shards: 8 (", 1)[1]
        lines = [line for line in under.splitlines()[1:] if line.strip()]
        self.assertTrue(re.fullmatch(r"results: .*run-\d{8}-\d{6}-\d+[\\/]", lines[0]), lines[0])
        self.assertEqual(Path(lines[0][len("results: "):].rstrip("\\/")), folder)
        self.assertTrue(lines[1].startswith("shards: 8 ("), lines[1])
        calls = [c for c in self.calls() if "args" in c]
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0]["args"][calls[0]["args"].index("--repo") + 1], str(self.root))
        command = calls[0]["command"]
        self.assertIn("--under-lock", command)
        self.assertEqual(command[command.index("--shards") + 1], "8")
        shards = [self.load(folder / f"shard-{k}-of-8.json") for k in range(1, 9)]
        for shard in shards:  # written by the real test_shards.py run
            self.assertFalse(shard["crashed"])
            self.assertIn("hostname", shard)
            self.assertEqual(shard["where"], "local")
        self.assertEqual(sorted(e["file"] for e in shards[7]["files"]), [S1, S2])
        rerun = self.load(folder / "rerun-pass.json")
        self.assertEqual([e["file"] for e in rerun["files"]], [FL])
        began = local_time(rerun["started"])
        self.assertTrue(all(began > local_time(s["finished"]) for s in shards))
        self.assertIn(f"rerun pass: run --files {FL} --rerun-pass --where local --out {folder}", out)
        for k in range(1, 9):
            self.assertIn(f"shard {k}/8: run --shard {k} --shards 8 --where local --no-rerun --out {folder}", out)
        summary = self.load(folder / "summary.json")
        self.assertEqual(summary["shards"], 8)
        self.assertEqual({f["file"]: f["result"] for f in summary["files"]},
                         {A1: "ok", A2: "ok", B1: "ok", FL: "rerun", S1: "ok", S2: "ok"})
        self.assertEqual(summary["verdict"], "passed")
        self.assertEqual(code, 0)
        self.assertEqual(self.calls()[-1], {"exited": 0})
        before = (folder / "summary.json").read_bytes()
        code, _, _ = self.run_local()
        folders = self.run_folders()
        self.assertEqual(len(folders), 2)
        self.assertEqual((folder / "summary.json").read_bytes(), before)
        self.assertEqual(code, 0)

    def test_e12_more_shards_than_allowed_is_refused_unless_overridden(self) -> None:
        self.standard()
        code, out, err = self.run_local("--shards", "6", free=2000, logical=4)
        self.assertEqual(code, 2)
        self.assertIn("test_shards: local: 6 shards asked for, this machine allows 2 (by memory 2: 2000 MB free, "
                      "400 MB kept back, 558 MB per shard; by processors 2: 4 logical;", err)
        self.assertIn("use --shards 2 or --override REASON", err)
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.run_folders(), [])
        code, out, err = self.run_local("--shards", "6", "--override", "owner asked", free=2000, logical=4)
        folder = self.only_folder()
        self.assertEqual(sorted(p.name for p in folder.glob("shard-*-of-*.json")),
                         [f"shard-{k}-of-6.json" for k in range(1, 7)])
        summary = self.load(folder / "summary.json")
        self.assertEqual(summary["shard_count"]["override"], "owner asked")
        self.assertIn("; override: owner asked)", out)
        self.assertEqual(code, 0)

    def test_e13_memory_unmeasured_runs_one_shard_with_the_serial_files_last(self) -> None:
        self.standard()
        code, out, err = self.run_local(free=None)
        self.assertIn("test_shards: warning: free memory could not be measured (or no session cost is recorded "
                      "for fixture-host); running 1 shard", err)
        self.assertIn("by idle processors 8: 0 % busy", out)  # the sample is still taken and printed
        folder = self.only_folder()
        self.assertIn(f"shard 1/1: run --shard 1 --shards 1 --where local --no-rerun --out {folder}", out)
        shard = self.load(folder / "shard-1-of-1.json")
        self.assertEqual(sorted(e["file"] for e in shard["files"]), sorted([A1, A2, B1, FL, S1, S2]))
        order = [m.group(1) for m in re.finditer(r"^(?:ok   |FAIL ) (\S+):",
                                                 (folder / "shard-1-of-1.log").read_text(encoding="utf-8"), re.M)]
        self.assertEqual(sorted(order), sorted([A1, A2, B1, FL, S1, S2]))  # each run once in the shard
        self.assertEqual(order[-2:], [S1, S2])
        self.assertEqual(self.load(folder / "summary.json")["shard_count"]["decided_by"], "memory unmeasured")
        self.assertEqual(code, 0)

    def test_e14_the_serial_shard_runs_its_files_one_after_another(self) -> None:
        self.standard()
        code, out, err = self.run_local("--shards", "2")
        folder = self.only_folder()
        shard = self.load(folder / "shard-2-of-2.json")
        self.assertEqual([(e["file"], e["passed"]) for e in shard["files"]], [(S1, True), (S2, True)])
        spans = sorted(json.loads(line)[1:] for line in
                       (self.root / "shared/skills/s/tests/serial.log").read_text().splitlines())
        self.assertEqual(len(spans), 2)
        self.assertLessEqual(spans[0][1], spans[1][0])
        self.assertEqual(code, 0)

    def test_e28_files_are_passed_to_every_child_as_only(self) -> None:
        self.standard()
        code, out, err = self.run_local("--shards", "2", "--files", A1, B1)
        folder = self.only_folder()
        for k in (1, 2):
            self.assertIn(f"shard {k}/2: run --shard {k} --shards 2 --where local --no-rerun --out {folder} "
                          f"--only {A1} {B1}", out)
        summary = self.load(folder / "summary.json")
        self.assertEqual([f["file"] for f in summary["files"]], [A1, B1])
        self.assertEqual(code, 0)


class ShardCount(Fixture):
    def test_e19_the_three_numbers_and_which_decided(self) -> None:
        record, allowed, figures = local.count_shards(13678, 16, 558, 0.5)
        self.assertEqual(allowed, 4)
        self.assertEqual(record, {"by_memory": 19, "by_processors": 8, "by_idle": 4, "busy_percent": 50.0,
                                  "sample_seconds": 5, "decided_by": "idle processors", "override": None})
        self.assertEqual(figures, "by memory 19: 13678 MB free, 2735 MB kept back, 558 MB per shard; "
                                  "by processors 8: 16 logical; by idle processors 4: 50 % busy over 5 s, "
                                  "8 idle; decided by idle processors")
        record, allowed, figures = local.count_shards(13678, 16, 558, None)
        self.assertEqual((allowed, record["by_idle"], record["busy_percent"]), (8, 8, None))
        self.assertTrue(figures.endswith("decided by processors (load unsampled)"))
        record, allowed, _ = local.count_shards(13678, 16, 558, 0.9)
        self.assertEqual((allowed, record["by_idle"], record["decided_by"]), (1, 1, "idle processors"))
        record, allowed, _ = local.count_shards(13678, 16, 558, 1.0)
        self.assertEqual((allowed, record["by_idle"]), (1, 0))

    def test_e19_a_run_at_half_load_runs_four_shards_and_records_the_count(self) -> None:
        self.standard()
        code, out, err = self.run_local(readings=HALF)
        self.assertIn("shards: 4 (by memory 19: ", out)
        self.assertIn("by idle processors 4: 50 % busy over 5 s, 8 idle; decided by idle processors)", out)
        folder = self.only_folder()
        self.assertEqual(len(list(folder.glob("shard-*-of-4.json"))), 4)
        self.assertEqual(self.load(folder / "summary.json")["shard_count"],
                         {"by_memory": 19, "by_processors": 8, "by_idle": 4, "busy_percent": 50.0,
                          "sample_seconds": 5, "decided_by": "idle processors", "override": None})
        self.assertEqual(code, 0)

    def test_e19_an_unsampled_load_falls_back_to_the_processors(self) -> None:
        self.standard()
        with mock.patch.object(local, "count_shards", wraps=local.count_shards) as counted:
            measured = {"free_mb": 13678, "logical_processors": 16, "hostname": "h"}
            err = io.StringIO()
            times, paused, folder, sampler = self.processor_patches(OSError("no reading"))
            with mock.patch.object(local.machine_check, "measure_machine", return_value=measured), \
                    times, paused, folder, sampler, redirect_stdout(io.StringIO()), redirect_stderr(err):
                code = local.main(["--root", str(self.root), "--shards", "9"])  # refused: nothing runs
        self.assertEqual(code, 2)
        self.assertIn("test_shards: warning: processor load could not be sampled (no reading); "
                      "using one shard per two logical processors", err.getvalue())
        self.assertIn("decided by processors (load unsampled)", err.getvalue())
        self.assertIsNone(counted.call_args.args[3])


class Recorded:
    """read_times as a recorder: each call answers the next of `readings`, or `step` times the call count."""

    def __init__(self, readings=(), step=None) -> None:
        self.readings, self.step, self.calls = list(readings), step, 0

    def __call__(self):
        self.calls += 1
        if self.step is not None:
            return self.step[0] * self.calls, self.step[1] * self.calls
        return self.readings[self.calls - 1]


class ProcessorGate(Fixture):
    """T14 and T15 of CARD-20261215-083935: outer() reads the computer-wide load once, then gates."""

    def test_t14_a_fresh_sample_is_read_once_over_five_seconds(self) -> None:  # E13
        self.standard()
        times = Recorded([(0, 0), (75, 100)])  # 25 % busy
        code, out, err = self.run_local(readings=times)
        self.assertEqual(times.calls, 2)  # one fresh sample, handed to the gate: no second reading
        self.assertIn("by idle processors 6: 25 % busy over 5 s, 12 idle; decided by idle processors)", out)
        self.assertNotIn("waiting for the processors", err)
        self.assertEqual(self.load(self.only_folder() / "summary.json")["shard_count"]["sample_seconds"], 5)
        self.assertEqual(code, 0)

    def test_t14_a_sampler_reading_is_used_with_its_window(self) -> None:  # E23
        self.standard()
        written = time.time() - 2
        (self.machine_dir() / "processor-load.json").write_text(json.dumps(
            {"busy": 0.5, "window_seconds": 60, "samples": 12, "measured_at": written, "pid": 4242,
             "started_at": written - 60}), encoding="utf-8")
        times = Recorded()
        code, out, err = self.run_local(readings=times)
        self.assertEqual(times.calls, 0)  # no times are read
        self.assertIn("by idle processors 4: 50 % busy over 60 s, 8 idle; decided by idle processors)", out)
        self.assertEqual(self.load(self.only_folder() / "summary.json")["shard_count"]["sample_seconds"], 60)
        self.assertEqual(code, 0)

    def test_t15_a_busy_computer_is_refused_before_full_run(self) -> None:  # E14
        self.standard()
        clock = [0.0]

        def advance(seconds: float) -> None:
            clock[0] += seconds

        gate = functools.partial(local.processor_load.wait_for_processors, now=lambda: clock[0], pause=advance)
        with mock.patch.object(local.processor_load, "wait_for_processors", side_effect=gate):
            code, out, err = self.run_local(readings=Recorded(step=(20, 100)))  # 80 % busy at every reading
        self.assertIn("shards: 1 (by memory 19: ", out)
        self.assertIn("by idle processors 1: 80 % busy over 5 s, 3 idle; decided by idle processors)", out)
        self.assertIn("test_shards: error: test_shards refused: the processors stayed at or above 75 % for 600 s "
                      "(last reading 80 % over 5 s); wait for the load to drop, or --override REASON", err)
        waits = [line for line in err.splitlines() if "waiting for the processors" in line]
        self.assertEqual(len(waits), 20)  # at 0 s and every 30 s up to 570 s
        self.assertIn("80 % busy over the last 5 s, the start threshold is 75 % (SMART-RULE-0037); "
                      "waited 0 s of 600 s", waits[0])
        self.assertTrue(waits[-1].endswith("waited 570 s of 600 s"), waits[-1])
        for line in waits:  # the prefix appears once: say adds it, the gate's own label is dropped
            self.assertTrue(line.startswith("test_shards: waiting for the processors: "), line)
            self.assertEqual(line.count("test_shards:"), 1, line)
        self.assertEqual(code, 2)
        self.assertEqual(self.calls(), [])  # full_run.py was never started
        self.assertEqual(self.run_folders(), [])


class Remainder(Fixture):
    def keep_runner_summary(self, files: list[dict], excluded: dict) -> None:
        folder = self.state / full_run.repo_key(self.root) / "shards"
        folder.mkdir(parents=True, exist_ok=True)
        (folder / f"runner-{self.head}.json").write_text(json.dumps(
            {"commit": self.head, "where": "runner", "files": files, "not_run": {"excluded": excluded, "skipped": []}}),
            encoding="utf-8")

    def test_e23_the_remainder_runs_the_skipped_and_excluded_files(self) -> None:
        a, b, c, d = (f"shared/skills/r/tests/test_{x}.py" for x in "abcd")
        self.build({a: SKIPS, b: PASS, c: SKIPS, d: PASS}, serial=())
        self.keep_runner_summary([{"file": a, "skipped": 3}, {"file": b, "skipped": 0}, {"file": c, "skipped": 1}],
                                 {d: "a Windows-only import"})
        code, out, err = self.run_local("--remainder", "--shards", "2")
        folder = self.only_folder()
        for k in (1, 2):
            self.assertIn(f"--where local-remainder --no-rerun --out {folder} --only {a} {c} {d}", out)
        ran = []
        for k in (1, 2):
            shard = self.load(folder / f"shard-{k}-of-2.json")
            self.assertEqual(shard["where"], "local-remainder")
            ran += [e["file"] for e in shard["files"]]
        self.assertEqual(sorted(ran), [a, c, d])
        summary = self.load(folder / "summary.json")
        self.assertEqual(summary["where"], "local-remainder")
        self.assertEqual(code, 0)

    def test_e24_no_summary_or_nothing_to_run_is_refused_and_runs_nothing(self) -> None:
        a = "shared/skills/r/tests/test_a.py"
        self.build({a: PASS}, serial=())
        code, out, err = self.run_local("--remainder")
        self.assertEqual(code, 2)
        self.assertIn(f"test_shards: remainder: no runner summary for commit {self.head} at ", err)
        self.assertIn(f"run test_shards_read.py --commit {self.head} first, or run the whole local suite", err)
        self.keep_runner_summary([{"file": a, "skipped": 0}], {})
        code, out, err = self.run_local("--remainder")
        self.assertEqual(code, 2)
        self.assertIn(f"test_shards: remainder: the runner summary for {self.head} lists no skipped or excluded "
                      "file; the runner covered everything, nothing to run", err)
        self.assertEqual(self.calls(), [])
        self.assertEqual(self.run_folders(), [])
        self.assertFalse((self.state / full_run.repo_key(self.root) / "shards" / "history.jsonl").exists())

    def test_ts16_without_full_run(self) -> None:
        self.standard()
        (self.scripts / "full_run.py").unlink()
        code, out, err = self.run_local()
        self.assertEqual(code, 2)
        self.assertIn("test_shards: local: full_run.py is not at ", err)


class Deadline(Fixture):
    def test_e25_a_shard_past_its_deadline_is_killed_and_written_as_crashed(self) -> None:
        done, hang = "shared/skills/x/tests/test_done.py", "shared/skills/x/tests/test_hang.py"
        one = "shared/skills/y/tests/test_one.py"
        self.build({done: PASS, hang: PASS, one: PASS}, serial=(done, hang), timeout=1, margin=1)
        stand_in = self.base / "stand-in"
        stand_in.mkdir()
        (stand_in / "test_shards.py").write_text(STAND_IN.format(real=str(SCRIPTS / "test_shards.py")),
                                                 encoding="utf-8")
        began = time.monotonic()
        code, out, err = self.run_local("--shards", "2", "--scripts-dir", str(stand_in))
        self.assertLess(time.monotonic() - began, 60)
        pids = json.loads((stand_in / "pids.json").read_text(encoding="utf-8"))
        for _ in range(50):
            if not any(full_run.pid_alive(pid) for pid in pids.values()):
                break
            time.sleep(0.1)
        self.assertFalse(any(full_run.pid_alive(pid) for pid in pids.values()), pids)
        self.assertIn(f"test_shards: local: shard 2 passed its deadline of 3 s and was killed; "
                      f"files without a result: {hang}", out + err)
        folder = self.only_folder()
        crashed = self.load(folder / "shard-2-of-2.json")
        self.assertEqual(crashed["commit"], self.head)
        self.assertEqual(dict(crashed, commit="<sha>", seconds=3.0), CRASHED)
        summary = self.load(folder / "summary.json")
        self.assertEqual(summary["crashed_shards"], [{"shard": 2, "files_without_result": [hang]}])
        self.assertEqual(summary["verdict"], "failed")
        self.assertEqual({f["file"]: f["result"] for f in summary["files"]}, {done: "ok", hang: "fail", one: "ok"})
        self.assertEqual(self.calls()[-1], {"exited": 1})
        self.assertEqual(code, 1)


def local_time(text: str) -> float:
    from datetime import datetime
    return datetime.fromisoformat(text).timestamp()


if __name__ == "__main__":
    unittest.main()
