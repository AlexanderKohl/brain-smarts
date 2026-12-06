"""Packet 4A of Stage 4 (design credential-admin-stage-4.md 7): the installer's modules, unit by unit.

The published interface matches the implemented signatures; layout gives the root and refuses a layout
outside it, a wrong refspec or a transport-helper URL, and raises instead of falling back once
installed; the bare check refuses a remote key, a hook, alternates and attributes; gitconfig is not
rewritten when unchanged; the mirror is made by git init --bare and fetched by refspec only, from the
pinned URL only, with fetch-time fsck refusing a corrupt object; the offer reads the mirror's
origin/main only (a local branch, a replace ref, a stale ledger and an older version are not offered);
the export is the commit's tree and is refused when it differs from its ledger; no git call names
another repository than the mirror; the manifest finds a changed byte, an extra file, a missing file
and a junction; the switch journals, reverts on failure and after a crash, completes a finished one,
and rolls back; deps copies an unchanged lock without pip and installs a changed one with hashes only;
requirements.lock holds every requirement with a hash; the private Python copy runs without site and
is unchanged after a run; acl.protect leaves only the owner, SYSTEM and Administrators."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import inspect
import json
import os
import shutil
import subprocess
import sys
import tempfile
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
from install import acl, deps, layout, manifest, mirror, pycopy, source, switch  # noqa: E402

GIT = shutil.which("git")
IDENTITY = ["-c", "user.name=Test Person", "-c", "user.email=test.person@example.com"]


def git(*args, cwd=None, check=True, input=None):
    done = subprocess.run([GIT, *IDENTITY, *args], cwd=cwd, capture_output=True, input=input)
    if check and done.returncode != 0:
        raise AssertionError(f"git {args} failed: {done.stderr.decode()}")
    return done.stdout.decode().strip()


def temporary(case, prefix):
    folder = Path(tempfile.mkdtemp(prefix=prefix))
    case.addCleanup(shutil.rmtree, folder, True)
    return folder


def git_env(folder: Path) -> dict:
    (folder / "gitconfig-global").write_text("", "utf-8")
    env = {"PATH": os.path.dirname(GIT), "HOME": str(folder), "GIT_CONFIG_NOSYSTEM": "1",
           "GIT_CONFIG_GLOBAL": str(folder / "gitconfig-global"), "GIT_TERMINAL_PROMPT": "0"}
    for name in ("SYSTEMROOT", "WINDIR", "TEMP", "TMP", "USERPROFILE"):
        if os.environ.get(name):
            env[name] = os.environ[name]
    return env


class Interface(unittest.TestCase):
    def test_signatures_match_the_published_interface(self):
        modules = {"acl": acl, "deps": deps, "layout": layout, "manifest": manifest, "mirror": mirror,
                   "pycopy": pycopy, "source": source, "switch": switch, "admin_page.gitconfig": gitconfig}
        for name, published in install.INTERFACE.items():
            module, _, function = name.rpartition(".")
            if module in ("start", "first"):
                continue  # packet 4B
            signature = inspect.signature(getattr(modules[module], function))
            positional = [p for p in signature.parameters.values() if p.kind != p.KEYWORD_ONLY]
            text = "(" + ", ".join(p.name if p.default is p.empty else f"{p.name}={p.default!r}"
                                   for p in positional) + ")"
            self.assertEqual(text, published, name)
            for p in signature.parameters.values():
                if p.kind == p.KEYWORD_ONLY:
                    self.assertIsNot(p.default, p.empty, f"{name}: an added keyword needs a default")
        self.assertEqual(set(install.INTERFACE), set(install.RETURNS))


class Layout(unittest.TestCase):
    def setUp(self):
        self.root = temporary(self, "install-layout-") / "vault"
        self.root.mkdir()

    def test_root_from_the_profile_only(self):
        key = "USERPROFILE" if os.name == "nt" else "HOME"
        self.assertEqual(layout.root({key: str(self.root)}), self.root / ".portable-ai-brain" / "vault")
        with self.assertRaises(layout.LayoutError):
            layout.root({})
        with self.assertRaises(layout.LayoutError):
            layout.root({key: "relative"})

    def test_not_installed_then_installed_without_layout_raises(self):
        with self.assertRaises(layout.NotInstalled):
            layout.paths(self.root)
        (self.root / layout.CURRENT).write_text("{}", "utf-8")
        with self.assertRaises(layout.LayoutError) as caught:
            layout.paths(self.root)
        self.assertNotIsInstance(caught.exception, layout.NotInstalled)

    def test_written_layout_reads_back(self):
        layout.write(self.root, "https://github.com/example/brain.git")
        paths = layout.paths(self.root)
        self.assertEqual(paths.origin_url, "https://github.com/example/brain.git")
        self.assertEqual(paths.refspec, "+refs/heads/*:refs/remotes/origin/*")
        self.assertEqual(paths.mirror, self.root / "mirror" / "brain.git")
        self.assertEqual(paths.team_clone, self.root / "clones" / "brain-team-secrets")
        self.assertEqual(paths.vault_file("credentials.vault"), self.root / "data" / "credentials.vault")

    def test_refusals(self):
        for url in ("ext::sh -c evil", "-uevil", "http://example.com/x.git", "", "C:/dev/brain"):
            with self.assertRaises(layout.LayoutError, msg=url):
                layout.write(self.root, url)
        with self.assertRaises(layout.LayoutError):
            layout.write(self.root, "https://example.com/x.git", team_clone=self.root.parent / "elsewhere")
        file = layout.write(self.root, "https://example.com/x.git")
        data = json.loads(file.read_text("utf-8"))
        file.write_text(json.dumps({**data, "refspec": "+refs/*:refs/*"}), "utf-8")
        with self.assertRaises(layout.LayoutError):
            layout.paths(self.root)
        file.write_text(json.dumps({**data, "relay_clone": str(self.root.parent)}), "utf-8")
        with self.assertRaises(layout.LayoutError):
            layout.paths(self.root)


@unittest.skipUnless(GIT, "git is not installed")
class BareCheck(unittest.TestCase):
    def setUp(self):
        self.folder = temporary(self, "install-bare-")
        self.env = git_env(self.folder)
        self.root = self.folder / "root"
        self.mirror = mirror.create(self.root, self.env)

    def check(self):
        gitconfig.check_clone(self.mirror, GIT, self.env, bare=True)

    def test_made_by_init_bare_passes(self):
        self.check()
        self.assertEqual(git("--git-dir", str(self.mirror), "config", "--get", "core.bare"), "true")
        self.assertFalse((self.mirror / "hooks").exists())

    def test_refusals_name_the_cause(self):
        cases = [
            (lambda: git("--git-dir", str(self.mirror), "config", "remote.origin.url", "https://x/y.git"),
             "remote.origin.url"),
            (lambda: git("--git-dir", str(self.mirror), "config", "core.fsmonitor", "evil"), "core.fsmonitor"),
            (lambda: git("--git-dir", str(self.mirror), "config", "include.path", "x"), "include.path"),
            (lambda: git("--git-dir", str(self.mirror), "config", "core.bare", "false"), "core.bare"),
            (lambda: (self.mirror / "hooks").mkdir() or (self.mirror / "hooks" / "post-checkout").write_text("x"),
             "hook"),
            (lambda: (self.mirror / "objects" / "info").mkdir(exist_ok=True)
             or (self.mirror / "objects" / "info" / "alternates").write_text("C:/dev/brain/.git/objects"),
             "alternates"),
            (lambda: (self.mirror / "info").mkdir(exist_ok=True)
             or (self.mirror / "info" / "attributes").write_text("* filter=x"), "attributes"),
        ]
        for plant, word in cases:
            with self.subTest(word):
                shutil.rmtree(self.root)
                self.mirror = mirror.create(self.root, self.env)
                plant()
                with self.assertRaises(gitconfig.Refused) as caught:
                    self.check()
                self.assertIn(word, str(caught.exception))

    def test_a_non_bare_clone_is_still_checked_as_before(self):
        clone = self.folder / "clone"
        git("init", "--quiet", str(clone))
        gitconfig.check_clone(clone, GIT, self.env)
        with self.assertRaises(gitconfig.Refused):
            gitconfig.check_clone(clone, GIT, self.env, bare=True)


@unittest.skipUnless(GIT, "git is not installed")
class GitconfigReplace(unittest.TestCase):
    def test_unchanged_is_not_rewritten_and_a_change_is_replaced(self):
        folder = temporary(self, "install-gitconfig-")
        runtime = folder / "runtime"
        runtime.mkdir()
        tools = {"git": os.path.abspath(GIT), "gh": str(folder / "gh.exe"), "ssh": str(folder / "ssh.exe")}
        source_env = {"HOME": str(folder), "USERPROFILE": str(folder), "SYSTEMROOT": os.environ.get("SYSTEMROOT", "")}
        gitconfig.write(runtime, tools, ("Test Person", "test.person@example.com"), source_env)
        before = {name: os.stat(runtime / name).st_mtime_ns for name in ("gitconfig", "ssh_config")}
        with mock.patch.object(gitconfig.Path, "write_text", side_effect=AssertionError("written")), \
                mock.patch.object(gitconfig.os, "replace", side_effect=AssertionError("replaced")):
            gitconfig.write(runtime, tools, ("Test Person", "test.person@example.com"), source_env)
        self.assertEqual(before, {name: os.stat(runtime / name).st_mtime_ns for name in ("gitconfig", "ssh_config")})
        with mock.patch.object(gitconfig.os, "replace", wraps=os.replace) as replaced:
            gitconfig.write(runtime, tools, ("Other Person", "other.person@example.com"), source_env)
        self.assertEqual(replaced.call_count, 1)
        self.assertIn("Other Person", (runtime / "gitconfig").read_text("utf-8"))
        self.assertEqual(sorted(p.name for p in runtime.iterdir()), ["gitconfig", "hooks", "ssh_config"])


SKILL_MD = "---\nname: manage-credentials\nmetadata:\n  version: {version}\n---\n# Skill\n"


@unittest.skipUnless(GIT, "git is not installed")
class MirrorAndOffer(unittest.TestCase):
    """An origin (bare) fed from a work tree; the mirror fetched from it by file URL."""

    def setUp(self):
        self.folder = temporary(self, "install-mirror-")
        self.env = git_env(self.folder)
        self.origin = self.folder / "origin.git"
        git("init", "--bare", "--quiet", "-b", "main", str(self.origin))
        self.work = self.folder / "work"
        git("init", "--quiet", "-b", "main", str(self.work))
        git("-C", str(self.work), "remote", "add", "origin", str(self.origin))
        self.url = self.origin.as_uri()
        self.root = self.folder / "root"
        layout.write(self.root, self.url)
        mirror.create(self.root, self.env)

    def commit_version(self, version, *, extra="", stale_ledger=False, branch="main"):
        skill = self.work / "shared" / "skills" / "manage-credentials"
        (skill / "scripts").mkdir(parents=True, exist_ok=True)
        (skill / "SKILL.md").write_text(SKILL_MD.format(version=version), "utf-8")
        (skill / "scripts" / "code.py").write_text(f"VERSION = {version!r}\n{extra}", "utf-8")
        ledger = {"version": version, "fingerprint": source.fingerprint(skill)}
        if stale_ledger:
            (skill / "scripts" / "code.py").write_text("changed after recording\n", "utf-8")
        (skill / "VERSION-LEDGER.json").write_text(json.dumps(ledger), "utf-8")
        git("-C", str(self.work), "checkout", "--quiet", "-B", branch)
        git("-C", str(self.work), "add", "-A")
        git("-C", str(self.work), "commit", "--quiet", "-m", f"version {version}")
        git("-C", str(self.work), "push", "--quiet", "--force", "origin", f"{branch}:{branch}")
        return git("-C", str(self.work), "rev-parse", "HEAD")

    def fetch(self):
        return mirror.fetch(self.root, self.url, layout.REFSPEC, self.env)

    def test_fetch_offer_and_export(self):
        commit = self.commit_version("1.1.0")
        calls = []
        real = child_process.run

        def spy(argv, **options):
            calls.append((list(argv), options.get("cwd")))
            return real(argv, **options)
        with mock.patch.object(child_process, "run", side_effect=spy):
            self.assertEqual(self.fetch(), commit)
            offer = source.offer(self.root, self.env)
            self.assertIsNotNone(offer)
            self.assertEqual((offer.version, offer.commit, offer.author), ("1.1.0", commit, "Test Person"))
            self.assertIn("scripts/code.py", offer.changed_files)
            self.assertTrue(offer.date)
            dest = self.root / "versions" / f"{offer.name}.partial"
            skill = source.export(offer, dest, self.env)
        mirror_path = str(self.root / "mirror" / "brain.git")
        for argv, cwd in calls:
            self.assertTrue(os.path.isabs(argv[0]), argv)
            if argv[1:3] == ["config", "--file"]:  # the bare check reads the mirror's own config file
                self.assertEqual(argv[3], os.path.join(mirror_path, "config"))
                continue
            self.assertIn(f"--git-dir={mirror_path}", argv, argv)
            self.assertIn("--no-replace-objects", argv)
            self.assertEqual(cwd, mirror_path)
        fetch = next(argv for argv, _ in calls if "fetch" in argv)
        self.assertEqual(fetch[-2:], [self.url, layout.REFSPEC])
        for flag in ("--no-tags", "--prune", "fetch.fsckObjects=true", "transfer.fsckObjects=true"):
            self.assertIn(flag, fetch)
        self.assertEqual((skill / "scripts" / "code.py").read_text("utf-8"), "VERSION = '1.1.0'\n")
        self.assertFalse((skill / ".git").exists())

    def test_only_origin_main_of_the_mirror_is_offered(self):
        self.commit_version("1.1.0", branch="feature")
        self.fetch()
        self.assertIsNone(source.offer(self.root, self.env))  # not on main
        git("-C", str(self.work), "update-ref", "refs/remotes/origin/main", "HEAD")  # planted in the work tree
        self.assertIsNone(source.offer(self.root, self.env))
        feature = git("-C", str(self.work), "rev-parse", "HEAD")
        offer = source.offer(self.root, self.env, commit=feature)  # a development install names it
        self.assertEqual(offer.commit, feature)
        git("-C", str(self.work), "commit", "--quiet", "--allow-empty", "-m", "local only")
        with self.assertRaises(source.Refused):
            source.offer(self.root, self.env, commit=git("-C", str(self.work), "rev-parse", "HEAD"))

    def test_replace_refs_are_ignored(self):
        good = self.commit_version("1.1.0")
        other = self.commit_version("1.2.0", branch="other")
        self.fetch()
        mirror.run(self.root / "mirror" / "brain.git", ["update-ref", f"refs/replace/{good}", other], self.env)
        offer = source.offer(self.root, self.env)
        self.assertEqual((offer.version, offer.commit), ("1.1.0", good))

    def test_stale_ledger_and_older_version_are_not_offered(self):
        self.commit_version("1.1.0", stale_ledger=True)
        self.fetch()
        self.assertIsNone(source.offer(self.root, self.env))
        commit = self.commit_version("1.1.0", extra="# fixed\n")
        self.fetch()
        (self.root / "versions" / f"1.1.0-{commit[:12]}").mkdir(parents=True)
        (self.root / layout.CURRENT).write_text(json.dumps({"current": f"1.1.0-{commit[:12]}"}), "utf-8")
        self.assertIsNone(source.offer(self.root, self.env))  # not newer than the installed one
        self.commit_version("1.2.0")
        self.fetch()
        offer = source.offer(self.root, self.env)
        self.assertEqual(offer.version, "1.2.0")
        self.assertEqual(offer.changed_files, ("SKILL.md", "VERSION-LEDGER.json", "scripts/code.py"))

    def test_export_refuses_a_commit_whose_files_differ_from_its_ledger(self):
        commit = self.commit_version("1.1.0", stale_ledger=True)
        self.fetch()
        offer = source.Offer("1.1.0", commit, "x", "y", (), mirror=self.root / "mirror" / "brain.git")
        dest = self.root / "versions" / "partial"
        with self.assertRaises(source.ExportRefused):
            source.export(offer, dest, self.env)
        self.assertFalse((dest / "skill").exists())

    def test_fetch_from_another_url_or_refspec_refuses(self):
        self.commit_version("1.1.0")
        other = self.folder / "other.git"
        shutil.copytree(self.origin, other)
        with self.assertRaises(mirror.Refused):
            mirror.fetch(self.root, other.as_uri(), layout.REFSPEC, self.env)
        with self.assertRaises(mirror.Refused):
            mirror.fetch(self.root, self.url, "+refs/*:refs/*", self.env)
        git("--git-dir", str(self.root / "mirror" / "brain.git"), "config", "remote.origin.url", self.url)
        with self.assertRaises(mirror.Refused):
            self.fetch()  # the mirror's own config failed the bare check

    def test_fetch_time_fsck_refuses_a_corrupt_object(self):
        self.commit_version("1.1.0")
        tree = git("-C", str(self.work), "rev-parse", "HEAD^{tree}")
        bad = f"tree {tree}\nauthor Bad <bad> 0 +0000\n\nno committer line\n".encode()
        corrupt = git("--git-dir", str(self.origin), "hash-object", "-t", "commit", "-w", "--literally", "--stdin",
                      input=bad)
        git("--git-dir", str(self.origin), "update-ref", "refs/heads/corrupt", corrupt)
        with self.assertRaises(mirror.Refused) as caught:
            self.fetch()
        self.assertIn("committer", str(caught.exception).lower())


class Manifest(unittest.TestCase):
    def setUp(self):
        self.folder = temporary(self, "install-manifest-") / "version"
        (self.folder / "skill" / "scripts").mkdir(parents=True)
        (self.folder / "skill" / "scripts" / "a.py").write_bytes(b"A = 1\n")
        (self.folder / "site-packages").mkdir()
        (self.folder / "site-packages" / "b.py").write_bytes(b"B = 2\n")
        manifest.write(self.folder, version="1.1.0", commit="0" * 40)

    def test_clean_then_each_difference(self):
        self.assertEqual(manifest.verify(self.folder), [])
        self.assertEqual(manifest.read(self.folder)["version"], "1.1.0")
        (self.folder / "site-packages" / "b.py").write_bytes(b"B = 3\n")
        (self.folder / "skill" / "extra.pth").write_bytes(b"import evil\n")
        (self.folder / "skill" / "scripts" / "a.py").unlink()
        problems = "\n".join(manifest.verify(self.folder))
        self.assertIn("b.py: it has changed", problems)
        self.assertIn("extra.pth: it is not in the manifest", problems)
        self.assertIn("a.py: it is missing", problems)

    @unittest.skipUnless(os.name == "nt", "a junction is a Windows link")
    def test_a_junction_is_refused(self):
        import _winapi
        target = self.folder.parent / "elsewhere"
        target.mkdir()
        _winapi.CreateJunction(str(target), str(self.folder / "skill" / "linked"))
        self.assertTrue(any("link or junction" in line for line in manifest.verify(self.folder)))
        with self.assertRaises(manifest.ManifestError):
            manifest.write(self.folder)

    def test_compile_writes_bytecode_before_the_manifest(self):
        manifest.compile(self.folder)
        manifest.write(self.folder)
        self.assertTrue(list(self.folder.rglob("*.pyc")))
        self.assertEqual(manifest.verify(self.folder), [])


class Switch(unittest.TestCase):
    def setUp(self):
        self.root = temporary(self, "install-switch-") / "vault"
        (self.root / "config").mkdir(parents=True)
        (self.root / "config" / "layout.json").write_text("{}", "utf-8")
        # recover proves the root; only what lies inside the test root counts, the folders above it
        # (the user's temporary folder) are this computer's.
        real, inside = proof.prove, os.path.normcase(str(self.root))
        patcher = mock.patch.object(proof, "prove", side_effect=lambda paths: [
            line for line in real(paths) if os.path.normcase(line).startswith(inside)])
        patcher.start()
        self.addCleanup(patcher.stop)
        self.autostart = []
        patcher = mock.patch.object(switch, "AUTOSTART", side_effect=lambda root, name: self.autostart.append(name))
        patcher.start()
        self.addCleanup(patcher.stop)

    def partial(self, name, text):
        folder = self.root / "versions" / f"{name}.partial"
        (folder / "skill" / "scripts" / "install").mkdir(parents=True)
        (folder / "skill" / "scripts" / "install" / "start.py").write_text(text, "utf-8")
        (self.root / "python" / "3.13.7").mkdir(parents=True, exist_ok=True)
        (self.root / "python" / "3.13.7" / "MANIFEST.json").write_text("{}", "utf-8")
        (folder / "skill" / "scripts" / "install_vault_agent_login.ps1").write_text("param($PythonExe, $Root)\n", "utf-8")
        manifest.write(folder, python=self.root / "python" / "3.13.7")
        return folder

    def state(self):
        names = ("current.json", "start.py", "start.previous.py", "ROOT-MANIFEST.json")
        files = {name: (self.root / name).read_text("utf-8") for name in names if (self.root / name).exists()}
        return files, sorted(p.name for p in (self.root / "versions").iterdir())

    def test_first_and_second_install_then_rollback(self):
        self.partial("1.0.0-aaaaaaaaaaaa", "# start 1.0.0\n")
        switch.apply(self.root, "1.0.0-aaaaaaaaaaaa")
        self.assertEqual(self.autostart, [])  # nothing was current: first.py rewrites the autostart
        self.assertEqual(json.loads((self.root / "current.json").read_text()),
                         {"current": "1.0.0-aaaaaaaaaaaa", "previous": None})
        self.assertEqual(switch.verify_root(self.root), [])
        self.partial("1.1.0-bbbbbbbbbbbb", "# start 1.1.0\n")
        switch.apply(self.root, "1.1.0-bbbbbbbbbbbb")
        self.assertEqual(self.autostart, ["1.1.0-bbbbbbbbbbbb"])
        self.assertEqual((self.root / "start.py").read_text(), "# start 1.1.0\n")
        self.assertEqual((self.root / "start.previous.py").read_text(), "# start 1.0.0\n")
        self.assertFalse((self.root / "switch.json").exists())
        self.assertFalse((self.root / "switch-backup").exists())
        self.assertEqual(switch.rollback(self.root), "1.0.0-aaaaaaaaaaaa")
        self.assertEqual(self.autostart[-1], "1.0.0-aaaaaaaaaaaa")
        self.assertEqual(json.loads((self.root / "current.json").read_text()),
                         {"current": "1.0.0-aaaaaaaaaaaa", "previous": "1.1.0-bbbbbbbbbbbb"})
        self.assertEqual((self.root / "start.py").read_text(), "# start 1.0.0\n")
        self.assertEqual(switch.verify_root(self.root), [])
        (self.root / "start.py").write_text("# changed\n")
        self.assertTrue(switch.verify_root(self.root))

    def test_a_failure_reverts_every_step(self):
        self.partial("1.0.0-aaaaaaaaaaaa", "# start 1.0.0\n")
        switch.apply(self.root, "1.0.0-aaaaaaaaaaaa")
        before = self.state()
        self.partial("1.1.0-bbbbbbbbbbbb", "# start 1.1.0\n")
        with_partial = self.state()

        def fail(root, name):
            self.autostart.append(name)
            if name == "1.1.0-bbbbbbbbbbbb":
                raise OSError("shortcut locked")
        with mock.patch.object(switch, "AUTOSTART", side_effect=fail):
            with self.assertRaises(switch.SwitchError):
                switch.apply(self.root, "1.1.0-bbbbbbbbbbbb")
        self.assertEqual(self.state(), with_partial)
        self.assertEqual(self.autostart[-1], "1.0.0-aaaaaaaaaaaa")  # the old autostart restored
        self.assertNotEqual(before, with_partial)
        self.assertFalse((self.root / "switch.json").exists())

    def test_a_crash_at_each_step_is_reverted_by_recover(self):
        self.partial("1.0.0-aaaaaaaaaaaa", "# start 1.0.0\n")
        switch.apply(self.root, "1.0.0-aaaaaaaaaaaa")
        self.partial("1.1.0-bbbbbbbbbbbb", "# start 1.1.0\n")
        before = self.state()
        real_record, real_write = switch._record, switch._write_json
        for step in ("renamed", "start", "autostart", "root-manifest", "current"):
            with self.subTest(step):
                def crash_after(root, journal, name, step=step):
                    if journal["steps"] and journal["steps"][-1] == step:
                        raise KeyboardInterrupt  # the process ends before the next step
                    real_record(root, journal, name)

                def crash_writing_current(path, data):
                    if path.name == "current.json":
                        path.write_text('{"current": "half', "utf-8")  # a torn write
                        raise KeyboardInterrupt
                    real_write(path, data)
                crash = (mock.patch.object(switch, "_write_json", side_effect=crash_writing_current)
                         if step == "current" else mock.patch.object(switch, "_record", side_effect=crash_after))
                with crash, mock.patch.object(switch, "_revert"):  # a crash undoes nothing
                    with self.assertRaises(BaseException):
                        switch.apply(self.root, "1.1.0-bbbbbbbbbbbb")
                self.assertTrue((self.root / "switch.json").exists())
                with self.assertRaises(switch.SwitchError):
                    switch.apply(self.root, "1.1.0-bbbbbbbbbbbb")  # refused until recovered
                self.assertEqual(switch.recover(self.root), "reverted")
                self.assertEqual(self.state(), before)
        self.assertIsNone(switch.recover(self.root))

    def test_a_finished_switch_left_with_its_journal_is_completed(self):
        self.partial("1.0.0-aaaaaaaaaaaa", "# start 1.0.0\n")
        with mock.patch.object(switch, "_finish"):
            switch.apply(self.root, "1.0.0-aaaaaaaaaaaa")
        self.assertTrue((self.root / "switch.json").exists())
        self.assertEqual(switch.recover(self.root), "completed")
        self.assertEqual(switch.current_name(self.root), "1.0.0-aaaaaaaaaaaa")
        self.assertFalse((self.root / "switch-backup").exists())

    def test_rollback_without_previous_refuses(self):
        self.partial("1.0.0-aaaaaaaaaaaa", "# start 1.0.0\n")
        switch.apply(self.root, "1.0.0-aaaaaaaaaaaa")
        with self.assertRaises(switch.SwitchError):
            switch.rollback(self.root)


class Deps(unittest.TestCase):
    def setUp(self):
        self.folder = temporary(self, "install-deps-")
        self.lock = self.folder / "requirements.lock"
        self.lock.write_text("six==1.17.0 \\\n    --hash=sha256:" + "a" * 64 + "\n", "utf-8")

    def test_an_unchanged_lock_copies_without_pip(self):
        previous = self.folder / "old"
        (previous / "skill").mkdir(parents=True)
        shutil.copy(self.lock, previous / "skill" / "requirements.lock")
        (previous / "site-packages" / "six").mkdir(parents=True)
        (previous / "site-packages" / "six" / "__init__.py").write_text("", "utf-8")
        with mock.patch.object(deps, "_pip", side_effect=AssertionError("pip ran")):
            target = deps.install(self.lock, self.folder / "new", previous)
        self.assertTrue((target / "six" / "__init__.py").is_file())

    def test_a_changed_lock_installs_by_hash_with_the_bundled_wheel(self):
        previous = self.folder / "old"
        (previous / "skill").mkdir(parents=True)
        (previous / "skill" / "requirements.lock").write_text("other\n", "utf-8")
        (previous / "site-packages").mkdir()
        with mock.patch.object(deps.subprocess, "run",
                               return_value=subprocess.CompletedProcess([], 0, b"", b"")) as run, \
                mock.patch.object(deps, "pip_wheel", return_value=Path("C:/py/pip-25.2-py3-none-any.whl")):
            deps.install(self.lock, self.folder / "new", previous, python="C:/py/python.exe")
        argv = run.call_args.args[0]
        self.assertEqual(argv[:4], ["C:/py/python.exe", "-I", "-S", "-B"])
        self.assertTrue(argv[4].endswith("pip-25.2-py3-none-any.whl/pip"))
        for flag in ("--require-hashes", "--no-deps", "--only-binary=:all:", "--isolated", "--target"):
            self.assertIn(flag, argv)
        env = run.call_args.kwargs["env"]
        self.assertFalse([name for name in env if name.upper().startswith(("PIP_", "PYTHONPATH", "PYTHONHOME"))])

    def test_the_skill_lock_holds_every_requirement_with_a_hash(self):
        text = deps.LOCK.read_text("utf-8")
        names = deps.locked_names(deps.LOCK)
        for line in deps.REQUIREMENTS.read_text("utf-8").splitlines():
            name = line.split(";")[0].split(">")[0].split("<")[0].split("=")[0].strip().lower()
            if name:
                self.assertIn(name, names)
        blocks = [block for block in text.split("\n") if "==" in block]
        self.assertEqual(len(blocks), text.count("--hash=sha256:"))
        self.assertIn("cffi", names)  # a transitive package of cryptography


@unittest.skipUnless(os.name == "nt" and list(Path(sys.base_prefix).glob("python3*.dll")),
                     "the private copy is made from a Windows CPython installation")
class PythonCopy(unittest.TestCase):
    def test_copy_runs_without_site_and_stays_unchanged(self):
        dest = temporary(self, "install-pycopy-") / "python" / "3.13"
        pycopy.copy(sys.base_prefix, dest)
        stem = pycopy.dll_stem(sys.base_prefix)
        self.assertEqual((dest / f"{stem}._pth").read_text("ascii"), f"{stem}.zip\n.\nLib\nDLLs\n")
        for gone in (("Lib", "site-packages"), ("Lib", "test"), ("Scripts",), ("include",)):
            self.assertFalse(dest.joinpath(*gone).exists(), gone)
        self.assertTrue(list((dest / "Lib" / "ensurepip" / "_bundled").glob("pip-*.whl")))
        self.assertEqual(manifest.verify(dest), [])
        done = subprocess.run([str(dest / "python.exe"), "-I", "-B", "-c",
                               "import sys, json, email.mime.text; print('site' in sys.modules, sys.flags.isolated)"],
                              capture_output=True, text=True, env={"SYSTEMROOT": os.environ.get("SYSTEMROOT", "")})
        self.assertEqual(done.stdout.split(), ["False", "1"], done.stderr)
        self.assertEqual(manifest.verify(dest), [])


class Acl(unittest.TestCase):
    def test_protect_leaves_the_owner_system_and_administrators(self):
        folder = temporary(self, "install-acl-") / "vault"
        (folder / "sub").mkdir(parents=True)
        (folder / "sub" / "file.txt").write_text("x", "utf-8")
        acl.protect(folder)
        from admin_page import proof
        for path in (folder, folder / "sub", folder / "sub" / "file.txt"):
            self.assertEqual([line for line in proof.prove([path]) if line.startswith(str(path) + ":")], [])
        if os.name == "nt":
            self.assertEqual(acl.sddl("S-1-5-21-1"), "D:P(A;OICI;FA;;;S-1-5-21-1)(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)")
        with self.assertRaises(acl.AclError):
            acl.protect(folder / "missing")


if __name__ == "__main__":
    unittest.main()
