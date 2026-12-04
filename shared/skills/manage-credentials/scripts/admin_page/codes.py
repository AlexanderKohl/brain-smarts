"""Registered result codes and typed events of the admin page (design credential-admin-page.md 1.1).

The browser learns only codes from REGISTRY and events whose every parameter matches its pattern in
EVENTS. emit(value) returns value only when it is exactly a member of REGISTRY, else "unregistered";
the original value is never kept, returned or logged. No command output text and no exception text
reaches the browser through this module.

  codes.REGISTRY                  frozenset of every code the page may show
  codes.EVENTS                    {kind: {param: {"pattern", "list", "optional"}}}
  codes.emit(value) -> str        exact membership, else "unregistered"
  codes.of_exception(error) -> str   the error's `code` attribute when it has one, else its class
                                  name, then emit (a code that is not registered is "unregistered",
                                  never the class name instead)
  codes.check_event(kind, params) -> dict   {"kind", "params"} validated, else {"kind": "unregistered"}
  codes.Refused                   an exception carrying one registered code, for refusals of the page
"""

from __future__ import annotations

import re
from typing import Any

UNREGISTERED = "unregistered"

# The life of a job (1.1, 1.4).
LIFECYCLE = frozenset({
    "started",            # the job thread runs the command
    "window-open",        # the masked window or the words window is open on this computer
    "prompt",             # the command's own confirm prompt waits for the page
    "approve",            # the words window is open; the page's Approve or Reject answers it
    "finished",           # the command returned; the job carries its exit code
    "refused",            # the command raised; the job carries the reason code
    "cancelled",          # Cancel while the job waited for the page or a window
    "no-window",          # no window can be shown here (no tkinter or no display)
    "invitations-in-effect",  # a cancelled invite: the invitations already sent remain in effect
    UNREGISTERED,
})

# Refusals of a request by the page itself (1.7): forms, jobs and the listener.
REQUEST = frozenset({
    "unknown-form", "bad-field", "not-allowed", "no-spool", "job-running", "no-job", "wrong-prompt",
    "not-waiting", "bad-request", "bad-header", "bad-host", "bad-origin", "body-too-large",
    "rate-limited", "not-found", "session-ended",
})

# Loading a home on demand (1.7, packet 1C).
LOAD = frozenset({
    "store-not-configured", "store-unavailable", "clone-unavailable", "remote-refused", "verify-failed",
    "relay-not-reachable", "relay-refused", "not-administrator",
})

# The three typed events (1.1); the page renders each into fixed text.
EVENT_KINDS = frozenset({"invitation", "signin-disclosure", "rotate-after-removal"})

# Class names of the exceptions today's commands raise, shown when the exception has no code.
EXCEPTIONS = frozenset({
    "SecretStoreError", "IntegrityError", "RuleRefusal", "RefusedCommit", "MovedHead", "AdministratorStep",
    "Saved", "Held", "Unconfirmed", "RelayRefused", "RelayUnreachable", "CredentialError",
    "StaleAgentError", "BrokerUnavailable", "BrokerLocked", "GitHubError", "SetupError",
    "TokenEndpointError", "ValueError", "TypeError", "KeyError", "OSError", "PermissionError",
    "FileNotFoundError", "TimeoutError", "ConnectionError", "RuntimeError", "JSONDecodeError",
    "UnicodeDecodeError", "NoWindow", "SystemExit",
})

# The fixed refusal codes of commit acceptance (secret_store/accept_rules.py REFUSAL_CODES), which
# RuleRefusal and RefusedCommit carry in their `code` attribute. Kept as a literal so this module
# imports nothing from the store; a check compares it with the store's list.
COMMIT_REFUSALS = frozenset({
    "commit-shape", "commit-attributes", "commit-empty", "commit-file", "commit-path", "object-id-path",
    "object-shape", "object-repository", "object-chain", "object-retired", "object-tombstone",
    "object-assignment", "object-readers", "object-authority", "object-content", "oauth-fields",
    "index-content", "record-shape", "release", "supersession", "refresher-move", "completeness",
    "policy-checkpoint", "policy-transition", "checkpoint-chain", "trust-root", "unclassified",
})

REGISTRY = frozenset(LIFECYCLE | REQUEST | LOAD | EVENT_KINDS | EXCEPTIONS | COMMIT_REFUSALS)

_NAME = r"[A-Za-z0-9_][A-Za-z0-9_-]{0,127}"
_STORE_NAME = r"[A-Za-z0-9_-]{1,128}"  # every name the store takes (secret_store/policy.py NAME): may start with "-"
_FINGERPRINT = r"[0-9a-f]{4}( [0-9a-f]{4}){15}"
# The https form accepts what team_github.repository_of accepts (a trailing "/" included), within GitHub's
# own limits on an owner and a repository name.
_REPOSITORY = (r"(https://github\.com/[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}?(\.git)?/?"
               r"|git@github\.com:[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}?(\.git)?)")


def _param(pattern: str | None, many: bool = False, optional: bool = False) -> dict[str, Any]:
    """A parameter: a string matching pattern in full, a list of such strings, or (pattern None) a
    true or false value."""
    return {"pattern": pattern, "list": many, "optional": optional}


# Every parameter of every event, each matched in full (re.fullmatch); a list parameter matches each
# item and holds at most 200 items; a pattern of None takes only True or False. A parameter not named
# here, or a missing required one, fails.
# An index key team.remove returns: an entry name, then an optional "#field" and an optional
# "#grant". put_entry accepts any non-blank name; the page takes names of letters, digits, spaces and
# _ . , : / @ ( ) + - (names in use), and anything else reaches the page as unregistered while the
# terminal still prints the full list.
_INDEX_PART = r"(?=[^#]*[^ #])[A-Za-z0-9 _.,:/@()+-]{1,128}"
_INDEX_KEY = _INDEX_PART + r"(#" + _INDEX_PART + r"){0,2}"

EVENTS: dict[str, dict[str, dict[str, Any]]] = {
    # What _invite prints for the member (brain_secrets.print_event): the login invited, the team
    # trust root fingerprint and the team repository address setup_store.py --join takes.
    "invitation": {
        "login": _param(_NAME),
        "fingerprint": _param(_FINGERPRINT),
        "address": _param(_REPOSITORY),
    },
    # What relay_signin prints before its "Type yes" prompt: the fixed DISCLOSURE text of
    # team_relay/commands.py, for this credential. The page holds the text; only the name travels.
    "signin-disclosure": {
        "credential": _param(_NAME),
    },
    # What team.remove returns: the entry names whose provider secrets must be changed, computed from
    # access before the removal, for the person (and computer) removed. Every name is one the store
    # takes, so a name that starts with "-" reaches the page as the terminal prints it.
    "rotate-after-removal": {
        "login": _param(_STORE_NAME),
        "secrets": _param(_INDEX_KEY, many=True),
        "computer": _param(_STORE_NAME, optional=True),
    },
}

_MAX_ITEMS = 200


class Refused(Exception):
    """A refusal by the page with one registered code; its text is the code and nothing else."""

    def __init__(self, code: str) -> None:
        self.code = emit(code)
        super().__init__(self.code)


def emit(value: Any) -> str:
    """value when it is exactly a registered code, else "unregistered" (the value is dropped)."""
    return value if type(value) is str and value in REGISTRY else UNREGISTERED


def of_exception(error: BaseException) -> str:
    """The registered code of an exception: its `code` attribute where it has one (a relay's refused
    text included), else its class name; anything not registered is "unregistered"."""
    code = getattr(error, "code", None)
    if isinstance(error, SystemExit):
        return emit("SystemExit")
    if code is not None:
        return emit(code)
    return emit(type(error).__name__)


def _matches(spec: dict[str, Any], value: Any) -> bool:
    pattern = spec["pattern"]
    if pattern is None:
        return type(value) is bool
    if spec["list"]:
        return (isinstance(value, (list, tuple)) and len(value) <= _MAX_ITEMS
                and all(type(item) is str and re.fullmatch(pattern, item) for item in value))
    return type(value) is str and re.fullmatch(pattern, value) is not None


def check_event(kind: Any, params: Any) -> dict[str, Any]:
    """{"kind": kind, "params": {...}} when kind is registered and every parameter matches its
    pattern; else {"kind": "unregistered"}, with nothing of the original kept."""
    specs = EVENTS.get(kind) if type(kind) is str else None
    if specs is None or not isinstance(params, dict) or not all(type(k) is str for k in params):
        return {"kind": UNREGISTERED}
    if set(params) - set(specs):
        return {"kind": UNREGISTERED}
    checked: dict[str, Any] = {}
    for name, spec in specs.items():
        value = params.get(name)
        if value is None:
            if not spec["optional"]:
                return {"kind": UNREGISTERED}
            checked[name] = None
            continue
        if not _matches(spec, value):
            return {"kind": UNREGISTERED}
        checked[name] = list(value) if spec["list"] else value
    return {"kind": kind, "params": checked}
