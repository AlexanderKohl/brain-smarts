"""first.py --fresh: a person with no vault yet is installed from one commit of the original's main, and nothing an earlier
version left on the computer is looked for, opened or moved. The mirror and its Git are real; no network."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from install import first, fresh, layout, migrate, mirror, source  # noqa: E402

GIT = shutil.which("git")
ID = "a" * 40
LINE = ["--fresh", "--origin", "https://example.com/original/brain.git", "--expect", "1.0.0:" + "f" * 64, "--commit", ID]


def parsed(words):
    return first.build_parser().parse_args(words)


class TheLine(unittest.TestCase):
    def refused(self, words, version=(3, 13), environ=None):
        with self.assertRaises(fresh.Refused) as caught:
            fresh.check(parsed(words), version=version, environ=environ or {})
        return str(caught.exception)

    def test_the_whole_line_passes_and_a_part_of_it_does_not(self):
        fresh.check(parsed(LINE), version=(3, 13), environ={})
        for name in ("--origin", "--expect", "--commit"):
            at = LINE.index(name)
            self.assertIn("whole line", self.refused(LINE[:at] + LINE[at + 2:]), name)
        for commit in (ID[:12], "main", ID + "0", ID.upper()):
            self.assertIn("full commit id", self.refused(LINE[:-1] + [commit]), commit)

    def test_another_python_and_an_earlier_vaults_variable_are_refused(self):
        self.assertIn("3.12", self.refused(LINE, version=(3, 12)))
        self.assertIn("earlier vault", self.refused(LINE, environ={migrate.VAULT_PATH_VARIABLE: "somewhere"}))

    def test_an_ordinary_install_is_as_before_and_takes_no_commit(self):
        fresh.check(parsed([]), version=(3, 12), environ={migrate.VAULT_PATH_VARIABLE: "somewhere"})
        self.assertIn("--fresh only", self.refused(["--commit", ID]))


class NoEarlierVault(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="fresh-")).resolve() / "vault"
        self.root.mkdir()
        self.addCleanup(shutil.rmtree, self.root.parent, True)

    def test_every_old_place_is_one_that_does_not_exist_though_old_ones_do(self):
        for name in ("brain-secrets", "brain-team-secrets", "brain-team-relay"):
            (self.root.parent / name / ".git").mkdir(parents=True)
        places = fresh.settled(lambda paths: [], self.root)
        self.assertEqual(set(places), {"config", "personal_clone", "relay_clone", "team_clone", "vault_data"})
        for path in places.values():
            self.assertFalse(path.exists())
            self.assertEqual(path.parent, self.root / fresh.NOTHING)
        self.assertEqual(first.clone_paths(places), [])

    def test_the_shared_move_finds_nothing_makes_nothing_old_and_says_one_line(self):
        places = fresh.places(self.root)
        plan = migrate.plan(self.root, self.root.parent / "checkout", places, LINE[2])
        self.assertEqual(plan.urls, {})
        migrate.move(plan, agreed=True, check=lambda: [], say=lambda line: None,
                     opener=mock.Mock(side_effect=AssertionError("a store was opened")),
                     relay=mock.Mock(side_effect=AssertionError("a relay was opened")))
        self.assertTrue(migrate.done(self.root, "layout"))
        self.assertFalse((self.root / fresh.NOTHING).exists())
        self.assertFalse((self.root / "config" / "secret-store.json").exists())
        self.assertEqual(len(migrate.closing_lines(places, variable_set=False)), 1)
        self.assertEqual(fresh.settled(lambda paths: [], self.root), places)  # a rerun after a stop goes on
        migrate.record(self.root, "launched")
        self.assertIsNone(fresh.settled(lambda paths: [], self.root))

    def test_the_tray_waits_for_the_join_after_a_fresh_install_only(self):
        self.assertIs(fresh.restart(parsed([])), migrate.restart_tray)
        with mock.patch.object(migrate, "start_tray", side_effect=AssertionError("a vault without a store was started")):
            self.assertIn("not started", fresh.restart(parsed(LINE))(self.root, say=print, ask=input))

    def test_a_move_of_a_real_earlier_vault_is_never_taken_over(self):
        places = {**fresh.places(self.root), "personal_clone": self.root.parent / "brain-secrets"}
        migrate._write(self.root, {"steps": [], "old": {key: str(path) for key, path in places.items()}})
        with self.assertRaises(fresh.Refused) as caught:
            fresh.settled(lambda paths: [], self.root)
        self.assertIn("earlier vault", str(caught.exception))

    def test_a_journal_others_can_change_is_not_read(self):
        migrate._write(self.root, {"steps": []})
        with self.assertRaises(fresh.Refused) as caught:
            fresh.settled(lambda paths: ["others can change it"], self.root)
        self.assertIn("others can change it", str(caught.exception))


@unittest.skipUnless(GIT, "needs git")
class OnlyTheOriginalsMain(unittest.TestCase):
    def setUp(self):
        self.folder = Path(tempfile.mkdtemp(prefix="fresh-git-")).resolve()
        self.addCleanup(shutil.rmtree, self.folder, True)
        self.root, self.work = self.folder / "vault", self.folder / "work"
        self.root.mkdir()
        self.env = {"PATH": os.path.dirname(GIT), "HOME": str(self.folder), "GIT_CONFIG_NOSYSTEM": "1",
                    "GIT_CONFIG_GLOBAL": str(self.folder / "config")}
        (self.folder / "config").write_text("[user]\n\tname = Test Person\n\temail = person@example.com\n", "utf-8")
        self.env.update({name: os.environ[name] for name in ("SYSTEMROOT", "TEMP", "TMP") if os.environ.get(name)})
        self.git("init", "-q", "-b", "main", str(self.work))
        self.first, self.second = self.commit("one"), self.commit("two")
        self.git("-C", str(self.work), "checkout", "-q", "-b", "side", self.first)
        self.side = self.commit("side")

    def git(self, *args):
        done = subprocess.run([GIT, *args], env=self.env, capture_output=True, text=True)
        self.assertEqual(done.returncode, 0, done.stderr)
        return done.stdout.strip()

    def commit(self, text):
        self.git("-C", str(self.work), "commit", "-q", "--allow-empty", "-m", text)
        return self.git("-C", str(self.work), "rev-parse", "HEAD")

    def test_an_older_commit_of_main_is_offered_and_another_branchs_is_not(self):
        bare = self.root / layout.MIRROR
        self.git("init", "-q", "--bare", str(bare))
        self.git("--git-dir", str(bare), "fetch", "-q", str(self.work), layout.REFSPEC)
        with mock.patch.object(mirror, "check", return_value=bare), \
                mock.patch.object(mirror, "git_path", return_value=GIT), \
                mock.patch.object(source, "offer", side_effect=lambda root, env, **how: how) as offered:
            for commit in (self.first, self.second):
                self.assertEqual(fresh.offer(self.root, SimpleNamespace(fresh=True, commit=commit), self.env, repair=False),
                                 {"commit": commit, "repair": False})
            offered.reset_mock()
            for commit in (self.side, "b" * 40):
                with self.assertRaises(source.Refused) as caught:
                    fresh.offer(self.root, SimpleNamespace(fresh=True, commit=commit), self.env, repair=False)
                self.assertIn("not on the original's main", str(caught.exception))
            offered.assert_not_called()
            self.assertEqual(fresh.offer(self.root, parsed([]), self.env, repair=True), {"commit": None, "repair": True})


if __name__ == "__main__":
    unittest.main()
