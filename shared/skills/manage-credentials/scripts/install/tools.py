"""Admitting the tools every entry of the installed copy may start (design credential-admin-stage-4.md 2
step 8, packet 4B; moved out of start.py in review round 4, L13, which keeps start.py under 800 lines).

admit(root, start) proves git, gh and ssh, their folders and Git's exec path, writes the admitted
configuration into root\\runtime (only when it differs), checks the mirror (bare) and every clone, and
admits the tools to child_process, so no entry starts git or gh by a bare name. The dict returned:
tools, git_environment, gh_environment, runtime, exec_path, checked. start.Refused with every problem
otherwise, each followed by the tools-failing row of the recovery table (never a go-back: going back
repairs no tool). `start` is the module of the running start.py, passed in as rollback.py receives it:
the root's start.py runs as __main__ and cannot be imported by name, and its _exec_path is the one a
test replaces. Callers reach this through start.admit_tools, as before.

Off Windows (stage 3, card C2 and C5, H1, H2, N10): the tools, their folders and Git's exec path are proved with
the admin-group rule (trust_admin_group=True: a Homebrew folder is group-writable by admin), while runtime/ and
what it holds, runtime/tool-path included, are proved strictly. record_tool_path(root, tools) writes
runtime/tool-path, the PATH a launchd tray and every Mac child start with; only first.py and brain-vault check
--fix call it, never an ordinary start, so a terminal's PATH never reaches the login item.

This file is not a boot module: it is imported after the version folder is verified, from inside it.
"""
from __future__ import annotations

import os
from pathlib import Path
from types import ModuleType


def admit(root: str | os.PathLike, start: ModuleType, *, environ: dict[str, str] | None = None,
          tools: dict[str, str] | None = None) -> dict:
    """The tool proof, gitconfig.write, check_clone over the mirror and the clones, child_process.admit."""
    from admin_page import gitconfig, proof
    from install import layout, recovery

    root = Path(root)
    tools_row = recovery.repair("tools-failing", start)

    def refused(problems: list[str]) -> Exception:  # the tools' refusal carries its own row (never a go-back)
        return start.Refused([*problems, tools_row], state=False)
    try:
        tools = dict(tools) if tools is not None else gitconfig.resolve_tools(
            (environ if environ is not None else os.environ).get("PATH"))
    except gitconfig.Refused as exc:
        raise refused([str(exc)]) from None
    admin = {} if os.name == "nt" else {"trust_admin_group": True}  # H1: off Windows only, as first.main passes it
    problems = proof.prove([path for tool in tools.values() for path in (Path(tool), Path(tool).parent)], **admin)
    if problems:
        raise refused(problems)
    found = start._exec_path(tools["git"], tools)
    if found is None:
        raise refused([f"{tools['git']}: it does not name its exec path"])
    try:  # 2.5.2: Homebrew's git names it through a link (opt/git): the real folder is proved, and git runs from it
        exec_path, holders = gitconfig.follow("git exec path", found)
    except gitconfig.Refused as exc:
        raise refused([str(exc)]) from None
    problems = proof.prove([Path(exec_path), *(Path(folder) for folder in holders)], **admin)
    if problems:
        raise refused(problems)
    runtime = root / start.RUNTIME
    runtime.mkdir(exist_ok=True)
    checked = []
    try:
        env = gitconfig.write(runtime, tools, source=environ)
        if exec_path != found:
            env["GIT_EXEC_PATH"] = exec_path
        if (root / layout.MIRROR / "HEAD").is_file():
            gitconfig.check_clone(root / layout.MIRROR, tools["git"], env, bare=True)
            checked.append(root / layout.MIRROR)
        try:
            places = layout.paths(root)
            clones = [places.personal_clone, places.team_clone, places.relay_clone]
        except layout.NotInstalled:
            if layout.vault_lives(root):  # round 8, AA3: launched without current.json: its own row, no clone skipped
                raise start.Refused([layout.relaunch_problem(root)], state=False) from None
            clones = []
        for clone in clones:
            if (clone / ".git").is_dir():
                gitconfig.check_clone(clone, tools["git"], env)
                checked.append(clone)
    except (gitconfig.Refused, layout.LayoutError) as exc:
        raise refused([str(exc)]) from None
    recorded = runtime / "tool-path"  # N10: proved with runtime, strictly, once first.py or check --fix wrote it
    problems = proof.prove([runtime, runtime / "gitconfig", runtime / "ssh_config", runtime / "hooks",
                            *([recorded] if os.path.lexists(recorded) else [])])
    if problems:
        raise refused(problems)
    import child_process

    gh_env = gitconfig.gh_environment(tools, environ)
    child_process.admit(tools, {"git": env, "gh": gh_env, "ssh": env})
    return {"checked": checked, "exec_path": exec_path, "gh_environment": gh_env, "git_environment": env,
            "runtime": runtime, "tools": tools}


def record_tool_path(root: str | os.PathLike, tools: dict[str, str]) -> Path | None:
    """Off Windows: write <root>/runtime/tool-path, one line: the real folders of git, gh and ssh, then the real
    folders holding each link met on the way to them (when PATH resolves to these very tools), then DEFAULT_PATH,
    each once, joined by ':'; atomically and only when the content differs. Called by first.py after the tools are
    admitted and by brain-vault check --fix (N10), never by an ordinary start. None on Windows (nothing written)."""
    if os.name == "nt":
        return None
    from admin_page import gitconfig
    from install import layout

    folders: list[str] = []
    for name in gitconfig.TOOLS:
        if tools.get(name):
            folders.append(os.path.dirname(os.fspath(tools[name])))
    try:
        folders += gitconfig.link_folders({name: path for name, path in tools.items() if path})
    except Exception:  # noqa: BLE001 - PATH finds other tools, or none: no link folder is added
        pass
    folders += layout.DEFAULT_PATH.split(":")
    line = ":".join(dict.fromkeys(folder for folder in folders if folder)) + "\n"
    file = Path(root) / layout.TOOL_PATH
    try:
        if file.read_text("utf-8") == line:
            return file
    except (OSError, ValueError):
        pass
    file.parent.mkdir(parents=True, exist_ok=True)
    temporary = file.with_name(file.name + ".tmp")
    temporary.write_text(line, "utf-8", newline="\n")
    os.replace(temporary, file)
    return file
