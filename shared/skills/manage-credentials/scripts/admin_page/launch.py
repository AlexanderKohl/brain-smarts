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

Stage 4 (design credential-admin-stage-4.md, packet 4E): when the page runs from an installed copy
(this file under <root>\\versions\\<name>\\skill, current.json in <root>), the proof runs over the installed
root instead of the brain root: the skill folder up to the root, current.json, start.py,
start.previous.py, ROOT-MANIFEST.json, config\\layout.json and config\\secret-store.json; the clones are
the three the layout names (install.layout.paths, imported only after the code is proved) and the bare
mirror is proved and checked as well. From a checkout on a computer that has an installed copy the clones
and the configuration still come from the layout: there is no checkout fallback (decision 8). The page's
update offer (update_offer) and its Install update job (install_update, brain_secrets install-update)
run the installed start.py install, which holds install.lock; a held lock is refused at once.

The server is admin_page.server (packet 1D), called as server.main(argv, launched) with the Launched
record below; main(argv, serve=...) takes another callable (tests). The admin_page package must import
nothing from the skill on import, since this module is reached through it.
"""
from __future__ import annotations

import json
import os
import re
import subprocess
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
# Stage 4: the installed root's own files the page proves, and the lock an install holds
INSTALLED_FILES = ("current.json", "start.py", "start.previous.py", "ROOT-MANIFEST.json",
                   "config/layout.json", "config/secret-store.json")
INSTALL_LOCK = "install.lock"
FROM_CHECKOUT = "BRAIN_VAULT_FROM_CHECKOUT"
UPDATE_FILES_SHOWN = 20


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


def installed_root(skill: Path) -> Path | None:
    """The installed root when skill is <root>\\versions\\<name>\\skill and <root> holds current.json; told
    from the path alone, so nothing is imported before the proof."""
    if skill.name != "skill" or skill.parent.parent.name != "versions":
        return None
    root = skill.parent.parent.parent
    return root if (root / "current.json").is_file() else None


def _layout() -> Any:
    """install.layout.paths of this login's installed root, or None before an install (on every system from stage 3,
    card C13). Called only after the scripts folder is proved. LaunchRefused when installed and the layout cannot be
    given."""
    if str(SCRIPTS) not in sys.path:
        sys.path.insert(0, str(SCRIPTS))
    from install import layout

    try:
        return layout.paths(layout.root(os.environ))
    except layout.NotInstalled:
        return None
    except layout.LayoutError as error:
        raise LaunchRefused([str(error)]) from None


def runtime_folder(environ: dict[str, str] | None = None) -> Path:
    """The page's own runtime folder, beside the Vault Agent's (vault_agent_runtime.runtime_base)."""
    environ = os.environ if environ is None else environ
    if os.name == "nt":
        return Path(environ.get("USERPROFILE") or Path.home()) / ".portable-ai-brain" / "admin-page"
    if sys.platform == "darwin" and not environ.get("XDG_RUNTIME_DIR"):
        return Path.home() / ".cache" / "PortableAIBrain" / "admin-page"
    return Path(environ.get("XDG_RUNTIME_DIR") or (Path.home() / ".cache")) / "PortableAIBrain" / "admin-page"


def store_places(brain_root: Path) -> tuple[list[Path], Path]:
    """The clones and the checkpoint folder, read as store_ops.load_config reads them, without importing
    it: once installed the three clones of the layout and config\\secret-store.json of the installed root
    (decision 8); before, the configuration file's keys, else the defaults beside the project repositories."""
    data: dict[str, Any] = {}
    paths = _layout()
    config = paths.config / CONFIG_RELATIVE.name if paths is not None else brain_root / CONFIG_RELATIVE
    if config.is_file():
        try:
            data = json.loads(config.read_text("utf-8"))
        except (OSError, ValueError):
            raise LaunchRefused([f"{config}: it cannot be read as JSON. Repair: correct the file"]) from None
        if not isinstance(data, dict):
            raise LaunchRefused([f"{config}: it is not a JSON object. Repair: correct the file"])
    if paths is not None:
        clones = [paths.personal_clone, paths.team_clone, paths.relay_clone]
    else:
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
    found = installed_root(SKILL)
    installed = found is not None and os.path.normcase(str(found)) == os.path.normcase(str(brain_root))
    for relative in INSTALLED_FILES if installed else (CONFIG_RELATIVE, OWNER_RELATIVE):
        if (brain_root / relative).is_file():
            paths.append(brain_root / relative)
    if installed:
        paths += [brain_root / "config", brain_root / "versions"]
    return paths


def clone_paths(clones: Iterable[Path]) -> list[Path]:
    paths = []
    for clone in clones:
        if (clone / ".git").is_dir():
            paths += [clone, clone / ".git", clone / ".git" / "config"]
    return paths


def tool_paths(tools: dict[str, str], exec_path: str | None, holders: Iterable[str] = ()) -> list[Path]:
    """Each tool's file and folder, the real folders holding each link met on the way to the tools and to git's
    exec path (holders, from the same resolution that gave them: gitconfig.resolve and gitconfig.follow;
    POSIX; never the link itself), and git's exec path when known."""
    paths = []
    for path in tools.values():
        paths += [Path(path), Path(path).parent]
    paths += [Path(folder) for folder in holders]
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
    root = installed_root(SKILL) or brain_root or find_brain_root()
    if root is None:
        raise LaunchRefused([f"{SKILL}: neither an installed copy nor a CONTRACT.md above it. Repair: start the "
                             "page with the installed start.py page"])
    # 1. The code and configuration this process runs from, before anything is started.
    problems = proof.prove(_unique(interpreter_paths() + skill_paths(root)))
    if problems:
        raise LaunchRefused(problems)
    layout_paths = _layout()
    if layout_paths is not None and installed_root(SKILL) is None:  # a checkout on a computer with an installed copy
        if os.environ.get(FROM_CHECKOUT) != "1":  # decision 9, as portable_vault.guard_checkout (not imported here)
            raise LaunchRefused([f"{SKILL}: the page opens keys only from the installed copy (design "
                                 "credential-admin-stage-4.md, decision 9). Repair: start it with "
                                 f"{layout_paths.root / 'start.py'} page (for development, set {FROM_CHECKOUT}=1)"])
        print(f"warning: the admin page runs from the checkout ({FROM_CHECKOUT}=1), not from the installed copy; "
              "for development only", file=sys.stderr)
        config = [layout_paths.config / name for name in ("layout.json", CONFIG_RELATIVE.name)]
        problems = proof.prove(_unique([layout_paths.config, *(path for path in config if path.is_file())]))
        if problems:
            raise LaunchRefused(problems)
    clones, checkpoint = store_places(root)
    mirror = layout_paths.mirror if layout_paths is not None and layout_paths.mirror.is_dir() else None
    runtime = runtime or runtime_folder(environ)
    try:
        runtime.mkdir(parents=True, exist_ok=True, mode=0o700)
        checkpoint_exists = checkpoint.is_dir()
    except OSError as exc:
        raise LaunchRefused([f"{runtime}: it cannot be created ({exc.strerror}). Repair: check its folder"]) from None
    try:  # one resolution gives the tools and the folders holding the links met; any failure refuses
        if tools is None:
            tools, holders = gitconfig.resolve()
        else:
            tools, holders = dict(tools), []
            for name, path in tools.items():
                holders += [folder for folder in gitconfig.follow(name, path)[1] if folder not in holders]
    except gitconfig.Refused as exc:
        raise LaunchRefused([str(exc)]) from None
    # 2. The tools, their folders, the runtime, checkpoint and clone folders. Git is started only once
    # its own file and folder are proved, to ask for its exec path, which is proved in turn.
    places = [runtime] + ([checkpoint] if checkpoint_exists else []) + clone_paths(clones)
    places += [mirror, mirror / "config"] if mirror is not None else []
    problems = proof.prove(_unique(tool_paths(tools, None, holders) + places))
    if problems:
        raise LaunchRefused(problems)
    found = _exec_path(tools["git"], tools)
    if found is None:
        raise LaunchRefused([f"{tools['git']}: it does not name its exec path. Repair: reinstall Git"])
    try:  # resolved as the tools are (a Homebrew exec path goes through a link): its real path runs, proved
        exec_path, exec_holders = gitconfig.follow("git exec path", found)
    except gitconfig.Refused as exc:
        raise LaunchRefused([str(exc)]) from None
    holders += [folder for folder in exec_holders if folder not in holders]
    problems = proof.prove([Path(exec_path), *(Path(folder) for folder in exec_holders)])
    if problems:
        raise LaunchRefused(problems)
    # 3. The admitted configuration, the clones' own configuration, then the admission.
    try:
        env = gitconfig.write(runtime, tools, source=environ)
        if exec_path != found:  # git runs its helpers from the proved real folder, not through the link
            env["GIT_EXEC_PATH"] = exec_path
        for clone in clones:
            if (clone / ".git").is_dir():
                gitconfig.check_clone(clone, tools["git"], env)
        if mirror is not None:
            gitconfig.check_clone(mirror, tools["git"], env, bare=True)
    except gitconfig.Refused as exc:
        raise LaunchRefused([str(exc)]) from None
    problems = proof.prove([runtime / "gitconfig", runtime / "ssh_config", runtime / "hooks"])
    if problems:
        raise LaunchRefused(problems)
    import child_process  # proved above with the scripts folder

    child_process.admit(tools, {"git": env, "gh": gitconfig.gh_environment(tools, environ), "ssh": env})
    proved = _unique(interpreter_paths() + skill_paths(root) + tool_paths(tools, exec_path, holders) + places)
    return Launched(brain_root=root, runtime=runtime, tools=tools, git_environment=env,
                    clones=[clone for clone in clones if (clone / ".git").is_dir()], proved=proved)


def command_line(argv: list[str], root: Any) -> str:
    """The line to copy into PowerShell: through the installed start.py when root is an installed root
    (current.json there), else today's line from the brain root (forms.command_line)."""
    if root is not None and (Path(str(root)) / "current.json").is_file():
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        import portable_vault

        return portable_vault.installed_command(Path(str(root)), ["brain_secrets.py", *argv])
    from .forms import command_line as checkout_line

    return checkout_line(argv, str(root))


# The tokens each line leaves unquoted, so the page can quote a value typed into a form the way the line it
# shows is quoted: portable_vault.installed_command's characters for an installed root (INSTALLED_PLAIN on
# Windows, install.launcher's sh set elsewhere), forms.command_line's for a checkout.
# tests/test_admin_page_form_dialog.py holds the page's quoting to each line's own.
INSTALLED_PLAIN = "[A-Za-z0-9_.:=/@-]+"


def _installed_line(root: Any) -> bool:
    return root is not None and (Path(str(root)) / "current.json").is_file()


def plain_pattern(root: Any) -> str:
    """The pattern of an unquoted token on command_line(argv, root); every other token is in single quotes, the
    empty one included, a ' inside written as quoting(root) says."""
    if _installed_line(root):
        if os.name == "nt":
            return INSTALLED_PLAIN
        if str(SCRIPTS) not in sys.path:
            sys.path.insert(0, str(SCRIPTS))
        from install import launcher

        return launcher._SH_PLAIN.pattern
    from .forms import _PLAIN, _POSIX_PLAIN

    return _PLAIN.pattern if sys.platform == "win32" else _POSIX_PLAIN.pattern


def quoting(root: Any) -> str:
    """How command_line(argv, root) writes a ' inside a quoted token: "powershell" doubles it (''); "sh", the line
    off Windows, closes the quote, escapes the ' and opens it again ('\\''). Each line's own test decides:
    installed_command reads os.name, forms.command_line sys.platform."""
    windows = os.name == "nt" if _installed_line(root) else sys.platform == "win32"
    return "powershell" if windows else "sh"


def update_offer(root: Path, git_env: dict[str, str], offer: Callable[..., Any] | None = None) -> dict | None:
    """The page's offer (decision 3a): what source.offer finds on the mirror's origin/main (version, commit,
    author, date, the number of changed files and the first UPDATE_FILES_SHOWN), or None. Nothing installs."""
    if offer is None:
        from install import source

        offer = source.offer
    found = offer(root, git_env)
    if found is None:
        return None
    files = list(found.changed_files)
    return {"version": found.version, "commit": found.commit, "author": found.author, "date": found.date,
            "changed": len(files), "files": files[:UPDATE_FILES_SHOWN]}


def install_lock_free(root: Path) -> bool:
    """Whether install.lock in root can be taken now; taken and released at once (secret_store.repo.repo_lock)."""
    from secret_store.errors import SecretStoreError
    from secret_store.repo import repo_lock

    try:
        with repo_lock(Path(root) / INSTALL_LOCK, timeout=0.0):
            return True
    except SecretStoreError:
        return False


COMMIT_PIN = re.compile(r"[0-9a-f]{40}")   # --commit: the full lowercase commit the page showed
BAD_COMMIT = "bad-commit"                  # the refusal code printed for a --commit of any other shape


def install_update(root: Path, *, run: Callable[..., Any] | None = None, say: Callable[[str], None] = print,
                   lock_free: Callable[[Path], bool] = install_lock_free, commit: str | None = None) -> int:
    """The Install update job (decision 3a): the installed start.py install, run by the current version's own
    Python with -I -B from the root, which takes install.lock, opens the typed confirmation and installs. A
    held lock is refused at once with the message; the child's lines are passed on; its exit code returned.
    commit (the page's pin) must be 40 lowercase hex, else bad-commit and nothing starts; it is passed on as
    start.py install --commit, where the head check lives. Without it the call is as before. run None: resolved at
    call time (card C16, Q4: never a default-argument binding), subprocess.run on Windows, child_process.run (through
    layout.spawn) elsewhere, the copy's Python with -I -S -B there."""
    if commit is not None and not (type(commit) is str and COMMIT_PIN.fullmatch(commit)):
        say(BAD_COMMIT)
        return REFUSED
    if not lock_free(root):
        say("An install is already running on this computer. Nothing was started; try again when it ends.")
        return 1
    from install import layout, switch

    try:
        python = layout.interpreter(switch.python_of(root, switch.current_name(root, required=True)))
    except switch.SwitchError as error:
        say(f"The installed copy cannot be named: {error}")
        return REFUSED
    argv = [str(python), *layout.python_flags(), str(Path(root) / "start.py"), "install",
            *(["--commit", commit] if commit is not None else [])]
    if os.name == "nt":
        done = (run or subprocess.run)(argv, cwd=str(root), capture_output=True, text=True, stdin=subprocess.DEVNULL,
                                       creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))  # pythonw: no console
    else:
        if run is None:
            import child_process

            run = child_process.run
        done = run(argv, cwd=str(root), capture_output=True, text=True, stdin=subprocess.DEVNULL)
    for line in ((done.stdout or "") + (done.stderr or "")).splitlines():
        say(line)
    return int(done.returncode)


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
