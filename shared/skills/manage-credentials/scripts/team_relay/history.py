"""The relay document's history for the admin page's Activity screen (credential skill 1.2.0).

  history.relay_rows(clone, trusted_hash, policies, limit=LIMIT) -> {"rows", "cut"}
      the versions of relay.json in the brain-team-relay clone, newest first, at most limit. trusted_hash
      is the hash of the version the page verified against the team policy (document.verify); policies
      is {epoch: Policy} of the team policy versions the team history verified (secret_store/history.py).
      Each version is checked again: its hash is the one the newer version (or the verified current
      one) names, and document.verify passes against the team policy of the epoch it names, with the
      version before it as previous. A version that fails, or names a policy epoch the team history
      did not verify, is shown unverified with no person and only its epoch, and the walk stops there.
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
from pathlib import Path
from typing import Any

from secret_store.history import LIMIT, WORDS_LIMIT, access_words
from secret_store.policy import object_hash

from . import document

_NAME = re.compile(r"[A-Za-z0-9_-]{1,128}")
_REQUEST = re.compile(r"[0-9a-f]{16}")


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


def relay_rows(clone: Path, trusted_hash: str | None, policies: dict, limit: int = LIMIT) -> dict:
    """The verified relay history, newest first; see the module's description."""
    try:
        versions = document.history_commits(Path(clone), limit + 1)
    except Exception:  # noqa: BLE001 - nothing of the text is kept
        return {"rows": [], "cut": "history-unreadable"}
    rows: list[dict] = []
    expected, cut = trusted_hash, None
    for index, (commit, when, doc) in enumerate(versions[:limit]):
        older = versions[index + 1][2] if index + 1 < len(versions) else None
        try:
            if expected is None or object_hash(doc) != expected:
                raise ValueError("hash")
            if doc.get("epoch") != 1 and not isinstance(older, dict):
                raise ValueError("older")  # the version before it is not in the clone: its change is unknown
            policy = policies.get(doc.get("policy_epoch"))
            if policy is None:
                raise ValueError("policy")
            document.verify(doc, policy, previous=older)
            who = policy.signers.get(doc["writer"])
            if who is None or not all(type(w) is str and _NAME.fullmatch(w) for w in who):
                raise ValueError("writer")
            templates = {tid: t.get("name") for tid, t in (policy.doc.get("templates") or {}).items()
                         if isinstance(t, dict)}
        except Exception:  # noqa: BLE001 - unverified: shown with its epoch only, and the walk stops
            rows.append(_row(commit, when, doc, False))
            cut = "history-unverified"
            break
        row = _row(commit, when, doc, True)
        row.update(person=who[0], computer=who[1],
                   words=words(older if doc.get("epoch") != 1 else None, doc, templates))
        rows.append(row)
        expected = doc.get("previous")
    else:
        if len(versions) > limit:
            cut = "limit"
    return {"rows": rows, "cut": cut}
