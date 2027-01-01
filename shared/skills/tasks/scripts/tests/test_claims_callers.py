"""Whoever creates a task takes its number from the one place that gives numbers, and passes its notes on.

`task_new.create` and `task_migrate.apply_split` against real Git: a throwaway brain whose memory has a
bare remote in the test's own folder. What is checked is what a caller sees: the records written or not,
the lines `number:` in what was said, the claims, and the counter on the remote. How a number is taken is
tested in test_numbers_take.py and test_numbers_remote.py. Every name here is invented (SMART-RULE-0008).

Run from the brain root:
    python -m unittest discover -s shared/skills/tasks/scripts/tests -p "test_claims_callers.py"
"""

from __future__ import annotations

import ast
import re
import shutil
import subprocess
import time
import unittest
import uuid
from pathlib import Path
from unittest import mock

from brainfix import NOW, SCRIPTS, Brain, git, record

import task_migrate  # noqa: E402
import task_new  # noqa: E402
from task_migrate_lists import decide, load_cleared, write_list  # noqa: E402

GARDEN, SHED = "/memory/projects/garden", "/memory/projects/shed"
COUNTER = "refs/brain/task-numbers/sam/2026"
MIRROR = "refs/brain-seen/task-numbers/sam/2026"
AWAY = "http://127.0.0.1:9/memory.git"      # nothing listens there
AWAY_SECONDS = 30       # one refused fetch and the local work; its own limit, CALL_LIMIT, is 10 s
# Always overtaken: pushes begin in the first OVERTAKEN_LIMIT - OVERTAKEN_ROOM seconds, and each has the
# room to be answered, also on a busy computer; a push without an answer would not be "taken".
OVERTAKEN_LIMIT, OVERTAKEN_ROOM, OVERTAKEN_SECONDS = 12, 8, 36


def tid(number: int) -> str:
    return f"TASK-sam-2026-{number:04d}"


def notes(said: list[str]) -> list[str]:
    return [line for line in said if line.startswith("number:")]


def claimed_here(number: int) -> str:
    """M01 with W1 (C8) as a pattern; Git's own words for the reason are left open."""
    return ("^" + re.escape(f"number: {tid(number)} is claimed on this computer only (no number could be reserved on "
                            "the memory's remote: ") + r"\S.*"
            + re.escape("). Another computer may take the same number; a finish that stops on it is repaired with: "
                        f"python shared/skills/tasks/scripts/tasks.py renumber {tid(number)}") + "$")


@unittest.skipUnless(shutil.which("git"), "git is not installed")
class CallersTest(unittest.TestCase):
    """The record 0007 names two nodes and is on origin; the counter stands at 7."""

    def setUp(self) -> None:
        self.brain = Brain()
        self.addCleanup(self.brain.close)
        self.root, self.memory = self.brain.root, self.brain.root / "memory"
        self.remote = self.brain.tmp / "memory.git"
        self.brain.node(GARDEN, "Garden")
        self.brain.node(SHED, "Shed")
        self.brain.add("open", f"{tid(7)}-oil-the-hinges", record(tid(7), "Oil the hinges", "ready", refs=[GARDEN, SHED]))
        self.brain.publish()
        self.seven = self.commits(["7"])[0]
        git(self.remote, "update-ref", COUNTER, self.seven)

    # ------------------------------------------------ the remote, and what a caller leaves behind

    def commits(self, numbers: list[str], parent: str | None = None) -> list[str]:
        """Counter commits (C1) in the bare remote, one on top of the other, oldest first; no counter moves."""
        ref, stream = f"refs/prepared/{uuid.uuid4().hex}", []
        for n, number in enumerate(numbers, 1):
            message = f"number {number}\n\ntoken {uuid.uuid4().hex}\n"
            before = f":{n - 1}" if n > 1 else parent
            stream.append(f"commit {ref}\nmark :{n}\ncommitter brain task numbers <task-numbers@invalid> 1755501000 +0000\n"
                          f"data {len(message)}\n{message}" + (f"from {before}\n" if before else "")
                          + f"M 100644 inline number\ndata {len(number) + 1}\n{number}\n\n")
        subprocess.run(["git", "-C", str(self.remote), "fast-import", "--quiet"], input="".join(stream).encode("utf-8"),
                       check=True, capture_output=True)
        return git(self.remote, "rev-list", "--reverse", ref, *([f"^{parent}"] if parent else [])).split()

    def remote_away(self) -> None:
        """The memory's origin is an address where nothing listens; the mirror stands where the counter does."""
        git(self.memory, "fetch", "-q", "origin", f"+{COUNTER}:{MIRROR}")
        git(self.memory, "remote", "set-url", "origin", AWAY)

    def create(self, root: Path, title: str = "Water the ferns", **fields) -> tuple[list[str], list[str]]:
        """One call of `create`: the identifiers in the records it wrote, and its lines `number:`."""
        paths, said = task_new.create(root, title, now=NOW, **fields)
        ids = [re.search(r"^id: (\S+)$", path.read_text(encoding="utf-8"), re.M)[1] for path in paths]
        for path, written in zip(paths, ids):
            self.assertTrue(path.name.startswith(f"{written}-"), path.name)
        return ids, notes(said)

    def claims(self) -> list[str]:
        return sorted(path.name for path in (self.brain.store / ".claims").glob("TASK-*"))

    def files(self) -> dict[str, bytes]:
        """Every file of the memory but Git's own and the claims."""
        found = (path for path in self.memory.rglob("*") if path.is_file())
        return {path.relative_to(self.memory).as_posix(): path.read_bytes() for path in found
                if not {".git", ".claims"} & set(path.relative_to(self.memory).parts)}

    def cleared_split(self) -> Path:
        """A dry run's list of every record to split, each cleared by the owner."""
        listed, _ = write_list(self.root, "split", "all", task_migrate.split_items(self.root))
        decide(listed, all_="move")
        return listed

    def split(self, listed: Path) -> list[str]:
        return task_migrate.apply_split(
            self.root, load_cleared(listed, "split", "all", task_migrate.split_items(self.root)), NOW)

    # ------------------------------------------------ T22

    def test_t22_open_work_in_a_copy_is_untouched(self) -> None:
        """T22, E23: the number is reserved, and Git sees nothing in the copy but the record and STATE.md."""
        alpha = self.brain.session_copy("alpha")
        copy = alpha / "memory"
        (copy / "staged.md").write_text("staged\n", encoding="utf-8")
        git(copy, "add", "staged.md")
        with (copy / "projects" / "garden" / "README.md").open("a", encoding="utf-8") as readme:
            readme.write("\nThe beds are dug.\n")
        (copy / "loose.md").write_text("untracked\n", encoding="utf-8")
        index = Path(git(copy, "rev-parse", "--path-format=absolute", "--git-path", "index").strip())

        def status() -> set[str]:
            return set(git(copy, "status", "--porcelain", "--untracked-files=all").splitlines())

        def position() -> dict:
            refs = {where: [ref for ref in git(where, "for-each-ref", "--format=%(refname) %(objectname)").splitlines()
                            if not ref.startswith((COUNTER, "refs/brain-seen/"))] for where in (copy, self.remote)}
            return {"index": index.read_bytes(), "head": git(copy, "rev-parse", "HEAD"),
                    "branch": git(copy, "symbolic-ref", "HEAD"), "refs": refs, "moves": git(copy, "reflog", "--all")}

        open_work, before = status(), position()
        self.assertEqual(open_work, {"A  staged.md", " M projects/garden/README.md", "?? loose.md"})
        ids, _ = self.create(alpha)
        self.assertEqual(position(), before)
        self.assertEqual(status() - open_work, {f"?? tasks/inbox/{tid(8)}-water-the-ferns.md", "?? tasks/STATE.md"})
        self.assertEqual(open_work - status(), set())
        self.assertEqual(ids, [tid(8)])
        self.assertEqual(self.brain.counter("sam", 2026), [8, 7])        # and it was reserved all the same

    # ------------------------------------------------ T27

    def test_t27_every_part_has_its_own_reserved_number(self) -> None:
        """T27, E28: `create` for two nodes, then the split of a record that names both."""
        ids, said = self.create(self.root, projects=[GARDEN, SHED])
        self.assertEqual((ids, said), ([tid(8), tid(9)], []))
        self.assertEqual(self.brain.counter("sam", 2026), [9, 8, 7])
        said = self.split(self.cleared_split())
        self.assertEqual(notes(said), [])
        self.assertTrue([line for line in said if line.startswith(f"created {tid(10)}: ")], said)
        self.assertEqual(self.brain.counter("sam", 2026), [10, 9, 8, 7])
        self.assertEqual(self.claims(), [tid(8), tid(9), tid(10)])

    def test_t27_without_the_remote_every_part_has_its_note(self) -> None:
        """T27, E28: the same with the remote away; each number is named as claimed on this computer only."""
        self.remote_away()
        ids, said = self.create(self.root, projects=[GARDEN, SHED])
        self.assertEqual(ids, [tid(8), tid(9)])
        self.assertEqual(len(said), 2, said)
        self.assertRegex(said[0], claimed_here(8))
        self.assertRegex(said[1], claimed_here(9))
        said = self.split(self.cleared_split())
        self.assertTrue([line for line in said if line.startswith(f"created {tid(10)}: ")], said)
        self.assertEqual(len(notes(said)), 1, said)
        self.assertRegex(notes(said)[0], claimed_here(10))
        self.assertEqual(self.claims(), [tid(8), tid(9), tid(10)])
        self.assertEqual(self.brain.counter("sam", 2026), [7])

    # ------------------------------------------------ T48

    def test_t48_a_split_whose_second_reservation_fails_changes_nothing(self) -> None:
        """T48, E48: after the first reservation the counter's tip holds a word. Nothing is written, and the
        same list makes the split once the counter is mended."""
        self.brain.add("open", f"{tid(6)}-paint-the-door",
                       record(tid(6), "Paint the door", "ready", refs=[GARDEN, SHED]))
        listed = self.cleared_split()
        broken = self.commits(["eight"], self.seven)[0]
        self.brain.hook(f"git update-ref refs/prepared/first {COUNTER}\ngit update-ref {COUNTER} {broken}\n", "post-receive")
        before = self.files()
        with self.assertRaisesRegex(ValueError, rf'^the counter {COUNTER} cannot be read: its file "number" holds '
                                                r"\W?eight\W?; no record was written$"):
            self.split(listed)
        self.assertEqual(self.files(), before)
        (self.remote / "hooks" / "post-receive").unlink()
        git(self.remote, "update-ref", COUNTER, "refs/prepared/first")
        self.assertEqual(self.brain.counter("sam", 2026), [8, 7])        # the one that was reserved: a gap
        said = self.split(listed)
        self.assertEqual([line.split(":")[0] for line in said if line.startswith("created ")],
                         [f"created {tid(9)}", f"created {tid(10)}"])
        self.assertEqual(self.brain.counter("sam", 2026), [10, 9, 8, 7])

    # ------------------------------------------------ T52

    def test_t52_two_computers_in_turn(self) -> None:
        """T52, E1: the second computer has fetched nothing and still gets the next number."""
        second = self.brain.second_computer()
        self.assertEqual(self.create(self.root), ([tid(8)], []))
        self.assertEqual(self.create(second, "Mend the gate"), ([tid(9)], []))
        self.assertEqual(self.brain.counter("sam", 2026), [9, 8, 7])

    def test_t52_the_remote_is_away(self) -> None:
        """T52, E4: the record is written, its number claimed in the shared checkout, and the note says so."""
        alpha = self.brain.session_copy("alpha")
        self.remote_away()
        start = time.monotonic()
        ids, said = self.create(alpha)
        self.assertLess(time.monotonic() - start, AWAY_SECONDS)
        self.assertEqual(ids, [tid(8)])
        self.assertEqual(self.claims(), [tid(8)])
        self.assertEqual(len(said), 1, said)
        self.assertRegex(said[0], claimed_here(8))

    def refused(self, pattern: str) -> None:
        """`create` stops with this message, and no record and no claim was written."""
        files, claims = self.files(), self.claims()
        with self.assertRaisesRegex(ValueError, pattern):
            self.create(self.root)
        self.assertEqual(self.files(), files)
        self.assertEqual(self.claims(), claims)

    def test_t52_the_numbers_are_used_up(self) -> None:
        """T52, E26."""
        (self.brain.store / ".claims").mkdir()
        (self.brain.store / ".claims" / tid(9999)).touch()
        self.refused(r"^the numbers of sam for 2026 end at 9999; no record was written$")
        self.assertEqual(self.brain.counter("sam", 2026), [7])

    def test_t52_the_counter_cannot_be_read(self) -> None:
        """T52, E27: a broken counter stops the command; the claim on this computer is no way round it."""
        broken = self.commits(["eight"], self.seven)[0]
        git(self.remote, "update-ref", COUNTER, broken)
        self.refused(rf'^the counter {COUNTER} cannot be read: its file "number" holds \W?eight\W?; '
                     r"no record was written$")
        self.assertEqual(git(self.remote, "rev-parse", COUNTER).strip(), broken)

    def test_t52_always_overtaken(self) -> None:
        """T52, E12: another computer takes the next number during each push, until the time is over."""
        import task_counter      # not there before the reservation is built: that is this test's red
        import task_numbers
        others = [self.seven, *self.commits([str(n) for n in range(8, 88)], self.seven)]
        (self.remote / "overtake").write_text("".join(f"{old} {new}\n" for old, new in zip(others, others[1:])),
                                              encoding="utf-8", newline="\n")
        self.brain.hook(f"unset GIT_QUARANTINE_PATH\ntip=$(git rev-parse {COUNTER})\n"
                        f'while read old new; do\n  if [ "$old" = "$tip" ]; then git update-ref {COUNTER} $new; fi\n'
                        "done < overtake\n")
        start = time.monotonic()
        with mock.patch.object(task_numbers, "TAKE_LIMIT", OVERTAKEN_LIMIT), \
                mock.patch.object(task_counter, "PUSH_ROOM", OVERTAKEN_ROOM):
            self.refused(r"^no number could be reserved in [\d.]+ s: other reservations took the next one [1-9]\d* times; "
                         r"no record was written; run the command again$")
        self.assertLess(time.monotonic() - start, OVERTAKEN_SECONDS)
        tip = git(self.remote, "rev-parse", COUNTER).strip()
        self.assertIn(tip, others[1:])                # only the other computer's commits are on the counter


class OnePathTest(unittest.TestCase):
    """T39, E28: the card's list "Every path that takes a number" stays complete. It reads every script under
    /shared/ and, when it is there, /library/; tests and task_numbers.py, the one place itself, apart."""

    @classmethod
    def setUpClass(cls) -> None:
        shared = SCRIPTS.parents[2]
        cls.scripts: dict[str, ast.Module] = {}
        for folder in (shared, shared.parent / "library"):
            for path in sorted(folder.rglob("*.py")) if folder.is_dir() else []:
                inside = path.relative_to(shared.parent)
                if "tests" in inside.parts or path.name.startswith("test_") or path == SCRIPTS / "task_numbers.py":
                    continue
                cls.scripts[inside.as_posix()] = ast.parse(path.read_text(encoding="utf-8-sig"), str(path))

    def found(self, wanted) -> list[str]:
        return [f"{name}:{node.lineno}" for name, tree in self.scripts.items() for node in ast.walk(tree) if wanted(node)]

    def calls(self, name: str) -> list[str]:
        return self.found(lambda node: isinstance(node, ast.Call)
                          and getattr(node.func, "id", getattr(node.func, "attr", None)) == name)

    def test_t39_nothing_claims_a_number_by_itself(self) -> None:
        self.assertIn("shared/skills/tasks/scripts/tasks.py", self.scripts)
        self.assertEqual(self.calls("claim_id"), [])

    def test_t39_only_tasks_py_looks_at_the_next_number(self) -> None:
        self.assertEqual([at for at in self.calls("next_id") if not at.startswith("shared/skills/tasks/scripts/tasks.py:")], [])

    def test_t39_nothing_else_builds_an_identifier(self) -> None:
        def builds(node: ast.AST) -> bool:
            """An f-string with a value straight after `TASK-` (and what an author or a year may hold)."""
            return isinstance(node, ast.JoinedStr) and any(
                isinstance(text, ast.Constant) and re.search(r"TASK-[A-Za-z0-9-]*$", str(text.value))
                and isinstance(value, ast.FormattedValue) for text, value in zip(node.values, node.values[1:]))

        built = self.found(builds)
        self.assertEqual([at.split(":")[0] for at in built], ["shared/skills/tasks/scripts/task_new.py"], built)
        probe = next(node for node in ast.walk(self.scripts["shared/skills/tasks/scripts/task_new.py"]) if builds(node))
        self.assertIn("-0000-", [part.value for part in probe.values if isinstance(part, ast.Constant)])


if __name__ == "__main__":
    unittest.main()
