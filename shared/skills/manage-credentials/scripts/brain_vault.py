"""brain-vault: the one short command of the credential skill (plan credential-one-command-join-stage1-plan.md 1).

  brain-vault check [--fix]       what this computer has and lacks
  brain-vault join [...]          this computer joins your store, the team's and the relay
  brain-vault add-computer        let your other computer in
  brain-vault invite --login L --template T    let a colleague in (administrator)
  brain-vault version             the skill's version
  brain-vault <script>.py [args]  one of start.py's cli commands, for example vault_credentials.py

With an installed copy (Windows, and macOS from 2.4.0), the checkout forwards every command to the installed copy's
start.py; inside the installed copy, and without one, the command runs here."""

from __future__ import annotations

import importlib
import os
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

VERBS = {"check": "brain_vault_check", "join": "brain_vault_join", "add-computer": "own_computer"}
NOT_BUILT = "{verb} is not built in this version."


def _forward(words: list[str], environ=None) -> int | None:
    """From a checkout with an installed copy (Windows; macOS from stage 3, card C9): run words through the installed
    start.py and return the child's exit code. None when the command runs here (inside the installed copy, or no
    installed copy)."""
    import portable_vault

    try:
        paths = portable_vault.installed_layout(environ)
    except portable_vault.CredentialError as error:
        print(error, file=sys.stderr)
        return 2
    if paths is None or portable_vault._inside(Path(__file__).resolve(), paths.root / "versions"):
        return None
    from install import launcher, layout, switch

    root = Path(paths.root)
    try:
        python = layout.interpreter(switch.python_of(root, switch.current_name(root, required=True)))
    except (switch.SwitchError, OSError) as error:
        print(error, file=sys.stderr)
        return 2
    start = root / "start.py"
    if not python.is_file() or not start.is_file():
        print(launcher.INCOMPLETE, file=sys.stderr)
        return 2
    return _run_in_console([str(python), *layout.python_flags(), str(start), "cli", "brain_vault.py", *words])


def _run_in_console(argv: list[str]) -> int:
    """Run argv and return its exit code, the child keeping this console: join and add-computer ask in the
    terminal, so the child inherits stdin, stdout, stderr and the console. Not child_process.run, which adds
    CREATE_NO_WINDOW for git and gh: an argument list, shell=False, no creationflags, no redirected stream.
    On macOS through layout.spawn (R1, Q3, V7): the tool path, the terminal's streams and session (new_session=False,
    so Ctrl-C and getpass reach the child), TERM and SSH_AUTH_SOCK when set, nothing captured."""
    if sys.platform == "darwin":
        from install import layout

        terminal = {name: os.environ[name] for name in ("TERM", "SSH_AUTH_SOCK") if os.environ.get(name)}
        return layout.spawn(argv, tools=True, new_session=False, env_add=terminal or None).returncode
    import subprocess

    return subprocess.run(argv, shell=False, check=False).returncode


def _usage() -> str:
    return (__doc__ or "").split("\n\n")[1]


def main(argv: list[str] | None = None) -> int:
    words = list(sys.argv[1:] if argv is None else argv)
    forwarded = _forward(words)
    if forwarded is not None:
        return forwarded
    if not words or words[0] in ("-h", "--help", "help"):
        print(_usage(), file=sys.stdout if words else sys.stderr)
        return 0 if words else 2
    verb, rest = words[0], words[1:]
    if verb == "version":
        import skill_version

        print(skill_version.identity("--verbose" in rest))
        return 0
    if verb in VERBS:
        try:
            module = importlib.import_module(VERBS[verb])
        except ModuleNotFoundError as error:
            if error.name != VERBS[verb]:
                raise
            print(NOT_BUILT.format(verb=verb), file=sys.stderr)
            return 2
        return module.main(rest)
    if verb == "invite":
        import brain_secrets

        return brain_secrets.main(words)
    from install import start

    if verb.removesuffix(".py") in start.CLI_COMMANDS and verb.removesuffix(".py") != "brain_vault":
        try:
            return start.run_entry("cli", words)
        except start.Refused as refused:
            print("\n".join(refused.problems), file=sys.stderr)
            return 2
    print(f"brain-vault does not know {verb}.\n{_usage()}", file=sys.stderr)
    return 2


if __name__ == "__main__":
    raise SystemExit(main())
