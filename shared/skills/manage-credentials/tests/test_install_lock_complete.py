"""Stage 4 (design credential-admin-stage-4.md 2 step 5, R2-5, 8 "Restart and dependencies"): requirements.lock
holds every package of the resolved set, each pinned with its hashes, so the install by hash with --no-deps
never misses a dependency.

Two checks, the same question asked two ways:
  - offline, always: the dependency closure of requirements.txt, walked through the metadata of the
    distributions installed in this interpreter (their Requires-Dist, with the markers evaluated for the lock's
    platform, win32 AMD64 CPython 3.13, and the extras asked for), names no package outside the lock, and the
    lock names none outside the closure;
  - through pip's own resolver, as the design words it (`pip install --dry-run --report` names nothing outside
    the lock): only when BRAIN_TEST_NETWORK=1, because it reads the package index. The suite runs without the
    network; set the variable to run it by hand after the lock changes.
The versions installed here may differ from the pinned ones; the names are what --no-deps depends on."""
from __future__ import annotations

import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import importlib.metadata
import json
import os
import re
import sys
import tempfile
import unittest
from pathlib import Path

SKILL = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL / "scripts"))
from install import deps  # noqa: E402

try:
    from packaging.requirements import Requirement
    from packaging.utils import canonicalize_name
except ImportError:  # pip carries its own copy
    from pip._vendor.packaging.requirements import Requirement
    from pip._vendor.packaging.utils import canonicalize_name

# the platform the lock is resolved for (its header); markers are evaluated for it, not for this process
LOCK_PLATFORM = {"sys_platform": "win32", "platform_system": "Windows", "os_name": "nt", "platform_machine": "AMD64",
                 "implementation_name": "cpython", "platform_python_implementation": "CPython",
                 "python_version": "3.13", "python_full_version": "3.13.7"}


def requirements(path: Path) -> list[Requirement]:
    lines = [line.split("#", 1)[0].strip() for line in path.read_text("utf-8").splitlines()]
    return [Requirement(line) for line in lines if line]


def locked() -> set[str]:
    return {canonicalize_name(name) for name in deps.locked_names(deps.LOCK)}


def closure(roots: list[Requirement]) -> tuple[set[str], list[str]]:
    """The names of every distribution the roots need on the lock's platform, and the names not installed here."""
    needed, missing, seen = set(), [], set()
    todo = [(requirement, "") for requirement in roots]
    while todo:
        requirement, extra = todo.pop()
        if requirement.marker and not requirement.marker.evaluate({**LOCK_PLATFORM, "extra": extra}):
            continue
        name = canonicalize_name(requirement.name)
        needed.add(name)
        for wanted in ("",) + tuple(sorted(requirement.extras)):
            if (name, wanted) in seen:
                continue
            seen.add((name, wanted))
            try:
                distribution = importlib.metadata.distribution(name)
            except importlib.metadata.PackageNotFoundError:
                missing.append(name)
                break
            todo += [(Requirement(line), wanted) for line in distribution.requires or ()]
    return needed, sorted(set(missing))


class LockCompleteTest(unittest.TestCase):
    def test_every_locked_package_is_pinned_with_a_hash(self):
        text = deps.LOCK.read_text("utf-8")
        blocks = re.split(r"\n(?=[A-Za-z0-9])", text.split("\n", 4)[-1].strip())
        names = locked()
        self.assertEqual(len(blocks), len(names))
        for block in blocks:
            self.assertRegex(block, r"^[A-Za-z0-9_.-]+==[^\s\\]+ \\\n", block)
            self.assertRegex(block, r"--hash=sha256:[0-9a-f]{64}", block)

    def test_the_closure_of_the_requirements_is_the_locked_set(self):
        needed, missing = closure(requirements(deps.REQUIREMENTS))
        if missing:
            self.skipTest(f"this interpreter lacks {missing}, so their dependencies cannot be read here")
        self.assertEqual(sorted(needed - locked()), [], "a package the requirements need is not locked")
        self.assertEqual(sorted(locked() - needed), [], "the lock holds a package nothing needs")

    @unittest.skipUnless(os.environ.get("BRAIN_TEST_NETWORK") == "1", "reads the package index; BRAIN_TEST_NETWORK=1")
    def test_pip_dry_run_names_nothing_outside_the_lock(self):
        with tempfile.TemporaryDirectory(prefix="lock-check-") as folder:
            report = Path(folder) / "report.json"
            done = deps._pip(sys.executable, ["install", "--dry-run", "--ignore-installed", "--only-binary=:all:",
                                              "--quiet", "--report", str(report), "-r", str(deps.REQUIREMENTS)])
            self.assertEqual(done.returncode, 0, done.stderr.decode("utf-8", "replace")[-600:])
            data = json.loads(report.read_text("utf-8"))
        resolved = {canonicalize_name(item["metadata"]["name"]) for item in data.get("install", [])}
        self.assertEqual(sorted(resolved - locked()), [])


if __name__ == "__main__":
    unittest.main()
