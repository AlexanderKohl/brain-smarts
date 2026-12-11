"""Enrolment protocol of the synced secrets store (design synced-secrets-repository.md, section 8).

1. The new computer makes its keys and writes a signed request under requests/: both public keys,
   the login, the repository id, the protocol version, a random challenge and an expiry ten
   minutes ahead.
2. An approver answers with a challenge encrypted to the new X25519 key; the new computer decrypts
   it and signs it back, proving it holds both private keys. The challenge itself never enters
   the repository: the approver keeps it in its own state folder and checks the signature.
3. Both computers derive four words (44 bits, BIP-39 list) from the canonical transcript and show
   them in a local window. The words are a check against a computer in the middle, not a secret.
   Three mismatches or the expiry end the attempt.
4. The approver's words window and terminal name the login and the computer being enrolled. In a
   team store, for a person the policy already names, the new computer receives everything that
   person can read, so the approver also types the login through confirm (vault review H2); a wrong or empty answer
   counts as a mismatch and enrols nothing. The one exception is informed: the caller's own words window has
   already stated this login's team reach in its body before the press, in this same run (own_computer.add_computer
   only); then no login is typed and the terminal says OWN_REACH once instead.
5. On a match the approver signs one commit: the policy change adding exactly that computer, a new
   revision of every object whose readers change (grants excepted) and the removal of the
   request files.

The files under requests/ hold public keys, hashes and an encrypted challenge only, never a secret.
Personal enrolment is approved by one of the person's computers or the recovery key; team
enrolment by an administrator."""

from __future__ import annotations

import base64
import binascii
import hashlib
import json
import os
import re
import secrets
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Callable

from . import canonical, hpke, keys, recovery, signing
from .errors import SecretStoreError
from .policy import NAME, _keys as policy_keys, object_hash, public_entry
from .store_ops import build_policy_change

PROTOCOL = 1
LIFETIME = 600  # ten minutes
SKEW = 60  # allowed clock difference between the two computers
MAX_MISMATCHES = 3
WORD_COUNT = 4  # 44 bits (decision 7 of the admin page plan)
_INFO = b"brain-secrets enrolment challenge v1"
_ID = re.compile(r"[0-9a-f]{16}")
REQUEST_FIELDS = frozenset({"schema", "type", "protocol", "repository", "login", "computer", "keys",
                            "challenge", "expires", "writer", "signature"})
# Since skill 2.2.0 a team request checked by key also names the trust root it was made against (plan credential-one-
# command-join-stage1-plan.md 8, finding 1): "root", the pinned fingerprint. Only that request carries it (stage 1
# review, finding 3): personal requests and ordinary words-window requests keep the 2.1.x field set, which a 2.1.x
# approver still accepts; a request without it enrols through the words window, and approve with expected= requires it.
ROOT = "root"
WRONG_ROOT = "enrolment request names another trust root than the one pinned here"
NO_ROOT = "the request does not name the store's trust root, so it cannot be checked by key; it needs the words window"
NOT_EXPECTED = "the request does not carry the computer and the keys just enrolled"
# The one plain line of the silent team step (card CARD-20261211-054345, C1): said only when approve is informed.
OWN_REACH = "Enrolling your computer {computer} in the team store: it gets everything {login} can read ({login} is {mark})."
EXPIRED_WORDS = "the enrolment request expired while the words were compared; start a new one"
EXPIRED_SILENT = ("the enrolment request expired before this computer could approve it; the new computer makes a new "
                  "one by itself")


def root_of(fingerprint: str | None) -> str | None:
    """A trust-root fingerprint as compared here: without spaces, lower case (a pin may be kept as displayed)."""
    return "".join(fingerprint.split()).lower() if isinstance(fingerprint, str) else None
ANSWER_FIELDS = frozenset({"schema", "type", "request", "enc", "sealed", "writer", "signature"})
PROOF_FIELDS = frozenset({"schema", "type", "request", "answer", "writer", "signature"})


def _b64(data: bytes) -> str:
    return base64.b64encode(data).decode("ascii")


def _unb64(value: Any) -> bytes:
    try:
        return base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError, TypeError):
        raise SecretStoreError("enrolment file malformed") from None


def _paths(rid: str) -> tuple[str, str, str]:
    if not isinstance(rid, str) or not _ID.fullmatch(rid):
        raise SecretStoreError("an enrolment request id is 16 hexadecimal characters")
    return f"requests/{rid}.json", f"requests/{rid}.answer.json", f"requests/{rid}.proof.json"


def _read(store, path: str) -> dict | None:
    file = store.clone / path
    return canonical.loads(file.read_bytes()) if file.exists() else None


def _my_sign_id(store) -> str:
    return keys.key_id(store._identity().ed25519.public_key())


REPLACED = "a newer request from the same login and computer replaced this one; nothing was enrolled"


class Replaced(SecretStoreError):
    """approve ended the attempt because a newer request of the same login and computer came: no
    mismatch is counted, and the caller follows the newer request with a fresh window."""


@dataclass(frozen=True)
class Expected:
    """What an approver that has just enrolled a person's own second computer in the personal store expects
    the same computer's team request to carry (plan 8, findings 1, 3): the computer's name, its public keys
    (the whole dictionary, both keys) and the fingerprint of the team's trust root as pinned here. A request
    that carries exactly these is approved without a words window; anything else is not a candidate."""
    computer: str
    keys: dict
    root: str

    def matches(self, req: dict) -> bool:
        return (req.get("computer") == self.computer and req.get("keys") == self.keys
                and ROOT in req and root_of(req[ROOT]) == root_of(self.root))


def _default_display(title: str, words: list[str], still_open: Callable[[], bool] | None = None) -> bool:
    from secret_window import show_words  # the scripts folder is on sys.path for the CLI
    return show_words(title, words, still_open=still_open)


def transcript_words(req: dict, ans: dict, proof: dict) -> list[str]:
    """WORD_COUNT BIP-39 words: the first 11 * WORD_COUNT bits of SHA-256 of the canonical transcript."""
    digest = hashlib.sha256(canonical.dumps({"request": req, "answer": ans, "proof": proof})).digest()
    bits = int.from_bytes(digest[:9], "big") >> (72 - 11 * WORD_COUNT)
    words = recovery.wordlist()
    return [words[(bits >> (11 * (WORD_COUNT - 1 - i))) & 0x7FF] for i in range(WORD_COUNT)]


def check_request(req: Any, repository: str, now: float) -> tuple[Any, Any]:
    """Shape, repository, protocol, expiry and self-signature of a request; its public keys."""
    if not isinstance(req, dict) or set(req) - {ROOT} != REQUEST_FIELDS or req["schema"] != 1 \
            or req["type"] != "enrol-request" or (ROOT in req and not isinstance(req[ROOT], str)):
        raise SecretStoreError("enrolment request malformed")
    if req["protocol"] != PROTOCOL:
        raise SecretStoreError("enrolment request has an unknown protocol version")
    if req["repository"] != repository:
        raise SecretStoreError("enrolment request is for another repository")
    if not all(isinstance(req[k], str) and NAME.fullmatch(req[k]) for k in ("login", "computer")):
        raise SecretStoreError("enrolment request names a malformed login or computer")
    expires = req["expires"]
    if isinstance(expires, bool) or not isinstance(expires, int) or expires > now + LIFETIME + SKEW:
        raise SecretStoreError("enrolment request has a malformed expiry")
    if now > expires:
        raise SecretStoreError("the enrolment request has expired; start a new one")
    x_pub, e_pub = policy_keys(req["keys"], "enrolment request")
    if req["writer"] != keys.key_id(e_pub) or len(_unb64(req["challenge"])) != 32:
        raise SecretStoreError("enrolment request malformed")
    signing.verify(req, e_pub)
    return x_pub, e_pub


# -- state the approver keeps on its own computer ------------------------------------------------
def _pending_path(store, rid: str) -> Path:
    return store.config["checkpoint_dir"] / "enrolment" / f"{store.policy.repository}-{rid}.json"


def _load_pending(store, rid: str) -> dict | None:
    path = _pending_path(store, rid)
    return json.loads(path.read_text("utf-8")) if path.exists() else None


def _save_pending(store, rid: str, state: dict) -> None:
    path = _pending_path(store, rid)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(state), "utf-8")


def _end(store, rid: str) -> None:
    _pending_path(store, rid).unlink(missing_ok=True)


# -- new computer -----------------------------------------------------------------------------------
def request(store, fingerprint: str | None = None, now: float | None = None, root: bool = False) -> str:
    """New computer: make (or reuse) its keys, open the repository pinning the trust root, and
    commit a signed request. root: name the pinned trust root in it, only for a request an approver
    checks by key (enrol_expected); otherwise the 2.1.x field set. Returns the request id (not secret)."""
    now = time.time() if now is None else now
    store._require_enabled()
    person, computer = store.config["person"], store.config["computer"]
    try:
        store._identity()
    except SecretStoreError:
        x, e = keys.generate_key_pairs()
        keys.store_private_keys(person, computer, x, e)
    store.open(fingerprint)
    ident = store._identity()
    if (person, computer) in store.policy.computers:
        raise SecretStoreError("this computer is already enrolled")
    rid = secrets.token_hex(8)
    body = {"schema": 1, "type": "enrol-request", "protocol": PROTOCOL, "repository": store.policy.repository,
            "login": person, "computer": computer,
            "keys": public_entry(ident.x25519.public_key(), ident.ed25519.public_key()),
            "challenge": _b64(os.urandom(32)), "expires": int(now) + LIFETIME, "writer": _my_sign_id(store)}
    if root and store._pinned:  # the trust root this request was made against (finding 1; review finding 3)
        body[ROOT] = root_of(store._pinned)
    signed = signing.sign(body, ident.ed25519)
    store._write(lambda: ({_paths(rid)[0]: signed}, "update"))
    return rid


def prove(store, rid: str, display: Callable[[str, list[str]], bool] | None = None,
          now: float | None = None) -> None:
    """New computer: decrypt the approver's challenge, sign it back, and show the words."""
    now = time.time() if now is None else now
    req_path, ans_path, proof_path = _paths(rid)
    store.open()
    req, ans = _read(store, req_path), _read(store, ans_path)
    if req is None or ans is None:
        raise SecretStoreError(f"enrolment {rid} has no request or no answer yet")
    check_request(req, store.policy.repository, now)
    if req["writer"] != _my_sign_id(store):
        raise SecretStoreError("this enrolment request was not made by this computer")
    if not isinstance(ans, dict) or set(ans) != ANSWER_FIELDS or ans["type"] != "enrol-answer" \
            or ans["request"] != object_hash(req):
        raise SecretStoreError("enrolment answer malformed")
    if not store.policy.is_admin_key(ans["writer"]):
        raise SecretStoreError("the enrolment answer is not signed by an approver of this repository")
    store.policy.verify(ans, ans["writer"])
    challenge = hpke.open_(_unb64(ans["enc"]), store._identity().x25519, _INFO, ans["request"].encode("ascii"),
                           _unb64(ans["sealed"]), hpke.AES_256_GCM)
    body = {"schema": 1, "type": "enrol-proof", "request": ans["request"], "answer": object_hash(ans),
            "writer": _my_sign_id(store)}
    signature = signing.sign({**body, "challenge": _b64(challenge)}, store._identity().ed25519)["signature"]
    proof = {**body, "signature": signature}
    store._write(lambda: ({proof_path: proof}, "update"))
    (display or _default_display)("Enrolment words", transcript_words(req, ans, proof))


# -- approver ---------------------------------------------------------------------------------------
def _check_approver(store, req: dict) -> None:
    if not store.policy.is_admin_key(_my_sign_id(store)):
        raise SecretStoreError("only an administrator may approve an enrolment (personal: one of the person's "
                               "computers or the recovery key)")
    if not store.team and req["login"] not in store.policy.doc["people"]:
        raise SecretStoreError("a personal repository enrols only its own person's computers")
    if (req["login"], req["computer"]) in store.policy.computers:
        raise SecretStoreError("that computer is already enrolled")
    if ROOT in req and root_of(req[ROOT]) != root_of(store._pinned):  # finding 1: the proof binds the trust root
        raise SecretStoreError(WRONG_ROOT)


def answer(store, rid: str, now: float | None = None) -> None:
    """Approver: check the request and commit a challenge encrypted to the new X25519 key."""
    now = time.time() if now is None else now
    req_path, ans_path, _proof = _paths(rid)
    store.open()
    req = _read(store, req_path)
    if req is None:
        raise SecretStoreError(f"there is no enrolment request {rid}")
    x_pub, _e = check_request(req, store.policy.repository, now)
    _check_approver(store, req)
    if _read(store, ans_path) is not None:
        raise SecretStoreError(f"enrolment {rid} was already answered and has ended or is open elsewhere; "
                               "start a new request")
    challenge = os.urandom(32)
    request_hash = object_hash(req)
    enc, sealed = hpke.seal(x_pub, _INFO, request_hash.encode("ascii"), challenge, hpke.AES_256_GCM)
    body = {"schema": 1, "type": "enrol-answer", "request": request_hash, "enc": _b64(enc),
            "sealed": _b64(sealed), "writer": _my_sign_id(store)}
    signed = signing.sign(body, store._identity().ed25519)
    # The hash of the answer issued is kept too (finding 1): approve checks the answer it is shown against it.
    _save_pending(store, rid, {"request": request_hash, "answer": object_hash(signed), "challenge": _b64(challenge),
                               "mismatches": 0})
    store._write(lambda: ({ans_path: signed}, "update"))


def identity_lines(store, login: str, computer: str) -> tuple[str, str | None]:
    """What the approver is told before the commit (vault review H2): the title of the words window,
    naming the login and the computer, and, for a person the policy already names, the confirm
    prompt saying what the new computer will read and asking for the login typed. None for a new
    person, whose computer reads only what the admission that follows gives them, and in a personal
    store, whose one person is the approver and whose computers all read the same. Names only."""
    title = f"Enrolment words: {login}/{computer}"
    if login not in store.policy.doc["people"]:
        return title + " (a new person)", None
    if not store.team:  # a personal store holds one person, who is the approver
        return f"{title}: another computer of yours", None
    mark = "an administrator" if login in store.policy.doc["administrators"] else "not an administrator"
    reach = f"this gives it everything {login} can read ({login} is {mark})"
    return f"{title}: {reach}", (f"Enrolling the computer {computer} for {login}: {reach}. "
                                 f"Type the login {login} to approve: ")


def _mismatch(store, rid: str, pending: dict, what: str) -> None:
    """A rejected comparison, words or typed login: counted, and the attempt ends at the third."""
    pending["mismatches"] += 1
    if pending["mismatches"] >= MAX_MISMATCHES:
        _end(store, rid)
        raise SecretStoreError("three mismatches: the enrolment has ended; start a new request")
    _save_pending(store, rid, pending)
    raise SecretStoreError(f"{what} ({pending['mismatches']} of {MAX_MISMATCHES})")


def approve(store, rid: str, display: Callable[[str, list[str]], bool] | None = None,
            now: float | None = None, clock: Callable[[], float] | None = None,
            confirm: Callable[[str], str] | None = None, say: Callable[[str], None] | None = None,
            replaced: Callable[[], bool] | None = None, expected: Expected | None = None,
            informed: bool = False) -> None:
    """Approver: verify the proof, show the words with the login and the computer, take the login
    typed through confirm when a team store's person already exists (vault review H2), then one commit enrolling
    the computer. Words that differ, or a typed login that is wrong or empty, count as one mismatch
    and enrol nothing. An existing person with no confirm to ask through enrols nothing either. The
    expiry is checked again once the window and the prompt close, so a comparison that ran past it
    enrols nothing. say, when given, receives the same names for the terminal. replaced, when given,
    says whether a newer request of the same login and computer has come: asked before the window,
    after it and before the commit, a True ends the attempt with Replaced, enrols nothing and counts
    no mismatch, so a window never approves a request other than the one it was opened for.
    expected, when given (the approver's own second computer, plan 8): the request must be from the
    approver's own login and carry exactly the expected computer, keys and trust root, else one
    mismatch and nothing enrolled; the typed login (confirm) stays. With expected and no display there
    is no words window; with both, the words window is shown in addition to that check, never instead.
    informed (needs expected): the caller's own words window stated this login's team reach in its body before the
    press, in this same run; only own_computer.add_computer passes it. Then no login is typed and OWN_REACH is said
    once before the commit. The expiry sentence names the path: EXPIRED_SILENT where no words window was shown."""
    if informed and expected is None:
        raise ValueError("informed needs expected")
    clock = clock or (time.time if now is None else (lambda: now))
    now = clock()
    paths = _paths(rid)
    store.open()
    pending = _load_pending(store, rid)
    if pending is None:
        raise SecretStoreError(f"enrolment {rid} is not open on this computer")
    req, ans, proof = (_read(store, p) for p in paths)
    if req is None or ans is None or object_hash(req) != pending["request"]:
        _end(store, rid)
        raise SecretStoreError(f"enrolment {rid} changed in the repository; it has ended")
    try:
        _x, e_pub = check_request(req, store.policy.repository, now)
        _check_approver(store, req)
    except SecretStoreError:
        _end(store, rid)
        raise
    if proof is None:
        raise SecretStoreError("the new computer has not answered the challenge yet")
    if not isinstance(proof, dict) or set(proof) != PROOF_FIELDS or proof["type"] != "enrol-proof" \
            or proof["request"] != pending["request"] or proof["answer"] != object_hash(ans) \
            or proof["writer"] != req["writer"]:
        raise SecretStoreError("enrolment proof malformed")
    if "answer" in pending and object_hash(ans) != pending["answer"]:
        _end(store, rid)
        raise SecretStoreError(f"the answer to enrolment {rid} is not the one this computer issued; it has ended")
    signing.verify({**proof, "challenge": pending["challenge"]}, e_pub)  # proves both private keys
    login, computer = req["login"], req["computer"]
    if expected is not None:
        if login != store.config["person"]:
            _mismatch(store, rid, pending, f"the request is from {login}, not your own login")
        if ROOT not in req:
            _mismatch(store, rid, pending, NO_ROOT)
        if not expected.matches(req):
            _mismatch(store, rid, pending, NOT_EXPECTED)
    title, prompt = identity_lines(store, login, computer)
    if informed:  # the reach was in our own words window's body before the press, in this same run (C8)
        prompt = None
    if prompt is not None and confirm is None:
        raise SecretStoreError(f"{login} already has computers here, so approving needs the login typed, and "
                               "this caller has no prompt to type it in; nothing was enrolled")

    def check_replaced() -> None:
        if replaced is not None and replaced():
            _end(store, rid)
            raise Replaced(REPLACED)

    check_replaced()
    if informed and say is not None:  # the one plain line of the silent cell; nowhere else
        mark = "an administrator" if login in store.policy.doc["administrators"] else "not an administrator"
        say(OWN_REACH.format(computer=computer, login=login, mark=mark))
    silent = expected is not None and display is None
    if say is not None and not silent:  # the words window's title, said only where that window is shown
        say(title)
    words = transcript_words(req, ans, proof)
    if silent:
        shown = True  # checked by key, computer and trust root above: no window (finding 1)
    elif display is not None:
        shown = display(title, words)
    else:
        shown = _default_display(title, words, (lambda: not replaced()) if replaced is not None else None)
    check_replaced()  # a window closed by a newer request is not a mismatch
    if shown is not True:
        _mismatch(store, rid, pending, "the words did not match")
    if prompt is not None and str(confirm(prompt) or "").strip() != login:
        check_replaced()
        _mismatch(store, rid, pending, f"the login typed was not {login}; nothing was enrolled")
    check_replaced()
    if clock() > req["expires"]:
        _end(store, rid)
        raise SecretStoreError(EXPIRED_SILENT if silent else EXPIRED_WORDS)

    def change(doc: dict) -> None:
        record = doc["people"].setdefault(login, {"computers": {}, "disabled_refresher": []})
        if computer in record["computers"]:
            raise SecretStoreError("that computer is already enrolled")
        record["computers"][computer] = req["keys"]

    def build() -> tuple[dict, str]:
        files = build_policy_change(store.policy, store.checkpoint.objects, change, store._identity().ed25519,
                                    lambda oid: store._open_object(store._tree_object(oid, store.checkpoint)))
        files.update({path: None for path in paths})
        return files, "policy"

    store._write(build)
    _end(store, rid)


def approve_step(store, rid: str, display: Callable[[str, list[str]], bool] | None = None,
                 now: float | None = None, confirm: Callable[[str], str] | None = None,
                 say: Callable[[str], None] | None = None) -> str:
    """One command for the approver: answer a new request, or compare words and approve an
    answered one (confirm and say passed to approve). Returns "answered" or "approved"."""
    store.open()
    if _load_pending(store, rid) is None:
        answer(store, rid, now)
        return "answered"
    approve(store, rid, display, now, confirm=confirm, say=say)
    return "approved"


def pending(store, now: float | None = None) -> list[dict]:
    """The enrolment requests waiting in the store's clone as last pulled (the caller opens the store):
    each well formed, unexpired and for a computer not yet enrolled, as {"id", "login", "computer",
    "expires", "stage", "existing", "administrator", "open_here"}. stage is "requested", "answered"
    or "proved"; existing says the policy already names the person (approval then needs the login
    typed); open_here says this computer answered it and holds its challenge. Names, ids and times
    only. Ordered by login, then computer, then id, as the People screen lists them."""
    now = time.time() if now is None else now
    folder = store.clone / "requests"
    found = []
    for path in folder.glob("*.json") if folder.is_dir() else []:
        rid = path.name[:-len(".json")]
        if not _ID.fullmatch(rid):
            continue  # an answer, a proof or a relay enrolment file
        try:
            req = _read(store, f"requests/{rid}.json")
            check_request(req, store.policy.repository, now)
        except (SecretStoreError, OSError, ValueError):
            continue
        login, computer = req["login"], req["computer"]
        if (login, computer) in store.policy.computers:
            continue
        stage = "proved" if (folder / f"{rid}.proof.json").exists() else \
            "answered" if (folder / f"{rid}.answer.json").exists() else "requested"
        found.append({"id": rid, "login": login, "computer": computer, "expires": req["expires"], "stage": stage,
                      "existing": login in store.policy.doc["people"],
                      "administrator": login in store.policy.doc["administrators"],
                      "open_here": _pending_path(store, rid).exists()})
    return sorted(found, key=lambda r: (r["login"], r["computer"], r["id"]))
