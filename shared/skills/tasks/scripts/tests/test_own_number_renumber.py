"""`tasks.py renumber`: a new number for a task that has not been pushed (T28 to T36, T40 to T44, T56).

    python -m unittest discover -s shared/skills/tasks/scripts/tests -p "test_own_number*.py"

Each test builds its position with real Git repositories and runs the command through `tasks.main` in the
session copy `alpha`. Another computer is a second clone. A path in an answer is compared from its
repository down (`tasks/open/...`, `example-app:brain/...`), however the command writes what stands before it.
"""
import functools
import json
import os
import re
import shutil
import sys
import unittest
from pathlib import Path
from unittest import mock

from brainfix import LATER, NOW, SCRIPTS, Brain, git, record
from test_own_number_commands import Ran, claimed_only, claims, files, run, set_counter

import task_history  # noqa: E402
import task_private  # noqa: E402
import task_state  # noqa: E402
import task_stores  # noqa: E402
import tasks  # noqa: E402

OLD, NEW, NEXT = "TASK-sam-2026-0008", "TASK-sam-2026-0009", "TASK-sam-2026-0010"
SEEDS, SWEEP, FEED = "TASK-sam-2026-0007", "TASK-sam-2026-0005", "TASK-sam-2026-0006"
GARDEN, APP = "/memory/projects/garden", "/memory/projects/example-app"
GARDEN_TASKS = "projects/garden/tasks"
FERNS = f"{GARDEN_TASKS}/open/{OLD}-water-the-ferns.md"
FERNS_NEW = f"{GARDEN_TASKS}/open/{NEW}-water-the-ferns.md"
GATE = f"tasks/open/{OLD}-mend-the-gate.md"
SHED = f"tasks/open/{OLD}-paint-the-shed.md"
FEED_PATH = f"{GARDEN_TASKS}/open/{FEED}-feed-the-ferns.md"
SEEDS_PATH = f"tasks/open/{SEEDS}-order-seeds.md"
STATE = "projects/garden/STATE.md"
HANDOVER = "projects/garden/handover.md"
POTS = f"brain/tasks/open/{OLD}-label-the-pots.md"
NOTES = f"tasks/private/{OLD}.md"
MADE, MADE_TOO = "2026-03-02T09:00:00+10:00", "2026-03-03T09:00:00+10:00"     # never that of a published record

ONLY_HERE, ENTRY = "only here", "a History entry, which stays"
FIELD, PUBLISHED = "a reference field: see which task this record means", "the same line is published"
CHANGE = re.compile(r"^(changed|would change): (.+) line (\d+)$", re.M)
LOOK = re.compile(rf"^look at: (.+) line (\d+) names {OLD} \((.+)\)$", re.M)
NOT_REBUILT = re.compile(rf"^board not rebuilt \((.+)\): a page may still show {OLD} with buttons that act on it\. "
                         r"Press nothing there before this has run: (.+)$", re.M)
LAST = (f"Stage and commit in each repository named above, tell whoever was told {OLD}, and finish again if a finish "
        "stopped on it. Not looked at: files equal to origin, anything outside the memory and the brain/ folders, "
        "other file types, commit messages, /temp/")


def inside(path: str) -> str:
    """A path from its repository down, whichever way it was written."""
    path = path.strip().replace("\\", "/")
    if "/memory/" in path:
        return path.rsplit("/memory/", 1)[1]
    found = re.search(r"(?:^|/)([^/:]+)[:/](brain/.+)$", path)
    return f"{found[1]}:{found[2]}" if found else path


def changes(ran: Ran, word: str = "changed") -> list[tuple[str, int]]:
    return sorted((inside(path), int(n)) for said, path, n in CHANGE.findall(ran.out) if said == word)


def looks(ran: Ran) -> list[tuple[str, int, str]]:
    return sorted((inside(path), int(n), hint) for path, n, hint in LOOK.findall(ran.out))


def put(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8", newline="\n")
    return path


def read(path: Path) -> str:
    return path.read_text(encoding="utf-8")


def line_of(path: Path, words: str) -> int:
    """The number of the one line that holds these words."""
    found = [n for n, line in enumerate(read(path).splitlines(), 1) if words in line]
    if len(found) != 1:
        raise AssertionError(f"{words!r} is on the lines {found} of {path}")
    return found[0]


def task(tid: str, title: str, refs: list[str] | None = None, made: str = MADE, body: str = "",
         related: list[str] | None = None, more: str = "") -> str:
    """A record; `related` fills related_tasks, `more` is a further History line."""
    text = record(tid, title, "ready", refs=refs, history=f"- {made} – sam: captured{more}", body=body, created=made,
                  updated=made)
    listed = "related_tasks:" + "".join(f"\n  - {r}" for r in related) if related else "related_tasks: []"
    return text.replace("\nproject_refs:", f"\n{listed}\nproject_refs:", 1)


def done(text: str) -> str:
    return task_history.apply_change(text, {"status": "completed"}, "done (completed)", "sam", NOW)


def commit(repo: Path, *push: str) -> None:
    git(repo, "add", "-A")
    git(repo, "commit", "-q", "-m", "work")
    if push:
        git(repo, "push", "-q", *push)


def states(root: Path) -> None:
    for store in task_stores.stores(root):
        if store.reachable and store.path.is_dir():
            task_state.write(store)


class Position:
    """Origin holds 0007 in the owner store and 0005 in the garden's; `alpha` is this session's copy and
    `other`, made when it is first used, the memory on another computer. The counter stands at 7, and at
    8 after `own`."""

    def __init__(self, test: unittest.TestCase, apps: tuple[str, ...] = (), boards: tuple[str, ...] = ()) -> None:
        self.brain = brain = Brain()
        test.addCleanup(brain.close)
        memory = brain.root / "memory"
        for name in ("garden", "pond"):
            brain.node(f"/memory/projects/{name}", name.capitalize())
        self.apps = {}
        for name in apps:
            brain.node(f"/memory/projects/{name}", name, repo_url=f"https://example.com/fictional/{name}.git",
                       default_branch="main", repo_visibility="private")
            self.apps[name] = brain.checkout(name)
        for name in boards:
            brain.board(f"/memory/projects/{name}", name)
        put(memory / SEEDS_PATH, task(SEEDS, "Order seeds", made=NOW))
        put(memory / GARDEN_TASKS / "open" / f"{SWEEP}-sweep-the-path.md", task(SWEEP, "Sweep the path", [GARDEN], NOW))
        put(memory / STATE, "# Garden\n\nThe beds are dug.\n")
        put(memory / "STATE.md", "# State\n\nSpring.\n")
        put(memory / "LOG.md", "# Log\n\nThe brain began.\n")
        states(brain.root)
        brain.publish()
        set_counter(brain, 7)
        self.alpha = brain.session_copy("alpha")
        self.memory = self.alpha / "memory"

    @functools.cached_property
    def other(self) -> Path:
        return self.brain.second_computer() / "memory"

    def gate(self) -> None:
        """Another computer publishes its own 0008."""
        put(self.other / GATE, task(OLD, "Mend the gate", made=NOW))
        states(self.other.parent)
        commit(self.other, "origin", "main")

    def own(self, second: bool = True, lines: bool = True, outcome: str = "") -> None:
        """This session's own 0008, the ferns; a second record and lines in a STATE.md that name it."""
        body = f"## Outcome\n\n{outcome}\n\n" if outcome else ""
        put(self.memory / FERNS, task(OLD, "Water the ferns", [GARDEN], body=body))
        if second:
            put(self.memory / FEED_PATH, task(FEED, "Feed the ferns", [GARDEN], MADE_TOO, related=[OLD],
                                              body=f"## Next action\n\nWait until {OLD} is done.\n\n"))
        name = f"{OLD}-water-the-ferns.md"
        text = f"# Garden\n\nThe beds are dug.\n\nThe record is tasks/open/{name} here.\n"
        if lines:
            text += f"\nThe ferns are {OLD}.\n\nSee also [{OLD}](tasks/open/{name}).\n"
        put(self.memory / STATE, text)
        states(self.alpha)
        set_counter(self.brain, 8)

    def save(self) -> None:
        commit(self.memory)

    def merge(self, *how: str) -> None:
        git(self.memory, "fetch", "-q", "origin")
        git(self.memory, "merge", "-q", *(how or ("--no-edit",)), "origin/main")

    def clean_merge(self, **own) -> "Position":
        """Example E29: the gate came in with origin's main, and everything here is committed."""
        self.gate()
        self.own(**own)
        self.save()
        self.merge()
        return self

    def run(self, *argv: str, board: bool = False) -> Ran:
        """`tasks.py [--offline] renumber ...` in the session copy, at a fixed time."""
        return run(*argv, "--now", LATER, *([] if board else ["--no-board"]), cwd=self.alpha)

    def everything(self) -> tuple:
        """Every file of both computers and the checkouts, the claims among them, and the counter."""
        return files(self.brain.tmp), self.brain.counter("sam", 2026)

    def look(self, path: str, words: str, hint: str = ONLY_HERE) -> tuple[str, int, str]:
        return path, line_of(self.memory / path, words), hint


class RenumberCase(unittest.TestCase):
    maxDiff = None

    def assert_refused(self, at: Position, message: str, *argv: str) -> re.Match:
        """Exit code 1 with this message (a pattern), no number taken and no file changed."""
        before = at.everything()
        ran = at.run(*argv)
        found = re.search(f"^ERROR: {message}$", ran.out, re.M)
        self.assertIsNotNone(found, f"no {message!r} in {ran}")
        self.assertEqual(ran.code, 1)
        self.assertEqual(at.everything(), before)
        return found

    def assert_ran(self, ran: Ran, path: str, old: str = OLD, new: str = NEW) -> None:
        """Exit code 0 and M41 with the new record's path."""
        self.assertEqual(ran.code, 0, f"{ran.out}{ran.err}")
        found = re.findall(rf"^renumbered {old} to {new}: (.+)$", ran.out, re.M)
        self.assertEqual([inside(p) for p in found], [path], ran.out)

    def assert_record(self, before: str, path: Path, note: str | None = None, new: str = NEW) -> None:
        """The record is as before but for its identifier, `updated` and one entry."""
        self.assertEqual(read(path), task_history.apply_change(before, {"id": new}, f"renumbered from {OLD} to {new}",
                                                               "sam", LATER, note))


class AfterAndDuringMergeTest(RenumberCase):
    def renumbered(self, at: Position) -> None:
        """What E29 says of the files and the output, after a merge and during one."""
        gate, feed, ferns = (at.memory / GATE).read_bytes(), (at.memory / FEED_PATH).read_bytes(), read(at.memory / FERNS)
        staged = git(at.memory, "diff", "--cached")
        head = git(at.memory, "rev-parse", "HEAD")
        ran = at.run("renumber", OLD, "--note", "the gate took 0008 first", board=True)
        self.assert_ran(ran, FERNS_NEW)
        self.assertFalse((at.memory / FERNS).exists())
        self.assert_record(ferns, at.memory / FERNS_NEW, "the gate took 0008 first")
        state = read(at.memory / STATE)
        self.assertEqual(state.count(f"tasks/open/{NEW}-water-the-ferns.md"), 2)
        self.assertNotIn(f"{OLD}-water", state)
        self.assertEqual(changes(ran), sorted([(STATE, line_of(at.memory / STATE, "The record is")),
                                               (STATE, line_of(at.memory / STATE, "See also"))]))
        self.assertEqual(looks(ran), sorted([
            at.look(FEED_PATH, f"  - {OLD}", FIELD), at.look(FEED_PATH, "Wait until"),
            at.look(STATE, "The ferns are"), at.look(STATE, "See also")]))
        self.assertEqual((at.memory / GATE).read_bytes(), gate)
        self.assertEqual((at.memory / FEED_PATH).read_bytes(), feed)
        self.assertEqual(ran.lines[-1], f'next: in the lines marked "look at", those that mean this task need {NEW} '
                                        f"(tasks.py edit for a field, an editor for prose). {LAST}")
        self.assertEqual((git(at.memory, "diff", "--cached"), git(at.memory, "rev-parse", "HEAD")), (staged, head))
        self.assertEqual(at.brain.counter("sam", 2026), [9, 8])
        self.assertEqual(claims(at.brain), [NEW])

    def test_t28_after_a_clean_merge(self):
        """T28, E29: then `check` and the preflight's check of the stores find nothing."""
        at = Position(self, boards=("garden",)).clean_merge()
        self.renumbered(at)
        checked = run("check", cwd=at.alpha)
        self.assertEqual(checked.code, 0, checked.out)          # the store's STATE.md was made again too
        preflight = str(SCRIPTS.parents[1] / "repository-preflight" / "scripts")
        if preflight not in sys.path:
            sys.path.append(preflight)
        from preflight_base import Result
        from preflight_tasks import validate_task_stores
        result = Result()
        validate_task_stores(at.alpha, {}, result)
        self.assertEqual(result.errors, [])

    def test_t29_in_the_middle_of_a_merge(self):
        """T29, E30: the merge is still open afterwards and can be committed."""
        at = Position(self, boards=("garden",))
        at.gate()
        at.own()
        at.save()
        at.merge("--no-commit", "--no-ff")
        self.renumbered(at)
        git(at.memory, "rev-parse", "--verify", "MERGE_HEAD")
        at.save()
        self.assertEqual(len(git(at.memory, "rev-list", "--parents", "-1", "HEAD").split()), 3)


class WhichRecordTest(RenumberCase):
    def test_t30_a_published_task_keeps_its_number(self):
        """T30, E31: completed here and not pushed, it is still the one on origin."""
        at = Position(self)
        moved = put(at.memory / "tasks" / "completed" / f"{SEEDS}-order-seeds.md", done(read(at.memory / SEEDS_PATH)))
        (at.memory / SEEDS_PATH).unlink()
        states(at.alpha)
        for named in ((), ("--file", str(moved))):
            with self.subTest(named):
                found = self.assert_refused(at, rf"{SEEDS} is on origin \((.+)\) and keeps its number; only a task that "
                                                "has not been pushed gets a new one", "renumber", SEEDS, *named)
                self.assertTrue(inside(found[1]).endswith(SEEDS_PATH), found[1])

    def test_t31_two_records_of_this_session(self):
        """T31, E32: M33 names both; --file chooses one, and the other is not written."""
        at = Position(self)
        at.own(second=False, lines=False)
        put(at.memory / SHED, task(OLD, "Paint the shed", made=MADE_TOO))
        put(at.memory / HANDOVER, f"# Handover\n\nNext is {OLD}.\n")
        states(at.alpha)
        found = self.assert_refused(at, rf"{OLD}: more than one record here is not on origin: (.+); name the one to "
                                        "renumber with --file", "renumber", OLD)
        for path in (FERNS, SHED):
            self.assertIn(path, found[1].replace("\\", "/"))
        shed = (at.memory / SHED).read_bytes()
        ferns = read(at.memory / FERNS)
        ran = at.run("renumber", OLD, "--file", str(at.memory / FERNS))
        self.assert_ran(ran, FERNS_NEW)
        self.assert_record(ferns, at.memory / FERNS_NEW)
        self.assertFalse((at.memory / FERNS).exists())
        self.assertEqual((at.memory / SHED).read_bytes(), shed)
        self.assertEqual(looks(ran), [at.look(HANDOVER, "Next is")])

    def test_t42_two_own_records_and_a_published_one(self):
        """T42, E42: one after the other, and then M48 once for each."""
        at = Position(self)
        at.gate()
        at.own(second=False, lines=False)
        put(at.memory / SHED, task(OLD, "Paint the shed", made=MADE_TOO))
        put(at.memory / HANDOVER, f"# Handover\n\nNext is {OLD}.\n")
        states(at.alpha)
        at.save()
        # Both sides changed the generated list of the owner store: it is made again, as a finish does.
        git(at.memory, "fetch", "-q", "origin")
        git(at.memory, "merge", "-q", "--no-commit", "-X", "ours", "origin/main")
        states(at.alpha)
        at.save()
        gate, shed = (at.memory / GATE).read_bytes(), read(at.memory / SHED)
        first = at.run("renumber", OLD, "--file", str(at.memory / FERNS))
        self.assert_ran(first, FERNS_NEW)
        self.assertEqual(looks(first), [at.look(HANDOVER, "Next is")])
        second = at.run("renumber", OLD, "--file", str(at.memory / SHED))
        shed_new = f"tasks/open/{NEXT}-paint-the-shed.md"
        self.assert_ran(second, shed_new, new=NEXT)
        self.assert_record(shed, at.memory / shed_new, new=NEXT)
        self.assertEqual(looks(second), sorted([at.look(HANDOVER, "Next is"),
                                                at.look(FERNS_NEW, f"renumbered from {OLD} to {NEW}", ENTRY)]))
        before = at.everything()
        third = at.run("renumber", OLD)
        self.assertEqual(third.code, 0, third.out)
        found = re.findall(rf"^{OLD} was renumbered here already: it is (\S+) in (.+); nothing was changed but what is "
                           "generated$", third.out, re.M)
        self.assertEqual(sorted((new, inside(path)) for new, path in found), [(NEW, FERNS_NEW), (NEXT, shed_new)])
        self.assertEqual(at.everything(), before)
        self.assertEqual((at.memory / GATE).read_bytes(), gate)

    def test_t41_a_published_task_moved_into_another_store(self):
        """T41, E41: from the memory into a repository, and one moved back, neither pushed."""
        at = Position(self, apps=("example-app",))
        app, pots = at.apps["example-app"], "TASK-sam-2026-0004-label-the-pots.md"
        put(app / "brain/tasks/open" / pots, task("TASK-sam-2026-0004", "Label the pots", ["example-app:brain"], NOW))
        commit(app, "origin", "main")
        for source, target, ref in (
                (at.memory / SEEDS_PATH, app / "brain/tasks/open" / f"{SEEDS}-order-seeds.md", "example-app:brain"),
                (app / "brain/tasks/open" / pots, at.memory / "projects/example-app/tasks/open" / pots, APP)):
            put(target, task_history.apply_change(read(source), {"project_refs": [ref]}, "moved", "sam", LATER))
            source.unlink()
        states(at.alpha)
        for tid, path in ((SEEDS, SEEDS_PATH), ("TASK-sam-2026-0004", f"brain/tasks/open/{pots}")):
            with self.subTest(tid):
                found = self.assert_refused(at, rf"{tid} is on origin \((.+)\) and keeps its number; only a task that has "
                                                "not been pushed gets a new one", "renumber", tid)
                self.assertTrue(inside(found[1]).endswith(path), found[1])

    def test_t41_a_task_another_computer_moved_on(self):
        """T41, E41: only the memory's branch was fetched, and there the record is gone; it stood at the
        merge base, and the repository it went to has not been asked."""
        at = Position(self, apps=("example-app",))
        moved = task_history.apply_change(read(at.other / SEEDS_PATH), {"project_refs": ["example-app:brain"]}, "moved",
                                          "sam", LATER)
        (at.other / SEEDS_PATH).unlink()
        states(at.other.parent)
        commit(at.other, "origin", "main")
        theirs = at.brain.tmp / "second" / "example-app"
        git(at.brain.tmp, "clone", "-q", str(at.brain.tmp / "origins" / "example-app.git"), str(theirs))
        put(theirs / "brain/tasks/open" / f"{SEEDS}-order-seeds.md", moved)
        commit(theirs, "origin", "main")
        git(at.memory, "fetch", "-q", "origin")
        found = self.assert_refused(at, rf"{SEEDS} is on origin \((.+)\) and keeps its number; only a task that has not "
                                        "been pushed gets a new one", "renumber", SEEDS)
        self.assertTrue(inside(found[1]).endswith(SEEDS_PATH), found[1])


class RefusedTest(RenumberCase):
    CANNOT = (rf"{OLD}: whether it is on origin cannot be checked \((.+?): (.+)\); try again when that repository can be "
              "read, or, with the owner's agreement, give --offline before the command to judge by what was last "
              "fetched")

    def test_t32_origin_cannot_be_asked(self):
        """T32, E33: M34; with --offline what was last fetched decides, and the number is claimed here."""
        at = Position(self).clean_merge()
        git(at.memory, "remote", "set-url", "origin", "http://127.0.0.1:9/memory.git")
        self.assert_refused(at, self.CANNOT, "renumber", OLD)
        self.assert_refused(at, rf"{SEEDS} is on origin \(.+\) and keeps its number; only a task that has not been "
                                "pushed gets a new one", "--offline", "renumber", SEEDS)
        ran = at.run("--offline", "renumber", OLD)
        self.assert_ran(ran, FERNS_NEW)
        self.assertIn(claimed_only(NEW, "--offline was given"), ran.lines)
        self.assertEqual(at.brain.counter("sam", 2026), [8])
        self.assertEqual(claims(at.brain), [NEW])

    def test_t32_the_repository_of_the_record_cannot_be_asked(self):
        """T32, E33: the same for a project repository that holds a record of the number."""
        at = Position(self, apps=("example-app",))
        app = at.apps["example-app"]
        put(app / POTS, task(OLD, "Label the pots", ["example-app:brain"]))
        git(app, "remote", "set-url", "origin", "http://127.0.0.1:9/example-app.git")
        found = self.assert_refused(at, self.CANNOT, "renumber", OLD)
        self.assertIn("example-app", found[1])

    def test_t56_what_is_refused_and_in_which_order(self):
        """T56, E52: M35, M36, M37 and M38; each is given with a later reason present as well."""
        at = Position(self).clean_merge()
        for foreign in ("TASK-bob-2026-0008", "TASK-2026-0008"):
            self.assert_refused(at, f"{foreign} does not carry this brain's author, sam, and is not renumbered here",
                                "renumber", foreign)
        put(at.memory / STATE, "<<<<<<< ours\n" + read(at.memory / STATE) + "=======\n>>>>>>> theirs\n")
        found = self.assert_refused(at, rf"--file (.+) is no record of {OLD}", "renumber", OLD, "--file",
                                    str(at.memory / FEED_PATH))
        self.assertEqual(inside(found[1]), FEED_PATH)
        found = self.assert_refused(at, "(.+) has a Git conflict marker: resolve it first; nothing was changed",
                                    "renumber", OLD)
        self.assertEqual(inside(found[1]), STATE)
        git(at.memory, "remote", "remove", "origin")
        self.assert_refused(at, f"{OLD}: the memory is no Git repository with a remote named origin, so what is on origin "
                                "cannot be known; nothing was changed", "renumber", OLD, "--file", str(at.memory / FEED_PATH))
        self.assert_refused(at, "TASK-bob-2026-0008 does not carry this brain's author, sam, and is not renumbered here",
                            "renumber", "TASK-bob-2026-0008")

    def test_t43_a_private_path_in_the_note(self):
        """T43, E43: the note would go into a repository; refused before a number is taken."""
        at = Position(self, apps=("example-app",))
        put(at.apps["example-app"] / POTS, task(OLD, "Label the pots", ["example-app:brain"]))
        states(at.alpha)
        self.assert_refused(at, ".+ names a /memory/ path, which is never written into example-app:brain/tasks; .+",
                            "renumber", OLD, "--note", "see /memory/projects/garden")


class InterruptedTest(RenumberCase):
    def stopped(self, *, notes: bool = True) -> Position:
        """Example E34: an earlier run reserved 0009, wrote the ferns under it and was killed."""
        at = Position(self)
        at.gate()
        at.own(second=False, lines=False)
        if notes:
            task_private.add_private(at.alpha, OLD, f"{GARDEN}/tasks", "sam", MADE, "private note",
                                     lines=["The neighbour has the key."])
        at.save()
        at.merge()
        put(at.brain.store / ".claims" / NEW, "")
        set_counter(at.brain, 9)
        put(at.memory / FERNS_NEW, task_history.apply_change(
            read(at.memory / FERNS), {"id": NEW}, f"renumbered from {OLD} to {NEW}", "sam", NOW))
        return at

    def test_t33_a_second_run_finishes_and_a_third_changes_nothing(self):
        """T33, E34: killed right after the new file was written."""
        at = self.stopped()
        new_record, notes = (at.memory / FERNS_NEW).read_bytes(), read(at.memory / NOTES)
        before = at.everything()
        dry = at.run("renumber", OLD, "--dry-run")
        found = re.findall(rf"^would finish the renumbering of {OLD} to {NEW}: (.+); nothing was written$", dry.out, re.M)
        self.assertEqual((dry.code, [inside(path) for path in found]), (0, [FERNS_NEW]), dry)
        self.assertEqual(at.everything(), before)

        second = at.run("renumber", OLD)
        self.assert_ran(second, FERNS_NEW)
        self.assertEqual((at.memory / FERNS_NEW).read_bytes(), new_record)
        self.assertFalse((at.memory / FERNS).exists())
        self.assertFalse((at.memory / NOTES).exists())
        self.assertEqual(read(at.memory / f"tasks/private/{NEW}.md"), notes.replace(OLD, NEW))
        self.assertEqual(changes(second), [(STATE, line_of(at.memory / STATE, f"{NEW}-water-the-ferns.md"))])
        self.assertEqual(at.brain.counter("sam", 2026), [9])
        self.assertEqual(claims(at.brain), [NEW])
        self.assertEqual(run("check", cwd=at.alpha).code, 0)

        before = at.everything()
        third = at.run("renumber", OLD)
        found = re.findall(rf"^{OLD} was renumbered here already: it is {NEW} in (.+); nothing was changed but what is "
                           "generated$", third.out, re.M)
        self.assertEqual((third.code, [inside(path) for path in found]), (0, [FERNS_NEW]), third)
        self.assertEqual(at.everything(), before)

    def test_t33_killed_between_the_notes_and_the_old_file(self):
        """T33, E34: the notes and the lines are done; the old file alone marks the unfinished run."""
        at = self.stopped(notes=False)
        state = put(at.memory / STATE, read(at.memory / STATE).replace(OLD, NEW)).read_bytes()
        ran = at.run("renumber", OLD)
        self.assert_ran(ran, FERNS_NEW)
        self.assertFalse((at.memory / FERNS).exists())
        self.assertEqual((at.memory / STATE).read_bytes(), state)
        self.assertEqual((changes(ran), looks(ran)), ([], []))
        self.assertTrue(ran.lines[-1].startswith("next: Stage and commit"), ran.out)
        self.assertEqual(at.brain.counter("sam", 2026), [9])

    def test_t33_a_conflict_marker_in_the_new_record_refuses_the_second_run(self):
        """T33, E34, M37: the new record an earlier run wrote is checked too; both files stay as they are."""
        at = self.stopped(notes=False)
        put(at.memory / FERNS_NEW, read(at.memory / FERNS_NEW) + "<<<<<<< HEAD\nours\n=======\ntheirs\n>>>>>>> x\n")
        found = self.assert_refused(at, r"(.+) has a Git conflict marker: resolve it first; nothing was changed",
                                    "renumber", OLD)
        self.assertEqual(inside(found[1]), FERNS_NEW)
        self.assertTrue((at.memory / FERNS).exists())

    def test_t34_somebody_worked_on_in_between(self):
        """T34, E35: a private note on 0009 and an entry in the old file; nothing of either is lost."""
        at = self.stopped()
        task_private.add_private(at.alpha, NEW, f"{GARDEN}/tasks", "sam", NOW, "private note", lines=["Ring first."])
        put(at.memory / FERNS, task_history.apply_change(read(at.memory / FERNS), {}, "note", "sam", NOW, "rain today"))
        new_notes = f"tasks/private/{NEW}.md"
        before = {path: (at.memory / path).read_bytes() for path in (FERNS, FERNS_NEW, NOTES, new_notes)}
        ran = at.run("renumber", OLD)
        self.assertEqual(ran.code, 0, ran)
        left = re.findall(r"^left: the private notes (.+) \((.+) exists already with other content\); move this task's "
                          "entries by hand$", ran.out, re.M)
        self.assertEqual([tuple(map(inside, pair)) for pair in left], [(NOTES, new_notes)], ran.out)
        kept = re.findall(r"^left: (.+) holds History entries that (.+) lacks; move them by hand, then remove the old "
                          "file$", ran.out, re.M)
        self.assertEqual([tuple(map(inside, pair)) for pair in kept], [(FERNS, FERNS_NEW)], ran.out)
        self.assertEqual({path: (at.memory / path).read_bytes() for path in before}, before)

    def test_t34_both_notes_are_there_and_nothing_was_added(self):
        """T34, E35: the new notes are exactly what would be written, so only the old ones go."""
        at = self.stopped()
        new_notes = put(at.memory / f"tasks/private/{NEW}.md", read(at.memory / NOTES).replace(OLD, NEW))
        before = new_notes.read_bytes()
        ran = at.run("renumber", OLD)
        self.assert_ran(ran, FERNS_NEW)
        self.assertNotIn("left: ", ran.out)
        self.assertEqual(new_notes.read_bytes(), before)
        self.assertEqual([path for path in (FERNS, NOTES) if (at.memory / path).exists()], [])


class DryRunTest(RenumberCase):
    def test_t35_a_dry_run_says_what_the_real_run_does(self):
        """T35, E36: equal but for the chosen record's path and `would change:`; a companion that stays too."""
        at = Position(self).clean_merge(outcome=f"Not {OLD} alone: this is {OLD}-water-the-ferns.md.")
        task_private.add_private(at.alpha, OLD, "example-app:brain/tasks", "sam", MADE, "private note", lines=["A key."])
        before = at.everything()
        dry = at.run("renumber", OLD, "--dry-run", board=True)
        found = re.findall(rf"^would renumber {OLD}: (.+); no number was taken and nothing was written$", dry.out, re.M)
        self.assertEqual((dry.code, [inside(path) for path in found]), (0, [FERNS]), dry)
        self.assertNotIn("changed:", dry.out)
        self.assertEqual(at.everything(), before)
        self.assert_refused(at, rf"{SEEDS} is on origin \(.+\) and keeps its number; only a task that has not been pushed "
                                "gets a new one", "renumber", SEEDS, "--dry-run")
        outcome = line_of(at.memory / FERNS, "alone: this is")

        real = at.run("renumber", OLD)
        self.assert_ran(real, FERNS_NEW)
        self.assertIn((FERNS, outcome), changes(dry, "would change"))
        self.assertIn((FERNS, outcome, ONLY_HERE), looks(dry))
        self.assertIn(f"Not {OLD} alone: this is {NEW}-water-the-ferns.md.", read(at.memory / FERNS_NEW))
        self.assertEqual(changes(dry, "would change"), sorted((p.replace(NEW, OLD), n) for p, n in changes(real)))
        self.assertEqual(looks(dry), sorted((p.replace(NEW, OLD), n, hint) for p, n, hint in looks(real)))
        stays = [[line for line in ran.lines if line.startswith("left: the private notes ")] for ran in (dry, real)]
        self.assertEqual(stays[0], stays[1])
        self.assertEqual(len(stays[0]), 1, dry.out)
        self.assertIn("(for the store example-app:brain/tasks); move this task's entries by hand", stays[0][0])

        # Renumbered already: a dry run does not even make again what is generated.
        with (at.memory / GARDEN_TASKS / "STATE.md").open("a", encoding="utf-8") as generated:
            generated.write("stale\n")
        before = at.everything()
        again = at.run("renumber", OLD, "--dry-run")
        self.assertEqual(again.code, 0, again)
        self.assertRegex(again.out, rf"(?m)^{OLD} was renumbered here already: it is {NEW} in .+; nothing was written$")
        self.assertEqual(at.everything(), before)


class OtherStoresTest(RenumberCase):
    def test_t36_a_repository_record_with_private_notes(self):
        """T36, E37: the record in the repository and its companion get 0009; the gate in the memory keeps 0008."""
        at = Position(self, apps=("example-app",))
        app, new_path = at.apps["example-app"], POTS.replace(OLD, NEW)
        pots = put(app / POTS, task(OLD, "Label the pots", ["example-app:brain"]))
        states(at.alpha)
        commit(app)
        at.gate()
        at.merge()
        set_counter(at.brain, 8)
        task_private.add_private(at.alpha, OLD, "example-app:brain/tasks", "sam", MADE, "private note",
                                 lines=[f"Ask what {OLD} was about."])
        before, notes, gate = read(pots), read(at.memory / NOTES), (at.memory / GATE).read_bytes()
        ran = at.run("renumber", OLD)
        self.assert_ran(ran, f"example-app:{new_path}")
        self.assert_record(before, app / new_path)
        self.assertNotIn("/memory/", read(app / new_path))
        self.assertFalse(pots.exists())
        new_notes = f"tasks/private/{NEW}.md"
        self.assertEqual(read(at.memory / new_notes),
                         notes.replace(OLD, NEW).replace(f"Ask what {NEW}", f"Ask what {OLD}"))
        self.assertFalse((at.memory / NOTES).exists())
        self.assertEqual(looks(ran), [at.look(new_notes, "Ask what")])
        self.assertEqual((at.memory / GATE).read_bytes(), gate)
        self.assertEqual(git(app, "diff", "--cached", "--name-only"), "")
        self.assertEqual(run("check", cwd=at.alpha).code, 0)

    def test_t43_a_part_in_another_store_is_listed_and_not_written(self):
        """T43, E43: one task split over the garden and example-app; the garden's part is 0008."""
        at = Position(self, apps=("example-app",))
        split = f"\n- {MADE} – sam: split: part of work for several projects ({OLD}, {NEW})"
        put(at.memory / FERNS, task(OLD, "Water the ferns", [GARDEN], related=[NEW], more=split))
        part = f"brain/tasks/open/{NEW}-show-the-ferns.md"
        theirs = put(at.apps["example-app"] / part,
                     task(NEW, "Show the ferns", ["example-app:brain"], related=[OLD], more=split))
        states(at.alpha)
        set_counter(at.brain, 9)
        before = theirs.read_bytes()
        ran = at.run("renumber", OLD)
        new_path = FERNS.replace(OLD, NEXT)
        self.assert_ran(ran, new_path, new=NEXT)
        self.assertEqual(theirs.read_bytes(), before)
        self.assertEqual(looks(ran), sorted([
            (f"example-app:{part}", line_of(theirs, f"  - {OLD}"), FIELD),
            (f"example-app:{part}", line_of(theirs, "sam: split"), ENTRY),
            at.look(new_path, "sam: split", ENTRY)]))


class HintsTest(RenumberCase):
    def moved_about(self, *how: str) -> None:
        """Example E40. The gate's publisher names 0008 in 0005, which this session had completed, and in
        origin's STATE.md, whose line goes to LOG.md here. After the merge the gate is completed elsewhere,
        and that STATE.md line is gone from origin's newest version: it stands only at the merge base, or at
        MERGE_HEAD while the merge is open."""
        at = Position(self)
        sweep = f"{GARDEN_TASKS}/open/{SWEEP}-sweep-the-path.md"
        swept = sweep.replace("/open/", "/completed/")
        line = f"The gate is {OLD}, as the neighbour asked.\n"
        put(at.other / sweep, read(at.other / sweep).replace("related_tasks: []", f"related_tasks:\n  - {OLD}"))
        put(at.other / "STATE.md", read(at.other / "STATE.md") + "\n" + line)
        at.gate()
        at.own()
        put(at.memory / swept, done(read(at.memory / sweep)))
        (at.memory / sweep).unlink()
        states(at.alpha)
        at.save()
        at.merge(*how)
        self.assertIn(f"  - {OLD}\n", read(at.memory / swept))      # the merge followed the record
        put(at.memory / "STATE.md", read(at.memory / "STATE.md").replace("\n" + line, ""))
        put(at.memory / "LOG.md", read(at.memory / "LOG.md") + "\n" + line)
        if not how:
            at.save()
        put(at.other / GATE.replace("/open/", "/completed/"), done(read(at.other / GATE)))
        (at.other / GATE).unlink()
        put(at.other / "STATE.md", read(at.other / "STATE.md").replace("\n" + line, ""))
        states(at.other.parent)
        commit(at.other, "origin", "main")

        records = {path: text for path, text in files(at.memory).items() if "/TASK-" in path and path != FERNS}
        ran = at.run("renumber", OLD)
        self.assert_ran(ran, FERNS_NEW)
        after = files(at.memory)
        self.assertEqual({path: after.get(path) for path in records}, records)
        self.assertEqual(looks(ran), sorted([
            at.look(swept, f"  - {OLD}", FIELD), at.look(FEED_PATH, f"  - {OLD}", FIELD),
            at.look("LOG.md", "The gate is", PUBLISHED), at.look(FEED_PATH, "Wait until"),
            at.look(STATE, "The ferns are"), at.look(STATE, "See also")]))

    def test_t40_hints_after_the_merge(self):
        """T40, E40."""
        self.moved_about()

    def test_t40_hints_in_the_middle_of_the_merge(self):
        """T40, E40."""
        self.moved_about("--no-commit", "--no-ff")


class BoardsTest(RenumberCase):
    def four_boards(self) -> Position:
        """Example E44: the ferns on the garden's board; the pond's page and the one in example-app name
        0008 too, and example-app's build is refused; the page in other-app does not name it."""
        at = Position(self, apps=("example-app", "other-app"), boards=("garden", "pond"))
        at.own(second=False, lines=False)
        config = at.memory / "skills/owner-board/config/boards.json"
        entries = json.loads(read(config))["boards"]
        for name, checkout in at.apps.items():
            entries.append({"id": name, "label": name, "status": f"{name}:brain/status", "blurb": "Fictional"})
            shutil.copytree(at.memory / "projects/pond/status", checkout / "brain/status")
            put(checkout / "brain/status/board.json", json.dumps({
                "id": name, "label": name, "tracks": {"beds": {"label": "From /memory/projects/pond", "done": 0, "of": 1}}}))
            put(checkout / "brain/status/status.html", f"<p>{OLD if name == 'example-app' else 'Nothing'}</p>\n")
        put(config, json.dumps({"boards": entries}))
        tasks.refresh_board(at.memory / FERNS, at.memory / "tasks")
        self.assertIn(OLD, read(at.memory / "projects/garden/status/status.html"))
        put(at.memory / "projects/pond/status/status.html", f"<p>{OLD}</p>\n")
        return at

    def test_t44_every_board_that_names_the_number(self):
        """T44, E44: the one that cannot be built is named, and does not stop the others."""
        at = self.four_boards()
        other = files(at.apps["other-app"])
        ran = at.run("renumber", OLD, board=True)
        self.assert_ran(ran, FERNS_NEW)
        garden = read(at.memory / "projects/garden/status/status.html")
        self.assertIn(f'data-task="{NEW}"', garden)
        self.assertNotIn(OLD, garden)
        pond = read(at.memory / "projects/pond/status/status.html")
        self.assertNotIn(OLD, pond)
        self.assertIn("<title>", pond)
        left = NOT_REBUILT.findall(ran.out)
        self.assertEqual(len(left), 1, ran.out)
        self.assertIn("/memory/", left[0][0])
        self.assertRegex(left[0][1], r"build_status\.py.* --no-fetch .*--board example-app$")
        self.assertEqual(files(at.apps["other-app"]), other)

    def test_t44_without_the_boards_each_command_is_named(self):
        """T44, E44: --no-board; one command for each page, and the garden's page only once."""
        at = self.four_boards()
        pages = {path: data for path, data in files(at.brain.tmp).items() if path.endswith("status.html")}
        ran = at.run("renumber", OLD)
        self.assert_ran(ran, FERNS_NEW)
        left = NOT_REBUILT.findall(ran.out)
        self.assertEqual(len(left), 3, ran.out)
        commands = [command for _reason, command in left]
        self.assertRegex(commands[0].replace("\\", "/"),
                         rf"task_board\.py.* --no-fetch build --for \S*{re.escape(FERNS_NEW)}\W*$")
        self.assertEqual(sorted(re.search(r"--board (\S+)$", command)[1] for command in commands[1:]),
                         ["example-app", "pond"])
        for command in commands[1:]:
            self.assertRegex(command, r"build_status\.py.* --no-fetch ")
        self.assertEqual({path: data for path, data in files(at.brain.tmp).items() if path in pages}, pages)

    def test_t44_in_the_shared_checkout_the_page_is_not_written(self):
        """T44, E44: the board's script ends with exit code 0 and says so; that is no rebuilt board."""
        at = Position(self, boards=("garden",))
        put(at.brain.root / "memory" / FERNS, task(OLD, "Water the ferns", [GARDEN]))
        with mock.patch.dict(os.environ):
            os.environ.pop("BRAIN_SHARED_CHECKOUT", None)
            ran = run("renumber", OLD, "--now", LATER, cwd=at.brain.root)
        self.assert_ran(ran, FERNS_NEW)
        left = NOT_REBUILT.findall(ran.out)
        self.assertEqual(len(left), 1, ran.out)
        self.assertIn("shared checkout", left[0][0])

    def test_t44_a_board_command_that_does_not_end_in_time(self):
        """T44, E44, M49: the command is ended at the limit, the record stands, and M49 names it."""
        at = Position(self)
        at.own(second=False, lines=False)
        sleeper = [sys.executable, "-c", "import time; time.sleep(20)"]
        with mock.patch.object(tasks, "BOARD_LIMIT", 1), \
                mock.patch.object(tasks.task_renumber, "board_commands", lambda *_: [sleeper]):
            ran = at.run("renumber", OLD, board=True)
        self.assert_ran(ran, FERNS_NEW)
        left = NOT_REBUILT.findall(ran.out)
        self.assertEqual(len(left), 1, ran.out)
        self.assertIn("no answer in 1 s", left[0][0])
        self.assertIn("time.sleep(20)", left[0][1])

    def test_t44_without_the_owner_board_nothing_is_said_of_boards(self):
        """T44, E44: a brain without the owner board's script has no page to rebuild."""
        at = Position(self)
        at.own(second=False, lines=False)
        is_file, exists = Path.is_file, Path.exists
        gone = ("task_board.py", "build_status.py")
        with mock.patch.object(Path, "is_file", lambda path, **how: path.name not in gone and is_file(path, **how)), \
                mock.patch.object(Path, "exists", lambda path, **how: path.name not in gone and exists(path, **how)):
            ran = at.run("renumber", OLD, board=True)
        self.assert_ran(ran, FERNS_NEW)
        self.assertNotIn("board not rebuilt", ran.out)


if __name__ == "__main__":
    unittest.main()
