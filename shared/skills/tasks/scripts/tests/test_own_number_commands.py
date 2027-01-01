"""`tasks.py next-id` reserves a number, and `--look` only shows one (T18 to T20).

    python -m unittest discover -s shared/skills/tasks/scripts/tests -p "test_own_number*.py"

Every command runs through `tasks.main` against a brain whose memory has a bare remote in the test's own
folder; nothing here reaches another computer. What both files of this command need (running a command,
the counter, a picture of every file) is here; `test_own_number_renumber.py` imports it.
"""
import io
import json
import os
import socket
import subprocess
import time
import unittest
from contextlib import redirect_stderr, redirect_stdout
from pathlib import Path
from typing import NamedTuple
from unittest import mock

from brainfix import Brain, git, record

import tasks  # noqa: E402

COUNTER = "refs/brain/task-numbers/sam/2026"
MIRROR = "refs/brain-seen/task-numbers/sam/2026"
REPAIR = (" Another computer may take the same number; a finish that stops on it is repaired with: "
          "python shared/skills/tasks/scripts/tasks.py renumber ")


class Ran(NamedTuple):
    code: int
    out: str
    err: str

    @property
    def lines(self) -> list[str]:
        return self.out.splitlines()


def run(*argv: str, cwd: Path) -> Ran:
    """One command as a person gives it in the brain at `cwd`. A command line that the parser refuses
    gives its exit code 2, like a process would."""
    out, err = io.StringIO(), io.StringIO()
    with redirect_stdout(out), redirect_stderr(err):
        try:
            code = tasks.main(list(argv), cwd=cwd)
        except SystemExit as stop:
            code = stop.code
    return Ran(code, out.getvalue(), err.getvalue())


def plumb(repo: Path, *args: str, text: str | None = None) -> str:
    """Git with text on its standard input, in bytes: a text pipe on Windows would add "\\r"."""
    done = subprocess.run(["git", "-c", "user.name=sam", "-c", "user.email=sam@example.com", "-C", str(repo), *args],
                          input=None if text is None else text.encode("utf-8"), capture_output=True)
    if done.returncode:
        raise RuntimeError(f"git {' '.join(args)}: {done.stderr.decode('utf-8', 'replace')}")
    return done.stdout.decode("utf-8").strip()


def number_commit(repo: Path, number: int, parent: str | None = None) -> str:
    """A reservation as the counter keeps it: one file, `number`; on no ref yet."""
    blob = plumb(repo, "hash-object", "-w", "--stdin", text=f"{number}\n")
    tree = plumb(repo, "mktree", text=f"100644 blob {blob}\tnumber\n")
    return plumb(repo, "commit-tree", tree, *(["-p", parent] if parent else []), "-m", f"number {number}",
                 "-m", f"token {number:032x}")


def set_counter(brain: Brain, number: int) -> str:
    """The counter of sam for 2026 on the memory's bare remote stands at `number`; its commit."""
    remote = brain.tmp / "memory.git"
    commit = number_commit(remote, number)
    git(remote, "update-ref", COUNTER, commit)
    return commit


def files(folder: Path) -> dict[str, bytes]:
    """Every file below the folder, outside Git's own."""
    return {path.relative_to(folder).as_posix(): path.read_bytes() for path in sorted(folder.rglob("*"))
            if path.is_file() and not any(part.endswith(".git") for part in path.relative_to(folder).parts)}


def claims(brain: Brain) -> list[str]:
    """The numbers claimed on this computer, in the shared checkout."""
    return sorted(path.name for path in (brain.store / ".claims").glob("TASK-*"))


def claimed_only(tid: str, why: str) -> str:
    """M01, for a memory that another computer may share."""
    return f"number: {tid} is claimed on this computer only ({why}).{REPAIR}{tid}"


class NextIdTest(unittest.TestCase):
    """The record 0007 is on origin, and the counter stands at 7."""

    def setUp(self) -> None:
        self.brain = Brain()
        self.addCleanup(self.brain.close)
        self.brain.add("open", "TASK-sam-2026-0007-order-seeds", record("TASK-sam-2026-0007", "Order seeds", "ready"))
        self.brain.publish()
        self.root, self.memory = self.brain.root, self.brain.root / "memory"
        self.tip = set_counter(self.brain, 7)

    def run_here(self, *argv: str) -> Ran:
        return run(*argv, cwd=self.root)

    def see_counter(self) -> None:
        """This computer has read the counter: its mirror stands where the counter stands."""
        git(self.memory, "fetch", "-q", "origin", f"+{COUNTER}:{MIRROR}")

    # ------------------------------------------------ T18: next-id reserves

    def test_t18_next_id_reserves_one_number_after_the_other(self):
        """T18, E18."""
        first = self.run_here("next-id", "--year", "2026")
        second = self.run_here("next-id", "--year", "2026")
        self.assertEqual(self.brain.counter("sam", 2026), [9, 8, 7])
        self.assertEqual([first, second], [Ran(0, "TASK-sam-2026-0008\n", ""), Ran(0, "TASK-sam-2026-0009\n", "")])
        self.assertEqual(claims(self.brain), ["TASK-sam-2026-0008", "TASK-sam-2026-0009"])

    def test_t18_json_says_how_often_another_computer_was_first(self):
        """T18, E18: with --json, `lost` counts the pushes another computer won. Its commit for 8 is put
        on the counter by the remote's hook while our push for 8 is being handled."""
        plain = self.run_here("--json", "next-id", "--year", "2026")
        self.assertEqual((plain.code, plain.out[:1]), (0, "{"), plain.out + plain.err)
        self.assertEqual(json.loads(plain.out), {"id": "TASK-sam-2026-0008", "reserved": True, "lost": 0, "notes": []})
        remote = self.brain.tmp / "memory.git"
        other = number_commit(remote, 9, git(remote, "rev-parse", COUNTER).strip())
        self.brain.hook(f"unset GIT_QUARANTINE_PATH\ngit update-ref {COUNTER} {other}")
        beaten = self.run_here("--json", "next-id", "--year", "2026")
        self.assertEqual(json.loads(beaten.out), {"id": "TASK-sam-2026-0010", "reserved": True, "lost": 1, "notes": []})
        self.assertEqual(self.brain.counter("sam", 2026), [10, 9, 8, 7])

    def test_t18_another_name_has_a_counter_of_its_own(self):
        """T18, E18: --author keeps a sequence for that name; sam's counter does not move."""
        ran = self.run_here("next-id", "--year", "2026", "--author", "trial-counter")
        self.assertEqual(self.brain.counter("trial-counter", 2026), [1])
        self.assertEqual(ran, Ran(0, "TASK-trial-counter-2026-0001\n", ""))
        self.assertEqual(self.brain.counter("sam", 2026), [7])

    def test_t18_the_year_is_the_year_on_the_owners_clock(self):
        """T18, E18: without --year the year is that of a record made now (C5), not the machine's date."""
        with mock.patch("task_write.owner_now", return_value=("2031-01-01T00:10:00+10:00", None)):
            ran = self.run_here("next-id")
        self.assertEqual(ran, Ran(0, "TASK-sam-2031-0001\n", ""))
        self.assertEqual(self.brain.counter("sam", 2031), [1])

    # ------------------------------------------------ T19: --look

    def look(self) -> tuple[Ran, str]:
        """`next-id --look`, and every Git call it made, its helpers' too, as Git itself traces them."""
        trace = self.brain.tmp / "trace.txt"
        with mock.patch.dict(os.environ, {"GIT_TRACE": str(trace)}):
            ran = self.run_here("next-id", "--year", "2026", "--look")
        return ran, trace.read_text(encoding="utf-8", errors="replace") if trace.is_file() else ""

    def assert_only_looked(self, ran: Ran, trace: str, tid: str) -> None:
        self.assertEqual(ran, Ran(0, f"{tid} (not reserved: what the next task would take, as far as this copy "
                                     "knows; next-id without --look reserves it)\n", ""))
        self.assertIn("built-in: git ", trace, "the mirror was not read with Git, or the trace recorded nothing")
        self.assertNotRegex(trace, r"built-in: git (?:clone|fetch|ls-remote|pull|push)\b")

    def test_t19_look_reserves_nothing_and_asks_no_remote(self):
        """T19, E19."""
        self.see_counter()
        before = files(self.brain.tmp)
        for _ in range(2):
            self.assert_only_looked(*self.look(), "TASK-sam-2026-0008")
            (self.brain.tmp / "trace.txt").unlink()
        self.assertEqual(files(self.brain.tmp), before)          # no claim, not even the claims folder
        self.assertEqual(self.brain.counter("sam", 2026), [7])
        shown = self.run_here("--json", "next-id", "--year", "2026", "--look")
        answer = json.loads(shown.out)
        self.assertEqual((answer["id"], answer["reserved"]), ("TASK-sam-2026-0008", False))

    def test_t19_look_with_a_remote_that_never_answers(self):
        """T19, E20: what this copy knows is the mirror too, which is ahead of the records here."""
        set_counter(self.brain, 11)
        self.see_counter()
        with socket.create_server(("127.0.0.1", 0)) as silent:
            git(self.memory, "remote", "set-url", "origin", f"http://127.0.0.1:{silent.getsockname()[1]}/memory.git")
            start = time.monotonic()
            self.assert_only_looked(*self.look(), "TASK-sam-2026-0012")
            self.assertLess(time.monotonic() - start, 15)        # a person sees less than 5 s
            silent.settimeout(0.2)
            with self.assertRaises(TimeoutError, msg="the remote was asked"):
                silent.accept()

    # ------------------------------------------------ T20: --offline, and what is refused

    def test_t20_offline_claims_on_this_computer_and_a_wrong_year_takes_nothing(self):
        """T20, E21."""
        ran = self.run_here("--offline", "next-id", "--year", "2026")
        self.assertEqual(ran, Ran(0, "TASK-sam-2026-0008\n",
                                  claimed_only("TASK-sam-2026-0008", "--offline was given") + "\n"))
        wrong = self.run_here("next-id", "--year", "26")
        self.assertEqual((wrong.code, wrong.out), (1, "ERROR: year 26 is not four digits\n"))
        self.assertEqual(claims(self.brain), ["TASK-sam-2026-0008"])
        self.assertEqual(self.brain.counter("sam", 2026), [7])

    def test_t20_offline_in_json(self):
        """T20, E21: the same answer for a program."""
        ran = self.run_here("--json", "--offline", "next-id", "--year", "2026")
        self.assertEqual((ran.code, ran.out[:1]), (0, "{"), ran.out + ran.err)
        self.assertEqual(json.loads(ran.out), {
            "id": "TASK-sam-2026-0008", "reserved": False, "lost": 0,
            "notes": [claimed_only("TASK-sam-2026-0008", "--offline was given")]})
        self.assertEqual(self.brain.counter("sam", 2026), [7])

    def test_t20_after_9999_there_is_no_number(self):
        """T20, E26: with the remote, without it, and when only looking."""
        last = self.brain.store / ".claims" / "TASK-sam-2026-9999"
        last.parent.mkdir()
        last.touch()
        for argv in (("next-id",), ("--offline", "next-id"), ("next-id", "--look")):
            with self.subTest(argv):
                ran = self.run_here(*argv, "--year", "2026")
                self.assertEqual((ran.code, ran.out),
                                 (1, "ERROR: the numbers of sam for 2026 end at 9999; no record was written\n"))
                self.assertEqual(claims(self.brain), ["TASK-sam-2026-9999"])
                self.assertEqual(self.brain.counter("sam", 2026), [7])

    def test_t20_the_help_says_what_offline_means_for_a_number(self):
        """T20, C6: the help of --offline."""
        self.assertIn("ask no remote: write a repository store without fetching it, and claim a task number on this "
                      "computer only; only after the owner agrees", " ".join(self.run_here("--help").out.split()))


class NoRepositoryTest(unittest.TestCase):
    def test_t20_a_memory_no_computer_shares_has_nothing_to_repair(self):
        """T20, E21: in a memory that is no Git repository M01 ends after its reason, with --offline too."""
        brain = Brain()
        self.addCleanup(brain.close)
        for number, argv, why in ((1, (), "/memory/ is not a Git repository of its own"),
                                  (2, ("--offline",), "--offline was given")):
            with self.subTest(why):
                tid = f"TASK-sam-2026-{number:04d}"
                self.assertEqual(run(*argv, "next-id", "--year", "2026", cwd=brain.root),
                                 Ran(0, f"{tid}\n", f"number: {tid} is claimed on this computer only ({why}).\n"))


if __name__ == "__main__":
    unittest.main()
