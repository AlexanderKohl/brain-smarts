"""The refusal checkout-not-proving names the command that puts the access lists right
(credential skill 1.2.0): scripts/folder_rights.ps1, listing first, then -EnsureUsersRead -Apply as
administrator, then first.py again."""

from __future__ import annotations

import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))

from install import recovery  # noqa: E402

SCRIPT = "\\".join(("shared", "skills", "manage-credentials", "scripts", "folder_rights.ps1"))
COMMAND = "powershell -NoProfile -ExecutionPolicy Bypass -File " + SCRIPT


class CheckoutNotProvingNamesTheFix(unittest.TestCase):
    def test_the_step_names_folder_rights_list_mode_then_apply_as_administrator(self):
        step = recovery.ROWS["checkout-not-proving"]["step"]
        self.assertIn(COMMAND, step)
        self.assertIn("to list what it would change", step)
        self.assertIn("-EnsureUsersRead -Apply", step)
        self.assertIn("as administrator", step)
        self.assertLess(step.index("to list"), step.index("-EnsureUsersRead -Apply"))
        self.assertTrue(step.endswith("then run first.py again"))
        self.assertNotIn("\u2014", step)

    @unittest.skipUnless(sys.platform == "win32", "repair() renders the Windows row on Windows only; off Windows "
                                                  "the row's POSIX form (chmod go-w) is tested in test_mac_ground.py, T3")
    def test_the_repair_line_carries_the_command(self):
        line = recovery.repair("checkout-not-proving")
        self.assertIn(COMMAND, line)
        self.assertIn("-EnsureUsersRead -Apply", line)


if __name__ == "__main__":
    unittest.main()
