"""The inventory of the admin page (design credential-admin-page.md 1.2, 1.3 and 1.7; packet 1C).

  inventory.load(team, personal, clone, client, invited) -> dict
      what GET /api/state sends, shaped as schemas/inventory.json. team and personal are the team and
      personal stores (not yet opened, or None where this computer has none); clone is the
      brain-team-relay checkout (or None); client is the relay client (or None); invited is the list
      of logins invited and not joined, or a callable returning it (a GitHubError, or any failure,
      gives an empty list). Loaded on demand under LOCK: each call opens the stores, pulls the relay
      clone and runs document.verify(doc, policy) on the document before anything of it is shown.
  inventory.LOCK
      the one lock of a load; the server takes it around an assignment as well, so a load never
      resets the relay clone between a change's commit and its push (team_relay/page.py, Page.state)

Field names only, never a value: the inventory holds names, kinds, homes, field and sign-in names,
people, computers, states, codes and times. Static field names are read as `get-check` reads them
(the entry's record is opened and only its keys are kept); a sign-in's objects are never opened;
health comes from health.py. A home that cannot be loaded carries a registered code and the
terminal command to run instead, and the other homes load (1.7). No exception text is kept: a
failure becomes a code of codes.LOAD.

What Stage 1 does not claim (1.3): no last-refresh time (always "unknown"), no refresh health of a
sign-in another computer refreshes ("unknown"), no snapshot, publication or `served` label.

Orders (SMART-RULE-0027): credentials by name without regard to case, then by home in the order
personal, team, relay; people by login without regard to case, joined people before invited ones as
team_relay/assign.state lists them; groups, members, entries and field names by name without regard to
case; waiting requests by login, computer, home and id as the People screen lists them; unfinished
writes oldest first (a sequence); grant exposures by group and entry as grant-scan prints them.
"""

from __future__ import annotations

import re
import threading
import time
from pathlib import Path
from typing import Any, Callable

from . import codes, health
from .forms import command_line

LOCK = threading.RLock()

HOMES = ("personal", "team", "relay")
_NAME = re.compile(r"[A-Za-z0-9_-]{1,128}")
_FIELD = re.compile(r"[A-Za-z0-9_#-]{1,257}")
_REQUEST = re.compile(r"[0-9a-f]{16}")
_RELAY_STATE = re.compile(r"[a-z-]{1,40}")
_PROVIDER = re.compile(r"[A-Za-z0-9_.-]{1,64}")
_VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
_EXPOSURE_LIMIT = 300
_FOLDER_LIMIT = 1000

# Relay providers whose credential is a sign-in the relay refreshes (brain-relay: Provider.oauth is
# True for google-ads, google-workspace and highlevel); any other provider's credential is static.
OAUTH_PROVIDERS = frozenset({"google-ads", "google-workspace", "highlevel"})

# The terminal command a home that does not load shows instead (1.7): each opens that home and prints
# what the page cannot, with today's own messages.
HOME_COMMANDS = {"personal": ["status"], "team": ["unfinished", "--team"], "relay": ["relay-status"]}


def _fold(text: str) -> str:
    return text.lower()


def _names(values: Any) -> list[str]:
    """Distinct names matching the policy's name rule, by name without regard to case; anything else is
    left out (never shown, never echoed)."""
    return sorted({v for v in values or () if type(v) is str and _NAME.fullmatch(v)}, key=_fold)


def _load_code(error: BaseException) -> str:
    """The codes.LOAD code of a failure to load a store; the exception's text is never kept."""
    name = type(error).__name__
    if name in ("RefusedCommit", "RuleRefusal"):
        return "remote-refused"
    if name in ("RelayUnreachable",):
        return "relay-not-reachable"
    if name in ("RelayRefused",):
        return "relay-refused"
    return "store-unavailable"


def _configured(store: Any) -> bool:
    """A store this computer has set up: enabled with a person, and a checkpoint, pin or clone here."""
    try:
        config = store.config
        if not config.get("enabled") or not config.get("person"):
            return False
        held = [getattr(store, n, None) for n in ("checkpoint_path", "pin_path")]
        return any(isinstance(p, Path) and p.exists() for p in held) or (Path(store.clone) / ".git").is_dir()
    except (AttributeError, KeyError, TypeError, OSError):
        return False


def _home(state: str, code: str | None = None, command: list[str] | None = None,
          brain_root: Any = None, epoch: Any = None) -> dict:
    """A home as the page sees it: its state, a registered code, the terminal command and the epoch.
    The store's status() is not called: its text is free text, and it opens a hand-over file to name
    it. What the page shows of pending writes and the recovery package comes from the structured
    fields of the inventory (unfinished, recovery_package)."""
    home: dict[str, Any] = {"state": state}
    if code is not None:
        home["code"] = codes.emit(code)
    if command is not None and brain_root is not None:
        home["command"] = command_line(command, str(brain_root))
    if epoch is not None or state == "loaded":
        home["epoch"] = epoch if type(epoch) is int else None
    return home


def _open(store: Any, kind: str, brain_root: Any) -> tuple[Any, dict]:
    """(opened store or None, home)."""
    if store is None or not _configured(store):
        return None, _home("not-configured", "store-not-configured", HOME_COMMANDS[kind], brain_root)
    try:
        opened = store.open() or store
    except Exception as error:  # noqa: BLE001 - every failure is a code; the terminal command tells more
        return None, _home("failed", _load_code(error), HOME_COMMANDS[kind], brain_root)
    epoch = getattr(getattr(opened, "policy", None), "epoch", None)
    return opened, _home("loaded", epoch=epoch)


# ---------------------------------------------------------------- store credentials

def _entries(names: list[str]) -> dict[str, list[str]]:
    """Index names by entry, as brain_secrets._entries reads them: a static entry as it is, a sign-in
    ("<entry>#<field>") under its entry with its field; a grant's own name is never shown."""
    from secret_store.oauth_ops import GRANT_SUFFIX
    entries: dict[str, list[str]] = {}
    for name in names:
        if type(name) is not str or name.endswith(GRANT_SUFFIX):
            continue
        entry, sep, field = name.partition("#")
        entries.setdefault(entry if sep else name, []).extend([field] if sep else [])
    return entries


def _static_field_names(store: Any, entry: str, group: str | None) -> list[str]:
    """The field names of the entry's static record, as get-check reads them: the record is opened and
    only its keys leave this function. An entry not usable here gives no names."""
    from secret_store.errors import SecretStoreError
    try:
        record = store.get_record(entry, group)
        names = [k for k in record if type(k) is str]
    except (SecretStoreError, KeyError, TypeError, ValueError):
        return []
    finally:
        record = None  # noqa: F841 - the values are dropped here, never kept
    return names


def _store_credentials(store: Any, home: str, group: str | None, users: dict) -> list[dict]:
    """One row per entry of the store's index for group (the personal group when None)."""
    rows = []
    index = store._index(group)
    names = sorted(index)
    policy = store.policy
    for entry, signins in sorted(_entries(names).items(), key=lambda item: _fold(item[0])):
        if not _NAME.fullmatch(entry):
            continue
        fields = list(signins)
        if entry in index:
            fields += _static_field_names(store, entry, group)
        refresher, states = None, []
        for field in sorted(signins, key=_fold):
            states.append(health.of_store_signin(store, entry, field, group))
            if refresher is None:
                oauth_id = index.get(f"{entry}#{field}")
                who = policy.refresher(oauth_id) if oauth_id is not None else None
                if who is not None and all(type(w) is str and _NAME.fullmatch(w) for w in who):
                    refresher = f"{who[0]}/{who[1]}"
        rows.append({"name": entry, "kind": "shared-signin" if signins else "static", "home": home,
                     "group": group if home == "team" else None,
                     "fields": sorted({f for f in fields if _FIELD.fullmatch(f)}, key=_fold),
                     "users": users, "refresher": refresher,
                     "health": health.worst(states) if signins else health.UNKNOWN,
                     "last_refresh": health.LAST_REFRESH})
    return rows


def _readable_groups(team: Any) -> dict[str, list[str]]:
    """{group: entry names} for every team group whose index this computer can read."""
    from secret_store.errors import SecretStoreError
    found = {}
    for group in sorted(team.policy.doc["groups"], key=_fold):
        try:
            found[group] = team.list_entries(group)
        except SecretStoreError:
            continue
    return found


# ---------------------------------------------------------------- relay

def _relay_kind(record: dict) -> str:
    if record.get("per_person") is True:
        return "per-person-signin"
    return "shared-signin" if record.get("provider") in OAUTH_PROVIDERS else "static"


def _relay_credentials(doc: dict, status: dict | None, team_groups: dict) -> list[dict]:
    rows_by_name = {c.get("name"): c for c in (status or {}).get("credentials", []) if isinstance(c, dict)}
    switched = {tuple(s) for s in (status or {}).get("switches", []) if isinstance(s, (list, tuple)) and len(s) == 2}
    rows = []
    for name, record in sorted((doc.get("credentials") or {}).items(), key=lambda item: _fold(item[0])):
        if not (type(name) is str and _NAME.fullmatch(name) and isinstance(record, dict)):
            continue
        named = [g for g in record.get("groups") or [] if g in team_groups]
        kind = _relay_kind(record)
        row = rows_by_name.get(name)
        relay: dict[str, Any] = {"disabled": ("credential", name) in switched}
        if isinstance(row, dict):
            if type(row.get("state")) is str and _RELAY_STATE.fullmatch(row["state"]):
                relay["state"] = row["state"]
            relay["ended"] = row.get("ended") is True
            relay["uncertain"] = row.get("uncertain") is True and not relay["ended"]
        if type(record.get("provider")) is str and _PROVIDER.fullmatch(record["provider"]):
            relay["provider"] = record["provider"]
        fields = row.get("fields") if isinstance(row, dict) else []
        rows.append({"name": name, "kind": kind, "home": "relay", "group": None,
                     "fields": sorted({f for f in fields or () if type(f) is str and _FIELD.fullmatch(f)}, key=_fold),
                     "users": {"people": _names(p for g in named for p in team_groups[g]), "groups": _names(named)},
                     "refresher": "the relay" if kind != "static" else None,
                     "health": health.of_relay_row(row) if status is not None else health.UNKNOWN,
                     "last_refresh": health.LAST_REFRESH, "relay": relay})
    return rows


def _connected(doc: dict, status: dict | None) -> dict[str, set[str]]:
    """{person: relay credentials connected to their own account}: serving, not ended, not uncertain,
    and made for the account the relay document assigns that person now (as assign.state)."""
    found: dict[str, set[str]] = {}
    for g in (status or {}).get("grants", []):
        if not isinstance(g, dict) or g.get("state") != "serving" or g.get("ended") or g.get("uncertain"):
            continue
        record = (doc.get("credentials") or {}).get(g.get("credential")) or {}
        assigned = str((record.get("accounts") or {}).get(g.get("person")) or "").lower()
        if assigned and assigned == str(g.get("account") or "").lower():
            found.setdefault(g.get("person"), set()).add(g.get("credential"))
    return found


def _load_relay(clone: Any, client: Any, team: Any, team_groups: dict, brain_root: Any,
                pull: Callable, read: Callable, verify: Callable) -> tuple[dict, dict | None, dict | None, dict]:
    """(relay home, verified document or None, relay status or None, top-level relay object)."""
    if clone is None or team is None or not (Path(clone) / ".git").is_dir():
        return (_home("not-configured", None, None, brain_root), None, None, {"state": "not configured"})
    try:
        pull(clone)
        doc = read(clone)
    except Exception:  # noqa: BLE001
        return (_home("failed", "clone-unavailable", HOME_COMMANDS["relay"], brain_root), None, None,
                {"state": "not configured" if client is None else "not reachable", "code": "clone-unavailable"})
    if doc is None:
        return (_home("not-configured", None, HOME_COMMANDS["relay"], brain_root), None, None,
                {"state": "not configured"})
    try:
        verify(doc, team.policy)
    except Exception:  # noqa: BLE001
        return (_home("failed", "verify-failed", HOME_COMMANDS["relay"], brain_root), None, None,
                {"state": "not configured" if client is None else "not reachable", "code": "verify-failed",
                 "document_epoch": None})
    epoch = doc.get("epoch") if type(doc.get("epoch")) is int else None
    relay: dict[str, Any] = {"state": "not configured", "document_epoch": epoch, "relay_epoch": None, "version": None}
    if client is None:
        return _home("loaded", epoch=epoch), doc, None, relay
    try:
        status = client.admin("status")
        if not isinstance(status, dict):
            raise TypeError("status")
    except Exception as error:  # noqa: BLE001
        code = "relay-not-reachable" if type(error).__name__ == "RelayUnreachable" else "relay-refused"
        relay.update({"state": "not reachable", "code": code})
        return _home("not-reachable", code, HOME_COMMANDS["relay"], brain_root, epoch=epoch), doc, None, relay
    relay["state"] = "reachable"
    relay["relay_epoch"] = status.get("relay_epoch") if type(status.get("relay_epoch")) is int else None
    version = status.get("version")
    relay["version"] = version if type(version) is str and _VERSION.fullmatch(version) else None
    if status.get("state") == "invalid":
        relay["code"] = "relay-refused"  # it refuses every call: a newer version does not verify
    return _home("loaded", epoch=epoch), doc, status, relay


# ---------------------------------------------------------------- people, groups, requests

def _people(team: Any, doc: dict | None, status: dict | None, waiting: list[dict], invited: list[str]) -> list[dict]:
    policy = team.policy.doc
    groups, admins = policy["groups"], set(policy["administrators"])
    relay_keys = (doc or {}).get("computers") or {}
    connected = _connected(doc or {}, status)
    people = []
    for login in sorted(policy["people"], key=_fold):
        if not _NAME.fullmatch(login):
            continue
        keyed = relay_keys.get(login) or {}
        computers = [{"name": c, "state": "relay-key" if c in keyed else "approved"}
                     for c in _names(policy["people"][login]["computers"])]
        computers += [{"name": r["computer"], "state": "waiting"} for r in waiting
                      if r["home"] == "team" and r["login"] == login
                      and r["computer"] not in policy["people"][login]["computers"]]
        computers.sort(key=lambda c: (_fold(c["name"]), c["state"]))
        people.append({"login": login, "administrator": login in admins,
                       "groups": _names(g for g, members in groups.items() if login in members),
                       "computers": computers, "signins": _names(connected.get(login, ())), "invited": False})
    joined = {_fold(p) for p in policy["people"]}  # GitHub logins ignore case
    for login in _names(i for i in invited if _fold(i) not in joined):
        computers = [{"name": r["computer"], "state": "waiting"} for r in waiting
                     if r["home"] == "team" and _fold(r["login"]) == _fold(login)]
        people.append({"login": login, "administrator": False, "groups": [],
                       "computers": sorted(computers, key=lambda c: _fold(c["name"])),
                       "signins": [], "invited": True})
    return people


def _groups(team: Any, readable: dict[str, list[str]], doc: dict | None) -> list[dict]:
    records = (doc or {}).get("credentials") or {}
    found = []
    for group, members in sorted(team.policy.doc["groups"].items(), key=lambda item: _fold(item[0])):
        if not _NAME.fullmatch(group):
            continue
        entries = _entries(readable.get(group, []))
        found.append({"name": group, "members": _names(members), "entries": _names(entries),
                      "relay_credentials": _names(n for n, r in records.items()
                                                  if isinstance(r, dict) and group in (r.get("groups") or []))})
    return found


def _waiting(stores: list[tuple[str, Any]], pending: Callable, now: float) -> list[dict]:
    found = []
    for home, store in stores:
        try:
            requests = pending(store, now)
        except Exception:  # noqa: BLE001 - no requests shown for a store whose clone cannot be read
            continue
        for r in requests:
            if not (isinstance(r, dict) and type(r.get("id")) is str and _REQUEST.fullmatch(r["id"])
                    and type(r.get("login")) is str and _NAME.fullmatch(r["login"])
                    and type(r.get("computer")) is str and _NAME.fullmatch(r["computer"])):
                continue
            expires = r.get("expires")
            found.append({"request": r["id"], "login": r["login"], "computer": r["computer"], "home": home,
                          "expires": expires if isinstance(expires, (int, float)) and type(expires) is not bool
                          else None})
    return sorted(found, key=lambda r: (_fold(r["login"]), _fold(r["computer"]), r["home"], r["request"]))


# ---------------------------------------------------------------- this computer

def _unfinished(stores: list[tuple[str, Any]], writes: Callable) -> list[dict]:
    """Pending writes of each store on this computer: id, home, entry and time, never a value; a damaged
    record shows its id only. Oldest first."""
    found, seen = [], set()
    for home, store in stores:
        try:
            records = writes(store)
        except Exception:  # noqa: BLE001
            continue
        repository = getattr(getattr(store, "policy", None), "repository", None)
        for write_id, record in records.items():
            if not (type(write_id) is str and _REQUEST.fullmatch(write_id)) or write_id in seen:
                continue  # both stores keep their records in one folder: a damaged one is shown once
            if isinstance(record, dict) and repository is not None and record.get("repository") != repository:
                continue  # the other store's record: shown under its own home
            seen.add(write_id)
            entry = record.get("entry") if isinstance(record, dict) else None
            when = record.get("time") if isinstance(record, dict) else None
            found.append({"id": write_id, "home": home,
                          "entry": entry if type(entry) is str and _NAME.fullmatch(entry) else None,
                          "time": when if isinstance(when, (int, float)) and type(when) is not bool else None})
            record = None  # a record holds the typed values: only the names above are kept
    return sorted(found, key=lambda w: (w["time"] is None, w["time"] or 0, w["id"]))


def _pending_writes(store: Any) -> dict:
    from secret_store.pending import PendingWrites
    return PendingWrites(store.config["checkpoint_dir"], store._identity().x25519).all()


def _recovery_package(store: Any, now: float) -> dict:
    try:
        path = Path(store._package_path())
        folder = str(path.parent)
        if not path.exists():
            return {"age_days": None, "folder": folder[:_FOLDER_LIMIT]}
        return {"age_days": int((now - path.stat().st_mtime) // 86400), "folder": folder[:_FOLDER_LIMIT]}
    except Exception:  # noqa: BLE001
        return {"age_days": None, "folder": None, "code": "store-unavailable"}


def _grant_exposures(stores: list[tuple[str, Any]]) -> list[str]:
    """grant-scan of each store: 'group/entry: field, ...' (names only)."""
    found = []
    for _home_name, store in stores:
        try:
            lines = store.static_grant_exposures()
        except Exception:  # noqa: BLE001
            continue
        found += [line for line in lines if type(line) is str and len(line) <= _EXPOSURE_LIMIT
                  and re.fullmatch(r"[A-Za-z0-9_-]{1,128}/[A-Za-z0-9_-]{1,128}: [A-Za-z0-9_#, -]{1,160}", line)]
    return found


def _identity(team: Any, personal: Any) -> dict:
    source = team if team is not None else personal
    config = getattr(source, "config", None) or {}
    person, computer = config.get("person"), config.get("computer")
    person = person if type(person) is str and _NAME.fullmatch(person) else None
    computer = computer if type(computer) is str and _NAME.fullmatch(computer) else None
    administrator, member, groups = False, False, []
    if team is not None and person is not None:
        doc = team.policy.doc
        administrator = person in doc["administrators"]
        member = computer is not None and computer in doc["people"].get(person, {}).get("computers", {})
        groups = _names(g for g, members in doc["groups"].items() if person in members)
    return {"person": person, "computer": computer, "administrator": administrator, "member": member,
            "groups": groups, "mode": "administrator" if administrator else "member"}


# ---------------------------------------------------------------- the load

def _defaults() -> dict[str, Callable]:
    from secret_store import enrol
    from secret_store.store_ops import find_brain_root
    from team_relay import document

    import skill_version
    return {"pull": document.pull, "read": document.read, "verify": document.verify, "pending": enrol.pending,
            "writes": _pending_writes, "brain_root": find_brain_root, "version": skill_version.version}


def _invited(invited: Any) -> list[str]:
    try:
        value = invited() if callable(invited) else invited
    except Exception:  # noqa: BLE001 - GitHub not reachable: nobody is shown as invited
        return []
    return [v for v in value or () if type(v) is str]


def load(team: Any, personal: Any, clone: Any, client: Any, invited: Any, *, pull: Callable | None = None,
         read: Callable | None = None, verify: Callable | None = None, pending: Callable | None = None,
         writes: Callable | None = None, brain_root: Any = None, version: Callable | None = None,
         now: Callable[[], float] = time.time) -> dict:
    """The inventory, shaped as schemas/inventory.json, loaded on demand under LOCK. The keyword
    arguments replace today's sources (document.pull, document.read, document.verify, enrol.pending,
    PendingWrites.all, the brain root and skill_version.version) and are given only by tests."""
    needed = None in (pull, read, verify, pending, writes, version) or brain_root is None
    defaults = _defaults() if needed else {}
    pull, read, verify = pull or defaults.get("pull"), read or defaults.get("read"), verify or defaults.get("verify")
    pending, writes = pending or defaults.get("pending"), writes or defaults.get("writes")
    version = version or defaults.get("version")
    if brain_root is None:
        try:
            brain_root = defaults["brain_root"]()
        except Exception:  # noqa: BLE001
            brain_root = None
    with LOCK:
        loaded_at = now()
        team_store, team_home = _open(team, "team", brain_root)
        personal_store, personal_home = _open(personal, "personal", brain_root)
        opened = [(h, s) for h, s in (("personal", personal_store), ("team", team_store)) if s is not None]

        readable = _readable_groups(team_store) if team_store is not None else {}
        team_groups = dict(team_store.policy.doc["groups"]) if team_store is not None else {}
        relay_home, doc, status, relay = _load_relay(clone, client, team_store, team_groups, brain_root,
                                                     pull, read, verify)

        credentials: list[dict] = []
        if personal_store is not None:
            person = personal_store.config.get("person")
            credentials += _store_credentials(personal_store, "personal", None,
                                              {"people": _names([person]), "groups": []})
        if team_store is not None:
            for group in readable:
                users = {"people": _names(team_store.policy.members(group)), "groups": _names([group])}
                credentials += _store_credentials(team_store, "team", group, users)
        if doc is not None:
            credentials += _relay_credentials(doc, status, team_groups)
        credentials.sort(key=lambda c: (_fold(c["name"]), HOMES.index(c["home"]), _fold(c["group"] or "")))

        waiting = _waiting(opened, pending, loaded_at)
        people = _people(team_store, doc, status, waiting, _invited(invited)) if team_store is not None else []
        groups = _groups(team_store, readable, doc) if team_store is not None else []

        computer: dict[str, Any] = {"unfinished": _unfinished(opened, writes),
                                    "grant_exposures": _grant_exposures(opened)}
        package_store = personal_store or team_store
        if package_store is not None:
            computer["recovery_package"] = _recovery_package(package_store, loaded_at)

        try:
            skill = str(version())[:200]
        except Exception:  # noqa: BLE001
            skill = "unknown"

        return {"loaded": loaded_at, "identity": _identity(team_store, personal_store or personal),
                "homes": {"personal": personal_home, "team": team_home, "relay": relay_home},
                "credentials": credentials, "people": people, "waiting": waiting, "groups": groups,
                "relay": relay, "computer": computer, "skill_version": skill}
