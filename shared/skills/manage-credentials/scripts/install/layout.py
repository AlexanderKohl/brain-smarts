"""Where the installed copy keeps everything (design credential-admin-stage-4.md 2 and decision 8).

The only code that knows where the root, config\\, data\\ (the legacy vault data), the mirror and the
clones are. root(environ) is %USERPROFILE%\\.portable-ai-brain\\vault (decision 1a); there is no
override variable, so a changed environment cannot point a start at another root. paths(root) reads
config\\layout.json, which the migration writes (write): the pinned origin URL, the fetch refspec and
explicit personal_clone, team_clone, relay_clone and vault_data paths, each inside the root. Once
current.json exists there is no checkout fallback: a layout that is absent or wrong raises LayoutError.
Before an install it raises NotInstalled, which a reader of 1.0.0 paths may catch to fall back; a layout.json
that cannot be read or is wrong in a root not installed counts as absent (round 7, Z7). Every
refusal names its row of the recovery table (install/recovery.py; review round 4, V10): layout-unproven
once installed, origin-url-bad for a URL typed or given, no-sign-in-folder for a missing USERPROFILE (HOME on a
Mac, where the root is $HOME/.portable-ai-brain/vault).

Stage 3 (the Mac installed copy, card C1 and C16): interpreter(folder) and python_flags() name the private Python
and its flags on each system (python.exe -I -B on Windows, bin/python3.13 -I -S -B on macOS), read at call time.
spawn(argv, tools=...) is the one way Mac code starts a process (R1): on macOS only, the child gets a safe base
environment (child_environment: HOME, TMPDIR, the locale, PATH, the proxies, CREDENTIAL_WHEELHOUSE and GH_TOKEN when
set), PATH from runtime/tool-path when tools=True (tool_path), what the caller declares (env_add, env_replace, both
filtered of TCL_*, TK_*, DYLD_*, LD_* and PYTHON* unless allow_scrubbed), every signal unblocked and at its default,
close_fds and an argument list; it returns what subprocess returns. SPAWN is the seam a test replaces.

Standard library only; nothing here holds a secret.
"""
from __future__ import annotations

import json
import logging
import os
import re
import signal
import subprocess
import sys
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Mapping

ROOT_PARTS = (".portable-ai-brain", "vault")
REFSPEC = "+refs/heads/*:refs/remotes/origin/*"
LAYOUT = Path("config") / "layout.json"
CURRENT = "current.json"
MIRROR = Path("mirror") / "brain.git"
VAULT_DATA_FILES = ("credentials.vault", "credentials.vault.migrated.json", "token-relay-computer-id",
                    "token-relay.json")
CLONE_KEYS = ("personal_clone", "relay_clone", "team_clone")
_SCP = re.compile(r"^[A-Za-z0-9._-]+@[A-Za-z0-9.-]+:[A-Za-z0-9._/~-]+$")  # git@github.com:owner/repo.git
# C1: the private Python. PYTHON_FLAGS is the Windows constant kept for the callers that import it; python_flags()
# reads the system at call time. The Mac binary is fixed by the pin's major.minor (install/python-pins.json "binary").
PYTHON_FLAGS = ("-I", "-B")
POSIX_FLAGS = ("-I", "-S", "-B")
MAC_BINARY = ("bin", "python3.13")
# C16, R1: the safe base of every child started on macOS, and what a caller may not hand it.
DEFAULT_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"
TOOL_PATH = Path("runtime") / "tool-path"
BASE_VARIABLES = ("HOME", "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE")
PASSED_VARIABLES = ("CREDENTIAL_WHEELHOUSE", "GH_TOKEN", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "https_proxy",
                    "http_proxy", "no_proxy")  # W5: passed through when the source has them
SCRUBBED_PREFIXES = ("DYLD_", "LD_", "PYTHON", "TCL_", "TK_")
SCRUBBED_KEPT = ("PYTHONIOENCODING", "PYTHONUTF8")
RESET_SIGNALS = ("SIGTERM", "SIGINT", "SIGHUP", "SIGPIPE", "SIGCHLD", "SIGUSR1", "SIGUSR2")
_log = logging.getLogger("install.layout")


class LayoutError(Exception):
    """The layout cannot be given; the message names the file and the repair."""


class NotInstalled(LayoutError):
    """No installed copy yet (no current.json and no layout.json)."""


@dataclass(frozen=True)
class Paths:
    root: Path
    config: Path
    mirror: Path
    personal_clone: Path
    team_clone: Path
    relay_clone: Path
    vault_data: Path  # the folder holding VAULT_DATA_FILES
    origin_url: str
    refspec: str

    def vault_file(self, name: str) -> Path:
        if name not in VAULT_DATA_FILES:
            raise LayoutError(f"{name} is not a vault data file of the layout")
        return self.vault_data / name


def _repair(key: str, **values: object) -> str:
    """A row of the recovery table (install/recovery.py, a module of the standard library only, like this)."""
    from install import recovery

    return recovery.repair(key, **values)


def root(environ: Mapping[str, str]) -> Path:
    """The installed root of this login: USERPROFILE (HOME off Windows), then .portable-ai-brain\\vault."""
    name = "USERPROFILE" if os.name == "nt" else "HOME"
    home = environ.get(name)
    if not home or not os.path.isabs(home):
        raise LayoutError(f"{name} is not set to an absolute folder. {_repair('no-sign-in-folder')}")
    return Path(home).joinpath(*ROOT_PARTS)


_sign_in_root = root  # spawn and tool_path take a parameter named root


def interpreter(folder: str | os.PathLike, *, windowless: bool = False) -> Path:
    """The interpreter of a private Python folder: python.exe (pythonw.exe when windowless) on Windows;
    bin/python3.13 on macOS, where windowless is ignored (the LaunchAgent has no console)."""
    if os.name == "nt":
        return Path(folder) / ("pythonw.exe" if windowless else "python.exe")
    return Path(folder).joinpath(*MAC_BINARY)


def python_flags() -> tuple[str, ...]:
    """The flags every start of the private Python carries: -I -B on Windows (python313._pth keeps site out there),
    -I -S -B elsewhere (no .pth runs before the manifest is checked)."""
    return PYTHON_FLAGS if os.name == "nt" else POSIX_FLAGS


def installed(root_folder: str | os.PathLike) -> bool:
    return (Path(root_folder) / CURRENT).exists()


def vault_lives(root_folder: str | os.PathLike) -> bool:
    """Review round 8, AA3: the Vault lives in this root: current.json exists, or migration.json holds `launched` (an
    unreadable journal reads as not launched). For the readers of the layout alone (portable_vault.installed_layout,
    secret_store.store_ops.installed_layout, install.tools.admit), which then refuse instead of opening an old place
    when the layout cannot be given; never for installed() or first.py, whose branches stay on current.json."""
    if installed(root_folder):
        return True
    from install import migrate

    data = migrate.journal(Path(root_folder))
    return data is not None and "launched" in data["steps"]


def relaunch_problem(root_folder: str | os.PathLike) -> str:
    """Round 8, AA3: the refusal of a reader on a root where vault_lives but no current.json exists and the layout
    cannot be given: the row first.py prints there, current-json-absent with the exact file when versions\\ holds a
    whole copy, else layout-unproven (first.py from the checkout, which writes config\\layout.json again: Z1's path)."""
    from install import first, migrate

    folder = Path(root_folder)
    content = first.current_json_to_write(folder)
    row = _repair("current-json-absent", root=folder, content=content) if content is not None else _repair("layout-unproven")
    return (f"{folder / CURRENT} is absent while {folder / migrate.JOURNAL} holds `launched`: the Vault lives in {folder}, "
            f"and no old place is opened in its stead. {row}")


def json_text(file: str | os.PathLike) -> str:
    """Review round 9, BB2: the text of a JSON file the owner may write by hand (migration.json): UTF-8 with or without a
    byte-order mark, or UTF-16 with one, as Windows PowerShell 5.1's `>` and Out-File write it; OSError when it cannot be
    read, UnicodeDecodeError (a ValueError) when it is none of these."""
    raw = Path(file).read_bytes()
    return raw.decode("utf-16") if raw[:2] in (b"\xff\xfe", b"\xfe\xff") else raw.decode("utf-8-sig")


def relaunch_refusal(root_folder: str | os.PathLike) -> str | None:
    """Review round 9, BB1: relaunch_problem when the Vault lives in root_folder but current.json is absent, though
    config\\layout.json can be read (the usual case after current-json-no-copy's del); None otherwise. For
    portable_vault.guard_checkout, whose installed_command would name a start.py and a Python that are not there."""
    return relaunch_problem(root_folder) if not installed(root_folder) and vault_lives(root_folder) else None


def url_problem(url: object) -> str | None:
    """Why url is not a plain https, ssh or (for tests) file address; None when it is."""
    if not isinstance(url, str) or not url or url != url.strip() or any(ord(c) < 32 for c in url):
        return "the origin URL is empty or holds a control character"
    if re.match(r"^[A-Za-z][A-Za-z0-9+.-]*::", url) or url.startswith("-"):
        return f"the origin URL {url} names a transport helper or an option"
    if url.startswith(("https://", "ssh://", "file://")) or _SCP.match(url):
        return None
    return f"the origin URL {url} is not https, ssh or file"


def check_url(url: str) -> str:
    """The URL when it is a plain https, ssh or (for tests) file address; LayoutError otherwise."""
    problem = url_problem(url)
    if problem is not None:
        raise LayoutError(f"{problem}. {_repair('origin-url-bad')}")
    return url


def _inside_problem(root_folder: Path, value: object, key: str) -> tuple[Path | None, str | None]:
    """(the path, None) when value is an absolute path inside root_folder; (None, why) otherwise."""
    if not isinstance(value, str) or not os.path.isabs(value):
        return None, f"{key} is not an absolute path"
    path = Path(os.path.normpath(value))
    base = os.path.normcase(os.path.normpath(str(root_folder)))
    if os.path.normcase(str(path)) == base or not os.path.normcase(str(path)).startswith(base + os.sep):
        return None, f"{key} is outside the installed root"
    return path, None


def _inside(root_folder: Path, value: object, key: str) -> Path:
    path, problem = _inside_problem(root_folder, value, key)
    if path is None:
        raise LayoutError(f"{root_folder / LAYOUT}: {problem}, so the layout is not written")
    return path


def _wrong(folder: Path, file: Path, problem: str) -> LayoutError:
    """A layout.json that cannot be read or is wrong: once installed the layout-unproven row (LayoutError); before an
    install (no current.json) NotInstalled, as if the file were absent (review round 7, Z7): a crashed move's file is
    followed by no reader until the switch, and the first install's self-check, tools and fetch then reach the row
    layout-before-data, whose step removes it, instead of looping on layout-unproven."""
    if not installed(folder):
        return NotInstalled(f"{file}: {problem}, and no copy is installed at {folder}: run scripts/install/first.py from the "
                            "checkout, which refuses with the row that removes the file")
    return LayoutError(f"{file}: {problem}. {_repair('layout-unproven')}")


def paths(root: str | os.PathLike) -> Paths:
    """The layout of the installed root; NotInstalled before an install (no current.json: a layout.json there is
    followed when it can be read and is as if absent when it cannot, _wrong), LayoutError once installed and
    layout.json is absent or wrong (the layout-unproven row: first.py writes it again from a typed URL)."""
    folder = Path(root)
    file = folder / LAYOUT
    if not file.exists():
        if not installed(folder):
            raise NotInstalled(f"no installed copy at {folder}: run scripts/install/first.py from the checkout")
        raise LayoutError(f"{file} is missing although {folder / CURRENT} exists. {_repair('layout-unproven')}")
    try:
        data = json.loads(file.read_text("utf-8"))
    except (OSError, ValueError) as exc:
        raise _wrong(folder, file, f"it cannot be read ({exc})") from None
    problem = None if isinstance(data, dict) else "it is not an object"
    if problem is None and data.get("refspec") != REFSPEC:
        problem = f"refspec is not {REFSPEC}"
    problem = problem or url_problem(data.get("origin_url"))
    places: dict[str, Path] = {}
    for key in (*CLONE_KEYS, "vault_data"):
        if problem is not None:
            break
        path, problem = _inside_problem(folder, data.get(key), key)
        if path is not None:
            places[key] = path
    if problem is not None:
        raise _wrong(folder, file, problem)
    return Paths(root=folder, config=folder / "config", mirror=folder / MIRROR, origin_url=data["origin_url"],
                 refspec=REFSPEC, **places)


def write(root: str | os.PathLike, origin_url: str, *, personal_clone: str | os.PathLike | None = None,
          team_clone: str | os.PathLike | None = None, relay_clone: str | os.PathLike | None = None,
          vault_data: str | os.PathLike | None = None) -> Path:
    """Write config\\layout.json (the migration's step); clone and data paths default to clones\\<name>
    and data\\ in the root. Replaced atomically; returns the file."""
    folder = Path(root)
    values = {"origin_url": check_url(origin_url), "refspec": REFSPEC,
              "personal_clone": str(personal_clone or folder / "clones" / "brain-secrets"),
              "team_clone": str(team_clone or folder / "clones" / "brain-team-secrets"),
              "relay_clone": str(relay_clone or folder / "clones" / "brain-team-relay"),
              "vault_data": str(vault_data or folder / "data")}
    for key in (*CLONE_KEYS, "vault_data"):
        _inside(folder, values[key], key)
    file = folder / LAYOUT
    file.parent.mkdir(parents=True, exist_ok=True)
    temporary = file.with_name(file.name + ".tmp")
    temporary.write_text(json.dumps(dict(sorted(values.items())), indent=2) + "\n", "utf-8", newline="\n")
    os.replace(temporary, file)
    return file


# -- C16, R1: the one way Mac code starts a process ---------------------------------------------------------------
def _tool_line(root_folder: str | os.PathLike | None) -> tuple[str | None, str | None]:
    """(the one line of <root>/runtime/tool-path, None); (None, the line to log) when HOME names no root (W3) or an
    installed copy has no tool path yet (check --fix has not run); (None, None) without an installed copy."""
    try:
        folder = _sign_in_root(os.environ) if root_folder is None else Path(root_folder)
    except LayoutError:
        return None, ("spawn: no tool path (HOME is not set to an absolute folder); using the caller's PATH; run "
                      "brain-vault check --fix")
    try:
        lines = (folder / TOOL_PATH).read_text("utf-8").splitlines()
    except (OSError, ValueError):
        lines = []
    line = lines[0].strip() if lines else ""
    if line:
        return line, None
    if installed(folder):
        return None, f"spawn: no tool path at {folder}; using the caller's PATH; run brain-vault check --fix"
    return None, None


def tool_path(root: str | os.PathLike | None = None) -> str:
    """The PATH of the tools' folders: the one line of <root>/runtime/tool-path (root None: the installed root of
    this sign-in), else DEFAULT_PATH. Written only by tools.record_tool_path (first.py and check --fix)."""
    line, _problem = _tool_line(root)
    return line or DEFAULT_PATH


def installed_copy(root: str | os.PathLike | None = None) -> bool:
    """Whether an installed copy lives at root (None: the root of this sign-in): current.json or runtime/tool-path
    there. False when HOME names no root (W3): checkout mode, as on a Mac without the copy."""
    try:
        folder = _sign_in_root(os.environ) if root is None else Path(root)
    except LayoutError:
        return False
    return installed(folder) or (folder / TOOL_PATH).is_file()


def child_environment(source: Mapping[str, str] | None = None) -> dict[str, str]:
    """The safe base (R1): HOME, TMPDIR, LANG, LC_ALL and LC_CTYPE from source (default os.environ, read now),
    PATH = DEFAULT_PATH, and the proxy variables, CREDENTIAL_WHEELHOUSE and GH_TOKEN when source has them (W5)."""
    source = os.environ if source is None else source
    env = {name: source[name] for name in BASE_VARIABLES if source.get(name)}
    env["PATH"] = DEFAULT_PATH
    env.update({name: source[name] for name in PASSED_VARIABLES if source.get(name)})
    return env


def _scrubbed(name: str) -> bool:
    return name not in SCRUBBED_KEPT and name.upper().startswith(SCRUBBED_PREFIXES)


def _environment(program: str, declared: dict[str, Any]) -> dict[str, str]:
    """The child's whole environment: the base (or env_replace), PATH by the one precedence rule (W2), the names
    declared, the scrubbed names dropped and named in one log line (V1; never a raise)."""
    source = os.environ if declared["source"] is None else declared["source"]
    tools, replace, dropped = declared["tools"], declared["env_replace"], []

    def kept(mapping: Mapping[str, str] | None) -> dict[str, str]:
        found = {}
        for name, value in (mapping or {}).items():
            if not declared["allow_scrubbed"] and _scrubbed(str(name)):
                dropped.append(str(name))
            else:
                found[str(name)] = str(value)
        return found
    line, problem = _tool_line(declared["root"]) if tools else (None, None)
    if problem:
        _log.warning(problem)
    if replace is not None:
        env = kept(replace)
        if line:
            env["PATH"] = f"{line}:{env['PATH']}" if env.get("PATH") else line
    else:
        env = child_environment(source)
        if tools:
            # an installed copy without runtime/tool-path gets the safe base, never the caller's PATH (review 2.4.0, 5)
            env["PATH"] = line or (DEFAULT_PATH if declared["root"] else source.get("PATH") or DEFAULT_PATH)
            if source.get("SSH_AUTH_SOCK"):
                env["SSH_AUTH_SOCK"] = source["SSH_AUTH_SOCK"]  # V7: an SSH remote with keys in the macOS agent
        streams = (declared["stdin"], declared["stdout"], declared["stderr"])
        if streams == (None, None, None) and not declared["capture_output"] and source.get("TERM"):
            env["TERM"] = source["TERM"]  # a terminal child
    env.update(kept(declared["env_add"]))
    if dropped:
        _log.warning("spawn dropped %s for %s", ", ".join(dropped), program)
    return env


def _reset_signals() -> None:
    """In the child before exec: nothing blocked, the default handler for each signal the parent may have changed
    (P3). Python code after fork in a process with threads (review 2.4.0, 4): it calls only signal, and a child that
    hangs here is ended by its caller's time limit (the unlock child's UNLOCK_SECONDS)."""
    signal.pthread_sigmask(signal.SIG_SETMASK, set())
    for name in RESET_SIGNALS:
        signal.signal(getattr(signal, name), signal.SIG_DFL)


def _spawn(argv: list[str], **declared: Any) -> subprocess.CompletedProcess | subprocess.Popen:
    """spawn's work, behind the seam SPAWN: the environment, then subprocess with an argument list, close_fds,
    the signal reset and the caller's streams; subprocess's own return and exceptions."""
    if isinstance(argv, (str, bytes)) or not argv:
        raise TypeError("spawn takes an argument list, never a string")
    argv = [os.fspath(item) for item in argv]
    options = {"env": _environment(str(argv[0]), declared), "cwd": declared["cwd"], "stdin": declared["stdin"],
               "stdout": declared["stdout"], "stderr": declared["stderr"], "text": declared["text"],
               "close_fds": True, "preexec_fn": _reset_signals, "start_new_session": declared["new_session"]}
    if declared["wait"]:
        return subprocess.run(argv, input=declared["input"], capture_output=declared["capture_output"],
                              timeout=declared["timeout"], check=declared["check"], **options)
    if declared["capture_output"]:
        options["stdout"] = options["stderr"] = subprocess.PIPE
    return subprocess.Popen(argv, **options)


SPAWN = _spawn  # the one seam a test replaces; spawn() delegates to it with every argument


def spawn(argv: list[str], *, tools: bool, env_add: Mapping[str, str] | None = None,
          env_replace: Mapping[str, str] | None = None, allow_scrubbed: bool = False, stdin: Any = None,
          stdout: Any = None, stderr: Any = None, capture_output: bool = False, cwd: str | os.PathLike | None = None,
          new_session: bool = True, input: bytes | str | None = None, text: bool = False, check: bool = False,
          timeout: float | None = None, root: str | os.PathLike | None = None, wait: bool = True,
          source: Mapping[str, str] | None = None, creationflags: int | None = None,
          ) -> subprocess.CompletedProcess | subprocess.Popen:
    """Start argv the one way Mac code does (R1): the safe base plus the caller's declaration, nothing else. env_add:
    entries laid over the base; env_replace: a whole environment the caller built, used instead of the base with its
    own PATH; both filtered (allow_scrubbed keeps the scrubbed names: the person's own command only). tools=True: the
    tool path prepended to whatever PATH the environment has. stdin, stdout, stderr, capture_output, input, text,
    check and timeout as subprocess.run takes them (None inherits); new_session: a session of its own (a terminal
    child passes False). wait=True returns a CompletedProcess, wait=False the Popen. creationflags is ignored."""
    del creationflags  # accepted for a Windows caller's options and ignored off Windows
    if isinstance(argv, (str, bytes)):
        raise TypeError("spawn takes an argument list, never a string")
    return SPAWN(list(argv), tools=tools, env_add=env_add, env_replace=env_replace, allow_scrubbed=allow_scrubbed,
                 stdin=stdin, stdout=stdout, stderr=stderr, capture_output=capture_output, cwd=cwd,
                 new_session=new_session, input=input, text=text, check=check, timeout=timeout, root=root, wait=wait,
                 source=source)
