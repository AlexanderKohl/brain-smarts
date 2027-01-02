"""Every file a finish regenerates counts as generated when two sessions' merges meet on it
(TASK-alec-2026-0312): taken from main and rebuilt, never left as a conflict.

On 7 Nov 2026 a finish stopped five times with "conflict left for the session to resolve" on
`boards/projects/<board>.html` (the owner's pages of the repository boards, one folder below
`boards/`, which `Path.match("boards/*.html")` does not match) and on a memory board's
`status/state.json` (not listed at all). On 31 Dec 2026 it stopped again, on a task store's
`tasks/STATE.md`: the test that was to prevent it checked a hand-written list of example paths, and
the task index was not on that list either. So the tests at the end of this file no longer trust
a list: one runs the real task generator and looks at what it wrote, and one reads the memory of
the brain the tests run in and finds every file that says it is generated.

The repository and the board generators here are invented; the task generator is the real one
(`/shared/skills/tasks/`), run on invented records; the fixture is `test_session.SessionTests`'.
Run from the brain root:
    python -m unittest discover -s shared/skills/repository-preflight/tests -v
"""

from __future__ import annotations

import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

import test_session
from test_session import HAS_GIT, commit_all, git, session, write

import stamp  # noqa: E402  (its GENERATED_RE is the one test of "this file says it is generated")

BRAIN = session.sync.brain_root(Path(__file__).resolve().parent)
TASKS = Path(__file__).resolve().parents[2] / "tasks" / "scripts" / "tasks.py"       # a core sibling skill
# In the throwaway brain the generator's path holds this launcher, which runs the real script.
LAUNCHER = """import runpy, sys
real = {real!r}
sys.path.insert(0, real.rsplit("/", 1)[0])
sys.argv[0] = real
runpy.run_path(real, run_name="__main__")
"""
SILENT_FAILURE = "print('STATE.md: not regenerated (invented fault); run `tasks.py state --store x`')\n"
NODE = ("---\nid: pond-readme\ntitle: Pond\ntype: node_readme\nnode_type: project\n"
        "created: 2026-03-01T09:00:00+10:00\n---\n\n# Pond\n")
POND = "projects/pond/tasks"


def record(number: int, title: str) -> str:
    """An invented task record (SMART-RULE-0008), as the tasks skill's own tests write one."""
    stamp_ = "2026-03-01T09:00:00+10:00"
    return (f"---\nid: TASK-example-2026-{number:04d}\ntitle: {title}\ntype: task\nschema_version: 0.2\n"
            f"contract: /CONTRACT.md\nstatus: ready\nowner: Example\nauthor: example\npriority: normal\n"
            f"created: {stamp_}\nupdated: {stamp_}\ndue: null\nnext_review: null\nwaiting_on: null\n"
            f"project_refs: []\n---\n\n# {title}\n\n## History\n\n- {stamp_} – example: captured\n")


def run_tasks(root: Path, *args: str) -> str:
    done = subprocess.run([sys.executable, str(TASKS), *args], cwd=root, capture_output=True, text=True,
                          encoding="utf-8", errors="replace")
    return done.stdout + done.stderr

# Stand-ins for the owner-board generators, as they lay out their files: the directory and the
# owner's page of a repository board (build_boards.py); a memory board's page and state.json,
# then the directory again (build_status.py --all).
BOARDS = """import pathlib
memory = pathlib.Path("memory")
notes = ", ".join(sorted(p.name for p in memory.glob("*.md")))
for rel in ("boards/index.html", "boards/projects/garden.html"):
    (memory / rel).parent.mkdir(parents=True, exist_ok=True)
    (memory / rel).write_text("built from " + notes + "\\n", encoding="utf-8")
"""
STATUS = """import pathlib, runpy
memory = pathlib.Path("memory")
notes = ", ".join(sorted(p.name for p in memory.glob("*.md")))
folder = memory / "projects" / "pond" / "status"
folder.mkdir(parents=True, exist_ok=True)
(folder / "status.html").write_text("built from " + notes + "\\n", encoding="utf-8")
(folder / "state.json").write_text('{"built from": "' + notes + '"}\\n', encoding="utf-8")
runpy.run_path("shared/skills/owner-board/scripts/build_boards.py")
"""
NESTED = ("boards/projects/garden.html", "projects/pond/status/state.json", "projects/pond/status/status.html")


@unittest.skipUnless(HAS_GIT, "git is not installed")
class GeneratedFilesTests(unittest.TestCase):
    setUp = test_session.SessionTests.setUp
    tearDown = test_session.SessionTests.tearDown
    start = test_session.SessionTests.start
    finish = test_session.SessionTests.finish
    on_origin = test_session.SessionTests.on_origin

    def install_generators(self) -> None:
        """Put both generators on origin's mechanics and in the shared checkout, as a merge left them."""
        seed = self.base / "seed-mechanics"
        write(seed / "shared/skills/owner-board/scripts/build_boards.py", BOARDS)
        write(seed / "shared/skills/owner-board/scripts/build_status.py", STATUS)
        commit_all(seed, "generators")
        git(seed, "push", "-q", "origin", "main")
        git(self.shared, "pull", "-q", "--ff-only")

    def both_rebuild(self) -> None:
        """Two sessions each add a note and rebuild every generated page, as each finish does."""
        self.install_generators()
        a, b = self.start("alpha"), self.start("beta")
        for copy, name in ((a, "alpha"), (b, "beta")):
            write(copy / "memory" / f"{name}.md", name + "\n")
            write(copy / "memory" / "boards" / "index.html", f"{name}'s build\n")
            for rel in NESTED:
                write(copy / "memory" / rel, f"{name}'s build\n")
            commit_all(copy / "memory", name)
        self.assertEqual(self.finish("alpha")[0], 0)

    def test_a_finish_whose_copy_and_main_both_rebuilt_every_page_completes(self):
        self.both_rebuild()
        code, out = self.finish("beta")
        self.assertEqual(code, 0, out)
        self.assertNotIn("conflict left", out)
        for rel in NESTED:
            self.assertIn(rel, out)                                         # named as rebuilt
        notes = "LOG.md, alpha.md, beta.md, notes.md"
        self.assertEqual(self.on_origin("memory", "boards/projects/garden.html"), "built from " + notes)
        self.assertEqual(self.on_origin("memory", "projects/pond/status/state.json"), '{"built from": "' + notes + '"}')
        self.assertEqual(git(self.base / "memory.git", "show", "main:boards/index.html"), "built from " + notes)

    def test_control_the_table_before_the_fix_leaves_the_conflict(self):
        """The table as it was on 7 Nov 2026: the same finish stops on the nested pages."""
        before = {"memory": [
            ("boards/*.html", ["python", "shared/skills/owner-board/scripts/build_boards.py", "--no-fetch"]),
            ("projects/*/status/status.html", ["python", "shared/skills/owner-board/scripts/build_status.py", "--no-fetch"]),
        ]}
        with mock.patch.dict(session.GENERATED, before):
            self.both_rebuild()
            code, out = self.finish("beta")
        self.assertEqual(code, 1)
        self.assertIn("conflict left for the session to resolve", out)
        self.assertIn("boards/projects/garden.html", out)
        self.assertIn("projects/pond/status/state.json", out)

    def test_example_pages_of_each_generator_are_in_the_table(self):
        """Examples only, for the pages that carry no mark of their own (HTML, JSON). It cannot find a
        file nobody thought of: the two tests of FoundNotListedTests do that for what can be found."""
        patterns = [pattern for pattern, _ in session.GENERATED["memory"]]
        for rel in ("boards/index.html", "boards/personal.html", "boards/projects/orchard.html",
                    "projects/example-pond/status/state.json", "projects/example-pond/status/status.html",
                    "projects/a/b/status/status.html", "skills/release-notes/pages/example-app.testing.html",
                    "projects/example/data/learning/board.md", "projects/example/data/learning/index.md",
                    "tasks/STATE.md", "projects/a/b/tasks/STATE.md"):
            with self.subTest(rel=rel):
                self.assertTrue(any(Path(rel).match(p) for p in patterns), rel)
        for rel in ("notes.md", "STATE.md", "projects/pond/STATE.md", "tasks/open/TASK-example-2026-0001.md"):
            self.assertFalse(any(Path(rel).match(p) for p in patterns), rel)     # hand-written: never rebuilt

    # ------------------------------------------------------------ the task index (31 Dec 2026)

    def install_task_generator(self) -> None:
        """The task generator on origin's mechanics, and two task stores on origin's memory: the
        owner's and one node's, each with one record."""
        seed = self.base / "seed-mechanics"
        write(seed / "shared/skills/tasks/scripts/tasks.py", LAUNCHER.format(real=TASKS.as_posix()))
        commit_all(seed, "task generator")
        git(seed, "push", "-q", "origin", "main")
        git(self.shared, "pull", "-q", "--ff-only")
        memory = self.base / "seed-memory"
        write(memory / "projects/pond/README.md", NODE)
        write(memory / "tasks/open/TASK-example-2026-0001-first.md", record(1, "First"))
        write(memory / f"{POND}/open/TASK-example-2026-0002-second.md", record(2, "Second"))
        commit_all(memory, "stores")
        git(memory, "push", "-q", "origin", "main")
        git(self.shared / "memory", "pull", "-q", "--ff-only")

    def both_add_a_task_to_the_pond(self) -> None:
        """Two sessions each add a task to the node's store and regenerate its index, as `tasks.py new` does."""
        a, b = self.start("alpha"), self.start("beta")
        for copy, number, name in ((a, 3, "alpha"), (b, 4, "beta")):
            write(copy / "memory" / POND / "open" / f"TASK-example-2026-{number:04d}-{name}.md", record(number, name))
            said = run_tasks(copy, "state")
            self.assertIn(f"STATE.md: regenerated for /memory/{POND}", said)
            commit_all(copy / "memory", name)
        self.assertEqual(self.finish("alpha")[0], 0)

    def test_a_task_index_both_sides_regenerated_is_rebuilt_for_that_store_only(self):
        self.install_task_generator()
        self.both_add_a_task_to_the_pond()
        ran: list[list[str]] = []
        real = session.run_child
        with mock.patch.object(session, "run_child", side_effect=lambda command, cwd: (ran.append(command), real(command, cwd))[1]):
            code, out = self.finish("beta")
        self.assertEqual(code, 0, out)
        self.assertNotIn("conflict left", out)
        self.assertIn(f"rebuilt {POND}/STATE.md", out)
        index = self.on_origin("memory", f"{POND}/STATE.md")
        for number in (2, 3, 4):                                       # both sessions' tasks, and the one before
            self.assertIn(f"TASK-example-2026-{number:04d}", index)
        self.assertIn("## Open tasks (3)", index)
        states = [command[-3:] for command in ran if "tasks.py" in " ".join(command)]
        self.assertEqual(states, [["state", "--store", f"/memory/{POND}"]])   # never every store: that writes project repositories

    def test_control_without_the_table_entry_the_task_index_stops_the_finish_and_is_named_as_generated(self):
        """The table as it was on 31 Dec 2026. The message now says what kind of file was left."""
        self.install_task_generator()
        before = {"memory": [row for row in session.GENERATED["memory"] if row[0] != "tasks/STATE.md"]}
        with mock.patch.dict(session.GENERATED, before):
            self.both_add_a_task_to_the_pond()
            code, out = self.finish("beta")
        self.assertEqual(code, 1)
        self.assertIn("conflict left for the session to resolve", out)
        self.assertIn(f"{POND}/STATE.md (a generated file that session.py's GENERATED table does not list", out)

    def test_a_generator_that_exits_0_without_writing_does_not_count_as_a_rebuild(self):
        self.install_task_generator()
        self.both_add_a_task_to_the_pond()
        write(self.base / "sessions" / "beta" / "shared/skills/tasks/scripts/tasks.py", SILENT_FAILURE)
        commit_all(self.base / "sessions" / "beta", "a generator that fails quietly")
        code, out = self.finish("beta")
        self.assertEqual(code, 1, out)
        self.assertIn("did not rebuild: STATE.md: not regenerated (invented fault)", out)


def says_generated(path: Path) -> bool:
    """Whether a Markdown file's front matter says it is generated, by stamp.py's own test."""
    try:
        lines = path.read_text(encoding="utf-8", errors="replace").splitlines()
    except OSError:
        return False
    if not lines or lines[0].strip() != "---":
        return False
    for line in lines[1:]:
        if line.strip() == "---":
            return False
        if stamp.GENERATED_RE.match(line):
            return True
    return False


class FoundNotListedTests(unittest.TestCase):
    """The table against what the generators write, found and not remembered."""

    def listed(self, rel: str) -> bool:
        return any(Path(rel).match(pattern) for pattern, _ in session.GENERATED["memory"])

    def test_every_file_the_task_generator_writes_is_in_the_table(self):
        """The real `tasks.py state` on an invented brain: whatever it creates must be in the table."""
        with tempfile.TemporaryDirectory(prefix="generated-") as d:
            root = Path(d)
            write(root / "CONTRACT.md", "# contract\n")
            memory = root / "memory"
            write(memory / "projects/pond/README.md", NODE)
            write(memory / "projects/pond/reeds/README.md", NODE.replace("pond-readme", "reeds-readme"))
            write(memory / "tasks/open/TASK-example-2026-0001-first.md", record(1, "First"))
            write(memory / f"{POND}/open/TASK-example-2026-0002-second.md", record(2, "Second"))
            write(memory / "projects/pond/reeds/tasks/inbox/TASK-example-2026-0003-third.md", record(3, "Third"))
            before = {p for p in memory.rglob("*") if p.is_file()}
            said = run_tasks(root, "state")
            made = sorted(p.relative_to(memory).as_posix() for p in memory.rglob("*") if p.is_file() and p not in before)
        self.assertEqual(made, ["projects/pond/reeds/tasks/STATE.md", f"{POND}/STATE.md", "tasks/STATE.md"], said)
        for rel in made:
            self.assertTrue(self.listed(rel), f"{rel} is generated and not in session.GENERATED")

    @unittest.skipUnless(HAS_GIT and BRAIN is not None and (BRAIN / "memory" / ".git").exists(),
                         "this brain has no memory checked out")
    def test_every_file_in_this_brain_s_memory_that_says_it_is_generated_is_in_the_table(self):
        """Reads paths and front matter of the memory the tests run beside, nothing else, and names
        only paths. A generated Markdown file that is new to the table fails here, on the
        computer of the owner who has it, before a merge conflict in it stops a finish."""
        memory = BRAIN / "memory"
        tracked = subprocess.run(["git", "-C", str(memory), "ls-files", "-z", "--", "*.md"], capture_output=True,
                                 text=True, encoding="utf-8", errors="replace").stdout.split("\0")
        missing = sorted(rel for rel in tracked if rel and says_generated(memory / rel) and not self.listed(rel))
        self.assertEqual(missing, [], "generated files that session.GENERATED does not list; add each with the "
                                      "command that rebuilds it")


if __name__ == "__main__":
    unittest.main()
