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
once installed, origin-url-bad for a URL typed or given, no-sign-in-folder for a missing USERPROFILE.

Standard library only; nothing here holds a secret.
"""
from __future__ import annotations

import json
import os
import re
from dataclasses import dataclass
from pathlib import Path
from typing import Mapping

ROOT_PARTS = (".portable-ai-brain", "vault")
REFSPEC = "+refs/heads/*:refs/remotes/origin/*"
LAYOUT = Path("config") / "layout.json"
CURRENT = "current.json"
MIRROR = Path("mirror") / "brain.git"
VAULT_DATA_FILES = ("credentials.vault", "credentials.vault.migrated.json", "token-relay-computer-id",
                    "token-relay.json")
CLONE_KEYS = ("personal_clone", "relay_clone", "team_clone")
_SCP = re.compile(r"^[A-Za-z0-9._-]+@[A-Za-z0-9.-]+:[A-Za-z0-9._/~-]+$")  # git@github.com:owner/repo.git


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
    home = environ.get("USERPROFILE") if os.name == "nt" else environ.get("HOME")
    if not home or not os.path.isabs(home):
        raise LayoutError(f"USERPROFILE is not set to an absolute folder. {_repair('no-sign-in-folder')}")
    return Path(home).joinpath(*ROOT_PARTS)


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
