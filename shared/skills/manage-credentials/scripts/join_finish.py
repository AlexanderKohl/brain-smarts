"""The end of the one-line join, on the new person's computer: connect each login that needs their own account, then read once
through every login they were given (design credential-one-line-join.md, 4.7 and 4.8).

finish(client, view, policy, person, connect=, say=) -> the logins that do not work yet, by name. It reads the verified team
policy and relay document for what the person may use. For a per-person login that names their account and is not connected,
connect(shown, account) shows the window (secret_window.show_connect: what connecting means, Connect, Not now) and only Connect
opens the relay's sign-in in the browser. A login made for an account is only ever connected to that account: the relay
refuses another. After that, one harmless read per login; its answer is dropped, only whether it came is said. A login whose
records live in the team store itself, not at the relay, is not read here: `brain-vault check` covers the store.

Nothing here grants anything, and no address, token or answer is printed."""
from __future__ import annotations

from typing import Any, Callable

WORKS = "{name}: works."
NOT_CONNECTED = "{name}: not connected yet. Paste the same line again when you want to connect {account}."
NO_ACCOUNT = "{name}: no account of yours is named for it. Ask your administrator to name one."
FAILED = "{name}: connected, but a first read did not work ({why}). Paste the same line again in a few minutes; if it stays, " \
         "tell your administrator."
NOT_TRIED = "{name}: ready. It has no read that could be tried here."
TITLES = {"google-ads": "Google Ads", "google-workspace": "Google", "highlevel": "HighLevel", "xero": "Xero"}  # as people say it
GOOGLE_ADS_TEST = "customers:listAccessibleCustomers"
# One read per provider that needs no id and changes nothing: (its host, path and query) inside the record's allowed calls.
READS = {"google-workspace": "https://www.googleapis.com/calendar/v3/users/me/calendarList?maxResults=1"}


def _field(record: Any, name: str, default: Any = None) -> Any:
    return record.get(name, default) if isinstance(record, dict) else getattr(record, name, default)


def usable(view: Any, policy: Any, person: str) -> list[tuple[str, Any]]:
    """(name, record) of each relay login the person may use now, by name."""
    from secret_store import access
    return [(name, record) for name, record in sorted(view.records.items()) if access.granted(policy, person, record)]


def read_once(client: Any, name: str, record: Any) -> str | None:
    """One harmless read; None when it came back, else why not. NotImplementedError when the provider has none."""
    from team_relay.client import RelayRefused, RelayUnreachable
    provider = _field(record, "provider")
    try:
        if provider == "highlevel":
            client.locations(name)
            return None
        url = READS.get(provider)
        hosts, test = _field(record, "hosts") or (), _field(record, "test")
        if url is None and test and hosts:
            url = f"https://{sorted(hosts)[0]}{test}"
        if url is None:
            rules = _field(record, "allow") or ()
            url = next((f"https://{sorted(hosts)[0]}{path}" for method, path in rules
                        if method == "GET" and path.endswith(GOOGLE_ADS_TEST)), None) if hosts else None
        if url is None:
            raise NotImplementedError(provider)
        status = client.call(name, "GET", url).status
        return None if 200 <= status < 300 else f"the provider answered {status}"
    except RelayRefused as error:
        return error.code
    except RelayUnreachable:
        return "the relay did not answer"


def finish(client: Any, view: Any, policy: Any, person: str, *, connect: Callable[[str, str], bool],
           signin: Callable[..., int] | None = None, say: Callable[[str], None] = print) -> list[str]:
    from secret_store import access
    from secret_store.errors import SecretStoreError
    if signin is None:
        from team_relay.commands import signin_with as signin
    left, lines = [], []
    logins = usable(view, policy, person)
    for name, record in logins:
        shown = TITLES.get(name, name)
        if _field(record, "per_person", False):
            account = access.account_requirement(record, person)
            if account is None:
                left.append(name)
                lines.append(NO_ACCOUNT.format(name=shown))
                continue
            try:
                connected = client.signin_status(name).get("state") == "serving"
                if not connected and connect(shown, account):
                    connected = signin(client, name) == 0
            except SecretStoreError as error:
                say(f"{shown}: {error}")
                connected = False
            if not connected:
                left.append(name)
                lines.append(NOT_CONNECTED.format(name=shown, account=account))
                continue
        try:
            why = read_once(client, name, record)
        except NotImplementedError:
            lines.append(NOT_TRIED.format(name=shown))
            continue
        if why is None:
            lines.append(WORKS.format(name=shown))
        else:
            left.append(name)
            lines.append(FAILED.format(name=shown, why=why))
    for line in lines or ["You have no login at the relay yet."]:  # together at the end, by name: what the person keeps
        say(line)
    return left
