"""Stage 4 (design credential-admin-stage-4.md decision 7 and 8 "Export, confirmation, lock"): a git.exe planted in
the current folder is never run by the mirror's fetch, the offer or the export.

Windows looks in the current folder first for a program started by its bare name (H1's planted git.exe route).
Here the test process works from a folder holding a git.exe that is not Git (a copy of whoami.exe, which
refuses every Git argument), and the whole sequence of 4A runs against a real origin: mirror.create, fetch,
offer, export. Every child must start the proved git by its absolute path, never the planted one, and the
sequence must succeed, which it could not if the planted program had answered."""
from __future__ import annotations

import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import os
import shutil
import sys
import unittest
from pathlib import Path
from unittest import mock

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
import child_process  # noqa: E402
import test_install_4a_unit as fixtures  # noqa: E402  (the 4A origin and its commits)
from install import layout, mirror, source  # noqa: E402

WHOAMI = Path(os.environ.get("SYSTEMROOT", r"C:\Windows")) / "System32" / "whoami.exe"


@unittest.skipUnless(os.name == "nt" and WHOAMI.is_file() and fixtures.GIT, "Windows with Git: the planted-program route")
class PlantedGitTest(unittest.TestCase):
    def setUp(self):
        child_process.admit({}, {})  # nothing admitted: mirror.git_path takes the git of the proved PATH
        self.case = fixtures.MirrorAndOffer("commit_version")
        self.case.setUp()
        self.addCleanup(self.case.doCleanups)
        self.planted = fixtures.temporary(self, "planted-") / "here"
        self.planted.mkdir()
        shutil.copyfile(WHOAMI, self.planted / "git.exe")
        here = os.getcwd()
        os.chdir(self.planted)
        self.addCleanup(os.chdir, here)

    def test_the_planted_git_is_never_started(self):
        commit = self.case.commit_version("1.1.0")
        calls = []
        real = child_process.run

        def spy(argv, **options):
            calls.append(list(argv))
            return real(argv, **options)
        with mock.patch.object(child_process, "run", side_effect=spy):
            self.assertEqual(mirror.fetch(self.case.root, self.case.url, layout.REFSPEC, self.case.env), commit)
            offer = source.offer(self.case.root, self.case.env)
            skill = source.export(offer, self.case.root / "versions" / f"{offer.name}.partial", self.case.env)
        self.assertTrue((skill / "VERSION-LEDGER.json").is_file())
        planted = os.path.normcase(str(self.planted))
        self.assertTrue(calls)
        for argv in calls:
            self.assertTrue(os.path.isabs(argv[0]), argv)
            self.assertFalse(os.path.normcase(argv[0]).startswith(planted), argv)
            self.assertEqual(os.path.normcase(argv[0]), os.path.normcase(os.path.abspath(fixtures.GIT)), argv)


if __name__ == "__main__":
    unittest.main()
