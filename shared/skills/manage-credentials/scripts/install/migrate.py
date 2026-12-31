"""The migration move (design credential-admin-stage-4.md 5, steps 2 to 4; decision 8; R2-4, M-A, M-F).

first.py calls it once step 1 has built and confirmed the first installed copy, under install.lock:

  move(plan(...)), before the switch (the old layout keeps working): the steps shown (every old clone, its
  remote and its new place under clones\\, typed yes), checked (inside the fence the running agent's own locks
  make, the caller's check of the old clones), config (secret-store.json into config\\ without the clone
  keys), personal, team, relay (each new clone built by the store itself, SecretRepo.clone_or_open and the
  store's verified pull, the relay by team_relay.document.pull; heads compared, checkpoint read back), data
  (install.layout.VAULT_DATA_FILES copied into data\\ from the old vault folder, the folder of
  PORTABLE_VAULT_PATH when first.py was given one (review round 4, W2), compared by SHA-256 under the new
  vault's lock; both sides recorded, a rerun applying resync_data's rule) and layout (config\\layout.json, the
  last step, since readers follow it from then on). The caller makes the switch (switch.apply).

  finish(...), after the switch: resynced (the owner quits the old tray; under the fence again what its agent
  wrote since the fenced copy is carried over, a file changed on both sides refusing until the rerun says which
  to keep; the new clones pulled, each old head an ancestor of the new, the caller's check again), retired
  (store_ops.retire_checkout_config), autostart (switch.AUTOSTART), launched (recorded before the tray starts:
  a rerun never resyncs after it) and restarted (the agent's state file, start.py cli vaultctl.py status). The
  tray steps (stop_tray, start_tray, restart_tray and their helpers) are install/tray_steps.py's since review
  round 5 (X12) and are reached through this module as before.

Every step is recorded in migration.json in the root before the next begins, so a crash anywhere is resumed
by running first.py again. Before `layout` is recorded, a clone whose step is recorded is opened and pulled
again, one whose step is not is removed and built again, and places that differ from the record drop it
(review round 3, U1). The clones built are recorded too (built, written as [] by begin and read as [] when the
key is missing), before their step is, so clone-absent reads them and never names an old clone without a commit
(round 6, Y4; round 7, Z3). Once the journal holds `launched` the move is over: first.py plans, checks and moves
nothing and calls finish alone (round 7, Z1). Once `layout` is recorded the new places are live: a rerun whose
clones or vault folder differ from the record refuses with the final row move-places-differ and drops, copies
and removes nothing, and the record keeps its brain_root and configuration file for `retired` (round 4, W1).
With no journal at all, data\\ holding files or clones\\ holding a clone refuses a first install with
layout-before-data before anything is built (first_install_guard; round 7, Z1), since the move would remove
the clones and overwrite the vault. After the switch only what is left of finish runs. Nothing is ever removed
from the old places (the closing lines name them). The refusals the repair install reaches (begin, stop_tray,
start_tray) take their text from the recovery table (round 4, V10). The tray and the status check started from
the root get this environment without PORTABLE_VAULT_PATH, which an installed copy refuses (U4). No secret is
shown or written here.
"""
from __future__ import annotations

import contextlib
import datetime
import hashlib
import json
import os
import re
import shutil
import stat
import time
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Callable, Iterable, Iterator

# The tray steps of the finish and the repair install (review round 5, X12): one module, these names as before.
from install.tray_steps import (QUIT_SECONDS, RESTART_SECONDS, VAULT_PATH_VARIABLE, agent_running,  # noqa: F401
                                cli_status, launch_tray, restart_tray, singleton_holder, start_tray, stop_tray,
                                tray_row)
# The refusals before a move overwrites the root's places (review round 9: moved out, SMART-RULE-0041), as before.
from install.move_guards import (LAUNCHED_JOURNAL, first_install_guard, journal_state, replace_guard,  # noqa: F401
                                 retired_source, retired_source_guard)

JOURNAL = "migration.json"
BEFORE = ("shown", "checked", "config", "personal", "team", "relay", "data", "layout")
AFTER = ("switched", "resynced", "retired", "autostart", "launched", "restarted")
ABSENT = "absent"  # recorded in old_hashes and new_hashes for a data file the data step did not find
VAULT_LOCK = "credentials.vault.lock"  # portable_vault's own lock, beside credentials.vault
CLONE_STEPS = {"personal": "personal_clone", "relay": "relay_clone", "team": "team_clone"}
CLONE_FOLDERS = {"personal_clone": "brain-secrets", "relay_clone": "brain-team-relay",
                 "team_clone": "brain-team-secrets"}
STORE_KEYS = ("checkpoint_dir", "computer", "enabled", "person", "personal_repo_url", "recovery_package_dir",
              "team_repo_url")  # copied from the old configuration; the layout names the clones
FENCE_SECONDS = 60.0
KEEP_DAYS = 7
VAULT_FOLDER = Path("memory") / "projects" / "credential-management" / "data"
LIVE_PLACES = ("personal_clone", "relay_clone", "team_clone", "vault_data")  # live in the root once `layout` is done


class Refused(Exception):
    """The move stops; problems holds one line per problem with its repair. The old layout still works."""

    def __init__(self, problems: Iterable[str]) -> None:
        self.problems = [str(line) for line in problems]
        super().__init__("\n".join(self.problems))


def _repair(key: str, **values: Any) -> str:
    """A row of the recovery table (install/recovery.py with start.RECOVERY; review round 4, V10)."""
    from install import recovery

    return recovery.repair(key, **values)


class Conflict(Refused):
    """A data file changed on both sides since the fenced copy; names says which (the rerun asks)."""

    def __init__(self, problems: Iterable[str], names: Iterable[str]) -> None:
        super().__init__(problems)
        self.names = sorted(names)


@dataclass
class Plan:
    """Where everything is now (old) and where it goes (new), with each clone's remote URL."""

    root: Path
    brain_root: Path
    origin_url: str
    old: dict[str, Path]  # config, personal_clone, team_clone, relay_clone, vault_data
    new: dict[str, Path]  # personal_clone, team_clone, relay_clone, vault_data
    urls: dict[str, str] = field(default_factory=dict)  # clone key -> its remote, for each old clone
    config: dict[str, Any] = field(default_factory=dict)  # the old secret-store.json


# -- the journal ------------------------------------------------------------------------------------------
def journal_places(file: Path) -> dict[str, Path]:
    """The old places a pending migration recorded in migration.json (migrate.begin writes them before
    anything moves): a rerun after `retired` reads the configuration retired to {"enabled": true}, whose
    defaults are not the clones that moved (review round 2, L11). The root and the file are proved before
    this reads them; each path must be an absolute string, or the run refuses (first.py's, moved here in
    stage 3)."""
    repair = _repair("journal-places-bad")
    try:
        data = json.loads(file.read_text("utf-8"))
    except (OSError, ValueError):
        raise Refused([f"{file}: it cannot be read as JSON. {repair}"]) from None
    old = data.get("old") if isinstance(data, dict) else None
    if not isinstance(old, dict):
        raise Refused([f"{file}: it records no old places. {repair}"])
    places = {}
    for key in ("config", *sorted(CLONE_FOLDERS)):
        value = old.get(key)
        if not isinstance(value, str) or not os.path.isabs(value):
            raise Refused([f"{file}: old.{key} is not an absolute path. {repair}"])
        places[key] = Path(value)
    return places


def journal(root: Path) -> dict | None:
    """migration.json as a dict holding a list of steps; None when it is absent, does not parse or is not one. Review
    round 9, BB2: read as layout.json_text reads, so a file written by hand in Windows PowerShell 5.1 counts."""
    from install import layout

    try:
        data = json.loads(layout.json_text(Path(root) / JOURNAL))
    except (OSError, ValueError):
        return None
    return data if isinstance(data, dict) and isinstance(data.get("steps"), list) else None


def _write(root: Path, data: dict) -> None:
    target = Path(root) / JOURNAL
    temporary = target.with_name(target.name + ".tmp")
    temporary.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n", "utf-8", newline="\n")
    os.replace(temporary, target)


def pending(root: Path) -> bool:
    """A migration began here and did not finish (first.py resumes it)."""
    data = journal(root)
    return data is not None and not data.get("finished")


def done(root: Path, step: str) -> bool:
    data = journal(root)
    return data is not None and step in data["steps"]


def record(root: Path, step: str, **values: Any) -> None:
    data = journal(root) or {"steps": []}
    if step not in data["steps"]:
        data["steps"].append(step)
    data.update(values)
    _write(root, data)


def note(root: Path, **values: Any) -> None:
    """Values written to the journal without a step (a refusal the rerun must know about)."""
    data = journal(root) or {"steps": []}
    data.update(values)
    _write(root, data)


RECORDED_DATA = ("data", "data_conflict", "new_hashes", "old_hashes")  # dropped with the steps (review round 3, L4)


def _key(value: Any) -> str:
    return os.path.normcase(os.path.abspath(value)) if isinstance(value, str) and value else ""


def _same_places(recorded: Any, places: dict[str, str]) -> bool:
    return isinstance(recorded, dict) and all(_key(recorded.get(name)) == _key(places.get(name))
                                              for name in set(recorded) | set(places))


def differing_places(recorded: Any, places: dict[str, str]) -> dict[str, tuple[str, str]]:
    """Review round 4, W1: of LIVE_PLACES those configured now that are not the recorded ones, {name: (now,
    recorded)}. The configuration file and brain_root are not compared (another checkout changes those alone)."""
    if not isinstance(recorded, dict):
        return {}
    return {name: (places.get(name, ""), str(recorded.get(name) or "")) for name in LIVE_PLACES
            if _key(recorded.get(name)) != _key(places.get(name))}


def check_places(plan_: Plan) -> None:
    """Review round 4, W1, and round 5, X6: once `layout` is recorded the new places are live, so a clone or vault
    folder configured now that differs from the record refuses with move-places-differ and nothing is dropped,
    copied or removed. first.py calls this before the Python copy, the fetch and the build; begin calls it again."""
    data = journal(plan_.root)
    if data is None or "layout" not in data["steps"]:
        return
    places = {key: str(path) for key, path in sorted(plan_.old.items())}
    differing = differing_places(data.get("old"), places)
    if differing:
        now = "; ".join(f"{name} is {now_} (recorded {then})" for name, (now_, then) in sorted(differing.items()))
        recorded = "; ".join(f"{name} {then}" for name, (now_, then) in sorted(differing.items()))
        raise Refused([f"{Path(plan_.root) / JOURNAL} records config\\layout.json as written, and the places "
                       f"configured now differ from those it recorded: {now}. "
                       f"{_repair('move-places-differ', places=recorded)}"])


def held_places(root: Path) -> list[str]:
    """Review round 6, Y5: what a rerun of the move would overwrite in a root not yet switched to: data\\ when it holds
    files (named) and clones\\ when it holds a clone (named); [] when both are empty or absent."""
    held = []
    data_folder = Path(root) / "data"
    files = sorted(item.name for item in data_folder.iterdir() if item.is_file()) if data_folder.is_dir() else []
    if files:
        held.append(f"data\\ ({', '.join(files)})")
    clones = Path(root) / "clones"
    names = sorted(item.name for item in clones.iterdir() if item.is_dir()) if clones.is_dir() else []
    if names:
        held.append(f"clones\\ ({', '.join(names)})")
    return held


def held_values(held: list[str]) -> dict[str, str]:
    """The {kept} and {back} of the layout-before-data row for the places held_places names: copy out what is wanted
    and empty them first (review round 6, Y5), and afterwards quit the tray, copy the saved files back into the named
    folders, a saved clone replacing its folder whole, and start again (round 7, Z6); both empty when nothing is held."""
    if not held:
        return {"kept": "", "back": ""}
    return {"kept": f"copy what you want out of {' and '.join(held)} and empty them, then ",
            "back": "; then quit the Vault tray, copy the saved files back into the named folders (a saved clone replaces "
                    "its folder whole, never merged into the new one) and start again"}


def layout_recorded(plan_: Plan) -> None:
    """Review round 5, X7: a config\\layout.json a crash left between layout.write and record("layout") counts as the
    `layout` step recorded only when the journal holds `data` (every step before it is then done, and readers may
    follow the file); a layout.json in a root not yet switched to whose journal lacks `data` is the final row
    layout-before-data, and nothing is touched. Round 6, Y5: while data\\ holds files or clones\\ holds a clone, the
    refusal names them and the step is to copy out what is wanted and empty them first, since the rerun would
    overwrite them."""
    from install import layout

    file = Path(plan_.root) / layout.LAYOUT
    if not file.is_file() or done(plan_.root, "layout") or layout.installed(plan_.root):
        return
    if done(plan_.root, "data"):
        record(plan_.root, "layout")
        return
    held = held_places(plan_.root)
    holding = f", and {' and '.join(held)} hold files a rerun would overwrite" if held else ""
    raise Refused([f"{file} exists while {Path(plan_.root) / JOURNAL} does not record the vault data copied{holding}. "
                   f"{_repair('layout-before-data', path=file, **held_values(held))}"])


def begin(plan_: Plan, say: Callable[[str], None]) -> None:
    """Start the journal (or keep the one a crash left): the old and new places, for finish and the closing
    lines. Review round 3, L4 (U1): before `layout` the configuration's places decide; when they differ from the
    journal's, the recorded steps and hashes are dropped and the move starts again. Round 4, W1: once `layout` is
    recorded a clone or vault folder that differs refuses (move-places-differ, check_places) and the record stays
    whole. Round 7, Z3: a new journal holds built: [], and the drop sets it back to []."""
    check_places(plan_)
    data = journal(plan_.root) or {"steps": [], "started": _now(), "built": []}
    places = {key: str(path) for key, path in sorted(plan_.old.items())}
    if "layout" in data["steps"]:
        return
    if data.get("old") is not None and not _same_places(data["old"], places):
        data = {**{key: value for key, value in data.items() if key not in RECORDED_DATA}, "steps": [], "built": []}
        say(f"The old places differ from those a former run recorded in {Path(plan_.root) / JOURNAL}: its steps and "
            "data hashes are dropped, and the move starts again from the places configured now.")
    data.update(brain_root=str(plan_.brain_root), old=places,
                new={key: str(path) for key, path in sorted(plan_.new.items())})
    _write(plan_.root, data)


def _now() -> str:
    return datetime.datetime.now().astimezone().isoformat(timespec="seconds")


# -- the plan ---------------------------------------------------------------------------------------------
def _git(clone: Path, *args: str) -> tuple[int, str]:
    import child_process  # the admitted git once first.py has run start.admit_tools

    done_ = child_process.run(["git", "-C", str(clone), *args], capture_output=True,
                              stdin=child_process.DEVNULL, timeout=120)
    return done_.returncode, done_.stdout.decode("utf-8", "replace").strip()


def head(clone: Path) -> str | None:
    code, out = _git(clone, "rev-parse", "--verify", "--quiet", "HEAD^{commit}")
    return out if code == 0 and out else None


def remote(clone: Path) -> str | None:
    code, out = _git(clone, "remote", "get-url", "origin")
    return out if code == 0 and out else None


def ancestry(new: Path, old_head: str, new_head: str) -> str:
    """Run in the new clone (review round 1, C2): "ancestor" when old_head is in new_head's history, "diverged"
    when it is not, "unknown" when the new clone does not hold old_head (never pushed; git exits 128)."""
    code, _ = _git(new, "merge-base", "--is-ancestor", old_head, new_head)
    return "ancestor" if code == 0 else "diverged" if code == 1 else "unknown"


def head_problems(old: Path, new: Path, old_head: str, new_head: str | None) -> list[str]:
    """The old clone's head must be an ancestor of the new clone's; one line per problem, with its repair."""
    if not new_head:
        return [f"{new}: it has no commit. Repair: run first.py again"]
    state = ancestry(new, old_head, new_head)
    why = {"ancestor": None, "unknown": f"is not pushed ({new} does not hold it)",
           "diverged": f"is not in the history of {new} ({new_head[:12]}); the clones have diverged"}[state]
    return [] if why is None else [f"{old}: its head {old_head[:12]} {why}. Repair: git -C \"{old}\" push by hand, "
                                   "then run first.py again"]


def _owner_brain_root(brain_root: Path) -> Path | None:
    try:
        text = (brain_root / "memory" / "OWNER.md").read_text("utf-8")
    except OSError:
        return None
    match = re.search(r"^brain_root:\s*(\S.*?)\s*$", text, re.M)
    return Path(match.group(1).strip("'\"")) if match else None


def old_vault_folder(brain_root: Path) -> Path:
    """The 1.0.0 vault folder: this brain's, else (a session copy) the one under OWNER.md's brain_root."""
    owner_root = _owner_brain_root(brain_root)
    folders = [brain_root / VAULT_FOLDER] + ([owner_root / VAULT_FOLDER] if owner_root is not None else [])
    return next((folder for folder in folders if (folder / "credentials.vault").is_file()), folders[0])


def plan(root: Path, brain_root: Path, places: dict[str, Path], origin_url: str) -> Plan:
    """The move for this computer: places is first.old_places (config and the three clones, and vault_data when
    first.py was given PORTABLE_VAULT_PATH: round 4, W2; else old_vault_folder decides)."""
    root = Path(root)
    config: dict[str, Any] = {}
    if places["config"].is_file():
        try:
            config = json.loads(places["config"].read_text("utf-8"))
        except (OSError, ValueError):
            raise Refused([f"{places['config']}: it cannot be read as JSON. Repair: correct it"]) from None
        if not isinstance(config, dict):
            raise Refused([f"{places['config']}: it is not a JSON object. Repair: correct it"])
    old = {key: Path(places[key]) for key in (*CLONE_FOLDERS, "config")}
    old["vault_data"] = Path(places["vault_data"]) if places.get("vault_data") else old_vault_folder(brain_root)
    new = {key: root / "clones" / name for key, name in CLONE_FOLDERS.items()}
    new["vault_data"] = root / "data"
    urls = {}
    configured = {"personal_clone": config.get("personal_repo_url"), "team_clone": config.get("team_repo_url")}
    for key in CLONE_FOLDERS:
        if (old[key] / ".git").is_dir():
            url = configured.get(key) or remote(old[key])
            if not url:
                raise Refused([f"{old[key]}: it names no origin. Repair: set its remote, then run first.py again"])
            urls[key] = url
    return Plan(root=root, brain_root=Path(brain_root), origin_url=origin_url, old=old, new=new, urls=urls,
                config=config)


def shown_lines(plan_: Plan) -> list[str]:
    lines = ["Moving into the installed root (design credential-admin-stage-4.md 5, step 2):"]
    for key in sorted(plan_.urls):
        lines.append(f"  {CLONE_FOLDERS[key]}: a fresh clone of {plan_.urls[key]}")
        lines.append(f"    from {plan_.old[key]}")
        lines.append(f"    to   {plan_.new[key]}")
    if plan_.old["config"].is_file():
        lines.append(f"  secret-store.json: {plan_.old['config']} to {plan_.root / 'config'}")
    names = [name for name in _data_files() if (plan_.old["vault_data"] / name).is_file()]
    if names:
        lines.append(f"  vault data ({', '.join(names)}): {plan_.old['vault_data']} to {plan_.new['vault_data']}")
    lines.append("The Vault Agent is fenced while the clones are built: a request then waits, or is refused "
                 "and can be repeated. Nothing is removed from the old places.")
    return lines


def _data_files() -> tuple[str, ...]:
    from install.layout import VAULT_DATA_FILES

    return VAULT_DATA_FILES


# -- the fence --------------------------------------------------------------------------------------------
@contextlib.contextmanager
def fenced(old: dict[str, Path], *, seconds: float = FENCE_SECONDS) -> Iterator[None]:
    """Hold the locks the running agent's own writes take, for each old clone and the old vault (old is Plan.old)."""
    from secret_store import fileio
    from secret_store.errors import SecretStoreError
    from secret_store.repo import _LOCK_FILE, repo_lock
    from team_relay.document import LOCK as RELAY_LOCK

    busy = "the Vault Agent is busy with {0}. Repair: wait until it is idle, then run first.py again"
    with contextlib.ExitStack() as stack:
        for key, name in (("personal_clone", _LOCK_FILE), ("relay_clone", RELAY_LOCK), ("team_clone", _LOCK_FILE)):
            clone = old.get(key)
            if clone is None or not (clone / ".git").is_dir():
                continue
            try:
                stack.enter_context(repo_lock(clone / ".git" / name, timeout=seconds))
            except SecretStoreError:
                raise Refused([busy.format(clone)]) from None
        vault = old["vault_data"] / "credentials.vault" if "vault_data" in old else None
        if vault is not None and vault.is_file():
            stack.enter_context(fileio.locked(vault.with_name(VAULT_LOCK), seconds, lambda: Refused([busy.format(vault)])))
        yield


@contextlib.contextmanager
def data_fenced(new_vault_data: Path, *, seconds: float = FENCE_SECONDS) -> Iterator[None]:
    """Review round 2, M3: of the new places only the new vault's own lock, held around the data step."""
    from secret_store import fileio

    vault = Path(new_vault_data) / "credentials.vault"
    busy = f"the installed copy's Vault Agent is busy with {vault}. Repair: wait until it is idle, then run first.py again"
    with fileio.locked(vault.with_name(VAULT_LOCK), seconds, lambda: Refused([busy])):
        yield


# -- the steps --------------------------------------------------------------------------------------------
def _sha256(path: Path) -> str:
    digest = hashlib.sha256()
    with open(path, "rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def _remove(folder: Path) -> None:
    """A clone a crash left half built (git writes its packs read only)."""
    if folder.exists():
        shutil.rmtree(folder, onerror=lambda function, path, _info: (os.chmod(path, stat.S_IWRITE), function(path)))


def copy_config(plan_: Plan) -> Path | None:
    """secret-store.json into config\\, without the clone keys (the layout names the clones). Review round 9, BB3: never
    over a file there that holds another configuration (replace_guard refuses, naming both files)."""
    if not plan_.old["config"].is_file():
        return None
    target = plan_.root / "config" / "secret-store.json"
    values = {key: value for key, value in sorted(plan_.config.items()) if key not in CLONE_FOLDERS}
    replace_guard(plan_.root, plan_.old["config"], values)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_name(target.name + ".tmp")
    temporary.write_text(json.dumps(values, indent=2) + "\n", "utf-8", newline="\n")
    os.replace(temporary, target)
    return target


def store_values(config: dict[str, Any], new: dict[str, Path], key: str, url: str) -> dict[str, Any]:
    """The store's configuration for the new clone of key: the configured values and the new clones."""
    values = {name: config[name] for name in STORE_KEYS if config.get(name) is not None}
    values.setdefault("enabled", True)  # as store_ops.load_config reads a configuration file
    values.update(personal_clone=new["personal_clone"], team_clone=new["team_clone"])
    values["personal_repo_url" if key == "personal_clone" else "team_repo_url"] = url
    return values


def store_overrides(plan_: Plan, key: str) -> dict[str, Any]:
    """The store's configuration for building the new clone of key: the old values and the new clones."""
    return store_values(plan_.config, plan_.new, key, plan_.urls[key])


def open_store(kind: str, overrides: dict[str, Any]) -> tuple[str | None, str | None]:
    """The store's own clone_or_open and verified pull into the new clone; (its head, the commit its checkpoint
    reads back at)."""
    from secret_store.store import SecretStore
    from secret_store.store_ops import checkpoint_commit
    from secret_store.team import TeamStore

    store = (TeamStore if kind == "team" else SecretStore)(use_config_file=False, **overrides).open()
    saved = store._load_checkpoint()
    return store.repo.head(), (checkpoint_commit(store.repo, saved) if saved is not None else None)


def open_relay(clone: Path, url: str) -> str | None:
    """clone_or_open, then the relay's own pull (exactly what GitHub holds); its head."""
    from secret_store.repo import SecretRepo
    from team_relay import document

    SecretRepo(clone, url).clone_or_open()
    document.pull(clone)
    return head(clone)


def build_clone(plan_: Plan, step: str, *, opener: Callable[[str, dict], tuple], relay: Callable[[Path, str], Any],
                say: Callable[[str], None]) -> None:
    """One new clone: rebuilt unless its step is recorded, then verified against the old one."""
    key = CLONE_STEPS[step]
    old, new = plan_.old[key], plan_.new[key]
    if key not in plan_.urls:
        return
    old_head = head(old)
    if old_head is None:
        say(f"  {CLONE_FOLDERS[key]}: the old clone has no commit; nothing to move")
        return
    if not done(plan_.root, step):
        _remove(new)
    from secret_store.errors import SecretStoreError

    started = time.monotonic()
    try:
        if step == "relay":
            new_head, checkpoint = relay(new, plan_.urls[key]), old_head
        else:
            if not plan_.config.get("enabled", True) or not plan_.config.get("person"):
                raise Refused([f"{old}: the store is off or names no person in {plan_.old['config']}, so its clone "
                               "cannot be verified. Repair: correct secret-store.json, then run first.py again"])
            new_head, checkpoint = opener(step, store_overrides(plan_, key))
    except SecretStoreError as exc:
        raise Refused([f"{new}: the clone of {plan_.urls[key]} could not be built and verified: {exc}. The old "
                       "layout is unchanged. Repair: run first.py again"]) from None
    problems = head_problems(old, new, old_head, new_head)  # C2: origin ahead of the old clone is accepted
    accepted = (new_head, old_head) if step == "relay" else (new_head,)  # L9: only the relay's checkpoint is the old head
    if not problems and checkpoint not in accepted:
        problems.append(f"{new}: the store's checkpoint does not read back at its head. Repair: run first.py again")
    if problems:
        raise Refused(problems)
    # Review round 6, Y4: the clones built are recorded before the step is, so clone-absent reads what was built and
    # never names an old clone without a commit (nothing was built for it).
    note(plan_.root, built=sorted(set((journal(plan_.root) or {}).get("built") or []) | {key}))
    say(f"  {CLONE_FOLDERS[key]}: built and verified at {new_head[:12]} ({time.monotonic() - started:.0f} s)")


def copy_data(source: Path, target: Path) -> list[str]:
    """The legacy vault data into data\\ (the first data step), each file compared by SHA-256 (_carry); the
    names copied."""
    copied = []
    for name in _data_files():
        if (source / name).is_file():
            _carry(source, target, name)
            copied.append(name)
    return copied


def data_hashes(folder: Path) -> dict[str, str]:
    """The SHA-256 of each file of VAULT_DATA_FILES in folder, ABSENT for one that is not there."""
    return {name: _sha256(folder / name) if (folder / name).is_file() else ABSENT for name in _data_files()}


def _carry(old: Path, new: Path, name: str) -> None:
    """One data file, old over new, replaced atomically and compared."""
    new.mkdir(parents=True, exist_ok=True)
    temporary = new / (name + ".tmp")
    shutil.copyfile(old / name, temporary)
    os.replace(temporary, new / name)
    if _sha256(old / name) != _sha256(new / name):
        raise Refused([f"{new / name}: the copy differs from {old / name}. Repair: run first.py again"])


def resync_data(old: Path, new: Path, old_hashes: dict[str, str], new_hashes: dict[str, str], *,
                ask: Callable[[str], str], asked: bool) -> dict[str, str]:
    """Review round 1, C1, and round 2, M4: what the old agent wrote after the last data step is carried into
    new, each file of VAULT_DATA_FILES against the two-sided record of that step: the two sides equal, or only
    the new side changed, nothing is done; only the old side changed, old is copied over new (an old file that
    no longer exists is removed from new, only while the old folder exists); both changed, the refusal names
    both files, and the rerun (asked) asks which to keep, typed old or new. {name: carried | removed | kept}."""
    actions: dict[str, str] = {}
    if not old.is_dir():
        return actions  # the old folder is unreachable: nothing to compare, and nothing is removed
    current_old, current_new = data_hashes(old), data_hashes(new)
    problems, conflicts = [], []
    for name in _data_files():
        now_old, now_new = current_old[name], current_new[name]
        if now_old == now_new or now_old == old_hashes.get(name, ABSENT):
            continue  # in step, or only the new copy moved on: the new copy stands
        if now_new != new_hashes.get(name, ABSENT):  # both sides changed since the record
            if not asked:
                problems.append(f"{old / name} and {new / name} both changed since the move. Repair: run first.py "
                                "again and type old or new to say which to keep")
                conflicts.append(name)
                continue
            answer = ask(f"{name}: type old to keep {old / name}, or new to keep {new / name}: ").strip().lower()
            if answer == "new":
                actions[name] = "kept"
                continue
            if answer != "old":
                problems.append(f"{name}: neither old nor new was typed. Repair: run first.py again")
                continue
            if now_old == ABSENT:
                problems.append(f"{name}: the old folder no longer holds it. Repair: run first.py again and type new")
                continue
        if now_old == ABSENT:
            (new / name).unlink()
            actions[name] = "removed"
        else:
            _carry(old, new, name)
            actions[name] = "carried"
    if conflicts:
        raise Conflict(problems, conflicts)
    if problems:
        raise Refused(problems)
    return actions


def sync_data(root: Path, old: Path, new: Path, *, ask: Callable[[str], str], say: Callable[[str], None],
              seconds: float) -> dict[str, str]:
    """The data step, under the new vault lock: the first time the copy (copy_data); after that (a rerun of the
    move, the resync of finish) resync_data's rule against the two-sided record. Both sides and the names copied
    are written by note straight after, inside the lock (review round 2, M3 and M4). The actions, {} for the copy."""
    data = journal(root) or {}
    with data_fenced(new, seconds=seconds):
        if "old_hashes" in data and "new_hashes" in data:
            try:
                actions = resync_data(old, new, data["old_hashes"], data["new_hashes"], ask=ask,
                                      asked=bool(data.get("data_conflict")))
            except Conflict as conflict:
                note(root, data_conflict=conflict.names)  # the rerun asks which side to keep
                raise
            copied = sorted(set(data.get("data") or []) | {name for name, action in actions.items() if action == "carried"})
        else:
            actions, copied = {}, copy_data(old, new)
        old_hashes = data_hashes(old) if old.is_dir() else data.get("old_hashes") or data_hashes(old)
        note(root, data=copied, old_hashes=old_hashes, new_hashes=data_hashes(new), data_conflict=[])
    for name, action in sorted(actions.items()):
        say(f"  {name}: {action}")
    return actions


def move(plan_: Plan, *, agreed: bool = False, check: Callable[[], list[str]], ask: Callable[[str], str] = input,
         say: Callable[[str], None] = print, opener: Callable[[str, dict], tuple] = open_store,
         relay: Callable[[Path, str], Any] = open_relay, seconds: float = FENCE_SECONDS) -> None:
    """Steps shown to layout (before the switch). Refused leaves the old layout working. Never run once the journal
    holds `launched` (first.py calls finish alone then; review round 7, Z1)."""
    from install import layout

    layout_recorded(plan_)
    begin(plan_, say)
    for line in shown_lines(plan_):
        say(line)
    if not agreed and ask("Type yes to move them: ").strip().lower() != "yes":
        raise Refused(["nothing was moved. Repair: run first.py again when ready"])
    record(plan_.root, "shown")
    with fenced(plan_.old, seconds=seconds):
        problems = check()
        if problems:
            raise Refused(problems)
        record(plan_.root, "checked")
        if not done(plan_.root, "layout"):  # review round 3, L5: a live config\ is not overwritten by a rerun
            copy_config(plan_)
        record(plan_.root, "config")
        for step in ("personal", "team", "relay"):
            build_clone(plan_, step, opener=opener, relay=relay, say=say)
            record(plan_.root, step)
        sync_data(plan_.root, plan_.old["vault_data"], plan_.new["vault_data"], ask=ask, say=say, seconds=seconds)
        record(plan_.root, "data")
    layout.write(plan_.root, plan_.origin_url, **{key: plan_.new[key] for key in (*CLONE_FOLDERS, "vault_data")})
    record(plan_.root, "layout")


# -- after the switch (the tray steps: install/tray_steps.py) --------------------------------------------------
def pull_clones(root: Path, say: Callable[[str], None]) -> None:
    """Each new clone pulled again before the ancestor check of finish: the store clones by the store's own
    verified pull (configured by config\\secret-store.json and the layout), the relay by its own."""
    from install import layout
    from team_relay import document

    places = layout.paths(root)
    config_file = root / "config" / "secret-store.json"
    config = json.loads(config_file.read_text("utf-8")) if config_file.is_file() else {}
    new = {key: getattr(places, key) for key in CLONE_FOLDERS}
    for key in sorted(CLONE_FOLDERS):
        clone = new[key]
        if not (clone / ".git").is_dir():
            continue
        if key == "relay_clone":
            document.pull(clone)
        else:
            url = config.get("personal_repo_url" if key == "personal_clone" else "team_repo_url") or remote(clone)
            if not url:
                raise Refused([f"{clone}: it names no origin. Repair: set its remote, then run first.py again"])
            open_store("team" if key == "team_clone" else "personal", store_values(config, new, key, url))
        say(f"  {CLONE_FOLDERS[key]}: pulled")


def resync(root: Path, old: dict[str, Path], new: dict[str, Path], *, check: Callable[[], list[str]],
           pull: Callable[[Path, Callable[[str], None]], None], say: Callable[[str], None], ask: Callable[[str], str],
           seconds: float) -> None:
    """Step resynced, under the fence taken again: sync_data, then the pull of the new clones, the ancestor
    check of each old head and the caller's check of the old clones, in that order (review round 2, M5)."""
    from secret_store.errors import SecretStoreError

    with fenced(old, seconds=seconds):
        sync_data(root, old["vault_data"], new["vault_data"], ask=ask, say=say, seconds=seconds)
        try:
            pull(root, say)
        except SecretStoreError as exc:
            raise Refused([f"the new clones could not be pulled: {exc}. Repair: run first.py again"]) from None
        problems = []
        for key in sorted(CLONE_FOLDERS):
            old_clone, new_clone = old.get(key), new.get(key)
            if old_clone is None or new_clone is None or not (old_clone / ".git").is_dir():
                continue
            old_head = head(old_clone)
            if old_head is not None:
                problems += head_problems(old_clone, new_clone, old_head, head(new_clone))
        if problems:
            raise Refused(problems)
        problems = check()
        if problems:
            raise Refused(problems)
    record(root, "resynced")


def finish(root: Path, *, check: Callable[[], list[str]], say: Callable[[str], None] = print,
           ask: Callable[[str], str] = input, stop: Callable[..., None] | None = None,
           pull: Callable[[Path, Callable[[str], None]], None] = pull_clones,
           restart: Callable[..., str] = restart_tray, seconds: float = FENCE_SECONDS, again: bool = False) -> None:
    """Steps resynced, retired, autostart, launched and restarted, each once; then the closing lines. check is
    the caller's check of the old clones, run again after the old agent quit. stop is this module's stop_tray
    unless given, looked up when finish runs, so a stand-in set on the module reaches it (review round 7, Z8).
    again (round 6, Y1; round 7, Z1): a first install made over a journal that holds `launched` (current.json was
    deleted and first.py run again) rewrites the autostart and starts the tray again although both steps are
    recorded: the switch of a first install skips the autostart, and a newer checkout Python would leave the
    shortcut on a Python folder that is gone. Round 9, BB4: with again, a journal that records no `data` (the one
    layout-before-data's finished variant has written by hand) records what data\\ holds, so data-absent can fire."""
    from install import switch
    from secret_store.store_ops import retire_checkout_config

    root = Path(root)
    data = journal(root) or {}
    old = {key: Path(value) for key, value in (data.get("old") or {}).items()}
    new = {key: Path(value) for key, value in (data.get("new") or {}).items()}
    for key, name in CLONE_FOLDERS.items():
        new.setdefault(key, root / "clones" / name)
    new.setdefault("vault_data", root / "data")
    if again and "data" not in data:
        note(root, data=sorted(name for name in _data_files() if (new["vault_data"] / name).is_file()))
    record(root, "switched")
    if not done(root, "launched"):  # never after: the new agent's writes would be undone
        (stop or stop_tray)(root, say=say, ask=ask)
        resync(root, old, new, check=check, pull=pull, say=say, ask=ask, seconds=seconds)
    if not done(root, "retired"):
        if old.get("config") and old["config"].is_file() and data.get("brain_root"):
            retire_checkout_config(data["brain_root"])
        record(root, "retired")
    if again or not done(root, "autostart"):
        try:
            switch.AUTOSTART(root, switch.current_name(root, required=True))
        except switch.SwitchError as exc:
            raise Refused([f"{exc}. The copy is installed; run first.py again to finish"]) from None
        record(root, "autostart")
    if again or not done(root, "restarted"):
        record(root, "launched")  # before the launch: a crash between the two must not resync on the rerun
        line = restart(root, say=say, ask=ask)
        record(root, "restarted", status=line)
        say(f"start.py cli vaultctl.py status: {line}")
    record(root, "finished", finished=_now())
    for line in closing_lines(old, (journal(root) or {}).get("data") or []):
        say(line)


def closing_lines(old: dict[str, Path], copied: Iterable[str] = (), today: datetime.date | None = None,
                  variable_set: bool | None = None) -> list[str]:
    """Design 5 step 5, and the old places the owner may delete after a week: the old clones and each vault data
    file copied (never the folder, which may hold other files). While PORTABLE_VAULT_PATH is set (variable_set, by
    default read from this process), the reminder to remove it is said again here, with the PowerShell line that
    removes a user-level variable, since closing the terminal does not (review round 5, X5). Off Windows (stage 3,
    C11) the same lines in their POSIX form: unset, and the shell profile files the variable is set in."""
    from install import fresh, recovery

    after = (today or datetime.date.today()) + datetime.timedelta(days=KEEP_DAYS)
    windows = os.name == "nt"
    lines = ["The Vault Agent, the tray and the admin page now run only from the installed copy.",
             "C:\\dev may be opened to CodexSandboxUsers and Authenticated Users again without reaching a key; "
             "this script changed nothing on C:\\dev's access lists." if windows else
             "The checkout may be opened to other accounts again without reaching a key; this script changed nothing "
             "of the checkout's modes."]
    if old and all(path.parent.name == fresh.NOTHING for path in old.values()):
        lines = lines[:1]  # install/fresh.py: a person with no earlier vault has nothing to open again or to delete
    if variable_set if variable_set is not None else bool(os.environ.get(VAULT_PATH_VARIABLE)):
        lines.append(f"{VAULT_PATH_VARIABLE} is still set; the installed copy refuses it. Remove it for this terminal "
                     f"(Remove-Item Env:{VAULT_PATH_VARIABLE}) and for your sign-in: {recovery.REMOVE_VAULT_VARIABLE}"
                     if windows else f"{VAULT_PATH_VARIABLE} is still set; the installed copy refuses it. Remove it for "
                     f"this terminal (unset {VAULT_PATH_VARIABLE}) and for your sign-in: "
                     f"{recovery.REMOVE_VAULT_VARIABLE_POSIX}")
    kept = [old[key] for key in sorted(CLONE_FOLDERS) if key in old and old[key].exists()]
    if "vault_data" in old:
        kept += [old["vault_data"] / name for name in sorted(copied) if (old["vault_data"] / name).exists()]
    if kept:
        lines.append(f"The old places stay as they were; delete them yourself after {after.isoformat()}:")
        lines += [f"  {path}" for path in kept]
    return lines
