"""Shared fixtures of the admin page tests (packet 1G): a small validator for the subset of JSON Schema
the page's schemas use, a fake window host, and the sentinel and hostile texts no page output may
carry. Not a test file: each test_admin_page_*.py imports hermetic first, then this module."""
from __future__ import annotations

import json
import re
import threading
from pathlib import Path

SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
SCHEMAS = SCRIPTS / "admin_page" / "schemas"
SENTINEL = "SENTINEL-VALUE-9f3a"          # a stand-in secret value: never in any page output
HOSTILE = "HOSTILE-TEXT-4b2d <b>refused</b>"  # a relay's or a command's own text: never in any page output


def schema(name: str) -> dict:
    return json.loads((SCHEMAS / name).read_text("utf-8"))


def _resolve(ref, root, others):
    file, _hash, pointer = ref.partition("#")
    doc = others[file] if file else root
    for part in pointer.strip("/").split("/"):
        if part:
            doc = doc[part]
    return doc, (others[file] if file else root)


def validate(value, node, root=None, others=None, path="$") -> list[str]:
    """Problems of value against node (types, enum, const, pattern, maxLength, required,
    additionalProperties false, items, anyOf, $ref); [] when it conforms."""
    root = node if root is None else root
    others = {"code.json": schema("code.json")} if others is None else others
    if "$ref" in node:
        target, new_root = _resolve(node["$ref"], root, others)
        return validate(value, target, new_root, others, path)
    if "anyOf" in node:
        return [] if any(not validate(value, s, root, others, path) for s in node["anyOf"]) else [f"{path}: anyOf"]
    errors = []
    if "const" in node and value != node["const"]:
        errors.append(f"{path}: const")
    if "enum" in node and value not in node["enum"]:
        errors.append(f"{path}: enum {value!r}")
    kinds = node.get("type")
    kinds = kinds if isinstance(kinds, list) else [kinds] if kinds else []
    check = {"object": lambda v: isinstance(v, dict), "array": lambda v: isinstance(v, list),
             "string": lambda v: isinstance(v, str), "boolean": lambda v: isinstance(v, bool),
             "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
             "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
             "null": lambda v: v is None}
    if kinds and not any(check[k](value) for k in kinds):
        return [f"{path}: type {type(value).__name__} not {kinds}"]
    if isinstance(value, str):
        if "pattern" in node and not re.search(node["pattern"], value):
            errors.append(f"{path}: pattern {value!r}")
        if "maxLength" in node and len(value) > node["maxLength"]:
            errors.append(f"{path}: maxLength")
    if isinstance(value, dict):
        errors += [f"{path}: missing {key}" for key in node.get("required", []) if key not in value]
        props = node.get("properties", {})
        for key, item in value.items():
            if key in props:
                errors += validate(item, props[key], root, others, f"{path}.{key}")
            elif node.get("additionalProperties") is False:
                errors.append(f"{path}: extra {key}")
            elif isinstance(node.get("additionalProperties"), dict):
                errors += validate(item, node["additionalProperties"], root, others, f"{path}.{key}")
    if isinstance(value, list) and "items" in node:
        for i, item in enumerate(value):
            errors += validate(item, node["items"], root, others, f"{path}[{i}]")
    return errors


class FakePending:
    """A window request answered by the test: resolve(answer) as the person would. Shown at once
    unless the host says otherwise; show() and fail(error) are the window host's own reports."""

    def __init__(self, kind, title, items, shown=True):
        self.kind, self.title, self.items = kind, title, list(items)
        self._done = threading.Event()
        self._shown = threading.Event()
        if shown:
            self._shown.set()
        self._answer = None
        self.error = None
        self.closed = self.forgotten = False

    @property
    def done(self):
        return self._done.is_set()

    @property
    def shown(self):
        return self._shown.is_set()

    def show(self):
        self._shown.set()

    def fail(self, error):
        self.error = error
        self._done.set()

    def resolve(self, answer):
        self._answer = answer
        self._done.set()

    def wait(self, timeout=None):
        return self._done.wait(timeout)

    def take(self):
        if self.error is not None:
            raise self.error
        answer, self._answer = self._answer, None
        return answer

    def close(self):
        self.closed = True
        if not self._done.is_set():
            self.resolve(None if self.kind == "ask" else False)

    def forget(self):
        self.forgotten = True
        self._answer = None


class FakeHost:
    """windows.Host's request, without tkinter: every request is kept for the test to answer."""

    def __init__(self, shown=True):
        self.requests: list[FakePending] = []
        self.opened = threading.Event()
        self.shown = shown

    def request(self, kind, title, items):
        pending = FakePending(kind, title, items, self.shown)
        self.requests.append(pending)
        self.opened.set()
        return pending


def wait_for(predicate, timeout=10.0, step=0.01):
    """Poll predicate until true; AssertionError after timeout."""
    import time
    end = time.monotonic() + timeout
    while time.monotonic() < end:
        if predicate():
            return
        time.sleep(step)
    raise AssertionError("the condition was not reached in time")


# ------------------------------------------------------------- stub stores and relay (inventory, health)
import json as _json  # noqa: E402
import tempfile  # noqa: E402
import unittest  # noqa: E402

from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey  # noqa: E402


def _secret_store_error():
    from secret_store.errors import SecretStoreError
    return SecretStoreError
class Policy:
    def __init__(self, doc, repository, refreshers):
        self.doc, self.repository, self.epoch, self._refreshers = doc, repository, 7, refreshers

    def members(self, group):
        return set(self.doc["groups"][group]) | set(self.doc["administrators"])

    def refresher(self, oid):
        return self._refreshers.get(oid)

    def provider(self, oid):
        return "highlevel"


class Identity:
    def __init__(self, key):
        self.x25519 = key


class Store:
    def __init__(self, folder, team, person="alice", computer="laptop", fail=None):
        self.team, self.fail = team, fail
        self.clone = folder / ("team" if team else "personal")
        (self.clone / ".git").mkdir(parents=True, exist_ok=True)
        self.checkpoint_path = folder / ("team-cp" if team else "personal-cp")
        self.checkpoint_path.write_text("x")
        self.pin_path = folder / "pin"
        self.config = {"enabled": True, "person": person, "computer": computer, "checkpoint_dir": folder / "cp"}
        self.key = X25519PrivateKey.generate()
        self.group = None if team else "personal"
        if team:
            doc = {"administrators": ["alice"], "groups": {"ops": ["bob"], "sales": ["carol"], "secret": ["dave"]},
                   "people": {"alice": {"computers": {"laptop": {}}, "disabled_refresher": []},
                              "bob": {"computers": {"desk": {}, "home": {}}, "disabled_refresher": []},
                              "carol": {"computers": {"pc": {}}, "disabled_refresher": []},
                              "dave": {"computers": {"mac": {}}, "disabled_refresher": []}}}
            self.indexes = {"ops": {"Stripe": "o1", "HighLevel#oauth_token_json": "o2",
                                    "HighLevel#oauth_token_json#grant": "o3",
                                    "Remote#tok": "o4", "Remote#tok#grant": "o5"},
                            "sales": {"Mailer": "o6"}}
            self.policy = Policy(doc, "team-repo", {"o2": ("alice", "laptop"), "o4": ("bob", "desk")})
        else:
            doc = {"administrators": ["alice"], "groups": {"personal": ["alice"]},
                   "people": {"alice": {"computers": {"laptop": {}}, "disabled_refresher": ["laptop"]}}}
            self.indexes = {"personal": {"Bank": "p1", "Gmail#token": "p2", "Gmail#token#grant": "p3"}}
            self.policy = Policy(doc, "personal-repo", {"p2": ("alice", "laptop")})

    def open(self):
        if self.fail:
            raise self.fail
        return self

    def status(self):
        return "The clone is up to date. Recovery package: made 2 day(s) ago at C:/pkg/x.package."

    def _group(self, group):
        return group or self.group

    def _index(self, group=None):
        g = self._group(group)
        if g not in self.indexes:
            raise _secret_store_error()("not a reader")
        return dict(self.indexes[g])

    def list_entries(self, group=None):
        return sorted(self._index(group))

    def get_record(self, entry, group=None):
        return {"api_key": SENTINEL, "account": SENTINEL + "-2"}

    def _identity(self):
        return Identity(self.key)

    def _package_path(self):
        return self.config["checkpoint_dir"] / "brain-secrets-alice.package"

    def static_grant_exposures(self):
        return ["ops/Stripe: refresh_token"]


class Client:
    def __init__(self, status=None, error=None):
        self._status, self.error = status, error

    def admin(self, action, args=None):
        assert action == "status"
        if self.error:
            raise self.error
        return self._status


class RelayUnreachable(Exception):
    pass


RELAY_DOC = {"epoch": 12, "computers": {"bob": {"desk": "k"}},
             "credentials": {"hl": {"provider": "highlevel", "groups": ["ops"]},
                             "gw": {"provider": "google-workspace", "groups": ["sales"], "per_person": True,
                                    "accounts": {"carol": "carol@example.com"}},
                             "wp": {"provider": "wordpress", "groups": ["ops", "ghost"]}}}
STATUS = {"relay_epoch": 12, "policy_epoch": 7, "version": "0.7.1",
          "credentials": [{"name": "hl", "state": "serving", "fields": ["refresh_token", "(does not open)"],
                           "ended": False, "uncertain": True, "revision": 3},
                          {"name": "wp", "state": "pending-test", "fields": ["password"], "ended": False,
                           "uncertain": False, "revision": 1}],
          "grants": [{"credential": "gw", "person": "carol", "account": "Carol@example.com", "state": "serving",
                      "ended": False, "uncertain": False}],
          "switches": [["credential", "wp"]], "records": ["gw", "hl", "wp"],
          "error": SENTINEL, "message": SENTINEL}


class Base(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.folder = Path(self.tmp.name)
        (self.folder / "cp").mkdir()
        self.relay_clone = self.folder / "relay"
        (self.relay_clone / ".git").mkdir(parents=True)
        self.verified = []

    def tearDown(self):
        self.tmp.cleanup()

    def load(self, team=True, personal=True, client=None, verify=None, pull=None, invited=("erin", "Bob"),
             pending=None, team_fail=None, published=None, shares=None):
        team_store = Store(self.folder, True, fail=team_fail) if team else None
        personal_store = Store(self.folder, False) if personal else None
        self.team_store, self.personal_store = team_store, personal_store

        def default_verify(doc, policy):
            self.verified.append(doc["epoch"])
        from admin_page import inventory
        return inventory.load(
            team_store, personal_store, self.relay_clone, client if client is not None else Client(STATUS),
            list(invited), pull=pull or (lambda clone: None), read=lambda clone: json.loads(json.dumps(RELAY_DOC)),
            verify=verify or default_verify,
            pending=pending or (lambda store, now: [{"id": "0123456789abcdef", "login": "bob", "computer": "new",
                                                     "expires": now + 60, "stage": "requested"}] if store.team else []),
            writes=lambda store: {"fedcba9876543210": {"repository": store.policy.repository, "entry": "Bank",
                                                       "plain": {"x": SENTINEL}, "time": 5, "group": "personal"}},
            brain_root=Path("C:/brain"), version=lambda: "0.8.0", now=lambda: 1000.0, published=published,
            shares=shares)




# ------------------------------------------------------------- the live listener (server, no_value, failure_paths)
class StubSources:
    """server.Sources replaced: the inventory from stub stores carrying sentinel values, and a stub
    assigner whose tick answers act's result or raises."""

    def __init__(self, identity=None, load=None, tick=None):
        self.identity = identity or {"person": "alice", "computer": "laptop", "administrator": True,
                                     "member": True, "groups": ["ops"], "mode": "administrator"}
        self._load, self.tick, self.ticks = load, tick, []

    def load(self):
        if self._load is not None:
            return self._load()
        return {"identity": dict(self.identity), "homes": {}, "credentials": [], "people": [], "waiting": [],
                "groups": [], "relay": {"state": "not configured"}, "computer": {}, "skill_version": "0.8.0"}

    def assigner(self):
        sources = self

        class Assigner:
            def _tick(self, *args):
                sources.ticks.append(args)
                if sources.tick is not None:
                    return sources.tick(*args)
                return "changed"
            credential_group = person_credential = person_group = _tick
        return Assigner()


class LiveServer:
    """admin_page.server's App, Session and handler on 127.0.0.1, with a stub command and window host."""

    def __init__(self, run_main=None, sources=None, idle_limit=600.0, spool_dir=None):
        import http.client  # noqa: F401
        from admin_page import jobs, server
        self.server_module = server
        self.host = FakeHost()
        self.runner = jobs.Runner(main=run_main or (lambda argv, **hooks: 0), host=self.host, poll=0.01)
        self.sources = sources or StubSources()
        self.app = server.App(self.sources, self.runner, "C:/brain", spool_dir)
        self.session = server.Session(idle_limit)
        handler = server.make_handler(self.app, self.session, server.PAGE.read_bytes(), server._assets())
        self.listener = server.Listener(handler)
        self.port = self.listener.server_address[1]
        self.thread = threading.Thread(target=self.listener.serve_forever, daemon=True)
        self.thread.start()
        self.value = None
        self.seen: list[bytes] = []   # every response's status line, headers and body, for the no-value checks

    def close(self):
        self.listener.shutdown()
        self.listener.server_close()

    def request(self, method, path, headers=None, body=None):
        import http.client
        conn = http.client.HTTPConnection("127.0.0.1", self.port, timeout=10)
        conn.putrequest(method, path, skip_host=True, skip_accept_encoding=True)
        merged = {"Host": f"127.0.0.1:{self.port}"}
        merged.update(headers or {})
        data = body.encode("utf-8") if isinstance(body, str) else body
        if data is not None:
            merged.setdefault("Content-Type", "application/json")
            merged["Content-Length"] = str(len(data))
        for name, value in merged.items():
            if value is not None:
                conn.putheader(name, value)
        conn.endheaders(data)
        answer = conn.getresponse()
        raw = answer.read()
        headers_out = answer.getheaders()
        conn.close()
        self.seen.append(f"{answer.status} {headers_out}".encode("utf-8") + b"\n" + raw)
        return answer.status, dict(headers_out), raw

    def open(self):
        """The first visit: spends the token; the session value is read from the page."""
        status, _headers, body = self.request("GET", f"/?t={self.session.token}")
        assert status == 200, status
        self.value = self.session.value
        assert self.value.encode("ascii") in body
        return body

    def api(self, method, path, data=None, **headers):
        merged = {"X-Admin-Page": self.value}
        if method == "POST":
            merged["Origin"] = f"http://127.0.0.1:{self.port}"
        merged.update(headers)
        body = None if data is None else _json.dumps(data)
        status, out_headers, raw = self.request(method, path, merged, body)
        try:
            parsed = _json.loads(raw.decode("utf-8")) if raw else None
        except ValueError:
            parsed = None
        return status, parsed

    def run(self, form, fields):
        return self.api("POST", "/api/run", {"form": form, "fields": fields})

    def job(self, job_id):
        return self.api("GET", f"/api/jobs/{job_id}")[1]

    def wait_job(self, job_id, predicate, timeout=10.0):
        wait_for(lambda: predicate(self.job(job_id)), timeout)
        return self.job(job_id)
