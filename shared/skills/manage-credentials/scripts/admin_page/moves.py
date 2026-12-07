"""Stage 3 of the admin page (design credential-admin-stage-3.md, packet 3D), split out of operations.py
to keep each file under the size limit (SMART-RULE-0041); moved unchanged. operations.py imports these
names back, so everything that uses operations sees the same names.

  Moves(operations)                  moves (secret_store/move.py) and the sign-in handover
                                     (team_relay/handover.py) for /api/act; each step's message goes to
                                     the terminal, the page gets "progressed" with the stage
  stage3_state(personal, team, doc, status, relay, migration) -> dict
                                     what the Move screen shows (schemas/inventory.json $defs.stage3)
  move_main(argv, ask, confirm)      the job of a move off the relay: the values typed afresh
"""

from __future__ import annotations

import re
import sys
import traceback
from typing import Any, Callable

from . import codes, inventory
from .codes import Refused


# ---------------------------------------------------------------- Stage 3: moves and the sign-in handover (3D)

STAGE3_RELAY = (0, 8, 0)  # operation rows, idempotent put, the rotation-gated advance, last_refresh (H4)
_OPERATION = re.compile(r"[0-9a-f]{16}")
_RELAY_STAGES = ("received", "stored", "tested", "rotated", "settled")  # relay 0.8.0 operation rows (H4)
_OUTCOMES = ("passed", "failed-rotated", "uncertain", "failed-deleted", "refused")


def _version(text: Any) -> tuple | None:
    found = re.fullmatch(r"([0-9]+)\.([0-9]+)\.([0-9]+)", text) if type(text) is str else None
    return tuple(int(x) for x in found.groups()) if found else None


def gate(status: Any, migration: Any = None) -> str | None:
    """Why every Stage 3 step that touches the relay is off (F, last row), as a registered code; None when
    it may run. status is relay `status` (None: not reached); migration the inventory's migration state."""
    if not isinstance(status, dict):
        return "relay-not-reachable"
    state = status.get("state", "ok")
    if state == "migration-incomplete" or (isinstance(migration, dict) and migration.get("state") == "migration-incomplete"):
        return "migration-incomplete"
    if state != "ok":
        return "policy-invalid"
    found = _version(status.get("version"))
    return "stage3-relay-old" if found is None or found < STAGE3_RELAY else None


def _name(value: Any) -> str | None:
    return value if type(value) is str and inventory._NAME.fullmatch(value) else None


def _time(value: Any) -> str | None:
    return value if type(value) is str and inventory._TIME.fullmatch(value) else None


def _move_view(record: dict) -> dict | None:
    """One open move as the Move screen shows it: names, homes and the stage, never an id of an object."""
    def side(s: dict) -> dict | None:
        name, group = _name(s.get("name")), s.get("group")
        if name is None or s.get("home") not in inventory.HOMES or not (group is None or _name(group)):
            return None
        return {"home": s["home"], "name": name, "group": group}
    source, destination = side(record.get("source") or {}), side(record.get("destination") or {})
    operation = record.get("operation")
    if source is None or destination is None or not (type(operation) is str and _OPERATION.fullmatch(operation)):
        return None
    return {"operation": operation, "kind": record.get("kind") if record.get("kind") in ("to-team", "to-personal", "to-relay") else None,
            "private": record.get("private") is True, "rotate": record.get("rotate") is True,
            "stage": codes.stage(record.get("stage"), "move"), "requested": record.get("request") is not None,
            "source": source, "destination": destination, "created": _time(record.get("created")),
            "updated": _time(record.get("updated"))}


def _handover_view(record: dict, home: str) -> dict | None:
    """One handover record (H1) as the Move screen shows it: names, the state and the relay's outcome."""
    src, target = record.get("source") or {}, record.get("target") or {}
    entry, field, credential = _name(src.get("entry")), _name(src.get("field")), _name(target.get("name"))
    operation, group = record.get("operation"), src.get("group")
    if None in (entry, field, credential) or not (type(operation) is str and _OPERATION.fullmatch(operation)):
        return None
    outcome = record.get("relay_outcome") if isinstance(record.get("relay_outcome"), dict) else {}
    return {"operation": operation, "home": home, "entry": entry, "field": field,
            "group": group if group is None or _name(group) else None, "credential": credential,
            "state": codes.stage(record.get("state"), "handover"),
            "outcome": outcome.get("outcome") if outcome.get("outcome") in _OUTCOMES else None,
            "rotated": outcome.get("rotated") is True, "updated": _time(record.get("updated"))}


def _relay_operation(op: Any, local: set) -> dict | None:
    """An open operation relay-status reports (H4): which credential, how far, the outcome; no digest."""
    if not isinstance(op, dict) or not (type(op.get("operation")) is str and _OPERATION.fullmatch(op["operation"])):
        return None
    credential = _name(op.get("credential"))
    if credential is None:
        return None
    return {"operation": op["operation"], "credential": credential,
            "stage": op.get("stage") if op.get("stage") in _RELAY_STAGES else None,
            "outcome": op.get("outcome") if op.get("outcome") in _OUTCOMES else None,
            "rotated": op.get("rotated") is True, "code": codes.emit(op["code"]) if op.get("code") else None,
            "updated": _time(op.get("updated")), "here": op["operation"] in local}


def _relay_records(doc: Any, status: Any, person: Any) -> list[dict]:
    """relay.json's records as a move or a handover targets them: provider, private and owner, whether the
    relay holds a row; by name without regard to case."""
    held = {c.get("name") for c in (status or {}).get("credentials") or () if isinstance(c, dict)}
    found = []
    for name, record in ((doc or {}).get("credentials") or {}).items():
        if _name(name) is None or not isinstance(record, dict):
            continue
        provider = record.get("provider")
        found.append({"name": name, "provider": provider if type(provider) is str and inventory._PROVIDER.fullmatch(provider) else None,
                      "per_person": record.get("per_person") is True, "private": record.get("private") is True,
                      "mine": record.get("owner") == person and person is not None, "held": name in held})
    return sorted(found, key=lambda r: inventory._fold(r["name"]))


def stage3_state(personal: Any, team: Any, doc: Any, status: Any, relay: Any, migration: Any,
                 person: Any = None) -> dict:
    """What the Move screen shows: the gate of every relay step and of vault moves (3B: a configured relay
    is checked for those too), this computer's open moves and handovers, the open operations relay-status
    reports, relay.json's records as targets, and the providers handed over or refused (V). Moves oldest
    first, as move.Operations.open lists them (a sequence); handovers by entry and field (HandoverRecord.all);
    relay operations as relay-status lists them, oldest first."""
    from secret_store import handover_record, move
    from team_relay import payload
    configured = isinstance(relay, dict) and relay.get("state") != "not configured"
    relay_gate = gate(status, migration)
    out: dict[str, Any] = {
        "gate": relay_gate, "vault_gate": relay_gate if configured else None, "code": None,
        "rotating": sorted(p for p, r in payload.PUT_RULES.items() if r["rotates"]),
        "keeps_token": sorted(p for p, r in payload.PUT_RULES.items() if not r["rotates"]),
        "moves": [], "handovers": [], "relay_operations": [], "relay_records": _relay_records(doc, status, person)}
    stores = [(h, s) for h, s in (("personal", personal), ("team", team)) if s is not None]
    try:
        if stores:
            folder = stores[0][1].config["checkpoint_dir"]  # move.Homes.ready: the personal store's, else the team's
            out["moves"] = [v for v in (_move_view(r) for r in move.Operations(folder).open()) if v is not None]
        seen: set = set()
        for home, store in stores:
            records = handover_record.HandoverRecord(store.config["checkpoint_dir"], store._identity().x25519)
            for record in records.all():
                view = _handover_view(record, home)
                if view is not None and view["operation"] not in seen and view["state"] != "abandoned":
                    seen.add(view["operation"])
                    out["handovers"].append(view)
    except Exception as error:  # noqa: BLE001 - the terminal has the text; the screen a code
        traceback.print_exc(file=sys.stderr)
        out["code"] = codes.of_exception(error)
    local = {h["operation"] for h in out["handovers"]}
    out["relay_operations"] = [v for v in (_relay_operation(o, local) for o in (status or {}).get("operations") or ())
                               if v is not None]
    return out


class Moves:
    """Stage 3's steps for /api/act: secret_store/move.py and team_relay/handover.py, whose checks and the
    relay's stay the last word. Each step's message (names and states) goes to the terminal; the page gets
    "progressed" with the stage and the operation id. Modules and sources are attributes, so a test gives
    its own."""

    def __init__(self, operations: Operations) -> None:
        from secret_store import handover_record, move
        from team_relay import handover, payload
        self.ops, self.move, self.handover, self.records, self.payload = operations, move, handover, handover_record, payload
        self._personal: Any = None

    def store(self, home: str) -> Any:
        """The opened personal or team store, or None where this computer has none."""
        try:
            if home == "team":
                return self.ops.team()
            if self._personal is None:
                from secret_store.store import SecretStore
                self._personal = SecretStore()
            return self._personal.open() or self._personal
        except Exception:  # noqa: BLE001 - not set up here: a step that needs it is refused
            traceback.print_exc(file=sys.stderr)
            return None

    def check(self, client: Any) -> None:
        """The gate, read now: migration-incomplete or a relay older than 0.8.0 refuses the step (F)."""
        try:
            status = client.admin("status")
        except Exception:  # noqa: BLE001
            traceback.print_exc(file=sys.stderr)
            raise Refused("relay-not-reachable") from None
        code = gate(status)
        if code is not None:
            raise Refused(code)

    def homes(self, relay_needed: bool, test: Callable[[str, str], bool] | None = None) -> Any:
        """move.Homes of this computer. A configured relay is checked first, a vault move included."""
        _clone, client = self.ops.relay()
        view = getattr(self.ops, "_view", None)
        if relay_needed and (client is None or view is None):
            raise Refused("relay-not-reachable")
        if client is not None:
            self.check(client)
        return self.move.Homes(personal=self.store("personal"), team=self.store("team"),
                               admin=client.admin if client is not None else None,
                               relay_public=getattr(view, "relay_public", None),
                               records=getattr(view, "records", None), test=test)

    def hooks(self, credential: str, home: str, group: str | None) -> Any:
        """handover.Hooks for the relay record credential; a provider that keeps its refresh token is
        refused here, before anything is fenced (V)."""
        _clone, client = self.ops.relay()
        view = getattr(self.ops, "_view", None)
        if client is None or view is None:
            raise Refused("relay-not-reachable")
        record = (getattr(view, "records", None) or {}).get(credential)
        if not isinstance(record, dict):
            raise Refused("unknown-credential")
        provider = record.get("provider")
        rule = self.payload.PUT_RULES.get(provider) if type(provider) is str else None
        if rule is None:
            raise Refused("no-handover")
        if not rule["rotates"]:
            raise Refused("not-rotating")
        cid = record.get("cid")
        if type(cid) is not str or not cid:
            raise Refused("no-cid")
        self.check(client)
        store = self.store(home)
        if store is None:
            raise Refused("store-not-configured")
        from secret_store.handover_record import relay_key_id
        retire = self.move.handover_retire(store, self.move.Operations(store.config["checkpoint_dir"]))
        return self.handover.Hooks(store=store, admin=client.admin, relay_public=view.relay_public,
                                   relay_key=relay_key_id(view.relay_public), cid=cid, provider=provider,
                                   retire=retire, group=group)

    def _handover(self, operation: str) -> tuple[dict, str]:
        for home in ("personal", "team"):
            store = self.store(home)
            if store is None:
                continue
            found = self.records.HandoverRecord(store.config["checkpoint_dir"], store._identity().x25519)
            for record in found.all():
                if record.get("operation") == operation:
                    return record, home
        raise Refused("no-operation")

    @staticmethod
    def _progressed(result: Any, kind: str) -> dict:
        print(result.message, file=sys.stderr)  # the terminal keeps the words; the page the stage
        stage = getattr(result, "stage", None) if kind == "move" else getattr(result, "state", None)
        operation = result.operation if type(result.operation) is str and _OPERATION.fullmatch(result.operation) else None
        return {"result": "progressed", "kind": kind, "stage": codes.stage(stage, kind), "operation": operation}

    def run(self, action: str, values: dict, identity: dict) -> dict:
        move, handover = self.move, self.handover
        if action == "move-start":
            kind, source, group = values["kind"], values["source"], values.get("group")
            if source == "relay" or (values.get("private") and kind != "to-relay"):
                raise Refused("bad-field")  # off the relay the values are typed afresh: a job (server.MOVE)
            homes = self.homes(kind == "to-relay")
            if kind == "to-relay":
                if "credential" not in values:
                    raise Refused("bad-field")
                result = move.to_relay(homes, values["name"], values["credential"], values.get("private") is True,
                                       source=source, group=group)
            else:
                start = move.to_team if kind == "to-team" else move.to_personal
                result = start(homes, values["name"], source=source, group=group)
            return self._progressed(result, "move")
        if action in ("move-resume", "move-drop"):
            homes = self.homes(False)
            record = homes.ready().operations.read(values["operation"])
            if record is None:
                raise Refused("no-operation")
            if homes.admin is None and "relay" in (record["source"]["home"], record["destination"]["home"]):
                raise Refused("relay-not-reachable")
            result = (move.resume if action == "move-resume" else move.drop)(values["operation"], homes)
            return self._progressed(result, "move")
        if action == "handover-start":
            hooks = self.hooks(values["credential"], values["home"], values.get("group"))
            return self._progressed(handover.run(values["credential"], values["entry"], values["field"], hooks),
                                    "handover")
        if action in ("handover-resume", "handover-recover"):
            record, home = self._handover(values["operation"])
            hooks = self.hooks(record["target"]["name"], home, record["source"]["group"])
            step = handover.resume if action == "handover-resume" else handover.recover
            return self._progressed(step(record, hooks), "handover")
        raise Refused("unknown-action")


def move_main(argv: list[str], ask: Callable[..., Any], confirm: Callable[[str], str], moves: Any = None) -> int:
    """A move off the relay as a job (V): the relay returns no value, so the values are typed afresh into
    the masked window, and the copy is verified by one call through its new home, which the person
    confirms here. argv: [MOVE, kind, name, group or "", field names...]. Only names leave."""
    kind, name, group, fields = argv[1], argv[2], argv[3] or None, argv[4:]
    if kind not in ("to-team", "to-personal") or not fields:
        print("A move off the relay names its new home and the field names.", file=sys.stderr)
        return 2
    answer = ask(f"{name}: type it afresh for its new home", list(fields))
    if answer is None:
        print("Cancelled; nothing was moved.", file=sys.stderr)
        return 1
    values = dict(answer[0] if isinstance(answer, tuple) else answer)
    kinds = answer[1] if isinstance(answer, tuple) and len(answer) > 1 and isinstance(answer[1], dict) else None
    answer = None  # noqa: F841 - the values go only into the move

    def test(home: str, credential: str) -> bool:
        said = confirm(f"Make one call with {credential} from the {home} vault now. Type yes once it worked: ")
        return str(said or "").strip().lower() == "yes"

    from .operations import Operations
    moves = moves if moves is not None else Moves(Operations())
    homes = moves.homes(True, test=test)
    start = moves.move.to_team if kind == "to-team" else moves.move.to_personal
    result = start(homes, name, source="relay", group=group, values=values, kinds=kinds or None)
    values = None  # noqa: F841
    print(result.message, file=sys.stderr)
    return 0 if result.stage == "finished" else 1
