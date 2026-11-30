"""The assignment page (design team-credential-relay.md, 8.7): `brain_secrets.py relay-page` on an
administrator's computer serves it on 127.0.0.1 until it is stopped (Ctrl+C).

Who can reach it: the address is 127.0.0.1 with a port the system picks, and the first visit needs
the random token printed with the address, which then lives in a cookie of that origin only (HttpOnly,
SameSite=Strict). Every change must also carry the token in a header, come from that same origin and
name that same host, so another site, a rebound DNS name or another user's browser cannot use it. One
change runs at a time. No value of any credential is read, held or shown: the page deals in names,
groups, states and public keys, and every change is signed with this computer's store key exactly as
the relay-* commands sign them."""

from __future__ import annotations

import hmac
import http.server
import json
import secrets
import threading
import urllib.parse
import webbrowser
from pathlib import Path
from typing import Any, Callable

from secret_store.errors import SecretStoreError

HTML = Path(__file__).with_name("page.html")
MAX_BODY = 10_000


class Page:
    """The page's state and actions, apart from HTTP so tests can drive them."""

    def __init__(self, load: Callable[[], dict], act: Callable[[dict], str]) -> None:
        self.load, self.act = load, act
        self.lock = threading.Lock()

    def handle(self, action: Any) -> dict:
        if not isinstance(action, dict) or action.get("kind") not in ("credential-group", "person-credential",
                                                                       "person-group"):
            raise SecretStoreError("unknown action")
        with self.lock:
            return {"result": self.act(action), "state": self.load()}


def make_handler(page: Page, token: str) -> type:
    class Handler(http.server.BaseHTTPRequestHandler):
        server_version = "relay-page"
        sys_version = ""

        def _origin(self) -> str:
            return f"http://127.0.0.1:{self.server.server_address[1]}"

        def _host_ok(self) -> bool:
            return self.headers.get("Host", "") == f"127.0.0.1:{self.server.server_address[1]}"

        def _cookie_ok(self) -> bool:
            for part in self.headers.get("Cookie", "").split(";"):
                name, _eq, value = part.strip().partition("=")
                if name == "relay_page" and hmac.compare_digest(value, token):
                    return True
            return False

        def _send(self, status: int, body: bytes, kind: str, extra: dict | None = None) -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.send_header("X-Frame-Options", "DENY")
            self.send_header("Content-Security-Policy", "default-src 'self'; style-src 'self' 'unsafe-inline'; "
                                                        "script-src 'self' 'unsafe-inline'; frame-ancestors 'none'")
            for name, value in (extra or {}).items():
                self.send_header(name, value)
            self.end_headers()
            self.wfile.write(body)

        def _json(self, status: int, data: Any) -> None:
            self._send(status, json.dumps(data).encode("utf-8"), "application/json")

        def do_GET(self) -> None:  # noqa: N802
            if not self._host_ok():
                return self._send(403, b"", "text/plain")
            parts = urllib.parse.urlsplit(self.path)
            given = urllib.parse.parse_qs(parts.query).get("t", [""])[0]
            if parts.path == "/" and given and hmac.compare_digest(given, token):
                # The page keeps the token for its own requests' header and drops it from the address bar.
                cookie = f"relay_page={token}; HttpOnly; SameSite=Strict; Path=/"
                return self._send(200, HTML.read_bytes(), "text/html; charset=utf-8", {"Set-Cookie": cookie})
            if not self._cookie_ok():
                return self._send(403, b"Open the address the command printed.", "text/plain")
            if parts.path == "/":
                return self._send(200, HTML.read_bytes(), "text/html; charset=utf-8")
            if parts.path == "/api/state":
                try:
                    return self._json(200, page.load())
                except (SecretStoreError, OSError) as error:
                    return self._json(500, {"error": str(error)})
            return self._send(404, b"", "text/plain")

        def do_POST(self) -> None:  # noqa: N802
            if not (self._host_ok() and self._cookie_ok() and self.headers.get("Origin") == self._origin()
                    and hmac.compare_digest(self.headers.get("X-Relay-Page", ""), token)):
                return self._json(403, {"error": "refused"})
            if urllib.parse.urlsplit(self.path).path != "/api/assign":
                return self._json(404, {"error": "no such action"})
            length = int(self.headers.get("Content-Length") or 0)
            if not 0 < length <= MAX_BODY:
                return self._json(400, {"error": "malformed"})
            try:
                action = json.loads(self.rfile.read(length))
                return self._json(200, page.handle(action))
            except (ValueError, SecretStoreError, OSError) as error:
                return self._json(400, {"error": str(error)})

        def log_message(self, *_args: Any) -> None:
            pass

    return Handler


def serve(page: Page, opener: Callable[[str], Any] = webbrowser.open, say: Callable[[str], None] = print) -> None:
    token = secrets.token_urlsafe(24)
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), make_handler(page, token))
    address = f"http://127.0.0.1:{server.server_address[1]}/?t={token}"
    say(f"The assignment page is at {address} (this computer only). Stop it with Ctrl+C.")
    opener(address)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()
    say("The assignment page is stopped.")


def relay_page(opener: Callable[[str], Any] = webbrowser.open) -> int:
    """The command: the administrator's team store, relay document and relay client, and the page."""
    import team_github

    from . import assign, document
    from .client import for_this_computer
    client, (team, _view, clone) = for_this_computer(admin=True)
    if team._identity().person not in team.policy.doc["administrators"]:
        raise SecretStoreError("only an administrator of the team store assigns credentials")
    team_repository = team_github.repository_of(team._remote_url())

    def read_relay() -> dict:
        document.pull(clone)
        return document.read(clone) or {}

    def change_relay(change: Callable[[dict], None], message: str) -> str:
        current = read_relay()
        team.open()
        document.verify(current, team.policy)
        new = document.next_version(current, team.policy, team._identity().ed25519, change)
        answer = client.admin("check", {"document": new})
        if not answer.get("ok"):
            raise SecretStoreError("the relay would refuse this change: " + str(answer.get("error", "unknown")))
        return document.write(clone, new, message)

    assigner = assign.Assigner(team, change_relay, read_relay)

    def load() -> dict:
        team.open()
        try:
            invited = team_github.pending(team_repository)
        except team_github.GitHubError:
            invited = []
        data = assign.state(team, read_relay(), client.admin("status"), invited)
        from secret_store.store_ops import find_brain_root
        data["invite_command"] = (f"cd {find_brain_root()}; python shared\\skills\\manage-credentials\\scripts\\"
                                  "brain_secrets.py invite --login LOGIN --group GROUP")
        return data

    def act(action: dict) -> str:
        on = action.get("on") is True
        if action["kind"] == "credential-group":
            return assigner.credential_group(str(action.get("credential")), str(action.get("group")), on)
        if action["kind"] == "person-credential":
            return assigner.person_credential(str(action.get("login")), str(action.get("credential")), on)
        return assigner.person_group(str(action.get("login")), str(action.get("group")), on)

    serve(Page(load, act), opener)
    return 0
