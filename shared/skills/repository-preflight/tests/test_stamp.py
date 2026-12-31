"""The commit writes the time (CONTRACT §8.2): stamp.py, and the hooks that run it.

The commits here are real: Git runs the brain's own hooks.py in an invented brain whose preflight is
a stand-in. Run from the brain root:
    python -m unittest discover -s shared/skills/repository-preflight/tests -v
"""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from datetime import datetime, timedelta, timezone
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))

import project_hook  # noqa: E402
import session  # noqa: E402
import stamp  # noqa: E402

NOW = "2026-01-05T12:00:00+10:00"
OLD = "2025-11-01T08:00:00+10:00"
READY = shutil.which("git") and shutil.which("sh")


def at(**gap: int) -> str:
    return (datetime.fromisoformat(NOW) - timedelta(**gap)).isoformat()


def note(updated: str = OLD, body: str = "text\n", extra: str = "", created: str = OLD) -> str:
    return f"---\nid: example\n{extra}created: {created}\nupdated: {updated}\n---\n\n{body}"


class StampedTextTests(unittest.TestCase):
    def updated(self, value: str, before: str | None = OLD, extra: str = "") -> str:
        return stamp.updated_of(stamp.stamped(note(value, extra=extra), NOW, note(before) if before else None))

    def test_a_time_left_untouched_is_brought_up_to_date(self):
        self.assertEqual(self.updated(OLD), NOW)

    def test_utc_labelled_with_the_local_offset_is_corrected(self):
        self.assertEqual(self.updated(at(hours=10)), NOW)

    def test_a_time_ahead_of_the_clock_is_corrected(self):
        self.assertEqual(self.updated(at(minutes=-1)), NOW)

    def test_a_fresh_time_from_a_script_is_kept_up_to_an_hour(self):
        self.assertEqual(self.updated(at(minutes=20)), at(minutes=20))
        self.assertEqual(self.updated(at(hours=1)), at(hours=1))
        self.assertEqual(self.updated(at(hours=1, seconds=1)), NOW)

    def test_a_second_change_within_the_hour_gets_its_own_time(self):
        self.assertEqual(self.updated(at(minutes=20), before=at(minutes=20)), NOW)

    def test_an_unreadable_or_empty_time_is_replaced(self):
        for value in ("2026-01-05", "", "null", "'{{now}}'"):
            self.assertEqual(self.updated(value), NOW, value)

    def test_created_changes_only_where_it_asks_for_the_time(self):
        self.assertIn(f"created: {OLD}\n", stamp.stamped(note(), NOW))
        self.assertIn(f"created: {NOW}\n", stamp.stamped(note(created="{{now}}"), NOW))

    def test_the_time_is_filled_in_only_where_a_timestamp_stands(self):
        body = ("## {{now}} (event)\n\n### Thread – checkpoint {{now}}\n\n- {{now}} – example: done\n  1. {{now}} later\n"
                "A sentence about {{now}}.\n- a word before {{now}}\n## Writing `{{now}}`\n```\n## {{now}}\n```\n\n    - {{now}} – code\n## {{now}}\n")
        done = stamp.stamped(note(body=body), NOW).split("---\n\n", 1)[1]
        self.assertEqual(done, (f"## {NOW} (event)\n\n### Thread – checkpoint {NOW}\n\n- {NOW} – example: done\n  1. {NOW} later\n"
                                "A sentence about {{now}}.\n- a word before {{now}}\n## Writing `{{now}}`\n```\n## {{now}}\n```\n\n    - {{now}} – code\n"
                                f"## {NOW}\n"))
        self.assertTrue(stamp.unfilled(note(body=body)))
        self.assertFalse(stamp.unfilled(note(body=done)))

    def test_a_task_record_takes_the_time_of_its_newest_history_entry(self):
        body = f"## History\n\n- {at(hours=5)} – example: made\n- {at(hours=3)} – example: changed\n"
        self.assertEqual(stamp.updated_of(stamp.stamped(note(at(hours=9), body, "type: task\n"), NOW)), at(hours=3))
        body += "- {{now}} – example: changed again\n"
        self.assertEqual(stamp.updated_of(stamp.stamped(note(at(hours=9), body, "type: task\n"), NOW)), NOW)


    def test_a_task_record_with_two_history_sections_still_gets_its_time(self):
        body = f"## History\n\n- {at(hours=5)} – example: made\n\n## Notes\n\ntext\n\n## History\n\n- {at(hours=3)} – example: changed\n"
        self.assertEqual(stamp.updated_of(stamp.stamped(note(at(hours=9), body, "type: task\n"), NOW)), at(hours=3))

    def test_the_quotes_around_a_time_stay(self):
        self.assertIn(f'updated: "{NOW}"\n', stamp.stamped(note(f'"{OLD}"'), NOW))


class LaterUpdatedTests(unittest.TestCase):
    def conflict(self, ours: str, theirs: str) -> str:
        return note().replace(f"updated: {OLD}\n", f"<<<<<<< HEAD\n{ours}=======\n{theirs}>>>>>>> main\n")

    def test_the_later_time_stands_whichever_side_has_it(self):
        early, late = f"updated: {at(hours=2)}\n", "updated: 2026-01-05T01:30:00Z\n"      # 11:30 at +10:00
        for sides in ((early, late), (late, early)):
            self.assertEqual(stamp.updated_of(stamp.later_updated(self.conflict(*sides))), "2026-01-05T01:30:00Z")

    def test_a_conflict_over_anything_else_is_left(self):
        line = f"updated: {at(hours=2)}\n"
        self.assertIsNone(stamp.later_updated(self.conflict(line, "title: other\n" + line)))
        both = self.conflict(line, f"updated: {NOW}\n") + "<<<<<<< HEAD\none\n=======\ntwo\n>>>>>>> main\n"
        self.assertIsNone(stamp.later_updated(both))
        self.assertIsNone(stamp.later_updated(note()))


@unittest.skipUnless(READY, "git and sh are needed")
class CommitTests(unittest.TestCase):
    """Real commits through the real hooks."""

    def setUp(self):
        # A run from inside a Git hook must not reach that repository.
        patch = mock.patch.dict(os.environ, {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}, clear=True)
        patch.start()
        self.addCleanup(patch.stop)
        folder = tempfile.TemporaryDirectory(ignore_cleanup_errors=True)
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name) / "brain"
        self.write("CONTRACT.md", "contract\n")
        self.write("memory/OWNER.md", "---\ntimezone: UTC\n---\n")
        self.write("shared/skills/repository-preflight/scripts/preflight.py",
                   "import pathlib, sys\nsys.exit(pathlib.Path('REFUSE').exists())\n")
        self.git("init", "-q", "-b", "work")
        self.git("config", "core.autocrlf", "false")
        for name in ("pre-commit", "post-commit"):
            hook = self.root / ".git" / "hooks" / name
            hook.parent.mkdir(exist_ok=True)
            hook.write_text(f'#!/bin/sh\nexec "{Path(sys.executable).as_posix()}" "{(SCRIPTS / "hooks.py").as_posix()}" {name}\n',
                            encoding="utf-8", newline="\n")
            hook.chmod(0o755)
        self.write("a.md", note(body="one\n"))
        self.write("b.md", note(body="one\n"))
        self.git("add", "-A")
        self.git("commit", "-q", "--no-verify", "-m", "start")

    def git(self, *args: str, ok: bool = True) -> str:
        done = subprocess.run(["git", "-c", "user.name=Sam Example", "-c", "user.email=sam@example.com",
                               "-c", "commit.gpgsign=false", *args], cwd=self.root, capture_output=True, text=True,
                              encoding="utf-8")
        self.assertEqual(done.returncode == 0, ok, done.stdout + done.stderr)
        return done.stdout

    def write(self, name: str, text: str) -> Path:
        path = self.root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(text.encode("utf-8"))
        return path

    def read(self, name: str) -> str:
        return (self.root / name).read_bytes().decode("utf-8")

    def committed(self, name: str) -> str:
        return self.git("show", f"HEAD:{name}")

    def assertFresh(self, text: str):
        value = stamp.parse(stamp.updated_of(text))
        self.assertIsNotNone(value, text)
        self.assertLess(abs(datetime.now(timezone.utc) - value), timedelta(minutes=2))

    def test_the_commit_sets_the_time_in_the_commit_and_in_the_file(self):
        self.write("a.md", note(body="two\n## {{now}}\n"))
        self.git("commit", "-q", "-a", "-m", "change")
        self.assertFresh(self.committed("a.md"))
        self.assertNotIn("{{now}}", self.committed("a.md"))
        self.assertEqual(self.read("a.md"), self.committed("a.md"))
        self.assertIn(OLD, self.committed("b.md"))                 # not part of the change
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_a_commit_of_named_files_leaves_the_index_clean_and_other_staged_work_alone(self):
        self.write("a.md", note(body="two\n"))
        self.write("b.md", note(body="two\n"))
        self.git("add", "b.md")
        self.git("commit", "-q", "-m", "only a", "--", "a.md")
        self.assertFresh(self.committed("a.md"))
        self.assertEqual(self.git("status", "--porcelain"), "M  b.md\n")
        self.assertIn(OLD, self.git("show", ":b.md"))

    def test_a_partly_staged_file_keeps_its_unstaged_part_out_of_the_commit(self):
        self.write("a.md", note(body="staged\n"))
        self.git("add", "a.md")
        self.write("a.md", note(body="staged\nnot staged\n"))
        self.git("commit", "-q", "-m", "part")
        self.assertFresh(self.committed("a.md"))
        self.assertNotIn("not staged", self.committed("a.md"))
        self.assertEqual(self.read("a.md"), note(body="staged\nnot staged\n"))

    def test_a_refused_commit_tried_again_keeps_the_time_it_was_given(self):
        self.write("a.md", note(body="two\n"))
        self.write("REFUSE", "")
        self.git("add", "a.md")
        self.git("commit", "-q", "-m", "refused", ok=False)
        given = stamp.updated_of(self.read("a.md"))
        self.assertFresh(self.read("a.md"))
        (self.root / "REFUSE").unlink()
        self.git("commit", "-q", "-m", "again")
        self.assertEqual(stamp.updated_of(self.committed("a.md")), given)

    def test_what_is_left_alone(self):
        self.write("skill/VERSION-LEDGER.json", "{}\n")
        kept = {"made.md": note(extra="generated_by: example\n"), "index.md": note(extra="type: generated\n"),
                "templates/t.md": note("{{now}}"), "_TEMPLATE.md": note("{{now}}"), "raw/2026/evidence.md": note("{{now}}"),
                "skill/README.md": note(), "skill/docs/deep.md": note()}
        for name, text in kept.items():
            self.write(name, text)
        self.git("mv", "a.md", "moved.md")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "exempt")
        for name, text in {**kept, "moved.md": note(body="one\n")}.items():
            self.assertEqual(self.committed(name), text, name)

    def test_a_moved_and_changed_file_is_stamped(self):
        long = "".join(f"line {n}\n" for n in range(40))
        self.write("a.md", note(body=long))
        self.git("commit", "-q", "--no-verify", "-a", "-m", "long")
        self.git("mv", "a.md", "moved.md")
        self.write("moved.md", note(body=long + "more\n"))
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "moved")
        self.assertFresh(self.committed("moved.md"))

    def test_a_commit_that_finishes_a_merge_keeps_both_sides_times(self):
        self.git("checkout", "-q", "-b", "other")
        self.write("b.md", note(at(hours=9), "theirs\n"))
        self.git("commit", "-q", "--no-verify", "-a", "-m", "theirs")
        self.git("checkout", "-q", "work")
        self.write("a.md", note(at(hours=8), "ours\n"))
        self.git("commit", "-q", "--no-verify", "-a", "-m", "ours")
        self.git("merge", "-q", "--no-commit", "--no-ff", "other")
        self.git("commit", "-q", "-m", "merged")
        self.assertIn(at(hours=9), self.committed("b.md"))

    def test_a_step_of_a_rebase_keeps_the_times_it_replays(self):
        self.git("checkout", "-q", "-b", "other")
        self.write("a.md", note(at(hours=9), "theirs\n"))
        self.git("commit", "-q", "--no-verify", "-a", "-m", "theirs")
        self.git("checkout", "-q", "work")
        self.write("a.md", note(at(hours=8), "ours\n"))
        self.git("commit", "-q", "--no-verify", "-a", "-m", "ours")
        self.git("checkout", "-q", "other")
        self.git("rebase", "work", ok=False)
        self.write("a.md", note(at(hours=9), "both\n"))
        self.git("add", "a.md")
        self.git("commit", "-q", "-m", "theirs, settled")
        self.assertIn(at(hours=9), self.committed("a.md"))
        self.git("rebase", "--continue")

    def test_names_with_spaces_and_accents_line_endings_and_an_odd_byte(self):
        self.write("a folder/é [1].md", note(body="two\n").replace("\n", "\r\n"))
        (self.root / "odd.md").write_bytes(b"---\nupdated: x\n---\n\xff\n")
        self.git("add", "-A")
        self.git("commit", "-q", "-m", "names")
        text = self.read("a folder/é [1].md")
        self.assertFresh(text)
        self.assertEqual(text.count("\n"), text.count("\r\n"))
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_a_checkout_that_turns_lf_into_crlf_keeps_its_line_endings(self):
        self.git("config", "core.autocrlf", "true")
        self.write("a.md", note(body="two\n").replace("\n", "\r\n"))
        self.git("commit", "-q", "-a", "-m", "crlf")
        self.assertFresh(self.committed("a.md"))
        text = self.read("a.md")
        self.assertEqual(stamp.updated_of(text), stamp.updated_of(self.committed("a.md")))
        self.assertEqual(text.count("\n"), text.count("\r\n"))
        self.assertEqual(self.git("status", "--porcelain"), "")

    def test_the_first_commit_of_a_repository(self):
        shutil.rmtree(self.root / ".git" / "refs" / "heads")
        (self.root / ".git" / "refs" / "heads").mkdir()
        self.git("commit", "-q", "-m", "first")
        self.assertFresh(self.committed("a.md"))

    def test_session_finish_settles_a_conflict_over_the_time_alone(self):
        self.git("checkout", "-q", "-b", "other")
        self.write("a.md", note(at(hours=1), "one\n"))
        self.git("commit", "-q", "--no-verify", "-a", "-m", "theirs")
        self.git("checkout", "-q", "work")
        self.write("a.md", note(at(hours=2), "one\n"))
        self.git("commit", "-q", "--no-verify", "-a", "-m", "ours")
        self.git("merge", "-q", "other", ok=False)
        self.assertIn("<<<<<<<", self.read("a.md"))
        self.assertEqual(session.rebuild(self.root, "memory", self.root, ["a.md"]), [])
        self.assertEqual(stamp.updated_of(self.read("a.md")), at(hours=1))
        self.assertEqual(self.git("diff", "--name-only", "--diff-filter=U"), "")

    def test_a_project_repository_is_stamped_in_its_brain_folder_only(self):
        # The brain here is the real one: its preflight refuses a repository it does not know, so
        # only the stamping block is run, as the installed hook runs it.
        project = self.root.parent / "example-project"
        shutil.copytree(self.root / ".git", project / ".git", ignore=shutil.ignore_patterns("hooks"))
        self.root = project
        for name in ("brain/STATE.md", "docs/guide.md"):
            self.write(name, note())
        self.git("add", "-A")
        for name in ("a.md", "b.md"):
            self.assertFalse((project / name).exists())
        subprocess.run([sys.executable, str(SCRIPTS / "stamp.py"), "staged", "--repo", str(project), "--folder", "brain"],
                       check=True, capture_output=True)
        self.assertFresh(self.git("show", ":brain/STATE.md"))
        self.assertIn(OLD, self.git("show", ":docs/guide.md"))


@unittest.skipUnless(READY, "git and sh are needed")
class ProjectBlockTests(unittest.TestCase):
    def test_an_older_block_is_replaced_and_the_rest_of_the_hook_stays(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder) / "pre-commit"
            mark = project_hook.PROJECT_MARK
            target.write_text(f"#!/bin/sh\n# {mark}: installed before\nold line\n# end {mark}\necho mine\n", encoding="utf-8")
            self.assertTrue(project_hook.put_block(target, mark, project_hook.PROJECT_BLOCK))
            text = target.read_text(encoding="utf-8")
            self.assertNotIn("old line", text)
            self.assertIn("stamp.py", text)
            self.assertTrue(text.endswith("echo mine\n"))
            self.assertFalse(project_hook.put_block(target, mark, project_hook.PROJECT_BLOCK))


if __name__ == "__main__":
    unittest.main()
