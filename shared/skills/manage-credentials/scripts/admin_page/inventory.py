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

Stage 2 (design credential-admin-stage-2.md, packet 2D): under a schema-2 policy groups are gone.
Team rows come from this person's index (L1) and each row, team or relay, carries "access": its
credential id, owner, co-managers, direct people, templates, suspended people and whether this
person manages it; "users" lists its effective readers or callers (secret_store.access, the relay's
own functions). A relay row carries the condition relay-status reports ({cid, incarnation, revision}
and every grant's {person, incarnation, revision}), which the conditional mutations send back. The
inventory adds "schema", "templates", "requests" (with the administrator's preview, request.list and
preview.diff, reasons as codes) and "migration" (migrate_templates.state, never an undo). The
identity's "groups" under schema 2 is ["team"] for an enrolled person: the label that selects the team
repository for today's team forms, whose store then decides by ownership (R5).

What Stage 1 does not claim (1.3): no refresh health of a sign-in another computer refreshes
("unknown"), no snapshot, publication or `served` label. Stage 3 (packet 3D): a relay row's last-refresh
time is relay 0.8.0 status's last_refresh where it gives one (health.last_refresh), else "unknown"; a
vault's is "unknown"; "stage3" is operations.stage3_state, what the Move screen shows. Stage 4 (4E): below.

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
from .launch import command_line

LOCK = threading.RLock()

HOMES = ("personal", "team", "relay")
_NAME = re.compile(r"[A-Za-z0-9_-]{1,128}")
_FIELD = re.compile(r"[A-Za-z0-9_#-]{1,257}")
_REQUEST = re.compile(r"[0-9a-f]{16}")
_RELAY_STATE = re.compile(r"[a-z-]{1,40}")
_PROVIDER = re.compile(r"[A-Za-z0-9_.-]{1,64}")
_VERSION = re.compile(r"[0-9]+\.[0-9]+\.[0-9]+")
_HASH = re.compile(r"[0-9a-f]{64}")
_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9:.]{8,15}([+-][0-9]{2}:[0-9]{2}|Z)?")
_ITEM = re.compile(r"[A-Za-z0-9_-]{1,128}(/[A-Za-z0-9_-]{1,128}|: [A-Za-z0-9._%+-]{1,128}@[A-Za-z0-9.-]{1,126})?"
                   r"|recovery key")
_LABEL = re.compile(r"(?=.*[^ ])[^\x00-\x1f\x7f]{1,128}")
TEAM_LABEL = "team"  # what the team forms send as --group under schema 2: it selects the team store
REQUEST_STATES = ("waiting", "stale", "expired", "applied", "invalid")
ACTION_KINDS = ("account", "co-manager", "delete", "register", "share", "transfer", "unshare")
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
    for group in sorted(team.policy.doc.get("groups") or {}, key=_fold):
        try:
            found[group] = team.list_entries(group)
        except SecretStoreError:
            continue
    return found


# ---------------------------------------------------------------- Stage 2: access, templates

def _schema(store: Any) -> int:
    doc = getattr(getattr(store, "policy", None), "doc", None) or {}
    return 2 if doc.get("schema") == 2 else 1


def _access(policy_doc: dict, record: Any, person: str | None, admin: bool) -> dict:
    """The access fields of one credential (a schema-2 assignment or relay record), names only."""
    from secret_store import access
    cid = record.get("cid")
    owner = record.get("owner")
    return {"cid": cid if type(cid) is str and _NAME.fullmatch(cid) else None,
            "owner": owner if type(owner) is str and _NAME.fullmatch(owner) else None,
            "co_managers": _names(record.get("co_managers")), "people": _names(record.get("people")),
            "templates": _names(record.get("templates")), "suspended": _names(record.get("suspended")),
            "manages": bool(admin or (person is not None and person in access.managers_v2(policy_doc, record)))}


def _team_credentials_2(team: Any, person: str | None, admin: bool) -> list[dict]:
    """Team rows under schema 2: this person's index (L1), each with its access and readers."""
    from secret_store import access
    doc = team.policy.doc
    index = team._index(None)
    rows = _store_credentials(team, "team", None, {"people": [], "groups": []})
    for row in rows:
        oid = index.get(row["name"]) or next((index[k] for k in sorted(index)
                                              if k.startswith(row["name"] + "#") and not k.endswith("#grant")), None)
        record = doc["assignments"].get(oid) if oid is not None else None
        if not isinstance(record, dict):
            continue
        row["users"] = {"people": _names(access.readers_v2(doc, record)), "groups": []}
        row["access"] = _access(doc, record, person, admin)
    return rows


def _templates(team: Any, doc: dict | None) -> list[dict]:
    """Every template: live ones by name, then retired ones by name (set apart, SMART-RULE-0027: a
    retired template can be put on nothing); with the credentials each is on."""
    policy = team.policy.doc
    on: dict[str, set] = {}
    names = {}
    try:
        from secret_store import team as team_ops
        names = team_ops.entry_names(team)
    except Exception:  # noqa: BLE001 - names this computer cannot read are left out
        names = {}
    by_cid = {}
    for oid, a in policy.get("assignments", {}).items():
        if isinstance(a, dict) and a.get("kind") != "grant" and oid in names:
            by_cid.setdefault(a.get("cid"), names[oid])
    for oid, a in policy.get("assignments", {}).items():
        for tid in (a.get("templates") or []) if isinstance(a, dict) else ():
            if a.get("cid") in by_cid:
                on.setdefault(tid, set()).add(by_cid[a["cid"]])
    for name, record in ((doc or {}).get("credentials") or {}).items():
        for tid in (record.get("templates") or []) if isinstance(record, dict) else ():
            on.setdefault(tid, set()).add(name)
    found = []
    for tid, item in (policy.get("templates") or {}).items():
        if not (type(tid) is str and _NAME.fullmatch(tid) and isinstance(item, dict)):
            continue
        label = item.get("name")
        found.append({"id": tid, "name": label if type(label) is str and _LABEL.fullmatch(label) else tid,
                      "people": _names(item.get("people")), "retired": item.get("retired") is True,
                      "credentials": _names(on.get(tid, ()))})
    return sorted(found, key=lambda x: (x["retired"], _fold(x["name"]), x["id"]))


# ---------------------------------------------------------------- relay

def _relay_kind(record: dict) -> str:
    if record.get("per_person") is True:
        return "per-person-signin"
    return "shared-signin" if record.get("provider") in OAUTH_PROVIDERS else "static"


def _whole(value: Any) -> int | None:
    return value if type(value) is int and 0 < value < 10 ** 18 else None


def _condition(row: Any, grants: list) -> dict | None:
    """What the conditional mutations send back (R5, R7): the row's {cid, incarnation, revision} and
    every grant's {person, incarnation, revision}, by person; None when the relay reports no row."""
    if not isinstance(row, dict):
        return None
    cid, incarnation, revision = row.get("cid"), _whole(row.get("incarnation")), _whole(row.get("revision"))
    if not (type(cid) is str and _NAME.fullmatch(cid) and incarnation and revision):
        return None
    found = []
    for g in grants:
        person, inc, rev = g.get("person"), _whole(g.get("incarnation")), _whole(g.get("revision"))
        if not (type(person) is str and _NAME.fullmatch(person) and inc and rev):
            return None  # a grant the page cannot name: the complete set cannot be shown (G4)
        state = g.get("state")
        found.append({"person": person, "incarnation": inc, "revision": rev,
                      "state": state if type(state) is str and _RELAY_STATE.fullmatch(state) else None})
    return {"cid": cid, "incarnation": incarnation, "revision": revision,
            "grants": sorted(found, key=lambda g: _fold(g["person"]))}


def _relay_credentials(doc: dict, status: dict | None, team_groups: dict, policy_doc: dict | None = None,
                       person: str | None = None, admin: bool = False) -> list[dict]:
    rows_by_name = {c.get("name"): c for c in (status or {}).get("credentials", []) if isinstance(c, dict)}
    grants_by_name: dict[str, list] = {}
    for g in (status or {}).get("grants", []) or []:
        if isinstance(g, dict):
            grants_by_name.setdefault(g.get("credential"), []).append(g)
    schema_2 = doc.get("schema") == 2 and isinstance(policy_doc, dict) and policy_doc.get("schema") == 2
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
        condition = _condition(row, grants_by_name.get(name, []))
        if condition is not None:
            relay["condition"] = condition
        users = {"people": _names(p for g in named for p in team_groups[g]), "groups": _names(named)}
        found = {"name": name, "kind": kind, "home": "relay", "group": None,
                 "fields": sorted({f for f in fields or () if type(f) is str and _FIELD.fullmatch(f)}, key=_fold),
                 "users": users, "refresher": "the relay" if kind != "static" else None,
                 "health": health.of_relay_row(row) if status is not None else health.UNKNOWN,
                 "last_refresh": health.last_refresh(row), "relay": relay}
        if schema_2:
            from secret_store import access
            found["users"] = {"people": _names(access.readers_v2(policy_doc, record)), "groups": []}
            found["access"] = _access(policy_doc, record, person, admin)
        rows.append(found)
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
    groups, admins = policy.get("groups") or {}, set(policy["administrators"])
    templates = policy.get("templates") or {}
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
                       "templates": _names(t for t, item in templates.items()
                                           if isinstance(item, dict) and not item.get("retired")
                                           and login in (item.get("people") or [])),
                       "computers": computers, "signins": _names(connected.get(login, ())), "invited": False})
    joined = {_fold(p) for p in policy["people"]}  # GitHub logins ignore case
    for login in _names(i for i in invited if _fold(i) not in joined):
        computers = [{"name": r["computer"], "state": "waiting"} for r in waiting
                     if r["home"] == "team" and _fold(r["login"]) == _fold(login)]
        people.append({"login": login, "administrator": False, "groups": [], "templates": [],
                       "computers": sorted(computers, key=lambda c: _fold(c["name"])),
                       "signins": [], "invited": True})
    return people


def _groups(team: Any, readable: dict[str, list[str]], doc: dict | None) -> list[dict]:
    records = (doc or {}).get("credentials") or {}
    found = []
    for group, members in sorted((team.policy.doc.get("groups") or {}).items(), key=lambda item: _fold(item[0])):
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
        groups = _names(g for g, members in (doc.get("groups") or {}).items() if person in members)
        if doc.get("schema") == 2 and (member or administrator):
            groups = [TEAM_LABEL]
    return {"person": person, "computer": computer, "administrator": administrator, "member": member,
            "groups": groups, "mode": "administrator" if administrator else "member"}


# ---------------------------------------------------------------- Stage 2: requests, migration

def _strings(values: Any) -> list[str]:
    """Logins, template ids, PERSON/COMPUTER, "login: account" or "recovery key"; anything else left out."""
    return [v for v in values or () if type(v) is str and _ITEM.fullmatch(v)] if isinstance(values, list) else []


def _preview(raw: Any) -> dict | None:
    """preview.diff, kept to names: rows of names, lost people, the delegation note as a flag, templates,
    and the register and delete summaries; its error and stale texts become codes."""
    if not isinstance(raw, dict) or not (type(raw.get("request_hash")) is str and _HASH.fullmatch(raw["request_hash"])):
        return None
    rows = []
    for r in raw.get("rows") or []:
        if not (isinstance(r, dict) and type(r.get("field")) is str and _NAME.fullmatch(r["field"])):
            continue
        single = lambda v: v if type(v) is str and _ITEM.fullmatch(v) else None  # noqa: E731
        before, after = r.get("before"), r.get("after")
        rows.append({"field": r["field"], "changed": r.get("changed") is True,
                     "before": _strings(before) if isinstance(before, list) else single(before),
                     "after": _strings(after) if isinstance(after, list) else single(after),
                     "added": _strings(r.get("added")), "removed": _strings(r.get("removed"))})
    out: dict[str, Any] = {"request_hash": raw["request_hash"], "rows": rows, "lost": _names(raw.get("lost")),
                           "note": raw.get("note") is not None,
                           "templates": [{"id": x["id"], "name": x["name"] if _LABEL.fullmatch(str(x.get("name"))) else x["id"],
                                          "people": _names(x.get("people")), "retired": x.get("retired") is True}
                                         for x in raw.get("templates") or []
                                         if isinstance(x, dict) and type(x.get("id")) is str and _NAME.fullmatch(x["id"])],
                           "register": None, "delete": None,
                           "code": "request-gone" if raw.get("error") else codes.of_request_state(raw.get("stale"))}
    reg = raw.get("register")
    if isinstance(reg, dict) and type(reg.get("name")) is str and _NAME.fullmatch(reg["name"]):
        out["register"] = {"name": reg["name"], "kind": "static", "fields": _names(reg.get("fields")),
                           "owner": reg.get("owner") if type(reg.get("owner")) is str and _NAME.fullmatch(reg["owner"]) else None,
                           "readers": _names(reg.get("readers")), "suspended_on": _names(reg.get("suspended_on"))}
        if out["register"]["suspended_on"] and out["code"] is None:
            out["code"] = "requester-suspended"  # request.approve refuses it (R1)
    gone = raw.get("delete")
    if isinstance(gone, dict):
        out["delete"] = {"objects": [o["id"] for o in gone.get("objects") or []
                                     if isinstance(o, dict) and type(o.get("id")) is str and _NAME.fullmatch(o["id"])],
                         "indexes": _names(gone.get("indexes")),
                         "retire": gone.get("retire") if type(gone.get("retire")) is str and _NAME.fullmatch(gone["retire"]) else None}
    return out


def _default_requests(team: Any, doc: dict | None, clone: Any) -> tuple[list, Callable[[str], Any]]:
    """(request.list of the team clone, preview of one id) against one verified snapshot."""
    from secret_store import request as requests

    from . import preview
    applied: set = set()
    if clone is not None and doc is not None:
        try:
            applied = requests.relay_applied(requests.relay_history(Path(clone)))
        except Exception:  # noqa: BLE001 - the relay history is not readable: the team's own history only
            applied = set()
    snap = requests.snapshot(team, doc, applied)
    return requests.list_requests(team, snap), lambda rid: preview.diff(requests.read_request(team, rid), snap)


def _requests(team: Any, doc: dict | None, clone: Any, me: dict, source: Callable) -> list[dict]:
    """The requests this person may see: every one for an administrator (with its preview), else their own
    and transfers to them. Oldest first (a queue, as request.list orders them)."""
    try:
        listed, preview_of = source(team, doc, clone)
    except Exception:  # noqa: BLE001 - no requests are shown when the snapshot cannot be built
        return []
    found = []
    for item in listed or []:
        rid = item.get("id") if isinstance(item, dict) else None
        if not (type(rid) is str and _REQUEST.fullmatch(rid)):
            continue
        state = item.get("state") if item.get("state") in REQUEST_STATES else "invalid"
        by = item.get("by") if type(item.get("by")) is str and _ITEM.fullmatch(item["by"]) else None
        payload = item.get("payload") if isinstance(item.get("payload"), dict) else {}
        to = payload.get("to") if type(payload.get("to")) is str and _NAME.fullmatch(payload["to"]) else None
        mine = by is not None and by.split("/")[0] == me.get("person")
        for_me = item.get("action") == "transfer" and to is not None and to == me.get("person")
        if not (me.get("administrator") or mine or for_me):
            continue
        cid = item.get("cid")
        entry: dict[str, Any] = {
            "id": rid, "state": state, "action": item.get("action") if item.get("action") in ACTION_KINDS else None,
            "cid": cid if type(cid) is str and _NAME.fullmatch(cid) else None,
            "home": item.get("home") if item.get("home") in ("team", "relay") else None, "by": by,
            "created_at": item.get("created_at") if type(item.get("created_at")) is str and _TIME.fullmatch(item["created_at"]) else None,
            "expires_at": item.get("expires_at") if type(item.get("expires_at")) is str and _TIME.fullmatch(item["expires_at"]) else None,
            "code": codes.of_request_state(item.get("reason")) if state != "invalid" else "request-invalid",
            "accepted": item.get("accepted") if type(item.get("accepted")) is bool else None,
            "mine": mine, "for_me": for_me, "subject": {k: v for k, v in (("person", payload.get("person")),
                                                                            ("template", payload.get("template")),
                                                                            ("to", to), ("name", payload.get("name")))
                                                         if type(v) is str and _NAME.fullmatch(v)},
            "preview": None}
        if me.get("administrator") and state in ("waiting", "stale"):
            try:
                entry["preview"] = _preview(preview_of(rid))
            except Exception:  # noqa: BLE001 - a request that does not verify: no preview, Approve refused
                entry["preview"] = None
        found.append(entry)
    return found


def _migration(team: Any, doc: dict | None, status: dict | None, state_of: Callable) -> dict:
    """Where the migration stands (M3, M4) and the actions offered; never an undo."""
    from secret_store import migrate_templates as mt
    needs = mt.required()
    out: dict[str, Any] = {"state": "groups", "actions": ["gate", "compare", "publish"],
                           "policy_epoch": None, "relay_epoch": None, "required": needs}
    if _schema(team) == 1:
        out["policy_epoch"] = getattr(team.policy, "epoch", None) if type(getattr(team.policy, "epoch", None)) is int else None
        return out
    try:
        found = state_of(team, doc, status)
    except Exception:  # noqa: BLE001
        return {**out, "state": "unknown", "actions": []}
    state = found.get("state") if found.get("state") in ("groups", "migration-incomplete", "published", "served") else "unknown"
    return {**out, "state": state, "actions": [a for a in found.get("actions") or [] if a in ("gate", "compare", "publish", "finish")],
            "policy_epoch": _whole(found.get("policy_epoch")), "relay_epoch": _whole(found.get("relay_epoch"))}


KEYRING_BACKENDS = frozenset({"keyring.backends.Windows.WinVaultKeyring"})


def keyring_backend(get: Callable[[], Any] | None = None) -> str:
    """Stage 4 step 7, the installed copy's self-check: the class name of the backend keyring resolves when on
    KEYRING_BACKENDS, else ValueError. No secret is read."""
    backend = get() if get is not None else __import__("keyring").get_keyring()
    if (name := f"{type(backend).__module__}.{type(backend).__qualname__}") not in KEYRING_BACKENDS:
        raise ValueError(f"keyring backend {name} is not on the allowlist of admin_page/inventory.py")
    return name


def vault_data() -> dict[str, str]:
    """Each legacy vault data file by name and where it is: data\\ of the installed root once installed."""
    import portable_vault
    from install.layout import VAULT_DATA_FILES
    return {name: str(portable_vault.default_vault_path().parent / name) for name in VAULT_DATA_FILES}


# ---------------------------------------------------------------- the load

def _defaults() -> dict[str, Callable]:
    from secret_store import enrol
    from secret_store.store_ops import find_brain_root, installed_layout
    from team_relay import document

    import skill_version
    return {"pull": document.pull, "read": document.read, "verify": document.verify, "pending": enrol.pending,
            "writes": _pending_writes, "version": skill_version.version,  # Stage 4: the installed root first
            "brain_root": lambda: getattr(installed_layout(), "root", None) or find_brain_root()}


def _invited(invited: Any) -> list[str]:
    try:
        value = invited() if callable(invited) else invited
    except Exception:  # noqa: BLE001 - GitHub not reachable: nobody is shown as invited
        return []
    return [v for v in value or () if type(v) is str]


def load(team: Any, personal: Any, clone: Any, client: Any, invited: Any, *, pull: Callable | None = None,
         read: Callable | None = None, verify: Callable | None = None, pending: Callable | None = None,
         writes: Callable | None = None, brain_root: Any = None, version: Callable | None = None,
         now: Callable[[], float] = time.time, requests: Callable | None = None,
         migration: Callable | None = None) -> dict:
    """The inventory, shaped as schemas/inventory.json, loaded on demand under LOCK. The keyword
    arguments replace today's sources (document.pull, document.read, document.verify, enrol.pending,
    PendingWrites.all, the brain root and skill_version.version; Stage 2: requests(team, doc, clone) ->
    (request.list, preview of an id) and migration(team, doc, status) -> migrate_templates.state) and
    are given only by tests."""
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
        team_groups = dict(team_store.policy.doc.get("groups") or {}) if team_store is not None else {}
        schema = _schema(team_store) if team_store is not None else None
        me = _identity(team_store, personal_store or personal)
        relay_home, doc, status, relay = _load_relay(clone, client, team_store, team_groups, brain_root,
                                                     pull, read, verify)

        credentials: list[dict] = []
        if personal_store is not None:
            person = personal_store.config.get("person")
            credentials += _store_credentials(personal_store, "personal", None,
                                              {"people": _names([person]), "groups": []})
        if team_store is not None and schema == 2:
            credentials += _team_credentials_2(team_store, me["person"], me["administrator"])
        elif team_store is not None:
            for group in readable:
                users = {"people": _names(team_store.policy.members(group)), "groups": _names([group])}
                credentials += _store_credentials(team_store, "team", group, users)
        if doc is not None:
            credentials += _relay_credentials(doc, status, team_groups,
                                              team_store.policy.doc if team_store is not None else None,
                                              me["person"], me["administrator"])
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

        templates, found_requests, migrating = [], [], None
        if team_store is not None:
            if schema == 2:
                templates = _templates(team_store, doc)
                found_requests = _requests(team_store, doc, clone, me, requests or _default_requests)
            if me["administrator"] or schema == 2:
                if migration is None:
                    from secret_store import migrate_templates
                    migration = migrate_templates.state
                migrating = _migration(team_store, doc, status, migration)

        from .operations import stage3_state  # Stage 3 (packet 3D): the Move screen; imported here, it imports this
        stage3 = stage3_state(personal_store, team_store, doc, status, relay, migrating, me["person"])
        return {"loaded": loaded_at, "identity": me, "stage3": stage3,
                "homes": {"personal": personal_home, "team": team_home, "relay": relay_home},
                "credentials": credentials, "people": people, "waiting": waiting, "groups": groups,
                "relay": relay, "computer": computer, "skill_version": skill,
                "schema": schema, "templates": templates, "requests": found_requests, "migration": migrating}
