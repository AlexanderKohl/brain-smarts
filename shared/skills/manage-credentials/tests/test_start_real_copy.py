"""Stage 4 (design credential-admin-stage-4.md 2 steps 5 to 8 and 10, decisions 4 and 5, 8 "Manifest and start"):
a real installed copy, built from this computer's CPython, keeps its Python folder unchanged through an install
and a start, and its start is measured.

setUpClass builds, once, what first.py and start.py install build, without the mirror and the network: the
private Python (install/pycopy.copy of this interpreter's installation), a first version (this skill's files as
an export leaves them, its ledger recorded over them, and the locked packages copied from this interpreter's
site-packages in place of the one pip install), compiled by the private Python, recorded and switched in; then
an install of a second version through the real steps that need no network: deps.install with the lock
unchanged (a copy; pip must not run), manifest.compile and manifest.write by the private Python, the new copy's
own start.py --self-check (start.check_child) and switch.apply. Then the root's start.py runs as a real child,
`python.exe -I -B start.py status`, the way the tray and the commands start.

What is shown: the Python folder's every byte and file name is the same after the install and the start as
when it was copied (and its manifest verifies); the start verifies the copy it runs (the only problems are the
access lists of the folders above the test's temporary folder, which are this computer's, not the copy's); and
the time a start takes, printed and held under START_CEILING. The design hoped for under a second (decision
4a); the measurement is the answer, and the ceiling only catches a start gone far slower."""
from __future__ import annotations

import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import hashlib
import importlib.metadata
import os
import shutil
import subprocess
import sys
import tempfile
import time
import unittest
from pathlib import Path
from unittest import mock

SKILL = Path(__file__).resolve().parents[1]
SCRIPTS = SKILL / "scripts"
sys.path.insert(0, str(SCRIPTS))
from admin_page import proof  # noqa: E402
from install import deps, first, layout, manifest, pycopy, source, start, switch  # noqa: E402

START_CEILING = 30.0  # seconds; see the docstring
IGNORED = shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache")


def snapshot(folder: Path) -> dict[str, str]:
    found = {}
    for current, folders, files in os.walk(folder):
        for item in folders:
            found[os.path.relpath(os.path.join(current, item), folder)] = "folder"
        for item in files:
            path = os.path.join(current, item)
            found[os.path.relpath(path, folder)] = hashlib.sha256(Path(path).read_bytes()).hexdigest()
    return found


def site_packages_of(lock: Path, target: Path) -> None:
    """The locked distributions, copied file by file from this interpreter's site-packages (what pip would
    have put there; the versions are this computer's)."""
    for name in deps.locked_names(lock):
        distribution = importlib.metadata.distribution(name)
        base = Path(distribution.locate_file(""))
        for relative in distribution.files or ():
            path = Path(distribution.locate_file(relative))
            if not path.is_file() or "__pycache__" in path.parts:
                continue
            try:
                inside = path.resolve().relative_to(base.resolve())
            except ValueError:
                continue  # a script or data file outside site-packages
            (target / inside).parent.mkdir(parents=True, exist_ok=True)
            shutil.copyfile(path, target / inside)


def export_like(partial: Path) -> str:
    """This skill's files as source.export leaves them, with a ledger recorded over them; the version."""
    skill = partial / "skill"
    shutil.copytree(SKILL, skill, ignore=IGNORED)
    version = source.version_of((skill / "SKILL.md").read_text("utf-8"))
    (skill / source.LEDGER_NAME).write_text(
        '{"fingerprint": "%s", "version": "%s"}\n' % (source.fingerprint(skill), version), "utf-8")
    return version


def missing_distributions() -> list[str]:
    missing = []
    for name in deps.locked_names(deps.LOCK):
        try:
            importlib.metadata.distribution(name)
        except importlib.metadata.PackageNotFoundError:
            missing.append(name)
    return missing


@unittest.skipUnless(os.name == "nt" and list(Path(sys.base_prefix).glob("python3*.dll")),
                     "Stage 4 is Windows only; the private copy is made from a Windows CPython installation")
class RealCopyTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        missing = missing_distributions()
        if missing:
            raise unittest.SkipTest(f"this interpreter lacks the locked packages {missing}")
        cls.folder = Path(tempfile.mkdtemp(prefix="start-real-"))
        cls.root = layout.root({"USERPROFILE": str(cls.folder), "HOME": str(cls.folder)})
        cls.root.mkdir(parents=True)
        try:
            cls._build()
        except BaseException:
            shutil.rmtree(cls.folder, ignore_errors=True)
            raise

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.folder, ignore_errors=True)

    @classmethod
    def _build(cls):
        root = cls.root
        cls.python = root / "python" / first.python_name()
        pycopy.copy(sys.base_prefix, cls.python)
        cls.copied = snapshot(cls.python)
        layout.write(root, "https://example.com/owner/brain.git")
        exe = cls.python / "python.exe"
        with mock.patch.object(switch, "AUTOSTART", lambda root, name: None):
            one = root / "versions" / f"{'a' * 12}.partial"  # renamed below, once the version is known
            one.mkdir(parents=True)
            version = export_like(one)
            cls.first = f"{version}-{'a' * 12}"
            one = one.rename(root / "versions" / f"{cls.first}.partial")
            site_packages_of(one / "skill" / "requirements.lock", one / "site-packages")
            manifest.compile(one, exe)
            manifest.write(one, version=version, commit="a" * 40, python=cls.python,
                           start=one.joinpath(*start.VERSION_START))
            switch.apply(root, cls.first)
            # the install of a second version: the steps of start.build_version and start.install after the export
            cls.second = f"{version}-{'b' * 12}"
            two = root / "versions" / f"{cls.second}.partial"
            two.mkdir()
            export_like(two)
            with mock.patch.object(deps, "_pip", side_effect=AssertionError("pip ran for an unchanged lock")):
                deps.install(two / "skill" / "requirements.lock", two, root / "versions" / cls.first, python=exe)
            started = time.perf_counter()
            manifest.compile(two, exe)
            manifest.write(two, version=version, commit="b" * 40, python=cls.python,
                           start=two.joinpath(*start.VERSION_START))
            cls.compile_seconds = time.perf_counter() - started
            cls.self_check = start.check_child(two, cls.python)
            log = two / "self-check.log"
            cls.self_check_log = log.read_text("utf-8") if log.is_file() else ""
            if cls.self_check and all("keyring" in line for line in cls.self_check):
                # the test barrier's refusing keyring fails the allowlist by design (tests/run_all.py); a real
                # install stops here, so the log it leaves goes and the install goes on as one that passed
                log.unlink()
            switch.apply(root, cls.second)
        started = time.perf_counter()
        cls.child = subprocess.run([str(exe), "-I", "-B", str(root / switch.START), "status"], capture_output=True,
                                   text=True, stdin=subprocess.DEVNULL, timeout=600, cwd=str(root),
                                   env={**os.environ, "USERPROFILE": str(cls.folder), "HOME": str(cls.folder)})
        cls.start_seconds = time.perf_counter() - started
        inside, real = os.path.normcase(str(root)), proof.prove
        with mock.patch.object(proof, "prove", side_effect=lambda paths: [
                line for line in real(paths) if os.path.normcase(line).startswith(inside)]):
            started = time.perf_counter()
            cls.problems = start.verify(root)
            cls.verify_seconds = time.perf_counter() - started
        size = sum(path.stat().st_size for path in root.rglob("*") if path.is_file())
        print(f"\nmeasured: start.py status {cls.start_seconds:.2f} s as a child; start.verify {cls.verify_seconds:.2f} s "
              f"in-process; {size / 1e6:.0f} MB in the root; compile and manifest of a version "
              f"{cls.compile_seconds:.2f} s", file=sys.stderr)

    def test_the_python_folder_is_unchanged_after_an_install_and_a_start(self):
        self.assertEqual(self.child.returncode, 0, self.child.stderr)
        self.assertEqual(snapshot(self.python), self.copied)
        self.assertEqual(manifest.verify(self.python), [])

    def test_the_new_copy_ran_its_own_self_check_on_the_private_python(self):
        # under the test barriers the keyring is the refusing one, which the allowlist refuses by name; any
        # other answer is a fault of the copy (an import that fails, a manifest that does not verify)
        for line in self.self_check:
            self.assertIn("keyring", line, self.self_check)
        self.assertNotIn("Traceback", self.self_check_log)
        self.assertNotIn("does not start", self.self_check_log.replace("The credential skill does not start", ""))

    def test_the_start_verifies_the_copy_it_runs_and_is_measured(self):
        self.assertEqual(self.problems, [])
        lines = self.child.stdout.splitlines()
        self.assertIn(f"current: {self.second}; previous: {self.first}", lines)
        inside = os.path.normcase(str(self.root))
        for line in lines:
            if line.startswith("    "):  # a problem of a copy: only the folders above the root may appear
                self.assertFalse(os.path.normcase(line.strip()).startswith(inside), line)
        self.assertLess(self.start_seconds, START_CEILING)

    def test_the_unchanged_lock_was_copied_from_the_previous_version(self):
        old = snapshot(self.root / "versions" / self.first / "site-packages")
        new = snapshot(self.root / "versions" / self.second / "site-packages")
        self.assertEqual({k: v for k, v in new.items() if "__pycache__" not in k},
                         {k: v for k, v in old.items() if "__pycache__" not in k})


if __name__ == "__main__":
    unittest.main()
