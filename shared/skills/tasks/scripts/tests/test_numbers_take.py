"""`task_numbers.take`: one number, reserved on the memory's remote, or claimed on this computer with the reason.

    python -m unittest discover -s shared/skills/tasks/scripts/tests -p "test_numbers_take.py"

Each test checks the `Taken`, the claims folder and the counter's chain on the bare remote; none goes through
`create` or `tasks.py`. Computer A is the shared checkout, computer B a second clone. Processes that are
killed are real ones. The helpers, and how `task_remote.ask` is steered, are in test_numbers_remote.py. T
numbers are those of the card's Tests table.
"""
from __future__ import annotations

import os
import re
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

import test_numbers_remote as remote
from brainfix import SCRIPTS, SESSION, git, record
from test_numbers_remote import (NOBODY, W1, W5, YEAR, asks, away, counter_commit, is_branch_fetch, is_counter_fetch,
                                 is_push, no_answer, plumb, pushed, ref, rejected, tid, untouched)

import task_counter  # noqa: E402
import task_numbers  # noqa: E402
import task_stores  # noqa: E402

if str(SESSION.parent) not in sys.path:
    sys.path.append(str(SESSION.parent))
import session  # noqa: E402

W3 = "the memory has no remote named origin"
W4 = "/memory/ is not a Git repository of its own"
W7 = "git failed here: "
W8 = "the time ran out before a number could be reserved on the memory's remote"
M05 = "number: the turn on this computer did not come free in 1 s; the number was taken without it"
KILLED = 9
# Takes the turn, says so, and keeps it until it is killed.
HOLDER = """import sys, time
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import task_numbers
with task_numbers.turn(Path(sys.argv[2]), 10) as had:
    print("held" if had else "missed", flush=True)
    time.sleep(600)
"""
# Takes a number and ends, as a killed process does, right after the call that argv[3] names.
DIES = """import os, sys
from pathlib import Path
sys.path.insert(0, sys.argv[1])
import task_numbers, task_remote
ask, claim = task_remote.ask, task_numbers.claim_number
def dying_ask(folder, *args, **kw):
    answer = ask(folder, *args, **kw)
    if sys.argv[3] == "push" and "push" in args:
        os._exit(9)
    if sys.argv[3] == "read" and any("refs/heads/main" in a for a in args):
        os._exit(9)
    return answer
def dying_claim(*args):
    claim(*args)
    if sys.argv[3] == "claim":
        os._exit(9)
task_remote.ask, task_numbers.claim_number = dying_ask, dying_claim
print(task_numbers.take(Path(sys.argv[2]), "sam", 2026))
"""


def m03(repository: str, year: int = YEAR) -> str:
    return (f"number: {repository} is not checked out here; its numbers were not counted for the start of the "
            f"{year} counter")


def m04(repository: str, why: str, year: int = YEAR) -> str:
    """A pattern; `why` is one too."""
    return (rf"\Anumber: {repository} could not be read from its remote \({why}\); for the start of the {year} "
            r"counter, what this computer holds of it was counted\Z")


def m07(year: int = YEAR) -> str:
    return (f"number: the counter for {year} was missing on the memory's remote. It is made again from origin's "
            "records and from what each computer knows, so a number reserved on another computer and not yet pushed "
            "may be given twice; the preflight finds that, and tasks.py renumber repairs it")


class TakeCase(remote.Case):
    def elsewhere(self, bare: Path, folder: str, *stems: str) -> None:
        """Another computer pushes these records, one commit each, to `bare`."""
        clone = Path(tempfile.mkdtemp(prefix="elsewhere-", dir=self.brain.tmp))
        git(clone, "clone", "-q", str(bare), ".")
        for stem in stems:
            self.brain.add("open", stem, record(stem[:18], "Something else", "ready"), store=clone / folder)
            git(clone, "add", "-A")
            git(clone, "commit", "-q", "-m", stem)
        git(clone, "push", "-q", "origin", "HEAD:main")

    def register(self, name: str) -> None:
        self.brain.node(f"/memory/projects/{name}", name, repo_url=f"https://remote.example/{name}.git",
                        default_branch="main")

    def project(self, name: str, *elsewhere: str) -> Path:
        """A registered project with a checkout here; `elsewhere` are records pushed since it was cloned."""
        self.register(name)
        checkout = self.brain.checkout(name)
        if elsewhere:
            self.elsewhere(self.brain.tmp / "origins" / f"{name}.git", "brain/tasks", *elsewhere)
        return checkout

    def hold_turn(self) -> subprocess.Popen:
        """A live process that has the turn of the shared claims folder."""
        claims = self.brain.store / ".claims"
        claims.mkdir(exist_ok=True)
        holder = subprocess.Popen([sys.executable, "-c", HOLDER, str(SCRIPTS), str(claims)], text=True,
                                  stdout=subprocess.PIPE, stderr=subprocess.STDOUT)
        self.addCleanup(self.end, holder)
        self.assertEqual(holder.stdout.readline().strip(), "held")
        return holder

    @staticmethod
    def end(process: subprocess.Popen) -> None:
        process.kill()
        process.communicate()

    def dies_after(self, call: str, root: Path | None = None) -> None:
        done = subprocess.run([sys.executable, "-c", DIES, str(SCRIPTS), str(root or self.root), call],
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, KILLED, done.stdout + done.stderr)


class InTurnTest(TakeCase):
    def test_t01_two_computers_one_after_the_other(self):
        """T1, E1: B has fetched nothing and still gets the next number."""
        self.stand(7)
        second = self.brain.second_computer()
        self.assert_reserved(self.take(), 8)
        self.assert_reserved(self.take(second), 9)
        self.assertEqual(self.brain.counter("sam", YEAR), [9, 8, 7])
        self.assertEqual((self.claims(), self.claims(second)), ([tid(8)], [tid(9)]))

    def test_t02_the_first_number_of_a_year(self):
        """T2, E2: one commit without a parent, last year's counter as it was, and no word (so no M07)
        about a counter that was never made."""
        self.stand(7)
        self.project("example-app")
        self.assert_reserved(self.take(year=2027), 1, year=2027)
        self.assertEqual((self.brain.counter("sam", 2027), self.brain.counter("sam", YEAR)), ([1], [7]))
        self.assertEqual(len(plumb(self.remote, "rev-list", "--parents", ref(2027)).split()), 1)

    def test_t54_a_memory_whose_origin_has_no_branch_yet(self):
        """T54, E2: no branch holds no numbers, and nothing is said about it."""
        plumb(self.remote, "update-ref", "-d", "refs/heads/main")
        git(self.memory, "update-ref", "-d", "refs/remotes/origin/main")
        self.assert_reserved(self.take(), 8)
        self.assertEqual(self.brain.counter("sam", YEAR), [8])

    def test_t15_a_copy_on_the_old_code_claims_in_between(self):
        """T15, E15: 8 stays on the counter as a gap; the next number is reserved and given."""
        self.stand(7)
        done = []

        def old_code(_folder, args, run):
            answer = run()
            if is_push(args) and not done:
                done.append(args)
                (self.brain.store / ".claims" / tid(8)).touch()
            return answer
        with asks(old_code):
            self.assert_reserved(self.take(), 9)
        self.assertEqual(self.brain.counter("sam", YEAR), [9, 8, 7])
        self.assertEqual(self.claims(), [tid(8), tid(9)])

    def test_t21_killed_after_the_push_and_after_the_claim(self):
        """T21, E22: each leaves a gap; no number is given twice."""
        self.stand(7)
        self.dies_after("push")
        self.assertEqual((self.brain.counter("sam", YEAR), self.claims()), ([8, 7], []))
        self.dies_after("claim")
        self.assertEqual((self.brain.counter("sam", YEAR), self.claims()), ([9, 8, 7], [tid(9)]))
        self.assert_reserved(self.take(), 10)

    def test_t25_the_numbers_are_used_up(self):
        """T25, E26: M23 before anything is pushed or claimed."""
        self.stand(7)
        claims = self.brain.store / ".claims"
        claims.mkdir()
        (claims / tid(9999)).touch()
        for offline in (False, True):
            with self.subTest(offline=offline):
                with asks() as calls, self.assertRaises(ValueError) as caught:
                    self.take(offline=offline)
                self.assertEqual(str(caught.exception),
                                 f"the numbers of sam for {YEAR} end at 9999; no record was written")
                self.assertEqual((pushed(calls), self.claims()), ([], [tid(9999)]))
        self.assertEqual(self.brain.counter("sam", YEAR), [7])


class FallbackTest(TakeCase):
    def test_t04_nothing_listens(self):
        """T4, E4: W1, and the claim of a session copy lies in the shared checkout."""
        self.stand(7)
        self.see(self.memory)
        alpha = self.brain.session_copy("alpha")
        self.origin(NOBODY)
        began = time.monotonic()
        taken = self.take(alpha)
        self.assertLess(time.monotonic() - began, 20)
        self.assert_local(taken, 8, W1)
        self.assertEqual((self.claims(), self.claims(alpha)), ([tid(8)], []))

    def test_t04_no_origin(self):
        """T4: W3, without the sentence about a second computer, also when --offline hides the reason."""
        git(self.memory, "remote", "remove", "origin")
        self.assert_local(self.take(), 8, W3 + ")", short=True)
        self.assert_local(self.take(offline=True), 9, W5 + ")", short=True)

    def test_t04_a_memory_without_git_inside_a_repository_that_has_a_remote(self):
        """T4: W4, and the repository around the memory is neither asked nor written to."""
        os.rename(self.memory / ".git", self.brain.tmp / "memory-git-moved-away")
        self.assert_local(self.take(), 8, W4 + ")", short=True)
        for around in (self.brain.tmp / "mechanics.git", self.root):
            self.assertEqual(git(around, "for-each-ref", "refs/brain", "refs/brain-seen"), "")

    def test_t04_git_is_missing(self):
        """T4: W7, with the second sentence of M01, because the memory has a remote."""
        self.stand(7)
        nowhere = self.brain.tmp / "no-programs-here"
        nowhere.mkdir()
        with mock.patch.dict(os.environ, PATH=str(nowhere)):
            taken = self.take()
        self.assert_local(taken, 8, W7 + "git is not installed)")
        self.assertEqual(self.brain.counter("sam", YEAR), [7])

    def test_t07_the_answer_is_lost_and_so_is_the_remote(self):
        """T7, E7: the same number, because it is ours; once the remote is back, the next one."""
        self.stand(7)

        def gone_after_the_push(_folder, args, run):
            if is_push(args):
                pushes.append(run())
                return away()
            return away() if pushes else run()
        pushes = []
        with asks(gone_after_the_push):
            taken = self.take()
        self.assert_local(taken, 8, W1 + remote.AWAY + ")")
        self.assertEqual(self.brain.counter("sam", YEAR), [8, 7])
        self.assert_reserved(self.take(), 9)

    def test_t07_a_refused_push_and_no_second_look_do_not_keep_the_number(self):
        """T7, E7: with flag `!` somebody may have 8, so this computer claims a higher one."""
        self.stand(7)

        def refused_then_gone(_folder, args, run):
            if is_push(args):
                pushes.append(args)
                return rejected(args)
            return away() if pushes else run()
        pushes = []
        with asks(refused_then_gone):
            taken = self.take()
        self.assert_local(taken, 9, W1 + remote.AWAY + ")")
        self.assert_reserved(self.take(), 10)

    def test_t07_without_the_first_read_nothing_is_pushed(self):
        """T7, E7: the fetch of the counter fails."""
        self.stand(7)
        with asks(lambda _folder, args, run: away() if is_counter_fetch(args) else run()) as calls:
            taken = self.take()
        self.assert_local(taken, 8, W1 + remote.AWAY + ")")
        self.assertEqual((pushed(calls), self.brain.counter("sam", YEAR)), ([], [7]))


class SharedCheckoutTest(TakeCase):
    def test_t14_the_shared_checkout_cannot_be_made_out(self):
        """T14, E14: M02 alone when the number is reserved, M01 and M02 when it is not."""
        self.stand(7)
        alpha = self.brain.session_copy("alpha")
        own, shared = alpha / "memory" / "tasks" / ".claims", self.brain.store / ".claims"
        self.assertEqual(task_numbers.claims_place(self.root), (shared, None))
        folder, reason = task_numbers.claims_place(alpha)
        self.assertEqual((folder.resolve(), reason), (shared.resolve(), None))
        answers = ({"return_value": alpha}, {"return_value": None}, {"side_effect": FileNotFoundError("git")})

        def m02(taken) -> str:
            return (f"number: the shared checkout could not be made out ({reason}): {taken.id} is claimed in this "
                    f"copy's own folder, {own}, which no other copy sees and which goes when this copy is removed"
                    ).replace("\\", "/")
        for number, answer in enumerate(answers, 8):
            with self.subTest(answer), mock.patch.object(session, "shared_root", **answer):
                folder, reason = task_numbers.claims_place(alpha)
                self.assertEqual(folder, own)
                self.assertTrue(reason)
                taken = self.take(alpha)
                self.assertEqual((taken.id, taken.reserved), (tid(number), True))
                self.assertEqual([n.replace("\\", "/") for n in taken.notes], [m02(taken)])
        self.origin(NOBODY)
        with mock.patch.object(session, "shared_root", return_value=alpha):
            folder, reason = task_numbers.claims_place(alpha)
            taken = self.take(alpha)
        rest = [n for n in taken.notes if " is claimed in this copy's own folder" in n]
        self.assertEqual([n.replace("\\", "/") for n in rest], [m02(taken)])
        self.assert_local(taken, 11, W1, others=rest)
        self.assertEqual((self.claims(alpha), self.claims()), ([tid(n) for n in range(8, 12)], []))

    def test_t14_a_claims_folder_that_cannot_be_written(self):
        """T14, E14: the system's error comes before anything is reserved."""
        self.stand(7)
        (self.brain.store / ".claims").write_text("a file in the folder's place", encoding="utf-8")
        with asks() as calls, self.assertRaises(OSError):
            self.take()
        self.assertEqual((pushed(calls), self.brain.counter("sam", YEAR)), ([], [7]))


class TurnTest(TakeCase):
    def test_t10_the_holder_was_killed(self):
        """T10, E10: the system has freed the turn, though its file is still there."""
        self.stand(7)
        holder = self.hold_turn()
        holder.kill()
        holder.wait()
        self.assertTrue((self.brain.store / ".claims" / ".turn").is_file())
        self.assert_reserved(self.take(), 8)

    def test_t11_a_live_holder(self):
        """T11, E11: the wait ends, M05 says so, and the number is reserved all the same."""
        self.stand(7)
        self.limits(TURN_WAIT=1)
        holder = self.hold_turn()
        began = time.monotonic()
        taken = self.take()
        self.assertGreaterEqual(time.monotonic() - began, 1)
        self.assertIsNone(holder.poll())
        self.assert_reserved(taken, 8, [M05])

    def test_t12_the_number_keeps_being_taken(self):
        """T12, E12: M21 with its count, soon after the limit, and no claim here instead. The pushes are
        answered here, so that none outlasts PUSH_ROOM on a busy computer; T8 has the real refusal."""
        tips = [self.stand(7)]
        for number in range(8, 60):
            tips.append(counter_commit(self.remote, f"{number}\n", tips[-1]))
        loose = self.remote / ref()
        self.assertTrue(loose.is_file())
        self.limits(TAKE_LIMIT=12, PUSH_ROOM=6)
        overtaken = []

        def overtake(_folder, args, run):
            if is_push(args):
                overtaken.append(args)
                loose.write_bytes(tips[len(overtaken)].encode() + b"\n")
                return rejected(args)
            return run(limit=30) if is_counter_fetch(args) else run()
        began = time.monotonic()
        with asks(overtake), self.assertRaises(task_counter.CounterError) as caught:
            self.take()
        self.assertLess(time.monotonic() - began, 15)
        said = re.fullmatch(r"no number could be reserved in 12 s: other reservations took the next one (\d+) times; "
                            r"no record was written; run the command again", str(caught.exception))
        self.assertTrue(said, caught.exception)
        self.assertEqual(int(said[1]), len(overtaken))
        self.assertGreaterEqual(len(overtaken), 1)
        self.assertEqual(self.claims(), [])

    def test_t46_a_silent_project_with_time_enough(self):
        """T46, E46: the turn waited for and a project that says nothing still leave room for the push."""
        self.origin(f"{self.serve().url}/silent/example-app.git", self.project("example-app"))
        self.limits(TURN_WAIT=1, TAKE_LIMIT=14, PUSH_ROOM=5, LOCAL_ROOM=3)
        self.hold_turn()
        taken = self.take()
        self.assertEqual((taken.id, taken.reserved, len(taken.notes)), (tid(8), True, 2), taken.notes)
        self.assertIn(M05, taken.notes)
        self.assertRegex(next(n for n in taken.notes if n != M05), m04("example-app", r"no answer in [\d.]+ s"))

    def test_t46_no_time_for_a_push(self):
        """T46, E46: nobody took the number, so it is W8 and never M21."""
        self.stand(7)
        self.origin(f"{self.serve().url}/silent/example-app.git", self.project("example-app"))
        self.limits(TURN_WAIT=1, TAKE_LIMIT=3, PUSH_ROOM=2.5)
        self.hold_turn()
        with asks() as calls:
            taken = self.take()
        self.assert_local(taken, 8, W8 + ")", others=[M05])
        self.assertEqual((pushed(calls), self.brain.counter("sam", YEAR)), ([], [7]))


class FirstCounterTest(TakeCase):
    """No counter yet: the start is read from origin."""

    def test_t03_a_project_far_behind_its_remote(self):
        """T3, E3: the remote's 0031 counts, whatever years its name holds; the folder is not touched."""
        self.brain.add("open", f"{tid(20)}-sow-the-beans", record(tid(20), "Sow the beans", "ready"))
        checkout = self.project("example-app", f"{tid(30)}-count-the-pots",
                                f"{tid(31)}-file-the-2026-2027-return")
        before = untouched(checkout)
        self.assert_reserved(self.take(), 32)
        self.assertEqual(untouched(checkout), before)
        self.assertEqual(self.brain.counter("sam", YEAR), [32])

    def test_t16_a_project_that_cannot_be_reached(self):
        """T16, E16: its branch as last fetched counts, M04 says so once, and the counter is made."""
        checkout = self.project("example-app", f"{tid(31)}-count-the-pots")
        git(checkout, "fetch", "-q", "origin")
        self.origin(NOBODY, checkout)
        taken = self.take()
        self.assertEqual((taken.id, taken.reserved, len(taken.notes)), (tid(32), True, 1), taken.notes)
        self.assertRegex(taken.notes[0], m04("example-app", ".+"))
        self.assert_reserved(self.take(), 33)
        self.assertEqual(self.brain.counter("sam", YEAR), [33, 32])

    def unreadable_projects(self, in_folder: int, on_branch: int) -> None:
        server = self.serve()
        refused = self.project("example-app", f"{tid(30)}-count-the-pots")
        git(refused, "fetch", "-q", "origin")
        self.origin(f"{server.url}/missing/example-app.git", refused)

        self.register("old-app")                      # a folder without .git, inside a repository with a remote
        (self.brain.repos / "old-app" / "brain").mkdir(parents=True)
        git(self.brain.repos, "init", "-q")
        git(self.brain.repos, "remote", "add", "origin", f"{server.url}/ok/around.git")

        other = self.project("other-app", f"{tid(on_branch)}-oil-the-hinge")
        git(other, "fetch", "-q", "origin")
        self.brain.add("open", f"{tid(in_folder)}-mend-the-gate", record(tid(in_folder), "Mend the gate", "ready"),
                       store=other / "brain" / "tasks")
        (other / "brain" / "JOINING.md").write_text(
            "<<<<<<< HEAD\n---\nid: joining\n=======\n---\nid: joined\n>>>>>>> main\n---\n", encoding="utf-8")
        problem = next(p.problem for p in task_stores.pointers(self.root) if p.repository == "other-app")
        self.assertTrue(problem)

        self.register("another-app")
        taken = self.take()
        self.assertEqual((taken.id, taken.reserved, len(taken.notes)), (tid(32), True, 4), taken.notes)
        notes = {name: next((n for n in taken.notes if n.startswith(f"number: {name} ")), "")
                 for name in ("another-app", "example-app", "old-app", "other-app")}
        self.assertEqual(notes["another-app"], m03("another-app"))
        self.assertRegex(notes["example-app"], m04("example-app", ".*not found.*"))
        self.assertRegex(notes["old-app"], m04("old-app", "it is no Git repository"))
        self.assertRegex(notes["other-app"], m04("other-app", re.escape(problem)))
        self.assertEqual(self.brain.counter("sam", YEAR), [32])
        self.assertEqual([p for p in server.paths if "around" in p], [])

    def test_t17_unreadable_projects_the_higher_number_in_the_folder(self):
        """T17, E17: 0031 lies in the folder whose JOINING.md cannot be read, 0029 on its branch."""
        self.unreadable_projects(in_folder=31, on_branch=29)

    def test_t17_unreadable_projects_the_higher_number_on_the_branch(self):
        """T17, E17: the other way round."""
        self.unreadable_projects(in_folder=29, on_branch=31)

    def test_t50_another_computer_makes_the_counter_meanwhile(self):
        """T50, E50: A found no counter and waits for a slow project; B makes it; A takes the next number.
        The year is 2027, of which there is no record."""
        second = self.brain.second_computer()
        self.project("example-app")
        b = []

        def slow_project(folder, args, run):
            if is_branch_fetch(args) and folder.name == "example-app" and not b:
                b.append(None)
                b[0] = self.take(second, 2027)
            return run()
        with asks(slow_project):
            a = self.take(year=2027)
        self.assert_reserved(b[0], 1, year=2027)
        self.assert_reserved(a, 2, lost=1, year=2027)
        self.assertEqual(self.brain.counter("sam", 2027), [2, 1])


class ClaimedElsewhereTest(TakeCase):
    """T49, E49: A claimed 0008 without the remote and has pushed its record; B has fetched it, not merged."""

    def test_t49_the_record_is_in_the_memory(self):
        self.stand(7)
        self.elsewhere(self.remote, "tasks", f"{tid(8)}-file-the-2026-2027-return")
        git(self.memory, "fetch", "-q", "origin")
        self.assert_reserved(self.take(), 9)

    def test_t49_the_record_is_in_a_project(self):
        self.stand(7)
        checkout = self.project("example-app", f"{tid(8)}-file-the-2026-2027-return")
        git(checkout, "fetch", "-q", "origin")
        self.assert_reserved(self.take(), 9)


class ClaimIdTest(TakeCase):
    """C4: `claim_id` never claims `above` or lower, and tries `first` only when it is above `above`."""

    def claimed(self) -> list[str]:
        folder = task_numbers.claims_folder(self.root)
        return sorted(p.name for p in folder.iterdir()) if folder.is_dir() else []

    def test_first_no_higher_than_above_is_passed_over(self):
        self.assertEqual(task_numbers.claim_id(self.root, "sam", YEAR, above=8, first=8), tid(9))
        self.assertNotIn(tid(8), self.claimed())

    def test_first_above_above_is_claimed(self):
        self.assertEqual(task_numbers.claim_id(self.root, "sam", YEAR, above=7, first=8), tid(8))
        self.assertIn(tid(8), self.claimed())


class LostCounterTest(TakeCase):
    """T45, E45: the counter stood at 20 and is gone. B saw it at 7; the memory's origin has records to 0020
    that neither computer has fetched; C (the shared checkout) never saw the counter."""

    def setUp(self) -> None:
        super().setUp()
        self.stand(7)
        self.b, self.c = self.brain.second_computer(), self.root
        self.see(self.b / "memory")
        self.elsewhere(self.remote, "tasks", f"{tid(20)}-sow-the-beans")
        plumb(self.remote, "update-ref", "-d", ref())
        self.brain.hook("cat >> moves.log", "post-receive")

    def moves(self) -> list[int]:
        """Every number the counter has stood at since, as the remote logged it."""
        lines = [line.split() for line in (self.remote / "moves.log").read_text(encoding="utf-8").splitlines()]
        return [int(plumb(self.remote, "cat-file", "blob", f"{new}:number"))
                for _old, new, name in lines if name == ref()]

    def test_t45_c_makes_the_counter_while_b_still_reads(self):
        c = []

        def meanwhile(folder, args, run):
            if is_branch_fetch(args) and self.b in folder.parents and not c:
                c.append(None)
                c[0] = self.take(self.c)
            return run()
        with asks(meanwhile):
            b = self.take(self.b)
        self.assert_reserved(c[0], 21)
        self.assert_reserved(b, 22, [m07()], lost=1)
        self.assertEqual(self.moves(), [21, 22])

    def test_t45_b_is_killed_while_it_reads(self):
        self.dies_after("read", self.b)
        self.assertEqual(self.brain.counter("sam", YEAR), [])
        self.assert_reserved(self.take(self.c), 21)
        self.assertEqual(self.moves(), [21])

    def test_t45_the_reply_to_the_push_that_makes_it_again_is_lost(self):
        def lose(_folder, args, run):
            answer = run()
            return no_answer() if is_push(args) else answer
        with asks(lose) as calls:
            self.assert_reserved(self.take(self.b), 21, [m07()])
        self.assertEqual((len(pushed(calls)), self.moves()), (1, [21]))


class GoneBeforeThePushTest(TakeCase):
    """T53, E45 (the window): the fetch sees the counter at 7, and the ref goes before the push of 8. This
    computer's records and claims end at 7; origin holds records to 0020 that it has not fetched."""

    def setUp(self) -> None:
        super().setUp()
        self.stand(7)
        self.elsewhere(self.remote, "tasks", f"{tid(20)}-sow-the-beans")

    def window(self, push=None, branch=None):
        """Remove the ref before the first push; `push` and `branch` answer that push, and the fetches of
        the memory's branch, in their own way."""
        removed = []

        def act(_folder, args, run):
            if is_push(args) and not removed:
                removed.append(args)
                plumb(self.remote, "update-ref", "-d", ref())
                return push(args, run) if push else run()
            return branch() if branch and is_branch_fetch(args) else run()
        return asks(act)

    def assert_next_is_above_the_records(self) -> None:
        """A computer that holds the records reserves 21 or more, and so mends a counter that is too low."""
        taken = self.take(self.brain.second_computer())
        self.assertTrue(taken.reserved, taken.notes)
        self.assertGreaterEqual(int(taken.id[-4:]), 21)

    def test_t53_the_start_is_read_and_the_number_moves_above_it(self):
        with self.window() as calls:
            self.assert_reserved(self.take(), 21, [m07()])
        self.assertEqual(len(pushed(calls)), 2)
        self.assertEqual(self.brain.counter("sam", YEAR), [21, 8, 7])        # the push of 8 made the ref again
        self.assert_next_is_above_the_records()

    def test_t53_the_start_cannot_be_read(self):
        with self.window(branch=away):
            taken = self.take()
        self.assert_local(taken, 9, W1 + remote.AWAY + ")", others=[m07()])
        self.assertEqual(self.brain.counter("sam", YEAR), [8, 7])
        self.assert_next_is_above_the_records()

    def test_t53_the_start_is_read_and_no_time_is_left(self):
        self.limits(TAKE_LIMIT=20, PUSH_ROOM=5, LOCAL_ROOM=1)
        real, began = task_numbers.origin_start, time.monotonic()

        def late(*args, **kw) -> int:
            number = real(*args, **kw)
            time.sleep(max(0.0, began + 16 - time.monotonic()))              # 4 s are left, a push needs 5
            return number
        with self.window() as calls, mock.patch.object(task_numbers, "origin_start", late):
            taken = self.take()
        self.assertEqual(len(pushed(calls)), 1)
        self.assert_local(taken, 21, W8 + ")", others=[m07()])
        self.assertEqual(self.brain.counter("sam", YEAR), [8, 7])
        self.assert_next_is_above_the_records()

    def test_t53_the_reply_to_that_push_is_lost(self):
        """Paper check, note 1: C3 says this is not handled. 8 is judged ours, and nothing is said."""
        def lose(_args, run):
            run()
            return no_answer()
        with self.window(push=lose) as calls:
            self.assert_reserved(self.take(), 8)
        self.assertEqual([c for c in calls if is_branch_fetch(c[1])], [])    # the start was not read
        self.assertEqual(self.brain.counter("sam", YEAR), [8, 7])

    def test_t53_that_push_is_refused_and_the_look_finds_no_ref(self):
        """Paper check, note 2: the row "gone" reads the start before it pushes again."""
        with self.window(push=lambda args, _run: rejected(args)):
            self.assert_reserved(self.take(), 21, [m07()])
        self.assertEqual(self.brain.counter("sam", YEAR), [21])


if __name__ == "__main__":
    unittest.main()
