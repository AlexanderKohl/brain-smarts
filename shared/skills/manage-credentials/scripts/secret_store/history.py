"""The team repository's policy history for the admin page's Activity screen (credential skill 1.2.0).

  history.policy_rows(repo, trusted_hash, limit=LIMIT, names=None) -> {"rows", "cut", "policies"}
      the versions of policy.json in the clone, newest first, at most limit. repo is the opened
      store's SecretRepo; trusted_hash the hash of the policy the store verified at open. Each version
      is checked again: its hash is the one the newer version (or the store) names, its link to the
      version before passes validate_transition, and its writer is a signer of that version. The
      first version that fails is shown unverified, with no person and only its epoch, and the walk
      stops there (nothing older is trusted). policies is {epoch: Policy} of every verified version,
      for the relay history.
  history.words(old, new, names=None) -> [str]     what one version changed, names only
  history.access_words(label, old, new, template_names) -> [str]   one credential's access changes

Names, logins, computers, template names, credential ids and request ids only: no object is
opened (repo.commits(name) and read_at read policy.json alone), and no exception text is kept. The
time of a version is the time Git recorded for its commit: the policy carries no time of its own,
so the time is unsigned and the page says so.

Orders (SMART-RULE-0027): rows newest first (a sequence); the words of a version in a fixed domain
order (people, computers, administrators, groups, templates, credentials, requests, epoch), each
part's names by name without regard to case.
"""

from __future__ import annotations

import re
from typing import Any

from .policy import RECOVERY, SCHEMA_2, SUSPENDED_PEOPLE, Policy, validate_transition

LIMIT = 100
POLICY_FILE = "policy.json"
WORDS_LIMIT = 40
CUTS = ("history-unreadable", "history-unverified", "limit")
_NAME = re.compile(r"[A-Za-z0-9_-]{1,128}")
_LABEL = re.compile(r"(?=.*[^ ])[^\x00-\x1f\x7f]{1,128}")
_REQUEST = re.compile(r"[0-9a-f]{16}")


def _fold(text: str) -> str:
    return text.lower()


def _names(values: Any) -> list[str]:
    return sorted({v for v in values or () if type(v) is str and _NAME.fullmatch(v)}, key=_fold)


def _label(names: dict | None, key: Any) -> str:
    """The name shown for a credential id or a template id: its name when known and plain, else the id."""
    found = (names or {}).get(key)
    if type(found) is str and _LABEL.fullmatch(found):
        return found
    return key if type(key) is str and _NAME.fullmatch(key) else "(unnamed)"


def _diff(old: Any, new: Any) -> tuple[list[str], list[str]]:
    old, new = set(_names(old)), set(_names(new))
    return sorted(new - old, key=_fold), sorted(old - new, key=_fold)


def access_words(label: str, old: dict, new: dict, template_names: dict) -> list[str]:
    """What changed in one credential's access fields (a schema-2 assignment or relay record)."""
    out = []
    if old.get("owner") != new.get("owner") and type(new.get("owner")) is str and _NAME.fullmatch(new["owner"]):
        out.append(f"{label}: owner is now {new['owner']}")
    for field, added, removed in (("co_managers", "co-manager {} added", "co-manager {} removed"),
                                  ("people", "shared with {}", "no longer shared with {}"),
                                  ("suspended", "{} suspended", "{} no longer suspended")):
        more, fewer = _diff(old.get(field), new.get(field))
        out += [f"{label}: " + added.format(p) for p in more] + [f"{label}: " + removed.format(p) for p in fewer]
    more, fewer = _diff(old.get("templates"), new.get("templates"))
    out += [f"{label}: template {_label(template_names, t)} added" for t in more]
    out += [f"{label}: template {_label(template_names, t)} removed" for t in fewer]
    return out


def _computers(doc: dict) -> set[str]:
    return {f"{p}/{c}" for p, r in (doc.get("people") or {}).items() if isinstance(r, dict)
            for c in (r.get("computers") or {}) if _NAME.fullmatch(p) and _NAME.fullmatch(c)}


def _by_cid(doc: dict) -> dict:
    found: dict = {}
    for oid in sorted(doc.get("assignments") or {}):
        a = doc["assignments"][oid]
        if isinstance(a, dict) and type(a.get("cid")) is str:
            found.setdefault(a["cid"], a)
    return found


def _template_names(*docs: dict) -> dict:
    found = {}
    for doc in docs:
        for tid, t in (doc.get("templates") or {}).items():
            if isinstance(t, dict):
                found[tid] = t.get("name")
    return found


def words(old: dict | None, new: dict, names: dict | None = None) -> list[str]:
    """What new changed against old (the version before it; None for the trust root). names maps a
    credential id to its name where this computer knows it."""
    out: list[str] = []
    if old is None:
        out.append("team store created")
    else:
        if old.get("schema") != new.get("schema"):
            out.append("moved from groups to templates")
        more, fewer = _diff(old.get("people"), new.get("people"))
        out += [f"{p} admitted" for p in more] + [f"{p} removed" for p in fewer]
        more, fewer = sorted(_computers(new) - _computers(old), key=_fold), sorted(_computers(old) - _computers(new), key=_fold)
        out += [f"computer {c} admitted" for c in more] + [f"computer {c} removed" for c in fewer]
        more, fewer = _diff(old.get("administrators"), new.get("administrators"))
        out += [f"{p} made an administrator" for p in more] + [f"{p} no longer an administrator" for p in fewer]
        more, fewer = _diff(old.get(SUSPENDED_PEOPLE), new.get(SUSPENDED_PEOPLE))
        out += [f"{p} suspended everywhere" for p in more] + [f"{p} no longer suspended everywhere" for p in fewer]
        out += _group_words(old, new) + _template_words(old, new) + _credential_words(old, new, names)
    approved = set(new.get("applied_requests") or ()) - set((old or {}).get("applied_requests") or ())
    out += [f"request {r} approved" for r in sorted(approved) if type(r) is str and _REQUEST.fullmatch(r)]
    if len(out) > WORDS_LIMIT:
        out = out[:WORDS_LIMIT] + [f"and {len(out) - WORDS_LIMIT} more"]
    return out + [f"policy epoch {new.get('epoch')}"]


def _group_words(old: dict, new: dict) -> list[str]:
    if old.get("schema") == SCHEMA_2 or new.get("schema") == SCHEMA_2:
        return []
    out = []
    before, after = old.get("groups") or {}, new.get("groups") or {}
    more, fewer = _diff(before, after)
    out += [f"group {g} created" for g in more] + [f"group {g} removed" for g in fewer]
    for g in _names(set(before) & set(after)):
        added, removed = _diff(before[g], after[g])
        out += [f"{p} added to group {g}" for p in added] + [f"{p} removed from group {g}" for p in removed]
    added, retired = _diff(old.get("assignments"), new.get("assignments"))
    if added:
        out.append(f"{len(added)} object(s) assigned")
    if retired:
        out.append(f"{len(retired)} object(s) retired")
    return out


def _template_words(old: dict, new: dict) -> list[str]:
    if new.get("schema") != SCHEMA_2:
        return []
    out = []
    before = old.get("templates") or {} if old.get("schema") == SCHEMA_2 else {}
    after = new.get("templates") or {}
    labels = _template_names(old, new)
    for tid in sorted(after, key=lambda t: _fold(_label(labels, t))):
        t, was = after[tid], before.get(tid)
        if not isinstance(t, dict):
            continue
        name = _label({tid: t.get("name")}, tid)
        if not isinstance(was, dict):
            out.append(f"template {name} created")
            continue
        if was.get("name") != t.get("name"):
            out.append(f"template {_label({tid: was.get('name')}, tid)} renamed {name}")
        if sorted(_names(was.get("people"))) != sorted(_names(t.get("people"))):
            out.append(f"template {name}: people changed")
        if t.get("retired") and not was.get("retired"):
            out.append(f"template {name} retired")
    return out


def _credential_words(old: dict, new: dict, names: dict | None) -> list[str]:
    if new.get("schema") != SCHEMA_2:
        return []
    before = _by_cid(old) if old.get("schema") == SCHEMA_2 else {}
    after = _by_cid(new)
    labels = _template_names(old, new)
    out = []
    for cid in sorted(set(before) | set(after), key=lambda c: _fold(_label(names, c))):
        label = f"credential {_label(names, cid)}"
        if cid not in before:
            out.append(f"{label} added")
        elif cid not in after:
            out.append(f"{label} deleted")
        else:
            out += access_words(label, before[cid], after[cid], labels)
    return out


def _signer(policy: Policy, writer: Any) -> tuple[str | None, str | None, bool]:
    """(person, computer, recovery key) of a writer's signing key in policy."""
    who = policy.signers.get(writer) if isinstance(writer, str) else None
    if who is None:
        return None, None, False
    if who == RECOVERY:
        return None, None, True
    person, computer = who
    return (person if _NAME.fullmatch(person) else None), (computer if _NAME.fullmatch(computer) else None), False


def _row(repo: Any, commit: str, doc: Any, verified: bool) -> dict:
    epoch = doc.get("epoch") if isinstance(doc, dict) and type(doc.get("epoch")) is int else None
    return {"time": repo.commit_time(commit), "time_source": "git", "person": None, "computer": None,
            "recovery_key": False, "repository": "team", "epoch": epoch, "words": [f"policy epoch {epoch}"],
            "commit": commit, "verified": verified}


def policy_rows(repo: Any, trusted_hash: str | None, limit: int = LIMIT, names: dict | None = None) -> dict:
    """The verified policy history, newest first; see the module's description."""
    rows: list[dict] = []
    policies: dict[int, Policy] = {}
    try:
        commits = repo.commits(POLICY_FILE)
    except Exception:  # noqa: BLE001 - nothing of the text is kept
        return {"rows": [], "cut": "history-unreadable", "policies": {}}
    expected, cut = trusted_hash, None
    older = _read(repo, commits[0]) if commits else None
    for index, commit in enumerate(commits[:limit]):
        doc = older
        older = _read(repo, commits[index + 1]) if index + 1 < len(commits) else None
        if not isinstance(doc, dict):
            cut = "history-unreadable"
            break
        try:
            current = Policy(doc)
            if expected is not None and current.hash != expected:
                raise ValueError("hash")
            if current.epoch == 1:
                if not current.is_admin_key(doc["writer"]):
                    raise ValueError("writer")
                current.verify(doc, doc["writer"])
                before, old_doc = current, None
            else:
                if not isinstance(older, dict):
                    raise ValueError("older")
                before = Policy(older)
                validate_transition(before, doc)
                old_doc = older
            person, computer, recovery_key = _signer(before, doc["writer"])
        except Exception:  # noqa: BLE001 - unverified: shown with its epoch only, and the walk stops
            rows.append(_row(repo, commit, doc, False))
            cut = "history-unverified"
            break
        policies[current.epoch] = current
        row = _row(repo, commit, doc, True)
        row.update(person=person, computer=computer, recovery_key=recovery_key, words=words(old_doc, doc, names))
        rows.append(row)
        expected = doc.get("previous")
    else:
        if len(commits) > limit:
            cut = "limit"
    return {"rows": rows, "cut": cut, "policies": policies}


def _read(repo: Any, commit: str) -> Any:
    try:
        return repo.read_at(commit, POLICY_FILE)
    except Exception:  # noqa: BLE001 - an unreadable version stops the walk there
        return None
