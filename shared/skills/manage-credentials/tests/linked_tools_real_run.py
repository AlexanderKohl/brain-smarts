"""Run for real (SMART-RULE-0022) of design credential-page-linked-tools.md: on POSIX (WSL or a Mac), with
throwaway folders under a temporary directory only, a fake bin holding a link to a fake Cellar/gh/1.0/bin/gh
(a small script that prints its own path), first on PATH. resolve_tools and proof.prove on the launcher's
tool paths pass and the resolved gh runs from its target; the link's folder made group-writable fails the
proof on that folder; a dangling link is refused. It touches no clone, key or store, and removes its folders.

  python3 linked_tools_real_run.py      exit 0 when all three hold, 1 otherwise"""
import os
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "scripts"))
from admin_page import gitconfig, launch, proof  # noqa: E402


def program(path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("#!/bin/sh\necho \"$0\"\n", encoding="utf-8")
    path.chmod(0o755)


def main() -> int:
    if os.name == "nt":
        print("run this on POSIX (WSL or a Mac): links are the point")
        return 1
    root = Path(os.path.realpath(tempfile.mkdtemp(prefix="linked-tools-real-")))
    results = []
    try:
        root.chmod(0o700)
        bin_folder, target = root / "bin", root / "Cellar" / "gh" / "1.0" / "bin" / "gh"
        program(target), program(bin_folder / "git"), program(bin_folder / "ssh")
        (bin_folder / "gh").symlink_to(Path("..") / "Cellar" / "gh" / "1.0" / "bin" / "gh")
        for folder in [bin_folder, *list(target.parents)[:4]]:
            folder.chmod(0o755)
        os.environ["PATH"] = os.pathsep.join([str(bin_folder), os.environ.get("PATH", "")])
        print(f"python {sys.version.split()[0]} on {sys.platform}; throwaway folder {root}")
        print(f"link: {bin_folder / 'gh'} -> {os.readlink(bin_folder / 'gh')}")

        tools, holders = gitconfig.resolve()
        paths = launch.tool_paths(tools, None, holders)
        problems = proof.prove(paths)
        ran = subprocess.run([tools["gh"]], capture_output=True, text=True, check=True).stdout.strip()
        print(f"1. resolved gh: {tools['gh']}")
        print(f"   link folders: {gitconfig.link_folders(tools)}")
        print(f"   proved: {[str(path) for path in paths]}")
        print(f"   proof lines: {problems}")
        print(f"   the resolved gh ran and printed: {ran}")
        results.append(tools["gh"] == str(target) and str(bin_folder) in map(str, paths)
                       and str(bin_folder / "gh") not in map(str, paths) and problems == [] and ran == str(target))
        print(f"   {'PASS' if results[-1] else 'FAIL'}: linked gh accepted, runs from its target")

        bin_folder.chmod(0o775)
        problems = proof.prove(launch.tool_paths(gitconfig.resolve()[0], None, gitconfig.link_folders()))
        bin_folder.chmod(0o755)
        print(f"2. link folder group-writable, proof lines: {list(problems)}")
        results.append(len(problems) == 1 and problems[0].path == bin_folder)
        print(f"   {'PASS' if results[-1] else 'FAIL'}: refused on the link's folder")

        target.unlink()
        try:
            gitconfig.resolve_tools()
            refusal = None
        except gitconfig.Refused as exc:
            refusal = str(exc)
        print(f"3. dangling link: {refusal}")
        results.append(bool(refusal) and refusal.startswith("gh: ") and "reinstall it" in refusal)
        print(f"   {'PASS' if results[-1] else 'FAIL'}: dangling link refused, naming gh")
    finally:
        shutil.rmtree(root, ignore_errors=True)
        print(f"removed {root}: {not root.exists()}")
    print("ALL PASS" if all(results) and len(results) == 3 else "FAILED")
    return 0 if all(results) and len(results) == 3 else 1


if __name__ == "__main__":
    sys.exit(main())
