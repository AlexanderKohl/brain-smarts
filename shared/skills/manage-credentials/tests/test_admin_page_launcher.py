"""The launcher of the credential admin page (design credential-admin-page.md 1.5, 1.7 and 1.9; packet
1G): a writable folder, a link, an interpreter in a writable folder, a clone with an extra key or an
include, or a tool that cannot be resolved stops the launcher, naming the problem and its repair,
before any other module of the skill is imported (checked in a fresh process through sys.modules);
admin-page and its alias relay-page reach the launcher before any other skill import."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import json
import os
import shutil
import subprocess
import sys
import tempfile
import textwrap
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
WINDOWS = os.name == "nt"
GIT = shutil.which("git")

# Run in a fresh process: the launcher with one condition set, then the skill modules imported.
CHILD = textwrap.dedent(r'''
    import json, sys
    from pathlib import Path
    scripts, case, folder = Path(sys.argv[1]), sys.argv[2], Path(sys.argv[3])
    sys.path.insert(0, str(scripts))
    from admin_page import launch, proof, gitconfig
    real_prove = proof.prove
    if case == "file-grant":  # the code folder is the test's, walked as the launcher walks scripts
        launch.interpreter_paths = lambda: []
        launch.skill_paths = lambda root: launch.code_paths(folder)
    elif case in ("writable", "interpreter", "link"):
        launch.interpreter_paths = lambda: [folder / "python.exe" if case == "interpreter" else folder]
        launch.skill_paths = lambda root: []
    else:  # the code is taken as proved; the clone or the tools decide
        proof.prove = lambda required: []
        launch.store_places = lambda root: ([folder / "clone"], folder / "checkpoint")
        if case == "no-tool":
            gitconfig.resolve_tools = lambda search_path=None: (_ for _ in ()).throw(
                gitconfig.Refused("gh cannot be found on PATH. Repair: install it, or put its folder on PATH"))
        else:
            gh, ssh = folder / "gh.exe", folder / "ssh.exe"
            gh.write_text("x"); ssh.write_text("x")
            launch.gitconfig.resolve_tools = lambda search_path=None: {"git": sys.argv[4], "gh": str(gh), "ssh": str(ssh)}
            launch.gitconfig.global_identity = lambda *a, **k: ("Test Person", "test.person@example.com")
    served = []
    code = launch.main([], serve=lambda argv, launched: served.append(1) or 0)
    skill = sorted(name for name in sys.modules
                   if name.split(".")[0] in ("secret_store", "team_relay", "brain_secrets", "portable_vault",
                                             "vault_broker_client", "token_relay", "team_github")
                   or name in ("admin_page.server", "admin_page.inventory", "admin_page.jobs", "admin_page.forms",
                               "admin_page.windows", "admin_page.health", "admin_page.operations"))
    print(json.dumps({"code": code, "served": served, "skill": skill}))
''')


def icacls(path, *args):
    subprocess.run(["icacls", str(path), *args], check=True, capture_output=True)


class Launcher(unittest.TestCase):
    def setUp(self):
        self.root = Path(tempfile.mkdtemp(prefix="admin-launch-"))
        self.addCleanup(self._remove)
        self.script = self.root / "child.py"
        self.script.write_text(CHILD, "utf-8")

    def _remove(self):
        if WINDOWS:
            subprocess.run(["icacls", str(self.root), "/reset", "/T", "/Q"], capture_output=True)
        shutil.rmtree(self.root, True)

    def launch(self, case, folder):
        done = subprocess.run([sys.executable, str(self.script), str(SCRIPTS), case, str(folder), str(GIT or "")],
                              capture_output=True, text=True, timeout=120)
        self.assertEqual(done.returncode, 0, done.stderr)
        result = json.loads(done.stdout.strip().splitlines()[-1])
        return result, done.stderr

    def assert_refused(self, case, folder, needle):
        result, stderr = self.launch(case, folder)
        self.assertEqual(result["code"], 2, stderr)
        self.assertEqual(result["served"], [])
        self.assertEqual(result["skill"], [], "a skill module was imported before the refusal")
        self.assertIn("The credential admin page does not start:", stderr)
        self.assertIn(needle, stderr)
        self.assertIn("Repair:", stderr)

    def writable(self, name):
        folder = self.root / name
        folder.mkdir()
        if WINDOWS:
            icacls(folder, "/grant", "*S-1-1-0:(OI)(CI)M")
        else:
            folder.chmod(0o777)
        return folder

    def test_a_writable_folder_stops_the_launcher(self):
        folder = self.writable("writable")
        self.assert_refused("writable", folder, str(folder))

    def test_an_interpreter_in_a_writable_folder_stops_the_launcher(self):
        folder = self.writable("interpreter")
        (folder / "python.exe").write_text("x", "utf-8")
        self.assert_refused("interpreter", folder, str(folder))

    def test_a_link_stops_the_launcher(self):
        target, link = self.root / "target", self.root / "link"
        target.mkdir()
        if WINDOWS:
            import _winapi
            _winapi.CreateJunction(str(target), str(link))
        else:
            os.symlink(target, link)
        self.assert_refused("link", link, "link or junction")

    def test_a_module_granted_to_another_account_stops_the_launcher(self):
        code = self.root / "code"
        module = code / "package" / "module.py"
        module.parent.mkdir(parents=True)
        module.write_text("x = 1\n", "utf-8")
        if WINDOWS:
            icacls(module, "/grant", "*S-1-1-0:(W)")  # the file's own list; its folders stay private
        else:
            module.chmod(0o666)
        self.assert_refused("file-grant", code, str(module))

    def test_the_launcher_proves_every_file_under_scripts(self):
        sys.path.insert(0, str(SCRIPTS))
        self.addCleanup(sys.path.remove, str(SCRIPTS))
        from admin_page import launch
        listed = {os.path.normcase(str(p)) for p in launch.skill_paths(self.root)}
        for path in SCRIPTS.rglob("*"):
            self.assertIn(os.path.normcase(str(path)), listed)

    def test_a_tool_that_cannot_be_resolved_stops_the_launcher(self):
        self.assert_refused("no-tool", self.root, "gh cannot be found")

    @unittest.skipUnless(GIT, "git is not installed")
    def clone(self, *settings):
        clone = self.root / "clone"
        subprocess.run([GIT, "init", "--quiet", str(clone)], check=True, capture_output=True)
        for key, value in settings:
            subprocess.run([GIT, "-C", str(clone), "config", "--local", key, value], check=True, capture_output=True)
        return clone

    @unittest.skipUnless(GIT, "git is not installed")
    def test_an_extra_key_in_a_clone_stops_the_launcher(self):
        self.clone(("core.sshCommand", "evil"))
        self.assert_refused("clone", self.root, "core.sshcommand")

    @unittest.skipUnless(GIT, "git is not installed")
    def test_an_include_in_a_clone_stops_the_launcher(self):
        self.clone(("include.path", "elsewhere"))
        self.assert_refused("clone", self.root, "include.path")

    @unittest.skipUnless(GIT, "git is not installed")
    def test_a_clean_clone_reaches_the_server(self):
        self.clone(("user.name", "Test Person"), ("user.email", "test.person@example.com"))
        result, stderr = self.launch("clone", self.root)  # the proof of the code is taken as passed here
        self.assertEqual(result["code"], 0, stderr)
        self.assertEqual(result["served"], [1])


class PageCommands(unittest.TestCase):
    def test_admin_page_and_relay_page_reach_the_launcher_before_any_skill_import(self):
        script = textwrap.dedent(r'''
            import json, sys
            sys.path.insert(0, sys.argv[1])
            import types
            calls = []
            fake = types.ModuleType("admin_page.launch")
            fake.main = lambda argv=None, serve=None: calls.append(1) or 7
            import admin_page
            sys.modules["admin_page.launch"] = fake
            admin_page.launch = fake
            import brain_secrets
            codes = [brain_secrets.main([sys.argv[2]])]
            skill = sorted(n for n in sys.modules if n.split(".")[0] in ("secret_store", "team_relay"))
            print(json.dumps({"codes": codes, "calls": calls, "skill": skill}))
        ''')
        for command in ("admin-page", "relay-page"):
            with self.subTest(command=command):
                done = subprocess.run([sys.executable, "-c", script, str(SCRIPTS), command], capture_output=True,
                                      text=True, timeout=120)
                self.assertEqual(done.returncode, 0, done.stderr)
                result = json.loads(done.stdout.strip().splitlines()[-1])
                self.assertEqual(result, {"codes": [7], "calls": [1], "skill": []})


if __name__ == "__main__":
    unittest.main()
