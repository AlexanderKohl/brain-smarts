"""Tests of processor_load.py (card CARD-20261215-083935, T1 to T8 and T16).

No test reads this computer's processors and none sleeps: `read_times` and `pause` are patched as
module attributes, `serve` gets injected `read`, `pause` and `now`, every folder is a temporary one
and `start_sampler` is patched wherever a reader could start one.
"""

from __future__ import annotations

import io
import json
import os
import sys
import tempfile
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SCRIPTS))
import processor_load as pl  # noqa: E402


def proc_stat(values: list[int]) -> str:
    """A /proc/stat text whose first line holds these counters."""
    return "cpu  " + " ".join(str(v) for v in values) + "\ncpu0 1 2 3 4 5\n"


def times_for(busy_shares: list[float], step: int = 100) -> list[tuple[int, int]]:
    """Cumulative (idle, total) readings whose successive deltas give these busy shares."""
    idle, total = 0, 0
    out = [(idle, total)]
    for share in busy_shares:
        idle += round(step * (1 - share))
        total += step
        out.append((idle, total))
    return out


class Clock:
    """An injected monotonic clock whose `pause` advances it."""

    def __init__(self) -> None:
        self.t = 0.0
        self.pauses: list[float] = []

    def now(self) -> float:
        return self.t

    def pause(self, seconds: float) -> None:
        self.pauses.append(seconds)
        self.t += seconds


class Folder(unittest.TestCase):
    def setUp(self) -> None:
        self._tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self._tmp.cleanup)
        self.dir = Path(self._tmp.name) / "machine"
        self.dir.mkdir()
        pl._start_warned = False
        self.addCleanup(setattr, pl, "_start_warned", False)

    def write_reading(self, busy: float, age: float, window: int = 60, text: str | None = None,
                      now: float = 1_765_754_400.0) -> float:
        data = {"busy": busy, "window_seconds": window, "samples": window // 5, "measured_at": now - age,
                "pid": 4242, "started_at": now - age - 60}
        (self.dir / pl.READING_FILE).write_text(text if text is not None else json.dumps(data), encoding="utf-8")
        return now


class Reading(Folder):
    def test_t1_a_fresh_sampler_reading_is_used_as_it_is(self) -> None:  # E1
        now = self.write_reading(0.42, age=3)
        with mock.patch.object(pl, "start_sampler") as started, mock.patch.object(pl, "read_times") as read:
            reading = pl.current_load(self.dir, now=lambda: now)
        self.assertEqual(reading, {"busy": 0.42, "window_seconds": 60, "measured_at": now - 3, "source": "sampler"})
        self.assertTrue((self.dir / pl.ASK_FILE).is_file())
        started.assert_not_called()
        read.assert_not_called()

    def test_t2_no_reading_takes_a_fresh_sample_and_starts_the_sampler(self) -> None:  # E2
        with mock.patch.object(pl, "start_sampler", return_value=None) as started, \
                mock.patch.object(pl, "read_times", side_effect=[(0, 0), (70, 100)]), \
                mock.patch.object(pl, "pause") as paused:
            reading = pl.current_load(self.dir, now=lambda: 1000.0)
        started.assert_called_once_with(self.dir)
        paused.assert_called_once_with(5)
        self.assertAlmostEqual(reading["busy"], 0.3)
        self.assertEqual((reading["window_seconds"], reading["source"], reading["measured_at"]), (5, "fresh", 1000.0))

    def test_t2_a_sampler_that_cannot_start_warns_once_and_work_goes_on(self) -> None:  # E17
        err = io.StringIO()
        with mock.patch.object(pl.subprocess, "Popen", side_effect=OSError("no interpreter")) as popen, \
                mock.patch.object(pl, "read_times", side_effect=[(0, 0), (70, 100), (0, 0), (70, 100)]), \
                mock.patch.object(pl, "pause"), redirect_stderr(err):
            first = pl.current_load(self.dir)
            second = pl.current_load(self.dir)
        self.assertEqual(popen.call_count, 2)
        self.assertEqual(err.getvalue(), "warning: the processor sampler could not be started (no interpreter); "
                                         "readings are fresh samples\n")
        self.assertEqual((first["source"], second["source"]), ("fresh", "fresh"))

    def test_the_sampler_works_in_its_own_folder_not_the_callers(self) -> None:
        popen = mock.MagicMock()
        popen.return_value.pid = 4321
        with mock.patch.object(pl.subprocess, "Popen", popen):
            self.assertEqual(pl.start_sampler(self.dir), 4321)
        self.assertEqual(popen.call_args.kwargs["cwd"], str(self.dir))

    def test_t2_a_live_sampler_is_not_started_again(self) -> None:
        (self.dir / pl.PID_FILE).write_text(str(os.getpid()), encoding="utf-8")
        with mock.patch.object(pl, "start_sampler") as started, \
                mock.patch.object(pl, "read_times", side_effect=[(0, 0), (70, 100)]), mock.patch.object(pl, "pause"):
            self.assertEqual(pl.current_load(self.dir)["source"], "fresh")
        started.assert_not_called()

    def test_t3_a_stale_or_broken_reading_file_is_absent(self) -> None:  # E3, L06
        cases = {"stale": dict(busy=0.42, age=25), "truncated": dict(busy=0.42, age=1, text='{"busy": 0.4'),
                 "not an object": dict(busy=0.42, age=1, text="[0.42]"),
                 "a key missing": dict(busy=0.42, age=1, text='{"busy": 0.42, "measured_at": 1765754399.0}')}
        for name, case in cases.items():
            with self.subTest(name):
                now = self.write_reading(**case)
                err = io.StringIO()
                with mock.patch.object(pl, "start_sampler", return_value=None) as started, \
                        mock.patch.object(pl, "read_times", side_effect=[(0, 0), (50, 100)]), \
                        mock.patch.object(pl, "pause"), redirect_stderr(err):
                    reading = pl.current_load(self.dir, now=lambda: now)
                self.assertEqual(reading["source"], "fresh")
                started.assert_called_once_with(self.dir)
                self.assertEqual(err.getvalue(), "")

    def test_t3_without_start_no_sampler_starts(self) -> None:
        with mock.patch.object(pl, "start_sampler") as started, \
                mock.patch.object(pl, "read_times", side_effect=[(0, 0), (50, 100)]), mock.patch.object(pl, "pause"):
            pl.current_load(self.dir, start=False)
        started.assert_not_called()

    def test_default_dir_follows_the_environment_or_the_user(self) -> None:
        with mock.patch.dict(os.environ, {"BRAIN_MACHINE_DIR": str(self.dir)}):
            self.assertEqual(pl.default_dir(), self.dir)
        with mock.patch.dict(os.environ, {"BRAIN_MACHINE_DIR": ""}), \
                mock.patch.object(pl.getpass, "getuser", return_value="Ann Lee.X"):
            self.assertEqual(pl.default_dir(), Path(tempfile.gettempdir()) / "brain-machine-ann-lee-x")


class Waiting(Folder):
    def wait(self, busy: list[float], override: str | None = None) -> tuple[dict, list[str], Clock]:
        clock, said = Clock(), []
        readings = [{"busy": b, "window_seconds": 60, "measured_at": 0.0, "source": "sampler"} for b in busy]
        with mock.patch.object(pl, "current_load", side_effect=readings + [readings[-1]] * 200):
            result = pl.wait_for_processors("new-run", said.append, override, now=clock.now, pause=clock.pause)
        return result, said, clock

    def test_t4_an_unmeasured_load_skips_the_check(self) -> None:  # E4
        said: list[str] = []
        with mock.patch.object(pl, "start_sampler", return_value=None), \
                mock.patch.object(pl, "read_times", side_effect=pl.Unsampled("no load reading on darwin")), \
                mock.patch.object(pl, "pause") as paused:
            result = pl.wait_for_processors("new-run", said.append, directory=self.dir)
        self.assertEqual(said, ["warning: processor load could not be measured (no load reading on darwin); "
                                "the processor check of SMART-RULE-0037 is skipped"])
        self.assertEqual(result, {"busy_percent": None, "window_seconds": None, "source": None, "waited_seconds": 0,
                                  "unmeasured": "no load reading on darwin", "passed": True})
        paused.assert_not_called()

    def test_t5_a_quiet_reading_passes_at_once_and_says_nothing(self) -> None:
        result, said, clock = self.wait([0.40])
        self.assertEqual(result, {"busy_percent": 40.0, "window_seconds": 60, "source": "sampler",
                                  "waited_seconds": 0, "unmeasured": None, "passed": True})
        self.assertEqual((said, clock.pauses), ([], []))

    def test_t5_the_wait_ends_when_the_load_drops(self) -> None:  # E6
        result, said, _ = self.wait([0.85, 0.60])
        self.assertEqual(said, ["new-run: waiting for the processors: 85 % busy over the last 60 s, the start "
                                "threshold is 75 % (SMART-RULE-0037); waited 0 s of 600 s"])
        self.assertEqual((result["passed"], result["waited_seconds"], result["busy_percent"]), (True, 10, 60.0))

    def test_t5_the_wait_is_bounded_and_fails_with_the_last_figures(self) -> None:  # E7
        result, said, clock = self.wait([0.90])
        self.assertEqual(result, {"busy_percent": 90.0, "window_seconds": 60, "source": "sampler",
                                  "waited_seconds": 600, "unmeasured": None, "passed": False})
        self.assertEqual([int(line.split("waited ")[1].split(" s")[0]) for line in said], list(range(0, 600, 30)))
        self.assertEqual(clock.t, 600)
        self.assertEqual(pl.refusal_message("new-run", result, "--owner-override"),
                         "error: new-run refused: the processors stayed at or above 75 % for 600 s (last reading "
                         "90 % over 60 s); wait for the load to drop, or --owner-override REASON")

    def test_t5_a_caller_reading_is_the_first_reading(self) -> None:
        said: list[str] = []
        with mock.patch.object(pl, "current_load") as read:
            result = pl.wait_for_processors("test_shards", said.append, reading={
                "busy": 0.25, "window_seconds": 5, "measured_at": 0.0, "source": "fresh"})
        read.assert_not_called()
        self.assertEqual((result["passed"], result["window_seconds"], result["source"]), (True, 5, "fresh"))

    def test_t6_an_override_starts_without_waiting(self) -> None:  # E8
        result, said, clock = self.wait([0.90], override="owner wants it now")
        self.assertEqual(said, ["warning: processors 90 % busy over 60 s, above the 75 % start threshold; "
                                "owner override recorded"])
        self.assertEqual((result["passed"], result["waited_seconds"], clock.pauses), (True, 0, []))


class Sampler(Folder):
    def test_t7_the_rolling_mean_and_the_idle_exit(self) -> None:  # E15
        ask = self.dir / pl.ASK_FILE
        ask.write_text("", encoding="utf-8")
        os.utime(ask, (1000.0, 1000.0))
        moments = iter([1000.0, 1001.0, 1002.0, 1000.0 + 181])
        paused: list[float] = []
        code = pl.serve(self.dir, tick=5, idle=180, window=60, pause=paused.append, now=lambda: next(moments),
                        read=iter(times_for([0.2, 0.4, 0.6])).__next__)
        self.assertEqual(code, 0)
        data = json.loads((self.dir / pl.READING_FILE).read_text(encoding="utf-8"))
        self.assertAlmostEqual(data["busy"], 0.4)
        self.assertEqual((data["samples"], data["window_seconds"], data["pid"]), (3, 15, os.getpid()))
        self.assertEqual((data["started_at"], data["measured_at"]), (1000.0, 1181.0))
        self.assertEqual(paused, [5, 5, 5])
        self.assertFalse((self.dir / pl.PID_FILE).exists())
        self.assertEqual(sorted(p.name for p in self.dir.iterdir()), [pl.ASK_FILE, pl.READING_FILE])

    def test_t7_the_window_keeps_the_last_ticks(self) -> None:
        (self.dir / pl.ASK_FILE).write_text("", encoding="utf-8")
        start = time.time()
        moments = iter([start] * 4 + [start + 1000])
        pl.serve(self.dir, tick=5, idle=180, window=10, pause=lambda s: None, now=lambda: next(moments),
                 read=iter(times_for([1.0, 1.0, 0.2, 0.4])).__next__)
        data = json.loads((self.dir / pl.READING_FILE).read_text(encoding="utf-8"))
        self.assertAlmostEqual(data["busy"], 0.3)
        self.assertEqual((data["samples"], data["window_seconds"]), (2, 10))

    def test_t7_a_missing_ask_file_ends_the_sampler(self) -> None:
        code = pl.serve(self.dir, pause=lambda s: None, read=iter(times_for([0.5])).__next__)
        self.assertEqual(code, 0)
        self.assertFalse((self.dir / pl.PID_FILE).exists())

    def test_t7_a_failing_reader_ends_the_sampler_with_one(self) -> None:
        (self.dir / pl.ASK_FILE).write_text("", encoding="utf-8")
        code = pl.serve(self.dir, pause=lambda s: None, read=mock.Mock(side_effect=[(0, 0), OSError("gone")]))
        self.assertEqual(code, 1)
        self.assertFalse((self.dir / pl.PID_FILE).exists())

    def test_t7_a_live_sampler_keeps_the_computer_to_one(self) -> None:  # E16
        (self.dir / pl.PID_FILE).write_text(str(os.getppid()), encoding="utf-8")
        read = mock.Mock()
        self.assertEqual(pl.serve(self.dir, pause=lambda s: None, read=read), 0)
        read.assert_not_called()
        self.assertFalse((self.dir / pl.READING_FILE).exists())
        self.assertEqual((self.dir / pl.PID_FILE).read_text(encoding="utf-8"), str(os.getppid()))

    def test_t7_sampler_alive_reads_the_pid_file(self) -> None:
        self.assertFalse(pl.sampler_alive(self.dir))
        (self.dir / pl.PID_FILE).write_text("not a pid", encoding="utf-8")
        self.assertFalse(pl.sampler_alive(self.dir))
        (self.dir / pl.PID_FILE).write_text(str(os.getpid()), encoding="utf-8")
        self.assertTrue(pl.sampler_alive(self.dir))


class Commands(Folder):
    def run_main(self, argv: list[str]) -> tuple[int, str, str]:
        out, err = io.StringIO(), io.StringIO()
        with mock.patch.object(pl, "start_sampler", return_value=None), redirect_stdout(out), redirect_stderr(err):
            code = pl.main(argv)
        return code, out.getvalue(), err.getvalue()

    def test_t8_read_prints_the_sampler_reading(self) -> None:  # E18
        self.write_reading(0.5, age=2, now=time.time())  # the command reads the real clock
        with mock.patch.object(pl, "read_times") as read:
            code, out, err = self.run_main(["read", "--dir", str(self.dir)])
        read.assert_not_called()
        self.assertEqual((code, out, err), (0, "processors: 50 % busy over 60 s (sampler)\n", ""))

    def test_t8_read_when_unmeasured(self) -> None:  # E19
        with mock.patch.object(pl, "read_times", side_effect=pl.Unsampled("GetSystemTimes failed")), \
                mock.patch.object(pl, "pause"):
            code, out, err = self.run_main(["read", "--dir", str(self.dir), "--no-start"])
        self.assertEqual((code, out), (1, ""))
        self.assertEqual(err, "error: processor load could not be measured (GetSystemTimes failed)\n")

    def test_t8_sample_prints_a_fresh_sample(self) -> None:
        with mock.patch.object(pl, "read_times", side_effect=[(0, 0), (75, 100)]), \
                mock.patch.object(pl, "pause") as paused:
            code, out, _ = self.run_main(["sample", "--seconds", "2"])
        self.assertEqual((code, out), (0, "processors: 25 % busy over 2 s (fresh)\n"))
        paused.assert_called_once_with(2.0)
        with mock.patch.object(pl, "read_times", side_effect=OSError("no reading")), mock.patch.object(pl, "pause"):
            code, out, err = self.run_main(["sample"])
        self.assertEqual((code, out, err), (1, "", "error: processor load could not be measured (no reading)\n"))

    def test_t8_the_test_options_of_serve_are_hidden(self) -> None:
        out = io.StringIO()
        with redirect_stdout(out), self.assertRaises(SystemExit):
            pl.main(["serve", "--help"])
        self.assertIn("--dir", out.getvalue())
        self.assertNotIn("--tick", out.getvalue())


class Readers(unittest.TestCase):
    def test_t16_the_load_sample_from_recorded_readings(self) -> None:  # E20, E21
        windows = [pl.times_from_filetimes(1_000_000, 3_000_000, 1_000_000),
                   pl.times_from_filetimes(1_500_000, 4_000_000, 1_000_000)]
        self.assertEqual(windows[0], (1_000_000, 4_000_000))
        self.assertAlmostEqual(pl.busy_between(*windows), 0.5)
        first = pl.times_from_proc_stat(proc_stat([100, 0, 100, 700, 100, 0, 0, 0, 0, 0]))
        second = pl.times_from_proc_stat(proc_stat([250, 0, 250, 850, 150, 0, 0, 0, 0, 0]))
        self.assertEqual(first, (800, 1000))
        self.assertAlmostEqual(pl.busy_between(first, second), 0.6)
        with self.assertRaises(pl.Unsampled):
            pl.busy_between((5, 10), (5, 10))
        with self.assertRaises(pl.Unsampled):
            pl.times_from_proc_stat("intr 1 2 3\n")
        with mock.patch.object(pl, "read_times", side_effect=[(0, 0), (25, 100)]), \
                mock.patch.object(pl, "pause") as paused:
            self.assertAlmostEqual(pl.sample_load(), 0.75)
        paused.assert_called_once_with(5)
        with mock.patch.object(pl, "read_times", side_effect=OSError("no reading")), mock.patch.object(pl, "pause"):
            with self.assertRaises(pl.Unsampled) as caught:
                pl.sample_load()
        self.assertEqual(str(caught.exception), "no reading")


if __name__ == "__main__":
    unittest.main()
