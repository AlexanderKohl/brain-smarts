"""The listener and routes of the credential admin page (design credential-admin-page.md 1.1 to 1.5 and
1.7; packet 1D).

  server.main(argv, launched) -> int
      called by launch.py once the proof has passed (launched: launch.Launched). Serves the page on
      127.0.0.1 at a port the system picks, opens the browser with the one-time address, runs the
      window host (tkinter) on this, the main, thread and returns 0 when the session ends: Ctrl+C,
      or 10 minutes without deliberate activity while no job runs.

Routes (1.8 row 1D):

  GET  /?t=TOKEN                 the page, once: the token is spent atomically on the first visit and
                                 the response embeds the session value; no cookie is ever set
  GET  /static/*                 the fixed assets of STATIC: fixed content types, no path parameter, no
                                 state; the only routes served without the session header
  GET  /api/state                the inventory (inventory.load on demand; My computer's update offer,
                                 operations.Update), the forms, the commands not offered, the jobs
  POST /api/run                  {"form", "fields"}: forms.get(form).argv(fields, identity) started as
                                 a job (jobs.Runner); 400 with a code when refused, nothing runs
  GET  /api/jobs/ID              the job (schemas/job.json)
  POST /api/jobs/ID/answer       {"prompt", "text"}: only the waiting prompt's one-use id
  POST /api/jobs/ID/cancel       only while the job waits for the page or a window
  POST /api/assign               {"kind", ...}: one relay tick (team_relay/page.py), administrators
  POST /api/activity             pointer or keyboard activity on the page (1.5: polls do not count)
  POST /api/act                  {"action", "fields"}: one Stage 2 action (forms.ACTIONS), applied in this
                                 process by Operations under inventory.LOCK, never beside a job; the
                                 result is a registered code, with the comparison or the gate's codes
                                 for the migration (design credential-admin-stage-2.md, packet 2D); Stage 3's
                                 moves and handover steps (forms.STAGE3_ACTIONS) through operations.Moves
                                 answer "progressed" with the stage (design credential-admin-stage-3.md, 3D);
                                 Stage 4's Install update (forms.UPDATE) starts operations.update_main as a job

Every /api route needs X-Admin-Page with the session value. Every request needs the exact Host
127.0.0.1:PORT, every POST the exact Origin http://127.0.0.1:PORT. A bad request is answered 403 or
400 with a registered code, slowed down and rate-limited, and never ends the session.

What reaches the browser: names, kinds, homes, field names, people, computers, states, times,
registered codes (codes.emit), typed events validated by codes.EVENTS and a command's own confirm
prompt text. Never a value, never command output, never exception text: those stay in this terminal.
"""

from __future__ import annotations

import hmac
import http.server
import json
import os
import re
import secrets
import sys
import threading
import time
import traceback
import urllib.parse
import webbrowser
from pathlib import Path
from typing import Any, Callable

from . import codes, forms, inventory, jobs, launch, operations, windows
from .codes import Refused
from .operations import _grant, _condition, _difference, Operations

HERE = Path(__file__).resolve().parent
PAGE = HERE / "page.html"
STATIC = {
    "/static/page.js": ("page.js", "text/javascript; charset=utf-8"),
    "/static/screens.js": ("screens.js", "text/javascript; charset=utf-8"),
    "/static/moves.js": ("moves.js", "text/javascript; charset=utf-8"),
    "/static/page.css": ("page.css", "text/css; charset=utf-8"),
    "/static/explain.json": ("explain.json", "application/json; charset=utf-8"),
}
HEADER = "X-Admin-Page"
SESSION_MARK = b"__ADMIN_PAGE_SESSION__"
BODY_LIMIT = 10 * 1024
RECORD_BODY_LIMIT = 64 * 1024
RECORD_FORMS = ("relay-record",)
SOCKET_DEADLINE = 10
MAX_HANDLERS = 8
IDLE_LIMIT = 600
LAUNCHER_LIFETIME = 60
BAD_WINDOW = 10.0          # seconds over which bad requests are counted
BAD_LIMIT = 20             # bad requests in the window before every further bad one is 429
BAD_DELAY = 0.05           # each bad request waits this much per recent bad request, at most MAX_DELAY
MAX_DELAY = 0.5
PAGE_COMMANDS = ("admin-page", "relay-page")
CSP = ("default-src 'self'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; "
       "object-src 'none'; base-uri 'none'; form-action 'none'; frame-ancestors 'none'")
SECURITY_HEADERS = {
    "Cache-Control": "no-store",
    "Content-Security-Policy": CSP,
    "X-Content-Type-Options": "nosniff",
    "X-Frame-Options": "DENY",
    "Referrer-Policy": "no-referrer",
    "Cross-Origin-Opener-Policy": "same-origin",
    "Cross-Origin-Resource-Policy": "same-origin",
}


def _same(given: Any, wanted: str) -> bool:
    """Constant-time comparison that also takes text outside ASCII."""
    return type(given) is str and hmac.compare_digest(given.encode("utf-8", "surrogateescape"), wanted.encode("utf-8"))


# ---------------------------------------------------------------- the session

class Session:
    """The one-time token of the opened address, the session value the page sends in X-Admin-Page,
    and the idle clock (1.5)."""

    def __init__(self, idle_limit: float = IDLE_LIMIT, clock: Callable[[], float] = time.monotonic) -> None:
        self.token, self.value = secrets.token_urlsafe(32), secrets.token_urlsafe(32)
        self.idle_limit, self.clock = idle_limit, clock
        self.spent = False
        self.last = clock()
        self.ended = threading.Event()
        self._lock = threading.Lock()
        self._bad: list[float] = []
        self.on_spend: Callable[[], None] | None = None

    def spend(self, given: Any) -> bool:
        """True once: the first visit with the right token."""
        with self._lock:
            if self.spent or self.ended.is_set() or not _same(given, self.token):
                return False
            self.spent = True
        if self.on_spend is not None:
            self.on_spend()
        return True

    def valid(self, given: Any) -> bool:
        return self.spent and not self.ended.is_set() and _same(given, self.value)

    def touch(self) -> None:
        with self._lock:
            self.last = self.clock()

    def idle(self, busy: bool) -> bool:
        """True when the session has been idle too long; a running job counts as activity."""
        with self._lock:
            now = self.clock()
            if busy:
                self.last = now
                return False
            return now - self.last >= self.idle_limit

    def end(self) -> None:
        self.ended.set()

    def bad(self) -> float | None:
        """Record a bad request: the delay to answer it after, or None when it is to be refused 429."""
        with self._lock:
            now = self.clock()
            self._bad = [t for t in self._bad if now - t < BAD_WINDOW]
            self._bad.append(now)
            if len(self._bad) > BAD_LIMIT:
                return None
            return min(MAX_DELAY, BAD_DELAY * len(self._bad))


# ---------------------------------------------------------------- where the data comes from

class Sources:
    """Today's sources: the team and personal stores, the relay clone and client, the invited logins
    and the relay assigner. Each is built on demand; one that cannot be built is None, and the
    inventory shows that home with its code and terminal command (1.7)."""

    def __init__(self) -> None:
        self._client: Any = None

    def _stores(self) -> tuple[Any, Any]:
        from secret_store.store import SecretStore
        from secret_store.team import TeamStore
        stores = []
        for factory in (TeamStore, SecretStore):
            try:
                stores.append(factory())
            except Exception:  # noqa: BLE001 - not configured here: the home says so
                traceback.print_exc(file=sys.stderr)
                stores.append(None)
        return stores[0], stores[1]

    def _relay(self) -> tuple[Any, Any]:
        from team_relay import document
        try:
            clone = document.clone_path()
        except Exception:  # noqa: BLE001
            return None, None
        if self._client is None and (Path(clone) / ".git").is_dir():
            try:
                from team_relay.client import for_this_computer
                self._client = for_this_computer(admin=True)[0]
            except Exception:  # noqa: BLE001 - no relay client here: the relay home says so
                traceback.print_exc(file=sys.stderr)
                self._client = None
        return clone, self._client

    def load(self) -> dict:
        team, personal = self._stores()
        clone, client = self._relay()

        def invited() -> list[str]:
            import team_github
            return team_github.pending(team_github.repository_of(team._remote_url()))

        return inventory.load(team, personal, clone, client, invited if team is not None else [])

    def assigner(self) -> Any:
        from team_relay import page
        return page.for_this_computer()

    def operations(self) -> "Operations":
        return Operations()

    def moves(self, ops: "Operations") -> "operations.Moves":
        return operations.Moves(ops)


# ---------------------------------------------------------------- Stage 2 actions (packet 2D)


REGISTER = "page-register"  # the job command of a member's register request; never one of today's commands
MOVE = "page-move"  # the job command of a move off the relay (Stage 3): the values typed afresh


def register_main(argv: list[str], ask: Callable[..., Any], store_factory: Callable[[], Any] | None = None,
                  make: Callable[..., Any] | None = None) -> int:
    """A member's register request (R4, G6) as a job: the values are typed into the masked window and
    go straight into the sealed staged object; only names leave this function."""
    name, fields = argv[1], argv[2:]
    answer = ask(f"Register {name}", list(fields))
    if answer is None:
        print("Cancelled; nothing was requested.", file=sys.stderr)
        return 1
    values = dict(answer[0] if isinstance(answer, tuple) else answer)
    answer = None  # noqa: F841 - the values are dropped once sealed
    if store_factory is None:
        from secret_store.team import TeamStore
        store_factory = TeamStore
    if make is None:
        from secret_store import request
        make = request.make
    path = make(store_factory().open(), "register", {"name": name, "kind": "static"}, values=values)
    values = None  # noqa: F841
    print(f"Request to register {name} written: {Path(str(path)).name}", file=sys.stderr)
    return 0


def page_main(real: Callable[..., Any] | None, update_root: Path | None = None) -> Callable[..., Any]:
    """The jobs' command: today's brain_secrets.main, the page's own register request, and Install update."""
    def main(argv: list[str], **hooks: Any) -> Any:
        if argv and argv[0] == REGISTER:
            return register_main(argv, hooks["ask"])
        if argv and argv[0] == MOVE:
            return operations.move_main(argv, hooks["ask"], hooks["confirm"])
        if update_root is not None and (argv == [operations.UPDATE_JOB]
                                        or (len(argv) == 3 and argv[:2] == [operations.UPDATE_JOB, "--commit"])):
            return operations.update_main(argv, hooks, real or jobs._default_main(), update_root)
        return (real or jobs._default_main())(argv, **hooks)
    return main


# ---------------------------------------------------------------- the routes, apart from HTTP

def _template(form: forms.Form, brain_root: str) -> str:
    """The form's command line, fields as placeholders (launch.command_line: the installed form once installed)."""
    argv = [form.command, *form.fixed]
    for f in form.fields:
        if f.rule == "flag":
            argv.append(f.flag)
        elif f.flag is None:
            argv.append(f.name.upper())
        else:
            argv += [f.flag, "FILE" if f.rule == "record" else f.name.upper()]
    return launch.command_line(argv, brain_root)


class App:
    """The page's state and actions; the handler only checks the request and calls these."""

    def __init__(self, sources: Any, runner: jobs.Runner, brain_root: Any, spool_dir: Path | None,
                 update: "operations.Update | None" = None) -> None:
        self.sources, self.runner = sources, runner
        self.update = update or operations.Update(None, None)  # Stage 4: the copied lines name the installed copy
        self.brain_root = str(self.update.root or brain_root)
        self.spool_dir = spool_dir
        self.identity: dict | None = None
        self.proof: dict | None = None      # the launch proof passed: the page runs only then
        self._spooled: list[Path] = []
        self._lock = threading.Lock()
        self.forms = {fid: {**form.describe(), "command_line": _template(form, self.brain_root)}
                      for fid, form in forms.REGISTRY.items()}
        self.not_offered = [{"command": name, "why": item["why"], "comes_with": item["comes_with"],
                             "command_line": launch.command_line(item["template"].split(), self.brain_root)}
                            for name, item in sorted(forms.NOT_OFFERED.items())]
        self.actions = {aid: a.describe() for aid, a in forms.ACTIONS.items()}
        self.operations: Any = None
        self.command_line_only = [{"command": name, "why": item["why"],
                                   "command_line": launch.command_line(item["template"].split(), self.brain_root)}
                                  for name, item in sorted(forms.COMMAND_LINE_ONLY.items())]

    # reads

    def state(self) -> dict:
        self.sweep()
        try:
            data = self.sources.load()
        except Exception as error:  # noqa: BLE001 - the terminal has the text; the page a code
            traceback.print_exc(file=sys.stderr)
            raise Refused(codes.of_exception(error)) from None
        if isinstance(data, dict) and isinstance(data.get("computer"), dict):
            if self.proof is not None:
                data["computer"]["proof"] = dict(self.proof)
            data["computer"]["update"] = self.update.state()  # Stage 4, decision 3a: the offer, never an install
        identity = data.get("identity") if isinstance(data, dict) else None
        if isinstance(identity, dict):
            with self._lock:
                self.identity = dict(identity)
        return {"inventory": data, "forms": self.forms, "actions": self.actions, "not_offered": self.not_offered,
                "command_line_only": self.command_line_only, "jobs": self.runner.recent(),
                "busy": self.runner.busy, "idle_limit": IDLE_LIMIT}

    def _identity(self) -> dict:
        with self._lock:
            identity = self.identity
        if identity is None:
            self.state()
            with self._lock:
                identity = self.identity
        if identity is None:
            raise Refused("not-allowed")
        return identity

    # jobs

    def run(self, body: Any, size: int) -> dict:
        if not isinstance(body, dict) or set(body) - {"form", "fields"}:
            raise Refused("bad-request")
        form = forms.get(body.get("form"))
        if size > BODY_LIMIT and form.id not in RECORD_FORMS:
            raise Refused("body-too-large")
        if self.runner.busy:
            raise Refused("job-running")
        fields = body.get("fields") or {}
        argv = form.argv(fields, self._identity(), spool=self._spool if self.spool_dir else None)
        shown = {k: v for k, v in fields.items() if k != "record"} if isinstance(fields, dict) else {}
        if isinstance(fields, dict) and "record" in fields:
            shown["record"] = "(given)"
        return self.runner.start(form.id, argv, shown)

    def job(self, job_id: str) -> dict:
        self.sweep()
        return self.runner.get(job_id)

    def answer(self, job_id: str, body: Any) -> dict:
        if not isinstance(body, dict) or set(body) != {"prompt", "text"}:
            raise Refused("bad-request")
        return self.runner.answer(job_id, body["prompt"], body["text"])

    def cancel(self, job_id: str, body: Any) -> dict:
        if body not in (None, {}):
            raise Refused("bad-request")
        return self.runner.cancel(job_id)

    def assign(self, body: Any) -> dict:
        """One relay tick, administrators only, never beside a job; the result is changed, unchanged
        or refused with its registered code."""
        if not self._identity().get("administrator"):
            raise Refused("not-allowed")
        if self.runner.busy:
            raise Refused("job-running")
        from team_relay import page
        try:
            action = page.check(body)
        except Exception:  # noqa: BLE001
            raise Refused("bad-request") from None
        with inventory.LOCK:
            try:
                result = page.act(self.sources.assigner(), action)
            except Exception as error:  # noqa: BLE001 - the terminal has the text
                traceback.print_exc(file=sys.stderr)
                return {"result": "refused", "code": codes.of_exception(error)}
        return {"result": result if result in ("changed", "unchanged") else "refused"}

    def act(self, body: Any) -> dict:
        """One Stage 2 action (forms.ACTIONS), never beside a job; the result is a registered code. The
        operations object lives for the session, so a comparison computed by Compare is the one Publish
        publishes; the stores it holds are opened again by every store function."""
        if not isinstance(body, dict) or set(body) - {"action", "fields"}:
            raise Refused("bad-request")
        if body.get("action") == forms.UPDATE.id:  # Stage 4: this login's own copy, store or not
            values = forms.UPDATE.check(body.get("fields"), None)  # runner.start refuses beside a job
            return {"result": "started", "job": self.runner.start(forms.UPDATE.id, self.update.check(values), values)}
        found = forms.action(body.get("action"))
        identity = self._identity()
        values = found.check(body.get("fields"), identity)
        if self.runner.busy:
            raise Refused("job-running")
        if found.id == "register-request":
            if identity.get("administrator"):
                raise Refused("not-allowed")  # an administrator adds at once (the put forms)
            job = self.runner.start(found.id, [REGISTER, values["name"], *values["fields"]],
                                    {"name": values["name"], "fields": list(values["fields"])})
            return {"result": "started", "job": job}
        if found.id in forms.STAGE3_ACTIONS:
            return self._stage3(found.id, values, identity)
        with inventory.LOCK:
            try:
                if self.operations is None:
                    self.operations = self.sources.operations()
                result = self.operations.run(found.id, values, self._identity())
            except Refused:
                raise
            except Exception as error:  # noqa: BLE001 - the terminal has the text; the page a code
                traceback.print_exc(file=sys.stderr)
                return {"result": "refused", "code": codes.of_exception(error)}
        out: dict[str, Any] = {"result": codes.emit(result.get("result"))}
        if "code" in result:
            out["code"] = codes.emit(result["code"])
        if "parts" in result:  # a person-wide suspension: every part done, as a registered code
            out["parts"] = [codes.emit(p) for p in result["parts"]]
        if "problems" in result:
            out["problems"] = [codes.emit(p) for p in result["problems"]]
        if "comparison" in result:
            out["comparison"] = result["comparison"]
        return out

    def _stage3(self, action: str, values: dict, identity: dict) -> dict:
        """One move or handover step (packet 3D), never beside a job. A move off the relay is a job: its
        values are typed afresh into the masked window (MOVE)."""
        if action == "move-start" and values["source"] == "relay":
            if values["kind"] not in ("to-team", "to-personal") or not values.get("fields"):
                raise Refused("bad-field")
            job = self.runner.start(action, [MOVE, values["kind"], values["name"], values.get("group") or "",
                                             *values["fields"]], {k: values[k] for k in ("kind", "name", "fields")})
            return {"result": "started", "job": job}
        with inventory.LOCK:
            try:
                if getattr(self, "moves", None) is None:
                    self.moves = self.sources.moves(self.operations or self.sources.operations())
                result = self.moves.run(action, values, identity)
            except Refused:
                raise
            except Exception as error:  # noqa: BLE001 - the terminal has the text; the page a code
                traceback.print_exc(file=sys.stderr)
                return {"result": "refused", "code": codes.of_exception(error)}
        return {"result": codes.emit(result.get("result")), "kind": result.get("kind"),
                "stage": codes.stage(result.get("stage"), result.get("kind")), "operation": result.get("operation")}

    # the pasted relay record

    def _spool(self, text: str) -> str:
        assert self.spool_dir is not None
        self.spool_dir.mkdir(parents=True, exist_ok=True, mode=0o700)
        path = self.spool_dir / f"record-{secrets.token_hex(8)}.json"
        descriptor = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
            handle.write(text)
        with self._lock:
            self._spooled.append(path)
        return str(path)

    def sweep(self, everything: bool = False) -> None:
        """Delete the spooled records once no job runs (the command has read them)."""
        if not everything and self.runner.busy:
            return
        with self._lock:
            spooled, self._spooled = self._spooled, []
        for path in spooled:
            try:
                path.unlink()
            except FileNotFoundError:
                pass
            except OSError:
                with self._lock:
                    self._spooled.append(path)


# ---------------------------------------------------------------- HTTP

class Listener(http.server.ThreadingHTTPServer):
    """127.0.0.1 only; at most MAX_HANDLERS requests at once, any more closed unanswered."""

    daemon_threads = True
    allow_reuse_address = False

    def __init__(self, handler: type) -> None:
        self.slots = threading.BoundedSemaphore(MAX_HANDLERS)
        super().__init__(("127.0.0.1", 0), handler)

    def process_request(self, request: Any, client_address: Any) -> None:
        if not self.slots.acquire(blocking=False):
            self.shutdown_request(request)
            return
        try:
            super().process_request(request, client_address)
        except BaseException:
            self.slots.release()
            raise

    def process_request_thread(self, request: Any, client_address: Any) -> None:
        try:
            super().process_request_thread(request, client_address)
        finally:
            self.slots.release()

    def handle_error(self, request: Any, client_address: Any) -> None:
        pass  # a broken connection: nothing to report, the session goes on


def make_handler(app: App, session: Session, page_bytes: bytes, assets: dict[str, tuple[bytes, str]]) -> type:
    """The request handler: checks Host, Origin, the session header and the body, then calls app."""

    class Handler(http.server.BaseHTTPRequestHandler):
        server_version = "admin-page"
        sys_version = ""
        protocol_version = "HTTP/1.0"
        timeout = SOCKET_DEADLINE

        def version_string(self) -> str:
            return self.server_version

        # answers

        def _send(self, status: int, body: bytes, kind: str) -> None:
            self.send_response(status)
            self.send_header("Content-Type", kind)
            self.send_header("Content-Length", str(len(body)))
            for name, value in SECURITY_HEADERS.items():
                self.send_header(name, value)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, status: int, data: Any) -> None:
            self._send(status, json.dumps(data, separators=(",", ":")).encode("utf-8"),
                       "application/json; charset=utf-8")

        def _refuse(self, status: int, code: str) -> None:
            """A bad request: slowed down, then refused with its code; the session stays."""
            delay = session.bad()
            if delay is None:
                self.close_connection = True
                return self._json(429, {"code": "rate-limited"})
            time.sleep(delay)
            self._json(status, {"code": codes.emit(code)})

        def _text(self, status: int, text: str) -> None:
            session.bad()
            self._send(status, text.encode("utf-8"), "text/plain; charset=utf-8")

        # checks

        def _port(self) -> int:
            return self.server.server_address[1]

        def _host_ok(self) -> bool:
            return self.headers.get_all("Host") == [f"127.0.0.1:{self._port()}"]

        def _origin_ok(self) -> bool:
            return self.headers.get_all("Origin") == [f"http://127.0.0.1:{self._port()}"]

        def _session_ok(self) -> bool:
            given = self.headers.get_all(HEADER) or []
            return len(given) == 1 and session.valid(given[0])

        def _body(self, path: str) -> tuple[Any, int]:
            """The JSON body, guarded: one Content-Length, no transfer coding, within the limit."""
            if self.headers.get("Transfer-Encoding") is not None:
                raise Refused("bad-request")
            lengths = self.headers.get_all("Content-Length") or ["0"]
            if len(lengths) != 1 or not lengths[0].isdigit() or len(lengths[0]) > 7:
                raise Refused("bad-request")
            length = int(lengths[0])
            limit = RECORD_BODY_LIMIT if path == "/api/run" else BODY_LIMIT
            if length > limit:
                raise Refused("body-too-large")
            if length == 0:
                return None, 0
            kind = (self.headers.get("Content-Type") or "").split(";")[0].strip().lower()
            if kind != "application/json":
                raise Refused("bad-request")
            raw = self.rfile.read(length)
            if len(raw) != length:
                raise Refused("bad-request")
            try:
                return json.loads(raw.decode("utf-8")), length
            except (UnicodeDecodeError, ValueError):
                raise Refused("bad-request") from None

        # GET

        def do_HEAD(self) -> None:  # noqa: N802
            self._refuse(405, "bad-request")

        def do_GET(self) -> None:  # noqa: N802
            if not self._host_ok():
                return self._refuse(403, "bad-host")
            parts = urllib.parse.urlsplit(self.path)
            if parts.path in assets and not parts.query:
                body, kind = assets[parts.path]
                return self._send(200, body, kind)
            if parts.path == "/":
                query = urllib.parse.parse_qs(parts.query, keep_blank_values=True)
                given = query.get("t", [])
                if set(query) == {"t"} and len(given) == 1 and session.spend(given[0]):
                    return self._send(200, page_bytes.replace(SESSION_MARK, session.value.encode("ascii")),
                                      "text/html; charset=utf-8")
                return self._text(403, "This address has been used or is wrong. The page stays open in the tab "
                                       "that opened it; for a new address, stop the command (Ctrl+C) and run "
                                       "it again.")
            if not self._session_ok():
                if session.ended.is_set():
                    return self._refuse(403, "session-ended")
                return self._refuse(403, "bad-header")
            if parts.query:
                return self._refuse(400, "bad-request")
            try:
                if parts.path == "/api/state":
                    return self._json(200, app.state())
                job_id = _job_route(parts.path, "")
                if job_id is not None:
                    return self._json(200, app.job(job_id))
            except Refused as refused:
                return self._json(400, {"code": refused.code})
            return self._refuse(404, "not-found")

        # POST

        def do_POST(self) -> None:  # noqa: N802
            if not self._host_ok():
                return self._refuse(403, "bad-host")
            if not self._origin_ok():
                return self._refuse(403, "bad-origin")
            if not self._session_ok():
                if session.ended.is_set():
                    return self._refuse(403, "session-ended")
                return self._refuse(403, "bad-header")
            parts = urllib.parse.urlsplit(self.path)
            if parts.query:
                return self._refuse(400, "bad-request")
            path = parts.path
            try:
                body, size = self._body(path)
                if path == "/api/activity":
                    if body not in (None, {}):
                        raise Refused("bad-request")
                    session.touch()
                    return self._json(200, {})
                if path == "/api/run":
                    session.touch()
                    return self._json(200, app.run(body, size))
                if path == "/api/assign":
                    session.touch()
                    return self._json(200, app.assign(body))
                if path == "/api/act":
                    session.touch()
                    return self._json(200, app.act(body))
                job_id = _job_route(path, "/answer")
                if job_id is not None:
                    session.touch()
                    return self._json(200, app.answer(job_id, body))
                job_id = _job_route(path, "/cancel")
                if job_id is not None:
                    session.touch()
                    return self._json(200, app.cancel(job_id, body))
            except Refused as refused:
                if refused.code in ("bad-request", "body-too-large"):
                    return self._refuse(400, refused.code)
                return self._json(400, {"code": refused.code})
            return self._refuse(404, "not-found")

        def do_PUT(self) -> None:  # noqa: N802
            self._refuse(405, "bad-request")

        do_DELETE = do_PATCH = do_OPTIONS = do_PUT

        def log_message(self, *_args: Any) -> None:
            pass  # the request line can carry the one-time token: never logged

    return Handler


def _job_route(path: str, suffix: str) -> str | None:
    """The job id of /api/jobs/ID + suffix, when ID is a job id's shape."""
    prefix = "/api/jobs/"
    if not path.startswith(prefix) or not path.endswith(suffix):
        return None
    job_id = path[len(prefix):len(path) - len(suffix)] if suffix else path[len(prefix):]
    if len(job_id) == 16 and all(c in "0123456789abcdef" for c in job_id):
        return job_id
    return None


def _assets() -> dict[str, tuple[bytes, str]]:
    return {route: ((HERE / "static" / name).read_bytes(), kind) for route, (name, kind) in STATIC.items()}


# ---------------------------------------------------------------- opening the browser

def _open_browser(address: str, runtime: Path | None, session: Session,
                  opener: Callable[[str], Any], say: Callable[[str], None]) -> None:
    """Windows: the browser opened with the address. macOS and Linux: a launcher file in the private
    runtime folder that navigates to it, deleted after the first visit or after 60 seconds (1.5)."""
    if os.name == "nt" or runtime is None:
        if not opener(address):
            say(f"Open this address in your browser (it works once): {address}")
        return
    folder = runtime / "open"
    folder.mkdir(parents=True, exist_ok=True, mode=0o700)
    try:
        from vault_agent_runtime import make_private
        make_private(folder)
    except Exception:  # noqa: BLE001 - the runtime folder itself is proved private by the launcher
        traceback.print_exc(file=sys.stderr)
    launcher = folder / f"open-{secrets.token_hex(8)}.html"
    descriptor = os.open(launcher, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
    with os.fdopen(descriptor, "w", encoding="utf-8") as handle:
        handle.write(f'<!doctype html><meta http-equiv="refresh" content="0;url={address}"><title>Admin page</title>')

    def remove() -> None:
        try:
            launcher.unlink()
        except OSError:
            pass

    session.on_spend = remove
    timer = threading.Timer(LAUNCHER_LIFETIME, remove)
    timer.daemon = True
    timer.start()
    if not opener(launcher.as_uri()):
        say(f"Open this file in your browser within a minute: {launcher}")


# ---------------------------------------------------------------- the command

def serve(app: App, session: Session, host: Any, opener: Callable[[str], Any] = webbrowser.open,
          say: Callable[[str], None] = print, runtime: Path | None = None,
          ready: Callable[[str], None] | None = None, tick: float = 5.0) -> int:
    """Listen, open the page, run the windows on this thread until the session ends."""
    handler = make_handler(app, session, PAGE.read_bytes(), _assets())
    listener = Listener(handler)
    port = listener.server_address[1]
    address = f"http://127.0.0.1:{port}/?t={session.token}"
    thread = threading.Thread(target=listener.serve_forever, name="admin-page-listener", daemon=True)
    thread.start()

    def watch() -> None:
        while not session.ended.wait(tick):
            if session.idle(app.runner.busy):
                say("The credential admin page has been idle for 10 minutes and is stopped.")
                session.end()
        host.stop()

    watcher = threading.Thread(target=watch, name="admin-page-idle", daemon=True)
    watcher.start()
    say(f"The credential admin page is at http://127.0.0.1:{port}/ (this computer only). Stop it with Ctrl+C.")
    if ready is not None:
        ready(address)
    else:
        _open_browser(address, runtime, session, opener, say)
    try:
        host.serve(stop=session.ended)
    except KeyboardInterrupt:
        pass
    finally:
        session.end()
        host.stop()
        listener.shutdown()
        listener.server_close()
        app.sweep(everything=True)
    say("The credential admin page is stopped.")
    return 0


def main(argv: list[str], launched: Any, *, sources: Any = None, run_main: Callable[..., Any] | None = None,
         host: Any = None, opener: Callable[[str], Any] = webbrowser.open, say: Callable[[str], None] = print,
         ready: Callable[[str], None] | None = None, idle_limit: float = IDLE_LIMIT, update: Any = None) -> int:
    """The page, once launch.py has proved and admitted everything (launched: launch.Launched). The keyword
    arguments replace today's sources, command, window host, browser and update offer; tests give them."""
    words = [w for w in (argv or []) if w not in PAGE_COMMANDS]
    if words:
        print("admin-page takes no arguments.", file=sys.stderr)
        return 2
    echo = None
    if run_main is None:
        import brain_secrets  # the terminal keeps today's text of each event; update_main prints its own line
        echo = lambda kind, params: kind == operations.UPDATE_JOB or brain_secrets.print_event(kind, params)  # noqa: E731
    runtime = getattr(launched, "runtime", None)
    brain_root = getattr(launched, "brain_root", None) or inventory._defaults()["brain_root"]()
    host = host if host is not None else windows.Host()
    update = update if update is not None else operations.Update(operations.installed_root(),
                                                                getattr(launched, "git_environment", None))
    runner = jobs.Runner(main=page_main(run_main, update.root), host=host, echo=echo)
    app = App(sources if sources is not None else Sources(), runner, brain_root,
              Path(runtime) / "records" if runtime is not None else None, update)
    if getattr(launched, "proved", None):
        app.proof = {"passed": True, "problems": []}
    return serve(app, Session(idle_limit), host, opener=opener, say=say,
                 runtime=Path(runtime) if runtime is not None else None, ready=ready)
