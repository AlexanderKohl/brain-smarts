"""The activity history and publication status of the admin page (credential skill 1.2.0).

  activity.load(team, clone, relay, *, read, verify, names) -> dict
      what GET /api/history sends, shaped as schemas/history.json. team is the team store (not yet
      opened, or None); clone the brain-team-relay checkout (or None); relay the relay fields the last
      GET /api/state sent (state, code, relay_epoch, served_policy_epoch), or None. Under
      inventory.LOCK the team store is opened as /api/state opens it (its pull verifies every new
      commit) and relay.json is read from the clone without a pull and verified against that policy.
      The versions of relay.json are then read outside the lock (team_relay/history.read_chain: a git
      show each, cached by the relay clone's HEAD), and under the lock again both histories are walked
      (secret_store/history.py, team_relay/history.py). The relay is not called: whether it serves a
      version comes from the status /api/state fetched last.
  activity.build(team, clone, relay_doc, relay, names=None, limit=LIMIT, chain=None) -> dict    the
      same, from an opened team store, a verified relay document and the relay chain when read already
  activity.on_github(team, clone) -> (bool | None, bool | None)
      whether the team clone's HEAD and the relay clone's HEAD are in the branch on GitHub as each clone
      last fetched it; None when that cannot be told (inventory.load's homes.*.on_github)
  activity.fetched_at(path) -> int | None    when a clone last fetched (its FETCH_HEAD), in seconds

Publication of a row: on_github as above for its commit; served is "served" when the relay reports
this epoch or a later one of the row's repository (migrate_templates.served_at_least, the one test),
"not-served" when it reports an earlier one, and "unknown" when the relay was not reachable, refuses
every call, reported no epoch, or the row is unverified: never "served" on a guess.

Names, logins, computers, template names, ids, epochs, commits and times only. A failure is a cut
name or unknown, never exception text. Orders (SMART-RULE-0027): rows newest first by the time Git
recorded (a sequence), then team before relay, then the higher epoch first; cut names by name.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any, Callable

LIMIT = 100


def on_github(team: Any, clone: Any) -> tuple[bool | None, bool | None]:
    from team_relay import document
    team_on = relay_on = None
    repo = getattr(team, "repo", None)
    try:
        head = repo.head() if repo is not None else None
        team_on = repo.on_remote(head) if head else None
    except Exception:  # noqa: BLE001 - unknown
        team_on = None
    if clone is not None and (Path(clone) / ".git").is_dir():
        relay_on = document.on_remote(Path(clone))
    return team_on, relay_on


def fetched_at(path: Any) -> int | None:
    try:
        return int((Path(path) / ".git" / "FETCH_HEAD").stat().st_mtime) if path is not None else None
    except (OSError, TypeError, ValueError):
        return None


def _served(row: dict, relay: Any) -> str:
    from secret_store.migrate_templates import served_at_least
    if not (isinstance(relay, dict) and relay.get("state") == "reachable" and relay.get("code") is None):
        return "unknown"
    key = "policy_epoch" if row["repository"] == "team" else "relay_epoch"
    held = relay.get("served_policy_epoch" if key == "policy_epoch" else "relay_epoch")
    if not row["verified"] or type(row["epoch"]) is not int or type(held) is not int:
        return "unknown"
    return "served" if served_at_least({key: held}, **{key: row["epoch"]}) else "not-served"


def names_of(team: Any, relay_doc: dict | None) -> dict:
    """{credential id: name} from relay.json's records, the only names the history uses: no team object
    is opened and no index decrypted (CREDENTIAL-PATHS row 66). Any other id is shown as itself. team
    is not read; it stays in the signature that load's names hook has."""
    found: dict = {}
    for name, record in ((relay_doc or {}).get("credentials") or {}).items():
        if isinstance(record, dict) and type(record.get("cid")) is str:
            found.setdefault(record["cid"], name)
    return found


def build(team: Any, clone: Any, relay_doc: dict | None, relay: Any, names: dict | None = None,
          limit: int = LIMIT, chain: dict | None = None) -> dict:
    from secret_store import history as team_history
    from secret_store.policy import object_hash
    from team_relay import document
    from team_relay import history as relay_history
    rows: list[dict] = []
    cut: set[str] = set()
    policies: dict = {}
    repo = getattr(team, "repo", None)
    if repo is None or getattr(team, "policy", None) is None:
        cut.add("team-unavailable")
    else:
        found = team_history.policy_rows(repo, team.policy.hash, limit, names)
        policies = found["policies"]
        cut |= {found["cut"]} if found["cut"] else set()
        for row in found["rows"]:
            row["on_github"] = _bool(lambda: repo.on_remote(row["commit"]))
        rows += found["rows"]
    if clone is None or relay_doc is None:
        cut.add("relay-unavailable")
    else:
        found = relay_history.relay_rows(Path(clone), object_hash(relay_doc), policies, limit, chain)
        cut |= {found["cut"]} if found["cut"] else set()
        for row in found["rows"]:
            row["on_github"] = _bool(lambda: document.on_remote(Path(clone), row["commit"]))
        rows += found["rows"]
    for row in rows:
        row["served"] = _served(row, relay)
    rows.sort(key=lambda r: (r["time"] is None, -(r["time"] or 0), r["repository"] != "team", -(r["epoch"] or 0)))
    if len(rows) > limit:
        rows, cut = rows[:limit], cut | {"limit"}
    return {"rows": rows, "cut": sorted(cut),
            "as_of": {"team": fetched_at(getattr(repo, "path", None)), "relay": fetched_at(clone)}}


def _bool(read: Callable[[], Any]) -> bool | None:
    try:
        value = read()
    except Exception:  # noqa: BLE001 - unknown
        return None
    return value if type(value) is bool else None


class _Cache:
    """The last history built, by (team HEAD, relay document, relay fields): opening the Activity screen
    again without a change walks nothing again."""

    def __init__(self) -> None:
        self.key: Any = None
        self.value: dict | None = None


CACHE = _Cache()


def load(team: Any, clone: Any, relay: Any, *, read: Callable | None = None, verify: Callable | None = None,
         names: Callable | None = None, cache: _Cache = CACHE) -> dict:
    from secret_store.policy import object_hash

    from . import inventory
    if read is None or verify is None:
        from team_relay import document
        read, verify = read or document.read, verify or document.verify
    with inventory.LOCK:
        opened = None
        if team is not None and inventory._configured(team):
            try:
                opened = team.open() or team
            except Exception:  # noqa: BLE001 - the team home says why; its rows are absent
                opened = None
        doc = None
        if opened is not None and clone is not None and (Path(clone) / ".git").is_dir():
            try:
                doc = read(Path(clone))
                verify(doc, opened.policy)
            except Exception:  # noqa: BLE001 - not verified: the relay's rows are absent
                doc = None
        repo = getattr(opened, "repo", None)
        try:
            head = repo.head() if repo is not None else None
        except Exception:  # noqa: BLE001 - no cache key: built afresh
            head = object()
        relay_key = tuple(sorted((k, v) for k, v in relay.items() if type(v) in (str, int))) \
            if isinstance(relay, dict) else None
        key = (head, object_hash(doc) if isinstance(doc, dict) else None, relay_key,
               fetched_at(getattr(repo, "path", None)), fetched_at(clone))
        if cache.key == key and cache.value is not None:
            return cache.value
    chain = None
    if doc is not None:  # git show runs here, never under inventory.LOCK (cached by the relay HEAD)
        from team_relay import history as relay_history
        chain = relay_history.read_chain(Path(clone))
    with inventory.LOCK:
        value = build(opened, clone if doc is not None else None, doc, relay, (names or names_of)(opened, doc),
                      chain=chain)
        cache.key, cache.value = key, value
        return value
