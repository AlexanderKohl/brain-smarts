"""`session.py start` lists long state files itself once the weekly cleanup is overdue.

Every fixture is invented. Run from the brain root:
    python -m unittest discover -s shared/skills/repository-preflight/tests -v
"""

from __future__ import annotations

import datetime
import io
import sys
import tempfile
import unittest
from contextlib import redirect_stdout
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

import cleanup  # noqa: E402
import session  # noqa: E402
import state  # noqa: E402

DUE = datetime.date(2026, 1, 5)
NAMES = "Run python shared/skills/repository-preflight/scripts/cleanup.py from the brain root."


def record(body: str = NAMES, reminder: str = "true") -> str:
    return f"---\nid: TASK-example\nreminder: {reminder}\nnext_review: {DUE}\n---\n\n{body}\n"


class OverdueLongFilesTests(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = tempfile.TemporaryDirectory()
        self.root = Path(self.folder.name)
        self.repo = SimpleNamespace(repository="example-app", checkout=self.root / "example-app", branch="main")
        self.sizes = {"STATE.md": state.LIMIT + 1, "KNOWLEDGE.md": 10}
        self.fetched: list[Path] = []
        for name, stand_in in (
            ("projects", lambda root: [self.repo]),
            ("run", lambda repo, *args, **_: self.fetched.append(repo)),
            ("git", lambda repo, *args, **_: "x" * self.sizes[args[-1].rsplit("/", 1)[-1]]),
        ):
            patch = mock.patch.object(cleanup, name, stand_in)
            patch.start()
            self.addCleanup(patch.stop)
        self.addCleanup(self.folder.cleanup)

    def write(self, text: str, store: str = "memory/projects/example/tasks") -> None:
        path = self.root / store / "recurring" / "TASK-example.md"
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def lines(self, days: int) -> list[str]:
        return cleanup.overdue_long_files(self.root, DUE + datetime.timedelta(days=days))

    def test_three_days_late_names_the_long_file_and_how_to_clear_it(self) -> None:
        self.write(record())
        found = self.lines(3)
        self.assertIn("3 days overdue", found[0])
        self.assertIn("example-app:brain/STATE.md on origin/main", found[1])
        self.assertIn("state.py", found[-1])
        self.assertEqual(self.fetched, [self.repo.checkout])

    def test_two_days_late_says_nothing_and_fetches_nothing(self) -> None:
        self.write(record())
        self.assertEqual(self.lines(2), [])
        self.assertEqual(self.fetched, [])

    def test_late_with_no_long_file_says_nothing(self) -> None:
        self.write(record())
        self.sizes["STATE.md"] = 10
        self.assertEqual(self.lines(30), [])

    def test_the_brain_wide_task_store_is_read_too(self) -> None:
        self.write(record(), "memory/tasks")
        self.assertTrue(self.lines(3))

    def test_another_reminder_or_none_is_not_the_cleanup(self) -> None:
        self.assertEqual(self.lines(30), [])
        self.write(record("Water the plants."))
        self.assertEqual(self.lines(30), [])
        self.write(record(reminder="false"))
        self.assertEqual(self.lines(30), [])

    def test_a_check_that_fails_is_said_and_never_stops_the_start(self) -> None:
        out = io.StringIO()
        with mock.patch.object(cleanup, "overdue_long_files", side_effect=OSError("no disk")), redirect_stdout(out):
            session.print_long_files(self.root)
        self.assertIn("could not be checked (OSError: no disk)", out.getvalue())


if __name__ == "__main__":
    unittest.main()
