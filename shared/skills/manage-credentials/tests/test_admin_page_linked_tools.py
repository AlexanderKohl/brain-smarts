"""Git, gh and ssh found through a link (design credential-page-linked-tools.md, amended by its paper check,
findings 4 and 5): on POSIX a tool found through a link is its resolved real file; the file, its folder and
the real folder holding each link met (the tool's own link, or a folder on PATH that is a link) are proved,
and a link itself is never a required path; a dangling link or a loop is refused naming the tool; a link
folder or a target writable by others fails the proof; with no link nothing changes; on Windows the found
path is kept. The POSIX cases need real links and are skipped on Windows, where links need rights."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import os
import shutil
import sys
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))

import child_process  # noqa: E402
from admin_page import gitconfig, launch, proof  # noqa: E402

GIT = shutil.which("git")
IDENTITY = ("Test Person", "test.person@example.com")
POSIX_ONLY = unittest.skipIf(os.name == "nt", "links need rights on Windows; the POSIX change is tested on POSIX")


def program(path: Path) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\necho \"$0\"\n", encoding="utf-8")
    path.chmod(0o755)
    return path


class Folder(unittest.TestCase):
    def setUp(self):
        self.root = Path(os.path.realpath(tempfile.mkdtemp(prefix="linked-tools-")))
        self.addCleanup(shutil.rmtree, self.root, True)
        self.root.chmod(0o700)

    def homebrew(self):
        """bin/gh is a link to Cellar/gh/1.0/bin/gh; git and ssh are real files in bin."""
        bin_folder = self.root / "bin"
        target = program(self.root / "Cellar" / "gh" / "1.0" / "bin" / "gh")
        program(bin_folder / "git"), program(bin_folder / "ssh")
        (bin_folder / "gh").symlink_to(Path("..") / "Cellar" / "gh" / "1.0" / "bin" / "gh")
        for folder in (bin_folder, target.parent, target.parent.parent, target.parent.parent.parent,
                       target.parent.parent.parent.parent):
            folder.chmod(0o755)
        return bin_folder, target


@POSIX_ONLY
class Linked(Folder):
    def test_a_linked_tool_runs_from_its_target_and_the_links_folder_is_proved(self):
        bin_folder, target = self.homebrew()
        tools = gitconfig.resolve_tools(str(bin_folder))
        self.assertEqual(set(tools), {"git", "gh", "ssh"})
        self.assertEqual(tools["gh"], str(target))
        self.assertEqual(tools["git"], str(bin_folder / "git"))
        self.assertEqual(gitconfig.link_folders(tools, str(bin_folder)), [str(bin_folder)])
        paths = [str(path) for path in launch.tool_paths(tools, None, gitconfig.link_folders(tools, str(bin_folder)))]
        for required in (str(target), str(target.parent), str(bin_folder)):
            self.assertIn(required, paths)
        self.assertNotIn(str(bin_folder / "gh"), paths)
        self.assertEqual(proof.prove(paths), [])
        self.assertEqual(gitconfig.base_environment(tools, {"HOME": str(self.root)})["PATH"].split(os.pathsep),
                         [str(bin_folder), str(target.parent)])

    def test_the_admitted_tool_is_the_target(self):
        bin_folder, target = self.homebrew()
        tools = gitconfig.resolve_tools(str(bin_folder))
        before = child_process.admitted()
        self.addCleanup(lambda: (child_process._admitted.clear(), child_process._admitted.update(before)))
        child_process.admit(tools, {"git": {}, "gh": {}, "ssh": {}})
        self.assertEqual(child_process.admitted()["gh"], str(target))

    @unittest.skipUnless(GIT, "git is not installed")
    def test_the_written_credential_helper_names_the_target(self):
        bin_folder, target = self.homebrew()
        tools = {**gitconfig.resolve_tools(str(bin_folder)), "git": os.path.realpath(GIT)}
        runtime = self.root / "runtime"
        runtime.mkdir()
        env = gitconfig.write(runtime, tools, IDENTITY, {"HOME": str(self.root)})
        values = dict(gitconfig._entries(tools["git"], runtime / "gitconfig", env))
        self.assertIn(str(target), values["credential.helper"])
        self.assertNotIn(str(bin_folder / "gh"), values["credential.helper"])

    def test_a_folder_on_path_that_is_a_link_is_resolved_and_its_real_holder_proved(self):
        real = self.root / "real" / "bin"
        for name in gitconfig.TOOLS:
            program(real / name)
        real.chmod(0o755), real.parent.chmod(0o755)
        links = self.root / "links"
        links.mkdir(mode=0o755)
        (links / "bin").symlink_to(real)
        tools = gitconfig.resolve_tools(str(links / "bin"))
        self.assertEqual(tools, {name: str(real / name) for name in gitconfig.TOOLS})
        self.assertEqual(gitconfig.link_folders(tools, str(links / "bin")), [str(links)])
        paths = [str(path) for path in launch.tool_paths(tools, None, gitconfig.link_folders(tools, str(links / "bin")))]
        self.assertIn(str(links), paths)
        self.assertNotIn(str(links / "bin"), paths)
        self.assertEqual(proof.prove(paths), [])

    def test_a_dangling_link_and_a_loop_are_refused_naming_the_tool(self):
        bin_folder, target = self.homebrew()
        target.unlink()
        with self.assertRaises(gitconfig.Refused) as caught:
            gitconfig.resolve_tools(str(bin_folder))
        self.assertIn("gh:", str(caught.exception))
        self.assertIn("reinstall it, or put a real file first on PATH", str(caught.exception))
        (bin_folder / "gh").unlink()
        (bin_folder / "gh").symlink_to(bin_folder / "gh-loop")
        (bin_folder / "gh-loop").symlink_to(bin_folder / "gh")
        with self.assertRaises(gitconfig.Refused) as caught:
            gitconfig.resolve_tools(str(bin_folder))
        self.assertIn("gh:", str(caught.exception))

    def test_a_link_folder_writable_by_the_group_fails_the_proof_on_that_folder(self):
        bin_folder, _ = self.homebrew()
        tools = gitconfig.resolve_tools(str(bin_folder))
        bin_folder.chmod(0o775)
        problems = proof.prove(launch.tool_paths(tools, None, gitconfig.link_folders(tools, str(bin_folder))))
        self.assertEqual([line.path for line in problems], [bin_folder])
        self.assertEqual(problems[0].kind, proof.LIST)

    def test_a_target_writable_by_others_fails_the_proof_on_the_target(self):
        bin_folder, target = self.homebrew()
        target.chmod(0o757)
        tools = gitconfig.resolve_tools(str(bin_folder))
        problems = proof.prove(launch.tool_paths(tools, None, gitconfig.link_folders(tools, str(bin_folder))))
        self.assertEqual([line.path for line in problems], [target])

    def test_with_no_link_the_tools_are_as_before(self):
        bin_folder = self.root / "bin"
        for name in gitconfig.TOOLS:
            program(bin_folder / name)
        tools = gitconfig.resolve_tools(str(bin_folder))
        self.assertEqual(tools, {name: str(bin_folder / name) for name in gitconfig.TOOLS})
        self.assertEqual(gitconfig.link_folders(tools, str(bin_folder)), [])
        self.assertEqual(launch.tool_paths(tools, None),
                         [path for name in gitconfig.TOOLS for path in (bin_folder / name, bin_folder)])

    def test_a_tool_given_that_is_not_the_resolution_is_refused_naming_it(self):
        # Before (review round 1, finding 1): such a tool was skipped and its link folders were never proved.
        bin_folder, _ = self.homebrew()
        given = {**gitconfig.resolve_tools(str(bin_folder)), "gh": str(self.root / "elsewhere" / "gh")}
        with self.assertRaises(gitconfig.Refused) as caught:
            gitconfig.link_folders(given, str(bin_folder))
        self.assertTrue(str(caught.exception).startswith("gh: "))

    def test_on_windows_the_found_path_is_kept(self):
        bin_folder, _ = self.homebrew()
        with mock.patch.object(gitconfig.os, "name", "nt"):
            self.assertEqual(gitconfig._follow("gh", str(bin_folder / "gh")), (str(bin_folder / "gh"), []))


@POSIX_ONLY
class Prepare(Folder):
    """prepare() itself (review round 1: finding 1 and git's exec path), with the code proof, the store
    places, the written configuration and the admission stubbed; PATH is the throwaway bin."""

    def prepare(self, exec_path):
        proved = []
        with mock.patch.object(launch, "interpreter_paths", return_value=[]), \
                mock.patch.object(launch, "skill_paths", return_value=[]), \
                mock.patch.object(launch, "_layout", return_value=None), \
                mock.patch.object(launch, "store_places", return_value=([], self.root / "no-checkpoint")), \
                mock.patch.object(launch.proof, "prove", side_effect=lambda paths: proved.extend(map(str, paths)) or []), \
                mock.patch.object(launch, "_exec_path", return_value=str(exec_path)), \
                mock.patch.object(launch.gitconfig, "write", side_effect=lambda *a, **k: {}), \
                mock.patch.dict(sys.modules, {"child_process": SimpleNamespace(admit=lambda *a: None)}):
            launched = launch.prepare(brain_root=self.root, runtime=self.root / "runtime")
        return launched, proved

    def test_one_resolution_gives_the_tools_and_the_links_folder(self):
        # Before: a second walk of PATH failed silently and the link's folder went unproved.
        bin_folder, target = self.homebrew()
        real, calls = launch.gitconfig._resolved, []

        def once(search_path):
            calls.append(search_path)
            if len(calls) > 1:
                raise launch.gitconfig.Refused("gh: changed between two walks of PATH")
            return real(search_path)
        exec_folder = self.root / "exec"
        exec_folder.mkdir()
        with mock.patch.dict(os.environ, {"PATH": str(bin_folder)}), \
                mock.patch.object(launch.gitconfig, "_resolved", side_effect=once):
            launched, proved = self.prepare(exec_folder)
        self.assertEqual(len(calls), 1)
        self.assertIn(str(bin_folder), proved)
        self.assertIn(str(bin_folder), map(str, launched.proved))
        self.assertEqual(launched.tools["gh"], str(target))

    def test_a_failed_resolution_refuses_the_launch_naming_the_tool(self):
        with mock.patch.object(launch.gitconfig, "_resolved",
                               side_effect=launch.gitconfig.Refused("gh: a link that cannot be followed")):
            with self.assertRaises(launch.LaunchRefused) as caught:
                self.prepare(self.root)
        self.assertIn("gh: a link that cannot be followed", str(caught.exception))

    def test_an_exec_path_through_a_link_runs_from_its_target_and_its_links_folder_is_proved(self):
        # Before: the exec path was proved as given, a link on the way, so a Homebrew git could not start.
        bin_folder, _ = self.homebrew()
        core = self.root / "Cellar" / "git" / "2.0" / "libexec" / "git-core"
        core.mkdir(parents=True)
        opt = self.root / "opt"
        opt.mkdir()
        (opt / "git").symlink_to(Path("..") / "Cellar" / "git" / "2.0")
        for folder in (core, core.parent, core.parent.parent, core.parent.parent.parent, opt):
            folder.chmod(0o755)
        through = opt / "git" / "libexec" / "git-core"
        with mock.patch.dict(os.environ, {"PATH": str(bin_folder)}):
            launched, proved = self.prepare(through)
        self.assertIn(str(core), proved)
        self.assertIn(str(opt), proved)
        self.assertNotIn(str(through), proved)
        self.assertEqual(launched.git_environment["GIT_EXEC_PATH"], str(core))
        self.assertEqual(proof.prove([core, opt]), [])
        self.assertNotEqual(proof.prove([through]), [])


class Unchanged(Folder):
    def test_resolve_tools_keeps_the_found_path_without_a_link(self):
        bin_folder = self.root / "bin"
        suffix = ".exe" if os.name == "nt" else ""
        for name in gitconfig.TOOLS:
            program(bin_folder / (name + suffix))
        tools = gitconfig.resolve_tools(str(bin_folder))
        self.assertEqual({name: os.path.normcase(path) for name, path in tools.items()},
                         {name: os.path.normcase(str(bin_folder / (name + suffix))) for name in gitconfig.TOOLS})
        self.assertEqual(gitconfig.link_folders(tools, str(bin_folder)), [])


if __name__ == "__main__":
    unittest.main()
