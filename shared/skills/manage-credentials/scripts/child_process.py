"""Start the children the skill itself needs (git, gh) without a console window (plan R23, rule 1).

The tray runs under pythonw, which has no console; Windows gives every console program it starts a
new console window of its own unless the child is created with CREATE_NO_WINDOW. run and popen call
subprocess.run and subprocess.Popen with the caller's creationflags combined with NO_WINDOW and change
nothing else: a child started from a console behaves as before. Standard library only; no credential
passes through this module. A command the person named (vaultctl.py run, vault_credentials.py run and
session) is not started here: it keeps its console.

The admitted tools (credential admin page, design credential-admin-page.md 1.5): command(name, args) is
the one resolver run and popen use. Until admit is called it returns the command as given, so every
caller behaves as before. Once the launcher has proved the tools and written the admitted Git and SSH
configuration, admit(tools, environments) names each tool's proved path and its environment: a bare
name among the tools becomes its proved path and the child gets that tool's environment in place of
any other; a bare name outside the tools is refused (NotAdmitted); an absolute path outside them (this
interpreter) is started as given.

On macOS (card C16, R1) run, popen and popen_detached hand every child to install.layout.spawn: the caller's
options under the same names (env= becomes env_replace, start_new_session= new_session, creationflags dropped,
anything else a TypeError before anything starts), an admitted tool's environment as env_replace, tools=True;
without an installed copy the caller's whole environment is env_replace, so a checkout behaves as before. Windows
and Linux keep the code below exactly."""
from __future__ import annotations

import os
import subprocess
import sys
from typing import Any, Mapping, Sequence

NO_WINDOW = subprocess.CREATE_NO_WINDOW if sys.platform == "win32" else 0
DEVNULL, STDOUT = subprocess.DEVNULL, subprocess.STDOUT  # for a caller that may not import subprocess


_admitted: dict[str, str] = {}  # tool name -> proved absolute path; empty: nothing admitted
_environments: dict[str, dict[str, str]] = {}  # tool name -> the whole environment of its children


class NotAdmitted(RuntimeError):
    """A bare command name that is not among the admitted tools, while tools are admitted."""

    code = "not-admitted"

    def __init__(self, name: str) -> None:
        super().__init__(f"{name} is not among the tools the launcher proved")
        self.name = name


def admit(tools: Mapping[str, str], environments: Mapping[str, Mapping[str, str]]) -> None:
    """From now on resolve each name in tools to its proved absolute path and give its children
    environments[name] (every tool needs one). admit({}, {}) withdraws the admission."""
    paths = {str(name): str(path) for name, path in tools.items()}
    for name, path in paths.items():
        if not name or os.sep in name or "/" in name or not os.path.isabs(path):
            raise ValueError(f"an admitted tool needs a bare name and an absolute path: {name}")
        if name not in environments:
            raise ValueError(f"no environment for the admitted tool {name}")
    chosen = {name: {str(k): str(v) for k, v in environments[name].items()} for name in paths}
    _admitted.clear()
    _environments.clear()
    _admitted.update(paths)
    _environments.update(chosen)


def admitted() -> dict[str, str]:
    """The admitted tools, name to proved path (a copy); empty when nothing is admitted."""
    return dict(_admitted)


def _tool(name: str) -> str | None:
    """The admitted tool name for a bare name or a proved path; None for an absolute path outside."""
    if name in _admitted:
        return name
    for tool, path in _admitted.items():
        if os.path.normcase(name) == os.path.normcase(path):
            return tool
    if os.path.isabs(name):
        return None
    raise NotAdmitted(name)


def command(name: str, args: Sequence[str] = ()) -> list[str]:
    """The argv that starts name with args: name itself until tools are admitted, then its proved path
    (NotAdmitted for a bare name outside them; an absolute path outside them as given)."""
    if not _admitted:
        return [name, *args]
    tool = _tool(name)
    return [_admitted[tool] if tool else name, *args]


_resolve = command  # run and popen take a parameter named command


def _prepared(argv: Any, options: dict[str, Any]) -> tuple[Any, dict[str, Any]]:
    options = {**options, "creationflags": options.get("creationflags", 0) | NO_WINDOW}
    if not _admitted or not isinstance(argv, (list, tuple)) or not argv or not isinstance(argv[0], str):
        return argv, options
    tool = _tool(argv[0])
    if tool is None:
        return argv, options
    options["env"] = dict(_environments[tool])
    return _resolve(argv[0], list(argv[1:])), options


# The options a caller may pass on macOS, each mapped one to one onto layout.spawn (R1, W1).
MAC_OPTIONS = frozenset({"capture_output", "check", "creationflags", "cwd", "env", "input", "start_new_session",
                         "stderr", "stdin", "stdout", "text", "timeout"})


def _on_mac() -> bool:
    return sys.platform == "darwin"  # read at call time (W4: macOS only)


def _spawned(command: Any, options: dict[str, Any], *, wait: bool, detached: bool = False) -> Any:
    """A child of run, popen or popen_detached on macOS through layout.spawn (R1): the admitted tool's environment
    as env_replace (today's substitution), else the caller's env=, else, without an installed copy, the caller's
    whole environment; tools=True; new_session from start_new_session (False unless asked; detached: True)."""
    unknown = sorted(set(options) - MAC_OPTIONS)
    if unknown:
        raise TypeError(f"child_process on macOS does not take {', '.join(unknown)}")
    from install import layout

    options = dict(options)
    options.pop("creationflags", None)
    env = options.pop("env", None)
    new_session = bool(options.pop("start_new_session", False)) or detached
    argv = list(command) if isinstance(command, (list, tuple)) else command
    replace = dict(env) if env is not None else None
    if _admitted and isinstance(argv, list) and argv and isinstance(argv[0], str):
        tool = _tool(argv[0])
        if tool is not None:
            replace = dict(_environments[tool])
            argv = _resolve(argv[0], argv[1:])
    if replace is None and not layout.installed_copy():
        replace = dict(os.environ)  # checkout mode: the caller's own environment, as today
    if detached:
        options.update(stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
    return layout.spawn(argv, tools=True, env_replace=replace, new_session=new_session, wait=wait, **options)


def run(command: Any, **options: Any) -> subprocess.CompletedProcess:
    """subprocess.run, with NO_WINDOW added to creationflags and an admitted tool resolved."""
    if _on_mac():
        return _spawned(command, options, wait=True)
    argv, options = _prepared(command, options)
    return subprocess.run(argv, **options)


def popen(command: Any, **options: Any) -> subprocess.Popen:
    """subprocess.Popen, with NO_WINDOW added to creationflags and an admitted tool resolved."""
    if _on_mac():
        return _spawned(command, options, wait=False)
    argv, options = _prepared(command, options)
    return subprocess.Popen(argv, **options)


def popen_detached(command: Any, **options: Any) -> subprocess.Popen:
    """A child that outlives this process (the tray restarting itself, agent_update.py): its own
    process group, no console, standard streams closed. The caller keeps the returned object."""
    if _on_mac():
        return _spawned(command, options, wait=False, detached=True)
    streams = {"stdin": subprocess.DEVNULL, "stdout": subprocess.DEVNULL, "stderr": subprocess.DEVNULL,
               "close_fds": True}
    if sys.platform == "win32":
        flags = subprocess.CREATE_NEW_PROCESS_GROUP | subprocess.DETACHED_PROCESS
        return subprocess.Popen(command, creationflags=flags, **streams, **options)
    return subprocess.Popen(command, start_new_session=True, **streams, **options)
