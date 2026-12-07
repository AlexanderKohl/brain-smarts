"""Copy-only moves end to end with real processes and throwaway data only (design credential-move-fix.md,
SMART-RULE-0022), kept as a script that can be run again from the skill folder:

  python tests/move_real_run.py [--keep]      (--keep leaves the throwaway folder, for a diagnosis)

What runs for real: a throwaway brain (CONTRACT.md and shared/ copied into a new folder under the system's
temporary folder, as tests/run_all.py builds it, with the barriers of run_all.barrier_environment), one
invented person's personal store and team store made by the store's own set-up (init_personal, init_team)
over bare Git remotes on disk, relay.json written by relay-init, migrated to templates and given its record
by relay-record, and a throwaway relay started from the brain-relay checkout (its own virtual environment)
on 127.0.0.1 over TLS with its own local Postgres database. Every store action runs as its own OS process
through brain_secrets.py's command line. What stands in, at the boundary only: the keychain (a file in the
throwaway folder, allowlisted in each child), the recovery-words window (answered yes), the typed
confirmations (answered by the script, each prompt recorded), the provider behind the relay (a local HTTPS
server under an invented host name that answers 200 to the right bearer; the relay process resolves that host
to 127.0.0.1), the route to the relay's invented address (relay.json allows no port, so each child connects
relay.example.com:443 to the relay's local port), and, in the processes that park or hold a move, the team
put or read that stops or waits.

Each check prints one line, ok or FAILED. The run removes everything it made (processes, the database, the
Postgres folder, the throwaway folder) and proves the removal. Exit 0 when every check held. The brain-relay
checkout is <project_repos_root>/brain-relay (memory/OWNER.md), or BRAIN_RELAY_CHECKOUT. Every name and value
is invented."""
from __future__ import annotations

import base64
import contextlib
import io
import json
import os
import re
import secrets
import socket
import ssl
import subprocess
import sys
import tempfile
import time
import urllib.request
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
PERSON, COMPUTER, OWNER = "rowan", "pc-a", "example-team"
HOST = "provider.example.com"  # the invented provider; only the relay process resolves it, to 127.0.0.1
RELAY_HOST = "relay.example.com"  # relay.json's address (port 443 only); each child routes it to the local relay
CRED = "demo-relay"
LOCK_MESSAGE = "another process holds the move operations; try again"
NAMES = {"vault": "demo-vault", "relay": "demo-to-relay", "lock": "demo-lock", "drop": "demo-drop",
         "gone": "demo-gone"}
# the field each entry holds: the relay's provider (meta) takes access_token alone, so the entry moved there holds it
FIELDS = {name: "access_token" if key == "relay" else "api_key" for key, name in NAMES.items()}


class Parked(BaseException):
    """The child process stops here, as a killed process would: no `except Exception` catches it."""


# ---------------------------------------------------------------- the child processes (one computer)

def _child_start(container: Path) -> dict:
    """The store code of the throwaway brain on sys.path and the file keychain allowlisted; returns run.json."""
    sys.path[:] = [p for p in sys.path if p and Path(p).resolve() != HERE]
    run = json.loads((container / "run.json").read_text("utf-8"))
    sys.path.insert(0, run["scripts"])
    import keyring
    from keyring.backend import KeyringBackend
    path = container / "keychain.json"

    class FileKeychain(KeyringBackend):
        priority = 1

        def _items(self) -> dict:
            return json.loads(path.read_text("utf-8")) if path.exists() else {}

        def get_password(self, service, username):
            return self._items().get(f"{service}\n{username}")

        def set_password(self, service, username, password):
            items = self._items()
            items[f"{service}\n{username}"] = password
            path.write_text(json.dumps(items), "utf-8")

        def delete_password(self, service, username):
            items = self._items()
            items.pop(f"{service}\n{username}", None)
            path.write_text(json.dumps(items), "utf-8")

    keyring.set_keyring(FileKeychain())
    connect = socket.create_connection

    def to_local_relay(address, *args, **kwargs):  # the route to the relay's address, as DNS would give it
        if tuple(address) == (RELAY_HOST, 443):
            address = ("127.0.0.1", run["relay_port"])
        return connect(address, *args, **kwargs)
    socket.create_connection = to_local_relay
    from secret_store import keys
    keys.ALLOWED_BACKENDS = keys.ALLOWED_BACKENDS | {f"{FileKeychain.__module__}.{FileKeychain.__qualname__}"}
    return run


def _cli(argv: list[str], answers: list[str], values: dict | None = None) -> dict:
    """brain_secrets.py's command line in this process: confirm answers in order (each prompt kept), ask
    answers from values."""
    import brain_secrets
    prompts: list[str] = []
    queue = list(answers)

    def confirm(prompt: str) -> str:
        prompts.append(prompt)
        return queue.pop(0) if queue else ""

    def ask(_title: str, fields: list[str]):
        return ({f: (values or {})[f] for f in fields},)
    out, err = io.StringIO(), io.StringIO()
    with contextlib.redirect_stdout(out), contextlib.redirect_stderr(err):
        code = brain_secrets.main(argv, ask=ask, confirm=confirm)
    return {"code": code, "out": out.getvalue(), "err": err.getvalue(), "prompts": prompts}


def _operation_of(name: str) -> str | None:
    from secret_store import move
    from secret_store.store import SecretStore
    found = [r for r in move.Operations(SecretStore().config["checkpoint_dir"]).all() if r["source"]["name"] == name]
    return found[-1]["operation"] if found else None


def child(container: Path, action: str, arg: dict) -> dict:
    run = _child_start(container)
    if action == "setup":
        from secret_store import migrate_templates
        from secret_store.store import SecretStore
        from secret_store.team import TeamStore
        from team_relay import document
        SecretStore().init_personal(words_callback=lambda words: True)
        pin = TeamStore().init_team(OWNER, words_callback=lambda words: True,
                                    gh=lambda *a: (_ for _ in ()).throw(RuntimeError("gh is never run")))
        said = [_cli(["relay-init", "--url", run["relay_url"], "--relay-key", run["relay_public"]], [])]
        team = TeamStore().open()
        clone = document.clone_path()
        current = document.read(clone)
        migrate_templates.publish(team, current, migrate_templates.compare(team, current), clone=clone, check=None)
        said.append(_cli(["relay-admit", "--this-computer"], []))
        for name, value in run["values"].items():
            said.append(_cli(["put", "--entry", name, "--secret", FIELDS[name]], [], {FIELDS[name]: value}))
        return {"pin": pin, "codes": [s["code"] for s in said], "err": [s["err"] for s in said if s["code"]]}
    if action == "record":
        from secret_store.store_ops import new_cid
        from secret_store.team import TeamStore
        cid = new_cid(TeamStore().open().policy)
        record = {"provider": "meta", "hosts": [HOST], "allow": [["GET", "/v1/{word}"]], "deny": [],
                  "tokens": ["default"], "relayed": True, "test": "/bearer", "cid": cid, "owner": PERSON,
                  "co_managers": [], "people": [], "templates": [], "suspended": []}
        file = container / "record.json"
        file.write_text(json.dumps(record), "utf-8")
        return {"cid": cid, **_cli(["relay-record", "--credential", CRED, "--file", str(file)], [])}
    if action == "cli":
        return _cli(arg["argv"], arg.get("answers", []))
    if action in ("park", "hold"):
        from secret_store.team import TeamStore
        if action == "park":  # the process dies before the team put, or after it and before the verification
            def stop(*_a, **_k):
                raise Parked(arg["mode"])
            setattr(TeamStore, "put_entry" if arg["mode"] == "before-put" else "get_typed", stop)
            try:
                said = _cli(["move", "start", "--name", arg["name"], "--to", "team"], [arg["name"]])
            except Parked:
                said = {"parked": True}
            return {**said, "operation": _operation_of(arg["name"])}
        put = TeamStore.put_entry

        def waiting_put(self, *a, **k):  # inside the run lock, at the move's first publication
            (container / "held").write_text("1", "utf-8")
            deadline = time.monotonic() + 180
            while not (container / "release").exists() and time.monotonic() < deadline:
                time.sleep(0.1)
            return put(self, *a, **k)
        TeamStore.put_entry = waiting_put
        return _cli(["move", "resume", "--operation", arg["operation"]], [])
    if action == "inspect":
        return _inspect(run)
    raise SystemExit(f"unknown action {action}")


def _inspect(run: dict) -> dict:
    """Each name in each vault (present, live, revision, value as stored at put), the moves, the relay's rows,
    and one call through the relay."""
    from secret_store import delete_ops, move
    from secret_store.store import SecretStore
    from secret_store.team import TeamStore
    from team_relay.client import for_this_computer
    stores = {"personal": SecretStore().open(), "team": TeamStore().open()}
    sides: dict = {}
    for home, store in stores.items():
        for name, value in run["values"].items():
            oid = store._index(None).get(name)
            if oid is None:
                sides[f"{home}/{name}"] = {"present": False}
                continue
            try:
                same = store.get_typed(name, None)[0] == {FIELDS[name]: value}
            except Exception as error:  # noqa: BLE001 - reported, not raised
                same = f"unreadable: {error}"
            sides[f"{home}/{name}"] = {"present": True, "live": delete_ops.live(store.policy, oid),
                                       "revision": store.checkpoint.objects[oid]["revision"], "same": same}
    moves = {r["source"]["name"]: {"stage": r["stage"], "operation": r["operation"],
                                   "destination_id": r["destination"]["id"]}
             for r in move.Operations(stores["personal"].config["checkpoint_dir"]).all()}
    client, _context = for_this_computer(admin=True)
    rows = {r["name"]: {"state": r.get("state"), "cid": r.get("cid")}
            for r in client.admin("status", {}).get("credentials") or ()}
    try:
        called = client.call(CRED, "GET", f"https://{HOST}/v1/check").status
    except Exception as error:  # noqa: BLE001 - reported, not raised
        called = str(error)
    return {"sides": sides, "moves": moves, "rows": rows, "call": called}


# ---------------------------------------------------------------- the relay host (brain-relay's Python)

def relay_host(container: Path) -> int:
    """The provider stand-in, a Postgres server with its own database, and the relay app (uvicorn, TLS) in one
    process; stops cleanly, dropping the database and stopping Postgres, when relay-stop appears."""
    import http.server
    import threading
    import urllib.parse
    cfg = json.loads((container / "relay-host.json").read_text("utf-8"))
    sys.path[:] = [p for p in sys.path if p and Path(p).resolve() != HERE]
    sys.path.insert(0, cfg["relay_root"])
    import psycopg
    import pixeltable_pgserver
    import uvicorn
    expected = "Bearer " + cfg["token"]

    class Provider(http.server.BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802
            good = self.headers.get("Authorization") == expected
            body = b'{"ok": true}' if good else b'{"ok": false}'
            self.send_response(200 if good else 401)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args) -> None:
            pass
    provider = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Provider)
    server_side = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
    server_side.load_cert_chain(cfg["provider_cert"], cfg["provider_key"])
    provider.socket = server_side.wrap_socket(provider.socket, server_side=True)
    provider.daemon_threads = True
    threading.Thread(target=provider.serve_forever, daemon=True).start()
    pg = pixeltable_pgserver.get_server(cfg["pg"], cleanup_mode="stop")
    uri = pg.get_uri()
    if urllib.parse.urlsplit(uri).hostname not in ("127.0.0.1", "localhost", "::1", None, ""):
        raise SystemExit("the run uses only a database on this machine")
    name = "move_run_" + secrets.token_hex(4)
    with psycopg.connect(uri, autocommit=True) as conn:
        conn.execute(f"CREATE DATABASE {name}")
    os.environ.update({"DATABASE_URL": urllib.parse.urlsplit(uri)._replace(path="/" + name).geturl(),
                       "RELAY_GIT_DIR": cfg["mirrors"], "RELAY_PRIVATE_KEY": cfg["private"],
                       "RELAY_TEAM_REPO": cfg["team_repo"], "RELAY_DOC_REPO": cfg["doc_repo"],
                       "RELAY_TRUST_ROOT": cfg["pin"], "RELAY_PULL_SECONDS": "2", "RELAY_STALE_SECONDS": "300",
                       "RELAY_NO_AUTOSTART": "1"})
    import relay.main as relay_main
    from relay.calls import Services
    to_provider = ssl.create_default_context(cafile=cfg["provider_cert"])

    class LocalServices(Services):
        def address(self, host: str) -> str:
            return "127.0.0.1"
    relay_main.Services = lambda *a, **k: LocalServices(
        *a, send_options={"port": provider.server_address[1], "context": to_provider}, **k)
    web = uvicorn.Server(uvicorn.Config(relay_main.build(), host="127.0.0.1", port=cfg["port"], lifespan="on",
                                       ssl_certfile=cfg["relay_cert"], ssl_keyfile=cfg["relay_key"],
                                       log_level="warning"))
    thread = threading.Thread(target=web.run, daemon=True)
    thread.start()
    (container / "relay-ready").write_text("1", "utf-8")
    while not (container / "relay-stop").exists():
        time.sleep(0.2)
    web.should_exit = True
    thread.join(30)
    provider.shutdown()
    with psycopg.connect(uri, autocommit=True) as conn:
        conn.execute(f"DROP DATABASE IF EXISTS {name} WITH (FORCE)")
        gone = conn.execute("SELECT 1 FROM pg_database WHERE datname=%s", (name,)).fetchone() is None
    pg.cleanup()
    (container / "relay-stopped.json").write_text(json.dumps({"database_gone": gone,
                                                              "web_stopped": not thread.is_alive()}), "utf-8")
    sys.stdout.flush()
    os._exit(0)  # the relay's daemon threads end with the process


# ---------------------------------------------------------------- the conductor of the run

def _relay_checkout() -> Path:
    named = os.environ.get("BRAIN_RELAY_CHECKOUT")
    if named:
        return Path(named)
    brain = next(p for p in [SKILL, *SKILL.parents] if (p / "CONTRACT.md").is_file())
    try:
        text = (brain / "memory" / "OWNER.md").read_text("utf-8")
    except OSError:
        text = ""
    match = re.search(r"^project_repos_root:\s*(\S.*?)\s*$", text, re.M)
    return (Path(match.group(1)) if match else brain.parent) / "brain-relay"


def _certificate(folder: Path, stem: str, host: str | None) -> tuple[str, str]:
    """A throwaway self-signed certificate for host (a DNS name) or, when None, for 127.0.0.1."""
    import datetime as dt
    import ipaddress
    from cryptography import x509
    from cryptography.hazmat.primitives import hashes, serialization
    from cryptography.hazmat.primitives.asymmetric import ec
    from cryptography.x509.oid import NameOID
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name([x509.NameAttribute(NameOID.COMMON_NAME, host or "127.0.0.1")])
    alt = x509.DNSName(host) if host else x509.IPAddress(ipaddress.ip_address("127.0.0.1"))
    now = dt.datetime.now(dt.timezone.utc)
    cert = (x509.CertificateBuilder().subject_name(name).issuer_name(name).public_key(key.public_key())
            .serial_number(x509.random_serial_number()).not_valid_before(now - dt.timedelta(minutes=5))
            .not_valid_after(now + dt.timedelta(hours=3))
            .add_extension(x509.SubjectAlternativeName([alt]), critical=False)
            .add_extension(x509.BasicConstraints(ca=True, path_length=None), critical=True)
            .sign(key, hashes.SHA256()))
    cert_path, key_path = folder / f"{stem}-cert.pem", folder / f"{stem}-key.pem"
    cert_path.write_bytes(cert.public_bytes(serialization.Encoding.PEM))
    key_path.write_bytes(key.private_bytes(serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8,
                                           serialization.NoEncryption()))
    return str(cert_path), str(key_path)


def _free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def _git(*args: str) -> str:
    return subprocess.run(["git", *args], capture_output=True, text=True, check=True).stdout.strip()


class Run:
    def __init__(self, container: Path, env: dict) -> None:
        self.container, self.env = container, env
        self.checks: list[tuple[str, bool]] = []
        self.relay: subprocess.Popen | None = None

    def check(self, name: str, held: bool, detail: object = None) -> bool:
        self.checks.append((name, bool(held)))
        print(f"{'ok    ' if held else 'FAILED'} {name}", flush=True)
        if not held and detail is not None:
            print("       " + json.dumps(detail, default=str)[:1500], flush=True)
        return bool(held)

    def command(self, action: str, arg: dict | None = None, timeout: float = 300) -> dict:
        done = subprocess.run([sys.executable, str(Path(__file__)), "--computer", str(self.container), action,
                               json.dumps(arg or {})], cwd=self.container, env=self.env, capture_output=True,
                              text=True, encoding="utf-8", errors="replace", timeout=timeout)
        return self._said(done.stdout, done.stderr)

    def start(self, action: str, arg: dict) -> subprocess.Popen:
        return subprocess.Popen([sys.executable, str(Path(__file__)), "--computer", str(self.container), action,
                                 json.dumps(arg)], cwd=self.container, env=self.env, stdout=subprocess.PIPE,
                                stderr=subprocess.PIPE, text=True, encoding="utf-8", errors="replace")

    @staticmethod
    def _said(out: str, err: str) -> dict:
        lines = [x for x in (out or "").strip().splitlines() if x.startswith("{")]
        if lines:
            return json.loads(lines[-1])
        return {"error": (err or "")[-1500:] or (out or "")[-1500:]}

    def cli(self, *argv: str, answers: tuple = ()) -> dict:
        return self.command("cli", {"argv": list(argv), "answers": list(answers)})

    def head(self, name: str) -> str:
        return _git("--git-dir", str(self.container / "remotes" / f"{name}.git"), "rev-parse", "main")


def _prepare(container: Path, run_all) -> tuple[dict, dict]:
    brain_tests = run_all.build_brain(HERE, container)
    brain = run_all.find_brain(brain_tests)
    run_all.prepare_container(container)
    env = run_all.barrier_environment(container, run_all.new_pipe_name(secrets.token_hex(4), os.getpid()), os.environ)
    remotes, certs = container / "remotes", container / "certs"
    certs.mkdir()
    for name in ("personal", "team", "relay"):
        subprocess.run(["git", "init", "-q", "--bare", "-b", "main", str(remotes / f"{name}.git")], check=True,
                       env=env, capture_output=True)
    subprocess.run(["git", "clone", "-q", str(remotes / "relay.git"), str(container / "brain-team-relay")],
                   check=True, env=env, capture_output=True)
    config = brain / "memory" / "skills" / "manage-credentials" / "config" / "secret-store.json"
    config.parent.mkdir(parents=True)
    config.write_text(json.dumps({
        "enabled": True, "person": PERSON, "computer": COMPUTER,
        "personal_repo_url": str(remotes / "personal.git"), "team_repo_url": str(remotes / "team.git"),
        "personal_clone": str(container / "clones" / "brain-secrets"),
        "team_clone": str(container / "clones" / "brain-team-secrets"),
        "checkpoint_dir": str(container / "state"), "recovery_package_dir": str(container / "packages")}), "utf-8")
    from cryptography.hazmat.primitives.asymmetric.x25519 import X25519PrivateKey
    from cryptography.hazmat.primitives.serialization import Encoding, NoEncryption, PrivateFormat, PublicFormat
    relay_key = X25519PrivateKey.generate()
    port = _free_port()
    relay_cert, relay_key_file = _certificate(certs, "relay", RELAY_HOST)
    provider_cert, provider_key = _certificate(certs, "provider", HOST)
    values = {name: f"fictional-key-55501-{secrets.token_hex(6)}" for name in NAMES.values()}
    run = {"scripts": str(brain / SKILL.relative_to(run_all.find_brain(HERE)) / "scripts"),
           "relay_url": f"https://{RELAY_HOST}", "relay_port": port, "values": values,
           "relay_public": base64.b64encode(relay_key.public_key().public_bytes(
               Encoding.Raw, PublicFormat.Raw)).decode("ascii")}
    (container / "run.json").write_text(json.dumps(run), "utf-8")
    host = {"port": port, "relay_cert": relay_cert, "relay_key": relay_key_file, "provider_cert": provider_cert,
            "provider_key": provider_key, "pg": str(container / "pg"), "mirrors": str(container / "mirrors"),
            "team_repo": str(remotes / "team.git"), "doc_repo": str(remotes / "relay.git"),
            "token": values[NAMES["relay"]],
            "private": base64.b64encode(relay_key.private_bytes(Encoding.Raw, PrivateFormat.Raw,
                                                                NoEncryption())).decode("ascii")}
    env.update({"SSL_CERT_FILE": relay_cert, "PYTHONIOENCODING": "utf-8", "GIT_CONFIG_GLOBAL":
                str(container / "home" / ".gitconfig")})
    return env, host


def _start_relay(r: Run, host: dict, pin: str) -> bool:
    checkout = _relay_checkout()
    python = checkout / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not python.is_file():
        return r.check(f"the brain-relay checkout's Python is at {python}", False)
    (r.container / "relay-host.json").write_text(json.dumps({**host, "pin": pin, "relay_root": str(checkout)}),
                                                 "utf-8")
    env = {**r.env, "PYTHONPATH": str(checkout), "PYTHONDONTWRITEBYTECODE": "1"}  # the checkout stays read-only
    log = (r.container / "relay.log").open("ab")
    r.relay = subprocess.Popen([str(python), str(Path(__file__)), "--relay-host", str(r.container)],
                               cwd=r.container, env=env, stdout=log, stderr=subprocess.STDOUT)
    context = ssl.create_default_context(cafile=host["relay_cert"])
    context.check_hostname = False  # the certificate names RELAY_HOST; the poll goes to 127.0.0.1 directly
    deadline = time.monotonic() + 120
    while time.monotonic() < deadline and r.relay.poll() is None:
        try:
            with urllib.request.urlopen(f"https://127.0.0.1:{host['port']}/v1/health", timeout=5,
                                        context=context) as answer:
                if json.loads(answer.read()).get("policy") == "ok":
                    return r.check("the throwaway relay starts on 127.0.0.1 and verifies the team policy", True)
        except (OSError, ValueError):
            pass
        time.sleep(0.5)
    tail = (r.container / "relay.log").read_text("utf-8", "replace")[-2000:]
    return r.check("the throwaway relay starts on 127.0.0.1 and verifies the team policy", False, tail)


def _moves(r: Run) -> None:
    n = NAMES
    s = r.command("setup")
    if not r.check("two throwaway stores, relay.json (templates) and five invented entries are set up",
                   s.get("pin") and s.get("codes") and not any(s["codes"]), s):
        return
    if not _start_relay(r, r.host, s["pin"]):
        return
    rec = r.command("record")
    if not r.check("relay-record writes the relay record, checked by the relay", rec.get("code") == 0, rec):
        return
    time.sleep(8)  # the relay pulls relay.json every 2 seconds

    # (1) vault to vault
    one = r.cli("move", "start", "--name", n["vault"], "--to", "team", answers=(n["vault"],))
    seen = r.command("inspect")
    sides = seen.get("sides", {})
    r.check("(1) vault to vault: copy, verify, switch, then the move stops at finished",
            one.get("code") == 0 and "finished" in one.get("out", "")
            and seen["moves"].get(n["vault"], {}).get("stage") == "finished", one)
    r.check("(1) vault to vault: the source still holds its value, unchanged (revision 1)",
            sides.get(f"personal/{n['vault']}") == {"present": True, "live": True, "revision": 1, "same": True}, sides)
    r.check("(1) vault to vault: the team copy serves the same value",
            sides.get(f"team/{n['vault']}", {}).get("same") is True, sides)

    # (2) vault to relay
    two = r.cli("move", "start", "--name", n["relay"], "--to", "relay", "--credential", CRED, answers=(n["relay"],))
    seen = r.command("inspect")
    r.check("(2) vault to relay: the move stops at finished",
            two.get("code") == 0 and seen["moves"].get(n["relay"], {}).get("stage") == "finished", two)
    r.check("(2) vault to relay: the relay row is serving and a call through it reaches the provider with the value",
            seen["rows"].get(CRED, {}).get("state") == "serving" and seen.get("call") == 200,
            {"rows": seen.get("rows"), "call": seen.get("call")})
    r.check("(2) vault to relay: the vault source stays, live and unchanged",
            seen["sides"].get(f"personal/{n['relay']}", {}).get("same") is True
            and seen["sides"][f"personal/{n['relay']}"].get("live") is True, seen["sides"])

    # (3) the run lock across two processes
    parked = r.command("park", {"name": n["lock"], "mode": "before-put"})
    operation = parked.get("operation")
    if not r.check("(3) a move parked at copied before its first publication", parked.get("parked") and operation,
                   parked):
        return
    holder = r.start("hold", {"operation": operation})
    deadline = time.monotonic() + 120
    while not (r.container / "held").exists() and time.monotonic() < deadline and holder.poll() is None:
        time.sleep(0.1)
    r.check("(3) process A resumes the move and holds the lock inside its first publication",
            (r.container / "held").exists())
    before = r.head("team")
    started = time.monotonic()
    b = r.cli("move", "resume", "--operation", operation)
    waited = time.monotonic() - started
    r.check("(3) process B's resume is refused with the existing message",
            b.get("code") == 1 and LOCK_MESSAGE in b.get("err", ""), b)
    r.check(f"(3) process B waited the lock's 30 seconds ({waited:.1f} s) and published nothing",
            waited >= 29 and r.head("team") == before
            and r.command("inspect")["sides"].get(f"team/{n['lock']}") == {"present": False})
    (r.container / "release").write_text("1", "utf-8")
    out, err = holder.communicate(timeout=300)
    a = Run._said(out, err)
    seen = r.command("inspect")
    r.check("(3) process A, released, finishes; the source stays and the copy serves",
            a.get("code") == 0 and seen["moves"].get(n["lock"], {}).get("stage") == "finished"
            and seen["sides"].get(f"personal/{n['lock']}", {}).get("same") is True
            and seen["sides"].get(f"team/{n['lock']}", {}).get("same") is True, a)

    # (4) drop at copied
    parked = r.command("park", {"name": n["drop"], "mode": "before-verify"})
    operation = parked.get("operation")
    seen = r.command("inspect")
    if not r.check("(4) a move parked at copied with its copy written and recorded",
                   parked.get("parked") and seen["moves"].get(n["drop"], {}).get("destination_id")
                   and seen["sides"].get(f"team/{n['drop']}", {}).get("live") is True, parked):
        return
    dropped = r.cli("move", "drop", "--operation", operation)
    seen = r.command("inspect")
    sides = seen["sides"]
    r.check("(4) move drop at copied removes the move's own copy",
            dropped.get("code") == 0 and seen["moves"][n["drop"]]["stage"] == "dropped"
            and not sides.get(f"team/{n['drop']}", {}).get("live"), dropped)
    r.check("(4) ... and leaves the source and every other entry",
            sides.get(f"personal/{n['drop']}", {}).get("same") is True
            and all(sides.get(f"team/{x}", {}).get("same") is True for x in (n["vault"], n["lock"])), sides)

    # (5) and (6): the source deleted by hand, then the drop
    parked = r.command("park", {"name": n["gone"], "mode": "before-verify"})
    operation = parked.get("operation")
    if not r.check("(5) a second move parked at copied with its copy recorded", parked.get("parked") and operation,
                   parked):
        return
    refused = r.cli("delete", "--entry", n["gone"], answers=(n["gone"],))
    prompt = (refused.get("prompts") or [""])[0]
    still = r.command("inspect")["sides"].get(f"personal/{n['gone']}", {})
    r.check("(6) delete of a source whose other copy does not serve warns before deleting",
            "does not serve now" in prompt and "DELETE ANYWAY" in prompt and refused.get("code") == 1
            and still.get("live") is True, refused)
    deleted = r.cli("delete", "--entry", n["gone"], answers=("DELETE ANYWAY",))
    r.check("(6) ... and deletes only when DELETE ANYWAY is typed",
            deleted.get("code") == 0 and not r.command("inspect")["sides"].get(f"personal/{n['gone']}", {}).get("live"),
            deleted)
    gone = r.cli("move", "drop", "--operation", operation)
    seen = r.command("inspect")
    r.check("(5) a drop with the source gone removes nothing and says so",
            gone.get("code") == 0 and "nothing is removed" in gone.get("out", "")
            and f"the recorded copy at team/{n['gone']}" in gone.get("out", "")
            and seen["moves"][n["gone"]]["stage"] == "dropped"
            and seen["sides"].get(f"team/{n['gone']}", {}).get("same") is True, gone)
    plain = r.cli("delete", "--entry", n["vault"], answers=(n["vault"],))
    asked = (plain.get("prompts") or [""])[0]
    r.check("(6) a delete whose other copy serves asks only for the name, as before",
            plain.get("code") == 0 and asked.startswith(f"Type the entry name {n['vault']}"), plain)
    for line in (one, two, a, dropped, gone):
        print("       said: " + " ".join(line.get("out", "").split())[:400])


def _stop_relay(r: Run) -> None:
    if r.relay is None:
        return
    (r.container / "relay-stop").write_text("1", "utf-8")
    try:
        r.relay.wait(120)
    except subprocess.TimeoutExpired:
        r.relay.kill()
        r.relay.wait(30)
    stopped = r.container / "relay-stopped.json"
    said = json.loads(stopped.read_text("utf-8")) if stopped.exists() else {}
    r.check("clean-up: the relay stopped, its database dropped and its Postgres stopped",
            said.get("database_gone") is True and said.get("web_stopped") is True and r.relay.returncode == 0, said)


def main() -> int:
    temp_root = Path(tempfile.gettempdir()).resolve()
    container = Path(tempfile.mkdtemp(prefix="move-real-run-")).resolve()
    if temp_root not in container.parents or any(container.iterdir()):
        print(f"refused: {container} is not a new folder under {temp_root}")
        return 2
    sys.path.insert(0, str(HERE))
    import run_all
    print(f"throwaway folder {container}")
    r = Run(container, {})
    port = None
    try:
        r.env, r.host = _prepare(container, run_all)
        port = r.host["port"]
        _moves(r)
    finally:
        _stop_relay(r)
        removed = run_all.remove_container(container) if "--keep" not in sys.argv else False
        closed = True
        if port is not None:
            with socket.socket() as s:
                s.settimeout(2)
                closed = s.connect_ex(("127.0.0.1", port)) != 0
        r.check("clean-up: the throwaway folder is gone (stores, remotes, Postgres files) and the relay port is closed",
                removed and not container.exists() and closed)
    failed = [name for name, held in r.checks if not held]
    print(f"{len(r.checks) - len(failed)} of {len(r.checks)} checks held")
    return 1 if failed else 0


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "--computer":
        print(json.dumps(child(Path(sys.argv[2]), sys.argv[3], json.loads(sys.argv[4])), default=str))
        sys.exit(0)
    if len(sys.argv) == 3 and sys.argv[1] == "--relay-host":
        sys.exit(relay_host(Path(sys.argv[2])))
    sys.exit(main())
