"""folder_rights.ps1 -Apply keeps the read part of an entry that holds generic rights (GENERIC_READ,
_WRITE, _EXECUTE), as an entry copied from the drive does, instead of failing on the cast."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "folder_rights.ps1"
AUTHENTICATED_USERS = "*S-1-5-11"


def powershell(*args: str) -> subprocess.CompletedProcess:
    return subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", *args],
                          capture_output=True, text=True, timeout=120)


@unittest.skipUnless(os.name == "nt", "folder rights are a Windows matter")
class GenericRightsTest(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix="folder-rights-"))
        self.addCleanup(shutil.rmtree, self.folder, True)
        subprocess.run(["icacls", str(self.folder), "/grant", AUTHENTICATED_USERS + ":(OI)(CI)(GR,GW,GE,D)"],
                       check=True, capture_output=True)

    def rights(self) -> list[str]:
        out = powershell("-Command", f"(Get-Acl -LiteralPath '{self.folder}').Access | "
                         "Where-Object { $_.IdentityReference.Translate([System.Security.Principal.SecurityIdentifier]).Value -eq 'S-1-5-11' } | "
                         "ForEach-Object { [int]$_.FileSystemRights }")
        return [int(x) for x in out.stdout.split()]

    def test_the_generic_entry_keeps_read_and_loses_write(self):
        self.assertTrue(any(r < 0 for r in self.rights()), "the fixture holds generic rights")
        done = powershell("-File", str(SCRIPT), "-Root", str(self.folder), "-Apply", "-AllowWithoutAdmin")
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        write = 0x2 | 0x4 | 0x10 | 0x40 | 0x100 | 0x10000 | 0x40000 | 0x80000 | 0x10000000 | 0x40000000
        left = self.rights()
        self.assertTrue(left, "the read part is kept")
        for r in left:
            self.assertEqual(r & write, 0, hex(r))
            self.assertEqual(r & 0x20089, 0x20089, "read and execute stay: " + hex(r))
        again = powershell("-File", str(SCRIPT), "-Root", str(self.folder))
        self.assertEqual(again.returncode, 0, again.stdout)


if __name__ == "__main__":
    unittest.main()
