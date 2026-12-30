"""Stage 4 review round 1, packet B (FIXES-round1.md B1 and B2, with the paper check's changes).

B1: first.py shows the commit, its fingerprint and the version and asks for the version before anything
of the fetched commit is built or run (no start.build_version, no start.check_child); a wrong or empty
answer installs nothing and leaves no partial folder. Before building, under the install.lock it holds,
first.py calls switch.recover(root, lock_held=True).

B2: a commit holding a compiled file (.pyc, .pyo, a __pycache__ or .pytest_cache part, in any case) is
refused with source.CompiledRefused: by commit_fingerprint, so it is never offered, and by _extract before
anything is written."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import io
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
import tempfile
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
SCRIPTS = SKILL / "scripts"
sys.path.insert(0, str(SCRIPTS))

from install import first, layout, migrate, mirror, pycopy, pyfetch, source, start, switch  # noqa: E402
from secret_store.errors import SecretStoreError  # noqa: E402
from secret_store.repo import repo_lock  # noqa: E402

GIT = shutil.which("git")
IDENTITY = ["-c", "user.name=Test Person", "-c", "user.email=test.person@example.com"]
URL = "https://example.com/owner/brain.git"
SKILL_MD = "---\nname: manage-credentials\nmetadata:\n  version: {version}\n---\n# Skill\n"


def temporary(case, prefix):
    folder = Path(tempfile.mkdtemp(prefix=prefix))
    case.addCleanup(shutil.rmtree, folder, True)
    return folder


def git(*args):
    done = subprocess.run([GIT, *IDENTITY, *args], capture_output=True)
    if done.returncode != 0:
        raise AssertionError(f"git {args} failed: {done.stderr.decode()}")
    return done.stdout.decode().strip()


def git_env(folder: Path) -> dict:
    (folder / "gitconfig-global").write_text("", "utf-8")
    env = {"PATH": os.path.dirname(GIT), "HOME": str(folder), "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_CONFIG_GLOBAL": str(folder / "gitconfig-global"), "GIT_TERMINAL_PROMPT": "0"}
    for name in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "USERPROFILE"):
        if os.environ.get(name):
            env[name] = os.environ[name]
    return env


def python_folder() -> str:
    """The private Python's folder first.private_python takes as there: this interpreter's version on Windows, the
    pinned build's (pyfetch, card C3) elsewhere. Present and verified, nothing is copied or fetched."""
    return first.python_name() if os.name == "nt" else pyfetch.pin(platform.machine()).folder


def fake_offer():
    return types.SimpleNamespace(version="1.1.0", commit="b" * 40, author="Someone", date="2026-12-05",
                                 changed_files=("SKILL.md",), fingerprint="f" * 64, name="1.1.0-bbbbbbbbbbbb")


# -- B1 and the recover call ----------------------------------------------------------------------------
class FirstConfirmsFirst(unittest.TestCase):
    def setUp(self):
        self.root = temporary(self, "r1b-root-")
        (self.root / "python" / python_folder()).mkdir(parents=True)
        self.events = []
        self.build = mock.Mock(side_effect=lambda *a, **k: self.events.append("build") or self.partial())
        self.check = mock.Mock(side_effect=lambda *a, **k: self.events.append("check") or [])
        self.recover = mock.Mock(side_effect=lambda *a, **k: self.events.append("recover"))
        admitted = {"git_environment": {}, "tools": {"git": "git"}}
        for patcher in (mock.patch.object(start, "admit_tools", return_value=admitted),
                        mock.patch.object(first, "clone_problems", return_value=[]),
                        mock.patch("install.manifest.verify", return_value=[]),
                        mock.patch.object(pycopy, "copy"),
                        mock.patch.object(mirror, "create"), mock.patch.object(mirror, "fetch"),
                        mock.patch.object(source, "offer", return_value=fake_offer()),
                        mock.patch.object(start, "build_version", self.build),
                        mock.patch.object(start, "check_child", self.check),
                        mock.patch.object(switch, "recover", self.recover),
                        mock.patch.object(migrate, "plan"), mock.patch.object(migrate, "move"),
                        mock.patch.object(switch, "apply"), mock.patch.object(migrate, "finish")):
            patcher.start()
            self.addCleanup(patcher.stop)
        self.args = first.build_parser().parse_args(["--origin", URL])

    def partial(self):
        return self.root / "versions" / f"{fake_offer().name}.partial"

    def answers(self, version):
        def ask(prompt):
            self.events.append("ask-url" if "URL" in prompt else "ask-version")
            return URL if "URL" in prompt else version
        return ask

    def run_first(self, version, said=None):
        return first.install_and_move(self.root, Path("C:/brain"), {}, self.args, ask=self.answers(version),
                                      say=(said.append if said is not None else (lambda line: None)))

    def test_nothing_of_the_commit_runs_before_the_version_is_typed(self):
        self.assertEqual(self.run_first("1.1.0"), 0)
        self.assertLess(self.events.index("ask-version"), self.events.index("build"))
        self.assertEqual(self.events[-2:], ["build", "check"])

    def test_the_commit_fingerprint_and_version_are_shown_before_the_question(self):
        said = []
        self.assertEqual(self.run_first("", said), first.REFUSED)
        shown = "\n".join(said)
        self.assertIn("b" * 40, shown)
        self.assertIn("f" * 64, shown)
        self.assertIn("Credential skill 1.1.0", shown)

    def test_a_wrong_or_empty_answer_builds_and_runs_nothing_and_leaves_no_partial(self):
        for answer in ("", "1.0.9", "yes"):
            stale = self.partial() / "skill"
            stale.mkdir(parents=True, exist_ok=True)  # a former run's partial folder
            self.assertEqual(self.run_first(answer), first.REFUSED, answer)
            self.build.assert_not_called()
            self.check.assert_not_called()
            switch.apply.assert_not_called()
            self.assertFalse(self.partial().exists(), answer)

    def test_a_pinned_line_installs_without_a_question_and_another_version_builds_nothing(self):  # 2.5.0
        def no_question(prompt):
            raise AssertionError(prompt)
        self.args.expect = "1.1.0:" + "f" * 64
        self.assertEqual(first.install_and_move(self.root, Path("C:/brain"), {}, self.args, ask=no_question,
                                                say=lambda line: None), 0)
        self.assertEqual(self.events[-2:], ["build", "check"])
        for pins in ("1.1.0:" + "e" * 64, "1.0.9:" + "f" * 64, "1.1.0"):
            self.build.reset_mock()
            self.args.expect = pins
            with self.assertRaises(first.Refused) as caught:
                first.install_and_move(self.root, Path("C:/brain"), {}, self.args, ask=no_question, say=lambda line: None)
            self.assertIn("this line is for", str(caught.exception))
            self.build.assert_not_called()

    def test_recover_is_called_with_the_lock_held_before_building(self):
        self.assertEqual(self.run_first("1.1.0"), 0)
        self.recover.assert_called_once_with(self.root, lock_held=True)
        self.assertLess(self.events.index("recover"), self.events.index("build"))

    def test_a_recovery_is_said_and_the_install_goes_on(self):
        self.recover.side_effect = lambda *a, **k: "reverted"
        said = []
        self.assertEqual(self.run_first("1.1.0", said), 0)
        self.assertTrue(any("reverted" in line for line in said))
        self.build.assert_called_once()

    def test_a_journal_recover_refuses_stops_before_anything_is_built(self):
        for outcome in (switch.SwitchError("switch.json cannot be read. Repair: by hand"), "journal-refused"):
            self.recover.side_effect = outcome if isinstance(outcome, Exception) else (lambda *a, **k: outcome)
            with self.assertRaises(first.Refused) as refused:
                self.run_first("1.1.0")
            self.assertIn("switch", refused.exception.problems[0])
            self.build.assert_not_called()


class FirstRecoversUnderItsLock(unittest.TestCase):
    """first.run holds install.lock when it calls recover; recover must not take it again."""

    def setUp(self):
        profile = temporary(self, "r1b-first-")
        patcher = mock.patch.dict(os.environ, {"USERPROFILE": str(profile), "HOME": str(profile)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.root = layout.root(os.environ)
        self.root.mkdir(parents=True)
        (self.root / "current.json").write_text(json.dumps({"current": "1.0.0-aaaaaaaaaaaa"}), "utf-8")
        layout.write(self.root, "https://example.com/t.git")  # an installed root always has config\layout.json
        migrate.record(self.root, "layout")  # an unfinished move: first.run goes on to finish it
        for patcher in (mock.patch("install.acl.protect"),
                        mock.patch.object(start, "admit_tools", return_value={"git_environment": {}, "tools": {}}),
                        mock.patch.object(migrate, "finish"),
                        mock.patch.object(first, "repair_needed", return_value=[])):  # the copy verifies
            patcher.start()
            self.addCleanup(patcher.stop)

    def test_the_lock_is_held_while_recover_runs(self):
        seen = []

        def recover(root, *, lock_held=False):
            try:
                with repo_lock(Path(root) / start.LOCK, timeout=0.2):
                    seen.append("free")
            except SecretStoreError:
                seen.append("held")
            seen.append(lock_held)
        with mock.patch.object(switch, "recover", side_effect=recover):
            self.assertEqual(first.run(Path("C:/brain"), {}, first.build_parser().parse_args([]),
                                       say=lambda line: None), 0)
        self.assertEqual(seen, ["held", True])


# -- B2 -------------------------------------------------------------------------------------------------
def archive(names):
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as tar:
        for name in names:
            info = tarfile.TarInfo(f"{source.SKILL_PATH}/{name}")
            data = b"x = 1\n"
            info.size = len(data)
            tar.addfile(info, io.BytesIO(data))
    return buffer.getvalue()


COMPILED = ("scripts/__pycache__/code.cpython-313.pyc", "scripts/code.pyc", "scripts/code.pyo",
            "scripts/CODE.PYC", "scripts/__PyCache__/notes.txt", ".pytest_cache/v/cache/lastfailed",
            ".PYTEST_CACHE/README.md", "scripts/Code.Pyo")


class ExtractRefusesCompiled(unittest.TestCase):
    def test_each_compiled_name_is_refused_before_anything_is_written(self):
        for name in COMPILED:
            dest = temporary(self, "r1b-extract-")
            with self.assertRaises(source.CompiledRefused) as refused:
                source._extract(archive(["SKILL.md", "scripts/code.py", name]), dest)
            self.assertEqual(refused.exception.code, "compiled-file")
            self.assertIsInstance(refused.exception, source.Refused)
            self.assertEqual(list(dest.iterdir()), [], name)

    def test_source_files_alone_extract(self):
        dest = temporary(self, "r1b-extract-")
        source._extract(archive(["SKILL.md", "scripts/code.py", "scripts/pyc_notes.md"]), dest)
        self.assertTrue((dest / "scripts" / "code.py").is_file())

    def test_compiled_matches_without_regard_to_case(self):
        for name in COMPILED:
            self.assertTrue(source.compiled(name), name)
        for name in ("scripts/code.py", "scripts/pycache.py", "docs/a.pyc.md", "pytest_cache/x"):
            self.assertFalse(source.compiled(name), name)


@unittest.skipUnless(GIT, "git is not installed")
class CommitFingerprintRefusesCompiled(unittest.TestCase):
    """A commit with a compiled file whose ledger was recorded without it (the fingerprint skips it)."""

    def setUp(self):
        self.folder = temporary(self, "r1b-mirror-")
        self.env = git_env(self.folder)
        origin = self.folder / "origin.git"
        git("init", "--bare", "--quiet", "-b", "main", str(origin))
        self.work = self.folder / "work"
        git("init", "--quiet", "-b", "main", str(self.work))
        git("-C", str(self.work), "remote", "add", "origin", str(origin))
        self.url = origin.as_uri()
        self.root = self.folder / "root"
        layout.write(self.root, self.url)
        mirror.create(self.root, self.env)

    def commit(self, version, compiled_name=None):
        skill = self.work / "shared" / "skills" / "manage-credentials"
        (skill / "scripts").mkdir(parents=True, exist_ok=True)
        (skill / "SKILL.md").write_text(SKILL_MD.format(version=version), "utf-8")
        (skill / "scripts" / "code.py").write_text(f"VERSION = {version!r}\n", "utf-8")
        if compiled_name:
            path = skill.joinpath(*compiled_name.split("/"))
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_bytes(b"\x00planted bytecode")
        ledger = {"version": version, "fingerprint": source.fingerprint(skill)}
        (skill / "VERSION-LEDGER.json").write_text(json.dumps(ledger), "utf-8")
        git("-C", str(self.work), "add", "-A", "-f")
        git("-C", str(self.work), "commit", "--quiet", "-m", f"version {version}")
        git("-C", str(self.work), "push", "--quiet", "--force", "origin", "main:main")
        if compiled_name:
            path.unlink()
            git("-C", str(self.work), "rm", "--quiet", "--cached", "-r", "--ignore-unmatch", "--", str(path))
        return git("-C", str(self.work), "rev-parse", "HEAD")

    def test_a_compiled_file_in_the_commit_is_never_offered(self):
        for number, name in enumerate(("scripts/__pycache__/code.cpython-313.pyc", "scripts/Code.PYO",
                                       ".pytest_cache/v/cache/lastfailed"), start=1):
            commit = self.commit(f"1.{number}.0", name)
            mirror.fetch(self.root, self.url, layout.REFSPEC, self.env)
            repo = self.root / "mirror" / "brain.git"
            with self.assertRaises(source.CompiledRefused, msg=name):
                source.commit_fingerprint(repo, commit, self.env)
            with self.assertRaises(source.CompiledRefused, msg=name):
                source.offer(self.root, self.env)

    def test_a_clean_commit_is_still_offered(self):
        commit = self.commit("1.1.0")
        mirror.fetch(self.root, self.url, layout.REFSPEC, self.env)
        self.assertEqual(source.offer(self.root, self.env).commit, commit)


if __name__ == "__main__":
    unittest.main()
