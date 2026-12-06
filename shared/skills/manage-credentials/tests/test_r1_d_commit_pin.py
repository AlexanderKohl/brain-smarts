"""Round 1 fix D1: the page's Install update passes --commit <the commit it showed>; brain_secrets install-update
and launch.install_update accept only 40 lowercase hex and pass it to start.py install (call captured, not run)."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import contextlib
import io
import sys
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))
sys.path.insert(0, str(HERE))

import brain_secrets  # noqa: E402
from admin_page import launch, operations  # noqa: E402

COMMIT = "a1" * 20


class Calls:
    def __init__(self):
        self.argv, self.lines = None, []

    def run(self, argv, **kw):
        self.argv = argv
        return SimpleNamespace(stdout="", stderr="", returncode=0)


def call(commit=None, **kw):
    calls, extra = Calls(), ({} if commit is None else {"commit": commit})
    fake = SimpleNamespace(python_of=lambda root, name: Path("py"), current_name=lambda root, required: "v",
                           SwitchError=Exception)
    with mock.patch.dict(sys.modules, {"install.switch": fake}), mock.patch("install.switch", fake, create=True):
        code = launch.install_update(Path("root"), run=calls.run, say=calls.lines.append,
                                     lock_free=lambda r: True, **extra)
    return code, calls


class Pin(unittest.TestCase):
    def test_check_passes_the_shown_commit(self):
        upd = operations.Update(Path("r"), {}, offer=None)
        upd.state = lambda fresh=False: {"offer": {"version": "1.1.0", "commit": COMMIT}}
        self.assertEqual(upd.check({"version": "1.1.0", "commit": COMMIT}),
                         [operations.UPDATE_JOB, "--commit", COMMIT])

    def test_launch_passes_commit_through(self):
        code, calls = call(COMMIT)
        self.assertEqual(code, 0)
        self.assertEqual(calls.argv[-2:], ["--commit", COMMIT])

    def test_launch_without_commit_is_unchanged(self):
        code, calls = call()
        self.assertEqual(calls.argv[-1], "install")
        self.assertNotIn("--commit", calls.argv)

    def test_launch_refuses_bad_hex(self):
        for bad in ("", "A1" * 20, "a1" * 19, "a1" * 21, "g1" * 20, COMMIT + "\n", "-" + COMMIT[1:], 5):
            code, calls = call(bad)
            self.assertEqual((code, calls.argv, calls.lines), (launch.REFUSED, None, [launch.BAD_COMMIT]), bad)

    def test_brain_secrets_passes_and_refuses(self):
        paths = SimpleNamespace(root=Path("root"))
        import portable_vault
        with mock.patch.object(portable_vault, "installed_layout", return_value=paths), \
                mock.patch.object(launch, "install_update", return_value=0) as job:
            self.assertEqual(brain_secrets.install_update(["install-update", "--commit", COMMIT]), 0)
            job.assert_called_once_with(Path("root"), say=print, commit=COMMIT)
            job.reset_mock()
            self.assertEqual(brain_secrets.install_update(["install-update"]), 0)
            job.assert_called_once_with(Path("root"), say=print, commit=None)
            job.reset_mock()
            err = io.StringIO()
            with contextlib.redirect_stderr(err):
                for words in (["install-update", "--commit", "ABC"], ["install-update", "--commit"],
                              ["install-update", "x"], ["install-update", "--commit", COMMIT.upper()]):
                    self.assertEqual(brain_secrets.install_update(words), 2, words)
            job.assert_not_called()
            self.assertIn("bad-commit", err.getvalue())


if __name__ == "__main__":
    unittest.main()
