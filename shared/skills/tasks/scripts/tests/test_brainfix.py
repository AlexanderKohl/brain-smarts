"""The fixture cleans up after itself: `Brain.close` removes its folder, or fails (T38, example E39).

It looks only at the folder each test made, never at what other runs left in the temporary folder.

    python -m unittest discover -s shared/skills/tasks/scripts/tests -p "test_brainfix.py"
"""
import os
import shutil
import stat
import subprocess
import sys
import unittest

from brainfix import Brain

# Opens the file, says so, and keeps it open until its standard input ends.
HOLDER = "import sys\nheld = open(sys.argv[1])\nprint('held', flush=True)\nsys.stdin.read()\n"


class CloseTest(unittest.TestCase):
    @unittest.skipUnless(shutil.which("git"), "git is not installed")
    def test_t38_a_brain_with_git_repositories_is_gone_after_close(self):
        """T38, E39: Git's object files are read-only, and on Windows such a file is not simply deleted."""
        brain = Brain()
        clone = brain.checkout("example-app")
        objects = [path for path in (clone / ".git" / "objects").rglob("*") if path.is_file()]
        self.assertTrue(any(not path.stat().st_mode & stat.S_IWRITE for path in objects), "no read-only file to remove")
        brain.close()
        self.assertFalse(brain.tmp.exists(), f"{brain.tmp} is still there")

    @unittest.skipUnless(os.name == "nt", "only Windows keeps a file that a process holds open")
    def test_t38_close_raises_while_a_process_holds_a_file_open(self):
        """T38, E39: what a test leaves behind is an error that names the folder, never silence."""
        brain = Brain()
        held = brain.add("open", "TASK-sam-2026-0007-water-the-ferns", "held\n")
        holder = subprocess.Popen([sys.executable, "-c", HOLDER, str(held)], stdin=subprocess.PIPE,
                                  stdout=subprocess.PIPE, text=True)
        try:
            self.assertEqual(holder.stdout.readline().strip(), "held")
            with self.assertRaises(RuntimeError) as raised:
                brain.close()
            self.assertEqual(str(raised.exception), f"the test folder {brain.tmp} is still there")
        finally:
            holder.communicate()
            brain.close()
        self.assertFalse(brain.tmp.exists(), "close() did not finish once the file was free")


if __name__ == "__main__":
    unittest.main()
