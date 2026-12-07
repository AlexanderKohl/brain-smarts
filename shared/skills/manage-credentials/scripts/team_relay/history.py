"""The relay document's history for the admin page's Activity screen (credential skill 1.2.0).

  history.read_chain(clone) -> dict
      every version of relay.json in the clone (at most CAP; above it no relay row is verified), the
      hash chain from the newest down, and for each link the credential ids the chain below it retired,
      folded oldest to newest with document.check_link as document.retired_along folds. It runs git (a
      show per version), so the admin page calls it outside inventory.LOCK; it is cached by the clone's
      HEAD commit, so it is read again only after relay.json changes.
  history.relay_rows(clone, trusted_hash, policies, limit=LIMIT, chain=None) -> {"rows", "cut"}
      the versions on that chain, newest first, at most limit. trusted_hash is the hash of the version
      the page verified against the team policy (document.verify); policies is {epoch: Policy} of the
      team policy versions the team history verified (secret_store/history.py). Each version is checked
      again: its hash is the one the newer version (or the verified current one) names, and
      document.verify passes against the team policy of the epoch it names, with its own parent as
      previous and what the whole schema-2 chain through that parent retired. A version that fails, or
      names a policy epoch the team history did not verify, is shown unverified with no person and only
      its epoch, and the walk stops there ("history-unverified"). A version git cannot show or parse
      on the chain, or a schema-2 chain below a row that is not whole or that check_link refuses, stops
      the walk the same way with "history-unreadable"; the newer rows stay. One off the chain (every
      parent named is still the next version read) is passed over.
  history.words(old, new) -> [str]     what one version changed, names only

Names, logins, computers, template names and request ids only: relay.json holds no value (public keys,
records and signatures), and an account address is never shown, only whose account changed. No
exception text is kept. The time of a version is the time Git recorded for its commit (unsigned).

Orders (SMART-RULE-0027): rows newest first (a sequence); the words of a version in a fixed domain
order (relay, administrators, relay keys, credentials, requests, epoch), each part by name without
regard to case.
"""

from __future__ import annotations

import re
import threading
from pathlib import Path
from typing import Any

from secret_store.history import LIMIT, WORDS_LIMIT, access_words
from secret_store.policy import SCHEMA_2, object_hash

from . import document

_NAME = re.compile(r"[A-Za-z0-9_-]{1,128}")
_REQUEST = re.compile(r"[0-9a-f]{16}")
CAP = 1000  # versions read at most; above it no relay row is verified (the chain is folded whole or not at all)


def _fold(text: str) -> str:
    return text.lower()


def _names(values: Any) -> list[str]:
    return sorted({v for v in values or () if type(v) is str and _NAME.fullmatch(v)}, key=_fold)


def _keys(doc: dict) -> set[str]:
    return {f"{p}/{c}" for p, found in (doc.get("computers") or {}).items() if isinstance(found, dict)
            for c in found if _NAME.fullmatch(p) and _NAME.fullmatch(c)}


def words(old: dict | None, new: dict, template_names: dict | None = None) -> list[str]:
    """What new changed against old (the version before it; None for the first)."""
    out: list[str] = []
    if old is None:
        out.append("relay set up")
    else:
        if old.get("relay") != new.get("relay"):
            out.append("relay address or key changed")
        if old.get("schema") != new.get("schema"):
            out.append("moved from groups to templates")
        before, after = set(_names(old.get("administrators"))), set(_names(new.get("administrators")))
        out += [f"{p} made a relay administrator" for p in sorted(after - before, key=_fold)]
        out += [f"{p} no longer a relay administrator" for p in sorted(before - after, key=_fold)]
        before, after = _keys(old), _keys(new)
        out += [f"relay key of {c} admitted" for c in sorted(after - before, key=_fold)]
        out += [f"relay key of {c} removed" for c in sorted(before - after, key=_fold)]
        out += _record_words(old.get("credentials") or {}, new.get("credentials") or {}, template_names or {})
    approved = set(new.get("applied_requests") or ()) - set((old or {}).get("applied_requests") or ())
    out += [f"request {r} applied" for r in sorted(approved) if type(r) is str and _REQUEST.fullmatch(r)]
    if len(out) > WORDS_LIMIT:
        out = out[:WORDS_LIMIT] + [f"and {len(out) - WORDS_LIMIT} more"]
    return out + [f"relay epoch {new.get('epoch')}"]


def _record_words(before: dict, after: dict, template_names: dict) -> list[str]:
    out = []
    for name in _names(set(before) | set(after)):
        old, new = before.get(name), after.get(name)
        label = f"credential {name}"
        if not isinstance(old, dict) and isinstance(new, dict):
            out.append(f"{label} added to the relay")
        elif isinstance(old, dict) and not isinstance(new, dict):
            out.append(f"{label} removed from the relay")
        elif isinstance(old, dict) and isinstance(new, dict):
            out += access_words(label, old, new, template_names)
            if _names(old.get("groups")) != _names(new.get("groups")):
                out.append(f"{label}: groups changed")
            accounts_old, accounts_new = old.get("accounts") or {}, new.get("accounts") or {}
            for person in _names(set(accounts_old) | set(accounts_new)):
                if accounts_old.get(person) != accounts_new.get(person):
                    out.append(f"{label}: account of {person} changed")
            if old.get("relayed") != new.get("relayed"):
                out.append(f"{label}: relayed is now {'on' if new.get('relayed') is True else 'off'}")
    return out


def _row(commit: str, when: int | None, doc: Any, verified: bool) -> dict:
    epoch = doc.get("epoch") if isinstance(doc, dict) and type(doc.get("epoch")) is int else None
    return {"time": when, "time_source": "git", "person": None, "computer": None, "recovery_key": False,
            "repository": "relay", "epoch": epoch, "words": [f"relay epoch {epoch}"], "commit": commit,
            "verified": verified}


class _ChainCache:
    """The last chain read, by (clone, HEAD commit): it is read again only after relay.json changes."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.key: Any = None
        self.value: dict | None = None


CHAIN = _ChainCache()


def read_chain(clone: Path, cache: _ChainCache = CHAIN) -> dict:
    """The hash chain of relay.json from the newest version down, folded; see the module's description.
    Runs git (log and a show per version), so the admin page calls it outside inventory.LOCK."""
    head = None
    try:
        found = document._git(Path(clone), "rev-parse", "-q", "--verify", "HEAD^{commit}", check=False)
        head = found.stdout.decode("ascii").strip() if found.returncode == 0 else None
    except Exception:  # noqa: BLE001 - no cache key: read afresh
        head = None
    key = (str(clone), head)
    with cache.lock:
        if head and cache.key == key and cache.value is not None:
            return cache.value
    value = _chain(Path(clone))
    if head:
        with cache.lock:
            cache.key, cache.value = key, value
    return value


def _chain(clone: Path) -> dict:
    """links: (commit, time, version) along the hash chain from the newest version, newest first; a version
    git cannot show, parse or hash (one that is not an object, or nests too deep) is skipped while the next one read still has the hash expected (off the
    chain), else the chain ends there ("unreadable"); a version that does not have the expected hash ends
    it too ("unverified" when nothing was skipped). retired: for each link, what the chain through its
    parent retired (document.retired_along's fold), or None when that cannot be told: a schema-2 link
    whose chain down to the first schema-2 version is not whole, or sits above a check_link refusal."""
    out: dict = {"links": [], "retired": [], "end": None, "over": False, "top": None}
    try:
        versions = document.history_commits(clone, CAP + 1)
    except Exception:  # noqa: BLE001 - nothing of the text is kept
        out["end"] = "unreadable"
        return out
    out["top"] = versions[0] if versions else None
    if len(versions) > CAP:
        out["over"], out["end"] = True, "unreadable"
        return out
    links: list = out["links"]
    expected, hole = None, False
    for commit, when, doc in versions:
        found = None
        if isinstance(doc, dict) and links:
            try:
                found = object_hash(doc)
            except Exception:  # noqa: BLE001 - it parses but does not hash (too deep): unreadable here
                doc = None
        if not isinstance(doc, dict):
            if not links:
                out["end"] = "unreadable"
                break
            hole = True
            continue
        if links and found != expected:
            out["end"] = "unreadable" if hole else "unverified"
            break
        links.append((commit, when, doc))
        hole, expected = False, doc.get("previous")
        if expected is None:
            break
    else:
        if links and expected is not None:
            out["end"] = "unreadable" if hole else "unverified"
    out["retired"] = _fold_retired([doc for _c, _w, doc in links])
    return out


def _fold_retired(docs: list[dict]) -> list[dict | None]:
    """Oldest to newest, as retired_along folds: a schema-1 version retires nothing and starts afresh."""
    retired: list[dict | None] = [None] * len(docs)
    whole = bool(docs) and (docs[-1].get("schema") != SCHEMA_2 or docs[-1].get("previous") is None)
    gone: dict = {}
    for i in range(len(docs) - 1, -1, -1):
        doc, parent = docs[i], docs[i + 1] if i + 1 < len(docs) else None
        if doc.get("schema") != SCHEMA_2:
            retired[i], gone, whole = {}, {}, True
            continue
        if not whole:
            continue
        retired[i] = gone
        try:
            gone = document.check_link(parent, doc, gone)
        except Exception:  # noqa: BLE001 - refused here: no newer schema-2 link can be told
            whole = False
    return retired


def relay_rows(clone: Path, trusted_hash: str | None, policies: dict, limit: int = LIMIT,
               chain: dict | None = None) -> dict:
    """The verified relay history, newest first; see the module's description. chain is read_chain's
    answer when the caller read it already (outside its lock)."""
    if chain is None:
        chain = read_chain(Path(clone))
    if chain["over"]:
        top = chain["top"]
        return {"rows": [_row(top[0], top[1], top[2], False)] if top else [], "cut": "history-unreadable"}
    links, retired = chain["links"], chain["retired"]
    end = {"unreadable": "history-unreadable", "unverified": "history-unverified"}.get(chain["end"])
    rows: list[dict] = []
    cut = end if not links else None
    for index, (commit, when, doc) in enumerate(links[:limit]):
        older = links[index + 1][2] if index + 1 < len(links) else None
        try:
            if index == 0 and (trusted_hash is None or object_hash(doc) != trusted_hash):
                raise _Stop("history-unverified")
            if doc.get("epoch") != 1 and older is None:
                raise _Stop(end or "history-unverified")  # the version before it is not read: its change is unknown
            if retired[index] is None:
                raise _Stop("history-unreadable")  # the schema-2 chain below it is not whole
            policy = policies.get(doc.get("policy_epoch"))
            if policy is None:
                raise _Stop("history-unverified")
            document.verify(doc, policy, previous=older, retired=retired[index])
            who = policy.signers.get(doc["writer"])
            if who is None or not all(type(w) is str and _NAME.fullmatch(w) for w in who):
                raise _Stop("history-unverified")
            templates = {tid: t.get("name") for tid, t in (policy.doc.get("templates") or {}).items()
                         if isinstance(t, dict)}
        except Exception as exc:  # noqa: BLE001 - unverified: shown with its epoch only, and the walk stops
            rows.append(_row(commit, when, doc, False))
            cut = exc.cut if isinstance(exc, _Stop) else "history-unverified"
            break
        row = _row(commit, when, doc, True)
        row.update(person=who[0], computer=who[1],
                   words=words(older if doc.get("epoch") != 1 else None, doc, templates))
        rows.append(row)
    else:
        if len(links) > limit:
            cut = "limit"
    return {"rows": rows, "cut": cut}


class _Stop(Exception):
    def __init__(self, cut: str) -> None:
        super().__init__(cut)
        self.cut = cut
