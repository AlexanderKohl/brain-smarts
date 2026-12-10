"""T16 (card CARD-20261210-210340, example E18): the text of /.github/workflows/tests.yml and
/.github/requirements-tests.txt.

runner_shards and runner_jobs are read from /shared/skills/delegate-work/config/test-shards.json.
While that config does not exist yet (slice S1 writes it), the test uses the Contract's values,
16 and 2, and says so on stderr. The workflow is parsed with PyYAML when it is installed; without
it the needed lines are read by regex, and the test says so.
"""

import json
import re
import subprocess
import sys
import unittest
from pathlib import Path


def find_root():
    here = Path(__file__).resolve()
    for folder in here.parents:
        if (folder / "CONTRACT.md").is_file():
            return folder
    raise RuntimeError("no CONTRACT.md above " + str(here))


ROOT = find_root()
WORKFLOW = ROOT / ".github" / "workflows" / "tests.yml"
PREFLIGHT = ROOT / ".github" / "workflows" / "preflight.yml"
REQUIREMENTS = ROOT / ".github" / "requirements-tests.txt"
LOCK = ROOT / "shared" / "skills" / "manage-credentials" / "requirements.lock"
CONFIG = ROOT / "shared" / "skills" / "delegate-work" / "config" / "test-shards.json"

CONTRACT_SHARDS = 16
CONTRACT_JOBS = 2
REQUIRED = ["cryptography", "cffi", "pycparser", "keyring", "jaraco.classes", "jaraco.context",
            "jaraco.functools", "more-itertools", "six", "PyYAML", "pypdf"]
WINDOWS_ONLY = ["pillow", "pystray", "pywin32-ctypes"]
# keyring's Linux-only dependencies, at the versions pip freeze showed on the first runner run.
LINUX_ONLY = {"jeepney": "0.9.0", "secretstorage": "3.5.0"}
PIN = re.compile(r'^([A-Za-z0-9][A-Za-z0-9._-]*)==([A-Za-z0-9.+!-]+)\s*(?:;\s*(.+?))?\s*'
                 r'(\s--hash=\S+(?:\s+--hash=\S+)*)?$')

try:
    import yaml
except ImportError:  # the regex path below
    yaml = None


def normal(name):
    return re.sub(r"[-_.]+", "-", name).lower()


def runner_numbers():
    if not CONFIG.is_file():
        sys.stderr.write("T16: %s does not exist yet; using the Contract's runner_shards %d and "
                         "runner_jobs %d\n" % (CONFIG.relative_to(ROOT).as_posix(),
                                               CONTRACT_SHARDS, CONTRACT_JOBS))
        return CONTRACT_SHARDS, CONTRACT_JOBS
    config = json.loads(CONFIG.read_text(encoding="utf-8"))
    return int(config["runner_shards"]), int(config["runner_jobs"])


def requirement_lines():
    """Logical lines without comments, backslash continuations joined."""
    text = REQUIREMENTS.read_text(encoding="utf-8").replace("\\\n", " ")
    return [line.strip() for line in text.splitlines()
            if line.strip() and not line.strip().startswith("#")]


def lock_versions():
    text = LOCK.read_text(encoding="utf-8").replace("\\\n", " ")
    found = {}
    for line in text.splitlines():
        match = re.match(r"^([A-Za-z0-9][A-Za-z0-9._-]*)==(\S+)", line.strip())
        if match:
            found[normal(match.group(1))] = match.group(2)
    return found


class Workflow:
    """The parts of tests.yml the test asserts, from PyYAML or, without it, by regex."""

    def __init__(self):
        self.text = WORKFLOW.read_text(encoding="utf-8")
        if yaml is not None:
            self._from_yaml(yaml.safe_load(self.text))
        else:
            sys.stderr.write("T16: PyYAML is not installed; reading tests.yml by regex\n")
            self._from_regex()

    def _from_yaml(self, data):
        triggers = data.get("on", data.get(True))
        self.triggers = sorted(triggers)
        self.push_branches = triggers["push"]["branches"]
        self.permissions = data["permissions"]
        shard = data["jobs"]["shard"]
        self.matrix = shard["strategy"]["matrix"]["shard"]
        runs = [step["run"] for job in data["jobs"].values() for step in job["steps"] if "run" in step]
        self.runs = runs
        caches = [step for step in shard["steps"] if str(step.get("uses", "")).startswith("actions/cache")]
        self.cache_key = caches[0]["with"]["key"] if caches else ""
        self.downloads = [{key: str(value).lower() if isinstance(value, bool) else str(value)
                           for key, value in (step.get("with") or {}).items()}
                          for step in data["jobs"]["summary"]["steps"]
                          if str(step.get("uses", "")).startswith("actions/download-artifact")]

    def _from_regex(self):
        text = self.text
        on_block = re.search(r"^on:\n((?:[ ].*\n)+)", text, re.M).group(1)
        self.triggers = sorted(re.findall(r"^  (\w+):", on_block, re.M))
        self.push_branches = [b.strip() for b in re.search(r"branches: \[([^\]]*)\]", on_block).group(1).split(",")]
        perms = re.search(r"^permissions:\n((?:  .*\n)+)", text, re.M).group(1)
        self.permissions = dict(re.findall(r"^  (\S+): (\S+)", perms, re.M))
        self.matrix = [int(n) for n in re.search(r"shard: \[([\d, ]+)\]", text).group(1).split(",")]
        runs = []
        for match in re.finditer(r"^(\s*)- run: (\|)?(.*)\n", text, re.M):
            if match.group(2):
                indent = len(match.group(1)) + 4
                block = re.match(r"((?:%s.*\n)+)" % (" " * indent), text[match.end():]).group(1)
                runs.append("\n".join(line[indent:] for line in block.splitlines()))
            else:
                runs.append(match.group(3))
        self.runs = runs
        self.cache_key = re.search(r"^\s*key: (.+)$", text, re.M).group(1)
        summary_job = text[re.search(r"^  summary:\n", text, re.M).end():]
        self.downloads = []
        for match in re.finditer(r"^(\s*)- uses: actions/download-artifact\S*\n\s*with:\n", summary_job, re.M):
            block = re.match(r"((?:%s.*\n)+)" % (" " * (len(match.group(1)) + 4)), summary_job[match.end():])
            self.downloads.append(dict(re.findall(r"^\s*([\w-]+): (.+?)\s*$", block.group(1), re.M)))


class TestsWorkflow(unittest.TestCase):

    @classmethod
    def setUpClass(cls):
        cls.shards, cls.jobs = runner_numbers()
        cls.workflow = Workflow()

    def test_permissions_are_read_only_and_nothing_is_bypassed(self):
        self.assertEqual(self.workflow.permissions, {"contents": "read"})
        self.assertNotIn("secrets.", self.workflow.text)
        self.assertNotIn("continue-on-error", self.workflow.text)
        self.assertNotIn("restore-keys", self.workflow.text)

    def test_triggers_are_push_to_main_and_dispatch_only(self):
        self.assertEqual(self.workflow.triggers, ["push", "workflow_dispatch"])
        self.assertEqual(self.workflow.push_branches, ["main"])

    def test_matrix_and_run_step_follow_the_config(self):
        self.assertEqual(self.workflow.matrix, list(range(1, self.shards + 1)))
        run = [r for r in self.workflow.runs if "test_shards.py run " in r]
        self.assertEqual(len(run), 1, run)
        self.assertIn("--shards %d " % self.shards, run[0])
        self.assertIn("--jobs %d " % self.jobs, run[0])
        self.assertIn("--where runner", run[0])
        summary = [r for r in self.workflow.runs if "test_shards.py summarise " in r]
        self.assertEqual(len(summary), 1, summary)
        self.assertIn("--shards %d " % self.shards, summary[0])

    def test_the_summary_job_downloads_every_shard_flat_into_the_folder_summarise_reads(self):
        # Without merge-multiple each artifact lands in its own subfolder and summarise finds no shard.
        self.assertEqual(len(self.workflow.downloads), 1, self.workflow.downloads)
        download = self.workflow.downloads[0]
        self.assertEqual(download.get("pattern"), "shard-*")
        self.assertEqual(download.get("merge-multiple"), "true")
        summary = [r for r in self.workflow.runs if "test_shards.py summarise " in r][0]
        self.assertEqual(summary.split("summarise ", 1)[1].split()[0], download.get("path"))

    def test_install_step_installs_the_file_then_prints_pip_freeze(self):
        install = [r for r in self.workflow.runs if "pip install" in r]
        self.assertEqual(len(install), 1, install)
        step = install[0]
        self.assertIn("pip install -r .github/requirements-tests.txt", step)
        self.assertIn("pip freeze", step)
        self.assertLess(step.index("pip install -r"), step.index("pip freeze"))
        hashed = any("--hash" in line for line in requirement_lines())
        self.assertEqual("--require-hashes" in step, hashed)

    def test_cache_key_names_its_parts(self):
        key = self.workflow.cache_key
        for part in ("runner.os", "runner.arch", "steps.python.outputs.python-version",
                     "hashFiles('.github/requirements-tests.txt')"):
            self.assertIn(part, key)

    def test_requirements_are_exact_pins_from_the_lock(self):
        lines = requirement_lines()
        pins = {}
        for line in lines:
            match = PIN.match(line)
            self.assertIsNotNone(match, "not an exact name==version pin: " + line)
            pins[normal(match.group(1))] = (match.group(2), match.group(3), match.group(4))
        for name in REQUIRED:
            self.assertIn(normal(name), pins, name + " is not pinned")
        lock = lock_versions()
        for name, (version, _marker, _hashes) in pins.items():
            if name in lock:
                self.assertEqual(version, lock[name], name + " differs from the lock")
        self.assertEqual(pins["pyyaml"][0], "6.0.3")
        self.assertEqual(pins["pypdf"][0], "6.8.0")
        hashed = [name for name, value in pins.items() if value[2]]
        self.assertIn(len(hashed), (0, len(pins)), "some lines carry --hash and some do not")

    def test_windows_only_packages_carry_the_win32_marker(self):
        pins = {normal(PIN.match(line).group(1)): PIN.match(line).group(3) for line in requirement_lines()}
        for name in WINDOWS_ONLY:
            self.assertEqual(pins.get(name), 'sys_platform == "win32"', name)

    def test_linux_only_packages_carry_the_linux_marker(self):
        pins = {normal(PIN.match(line).group(1)): (PIN.match(line).group(2), PIN.match(line).group(3))
                for line in requirement_lines()}
        for name, version in LINUX_ONLY.items():
            self.assertEqual(pins.get(name), (version, 'sys_platform == "linux"'), name)

    def test_preflight_workflow_is_unchanged(self):
        try:
            committed = subprocess.run(
                ["git", "show", "HEAD:.github/workflows/preflight.yml"], cwd=str(ROOT),
                capture_output=True, check=True).stdout
        except (OSError, subprocess.CalledProcessError) as error:
            self.skipTest("git cannot show the committed preflight.yml: %s" % error)
        current = PREFLIGHT.read_bytes()
        self.assertEqual(current.replace(b"\r\n", b"\n"), committed.replace(b"\r\n", b"\n"))


if __name__ == "__main__":
    unittest.main()
