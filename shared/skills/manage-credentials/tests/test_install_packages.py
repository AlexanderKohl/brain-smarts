"""2.5.0: the installer fetches the packages it needs on a computer whose Python has none. Found by the Mac rehearsal:
on a clean Mac first.py ended in ModuleNotFoundError. No network here: pip is a stand-in."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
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
        def run(argv):
            self.calls.append(argv)
            return SimpleNamespace(returncode=code, stderr=stderr)
        return run

    def ensure(self, missing, run):
        for name in ("requirements.lock", f"requirements-darwin-{packages.platform.machine()}.lock"):
            (self.skill / name).write_text("", "utf-8")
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
        argv = self.calls[0]
        self.assertEqual(argv[:4], [sys.executable, "-m", "pip", "install"])
        self.assertEqual(argv[argv.index("--target") + 1], str(folder))
        for flag in ("--require-hashes", "--isolated", "--no-deps", "--only-binary=:all:"):
            self.assertIn(flag, argv)
        self.assertEqual(sys.path[-1], str(folder))  # it stands in for nothing of the standard library
        registered.assert_called_once()
        self.assertFalse(folder.exists())

    def test_only_a_committed_lock_is_used(self):
        for system, machine, name in (("nt", "AMD64", "requirements.lock"),
                                      ("posix", "arm64", "requirements-darwin-arm64.lock")):
            with mock.patch.object(packages, "os", SimpleNamespace(name=system)), \
                    mock.patch.object(packages.platform, "machine", return_value=machine):
                with self.assertRaisesRegex(packages.Refused, name):
                    packages.pins(self.skill)
                (self.skill / name).write_text("", "utf-8")
                self.assertEqual(packages.pins(self.skill).name, name)

    def test_the_skill_ships_a_lock_for_both_mac_chips_and_the_checkout_proof_covers_it(self):
        from install import deps, first
        for chip in deps.MAC_MACHINES:
            lock = first.SKILL / f"requirements-darwin-{chip}.lock"
            names = {line.split("==")[0] for line in lock.read_text("utf-8").splitlines() if "==" in line}
            self.assertEqual({deps._canonical(name) for name in names}, set(deps.pinned(first.SKILL / "requirements-darwin.txt")))
            self.assertEqual(lock.read_text("utf-8").count("--hash=sha256:"), len(names))
            self.assertIn(lock, first.proof_paths(first.find_brain_root(), None))

    def test_a_failure_says_what_to_do(self):
        with self.assertRaisesRegex(packages.Refused, "no route.*check the internet"):
            self.ensure([["keyring"]], self.pip(1, b"no route"))
        with self.assertRaisesRegex(packages.Refused, "still cannot be imported"):
            self.ensure([["keyring"]] * 4, self.pip())


if __name__ == "__main__":
    unittest.main()
