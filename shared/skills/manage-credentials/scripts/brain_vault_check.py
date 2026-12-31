"""brain-vault check [--fix]: what this computer has and lacks (plan credential-one-command-join-stage1-plan.md 1-3).

One line per item, "name: yes" or "name: no. <one sentence>", or "name: cannot be read: <reason>" when a store or a
clone cannot be read (never "no": that would invite the wrong repair). With --fix, each item that is "no" and has a
fix is repaired, then every item is read again. Exit 0 when every item is yes, 1 when any is not, 2 when the
configuration cannot be read.

No secret is read into the output: the relay key is loaded only to compare its public text with relay.json, and
the lines carry names, paths, versions and yes or no. The connectors' Python (design section 10, finding 7, as far
as stage 1 goes) is only the installed copy's interpreter, the file the launcher runs (switch.python_of; stage 1
review, finding 2): never a program found on the PATH and never a path a program prints. It runs only as an argument
list with -I, and --fix installs into it nothing but the locked packages it lacks, by hash. Without an installed
copy, or when that file is missing, the item is no and --fix runs no pip. A Python on the PATH is reported
as information only, labelled as not checked by the vault, with the command the person can run themselves.

On macOS (stage 3, card C12): the Python is <root>/python/<v>/bin/python3.13; the launcher items are "Launcher
current", "Launcher on PATH" (/usr/local/bin/brain-vault a symbolic link to <root>/brain-vault; --fix links it when
that folder exists and is writable, else the item says the one line to run by hand, CHK01: check never runs sudo)
and "Login item current" (the LaunchAgent plist against autostart_mac.text; --fix rewrites it through
switch.AUTOSTART). --fix first admits the tools again and records runtime/tool-path (tools.record_tool_path, the one
caller besides first.py). The Windows registry (the user's Path) is read and written only on Windows."""

from __future__ import annotations

import json
import os
import platform
import shlex
import sys
import tempfile
from dataclasses import dataclass
from pathlib import Path
from typing import Callable, Mapping

sys.path.insert(0, str(Path(__file__).resolve().parent))

import child_process  # noqa: E402

NO_STORE = "Run brain-vault add-computer on a computer already in your store, then brain-vault join here."
NOT_ADMITTED = "Ask an administrator for brain-vault add-computer (own) or relay-admit --waiting {login}/{computer}."
PROBE = "import sys; print('%d.%d.%d' % sys.version_info[:3])"  # the version only: no path is adopted from it
NO_INSTALLED = ("This computer has no installed copy of the Vault, whose Python is the only one brain-vault check "
                "installs into; install the Vault (on macOS, use the information line below), then run brain-vault "
                "check again.")
NO_INTERPRETER = ("{python} is missing or does not answer; reinstall the Vault from its setup, then run brain-vault "
                  "check again.")
PATH_INFO = "Python on the PATH (information only, not checked by the vault)"
MISSING = ("import json, sys\nfrom importlib import metadata\nmissing = []\nfor name in sys.argv[1:]:\n"
           "    try:\n        metadata.version(name)\n    except metadata.PackageNotFoundError:\n"
           "        missing.append(name)\nprint(json.dumps(missing))")
PIP = ["-m", "pip", "install", "--require-hashes", "--no-deps", "--only-binary=:all:", "--disable-pip-version-check"]


class ConfigurationError(Exception):
    """The store's configuration cannot be read: exit 2."""


@dataclass
class Item:
    name: str
    ok: bool | None  # None: cannot be read
    sentence: str = ""
    fix: Callable[[], None] | None = None
    info: bool = False  # an information line: never yes or no, never counted, never fixed

    def line(self) -> str:
        if self.info:
            return f"{self.name}: {self.sentence}"
        if self.ok is None:
            return f"{self.name}: cannot be read: {self.sentence}"
        word = "yes" if self.ok else "no"
        return f"{self.name}: {word}" + (f". {self.sentence}" if self.sentence else "")


class FixFailed(Exception):
    """A fix that did not work; its message is one sentence without a value."""


# ---------------------------------------------------------------- seams (a test replaces these)

def _run(args: list[str]) -> tuple[int, str, str]:
    done = child_process.run(args, capture_output=True)
    return (done.returncode, done.stdout.decode("utf-8", "replace") if isinstance(done.stdout, bytes) else done.stdout or "",
            done.stderr.decode("utf-8", "replace") if isinstance(done.stderr, bytes) else done.stderr or "")


def _setup(root: Path, environ: Mapping[str, str]):
    import setup_store

    return setup_store.Setup(root, say=lambda _text: None, installed=setup_store._installed_root(environ=environ))


def _relay_public(person: str, computer: str) -> str:
    """The public text of this computer's relay key; the private key never leaves this function."""
    from team_relay import keys

    return keys.public_text(keys.load(person, computer))


def _admitted(clone: Path, person: str, computer: str, public: str, policy) -> bool:
    from team_relay import join

    return join.admitted(clone, person, computer, public, policy)


def _clone(repository: str, clone: Path) -> None:
    from team_relay import join

    join._clone(join.relay_repository(repository), clone)


def _repository_of(url: str) -> str:
    import team_github

    return team_github.repository_of(url)


def _user_path() -> tuple[str, int]:
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment") as key:
        try:
            value, kind = winreg.QueryValueEx(key, "Path")
        except FileNotFoundError:
            return "", winreg.REG_EXPAND_SZ
    return str(value), kind


def _set_user_path(value: str, kind: int) -> None:
    import winreg

    with winreg.OpenKey(winreg.HKEY_CURRENT_USER, "Environment", 0, winreg.KEY_SET_VALUE) as key:
        winreg.SetValueEx(key, "Path", 0, kind, value)


# ---------------------------------------------------------------- the items

def _lock() -> Path:
    """This computer's lock: a Mac's own by its chip (2.5.5; it read Windows' before, and could never say yes)."""
    from install import deps

    if sys.platform != "darwin":
        return deps.LOCK
    return deps.SKILL / deps.lock_name(sys.platform, platform.machine())


def _version(command: list[str]) -> str | None:
    code, out, _err = _run([*command, "-I", "-c", PROBE])
    lines = out.strip().splitlines()
    return lines[0] if code == 0 and len(lines) == 1 and lines[0].count(".") == 2 else None


def _installed_python(installed: Path | None) -> Path | None:
    """The installed copy's python.exe (bin/python3.13 on macOS, card C1), the file the launcher runs (setup_store.installed_command); None without
    an installed copy or when current.json or the version's MANIFEST.json names none."""
    if installed is None:
        return None
    from install import layout, switch

    try:
        return layout.interpreter(switch.python_of(installed, switch.current_name(installed, required=True)))
    except switch.SwitchError:
        return None


def _python_item(installed: Path | None) -> tuple[Item, list[str] | None]:
    name = "Python for the connectors"
    python = _installed_python(installed)
    if python is None:
        return Item(name, False, NO_INSTALLED), None
    version = _version([str(python)]) if python.is_file() else None
    if version is None:
        return Item(name, False, NO_INTERPRETER.format(python=python)), None
    return Item(name, True, f"{python}, {version}"), [str(python)]


def _path_info() -> Item:
    """A fixed sentence, no path and no program started (review round 2, finding 2): connectors started with
    another Python need the locked packages there; the pip command is for the person to run themselves."""
    return Item(PATH_INFO, True, "Connectors started with another Python need the locked packages there. To give "
                f"that Python the packages yourself, run: PYTHON -m pip install --require-hashes --no-deps -r "
                f"{_lock().name} (PYTHON is that Python, {_lock().name} the lock file of the installed copy)", info=True)


def _lock_blocks(lock: Path) -> dict[str, str]:
    """name -> its lines of the lock file, the pinned line with its hash lines."""
    blocks: dict[str, list[str]] = {}
    current = None
    for line in lock.read_text("utf-8").splitlines():
        if line[:1].isalnum():
            current = line.split("==", 1)[0].strip().lower()
            blocks[current] = [line]
        elif current is not None and line.strip() and not line.lstrip().startswith("#"):
            blocks[current].append(line)
        else:
            current = None if not line.strip() or line.startswith("#") else current
    return {name: "\n".join(lines) for name, lines in blocks.items()}


def _install(python: str, missing: list[str], environ: Mapping[str, str]) -> None:
    from install import deps

    blocks = _lock_blocks(_lock())
    text = "\n".join(blocks[name] for name in missing) + "\n"
    with tempfile.TemporaryDirectory(prefix="brain-vault-check-") as folder:
        restricted = Path(folder) / "requirements.lock"
        restricted.write_text(text, "utf-8")
        code, _out, err = _run([python, "-I", *PIP, *deps.wheelhouse_arguments(dict(environ)), "-r", str(restricted)])
    if code != 0:
        raise FixFailed(f"pip could not install {', '.join(missing)}: {err.strip()[-600:]}")


def _packages_item(python: list[str] | None, environ: Mapping[str, str]) -> Item:
    name = "Packages the connectors need"
    if python is None:
        return Item(name, False, "There is no connectors' Python to check.")
    from install import deps

    names = sorted(deps.locked_names(_lock()))
    code, out, err = _run([*python, "-I", "-c", MISSING, *names])
    try:
        missing = json.loads(out.strip().splitlines()[-1]) if code == 0 else None
    except (ValueError, IndexError):
        missing = None
    if not isinstance(missing, list):
        return Item(name, None, f"{python[0]} could not list its packages ({err.strip()[-200:] or 'no answer'})")
    if not missing:
        return Item(name, True)
    return Item(name, False, f"{python[0]} lacks {', '.join(missing)}; brain-vault check --fix installs them by hash.",
                lambda: _install(python[0], missing, environ))


def _store_item(name: str, store) -> tuple[Item, object | None]:
    """yes when (person, computer) is in the store's policy; the opened store for the relay items."""
    from secret_store import SecretStoreError

    if not store.config.get("person") or not store.checkpoint_path.exists():
        return Item(name, False, NO_STORE), None
    try:
        opened = store.open()
    except SecretStoreError as error:
        return Item(name, None, str(error)), None
    if (store.config["person"], store.config["computer"]) in opened.policy.computers:
        return Item(name, True), opened
    return Item(name, False, NO_STORE), None


def _relay_items(setup, team, opened, url: str) -> list[Item]:
    from secret_store import SecretStoreError

    try:
        clone = Path(setup.relay_clone())
    except (SecretStoreError, OSError) as error:
        return [Item("Relay clone in the layout", None, str(error))]
    try:
        repository = _repository_of(url)
    except Exception as error:  # noqa: BLE001 - a malformed URL in the configuration
        return [Item("Relay clone in the layout", None, f"team_repo_url is not a repository address ({error})")]
    has_clone = (clone / ".git").is_dir()
    clone_item = (Item("Relay clone in the layout", True) if has_clone else
                  Item("Relay clone in the layout", False, f"{clone} is not cloned; brain-vault check --fix clones it.",
                       lambda: _clone(repository, clone)))
    person, computer = team.config["person"], team.config["computer"]
    sentence = NOT_ADMITTED.format(login=person, computer=computer)
    if opened is None:
        relay = Item("The relay knows this computer", False, sentence)
    elif not has_clone:
        relay = Item("The relay knows this computer", False, "The relay clone is missing; run brain-vault check --fix.")
    else:
        try:
            public = _relay_public(person, computer)
        except SecretStoreError:
            relay = Item("The relay knows this computer", False, sentence)
        else:
            relay = Item("The relay knows this computer", _admitted(clone, person, computer, public, opened.policy),
                         "")
            if not relay.ok:
                relay.sentence = sentence
    return [relay, clone_item]


def _on_path(root: Path, value: str) -> bool:
    wanted = os.path.normcase(os.path.normpath(str(root)))
    return any(os.path.normcase(os.path.normpath(os.path.expandvars(part.strip()))) == wanted
               for part in value.split(";") if part.strip())


def _append_path(root: Path) -> None:
    value, kind = _user_path()
    if not _on_path(root, value):
        _set_user_path(f"{value.rstrip(';')};{root}" if value.strip() else str(root), kind)


def _launcher_items(installed: Path) -> list[Item]:
    from install import launcher

    problem = launcher.stale(installed)
    current = (Item("Launcher current", True) if problem is None else
               Item("Launcher current", False, problem.rstrip(".") + "; brain-vault check --fix writes it.",
                    lambda: _write_launcher(installed)))
    if os.name != "nt":
        return [current, _link_item(installed), _login_item(installed)]
    try:
        value, _kind = _user_path()
    except OSError as error:
        return [current, Item("Root on PATH", None, f"the user's Path cannot be read ({error.strerror or error})")]
    path = (Item("Root on PATH", True) if _on_path(installed, value) else
            Item("Root on PATH", False, f"{installed} is not on your user Path; brain-vault check --fix adds it "
                 "(open a new terminal afterwards).", lambda: _append_path(installed)))
    return [current, path]


LINK_FOLDER = "/usr/local/bin"
LINK = LINK_FOLDER + "/brain-vault"
CHK01 = ('{link} is not a link to {target}; run: sudo mkdir -p {folder} && sudo ln -sf {target} {link}')


def _link_item(installed: Path) -> Item:
    """Launcher on PATH (macOS, C12): /usr/local/bin/brain-vault a symbolic link to <root>/brain-vault. --fix links
    it only when the folder exists and this user may write to it; otherwise CHK01's line (L8: a fresh Apple-silicon
    Mac has no /usr/local/bin), which the person runs: check never runs sudo nor mkdir."""
    from install import launcher

    name = "Launcher on PATH"
    target = str(installed / launcher.POSIX_NAME)
    try:
        linked = os.path.islink(LINK) and os.path.normpath(os.readlink(LINK)) == os.path.normpath(target)
    except OSError:
        linked = False
    if linked:
        return Item(name, True)
    if os.path.isdir(LINK_FOLDER) and os.access(LINK_FOLDER, os.W_OK):
        return Item(name, False, f"{LINK} is not a link to {target}; brain-vault check --fix links it.",
                    lambda: _link(target))
    return Item(name, False, CHK01.format(link=LINK, target=shlex.quote(str(target)), folder=LINK_FOLDER))


def _link(target: str) -> None:
    try:
        if os.path.islink(LINK):
            os.unlink(LINK)
        os.symlink(target, LINK)
    except OSError as error:
        raise FixFailed(f"{LINK} could not be linked ({error.strerror or error})") from None


def _login_item(installed: Path) -> Item:
    """Login item current (macOS, C12, H2): the LaunchAgent plist is the one the switch would write now
    (autostart_mac.text of the current version, its PATH the recorded tool path); --fix rewrites it through
    switch.AUTOSTART."""
    name = "Login item current"
    try:
        from install import autostart_mac, switch

        current = switch.current_name(installed, required=True)
        wanted = autostart_mac.text(installed, current)
        path = autostart_mac.plist_path()
    except Exception as error:  # noqa: BLE001 - the item cannot be read: never "no", which invites a repair
        return Item(name, None, f"the login item cannot be compared ({type(error).__name__}: {error})")
    try:
        held = path.read_bytes()
    except FileNotFoundError:
        held = None
    except OSError as error:
        return Item(name, None, f"{path} cannot be read ({error.strerror or error})")
    if held == wanted:
        return Item(name, True)
    why = "does not exist" if held is None else "names another Python, start.py or PATH than the current copy"
    return Item(name, False, f"{path} {why}; brain-vault check --fix writes it.",
                lambda: _rewrite_login_item(installed, current))


def _rewrite_login_item(installed: Path, current: str) -> None:
    from install import switch

    try:
        switch.AUTOSTART(installed, current)
    except (switch.SwitchError, OSError) as error:
        raise FixFailed(f"the login item could not be written ({error})") from None


def _refresh_tools(installed: Path) -> None:
    """macOS --fix (C12, H2, N10): admit git, gh and ssh again and record runtime/tool-path, which the launcher and
    the plist then carry. FixFailed with the refusal's lines."""
    from install import start, tools

    try:
        admitted = tools.admit(installed, start)
        tools.record_tool_path(installed, admitted["tools"])
    except start.Refused as refused:
        raise FixFailed("; ".join(str(line) for line in refused.problems)) from None
    except OSError as error:
        raise FixFailed(f"runtime/tool-path could not be written ({error})") from None


def _write_launcher(installed: Path) -> None:
    from install import launcher, switch

    try:
        launcher.write(installed)
    except (switch.SwitchError, OSError) as error:
        raise FixFailed(f"the launcher could not be written ({error})") from None


def items(root: str | os.PathLike, environ: Mapping[str, str]) -> list[Item]:
    """Every item of this computer, in the plan's order. ConfigurationError when the configuration cannot be read."""
    import setup_store
    from secret_store import SecretStoreError

    setup = _setup(Path(root), environ)
    python_item, python = _python_item(Path(setup.installed) if setup.installed is not None else None)
    found = [python_item, _packages_item(python, environ)]
    found.append(_path_info())
    try:
        url = setup.config().get("team_repo_url")
        personal, team = setup.stores(force_on=True)
    except (setup_store.SetupError, SecretStoreError, OSError, ValueError, KeyError) as error:
        raise ConfigurationError(str(error)) from None
    found.append(_store_item("Personal store", personal)[0])
    if url:
        team_item, opened = _store_item("Team store", team)
        found.append(team_item)
        found.extend(_relay_items(setup, team, opened, url))
    if setup.installed is not None:
        found.extend(_launcher_items(Path(setup.installed)))
    return found


def _installed(environ: Mapping[str, str]) -> Path | None:
    import setup_store

    return setup_store._installed_root(environ=environ)


def _root(environ: Mapping[str, str]) -> Path:
    import setup_store

    installed = setup_store._installed_root(environ=environ)
    return installed if installed is not None else setup_store._brain_root()


def main(words: list[str] | None = None, environ: Mapping[str, str] | None = None) -> int:
    words = list(sys.argv[1:] if words is None else words)
    if words not in ([], ["--fix"]):
        print("Usage: brain-vault check [--fix]", file=sys.stderr)
        return 2
    environ = os.environ if environ is None else environ
    try:
        root = _root(environ)
        installed = _installed(environ)
        if words == ["--fix"] and os.name != "nt" and installed is not None:
            try:
                _refresh_tools(installed)
            except FixFailed as error:
                print(f"Tools: fix failed: {error}")
        found = items(root, environ)
        if words == ["--fix"]:
            for item in found:
                if item.ok is False and item.fix is not None:
                    try:
                        item.fix()
                    except FixFailed as error:
                        print(f"{item.name}: fix failed: {error}")
                    except Exception as error:  # noqa: BLE001 - one item's repair never stops the others
                        print(f"{item.name}: fix failed: {type(error).__name__}: {error}")
            found = items(root, environ)
    except ConfigurationError as error:
        print(f"The configuration cannot be read: {error}", file=sys.stderr)
        return 2
    for item in found:
        print(item.line())
    return 0 if all(item.ok for item in found if not item.info) else 1


if __name__ == "__main__":
    raise SystemExit(main())
