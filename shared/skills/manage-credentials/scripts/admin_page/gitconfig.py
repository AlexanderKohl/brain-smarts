"""The admitted Git and SSH configuration of the credential admin page (design credential-admin-page.md
1.5, round 3 findings 7 and 8, round 4 finding 4).

write(runtime) writes runtime/gitconfig, runtime/ssh_config and the empty runtime/hooks folder and
returns the environment every git child of the page runs with: GIT_CONFIG_NOSYSTEM=1,
GIT_CONFIG_GLOBAL=runtime/gitconfig, GIT_TERMINAL_PROMPT=0, GH_PROMPT_DISABLED=1 (git starts gh as its
credential helper) and a minimal base (HOME, PATH of the proved tool folders only, SSH_AUTH_SOCK when
set, and on Windows the profile and system folders Windows programs need to start). No GIT_* or SSH_*
variable of the caller's environment reaches a child (GIT_SSH, GIT_ASKPASS, GIT_EXEC_PATH,
GIT_CONFIG_PARAMETERS and so on). The configuration sets exactly:

  credential.helper  = !"<proved gh>" auth git-credential   (HTTPS authenticated through gh)
  core.sshCommand    = "<proved ssh>" -F "<runtime>/ssh_config"
  core.hooksPath     = <runtime>/hooks, an empty folder
  core.fsmonitor     = false
  commit.gpgsign     = false
  user.name, user.email carried from the user's global configuration and validated, since
                       SecretRepo.clone_or_open reads both from the global configuration

gpg.program, gpg.ssh.program, core.editor, core.pager, diff.external and merge.tool are not set, and
the system and the user's own global files are not read. ssh_config holds one Host block with BatchMode
(no prompt can wait in the terminal) and nothing else: no ProxyCommand, LocalCommand, Match or
IdentityAgent, and with -F no other ssh configuration file is read.

write replaces gitconfig and ssh_config (temporary file, then os.replace) only when their content
differs, so an unchanged configuration is not rewritten at every start (Stage 4, R2-8).

check_clone(clone, git) reads a clone's .git/config without includes and allows only the default core
keys, remote.origin.url and fetch, branch.<name>.remote and merge, and exactly user.name and user.email;
any other key, an include or includeIf, or a remote URL naming a transport helper (name::address)
refuses, naming the key. check_clone(mirror, git, env, bare=True) reads a bare repository's own config:
only the default core keys, core.bare true, and no alternates, commondir, info/attributes or hook. verify(runtime, tools) reads the written files back: a key outside the set, or
an executable that is not the proved one, refuses.

Every refusal is Refused, whose message names the key or path and the repair. Children are started
through child_process with absolute paths only; nothing here holds or passes a secret.
"""
from __future__ import annotations

import os
import re
import shlex
import shutil
import sys
from pathlib import Path
from typing import Mapping

TOOLS = ("git", "gh", "ssh")
MINIMUM_GIT = (2, 32)  # GIT_CONFIG_GLOBAL, which replaces the user's global and XDG files
WINDOWS_BASE = ("SYSTEMROOT", "WINDIR", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA",
                "TEMP", "TMP")
POSIX_BASE = ("TMPDIR", "XDG_CONFIG_HOME", "LANG")
CORE_DEFAULTS = frozenset({"core.repositoryformatversion", "core.filemode", "core.bare", "core.logallrefupdates",
                           "core.symlinks", "core.ignorecase", "core.autocrlf", "core.eol",
                           "core.precomposeunicode"})
CLONE_KEYS = CORE_DEFAULTS | {"remote.origin.url", "remote.origin.fetch", "user.name", "user.email"}
BRANCH_KEY = re.compile(r"^branch\.[^\x00-\x1f]+\.(remote|merge)$")
WRITTEN_KEYS = frozenset({"credential.helper", "core.sshcommand", "core.hookspath", "core.fsmonitor",
                          "commit.gpgsign", "user.name", "user.email"})
BARE_FORBIDDEN_FILES = ("commondir", "gitdir", os.path.join("info", "attributes"),
                        os.path.join("objects", "info", "alternates"),
                        os.path.join("objects", "info", "http-alternates"))
NAME_LIMIT, EMAIL_LIMIT = 128, 254
EMAIL = re.compile(r"^[A-Za-z0-9.!#$%&'*+/=?^_`{|}~-]+@[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?"
                   r"(?:\.[A-Za-z0-9](?:[A-Za-z0-9-]*[A-Za-z0-9])?)+$")
CONTROL = re.compile(r"[\x00-\x1f\x7f-\x9f]")
SSH_CONFIG = ("# Written by the credential admin page launcher; read with ssh -F, so no other ssh "
              "configuration applies.\nHost *\n    BatchMode yes\n")
SSH_FORBIDDEN = ("proxycommand", "proxyjump", "localcommand", "permitlocalcommand", "match", "identityagent",
                 "include", "knownhostscommand", "remotecommand")
_SSH_TOKEN = re.compile(r"[\s=\"',]+")  # what separates the words of an ssh_config line


class Refused(Exception):
    """The admitted configuration cannot be written or does not hold; the message names the key or
    the path and the repair."""


def resolve_tools(search_path: str | None = None) -> dict[str, str]:
    """The absolute path of git, gh and ssh as the PATH finds them; Refused when one is missing. On POSIX a
    tool found through a link (Homebrew's bin/gh, or a folder on PATH that is a link) is its resolved real
    file, so the file the proof checks is the file that runs; a dangling link or a loop is Refused. On
    Windows the found path is kept, and the proof refuses a link or junction there as before."""
    return resolve(search_path)[0]


def resolve(search_path: str | None = None) -> tuple[dict[str, str], list[str]]:
    """One walk of PATH: the tools as resolve_tools gives them and the real folders holding each link met on
    the way to them (POSIX; [] on Windows), so the folders proved are those of the very resolution that
    admitted the tools. Refused as resolve_tools."""
    tools: dict[str, str] = {}
    folders: list[str] = []
    for name, (real, holders) in _resolved(search_path).items():
        tools[name] = real
        folders += [folder for folder in holders if folder not in folders]
    return tools, folders


def follow(name: str, path: str) -> tuple[str, list[str]]:
    """path's real path and the real folder holding each link met on the way to it (POSIX; path itself and []
    on Windows); Refused naming name for a dangling link or a loop. For git's exec path and for tools given."""
    return _follow(name, os.path.abspath(path))


def link_folders(tools: Mapping[str, str] | None = None, search_path: str | None = None) -> list[str]:
    """The real folders that hold each link met on the way to git, gh and ssh (POSIX; [] on Windows): who can
    change such a folder decides which file the link names at the next start, so each is proved as a required
    path. With tools, Refused naming the first tool whose given path is not its resolution: the folders of
    another resolution prove nothing about it (fail closed)."""
    resolved, folders = resolve(search_path)
    for name, path in (tools or {}).items():
        real = resolved.get(name, "")
        if os.path.normcase(os.path.abspath(path)) != os.path.normcase(real):
            raise Refused(f"{name}: {path} is not what PATH finds now ({real or 'nothing'}). Repair: start the "
                          "page again")
    return folders


def _resolved(search_path: str | None) -> dict[str, tuple[str, list[str]]]:
    tools, missing = {}, []
    for name in TOOLS:
        _refuse_broken_link(name, search_path)
        found = shutil.which(name, path=search_path)
        if found:
            tools[name] = _follow(name, os.path.abspath(found))
        else:
            missing.append(name)
    if missing:
        raise Refused(f"{', '.join(missing)} cannot be found on PATH. Repair: install it, or put its folder on PATH")
    return tools


def _refuse_broken_link(name: str, search_path: str | None) -> None:
    """POSIX: Refused when, before the first program named name on PATH, there is a link of that name whose
    target is missing or a loop (shutil.which passes over it silently)."""
    if os.name == "nt":
        return
    path = search_path if search_path is not None else os.environ.get("PATH", os.defpath)
    for folder in filter(None, path.split(os.pathsep)):
        candidate = os.path.abspath(os.path.join(folder, name))
        if os.path.islink(candidate) and not os.path.exists(candidate):
            raise Refused(f"{name}: {candidate} is a link that cannot be followed (its target is missing, or a loop "
                          "of links). Repair: reinstall it, or put a real file first on PATH")
        if os.path.isfile(candidate) and os.access(candidate, os.X_OK):
            return


LINK_LIMIT = 40  # links followed for one tool before it counts as a loop


def _follow(name: str, found: str) -> tuple[str, list[str]]:
    """found itself when no link is on it (and always on Windows); else its real path and the real folder
    holding each link met, the file's own link and every folder link alike, in the order met."""
    if os.name == "nt":
        return found, []
    repair = f"{name}: {found} is a link that cannot be followed ({{}}). Repair: reinstall it, or put a real file first on PATH"
    parts = list(Path(found).parts)
    current, pending, holders, hops = parts[0], parts[1:], [], 0
    try:
        while pending:
            part = pending.pop(0)
            if part in ("", "."):
                continue
            if part == "..":
                current = os.path.dirname(current)
                continue
            candidate = os.path.join(current, part)
            if os.path.islink(candidate):
                hops += 1
                if hops > LINK_LIMIT:
                    raise Refused(repair.format("a loop of links"))
                if current not in holders:
                    holders.append(current)
                target = Path(os.readlink(candidate))
                if target.is_absolute():
                    current, pending = target.parts[0], list(target.parts[1:]) + pending
                else:
                    pending = list(target.parts) + pending
            else:
                current = candidate
        if not holders:
            return found, []
        real = os.path.realpath(found, strict=True)
    except OSError as exc:
        raise Refused(repair.format(exc.strerror or "its target is missing")) from None
    except RuntimeError:  # a loop, before Python 3.13
        raise Refused(repair.format("a loop of links")) from None
    if real != current:
        raise Refused(repair.format("it changed while it was read"))
    return real, holders


def base_environment(tools: Mapping[str, str], source: Mapping[str, str] | None = None) -> dict[str, str]:
    """HOME, PATH of the tools' folders only, SSH_AUTH_SOCK when set, and the platform's own base."""
    source = os.environ if source is None else source
    folders: list[str] = []
    for path in tools.values():
        folder = os.path.dirname(path)
        if folder not in folders:
            folders.append(folder)
    env = {"HOME": source.get("HOME") or str(Path.home()), "PATH": os.pathsep.join(folders)}
    for name in (WINDOWS_BASE if sys.platform == "win32" else POSIX_BASE) + ("SSH_AUTH_SOCK",):
        if source.get(name):
            env[name] = source[name]
    return env


def git_environment(runtime: str | os.PathLike, tools: Mapping[str, str],
                    source: Mapping[str, str] | None = None) -> dict[str, str]:
    env = base_environment(tools, source)
    env.update({"GIT_CONFIG_NOSYSTEM": "1", "GIT_CONFIG_GLOBAL": str(Path(runtime) / "gitconfig"),
                "GIT_TERMINAL_PROMPT": "0", "GH_PROMPT_DISABLED": "1"})
    return env


def gh_environment(tools: Mapping[str, str], source: Mapping[str, str] | None = None) -> dict[str, str]:
    """gh's own minimal environment: the base and GH_PROMPT_DISABLED=1, no GitHub token variable."""
    return {**base_environment(tools, source), "GH_PROMPT_DISABLED": "1"}


def _run(git: str, args: list[str], env: Mapping[str, str], cwd: str | None = None) -> tuple[int, str]:
    import child_process  # the scripts folder: imported only once the launcher has proved it

    done = child_process.run([git, *args], env=dict(env), cwd=cwd, capture_output=True,
                             stdin=child_process.DEVNULL, timeout=60)
    return done.returncode, done.stdout.decode("utf-8", "replace")


def check_version(git: str, env: Mapping[str, str]) -> None:
    code, out = _run(git, ["--version"], env)
    match = re.search(r"git version (\d+)\.(\d+)", out)
    if code != 0 or not match:
        raise Refused(f"{git} does not answer --version. Repair: reinstall Git")
    if (int(match.group(1)), int(match.group(2))) < MINIMUM_GIT:
        raise Refused(f"{git} is version {match.group(1)}.{match.group(2)}; the page needs Git 2.32 or newer "
                      "(GIT_CONFIG_GLOBAL). Repair: update Git")


def validate_identity(name: str, email: str) -> None:
    """Refused unless name and email are plain, bounded and an e-mail address respectively."""
    if not name or len(name) > NAME_LIMIT or CONTROL.search(name) or "<" in name or ">" in name \
            or name != name.strip():
        raise Refused("user.name in your global Git configuration is missing or not a plain name of at most "
                      f"{NAME_LIMIT} characters. Repair: git config --global user.name \"Your Name\"")
    if len(email) > EMAIL_LIMIT or not EMAIL.match(email) or CONTROL.search(email):
        raise Refused("user.email in your global Git configuration is missing or not an e-mail address. "
                      "Repair: git config --global user.email you@example.com")


def global_identity(git: str, tools: Mapping[str, str], source: Mapping[str, str] | None = None) -> tuple[str, str]:
    """user.name and user.email from the user's own global configuration (the system file not read),
    validated; Refused when either is missing or invalid."""
    env = {**base_environment(tools, source), "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"}
    values = []
    for key in ("user.name", "user.email"):
        code, out = _run(git, ["config", "--global", "--get", key], env)
        values.append(out.rstrip("\r\n") if code == 0 else "")
    validate_identity(*values)
    return values[0], values[1]


def _quote(value: str) -> str:
    """A Git configuration value in double quotes."""
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _shell_path(path: str | os.PathLike) -> str:
    """A path for the shell Git runs a helper or sshCommand through: forward slashes, double quotes."""
    text = str(path).replace("\\", "/")
    if '"' in text or "$" in text or "`" in text:
        raise Refused(f"{path} holds a character the shell would read. Repair: install the tool in a plainer folder")
    return f'"{text}"'


def _replace_if_different(path: Path, text: str) -> bool:
    """Write text to path only when its bytes differ, through a temporary file and os.replace, so a
    reader never sees half a file and an unchanged file keeps its time (stage 4, R2-8). True when written."""
    data = text.encode("utf-8")
    try:
        if path.read_bytes() == data:
            return False
    except FileNotFoundError:
        pass
    temporary = path.with_name(f"{path.name}.{os.getpid()}.tmp")
    try:
        temporary.write_bytes(data)
        os.replace(temporary, path)
    finally:
        if temporary.exists():
            temporary.unlink()
    return True


def write(runtime: str | os.PathLike, tools: Mapping[str, str] | None = None,
          identity: tuple[str, str] | None = None, source: Mapping[str, str] | None = None) -> dict[str, str]:
    """Write the admitted configuration into runtime (proved by the launcher) and return the git
    children's environment. tools defaults to resolve_tools(), identity to global_identity()."""
    runtime = Path(runtime)
    tools = dict(tools) if tools is not None else resolve_tools()
    missing = [name for name in TOOLS if not tools.get(name) or not os.path.isabs(tools[name])]
    if missing:
        raise Refused(f"no proved path for {', '.join(missing)}. Repair: install it, or put its folder on PATH")
    probe = {**base_environment(tools, source), "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"}
    check_version(tools["git"], probe)
    name, email = identity if identity is not None else global_identity(tools["git"], tools, source)
    validate_identity(name, email)
    hooks = runtime / "hooks"
    hooks.mkdir(parents=True, exist_ok=True)
    if any(hooks.iterdir()):
        raise Refused(f"{hooks} is not empty. Repair: empty it; the page runs no Git hook")
    ssh_config = runtime / "ssh_config"
    _replace_if_different(ssh_config, SSH_CONFIG)
    text = "\n".join([
        "# Written by the credential admin page launcher (GIT_CONFIG_GLOBAL); rewritten when it differs.",
        "[credential]", f"\thelper = {_quote('!' + _shell_path(tools['gh']) + ' auth git-credential')}",
        "[core]", f"\tsshCommand = {_quote(_shell_path(tools['ssh']) + ' -F ' + _shell_path(ssh_config))}",
        f"\thooksPath = {_quote(str(hooks).replace(chr(92), '/'))}", "\tfsmonitor = false",
        "[commit]", "\tgpgsign = false",
        "[user]", f"\tname = {_quote(name)}", f"\temail = {_quote(email)}", ""])
    _replace_if_different(runtime / "gitconfig", text)
    env = git_environment(runtime, tools, source)
    verify(runtime, tools, env)
    return env


def _entries(git: str, config: Path, env: Mapping[str, str]) -> list[tuple[str, str]]:
    """(key, value) of a configuration file as Git reads it, includes not followed (an include is then
    an ordinary include.path or includeif.*.path key)."""
    code, out = _run(git, ["config", "--file", str(config), "--no-includes", "--null", "--list"], env)
    if code != 0:
        raise Refused(f"{config} cannot be read by Git. Repair: correct or remove the file")
    entries = []
    for item in out.split("\0"):
        if item:
            key, _, value = item.partition("\n")
            entries.append((key, value))
    return entries


def _first_word(value: str) -> str | None:
    try:
        words = shlex.split(value, posix=True)
    except ValueError:
        return None
    return words[0] if words else None


def _same(path: str | None, proved: str) -> bool:
    return bool(path) and os.path.normcase(os.path.abspath(path)) == os.path.normcase(os.path.abspath(proved))


def verify(runtime: str | os.PathLike, tools: Mapping[str, str], env: Mapping[str, str] | None = None) -> None:
    """Read runtime/gitconfig and runtime/ssh_config back; Refused, naming the key, unless the keys are
    exactly the admitted set and every executable named is the proved one."""
    runtime = Path(runtime)
    env = env if env is not None else git_environment(runtime, tools)
    entries = _entries(tools["git"], runtime / "gitconfig", env)
    keys = [key for key, _ in entries]
    for key in keys:
        if key not in WRITTEN_KEYS or keys.count(key) > 1:
            raise Refused(f"the admitted configuration holds {key} more than once or outside the admitted set. "
                          "Repair: restart the page, which writes it again")
    if set(keys) != WRITTEN_KEYS:
        raise Refused(f"the admitted configuration lacks {', '.join(sorted(WRITTEN_KEYS - set(keys)))}. "
                      "Repair: restart the page, which writes it again")
    values = dict(entries)
    helper = values["credential.helper"]
    words = shlex.split(helper[1:], posix=True) if helper.startswith("!") else []
    if not words or not _same(words[0], tools["gh"]) or words[1:] != ["auth", "git-credential"]:
        raise Refused("credential.helper names an executable outside the proved set. Repair: restart the page")
    words = shlex.split(values["core.sshcommand"], posix=True)
    if len(words) != 3 or not _same(words[0], tools["ssh"]) or words[1] != "-F" \
            or not _same(words[2], str(runtime / "ssh_config")):
        raise Refused("core.sshCommand names an executable or a file outside the proved set. Repair: restart the page")
    if not _same(values["core.hookspath"], str(runtime / "hooks")) or any((runtime / "hooks").iterdir()):
        raise Refused("core.hooksPath is not the empty proved folder. Repair: empty it and restart the page")
    if values["core.fsmonitor"] != "false" or values["commit.gpgsign"] != "false":
        raise Refused("core.fsmonitor or commit.gpgsign is not false. Repair: restart the page")
    validate_identity(values["user.name"], values["user.email"])
    for line in (runtime / "ssh_config").read_text("utf-8").splitlines():
        # Every token of every line (comments included), not only the first word: "Host * ProxyCommand=evil".
        for word in _SSH_TOKEN.split(line.lower()):
            if word in SSH_FORBIDDEN:
                raise Refused(f"ssh_config sets {word}. Repair: restart the page, which writes it again")


def _check_bare_files(repository: Path) -> None:
    """The files beside a bare repository's config that change what Git reads or runs: refused when present."""
    for relative in BARE_FORBIDDEN_FILES:
        if (repository / relative).exists():
            raise Refused(f"{repository / relative} exists; the mirror admits none. Repair: remove it")
    hooks = repository / "hooks"
    if hooks.exists():
        if not hooks.is_dir():
            raise Refused(f"{hooks} is not a folder. Repair: remove it")
        for item in hooks.iterdir():
            if not item.name.endswith(".sample"):
                raise Refused(f"{item} is a hook; the mirror admits none. Repair: remove it")


def check_clone(clone: str | os.PathLike, git: str, env: Mapping[str, str], bare: bool = False) -> None:
    """Refused, naming the key, unless the clone's .git/config holds only allowed keys. bare: clone is a
    bare repository (the installed copy's mirror, design credential-admin-stage-4.md 2 step 1): its own
    config file holds only the default core keys with core.bare true, no remote, branch or user key (the
    URL and refspec are arguments of every fetch), and no alternates, commondir, info/attributes or hook
    beside it."""
    config = Path(clone) / "config" if bare else Path(clone) / ".git" / "config"
    if bare:
        _check_bare_files(Path(clone))
        entries = _entries(git, config, env)
        for key, value in entries:
            if key not in CORE_DEFAULTS:
                raise Refused(f"{config} sets {key}, which the mirror does not admit. Repair: remove it with "
                              f"git config --file \"{config}\" --unset-all {key}")
        if dict(entries).get("core.bare") != "true":
            raise Refused(f"{config} does not set core.bare to true. Repair: make the mirror again with "
                          "git init --bare")
        return
    for key, value in _entries(git, config, env):
        allowed = key in CLONE_KEYS or BRANCH_KEY.match(key)
        if not allowed:
            raise Refused(f"{config} sets {key}, which the page does not admit. Repair: remove it with "
                          f"git config --file \"{config}\" --unset-all {key}")
        if key == "remote.origin.url" and re.match(r"^[A-Za-z][A-Za-z0-9+.-]*::", value):
            raise Refused(f"{config} sets remote.origin.url to a transport helper. Repair: point it at the "
                          "repository's https or ssh address")
