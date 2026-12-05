"""Health of a sign-in as the admin page shows it (design credential-admin-page.md S1 and 1.2).

Stage 1 shows only the health today's sources give, and nothing it cannot know:

  health.of_relay_row(row) -> str
      a relay credential: the row relay `status` gives for it (`state`, `ended`, `uncertain`), or
      None when the relay holds no credential under the record yet
  health.of_store_signin(store, entry, field, group=None, journal=None) -> str
      a sign-in of the personal or team store: only what this computer knows, its own refresh
      journal and the policy's disabled-refresher list; a sign-in another computer refreshes is
      "unknown" (its journal lives on that computer)
  health.worst(states) -> str
      one state for a row with several sign-ins: the first of SEVERITY present
  health.LAST_REFRESH
      "unknown": a vault's sign-in has no last-refresh time (Journal._finish removes a successful record)
  health.last_refresh(row) -> str
      Stage 3: a relay credential's last successful refresh, from the last_refresh relay 0.8.0 `status`
      gives for its row, as that ISO time; LAST_REFRESH where the row gives none (an older relay, no
      refresh yet, no row, a malformed time)

Every result is one of STATES. Nothing here reads, returns or keeps a value: the journal record is
opened only for its state, which is all that leaves this module.
"""

from __future__ import annotations

import re
from typing import Any, Iterable

SERVING = "serving"
ENDED = "ended"
UNCERTAIN = "uncertain"
DISABLED = "disabled on this computer"
UNKNOWN = "unknown"
STATES = (SERVING, ENDED, UNCERTAIN, DISABLED, UNKNOWN)

# Severity order, worst first (SMART-RULE-0027: the state a person must act on first leads).
SEVERITY = (ENDED, UNCERTAIN, DISABLED, UNKNOWN, SERVING)

LAST_REFRESH = "unknown"
_TIME = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(\.[0-9]{1,6})?([+-][0-9]{2}:[0-9]{2}|Z)?")


def of_relay_row(row: Any) -> str:
    """The S1 health of a relay credential from its `status` row: ended, else uncertain, else serving
    when the relay serves it; any other state (pending-test, pending-revoke, pending-delete), no row
    or a malformed row is unknown. A switch at the relay is shown beside the health, not as it."""
    if not isinstance(row, dict):
        return UNKNOWN
    if row.get("ended") is True:
        return ENDED
    if row.get("uncertain") is True:
        return UNCERTAIN
    if row.get("state") == "serving":
        return SERVING
    return UNKNOWN


def last_refresh(row: Any) -> str:
    """The relay row's last_refresh (relay 0.8.0) when it is an ISO time, else LAST_REFRESH."""
    value = row.get("last_refresh") if isinstance(row, dict) else None
    return value if type(value) is str and _TIME.fullmatch(value) else LAST_REFRESH


def _journal_of(store: Any) -> Any:
    from secret_store.journal import Journal
    return Journal(store.config["checkpoint_dir"], store._identity().x25519)


def of_store_signin(store: Any, entry: str, field: str, group: str | None = None, journal: Any = None) -> str:
    """The S1 health of the sign-in entry#field in an opened store, from this computer alone.

    unknown: the index or the policy does not name the sign-in and its refresher, or another computer
    refreshes it. disabled on this computer: the policy lists this computer under disabled_refresher,
    or the journal's local disabled flag is set (Journal.check refuses both). uncertain: the journal
    holds a record left in calling, or cannot be read (the entry is then held). serving: this
    computer refreshes it and its journal holds nothing that stops a refresh. The sign-in's objects
    are never opened; the journal record is read for its state only."""
    from secret_store.errors import SecretStoreError
    from secret_store.oauth_ops import GRANT_SUFFIX, SignIn

    try:
        index = store._index(group)
        name = f"{entry}#{field}"
        oauth_id, grant_id = index.get(name), index.get(name + GRANT_SUFFIX)
        if oauth_id is None or grant_id is None:
            return UNKNOWN
        policy = store.policy
        who = policy.refresher(oauth_id)
        me = (store.config["person"], store.config["computer"])
        if who is None or tuple(who) != me:
            return UNKNOWN
        person, computer = me
        if computer in policy.doc["people"].get(person, {}).get("disabled_refresher", []):
            return DISABLED
        signin = SignIn(entry, field, oauth_id, grant_id, tuple(who), True, policy.provider(oauth_id),
                        store._group(group), policy.repository)
        key = signin.journal_key
        journal = journal if journal is not None else _journal_of(store)
    except (SecretStoreError, KeyError, TypeError, AttributeError, OSError):
        return UNKNOWN
    try:
        if journal.disabled(key):
            return DISABLED
        record = journal.read(key)
    except (SecretStoreError, ValueError, OSError):
        return UNCERTAIN  # an unreadable or malformed journal holds the entry (Journal.read)
    state = record.get("state") if isinstance(record, dict) else None
    del record  # an answered record carries the provider's answer: only its state is kept
    return UNCERTAIN if state == "calling" else SERVING


def worst(states: Iterable[str]) -> str:
    """The worst of states by SEVERITY; unknown when there are none or none is a known state."""
    given = set(states)
    return next((s for s in SEVERITY if s in given), UNKNOWN)
