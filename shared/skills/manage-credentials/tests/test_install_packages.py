"""2.5.0: the installer fetches the packages it needs on a computer whose Python has none. Found by the Mac rehearsal:
on a clean Mac first.py ended in ModuleNotFoundError. No network here: pip is a stand-in."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from install import packages  # noqa: E402


class Packages(unittest.TestCase):
    def setUp(self):
        self.said, self.calls = [], []
        path = list(sys.path)
        self.addCleanup(lambda: sys.path.__setitem__(slice(None), path))
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.skill = Path(folder.name)

    def pip(self, code=0, stderr=b""):
        def run(argv, **options):
            self.calls.append((argv, options))
            return SimpleNamespace(returncode=code, stderr=stderr)
        return run

    def ensure(self, missing, run):
        with mock.patch.object(packages, "missing", side_effect=missing), \
                mock.patch.object(packages.atexit, "register") as registered:
            try:
                return packages.ensure(self.said.append, skill=self.skill, run=run), registered
            finally:
                for call in registered.call_args_list:
                    call.args[0](*call.args[1:], **call.kwargs)

    def test_nothing_is_fetched_when_nothing_is_missing(self):
        self.assertEqual(self.ensure([[]], self.pip())[0], None)
        self.assertEqual((self.calls, self.said), ([], []))

    def test_they_go_to_a_folder_of_this_run_that_is_removed_when_it_ends(self):
        folder, registered = self.ensure([["cryptography"], []], self.pip())
        argv, options = self.calls[0]
        self.assertEqual(argv[:4], [sys.executable, "-m", "pip", "install"])
        self.assertEqual(argv[argv.index("--target") + 1], str(folder))
        for flag in ("--isolated", "--no-deps", "--only-binary=:all:"):
            self.assertIn(flag, argv)
        self.assertEqual(options["stdin"], subprocess.DEVNULL)
        self.assertIn(str(folder), sys.path)
        registered.assert_called_once()
        self.assertFalse(folder.exists())

    def test_a_lock_is_used_with_its_hashes_and_only_a_mac_without_one_goes_by_names(self):
        for system, machine, lock, expected in (("nt", "AMD64", None, ("requirements.lock", True)),
                                                ("posix", "arm64", None, ("requirements-darwin.txt", False)),
                                                ("posix", "arm64", "arm64", ("requirements-darwin-arm64.lock", True)),
                                                ("posix", "x86_64", "arm64", ("requirements-darwin.txt", False))):
            if lock:
                (self.skill / f"requirements-darwin-{lock}.lock").write_text("", "utf-8")
            with mock.patch.object(packages, "os", SimpleNamespace(name=system)), \
                    mock.patch.object(packages.platform, "machine", return_value=machine):
                source, hashed = packages.pins(self.skill)
            self.assertEqual((source.name, hashed), expected)

    def test_a_failure_says_what_to_do(self):
        with self.assertRaisesRegex(packages.Refused, "no route.*check the internet"):
            self.ensure([["keyring"]], self.pip(1, b"no route"))
        with self.assertRaisesRegex(packages.Refused, "still cannot be imported"):
            self.ensure([["keyring"]] * 4, self.pip())


if __name__ == "__main__":
    unittest.main()
