"""The launcher of the credential admin page (design credential-admin-page.md 1.5 and 1.7, packet 1E).

main(argv) proves, before any other module of the skill is imported and before any key is loaded:
the interpreter and its folder, every sys.path root, the skill folder and its ancestors up to the brain
root, the scripts folder and every folder and file under it, each file's own access list included (a file
keeps its own list on Windows, so a folder's proof does not cover the modules imported from it; the
brain root holds no module the page imports), secret-store.json and OWNER.md (which place the clones), the
runtime and checkpoint folders, each clone, its .git and .git/config, and git, gh and ssh with their
folders and Git's own exec path (proof.prove: a required path strictly, every folder above it for the
rights that replace it, no link anywhere). Then it writes the admitted Git and SSH configuration
(gitconfig.write), checks every clone's .git/config against the allowlist (gitconfig.check_clone) and
admits the proved tools to child_process, the one resolver every git and gh child goes through. Any
failure prints each problem with its repair and returns 2 before the page starts; only then is the
server imported and run.

The server is admin_page.server (packet 1D), called as server.main(argv, launched) with the Launched
record below; main(argv, serve=...) takes another callable (tests). The admin_page package must import
nothing from the skill on import, since this module is reached through it.
"""
from __future__ import annotations

import json
import os
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable

try:
    from . import gitconfig, proof
except ImportError:  # run as a file: python launch.py
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import gitconfig  # type: ignore[no-redef]
    import proof  # type: ignore[no-redef]

ADMIN_PAGE = Path(__file__).resolve().parent
SCRIPTS = ADMIN_PAGE.parent
SKILL = SCRIPTS.parent
CONFIG_RELATIVE = Path("memory") / "skills" / "manage-credentials" / "config" / "secret-store.json"
OWNER_RELATIVE = Path("memory") / "OWNER.md"
REFUSED = 2


@dataclass
class Launched:
    """What the launcher proved and wrote, for the server."""
    brain_root: Path
    runtime: Path
    tools: dict[str, str]
    git_environment: dict[str, str]
    clones: list[Path] = field(default_factory=list)
    proved: list[Path] = field(default_factory=list)


class LaunchRefused(Exception):
    def __init__(self, problems: Iterable[str]) -> None:
        self.problems = list(problems)
        super().__init__("\n".join(self.problems))


def find_brain_root(start: Path = SKILL) -> Path | None:
    for candidate in [start, *start.parents]:
        if (candidate / "CONTRACT.md").is_file():
            return candidate
    return None


def runtime_folder(environ: dict[str, str] | None = None) -> Path:
    """The page's own runtime folder, beside the Vault Agent's (vault_agent_runtime.runtime_base)."""
    environ = os.environ if environ is None else environ
    if os.name == "nt":
        return Path(environ.get("USERPROFILE") or Path.home()) / ".portable-ai-brain" / "admin-page"
    if sys.platform == "darwin" and not environ.get("XDG_RUNTIME_DIR"):
        return Path.home() / ".cache" / "PortableAIBrain" / "admin-page"
    return Path(environ.get("XDG_RUNTIME_DIR") or (Path.home() / ".cache")) / "PortableAIBrain" / "admin-page"


def store_places(brain_root: Path) -> tuple[list[Path], Path]:
    """The two clones and the checkpoint folder, read as store_ops.load_config reads them, without
    importing it: the configuration file's keys, else the defaults beside the project repositories."""
    data: dict[str, Any] = {}
    config = brain_root / CONFIG_RELATIVE
    if config.is_file():
        try:
            data = json.loads(config.read_text("utf-8"))
        except (OSError, ValueError):
            raise LaunchRefused([f"{config}: it cannot be read as JSON. Repair: correct the file"]) from None
        if not isinstance(data, dict):
            raise LaunchRefused([f"{config}: it is not a JSON object. Repair: correct the file"])
    try:
        owner = (brain_root / OWNER_RELATIVE).read_text("utf-8")
    except OSError:
        owner = ""
    match = re.search(r"^project_repos_root:\s*(\S.*?)\s*$", owner, re.M)
    repos = Path(match.group(1)) if match else brain_root.parent
    clones = [Path(data.get("personal_clone") or repos / "brain-secrets"),
              Path(data.get("team_clone") or repos / "brain-team-secrets")]
    if data.get("checkpoint_dir"):
        checkpoint = Path(data["checkpoint_dir"])
    elif sys.platform == "win32":
        checkpoint = Path(os.environ.get("LOCALAPPDATA") or Path.home() / "AppData" / "Local") / "brain-secrets"
    elif sys.platform == "darwin":
        checkpoint = Path.home() / "Library" / "Application Support" / "brain-secrets"
    else:
        checkpoint = Path.home() / ".local" / "share" / "brain-secrets"
    return clones, checkpoint


def interpreter_paths() -> list[Path]:
    """The interpreter, its folder, the base installation's folder and every existing sys.path root."""
    paths = [Path(sys.executable), Path(sys.executable).parent, Path(sys.base_exec_prefix), Path(sys.base_prefix)]
    for entry in sys.path:
        root = Path(entry or os.getcwd())
        if root.exists():
            paths.append(root)
    return paths


def code_paths(scripts: Path = SCRIPTS) -> list[Path]:
    """The scripts folder and every folder and file under it: each module the process may import (its
    compiled copy in __pycache__ included) and each page file the server reads, proved one by one. A
    link is listed, not followed, so the proof names it."""
    paths = [scripts]
    for folder, folders, files in os.walk(scripts, followlinks=False):
        folders.sort()
        paths += [Path(folder) / name for name in folders]
        paths += [Path(folder) / name for name in sorted(files)]
    return paths


def skill_paths(brain_root: Path) -> list[Path]:
    """Every folder and file under scripts (code_paths, its packages among them), this module's files
    named even when absent, and the skill folder up to the brain root."""
    paths = code_paths(SCRIPTS)
    paths += [ADMIN_PAGE / name for name in ("launch.py", "proof.py", "gitconfig.py")]
    paths.append(SCRIPTS / "child_process.py")
    paths += [folder for folder in [SKILL, *SKILL.parents] if folder == brain_root or brain_root in folder.parents]
    for relative in (CONFIG_RELATIVE, OWNER_RELATIVE):
        if (brain_root / relative).is_file():
            paths.append(brain_root / relative)
    return paths


def clone_paths(clones: Iterable[Path]) -> list[Path]:
    paths = []
    for clone in clones:
        if (clone / ".git").is_dir():
            paths += [clone, clone / ".git", clone / ".git" / "config"]
    return paths


def tool_paths(tools: dict[str, str], exec_path: str | None) -> list[Path]:
    paths = []
    for path in tools.values():
        paths += [Path(path), Path(path).parent]
    if exec_path:
        paths.append(Path(exec_path))
    return paths


def _unique(paths: Iterable[Path]) -> list[Path]:
    seen, result = set(), []
    for path in paths:
        key = os.path.normcase(os.path.abspath(path))
        if key not in seen:
            seen.add(key)
            result.append(path)
    return result


def _exec_path(git: str, tools: dict[str, str]) -> str | None:
    code, out = gitconfig._run(git, ["--exec-path"], {**gitconfig.base_environment(tools),
                                                      "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"})
    return out.strip() if code == 0 and out.strip() else None


def prepare(environ: dict[str, str] | None = None, brain_root: Path | None = None,
            runtime: Path | None = None, tools: dict[str, str] | None = None) -> Launched:
    """Prove, write the admitted configuration, check the clones and admit the tools; LaunchRefused
    with every problem found. No module of the skill but child_process is imported here."""
    root = brain_root or find_brain_root()
    if root is None:
        raise LaunchRefused([f"{SKILL}: no CONTRACT.md above it. Repair: run the page from a brain checkout"])
    # 1. The code and configuration this process runs from, before anything is started.
    problems = proof.prove(_unique(interpreter_paths() + skill_paths(root)))
    if problems:
        raise LaunchRefused(problems)
    clones, checkpoint = store_places(root)
    runtime = runtime or runtime_folder(environ)
    try:
        runtime.mkdir(parents=True, exist_ok=True, mode=0o700)
        checkpoint_exists = checkpoint.is_dir()
    except OSError as exc:
        raise LaunchRefused([f"{runtime}: it cannot be created ({exc.strerror}). Repair: check its folder"]) from None
    try:
        tools = dict(tools) if tools is not None else gitconfig.resolve_tools()
    except gitconfig.Refused as exc:
        raise LaunchRefused([str(exc)]) from None
    # 2. The tools, their folders, the runtime, checkpoint and clone folders. Git is started only once
    # its own file and folder are proved, to ask for its exec path, which is proved in turn.
    places = [runtime] + ([checkpoint] if checkpoint_exists else []) + clone_paths(clones)
    problems = proof.prove(_unique(tool_paths(tools, None) + places))
    if problems:
        raise LaunchRefused(problems)
    exec_path = _exec_path(tools["git"], tools)
    if exec_path is None:
        raise LaunchRefused([f"{tools['git']}: it does not name its exec path. Repair: reinstall Git"])
    problems = proof.prove([Path(exec_path)])
    if problems:
        raise LaunchRefused(problems)
    # 3. The admitted configuration, the clones' own configuration, then the admission.
    try:
        env = gitconfig.write(runtime, tools, source=environ)
        for clone in clones:
            if (clone / ".git").is_dir():
                gitconfig.check_clone(clone, tools["git"], env)
    except gitconfig.Refused as exc:
        raise LaunchRefused([str(exc)]) from None
    problems = proof.prove([runtime / "gitconfig", runtime / "ssh_config", runtime / "hooks"])
    if problems:
        raise LaunchRefused(problems)
    import child_process  # proved above with the scripts folder

    child_process.admit(tools, {"git": env, "gh": gitconfig.gh_environment(tools, environ), "ssh": env})
    proved = _unique(interpreter_paths() + skill_paths(root) + tool_paths(tools, exec_path) + places)
    return Launched(brain_root=root, runtime=runtime, tools=tools, git_environment=env,
                    clones=[clone for clone in clones if (clone / ".git").is_dir()], proved=proved)


def _server_main(argv: list[str], launched: Launched) -> int:
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    from admin_page import server  # packet 1D; imported only after the proof

    return server.main(argv, launched)


def main(argv: list[str] | None = None, serve: Callable[[list[str], Launched], int] | None = None) -> int:
    """Prove, admit, then run the page; 2 with each problem and its repair printed when refused."""
    argv = list(sys.argv[1:] if argv is None else argv)
    try:
        launched = prepare()
    except LaunchRefused as refused:
        print("The credential admin page does not start:", file=sys.stderr)
        for line in refused.problems:
            print(f"  {line}", file=sys.stderr)
        return REFUSED
    return int((serve or _server_main)(argv, launched) or 0)


if __name__ == "__main__":
    sys.exit(main())
