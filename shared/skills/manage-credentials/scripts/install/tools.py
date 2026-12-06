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
    problems = proof.prove([path for tool in tools.values() for path in (Path(tool), Path(tool).parent)])
    if problems:
        raise refused(problems)
    exec_path = start._exec_path(tools["git"], tools)
    if exec_path is None:
        raise refused([f"{tools['git']}: it does not name its exec path"])
    problems = proof.prove([Path(exec_path)])
    if problems:
        raise refused(problems)
    runtime = root / start.RUNTIME
    runtime.mkdir(exist_ok=True)
    checked = []
    try:
        env = gitconfig.write(runtime, tools, source=environ)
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
    problems = proof.prove([runtime, runtime / "gitconfig", runtime / "ssh_config", runtime / "hooks"])
    if problems:
        raise refused(problems)
    import child_process

    gh_env = gitconfig.gh_environment(tools, environ)
    child_process.admit(tools, {"git": env, "gh": gh_env, "ssh": env})
    return {"checked": checked, "exec_path": exec_path, "gh_environment": gh_env, "git_environment": env,
            "runtime": runtime, "tools": tools}
