"""Policy document of the synced secrets store (design synced-secrets-repository.md, section 6):
shape checks, readers and writer authority by object id, transition validation and the trust root."""

from __future__ import annotations

import base64
import binascii
import copy
import hashlib
import hmac
import re
import secrets
from typing import Any

from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives.asymmetric.ed25519 import Ed25519PrivateKey, Ed25519PublicKey
from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PublicKey

from . import access, canonical, hpke, signing
from .errors import SecretStoreError
from .keys import key_id, raw_public

SCHEMA = 1
SCHEMA_2 = 2  # templates and per-person sharing (design credential-admin-stage-2.md, R1)
SCHEMAS = (SCHEMA, SCHEMA_2)
ASSIGNABLE_KINDS = frozenset({"static", "oauth", "grant"})
INDEX_PREFIX = "index-"
NAME = re.compile(r"[A-Za-z0-9_-]{1,128}")
HASH = re.compile(r"[0-9a-f]{64}")
FIELDS = frozenset({"schema", "type", "repository", "epoch", "previous", "people", "recovery", "groups",
                    "assignments", "refreshers", "retired", "administrators", "cites", "writer", "signature"})
FIELDS_2 = frozenset({"schema", "type", "repository", "epoch", "previous", "people", "recovery", "templates",
                      "assignments", "refreshers", "retired", "retired_cids", "administrators", "applied_requests",
                      "cites", "writer", "signature"})
ACCESS_FIELDS = access.ACCESS_FIELDS
ASSIGNMENT_FIELDS_2 = frozenset({"cid", "kind", *ACCESS_FIELDS})
PERSON_INDEX = INDEX_PREFIX + access.INDEX_PERSON_PREFIX  # index-p-<login> (L1)
REQUEST_ID = re.compile(r"[0-9a-f]{16}")
RECOVERY = ("", "recovery")  # signer identity of the recovery key; "" is never a valid login
ENDORSEMENT = "endorsement"  # the recovery key's signature over a trust root (section 5)
# Schema 2, optional (Stage 3 review, suspension): the people under a person-wide suspension, the marker
# brain_secrets_relay.suspend_person writes first on suspend and removes last on clearing. It grants and
# withholds nothing itself (suspension is each assignment's own list); it only says why the relay's person
# switch is off. Distinct enrolled logins, never an administrator.
SUSPENDED_PEOPLE = "suspended_people"


def object_hash(obj: Any) -> str:
    """Hex SHA-256 of the canonical bytes of a whole signed document (signature included)."""
    return hashlib.sha256(canonical.dumps(obj)).hexdigest()


def fingerprint(doc: dict[str, Any]) -> str:
    """The trust root fingerprint people compare on two screens: its hash in groups of four."""
    digest = object_hash(doc)
    return " ".join(digest[i:i + 4] for i in range(0, len(digest), 4))


def public_entry(x25519_public: X25519PublicKey, ed25519_public: Ed25519PublicKey) -> dict[str, str]:
    return {"x25519": base64.b64encode(raw_public(x25519_public)).decode("ascii"),
            "ed25519": base64.b64encode(raw_public(ed25519_public)).decode("ascii")}


def _require(condition: bool, message: str) -> None:
    if not condition:
        raise SecretStoreError("policy refused: " + message)


def _name(value: Any) -> bool:
    return isinstance(value, str) and NAME.fullmatch(value) is not None


def _hash(value: Any) -> bool:
    return isinstance(value, str) and HASH.fullmatch(value) is not None


def _int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _label(value: Any) -> bool:
    """A display name: 1 to 128 printable characters, not only spaces."""
    return isinstance(value, str) and 0 < len(value) <= 128 and value.isprintable() and bool(value.strip())


def _people(value: Any, people: dict) -> bool:
    """A list of distinct enrolled logins."""
    return isinstance(value, list) and all(isinstance(p, str) and p in people for p in value) \
        and len(set(value)) == len(value)


def _keys(entry: Any, label: str) -> tuple[X25519PublicKey, Ed25519PublicKey]:
    _require(isinstance(entry, dict) and set(entry) == {"x25519", "ed25519"}, f"{label} needs x25519 and ed25519 keys")
    try:
        x_raw = base64.b64decode(entry["x25519"], validate=True)
        e_raw = base64.b64decode(entry["ed25519"], validate=True)
        hpke.load_public_key(x_raw)  # refuses low-order and malformed points
        return X25519PublicKey.from_public_bytes(x_raw), Ed25519PublicKey.from_public_bytes(e_raw)
    except (SecretStoreError, binascii.Error, ValueError, TypeError):
        raise SecretStoreError(f"policy refused: {label} has a malformed public key") from None


class Policy:
    """A shape-checked policy document of schema 1 (groups) or schema 2 (templates, R1). Its
    signature and transition are checked separately."""

    def __init__(self, doc: Any):
        fields = FIELDS_2 if isinstance(doc, dict) and doc.get("schema") == SCHEMA_2 else FIELDS
        given = set(doc) - {SUSPENDED_PEOPLE} if fields is FIELDS_2 and isinstance(doc, dict) else doc
        _require(isinstance(doc, dict) and (set(given) == fields or (doc.get("epoch") == 1
                                                                     and set(given) == fields | {ENDORSEMENT})),
                 "unexpected or missing fields")
        _require(doc["schema"] in SCHEMAS and doc["type"] == "policy", "unknown schema or type")
        self.schema = doc["schema"]
        _require(_name(doc["repository"]), "repository id malformed")
        epoch = doc["epoch"]
        _require(_int(epoch) and epoch >= 1, "epoch malformed")
        _require(doc["previous"] is None if epoch == 1 else _hash(doc["previous"]), "previous hash malformed")
        self.doc, self.epoch, self.repository, self.hash = doc, epoch, doc["repository"], object_hash(doc)
        self.enc_keys: dict[str, X25519PublicKey] = {}
        self.sign_keys: dict[str, Ed25519PublicKey] = {}
        self.signers: dict[str, tuple[str, str]] = {}
        self.computers: dict[tuple[str, str], tuple[str, str]] = {}  # (person, computer) -> (enc id, sign id)
        self._add(RECOVERY, doc["recovery"], "recovery key")
        people = doc["people"]
        _require(isinstance(people, dict), "people malformed")
        for person, record in people.items():
            _require(_name(person) and isinstance(record, dict)
                     and set(record) == {"computers", "disabled_refresher"}
                     and isinstance(record["computers"], dict), "person malformed")
            for computer, entry in record["computers"].items():
                _require(_name(computer), "computer name malformed")
                self._add((person, computer), entry, f"computer {person}/{computer}")
            disabled = record["disabled_refresher"]
            _require(isinstance(disabled, list) and all(_name(c) for c in disabled)
                     and len(set(disabled)) == len(disabled), "disabled_refresher malformed")
        admins = doc["administrators"]
        _require(isinstance(admins, list) and all(_name(a) and a in people for a in admins)
                 and len(set(admins)) == len(admins), "administrators malformed")
        retired = doc["retired"]
        _require(isinstance(retired, dict) and all(_name(i) and _hash(h) for i, h in retired.items()), "retired malformed")
        assignments = doc["assignments"]
        _require(isinstance(assignments, dict), "assignments malformed")
        self.by_cid: dict[str, list[str]] = {}
        if self.schema == SCHEMA:
            self._shape_groups(doc, people)
        else:
            self._shape_templates(doc, people, admins)
        refreshers = doc["refreshers"]
        _require(isinstance(refreshers, dict), "refreshers malformed")
        self.oauth_refresher: dict[str, str] = {}
        for grant, r in refreshers.items():
            _require(_name(grant) and assignments.get(grant, {}).get("kind") == "grant", "refresher named for a non-grant")
            _require(isinstance(r, dict) and set(r) == {"person", "computer", "oauth"} and _name(r["person"])
                     and _name(r["computer"]) and (r["person"], r["computer"]) in self.computers,
                     f"refresher of {grant} malformed or unknown")
            _require(r["computer"] not in people[r["person"]]["disabled_refresher"], f"refresher of {grant} is disabled")
            # The grant is encrypted to its refresher: someone without access may never hold it.
            if self.schema == SCHEMA:
                _require(r["person"] in set(doc["groups"][assignments[grant]["group"]]) | set(admins),
                         f"refresher of {grant} is not a member of the grant's group")
                same = "group"
            else:
                _require(r["person"] in access.readers_v2(doc, assignments[grant]),
                         f"refresher of {grant} has no access to the grant's credential")
                same = "cid"
            oauth = assignments.get(r["oauth"]) if _name(r["oauth"]) else None
            _require(oauth is not None and oauth["kind"] == "oauth" and oauth[same] == assignments[grant][same]
                     and oauth.get("provider") == assignments[grant].get("provider")
                     and r["oauth"] not in self.oauth_refresher, f"refresher of {grant} names a bad oauth id")
            self.oauth_refresher[r["oauth"]] = grant
        _require(all(a["kind"] != "grant" or oid in refreshers for oid, a in assignments.items()), "a grant has no refresher")
        _require(isinstance(doc["cites"], list) and all(_hash(c) for c in doc["cites"]), "cites malformed")
        _require(isinstance(doc["writer"], str) and isinstance(doc["signature"], str), "writer or signature missing")

    def _shape_groups(self, doc: dict, people: dict) -> None:
        groups = doc["groups"]
        _require(isinstance(groups, dict) and all(
            _name(g) and isinstance(m, list) and all(_name(p) and p in people for p in m) and len(set(m)) == len(m)
            for g, m in groups.items()), "groups malformed")
        for oid, a in doc["assignments"].items():
            _require(_name(oid) and not oid.startswith(INDEX_PREFIX), "assignment id malformed")
            _require(oid not in doc["retired"], f"assignment {oid} reuses a retired id")
            # A sign-in's oauth and grant ids may record their provider when the sign-in is created
            # (design section 9); it never changes afterwards (validate_transition).
            _require(isinstance(a, dict) and (set(a) == {"group", "kind"} or (
                         set(a) == {"group", "kind", "provider"} and a.get("kind") in ("oauth", "grant")
                         and _name(a["provider"]))) and isinstance(a["group"], str)
                     and a["group"] in groups and isinstance(a["kind"], str) and a["kind"] in ASSIGNABLE_KINDS,
                     f"assignment {oid} malformed")

    def _shape_templates(self, doc: dict, people: dict, admins: list) -> None:
        templates = doc["templates"]
        _require(isinstance(templates, dict), "templates malformed")
        live_names: set[str] = set()
        for tid, t in templates.items():
            _require(_name(tid) and isinstance(t, dict) and set(t) == {"name", "people", "retired"}
                     and _label(t["name"]) and isinstance(t["retired"], bool) and _people(t["people"], people),
                     f"template {tid} malformed")
            if not t["retired"]:
                _require(t["name"].casefold() not in live_names, f"template name {t['name']} is used twice")
                live_names.add(t["name"].casefold())
        retired_cids = doc["retired_cids"]
        _require(isinstance(retired_cids, list) and all(_name(c) for c in retired_cids)
                 and len(set(retired_cids)) == len(retired_cids), "retired_cids malformed")
        requests = doc["applied_requests"]
        _require(isinstance(requests, list) and all(isinstance(r, str) and REQUEST_ID.fullmatch(r) for r in requests)
                 and len(set(requests)) == len(requests), "applied_requests malformed")
        if SUSPENDED_PEOPLE in doc:
            marked = doc[SUSPENDED_PEOPLE]
            _require(_people(marked, people) and marked == sorted(marked) and not set(marked) & set(admins),
                     "suspended_people malformed")
        for oid, a in doc["assignments"].items():
            _require(_name(oid) and not oid.startswith(INDEX_PREFIX), "assignment id malformed")
            _require(oid not in doc["retired"], f"assignment {oid} reuses a retired id")
            _require(isinstance(a, dict) and (set(a) == ASSIGNMENT_FIELDS_2 or (
                         set(a) == ASSIGNMENT_FIELDS_2 | {"provider"} and a.get("kind") in ("oauth", "grant")
                         and _name(a["provider"]))) and isinstance(a["kind"], str) and a["kind"] in ASSIGNABLE_KINDS
                     and _name(a["cid"]) and a["cid"] not in retired_cids
                     and isinstance(a["owner"], str) and a["owner"] in people
                     and all(_people(a[f], people) for f in ("co_managers", "people", "suspended")),
                     f"assignment {oid} malformed")
            _require(isinstance(a["templates"], list) and len(set(a["templates"])) == len(a["templates"])
                     and all(t in templates and not templates[t]["retired"] for t in a["templates"]),
                     f"assignment {oid} names an unknown or retired template")
            _require(not set(a["suspended"]) & set(admins), f"assignment {oid} suspends an administrator")
            self.by_cid.setdefault(a["cid"], []).append(oid)
        for cid, oids in self.by_cid.items():
            first = doc["assignments"][oids[0]]
            _require(all({f: doc["assignments"][o][f] for f in ACCESS_FIELDS} == {f: first[f] for f in ACCESS_FIELDS}
                         for o in oids), f"the objects of credential {cid} disagree on its access")
            kinds = sorted(doc["assignments"][o]["kind"] for o in oids)
            _require(kinds in (["static"], ["grant", "oauth"]), f"credential {cid} has an unexpected set of objects")
            oids.sort()

    def _add(self, who: tuple[str, str], entry: Any, label: str) -> None:
        x, e = _keys(entry, label)
        enc_id, sign_id = key_id(x), key_id(e)
        known = set(self.enc_keys) | set(self.sign_keys)
        _require(enc_id not in known and sign_id not in known and enc_id != sign_id, "a public key appears twice")
        self.enc_keys[enc_id], self.sign_keys[sign_id], self.signers[sign_id] = x, e, who
        self.computers[who] = (enc_id, sign_id)

    @property
    def recovery(self) -> tuple[str, str]:
        """(encryption key id, signing key id) of the recovery key."""
        return self.computers[RECOVERY]

    def is_admin_key(self, sign_id: Any) -> bool:
        who = self.signers.get(sign_id) if isinstance(sign_id, str) else None
        return who is not None and (who == RECOVERY or who[0] in self.doc["administrators"])

    def members(self, group: str) -> set[str]:
        """Group members; administrators are members of every group (section 6). Under schema 2 the
        label of an object (assignment()[0]) stands for its group: a credential id gives its readers,
        a person index label its person and every administrator."""
        if self.schema == SCHEMA:
            return access.members_v1(self.doc, group)
        if group in self.by_cid:
            return self.credential_people(group)
        login = group[len(access.INDEX_PERSON_PREFIX):] if group.startswith(access.INDEX_PERSON_PREFIX) else None
        if login in self.doc["people"]:
            return {login} | set(self.doc["administrators"])
        raise SecretStoreError(f"no credential or person {group} in the policy")

    # -- schema 2 -----------------------------------------------------------------------------
    def credential_people(self, cid: str) -> set[str]:
        """The people who read credential cid (access.readers_v2), administrators included."""
        return access.readers_v2(self.doc, self.doc["assignments"][self.by_cid[cid][0]])

    def credential_of(self, oid: str) -> str | None:
        a = self.doc["assignments"].get(oid) if isinstance(oid, str) else None
        return a.get("cid") if isinstance(a, dict) else None

    def managers(self, oid: str) -> set[str]:
        """Owner and co-managers of oid's credential who are not suspended (schema 2; empty under 1)."""
        a = self.doc["assignments"].get(oid) if isinstance(oid, str) else None
        if self.schema == SCHEMA or not isinstance(a, dict):
            return set()
        return access.managers_v2(self.doc, a)

    def reading_set(self, login: str) -> dict[str, list[str]]:
        """Schema 2: credential id -> its object ids, for every credential login reads (L1)."""
        if self.schema == SCHEMA or login not in self.doc["people"]:
            return {}
        return {cid: list(oids) for cid, oids in sorted(self.by_cid.items()) if login in self.credential_people(cid)}

    @staticmethod
    def person_index_id(login: str) -> str:
        return PERSON_INDEX + login

    def index_person(self, oid: Any) -> str | None:
        """The login whose person index oid is, under schema 2, or None."""
        if self.schema != SCHEMA_2 or not isinstance(oid, str) or not oid.startswith(PERSON_INDEX):
            return None
        login = oid[len(PERSON_INDEX):]
        return login if login in self.doc["people"] else None

    def assignment(self, oid: str) -> tuple[str, str]:
        """(group, kind) the policy gives an id; an index's group comes from its id. Under schema 2
        the first part is the credential id, or p-<login> for a person index."""
        if self.schema == SCHEMA_2:
            login = self.index_person(oid)
            if login is not None:
                return access.INDEX_PERSON_PREFIX + login, "index"
            if isinstance(oid, str) and oid in self.doc["assignments"]:
                a = self.doc["assignments"][oid]
                return a["cid"], a["kind"]
        elif isinstance(oid, str) and oid.startswith(INDEX_PREFIX):
            if oid[len(INDEX_PREFIX):] in self.doc["groups"]:
                return oid[len(INDEX_PREFIX):], "index"
        elif isinstance(oid, str) and oid in self.doc["assignments"]:
            a = self.doc["assignments"][oid]
            return a["group"], a["kind"]
        raise SecretStoreError(f"object {oid} is not assigned by the policy")

    def provider(self, oid: str) -> str | None:
        """The provider recorded in the assignment of a sign-in's oauth or grant id, or None."""
        a = self.doc["assignments"].get(oid) if isinstance(oid, str) else None
        return a.get("provider") if isinstance(a, dict) else None

    def assigned_ids(self, group: str) -> list[str]:
        if self.schema == SCHEMA_2:
            return list(self.by_cid.get(group, []))
        return sorted(o for o, a in self.doc["assignments"].items() if a["group"] == group)

    def refresher(self, oid: str) -> tuple[str, str] | None:
        """(person, computer) refreshing the sign-in a grant or oauth id belongs to, or None."""
        grant = oid if oid in self.doc["refreshers"] else self.oauth_refresher.get(oid)
        if grant is None:
            return None
        r = self.doc["refreshers"][grant]
        return r["person"], r["computer"]

    def refresher_sign_id(self, oid: str) -> str | None:
        who = self.refresher(oid)
        return None if who is None else self.computers[who][1]

    def _computers_of(self, people: set[str]) -> set[str]:
        return {enc for (person, _c), (enc, _s) in self.computers.items() if person in people}

    def readers_for(self, oid: str) -> list[str]:
        """Exact reader key ids: the group's computers and the recovery key; for a grant, its
        refresher computer and the recovery key only. Under schema 2 a credential's readers
        (access.readers_v2), and for a person index its person and every administrator."""
        group, kind = self.assignment(oid)
        if kind == "grant":
            return sorted({self.computers[self.refresher(oid)][0], self.recovery[0]})
        if self.schema == SCHEMA_2 and kind != "index":
            return sorted({self.recovery[0]} | self._computers_of(self.credential_people(group)))
        return sorted({self.recovery[0]} | self._computers_of(self.members(group)))

    def may_write(self, sign_id: Any, oid: str) -> bool:
        """Writer authority for a revision of oid under this policy (tombstones and refresher
        handovers are judged by accept.py). Schema 2 (R5): an administrator, the owner or a
        co-manager who is not suspended; the refresher computer of a sign-in for its paired oauth
        object (refresher_only, judged further by accept.py); a person index, administrators only."""
        who = self.signers.get(sign_id) if isinstance(sign_id, str) else None
        if who is None:
            return False
        group, kind = self.assignment(oid)
        if kind == "grant":
            return sign_id in (self.refresher_sign_id(oid), self.recovery[1])
        if self.schema == SCHEMA:
            return who == RECOVERY or who[0] in self.members(group)
        if who == RECOVERY or who[0] in self.doc["administrators"]:
            return True
        if kind == "index":
            return False
        return who[0] in self.managers(oid) or (kind == "oauth" and sign_id == self.refresher_sign_id(oid))

    def refresher_only(self, sign_id: Any, oid: str) -> bool:
        """Schema 2: the writer's only authority for oid is being its refresher computer, so the
        revision must be the refresher's operation (R5, F7) and nothing else."""
        if self.schema == SCHEMA or self.assignment(oid)[1] != "oauth" or sign_id != self.refresher_sign_id(oid):
            return False
        who = self.signers[sign_id]
        return not (who[0] in self.doc["administrators"] or who[0] in self.managers(oid))

    def verify(self, obj: dict[str, Any], sign_id: Any) -> None:
        if not isinstance(sign_id, str) or sign_id not in self.sign_keys:
            raise SecretStoreError("writer key is not in the policy")
        signing.verify(obj, self.sign_keys[sign_id])


def sign_policy(doc: dict[str, Any], private_key: Ed25519PrivateKey) -> dict[str, Any]:
    body = copy.deepcopy(doc)
    body["writer"] = key_id(private_key.public_key())
    return signing.sign(body, private_key)


def new_repository_id() -> str:
    return secrets.token_hex(16)


def endorsement_bytes(doc: dict[str, Any]) -> bytes:
    """What the recovery key endorses: the canonical trust root without endorsement and signature."""
    return canonical.dumps({k: v for k, v in doc.items() if k not in (ENDORSEMENT, "signature")})


def endorse(doc: dict[str, Any], recovery_signer: Ed25519PrivateKey) -> str:
    return base64.b64encode(recovery_signer.sign(endorsement_bytes(doc))).decode("ascii")


def check_endorsement(doc: Any, recovery_public: Ed25519PublicKey) -> None:
    """Refuse a trust root that does not name this recovery key or lacks its valid endorsement."""
    named = isinstance(doc, dict) and isinstance(doc.get("recovery"), dict) and doc["recovery"].get(
        "ed25519") == base64.b64encode(raw_public(recovery_public)).decode("ascii")
    _require(named, "the trust root does not name this recovery key")
    try:
        recovery_public.verify(base64.b64decode(doc.get(ENDORSEMENT), validate=True), endorsement_bytes(doc))
    except (InvalidSignature, binascii.Error, ValueError, TypeError):
        raise SecretStoreError("policy refused: the trust root has no valid endorsement by the recovery key") from None


def create_trust_root(people: dict, recovery: dict, groups: dict, administrators: list,
                      signer: Ed25519PrivateKey, repository: str | None = None,
                      recovery_signer: Ed25519PrivateKey | None = None) -> dict[str, Any]:
    """The first policy (epoch 1), signed by an administrator key it names and, when
    recovery_signer is given (while the recovery words are in memory), endorsed by the recovery key."""
    doc = {"schema": SCHEMA, "type": "policy", "repository": repository or new_repository_id(), "epoch": 1,
           "previous": None, "people": people, "recovery": recovery, "groups": groups, "assignments": {},
           "refreshers": {}, "retired": {}, "administrators": administrators, "cites": []}
    if recovery_signer is not None:
        doc["writer"] = key_id(signer.public_key())
        doc[ENDORSEMENT] = endorse(doc, recovery_signer)
    signed = sign_policy(doc, signer)
    load_trust_root(signed, fingerprint(signed))
    return signed


def load_trust_root(doc: Any, expected_fingerprint: str) -> Policy:
    """Pin a trust root after its fingerprint was compared on two screens."""
    root = Policy(doc)
    _require(root.epoch == 1, "a trust root has epoch 1 and no previous hash")
    _require(root.is_admin_key(doc["writer"]), "trust root is not signed by an administrator key it names")
    root.verify(doc, doc["writer"])
    if ENDORSEMENT in doc:
        check_endorsement(doc, root.sign_keys[root.recovery[1]])
    given = "".join(str(expected_fingerprint).split()).lower()
    _require(hmac.compare_digest(given.encode("ascii", "replace"), root.hash.encode("ascii")),
             "trust root fingerprint does not match")
    return root


def validate_transition(current: Policy, proposed: Any) -> Policy:
    """Section 6: epoch one higher, previous hash of the trusted policy, signed by an
    administrator key (the recovery key included) of the current trusted policy."""
    nxt = Policy(proposed)
    _require(nxt.repository == current.repository, "repository id changed")
    _require(nxt.epoch == current.epoch + 1, "epoch is not one higher than the trusted policy")
    _require(proposed["previous"] == current.hash, "previous hash does not match the trusted policy")
    _require(current.is_admin_key(proposed["writer"]), "not signed by an administrator of the current policy")
    current.verify(proposed, proposed["writer"])
    for oid, final in current.doc["retired"].items():
        _require(nxt.doc["retired"].get(oid) == final, f"retired id {oid} was changed or dropped")
    _require(nxt.schema >= current.schema, "a schema-2 policy never returns to schema 1")
    for oid in current.doc["assignments"]:
        _require(oid in nxt.doc["assignments"] or oid in nxt.doc["retired"], f"assignment {oid} removed without retiring it")
        if oid in nxt.doc["assignments"]:
            _require(_fixed(nxt, oid) == _fixed(current, oid) if nxt.schema == current.schema
                     else _fixed(nxt, oid)[1:] == _fixed(current, oid)[1:],
                     f"assignment {oid} changed its group, kind or provider")
    if current.schema == SCHEMA_2:
        _transition_2(current, nxt)
    # A grant stays bound to its oauth id for life; its refresher moves only through a release or a
    # supersession (accept.py). A new grant binds a new oauth id, never an existing one.
    for grant, r in nxt.doc["refreshers"].items():
        before = current.doc["refreshers"].get(grant)
        if before is not None:
            _require(r["oauth"] == before["oauth"], f"grant {grant} was rebound to another oauth id")
        else:
            _require(r["oauth"] not in current.doc["assignments"], f"grant {grant} is bound to an existing oauth id")
    return nxt


def _fixed(policy: Policy, oid: str) -> tuple:
    """What never changes in an assignment: (group or credential id, kind, provider). Schema 1
    compares the whole assignment, which is exactly these."""
    a = policy.doc["assignments"][oid]
    return a["group"] if policy.schema == SCHEMA else a["cid"], a["kind"], a.get("provider")


def _transition_2(current: Policy, nxt: Policy) -> None:
    """Schema 2 to 2 (R1): a template id is never dropped and a retired one never returns; a credential
    id that leaves the assignments is retired for good and never reused."""
    for tid, t in current.doc["templates"].items():
        _require(tid in nxt.doc["templates"], f"template {tid} was dropped instead of retired")
        _require(not t["retired"] or nxt.doc["templates"][tid]["retired"], f"retired template {tid} came back")
    retired = set(nxt.doc["retired_cids"])
    _require(set(current.doc["retired_cids"]) <= retired, "a retired credential id was dropped")
    for cid in set(current.by_cid) - set(nxt.by_cid):
        _require(cid in retired, f"credential {cid} left the policy without retiring its id")
    for cid in retired - set(current.doc["retired_cids"]):
        _require(cid not in nxt.by_cid, f"credential {cid} is retired while it is still assigned")
