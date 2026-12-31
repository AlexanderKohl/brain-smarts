"""The preflight refuses a typed time that is off, and a `{{now}}` no hook replaced (CONTRACT §8.2).

Every fixture is invented. Run from the brain root:
    python -m unittest discover -s shared/skills/repository-preflight/tests -v
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import preflight  # noqa: E402
import task_check  # noqa: E402
import task_stores  # noqa: E402
from test_preflight import TS, Brain, md  # noqa: E402

NOW = datetime(2026, 1, 5, 12, 0, 0, tzinfo=timezone(timedelta(hours=10)))


def at(**gap: int) -> str:
    return (NOW - timedelta(**gap)).isoformat(timespec="seconds")


def created(text: str, value: str) -> str:
    return text.replace(f"created: {TS}", f"created: {value}")


@unittest.skipUnless(shutil.which("git"), "git is needed")
class TypedTimesTests(unittest.TestCase):
    def setUp(self) -> None:
        for patch in (mock.patch.dict(os.environ, {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}, clear=True),
                      mock.patch.object(preflight, "clock", lambda: NOW)):
            patch.start()
            self.addCleanup(patch.stop)
        self.brain = Brain()
        self.addCleanup(self.brain.close)
        self.memory = self.brain.root / "memory"
        self.brain.write(".gitignore", "memory/\n")
        self.log = md("memory-log", f"## {at(days=3)}\n\n- Before.\n", type="log")
        self.brain.write("memory/LOG.md", self.log)
        self.git("init", "-q", "-b", "main")
        self.commit("start")

    def git(self, *args: str, ok: bool = True) -> None:
        done = subprocess.run(["git", "-c", "user.name=Sam Example", "-c", "user.email=sam@example.com",
                               "-c", "commit.gpgsign=false", *args], cwd=self.memory, capture_output=True, text=True)
        self.assertEqual(done.returncode == 0, ok, done.stderr)

    def commit(self, message: str) -> None:
        self.git("add", "-A")
        self.git("commit", "-q", "-m", message)

    def errors(self, *words: str, whole: bool = False) -> list[str]:
        """The faults found by the reading of the files and the time checks; `whole` runs every check."""
        root, result = self.brain.root, preflight.Result()
        if whole:
            result = self.brain.run()
        else:
            preflight.validate_brain_times(root, preflight.validate_markdown(root, preflight.markdown_paths(root), result), result)
        return [e for e in result.errors if any(w in e for w in words or ("behind the clock", "the hook did not run"))]

    def test_a_new_file_created_hours_ago_is_refused_until_it_says_where_the_time_comes_from(self) -> None:
        self.brain.write("memory/new.md", created(md("new"), at(hours=10)))
        found = self.errors(whole=True)
        self.assertEqual(len(found), 1, found)
        self.assertIn("/memory/new.md: created", found[0])
        self.assertIn("10 h 0 min behind", found[0])
        self.brain.write("memory/new.md", created(md("new", created_from="the paper it was copied from"), at(hours=10)))
        self.assertEqual(self.errors(), [])

    def test_the_hour_is_the_limit(self) -> None:
        self.brain.write("memory/new.md", created(md("new"), at(hours=1)))
        self.assertEqual(self.errors(), [])
        self.brain.write("memory/new.md", created(md("new"), at(hours=1, seconds=1)))
        self.assertEqual(len(self.errors()), 1)

    def test_only_a_new_log_heading_is_judged_and_an_event_may_be_old(self) -> None:
        self.brain.write("memory/LOG.md", self.log + f"\n## {at(minutes=30)}\n\n- Now.\n\n## {at(days=1)} (event)\n\n- A call.\n")
        self.assertEqual(self.errors(), [])
        self.brain.write("memory/LOG.md", self.log + f"\n## {at(hours=10)} – typed\n\n- Wrong.\n")
        found = self.errors()
        self.assertEqual(len(found), 1, found)
        self.assertIn(f"/memory/LOG.md: log heading {at(hours=10)}", found[0])

    def test_a_committed_or_moved_file_is_not_new(self) -> None:
        self.brain.write("memory/old.md", created(md("old", "body\n" * 30), at(days=9)))
        self.commit("old")
        self.assertEqual(self.errors(), [])
        self.git("mv", "old.md", "moved.md")
        self.assertEqual(self.errors(), [])

    def test_what_a_merge_brings_in_is_not_new(self) -> None:
        self.git("checkout", "-q", "-b", "other")
        self.brain.write("memory/theirs.md", created(md("theirs"), at(days=2)))
        self.brain.write("memory/LOG.md", self.log + f"\n## {at(days=2)}\n\n- Theirs.\n")
        self.commit("theirs")
        self.git("checkout", "-q", "main")
        self.brain.write("memory/ours.md", created(md("ours"), at(days=2)))
        self.commit("ours")
        self.git("merge", "-q", "--no-commit", "--no-ff", "other")
        self.assertEqual(self.errors(), [])

    def test_now_counts_as_a_time_before_the_commit_and_is_refused_in_one(self) -> None:
        self.brain.write("memory/new.md", created(md("new"), "{{now}}").replace(f"updated: {TS}", "updated: {{now}}"))
        self.brain.write("memory/LOG.md", self.log + "\n## {{now}}\n\n- Now.\n")
        self.assertEqual(self.errors("new.md", "LOG.md"), [])
        self.commit("without the hook")
        found = self.errors()
        self.assertEqual(len(found), 2, found)
        self.brain.write("memory/new.md", created(md("new"), at(minutes=1)))     # repaired, not yet committed
        self.assertEqual(len(self.errors()), 1)

    def test_now_is_found_in_a_folder_and_before_the_first_commit_too(self) -> None:
        self.brain.write("memory/projects/example/deep.md", created(md("deep"), "{{now}}"))
        self.commit("without the hook")
        self.assertEqual(len(self.errors()), 1)
        self.assertIn("/memory/projects/example/deep.md", self.errors()[0])
        shutil.rmtree(self.memory / ".git" / "refs" / "heads")
        (self.memory / ".git" / "refs" / "heads").mkdir()
        self.brain.write("memory/projects/example/deep.md", created(md("deep"), at(hours=10)))
        self.git("add", "-A")
        self.assertTrue(any("deep.md: created" in e for e in self.errors()))

    def test_run_from_a_hook_each_repository_answers_for_itself(self) -> None:
        """Git names the repository being committed in GIT_DIR, and the validator then asks others too."""
        committed = self.brain.root.parent / "committed"
        subprocess.run(["git", "init", "-q", str(committed)], check=True)
        self.git("commit", "-q", "--allow-empty", "-m", "history")
        script = Path(preflight.__file__)
        done = subprocess.run([sys.executable, str(script), "--root", str(self.brain.root)], capture_output=True, text=True,
                              encoding="utf-8", env={**os.environ, "GIT_DIR": str(committed / ".git"),
                                                     "GIT_INDEX_FILE": str(committed / ".git" / "index")})
        self.assertNotIn("/memory/", "\n".join(l for l in done.stdout.splitlines() if "behind the clock" in l))
        self.assertIn("Markdown files", done.stdout)

    def test_now_in_prose_or_code_and_generated_files_are_no_fault(self) -> None:
        self.brain.write("memory/prose.md", md("prose", "Agents write {{now}} or `{{now}}`.\n\n```\n## {{now}}\n```\n"))
        self.brain.write("memory/made.md", created(md("made", generated_by="/shared/example"), at(days=4)))
        self.commit("prose")
        self.brain.write("memory/made-new.md", created(md("made-new", generated_by="/shared/example"), at(days=4)))
        self.assertEqual(self.errors(), [])

    def test_a_task_record_that_asks_for_the_time_passes_before_its_commit(self) -> None:
        path = self.brain.write("memory/tasks/inbox/TASK-sam-2026-0001-example.md", created(md(
            "TASK-sam-2026-0001", "# Example\n\n## History\n\n- {{now}} – sam: made by hand\n", type="task", status="inbox",
            owner="Example Owner", author="sam"), "{{now}}"))
        store = next(s for s in task_stores.stores(self.brain.root) if s.kind == "owner")
        report = task_check.Report()
        task_check.check_store(self.brain.root, store, report, {})
        self.assertEqual([e for e in report.errors if "STATE.md" not in e], [])


if __name__ == "__main__":
    unittest.main()
