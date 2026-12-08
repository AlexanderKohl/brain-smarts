"""The handover payload (design credential-admin-stage-3.md, H2): the fields a rotating sign-in hands
over to the relay, built from the sign-in's shared settings (read_shared), its grant (read_grant) and the
static record beside it, exactly as relay_move built them: HighLevel client_id, client_secret,
refresh_token, company_id, scope and redirect_uri.

Before anything is fenced the payload's keys are checked by the rule of the relay's providers.check_put
(PUT_RULES below is the copy of that rule: the fields a put may set, the fields a handover must hold, and
whether every refresh rotates the refresh token). A missing or disallowed field stops the handover,
naming the field. A provider that keeps its refresh token is never handed over (V): a move would leave two
live copies. A per-person sign-in (movable False: Xero, design credential-xero-relay-per-person.md 3.5) is
never handed over either: each person signs in at the relay. Messages name fields, never values."""

from __future__ import annotations

import hashlib
import os
from typing import Any

from secret_store import canonical, oauth_ops
from secret_store.errors import SecretStoreError

from . import revoke

DEFAULT_REDIRECT = "http://localhost:8766/oauth/callback"
# The relay's providers (relay/highlevel.py, relay/providers.py, relay/google_workspace.py, relay 0.8.0; relay/xero.py):
# fields a put may set, fields a handover put must hold (provider.required), provider.rotates, and movable
# (absent: True), False for a per-person sign-in, whose grant is the person's own at the relay.
PUT_RULES: dict[str, dict] = {
    "google-ads": {"fields": frozenset({"client_id", "client_secret", "developer_token"}),
                   "required": frozenset({"client_id", "client_secret", "refresh_token"}), "rotates": False},
    "google-workspace": {"fields": frozenset({"client_id", "client_secret"}),
                         "required": frozenset({"client_id", "client_secret", "refresh_token"}), "rotates": False},
    "highlevel": {"fields": frozenset({"client_id", "client_secret", "refresh_token", "company_id", "scope",
                                       "redirect_uri"}),
                  "required": frozenset({"client_id", "client_secret", "refresh_token", "company_id"}),
                  "rotates": True},
    # per person: the relay app's client alone is put; each person's refresh token comes from relay-signin
    "xero": {"fields": frozenset({"client_id", "client_secret"}),
             "required": frozenset({"client_id", "client_secret"}), "rotates": True, "movable": False},
}
KEEPS_TOKEN = ("This provider keeps its refresh token, so a move would leave two live copies. Sign in again at "
               "the relay, test it, then sign out here.")
PER_PERSON = "a per-person sign-in is never moved; each person runs relay-signin"
TOKEN_FIELDS = frozenset({"refresh_token"})  # what a recovery never restages (H3, R)


def check_provider(provider: Any) -> dict:
    """Step 0: the rule of a provider whose relay refresh requires rotation and which may be moved; any other is
    refused, a per-person one with PER_PERSON before anything reads BUILDERS (F6)."""
    rule = PUT_RULES.get(provider) if isinstance(provider, str) else None
    if rule is None:
        raise SecretStoreError(f"the relay has no handover for provider {provider!r}; only HighLevel is handed over")
    if rule.get("movable", True) is not True:
        raise SecretStoreError(PER_PERSON)
    if not rule["rotates"]:
        raise SecretStoreError(KEEPS_TOKEN)
    return rule


def check_put(provider: str, fields: Any) -> None:
    """The relay's put-field rule (providers.check_put), plus the fields a handover must hold."""
    rule = check_provider(provider)
    if not isinstance(fields, dict) or not fields:
        raise SecretStoreError("the handover payload is empty")
    bad = sorted(k for k in fields if k not in rule["fields"])
    if bad:
        raise SecretStoreError(f"the relay does not take the field {', '.join(bad)} for {provider}; nothing was fenced")
    missing = sorted(k for k in rule["required"] if not fields.get(k))
    if missing:
        raise SecretStoreError(f"the sign-in lacks {', '.join(missing)}; nothing was fenced")
    if not all(isinstance(v, str) for v in fields.values()):
        raise SecretStoreError("the handover payload holds a field that is not text")


def _highlevel(store: Any, signin: oauth_ops.SignIn) -> dict[str, str]:
    shared, grant = oauth_ops.read_shared(store, signin), oauth_ops.read_grant(store, signin)
    static = store.get_record(signin.entry, signin.group)
    return {"client_id": str(static.get("client_id", "")),
            "client_secret": str(revoke.find_token(grant, "client_secret") or ""),
            "refresh_token": str(revoke.find_token(grant, "refresh_token") or ""),
            "company_id": str(revoke.find_token(shared, "company_id") or ""),
            "scope": str(revoke.find_token(shared, "scope") or ""),
            "redirect_uri": os.environ.get("GHL_REDIRECT_URI", "").strip() or DEFAULT_REDIRECT}


BUILDERS = {"highlevel": _highlevel}


def build(store: Any, signin: oauth_ops.SignIn, provider: str) -> dict[str, str]:
    """The payload of signin for the relay provider, checked by the put-field rule (H2). Refused, naming
    the field, when a required field is missing or a field is not one the relay takes."""
    check_provider(provider)
    if not signin.mine:
        oauth_ops.refuse_other(signin)
    fields = BUILDERS[provider](store, signin)
    check_put(provider, fields)
    return fields


def client_fields(fields: dict[str, str]) -> dict[str, str]:
    """The client material of a payload, without the token: what a recovery restages (H3, R)."""
    return {k: v for k, v in fields.items() if k not in TOKEN_FIELDS}


def digest(fields: dict[str, str]) -> str:
    """The payload digest the relay keeps on the operation row (H4): sha256 of the canonical JSON, 64 hex.
    It identifies the payload for a retry; the relay treats it as opaque."""
    return hashlib.sha256(canonical.dumps(fields)).hexdigest()
