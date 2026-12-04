"""The launch proof of the credential admin page (design credential-admin-page.md 1.5 and 1.9; packet 1G):
a path writable by another account, an ancestor that lets another account replace what lies below,
a link or junction anywhere, and a missing path are each named with a repair; a folder only this user,
SYSTEM and Administrators can change passes. The proof changes nothing."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import os
import shutil
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

from admin_page import launch, proof  # noqa: E402

WINDOWS = os.name == "nt"
EVERYONE = "*S-1-1-0"


def icacls(path, *args):
    subprocess.run(["icacls", str(path), *args], check=True, capture_output=True)


class Proof(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="admin-proof-"))
        self.addCleanup(self._remove)
        self.good = self.root / "good"
        self.good.mkdir()
        (self.good / "file.py").write_text("x = 1\n", "utf-8")
        self.baseline = proof.prove([self.good, self.good / "file.py"])

    def _remove(self):
        if WINDOWS:
            subprocess.run(["icacls", str(self.root), "/reset", "/T", "/Q"], capture_output=True)
        shutil.rmtree(self.root, True)

    def new_problems(self, paths):
        return [line for line in proof.prove(paths) if line not in self.baseline]

    def test_a_private_folder_adds_no_problem(self):
        self.assertEqual(self.new_problems([self.good, self.good / "file.py"]), [])

    def test_a_missing_path_is_named(self):
        missing = self.root / "missing"
        problems = self.new_problems([missing])
        self.assertTrue(any(str(missing) in line and "does not exist" in line for line in problems), problems)

    def test_a_path_another_account_may_write_is_named_with_the_repair(self):
        bad = self.root / "bad"
        bad.mkdir()
        if WINDOWS:
            icacls(bad, "/grant", EVERYONE + ":(OI)(CI)M")
        else:
            bad.chmod(0o777)
        problems = self.new_problems([bad])
        self.assertTrue(any(line.startswith(str(bad) + ":") and "Repair:" in line for line in problems), problems)

    def test_an_ancestor_another_account_may_replace_is_named(self):
        parent = self.root / "parent"
        child = parent / "child"
        child.mkdir(parents=True)
        if WINDOWS:
            icacls(parent, "/grant", EVERYONE + ":(DE,DC)")  # delete the folder, or a child of it
        else:
            parent.chmod(0o777)
        problems = self.new_problems([child])
        self.assertTrue(any(str(parent) in line and "a folder above a required path" in line for line in problems),
                        problems)

    @unittest.skipIf(WINDOWS, "the sticky bit is POSIX")
    def test_a_sticky_ancestor_passes(self):
        parent = self.root / "sticky"
        child = parent / "child"
        child.mkdir(parents=True)
        parent.chmod(0o777 | stat.S_ISVTX)
        self.assertEqual([line for line in self.new_problems([child]) if str(parent) + ":" in line], [])

    def test_a_link_or_junction_is_named(self):
        target, link = self.root / "target", self.root / "link"
        target.mkdir()
        if WINDOWS:
            import _winapi
            _winapi.CreateJunction(str(target), str(link))
        else:
            os.symlink(target, link)
        problems = self.new_problems([link / "inside"])
        self.assertTrue(any(str(link) in line and "link or junction" in line for line in problems), problems)

    def test_a_file_granted_to_another_account_inside_a_private_folder_is_named(self):
        """A file keeps its own access list: a module another account may write stops the launch even
        when every folder on the way is private, because the launcher proves each file (code_paths)."""
        scripts = self.root / "scripts"
        module = scripts / "package" / "module.py"
        module.parent.mkdir(parents=True)
        module.write_text("x = 1\n", "utf-8")
        if WINDOWS:
            icacls(module, "/grant", EVERYONE + ":(W)")  # on the file alone; the folders stay private
        else:
            module.chmod(0o666)
        self.assertEqual([line for line in self.new_problems([scripts, module.parent]) if str(module) in line], [])
        listed = launch.code_paths(scripts)
        self.assertIn(module, listed)
        self.assertIn(module.parent, listed)
        problems = self.new_problems(listed)
        self.assertTrue(any(line.startswith(str(module) + ":") and "Repair:" in line for line in problems), problems)

    def test_nothing_is_changed(self):
        before = os.stat(self.good)
        proof.prove([self.good])
        after = os.stat(self.good)
        self.assertEqual((before.st_mode, before.st_mtime), (after.st_mode, after.st_mtime))


if __name__ == "__main__":
    unittest.main()
