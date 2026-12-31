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
  codes.of_gate(problem) -> str   the STAGE2 code of one migrate_templates.gate problem (its text stays
                                  in the terminal)
  codes.of_request_state(reason) -> str | None   the STAGE2 code of request.stale's reason, or None

Stage 2 (design credential-admin-stage-2.md, packet 2D) adds STAGE2: the page's own results and
refusals of its in-process actions (templates, sharing, requests, the migration and the conditional
relay mutations), and RELAY: the fixed codes the relay refuses those mutations with.

Stage 3 (design credential-admin-stage-3.md, packet 3D) adds STAGE3, the relay 0.8.0 refusals, and
  codes.MOVE_STAGES, codes.HANDOVER_STATES   the stages a move and a handover report
  codes.stage(value, kind) -> str           value when it is a stage of kind, else "unregistered"

Stage 4 (design credential-admin-stage-4.md, decision 3a) adds UPDATE: the results and refusals of the page's
Install update job, and the typed event install-update that carries the job's result (UPDATE_RESULTS).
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
    "allow",              # the Allow window is open on this computer; the page offers no button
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
EVENT_KINDS = frozenset({"invitation", "one-line", "signin-disclosure", "rotate-after-removal", "install-update"})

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

# Stage 2 (packet 2D): the results and refusals of the page's in-process actions.
STAGE2 = frozenset({
    "unknown-action",         # no such action (forms.ACTIONS)
    "changed",                # the action was applied
    "unchanged",              # nothing needed to change
    "checked",                # the migration gate ran; its problems follow as codes
    "compared",               # the migration comparison is computed; its differences follow
    "requested",              # a member's change was written as a request for an administrator
    "applied-cleanup-pending",  # a relay approval is published; its request files go at the next cleanup
    "preview-changed",        # the request is not the one the preview showed: read it again
    "request-stale",          # a document the request was made against has changed since
    "request-expired",        # past its expires_at: the requester makes a new one
    "request-applied",        # a verified version names it as applied already
    "request-gone",           # the credential it is about no longer exists
    "request-invalid",        # the file does not verify
    "requester-suspended",    # a register request whose requester is suspended on a credential (R1)
    "not-compared",           # Publish without a comparison computed in this session
    "not-accepted",           # Publish before every difference was accepted
    "migration-nothing",      # gate: the team already shares through templates
    "migration-not-admin",    # gate: only an administrator migrates the team
    "migration-skill-old",    # gate: this computer runs an older credential skill
    "migration-relay-unknown",  # gate: the relay could not be reached, its version is unknown
    "migration-relay-old",    # gate: the relay runs an older version
    "migration-relay-invalid",  # gate: the relay refuses every call (policy-invalid)
    "migration-gate",         # gate: any other reason; the terminal names it
    "Stopped", "MovedOn", "HalfPublished",  # migrate_templates' own exceptions, by class name
})

# The relay's fixed refusals of the conditional mutations and the Stage 2 gate (relay 0.7.0), and of the
# handover's operation rows and the rotation-gated advance (relay 0.8.0, Stage 3 H4).
RELAY = frozenset({
    "condition-changed", "cid-mismatch", "not-manager", "not-admin", "unknown-credential",
    "migration-incomplete", "policy-invalid", "credential-not-serving", "disabled",
    "credential-held", "handover-operation-required", "not-rotated", "not-rotating", "operation-conflict",
})

# Stage 3 (design credential-admin-stage-3.md, packet 3D): the results and refusals of moves and the
# sign-in handover. "not-rotating" (RELAY) is also the page's own refusal of a provider that keeps its
# refresh token, before anything is fenced: the same meaning, so the same code.
STAGE3 = frozenset({
    "progressed",             # a move's or a handover's step ran; its stage follows (MOVE_STAGES, HANDOVER_STATES)
    "stage3-relay-old",       # the relay is older than 0.8.0: every move to or from it and every handover is off
    "no-operation",           # no open move or handover with that operation id on this computer
    "no-handover",            # the relay has no handover for this provider (only HighLevel is handed over)
    "no-cid",                 # the relay record has no credential id (schema 1): migrate first
    "source-changed",         # a move to the relay whose source changed after the copy: drop it, start again
    "other-copy-not-serving",  # 2.0.0: a delete of a moved copy whose other copy does not serve; DELETE ANYWAY
})

# A person-wide suspension or its clearing (brain_secrets_relay.suspend_person): each part done, in the
# order written, and the refusal when a part failed after others were done.
SUSPENSION = frozenset({
    "suspension-incomplete",  # a part failed; the parts done before it follow
    "switch-off",             # the relay's person switch turned off (the owner of private credentials)
    "switch-on",              # the person switch turned on again on clearing a person-wide suspension
    "switch-left-off",        # the switch is off, but no marker says a suspension did it: left off
    "suspension-marked",      # the team policy marks the person as suspended person-wide (written first)
    "suspension-unmarked",    # the marker removed (the last part of clearing)
    "relay-records-changed",  # the shared relay records changed (one relay.json version)
    "team-vault-changed",     # the team vault changed
})

# Stage 4 (design credential-admin-stage-4.md, decision 3a): the Install update job of the page.
UPDATE_RESULTS = ("install-running", "update-installed", "update-not-installed")  # the install-update event's result
UPDATE = frozenset({
    "install-running",        # another install or go-back holds install.lock: nothing was started
    "update-installed",       # the installed copy now names the offered version; it runs from the tray's next start
    "update-not-installed",   # nothing was installed: the version was not typed, nothing is newer, or the install
                              # stopped; the terminal says which
    "update-changed",         # the offer is not the one the page showed: read it again
    "no-installed-copy",      # this computer runs no installed copy yet (install/first.py once, from the checkout)
    "bad-commit",             # install-update --commit was not 40 lowercase hex: nothing was started
})

REGISTRY = frozenset(LIFECYCLE | REQUEST | LOAD | EVENT_KINDS | EXCEPTIONS | COMMIT_REFUSALS | STAGE2 | RELAY
                     | STAGE3 | SUSPENSION | UPDATE)

# The stages a move and a handover report with "progressed" (secret_store/move.py STAGES, LEGACY_STAGES and
# ENDS; secret_store/handover_record.py STATES, and "finished" once handover.py removes the record). They are
# states, as a relay row's state is, not codes; the page shows each with its own text. Since skill 2.0.0 a
# move copies, verifies, switches and stops: the old copy stays until you delete it. retire-committed and
# retire-on-GitHub are kept only to list a move a 1.4.0 computer left open; nothing writes them now.
MOVE_STAGES = ("copied", "verified", "switched", "retire-committed", "retire-on-GitHub", "finished", "dropped")
HANDOVER_STATES = ("fenced", "sealed", "sent", "tested", "activated", "retire-committed", "retired", "abandoned",
                   "recovery", "finished")


def stage(value: Any, kind: str) -> str:
    """value when it is a stage of kind ("move" or "handover"), else "unregistered" (the value is dropped)."""
    known = MOVE_STAGES if kind == "move" else HANDOVER_STATES if kind == "handover" else ()
    return value if type(value) is str and value in known else UNREGISTERED

_NAME = r"[A-Za-z0-9_][A-Za-z0-9_-]{0,127}"
_STORE_NAME = r"[A-Za-z0-9_-]{1,128}"  # every name the store takes (secret_store/policy.py NAME): may start with "-"
_FINGERPRINT = r"[0-9a-f]{4}( [0-9a-f]{4}){15}"
# The https form accepts what team_github.repository_of accepts (a trailing "/" included), within GitHub's
# own limits on an owner and a repository name.
_REPOSITORY = (r"(https://github\.com/[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}?(\.git)?/?"
               r"|git@github\.com:[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}?(\.git)?)")
_JOIN_ID = r"[0-9a-f]{16}"
_EXPECT = r"[0-9]{1,4}\.[0-9]{1,4}\.[0-9]{1,4}:[0-9a-f]{64}"
# The colleague's one line (brain_secrets._invite, card CARD-20261212-090217 C8): names, an address, the trust-root
# fingerprint as one word and the join id; nothing in it is secret.
_JOIN_COMMAND = (r"brain-vault join --login " + _NAME + r" --team " + _REPOSITORY + r" --team-fingerprint [0-9a-f]{64}"
                 r" --join " + _JOIN_ID)


def _param(pattern: str | None, many: bool = False, optional: bool = False, omit: bool = False) -> dict[str, Any]:
    """A parameter: a string matching pattern in full, a list of such strings, or (pattern None) a
    true or false value. omit (optional only): when absent it is left out of the checked event, so an
    event from an older command reads exactly as before."""
    spec = {"pattern": pattern, "list": many, "optional": optional}
    if omit:
        spec["omit"] = True
    return spec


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
    # trust root fingerprint and the team repository address setup_store.py --join takes; since skill 2.3.0
    # also the invitation's join id and the colleague's one line (optional: an older command sends neither).
    "invitation": {
        "login": _param(_NAME),
        "fingerprint": _param(_FINGERPRINT),
        "address": _param(_REPOSITORY),
        "join": _param(_JOIN_ID, optional=True, omit=True),
        "command": _param(_JOIN_COMMAND, optional=True, omit=True),
        "expect": _param(_EXPECT, optional=True, omit=True),  # 2.5.0: what first.py --expect takes
    },
    # What brain_secrets.py invitation gives the page (join_line.facts): the parts of the one line, each matched in full.
    "one-line": {
        "login": _param(_NAME),
        "origin": _param(_REPOSITORY),
        "origin_path": _param(r"[A-Za-z0-9-]{1,39}/[A-Za-z0-9._-]{1,100}"),
        "commit": _param(r"[0-9a-f]{40}"),
        "raw": _param(r"https://raw\.githubusercontent\.com/[A-Za-z0-9._/-]{1,300}"),
        "expect": _param(_EXPECT),
        "address": _param(_REPOSITORY),
        "fingerprint": _param(r"[0-9a-f]{64}"),
        "join": _param(_JOIN_ID),
        "sha_mac": _param(r"[0-9a-f]{64}"),
        "sha_windows": _param(r"[0-9a-f]{64}"),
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
    # The Install update job's result (operations.update_main): one of UPDATE_RESULTS, and the version the
    # installed copy names afterwards when it changed.
    "install-update": {
        "result": _param("|".join(UPDATE_RESULTS)),
        "version": _param(r"[0-9]+\.[0-9]+\.[0-9]+", optional=True),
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
            if not spec.get("omit"):
                checked[name] = None
            continue
        if not _matches(spec, value):
            return {"kind": UNREGISTERED}
        checked[name] = list(value) if spec["list"] else value
    return {"kind": kind, "params": checked}


_GATE = (("already shares through templates", "migration-nothing"),
         ("only an administrator migrates", "migration-not-admin"),
         ("runs credential skill", "migration-skill-old"),
         ("could not be reached", "migration-relay-unknown"),
         ("the relay is 0.5.3 or older", "migration-relay-old"),
         ("the relay runs", "migration-relay-old"),
         ("policy-invalid", "migration-relay-invalid"))


def of_gate(problem: Any) -> str:
    """The registered code of one gate problem (migrate_templates.gate); its text is dropped."""
    text = problem if type(problem) is str else ""
    return next((code for part, code in _GATE if part in text), "migration-gate")


def of_request_state(reason: Any) -> str | None:
    """The registered code of request.stale's reason (None: the request still holds); the text is
    dropped, the terminal and the requester's own command name it."""
    if reason is None:
        return None
    text = reason if type(reason) is str else ""
    if text == "applied already":
        return "request-applied"
    if text.startswith("expired"):
        return "request-expired"
    return "request-stale"
