"""The admitted Git and SSH configuration of the credential admin page (design credential-admin-page.md
1.5 and 1.9, "Launch, proof, configuration"; round 3 findings 7 and 8, round 4 finding 4; packet 1G).

write() sets exactly the admitted keys, with the proved gh as the HTTPS helper and the proved ssh with
the written ssh_config; no GIT_* or SSH_* variable of the caller reaches a child; verify() refuses an
extra key, an include, a helper or ssh outside the proved set, a forbidden ssh option and a hook;
check_clone() allows only the clone keys and refuses another key, an include and a transport helper;
a missing or invalid global identity refuses; an existing store opens, and reopens after clone_or_open
has written its user.* keys; child_process resolves an admitted tool for run and popen."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(HERE))

import child_process  # noqa: E402
from admin_page import gitconfig  # noqa: E402
from test_secret_store_store import StoreCase, setUpModule, tearDownModule  # noqa: E402,F401

GIT = shutil.which("git")
IDENTITY = ("Test Person", "test.person@example.com")


def git(*args, cwd):
    subprocess.run([GIT, *args], cwd=cwd, check=True, capture_output=True)


@unittest.skipUnless(GIT, "git is not installed")
class Written(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="admin-gitconfig-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.runtime = self.root / "runtime"
        self.runtime.mkdir()
        tools_dir = self.root / "tools"
        tools_dir.mkdir()
        self.tools = {"git": os.path.abspath(GIT), "gh": str(tools_dir / "gh.exe"), "ssh": str(tools_dir / "ssh.exe")}
        self.source = {"HOME": str(self.root), "USERPROFILE": str(self.root), "SYSTEMROOT": os.environ.get("SYSTEMROOT", ""),
                       "GIT_SSH": "evil", "GIT_ASKPASS": "evil", "GIT_EXEC_PATH": "evil",
                       "GIT_CONFIG_PARAMETERS": "'core.pager=evil'", "SSH_ASKPASS": "evil", "GH_TOKEN": "evil"}
        self.env = gitconfig.write(self.runtime, self.tools, IDENTITY, self.source)

    def entries(self):
        return dict(gitconfig._entries(self.tools["git"], self.runtime / "gitconfig", self.env))

    def test_exactly_the_admitted_keys(self):
        values = self.entries()
        self.assertEqual(set(values), gitconfig.WRITTEN_KEYS)
        self.assertEqual((values["user.name"], values["user.email"]), IDENTITY)
        self.assertEqual((values["core.fsmonitor"], values["commit.gpgsign"]), ("false", "false"))
        self.assertIn("auth git-credential", values["credential.helper"])
        self.assertIn("gh.exe", values["credential.helper"])
        self.assertIn("-F", values["core.sshcommand"])
        for unset in ("gpg.program", "gpg.ssh.program", "core.editor", "core.pager", "diff.external", "merge.tool"):
            self.assertNotIn(unset, values)
        self.assertEqual(list((self.runtime / "hooks").iterdir()), [])

    def test_the_childrens_environment(self):
        self.assertEqual(self.env["GIT_CONFIG_NOSYSTEM"], "1")
        self.assertEqual(Path(self.env["GIT_CONFIG_GLOBAL"]), self.runtime / "gitconfig")
        self.assertEqual(self.env["GIT_TERMINAL_PROMPT"], "0")
        self.assertEqual(self.env["GH_PROMPT_DISABLED"], "1")
        for name in self.env:
            self.assertFalse(name.startswith(("GIT_SSH", "GIT_ASKPASS", "GIT_EXEC", "GIT_CONFIG_PARAMETERS", "SSH_ASKPASS")),
                             name)
        self.assertNotIn("GH_TOKEN", self.env)
        self.assertNotIn("GH_TOKEN", gitconfig.gh_environment(self.tools, self.source))
        self.assertEqual(self.env["PATH"].split(os.pathsep), list(dict.fromkeys(os.path.dirname(p) for p in
                                                                                  self.tools.values())))
        ssh = (self.runtime / "ssh_config").read_text("utf-8").lower()
        for word in gitconfig.SSH_FORBIDDEN:
            self.assertNotIn(word + " ", ssh)

    def refused(self, needle=None):
        with self.assertRaises(gitconfig.Refused) as caught:
            gitconfig.verify(self.runtime, self.tools, self.env)
        if needle:
            self.assertIn(needle, str(caught.exception))

    def append(self, text):
        with open(self.runtime / "gitconfig", "a", encoding="utf-8") as handle:
            handle.write(text)

    def test_an_extra_key_is_refused_naming_it(self):
        self.append("[alias]\n\tx = !evil\n")
        self.refused("alias.x")

    def test_an_include_is_refused(self):
        self.append("[include]\n\tpath = elsewhere\n")
        self.refused("include.path")

    def test_a_helper_outside_the_proved_set_is_refused(self):
        text = (self.runtime / "gitconfig").read_text("utf-8").replace("gh.exe", "other.exe")
        (self.runtime / "gitconfig").write_text(text, "utf-8")
        self.refused("credential.helper")

    def test_an_ssh_outside_the_proved_set_is_refused(self):
        text = (self.runtime / "gitconfig").read_text("utf-8").replace("ssh.exe", "plink.exe")
        (self.runtime / "gitconfig").write_text(text, "utf-8")
        self.refused("core.sshCommand")

    def test_a_forbidden_ssh_option_is_refused(self):
        with open(self.runtime / "ssh_config", "a", encoding="utf-8") as handle:
            handle.write("    ProxyCommand evil\n")
        self.refused("proxycommand")

    def test_a_forbidden_ssh_option_after_the_first_word_is_refused(self):
        """ssh reads every keyword of a line, so the check reads every token, not only the first word."""
        original = (self.runtime / "ssh_config").read_text("utf-8")
        for line, word in (("Host * ProxyCommand=evil", "proxycommand"), ("Host x ProxyJump evil", "proxyjump"),
                           ("BatchMode yes LocalCommand=evil", "localcommand"),
                           ("Host * \"Include\" elsewhere", "include")):
            with self.subTest(line=line):
                (self.runtime / "ssh_config").write_text(original + line + "\n", "utf-8")
                self.refused(word)
        (self.runtime / "ssh_config").write_text(original, "utf-8")
        gitconfig.verify(self.runtime, self.tools, self.env)

    def test_a_hook_is_refused(self):
        (self.runtime / "hooks" / "pre-commit").write_text("evil", "utf-8")
        self.refused("hooksPath")
        with self.assertRaises(gitconfig.Refused):
            gitconfig.write(self.runtime, self.tools, IDENTITY, self.source)

    def test_a_tool_without_a_proved_path_is_refused(self):
        with self.assertRaises(gitconfig.Refused):
            gitconfig.write(self.runtime, {**self.tools, "gh": "gh"}, IDENTITY, self.source)
        with self.assertRaises(gitconfig.Refused):
            gitconfig.write(self.runtime, {"git": self.tools["git"]}, IDENTITY, self.source)


class Identity(unittest.TestCase):
    def test_invalid_identities_are_refused(self):
        for name, email in (("", "a@example.com"), ("A\nB", "a@example.com"), ("A" * 129, "a@example.com"),
                            ("Name <x>", "a@example.com"), (" Name", "a@example.com"), ("Name", ""),
                            ("Name", "not-an-address"), ("Name", "a@b"), ("Name", "a" * 250 + "@example.com")):
            with self.subTest(name=name, email=email):
                with self.assertRaises(gitconfig.Refused):
                    gitconfig.validate_identity(name, email)
        gitconfig.validate_identity(*IDENTITY)

    @unittest.skipUnless(GIT, "git is not installed")
    def test_a_missing_global_identity_refuses_the_start(self):
        home = Path(tempfile.mkdtemp(prefix="admin-home-"))
        self.addCleanup(shutil.rmtree, home, True)
        tools = {"git": os.path.abspath(GIT)}
        source = {"HOME": str(home), "USERPROFILE": str(home), "XDG_CONFIG_HOME": str(home / "xdg")}
        with self.assertRaisesRegex(gitconfig.Refused, "user.name"):
            gitconfig.global_identity(tools["git"], tools, source)
        (home / ".gitconfig").write_text("[user]\n\tname = Test Person\n\temail = not-an-address\n", "utf-8")
        with self.assertRaisesRegex(gitconfig.Refused, "user.email"):
            gitconfig.global_identity(tools["git"], tools, source)
        (home / ".gitconfig").write_text("[user]\n\tname = Test Person\n\temail = test.person@example.com\n", "utf-8")
        self.assertEqual(gitconfig.global_identity(tools["git"], tools, source), IDENTITY)


@unittest.skipUnless(GIT, "git is not installed")
class Clones(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="admin-clone-"))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.clone = self.root / "clone"
        self.clone.mkdir()
        git("init", "--quiet", cwd=self.clone)
        git("remote", "add", "origin", "https://github.com/example-team/brain-team-secrets.git", cwd=self.clone)
        git("config", "--local", "user.name", IDENTITY[0], cwd=self.clone)
        git("config", "--local", "user.email", IDENTITY[1], cwd=self.clone)
        git("config", "--local", "branch.main.remote", "origin", cwd=self.clone)
        self.env = {"GIT_CONFIG_NOSYSTEM": "1", "PATH": os.path.dirname(GIT), "HOME": str(self.root),
                    "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")}

    def check(self):
        gitconfig.check_clone(self.clone, os.path.abspath(GIT), self.env)

    def test_the_allowed_keys_pass(self):
        self.check()

    def test_another_key_is_refused_naming_it(self):
        git("config", "--local", "core.sshCommand", "evil", cwd=self.clone)
        with self.assertRaisesRegex(gitconfig.Refused, "core.sshcommand"):
            self.check()

    def test_an_include_is_refused(self):
        git("config", "--local", "include.path", "elsewhere", cwd=self.clone)
        with self.assertRaisesRegex(gitconfig.Refused, "include.path"):
            self.check()

    def test_a_transport_helper_url_is_refused(self):
        git("remote", "set-url", "origin", "ext::sh -c evil", cwd=self.clone)
        with self.assertRaisesRegex(gitconfig.Refused, "transport helper"):
            self.check()


class ExistingStore(StoreCase):
    """An existing store opens, and reopens after clone_or_open has written its user.* keys, with the
    clone allowlist the launcher applies (round 4, finding 4)."""

    def test_open_and_reopen_pass_the_clone_allowlist(self):
        first, _pinned = self.init()
        env = {"GIT_CONFIG_NOSYSTEM": "1", "PATH": os.path.dirname(GIT), "HOME": os.environ.get("HOME", ""),
               "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")}
        gitconfig.check_clone(first.clone, os.path.abspath(GIT), env)
        reopened = self.store("a").open()
        gitconfig.check_clone(reopened.clone, os.path.abspath(GIT), env)
        keys = dict(gitconfig._entries(os.path.abspath(GIT), Path(reopened.clone) / ".git" / "config", env))
        self.assertIn("user.name", keys)
        self.assertIn("user.email", keys)


class Resolver(unittest.TestCase):
    def setUp(self):
        self.addCleanup(child_process.admit, {}, {})
        self.git = os.path.abspath(GIT or sys.executable)
        child_process.admit({"git": self.git}, {"git": {"GIT_CONFIG_NOSYSTEM": "1", "PATH": "x"}})

    def test_run_and_popen_use_the_resolved_path_and_the_tools_environment(self):
        with mock.patch.object(subprocess, "run") as run, mock.patch.object(subprocess, "Popen") as popen:
            child_process.run(["git", "status"], env={"GIT_SSH": "evil"})
            child_process.popen(["git", "commit"], env={"GIT_SSH": "evil"})
        for call in (run.call_args, popen.call_args):
            self.assertEqual(call.args[0], [self.git, call.args[0][1]])
            self.assertEqual(call.kwargs["env"], {"GIT_CONFIG_NOSYSTEM": "1", "PATH": "x"})
        self.assertEqual(child_process.command("git", ["log"]), [self.git, "log"])

    def test_a_bare_name_outside_the_tools_is_refused(self):
        with self.assertRaises(child_process.NotAdmitted):
            child_process.command("curl", ["x"])
        with mock.patch.object(subprocess, "run"), self.assertRaises(child_process.NotAdmitted):
            child_process.run(["curl", "x"])

    def test_an_absolute_path_outside_is_started_as_given_and_withdrawal_restores_todays_behaviour(self):
        self.assertEqual(child_process.command(sys.executable, ["-V"]), [sys.executable, "-V"])
        child_process.admit({}, {})
        self.assertEqual(child_process.command("git", ["log"]), ["git", "log"])
        self.assertEqual(child_process.admitted(), {})

    def test_the_commit_child_goes_through_the_resolver(self):
        source = (SCRIPTS / "secret_store" / "repo.py").read_text("utf-8")
        self.assertIn("child_process.popen(", source)
        self.assertNotIn("subprocess.Popen(", source)


if __name__ == "__main__":
    unittest.main()
