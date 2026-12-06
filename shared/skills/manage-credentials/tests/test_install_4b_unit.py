"""Packet 4B of Stage 4 (design credential-admin-stage-4.md 7): start.py, first.py and prune.py, unit by unit.

The published interface matches start and first; a verified copy passes, and one changed byte in a skill
file, a dependency, the Python copy or the root's start.py, an extra file, a missing current.json or a
loosened access list refuses; the boot modules are checked against the manifest before they are
imported; every start recovers a switch.json before it checks the interpreter and verifies, and checks
sys.executable, -I and -B; admit_tools proves the tools before writing the configuration, checks the
mirror as bare and every clone, and admits; the self-check refuses a keyring backend off the allowlist;
prune keeps the current and previous copy, a young partial and every Python a kept copy names; first.py
refuses before any other module when the proof fails, and refuses an old clone with an uncommitted
change or a commit no branch of origin holds."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import inspect
import json
import os
import shutil
import subprocess
import sys
import tempfile
import time
import types
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
SCRIPTS = SKILL / "scripts"
sys.path.insert(0, str(SCRIPTS))

import child_process  # noqa: E402
import install  # noqa: E402
from admin_page import gitconfig, proof  # noqa: E402
from install import first, layout, manifest, prune, source, start, switch  # noqa: E402

GIT = shutil.which("git")
IDENTITY = ["-c", "user.name=Test Person", "-c", "user.email=test.person@example.com"]
COMMIT = "a" * 40


def temporary(case, prefix):
    folder = Path(tempfile.mkdtemp(prefix=prefix))
    case.addCleanup(shutil.rmtree, folder, True)
    return folder


def git(*args, cwd=None):
    done = subprocess.run([GIT, *IDENTITY, *args], cwd=cwd, capture_output=True)
    if done.returncode != 0:
        raise AssertionError(f"git {args} failed: {done.stderr.decode()}")
    return done.stdout.decode().strip()


def make_python(root: Path, name: str = "3.13.7") -> Path:
    python = root / "python" / name
    (python / "Lib").mkdir(parents=True)
    (python / "python.exe").write_bytes(b"MZ python " + name.encode())
    (python / "pythonw.exe").write_bytes(b"MZ pythonw " + name.encode())
    (python / "Lib" / "os.py").write_text("# the standard library\n", "utf-8")
    manifest.write(python)
    return python


def make_partial(root: Path, version: str, commit: str = COMMIT, python: str = "3.13.7") -> str:
    """versions\\<version>-<commit12>.partial as an install leaves it before the switch; its name."""
    name = f"{version}-{commit[:12]}"
    partial = root / "versions" / f"{name}.partial"
    scripts = partial / "skill" / "scripts"
    for relative in start.BOOT_MODULES + ("install/start.py",):
        (scripts / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SCRIPTS / relative, scripts / relative)
    (partial / "skill" / "SKILL.md").write_text(f"---\nname: x\nmetadata:\n  version: {version}\n---\n", "utf-8")
    (partial / "skill" / "scripts" / "install_vault_agent_login.ps1").write_text("param($PythonExe, $Root)\n", "utf-8")
    ledger = {"fingerprint": source.fingerprint(partial / "skill"), "version": version}
    (partial / "skill" / "VERSION-LEDGER.json").write_text(json.dumps(ledger), "utf-8")
    (partial / "site-packages").mkdir()
    (partial / "site-packages" / "dependency.py").write_text("VALUE = 1\n", "utf-8")
    manifest.write(partial, version=version, commit=commit, python=root / "python" / python,
                   start=partial.joinpath(*start.VERSION_START))
    return name


class Installed(unittest.TestCase):
    """A root with one or two installed copies, made by the real switch (the autostart replaced)."""

    def setUp(self):
        self.home = temporary(self, "start-root-")
        patcher = mock.patch.dict(os.environ, {"USERPROFILE": str(self.home), "HOME": str(self.home)})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.root = layout.root(os.environ)
        self.root.mkdir(parents=True)
        # The real proof, of what lies inside the test root only: the folders above it (the user's
        # temporary folder) are this computer's, not the copy's.
        real, inside = proof.prove, os.path.normcase(str(self.root))
        patcher = mock.patch.object(proof, "prove", side_effect=lambda paths: [
            line for line in real(paths) if os.path.normcase(line).startswith(inside)])
        patcher.start()
        self.addCleanup(patcher.stop)
        self.python = make_python(self.root)
        layout.write(self.root, "https://example.com/owner/brain.git")
        patcher = mock.patch.object(switch, "AUTOSTART", lambda root, name: None)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.first = make_partial(self.root, "1.0.0")
        switch.apply(self.root, self.first)


class Interface(unittest.TestCase):
    def test_signatures_match_the_published_interface(self):
        modules = {"start": start, "first": first}
        for name, published in install.INTERFACE.items():
            module, _, function = name.rpartition(".")
            if module not in modules:
                continue
            signature = inspect.signature(getattr(modules[module], function))
            positional = [p for p in signature.parameters.values() if p.kind != p.KEYWORD_ONLY]
            self.assertEqual("(" + ", ".join(p.name for p in positional) + ")", published, name)
            for p in signature.parameters.values():
                if p.kind == p.KEYWORD_ONLY:
                    self.assertIsNot(p.default, p.empty, f"{name}: an added keyword needs a default")

    def test_the_root_and_the_version_are_found_from_the_file(self):
        base = Path(tempfile.gettempdir()) / "r"
        self.assertEqual(start.locate(base / "start.py"), (base, None))
        own = base / "versions" / "1.0.0-aaaaaaaaaaaa" / "skill" / "scripts" / "install" / "start.py"
        self.assertEqual(start.locate(own), (base, base / "versions" / "1.0.0-aaaaaaaaaaaa"))


class Verify(Installed):
    def test_a_verified_copy_passes(self):
        self.assertEqual(start.verify(self.root), [])
        self.assertEqual(start.boot_problems(self.root / "versions" / self.first), [])

    def assertRefused(self, fragment):
        problems = start.verify(self.root)
        self.assertTrue(problems, "a changed copy verified")
        self.assertTrue(any(fragment in line for line in problems), problems)

    def test_one_changed_byte_in_a_skill_file_refuses(self):
        path = self.root / "versions" / self.first / "skill" / "scripts" / "install" / "layout.py"
        path.write_bytes(path.read_bytes() + b"#")
        self.assertRefused("layout.py: it has changed")
        self.assertTrue(start.boot_problems(self.root / "versions" / self.first))

    def test_a_planted_compiled_boot_module_refuses_the_boot(self):
        cache = self.root / "versions" / self.first / "skill" / "scripts" / "install" / "__pycache__"
        cache.mkdir()
        (cache / "switch.cpython-313.pyc").write_bytes(b"planted")
        self.assertTrue(any("switch.cpython-313.pyc" in line
                            for line in start.boot_problems(self.root / "versions" / self.first)))
        self.assertRefused("not in the manifest")

    def test_a_changed_dependency_an_extra_file_and_the_python_copy_refuse(self):
        version = self.root / "versions" / self.first
        (version / "site-packages" / "dependency.py").write_text("VALUE = 2\n", "utf-8")
        self.assertRefused("dependency.py: it has changed")
        (version / "site-packages" / "dependency.py").write_text("VALUE = 1\n", "utf-8")
        (version / "site-packages" / "planted.pth").write_text("import evil\n", "utf-8")
        self.assertRefused("planted.pth: it is not in the manifest")
        (version / "site-packages" / "planted.pth").unlink()
        (self.python / "Lib" / "os.py").write_text("# changed\n", "utf-8")
        self.assertRefused("os.py: it has changed")

    def test_a_changed_root_start_refuses(self):
        (self.root / "start.py").write_bytes((self.root / "start.py").read_bytes() + b"\n")
        self.assertRefused("start.py: it has changed")

    def test_a_missing_current_json_refuses(self):
        (self.root / "current.json").unlink()
        self.assertRefused("current.json: it is missing")

    def test_a_ledger_that_does_not_match_refuses(self):
        version = self.root / "versions" / self.first
        (version / "skill" / "VERSION-LEDGER.json").write_text('{"version": "1.0.0", "fingerprint": "0"}', "utf-8")
        manifest.write(version, version="1.0.0", commit=COMMIT, python=self.python,
                       start=version.joinpath(*start.VERSION_START))
        self.assertRefused("do not match its VERSION-LEDGER.json")

    def test_a_modify_entry_added_for_users_on_one_file_refuses(self):
        target = self.root / "versions" / self.first / "site-packages" / "dependency.py"
        done = subprocess.run(["icacls", str(target), "/grant", "*S-1-5-32-545:(M)"], capture_output=True)
        self.assertEqual(done.returncode, 0, done.stdout)
        problems = start.verify(self.root)
        self.assertTrue(any(line.startswith(str(target)) for line in problems), problems)

    def test_an_access_list_problem_refuses(self):
        with mock.patch.object(proof, "prove", return_value=["X: Modify for Users. Repair: remove it"]) as prove:
            self.assertRefused("Modify for Users")
        proved = {os.path.normcase(str(path)) for path in prove.call_args.args[0]}
        for path in (self.root, self.root / "current.json", self.root / "start.py", self.python / "python.exe",
                     self.root / "versions" / self.first / "site-packages" / "dependency.py"):
            self.assertIn(os.path.normcase(str(path)), proved)


class Interpreter(Installed):
    flags = types.SimpleNamespace(isolated=1, dont_write_bytecode=True)

    def test_the_versions_own_python_with_both_flags_passes(self):
        self.assertEqual(start.check_interpreter(self.root, self.first, executable=str(self.python / "pythonw.exe"),
                                                 flags=self.flags, modules=["os"]), [])

    def test_another_python_refuses_naming_the_one_to_use(self):
        problems = start.check_interpreter(self.root, self.first, executable=sys.executable, flags=self.flags,
                                           modules=["os"])
        self.assertEqual(len(problems), 1)
        self.assertIn(str(self.python / "python.exe"), problems[0])

    def test_a_start_without_isolation_or_with_site_refuses(self):
        problems = start.check_interpreter(self.root, self.first, executable=str(self.python / "python.exe"),
                                           flags=types.SimpleNamespace(isolated=0, dont_write_bytecode=True),
                                           modules=["os", "site"])
        self.assertEqual(len(problems), 2, problems)


class MainOrder(Installed):
    def run_main(self, argv, verify_result=(), interpreter=()):
        calls = []
        patches = [
            mock.patch.object(start, "BOOT", lambda version: calls.append(("boot", version.name))),
            mock.patch.object(switch, "recover", side_effect=lambda root, **_: calls.append(("recover",)) or "reverted"),
            mock.patch.object(start, "check_interpreter",
                              side_effect=lambda root, name: calls.append(("interpreter", name)) or list(interpreter)),
            mock.patch.object(start, "verify", side_effect=lambda root, name=None: calls.append(("verify", name))
                              or list(verify_result)),
            mock.patch.object(start, "set_path", lambda version, python: calls.append(("path", version.name))),
            mock.patch.object(start, "admit_tools", side_effect=lambda root: calls.append(("admit",)) or {}),
            mock.patch.object(start, "RUN_ENTRY", side_effect=lambda command, args: calls.append(("run", command,
                                                                                            tuple(args))) or 0),
        ]
        for patcher in patches:
            patcher.start()
            self.addCleanup(patcher.stop)
        with mock.patch("sys.stderr"):
            code = start.main(argv, root=self.root)
        return code, calls

    def test_recover_comes_before_the_interpreter_check_and_verify_and_tools_before_the_entry(self):
        code, calls = self.run_main(["tray", "--no-prompt"])
        self.assertEqual(code, 0)
        kinds = [call[0] for call in calls]
        self.assertEqual(kinds, ["boot", "recover", "boot", "interpreter", "verify", "path", "admit", "run"])
        self.assertEqual(calls[-1], ("run", "tray", ("--no-prompt",)))

    def test_every_entry_admits_tools_and_only_tray_and_agent_prune(self):
        for entry in ("agent", "page", "cli"):
            code, calls = self.run_main([entry, "vaultctl", "status"] if entry == "cli" else [entry])
            kinds = [call[0] for call in calls]
            self.assertIn("admit", kinds, entry)
            self.assertLess(kinds.index("admit"), kinds.index("run"))
            self.assertNotIn("prune", kinds, entry)

    def test_a_failed_verification_refuses_before_the_path_and_the_entry(self):
        code, calls = self.run_main(["agent"], verify_result=["X: it has changed. Repair: go back"])
        self.assertEqual(code, start.REFUSED)
        kinds = [call[0] for call in calls]
        self.assertNotIn("path", kinds)
        self.assertNotIn("run", kinds)

    def test_a_foreign_python_refuses_before_verify(self):
        code, calls = self.run_main(["page"], interpreter=["C:\\other\\python.exe is not the Python"])
        self.assertEqual(code, start.REFUSED)
        self.assertNotIn("verify", [call[0] for call in calls])

    def test_a_cli_command_outside_the_list_refuses(self):
        with self.assertRaises(start.Refused):
            start.run_entry("cli", ["migrate_to_store"])

    def test_the_entry_runs_as_main_with_its_own_arguments(self):
        seen = {}

        def fake(module, run_name, alter_sys):
            seen.update(module=module, run_name=run_name, argv=list(sys.argv))
            raise SystemExit(3)
        saved = list(sys.argv)
        self.addCleanup(setattr, sys, "argv", saved)
        with mock.patch("runpy.run_module", fake):
            self.assertEqual(start.run_entry("cli", ["vaultctl", "status"]), 3)
        self.assertEqual(seen, {"module": "vaultctl", "run_name": "__main__", "argv": ["vaultctl.py", "status"]})


class Recovery(Installed):
    def test_a_crash_mid_switch_is_reverted_by_the_next_start_before_it_verifies(self):
        second = make_partial(self.root, "1.1.0", commit="b" * 40)
        crash = RuntimeError("power cut")

        def fail(*args):
            raise crash
        # The process dies after the rename and the start.py copy: nothing is undone.
        with mock.patch.object(switch, "write_root_manifest", side_effect=fail), \
                mock.patch.object(switch, "_revert", side_effect=fail):
            with self.assertRaises(switch.SwitchError):
                switch.apply(self.root, second)
        self.assertTrue((self.root / "switch.json").exists())
        self.assertTrue((self.root / "versions" / second).is_dir())
        seen = []
        with mock.patch.object(start, "BOOT", lambda version: seen.append(version.name)), \
                mock.patch.object(start, "check_interpreter", return_value=["stop here"]), mock.patch("sys.stderr"):
            self.assertEqual(start.main(["agent"], root=self.root), start.REFUSED)
        self.assertFalse((self.root / "switch.json").exists())
        self.assertEqual(json.loads((self.root / "current.json").read_text())["current"], self.first)
        self.assertEqual(start.verify(self.root), [])
        self.assertEqual(seen[0], self.first)
        self.assertTrue((self.root / "versions" / f"{second}.partial").is_dir())


class AdmitTools(Installed):
    def test_tools_are_proved_then_written_checked_and_admitted(self):
        mirror = self.root / layout.MIRROR
        mirror.mkdir(parents=True)
        (mirror / "HEAD").write_text("ref: refs/heads/main\n", "utf-8")
        for clone in ("brain-secrets", "brain-team-relay"):
            (self.root / "clones" / clone / ".git").mkdir(parents=True)
        tools = {"git": str(self.root / "t" / "git.exe"), "gh": str(self.root / "t" / "gh.exe"),
                 "ssh": str(self.root / "t" / "ssh.exe")}
        order, checked = [], []
        with mock.patch.object(proof, "prove", side_effect=lambda paths: order.append("prove") or []), \
                mock.patch.object(start, "_exec_path", return_value=str(self.root / "t")), \
                mock.patch.object(gitconfig, "write", side_effect=lambda *a, **k: order.append("write") or {"E": "1"}), \
                mock.patch.object(gitconfig, "check_clone",
                                  side_effect=lambda clone, git, env, bare=False: checked.append((Path(clone).name, bare))), \
                mock.patch.object(child_process, "admit", side_effect=lambda t, e: order.append(("admit", sorted(e)))):
            result = start.admit_tools(self.root, environ={"PATH": ""}, tools=tools)
        self.assertEqual(order[:3], ["prove", "prove", "write"])
        self.assertEqual(order[-1], ("admit", ["gh", "git", "ssh"]))
        self.assertEqual(checked, [("brain.git", True), ("brain-secrets", False), ("brain-team-relay", False)])
        self.assertEqual(result["tools"], tools)
        self.assertEqual(result["runtime"], self.root / start.RUNTIME)

    def test_a_tool_that_fails_its_proof_refuses_before_anything_is_written(self):
        with mock.patch.object(proof, "prove", return_value=["C:\\Git: Modify for Users"]), \
                mock.patch.object(gitconfig, "write") as write, mock.patch.object(child_process, "admit") as admit:
            with self.assertRaises(start.Refused):
                start.admit_tools(self.root, tools={"git": "C:\\Git\\git.exe", "gh": "C:\\gh.exe", "ssh": "C:\\s.exe"})
        write.assert_not_called()
        admit.assert_not_called()


class SelfCheck(unittest.TestCase):
    def test_a_keyring_backend_off_the_allowlist_fails(self):
        class Planted:
            pass
        with mock.patch("keyring.get_keyring", return_value=Planted()):
            problems = start.self_check()
        self.assertEqual(len(problems), 1)
        self.assertIn("not on the allowlist", problems[0])

    def test_the_allowed_backend_reaches_the_tray_check_without_reading_a_secret(self):
        backend = mock.MagicMock()
        tray = types.ModuleType("vault_tray")
        tray.self_check = lambda vault: 0
        seen = []

        def allowed(get):  # the inventory allowlist (4E), asked about the backend keys resolved
            seen.append(get())
            return "keyring.backends.Windows.WinVaultKeyring"
        with mock.patch("secret_store.keys._backend", return_value=backend), \
                mock.patch("admin_page.inventory.keyring_backend", side_effect=allowed), \
                mock.patch.dict(sys.modules, {"vault_tray": tray}):
            self.assertEqual(start.self_check(), [])
        self.assertEqual(seen, [backend])
        backend.get_password.assert_not_called()


class Prune(unittest.TestCase):
    def setUp(self):
        self.root = temporary(self, "prune-root-")
        for python in ("3.12.1", "3.13.7", "3.14.0"):
            make_python(self.root, python)
        names = {"0.9.0-cccccccccccc": "3.12.1", "1.0.0-aaaaaaaaaaaa": "3.13.7", "1.1.0-bbbbbbbbbbbb": "3.14.0"}
        for name, python in names.items():
            folder = self.root / "versions" / name
            folder.mkdir(parents=True)
            manifest.write(folder, python=self.root / "python" / python)
        (self.root / "current.json").write_text(json.dumps({"current": "1.1.0-bbbbbbbbbbbb",
                                                           "previous": "1.0.0-aaaaaaaaaaaa"}), "utf-8")

    def test_the_oldest_copy_and_the_python_only_it_names_go(self):
        removed = prune.prune(self.root, locked=True)
        self.assertEqual(sorted(path.name for path in removed), ["0.9.0-cccccccccccc", "3.12.1"])
        self.assertEqual(sorted(p.name for p in (self.root / "versions").iterdir()),
                         ["1.0.0-aaaaaaaaaaaa", "1.1.0-bbbbbbbbbbbb"])
        self.assertEqual(sorted(p.name for p in (self.root / "python").iterdir()), ["3.13.7", "3.14.0"])

    def test_a_python_a_kept_copy_names_is_never_removed(self):
        folder = self.root / "versions" / "1.0.0-aaaaaaaaaaaa"
        manifest.write(folder, python=self.root / "python" / "3.12.1")
        prune.prune(self.root, locked=True)
        self.assertTrue((self.root / "python" / "3.12.1").is_dir())
        self.assertFalse((self.root / "python" / "3.13.7").exists())

    def test_a_young_partial_stays_and_an_old_one_goes(self):
        young = self.root / "versions" / "1.2.0-dddddddddddd.partial"
        young.mkdir()
        self.assertNotIn(young, prune.plan(self.root))
        later = time.time() + prune.PARTIAL_KEPT_SECONDS + 60
        self.assertIn(young, prune.plan(self.root, now=later))

    def test_a_partial_without_a_manifest_keeps_every_python(self):
        (self.root / "versions" / "1.2.0-dddddddddddd.partial").mkdir()
        self.assertEqual([p.name for p in prune.plan(self.root)], ["0.9.0-cccccccccccc"])

    def test_nothing_goes_while_a_switch_is_unfinished_or_the_lock_is_held(self):
        (self.root / "switch.json").write_text("{}", "utf-8")
        self.assertEqual(prune.plan(self.root), [])
        (self.root / "switch.json").unlink()
        from secret_store.repo import repo_lock
        with repo_lock(self.root / prune.LOCK):
            done = subprocess.run([sys.executable, "-c", "import sys; sys.path.insert(0, sys.argv[1]); "
                                   "from install import prune; print(len(prune.prune(sys.argv[2])))",
                                   str(SCRIPTS), str(self.root)], capture_output=True, text=True, timeout=60)
        self.assertEqual(done.stdout.strip(), "0", done.stderr)
        self.assertTrue((self.root / "versions" / "0.9.0-cccccccccccc").is_dir())


class First(unittest.TestCase):
    def test_a_failed_proof_refuses_before_any_other_module_of_the_skill(self):
        for name in ("install.acl", "install.pycopy"):
            sys.modules.pop(name, None)
        fake_proof = types.SimpleNamespace(prove=lambda paths: ["C:\\dev: Modify for Authenticated Users. Repair: x"])
        with mock.patch.object(first, "load_proof", return_value=fake_proof), \
                mock.patch.object(first, "run") as run, mock.patch("sys.stderr"):
            self.assertEqual(first.main(["--repository", "brain"]), first.REFUSED)
        run.assert_not_called()
        self.assertNotIn("install.acl", sys.modules)
        self.assertNotIn("install.pycopy", sys.modules)

    def test_the_proof_covers_the_interpreter_skill_brain_config_and_clones(self):
        brain = temporary(self, "first-brain-")
        places = {"config": brain / "secret-store.json", "personal_clone": brain / "brain-secrets",
                  "relay_clone": brain / "brain-team-relay", "team_clone": brain / "brain-team-secrets"}
        places["config"].write_text("{}", "utf-8")
        for key in first.CLONE_NAMES:
            (places[key] / ".git").mkdir(parents=True)
        proved = {os.path.normcase(os.path.abspath(p)) for p in first.proof_paths(brain, places)}
        wanted = [sys.executable, first.SKILL, SCRIPTS / "install" / "first.py", brain / ".git", places["config"]]
        wanted += [places[key] / ".git" for key in first.CLONE_NAMES]
        for path in wanted:
            self.assertIn(os.path.normcase(os.path.abspath(path)), proved, path)

    def test_an_old_clone_ahead_or_dirty_refuses_and_a_clean_one_passes(self):
        base = temporary(self, "first-clones-")
        remote = base / "remote.git"
        git("init", "--bare", "--quiet", str(remote))
        seed = base / "seed"
        git("clone", "--quiet", str(remote), str(seed))
        (seed / "a.txt").write_text("a\n", "utf-8")
        git("add", "a.txt", cwd=seed)
        git("commit", "--quiet", "-m", "first", cwd=seed)
        git("push", "--quiet", "origin", "HEAD:refs/heads/main", cwd=seed)
        clones = {}
        for key in first.CLONE_NAMES:
            clones[key] = base / key
            git("clone", "--quiet", "--branch", "main", str(remote), str(clones[key]))
            git("config", "user.name", "Test Person", cwd=clones[key])
            git("config", "user.email", "test.person@example.com", cwd=clones[key])
        env = {"PATH": os.path.dirname(GIT), "GIT_CONFIG_NOSYSTEM": "1", "HOME": str(base),
               "GIT_CONFIG_GLOBAL": os.devnull, **{k: os.environ[k] for k in ("SYSTEMROOT", "TEMP", "TMP")
                                                    if k in os.environ}}
        places = {"config": base / "none.json", **clones}
        self.assertEqual(first.clone_problems(places, GIT, env), [])
        (clones["personal_clone"] / "b.txt").write_text("b\n", "utf-8")
        git("add", "b.txt", cwd=clones["personal_clone"])
        git("commit", "--quiet", "-m", "not pushed", cwd=clones["personal_clone"])
        (clones["team_clone"] / "c.txt").write_text("c\n", "utf-8")
        problems = first.clone_problems(places, GIT, env)
        self.assertEqual(len(problems), 2, problems)
        self.assertIn("on no branch of origin", problems[0])
        self.assertIn("personal_clone", problems[0])
        self.assertIn("not committed", problems[1])
        self.assertIn("team_clone", problems[1])

    def test_the_origin_url_comes_from_the_owner_profile(self):
        brain = temporary(self, "first-owner-")
        (brain / "memory").mkdir()
        (brain / "memory" / "OWNER.md").write_text("---\ngithub_account: someone\n---\n", "utf-8")
        self.assertEqual(first.origin_url(brain, "brain", None), "https://github.com/someone/brain.git")
        self.assertEqual(first.origin_url(brain, None, "file:///x"), "file:///x")
        with self.assertRaises(first.Refused):
            first.origin_url(brain, None, None)


if __name__ == "__main__":
    unittest.main()
