"""The admin page's Operations (the commands behind /api/act and the relay ticks) and the helpers only
they use, split out of server.py to keep each file under the size limit.

Moved unchanged from server.py. server.py imports these names back, so everything that uses server
sees the same names.

Stage 3 (design credential-admin-stage-3.md, packet 3D) adds:

  Moves(operations)                  moves (secret_store/move.py) and the sign-in handover
                                     (team_relay/handover.py) for /api/act; each step's message goes to
                                     the terminal, the page gets "progressed" with the stage
  stage3_state(personal, team, doc, status, relay, migration) -> dict
                                     what the Move screen shows (schemas/inventory.json $defs.stage3)
  move_main(argv, ask, confirm)      the job of a move off the relay: the values typed afresh

Stage 4 (design credential-admin-stage-4.md, decision 3a) adds the update offer: installed_root(), Update
(.state() for My computer, .check(values) for the job) and update_main, the Install update job.
"""

from __future__ import annotations

import json
import re
import sys
import threading
import time
import traceback
from pathlib import Path
from typing import Any, Callable

from . import codes, forms, inventory
from .codes import Refused


def _grant(item: str) -> dict:
    person, incarnation, revision = item.split(":")
    return {"person": person, "incarnation": int(incarnation), "revision": int(revision)}


def _condition(values: dict) -> dict:
    return {"cid": values["cid"], "incarnation": values["incarnation"], "revision": values["revision"]}


def _difference(row: Any) -> dict | None:
    """One row of the migration comparison, names only (M2): what, credential, who, before, after, lost."""
    if not isinstance(row, dict) or row.get("what") not in ("account", "call", "read"):
        return None
    credential, who = row.get("credential"), row.get("who")
    if not (type(credential) is str and inventory._NAME.fullmatch(credential)
            and type(who) is str and inventory._ITEM.fullmatch(who)):
        return None
    if row["what"] == "account":
        def side(v: Any) -> Any:
            return v if v is None or (type(v) is str and re.fullmatch(forms.RULES["account"], v)) else "unregistered"
        before, after = side(row.get("before")), side(row.get("after"))
    else:
        before, after = row.get("before") is True, row.get("after") is True
    return {"what": row["what"], "credential": credential, "who": who, "before": before, "after": after,
            "lost": row.get("lost") is True}


class Operations:
    """Stage 2's actions through the store's and the relay's own functions (R1 to R5, M2 to M4, R7).
    An administrator's sharing change is applied at once; an owner's or co-manager's is written as a
    request (request.make, R2). The modules and the sources are attributes, so a test gives its own."""

    def __init__(self) -> None:
        from secret_store import migrate_templates, request
        from secret_store import team as team_ops
        from team_relay import document
        self.team_ops, self.request, self.migrate, self.document = team_ops, request, migrate_templates, document
        self._team: Any = None
        self._relay: Any = None
        self._view: Any = None  # the verified relay.json view (relay_public, records), with the relay

    # sources

    def team(self) -> Any:
        """The team store, opened again (synchronised and verified) at every use."""
        if self._team is None:
            from secret_store.team import TeamStore
            self._team = TeamStore()
        return self._team.open() or self._team

    def relay(self) -> tuple[Any, Any]:
        """(clone, client) of this computer, or (None, None) when it has no relay or cannot reach it now.
        Only a success is kept for the session: a failure is tried again at the next use."""
        if self._relay is None:
            try:
                from team_relay.client import for_this_computer
                client, (_store, view, clone) = for_this_computer(admin=True)
                self._relay, self._view = (clone, client), view
            except Exception:  # noqa: BLE001 - no relay here: a relay action is refused, the team works
                traceback.print_exc(file=sys.stderr)
                return None, None
        return self._relay

    def has_relay(self) -> bool:
        """Whether the team has a relay here: it is reachable, or its relay.json clone is checked out."""
        if self.relay()[0] is not None:
            return True
        try:
            return (self.document.clone_path() / ".git").is_dir()
        except Exception:  # noqa: BLE001 - no brain root or no clone: no relay
            return False

    def relay_doc(self) -> dict | None:
        clone, _client = self.relay()
        if clone is None:
            return None
        self.document.pull(clone)
        doc = self.document.read(clone)
        if doc is not None:
            self.document.verify(doc, self.team().policy)
        return doc

    def client(self) -> Any:
        client = self.relay()[1]
        if client is None:
            raise Refused("relay-not-reachable")
        return client

    def check(self) -> Callable[[dict], dict]:
        client = self.client()
        return lambda new: client.admin("check", {"document": new})

    def change_relay(self, apply: Callable[[dict], None], message: str) -> str | None:
        """One signed relay.json version, checked at the relay before it is pushed (as relay-page)."""
        clone, _client = self.relay()
        if clone is None:
            raise Refused("relay-not-reachable")
        team = self.team()
        return self.document.change(clone, team.policy, team._identity().ed25519, apply, message, self.check())

    def _record_edit(self, credential: str, cid: str, edit: Callable[[dict], None], message: str) -> str:
        """An administrator's change of one relay record's access, on the version GitHub holds; the
        record must still carry the credential id the page showed (R7)."""
        def apply(doc: dict) -> None:
            record = (doc.get("credentials") or {}).get(credential)
            if not isinstance(record, dict) or record.get("cid") != cid:
                raise Refused("request-gone")
            before = json.dumps(record, sort_keys=True)
            edit(record)
            for name in ("co_managers", "people", "templates", "suspended"):
                record[name] = sorted(set(record.get(name) or []))
            if json.dumps(record, sort_keys=True) == before:
                raise self.document.Unchanged()
        return "changed" if self.change_relay(apply, message) else "unchanged"

    # sharing (R1, R2, R5)

    def _share(self, values: dict, identity: dict, on: bool) -> dict:
        source = ("person", values["person"]) if "person" in values else ("template", values["template"])
        if identity.get("administrator"):
            if values["home"] == "team":
                self.team_ops.share(self.team(), values["cid"], on=on, **{source[0]: source[1]})
                return {"result": "changed"}
            field = "people" if source[0] == "person" else "templates"

            def edit(record: dict) -> None:
                listed = record.setdefault(field, [])
                if on and source[1] not in listed:
                    listed.append(source[1])
                elif not on and source[1] in listed:
                    listed.remove(source[1])
            return {"result": self._record_edit(self._name(values), values["cid"], edit,
                                                f"{'Share' if on else 'Unshare'} {values['cid']} {source[1]}")}
        return self._ask("share" if on else "unshare", {source[0]: source[1]}, values)

    def _name(self, values: dict) -> str:
        if "credential" not in values:
            raise Refused("bad-field")
        return values["credential"]

    def _ask(self, action: str, payload: dict, values: dict, home: str | None = None) -> dict:
        """A member's change: a signed request an administrator approves (R2)."""
        home = home or values.get("home", "team")
        doc = self.relay_doc() if home == "relay" else None
        self.request.make(self.team(), action, payload, cid=values["cid"], home=home, relay_doc=doc)
        return {"result": "requested"}

    def run(self, action: str, values: dict, identity: dict) -> dict:
        admin = identity.get("administrator") is True
        team_ops = self.team_ops
        if action == "template-create":
            team_ops.template_create(self.team(), values["name"], values.get("people") or [])
        elif action == "template-rename":
            team_ops.template_rename(self.team(), values["template"], values["name"])
        elif action == "template-people":
            team_ops.template_people(self.team(), values["template"], values.get("people") or [])
        elif action == "template-retire":
            team_ops.template_retire(self.team(), values["template"])
        elif action in ("share", "unshare"):
            return self._share(values, identity, action == "share")
        elif action in ("co-manager-add", "co-manager-remove"):
            on = action == "co-manager-add"
            if not admin:
                return self._ask("co-manager", {"person": values["person"], "add": on}, values)
            if values["home"] == "team":
                team_ops.co_manager(self.team(), values["cid"], values["person"], on)
            else:
                def edit(record: dict) -> None:
                    if values["person"] == record.get("owner"):
                        raise Refused("bad-field")
                    listed = record.setdefault("co_managers", [])
                    if on and values["person"] not in listed:
                        listed.append(values["person"])
                    elif not on and values["person"] in listed:
                        listed.remove(values["person"])
                return {"result": self._record_edit(self._name(values), values["cid"], edit,
                                                    f"Co-manager {values['person']} of {values['cid']}")}
        elif action == "transfer":
            if not admin:
                return self._ask("transfer", {"to": values["to"]}, values)
            if values["home"] == "team":
                team_ops.transfer(self.team(), values["cid"], values["to"])
            else:
                def edit(record: dict) -> None:
                    old, record["owner"] = record.get("owner"), values["to"]
                    managers = [m for m in record.get("co_managers") or [] if m != values["to"]]
                    record["co_managers"] = managers + ([old] if old and old != values["to"] else [])
                return {"result": self._record_edit(self._name(values), values["cid"], edit,
                                                    f"Transfer {values['cid']} to {values['to']}")}
        elif action == "account":
            if admin:
                raise Refused("not-allowed")  # an administrator's own change: the relay-account form
            payload = {"person": values["person"], **({"remove": True} if values.get("remove") else
                                                       {"account": values["account"]})}
            return self._ask("account", payload, values, home="relay")
        elif action == "delete-request":
            if admin:
                raise Refused("not-allowed")  # an administrator deletes at once: the delete form
            return self._ask("delete", {}, values, home="team")
        elif action in ("remove-access", "suspend", "unsuspend") and values["home"] == "relay":
            return {"result": self._relay_person(action, values)}
        elif action == "remove-access":
            team_ops.revoke(self.team(), values["person"], values["cid"])
        elif action in ("suspend", "unsuspend") and "cid" in values:
            team_ops.suspend(self.team(), values["person"], [values["cid"]], on=action == "suspend")
        elif action in ("suspend", "unsuspend"):  # person-wide: as the command line (brain_secrets.py suspend)
            return self._suspend_person(values["person"], action == "unsuspend")
        elif action in ("request-approve", "request-decline", "request-withdraw", "transfer-accept", "request-cleanup"):
            return self._requests(action, values)
        elif action.startswith("migration-"):
            return self._migration(action, values)
        elif action == "relay-serve":
            self.client().admin("advance", {"credential": values["credential"], "to": "serving",
                                            "condition": _condition(values)})
        elif action == "relay-delete":
            self.client().admin("delete", {"credential": values["credential"], "condition": _condition(values),
                                           "grants": [_grant(g) for g in values.get("grants") or []]})
        elif action == "relay-revoke-grant":
            self.client().admin("revoke-grant", {"credential": values["credential"], "person": values["person"],
                                                 "condition": {**_condition(values), "person": values["person"]}})
        else:
            raise Refused("unknown-action")
        return {"result": "changed"}

    def _suspend_person(self, login: str, clear: bool) -> dict:
        """A person-wide suspension or its clearing through suspend_person, the one function that owns
        it. A team with a relay whose relay.json cannot be read now is refused (never read as a relay
        with no records). The result names every part done as a registered code (parts); a part that
        failed makes the result suspension-incomplete with the parts done before it."""
        from brain_secrets_relay import suspend_person
        from secret_store.team import SuspensionIncomplete
        doc = None
        if self.has_relay():
            try:
                doc = self.relay_doc()
            except Exception:  # noqa: BLE001 - the page gets the code; nothing is written to the terminal here
                raise Refused("relay-not-reachable") from None
            if doc is None:
                raise Refused("relay-not-reachable")
        try:
            done = suspend_person(self.team(), login, None, clear, doc, self.change_relay,
                                  lambda name, params: self.client().admin(name, params), team_ops=self.team_ops,
                                  relay_present=doc is not None)
        except SuspensionIncomplete as error:
            return {"result": "refused", "code": error.code, "parts": list(error.parts)}
        return {"result": "changed", "parts": list(done.parts)}  # the parts, as codes, are the whole report

    def _relay_person(self, action: str, values: dict) -> str:
        """Suspension and "remove all access" on one relay record (R1): remove-access takes every source
        the record names for the person and suspends them; never the owner or an administrator."""
        if "cid" not in values:
            raise Refused("bad-field")
        person = values["person"]
        if person in self.team().policy.doc["administrators"]:
            raise Refused("not-allowed")  # an administrator is never suspended (2A)

        def edit(record: dict) -> None:
            if action == "remove-access" and person == record.get("owner"):
                raise Refused("not-allowed")  # transfer first
            if action == "remove-access":
                for field in ("people", "co_managers"):
                    record[field] = [p for p in record.get(field) or [] if p != person]
            suspended = [p for p in record.get("suspended") or [] if p != person]
            record["suspended"] = suspended + ([person] if action != "unsuspend" else [])
        return self._record_edit(self._name(values), values["cid"], edit, f"{action} {person} on {values['cid']}")

    # requests (R2, R3)

    def _applied(self) -> set:
        clone, _client = self.relay()
        if clone is None:
            return set()
        try:
            return self.request.relay_applied(self.request.relay_history(Path(clone)))
        except Exception:  # noqa: BLE001 - the team's own history still names its applied requests
            traceback.print_exc(file=sys.stderr)
            return set()

    def _publish(self) -> Callable[[Callable[[dict], None], str], None]:
        def publish(apply: Callable[[dict], None], message: str) -> None:
            if self.change_relay(apply, message) is None:
                raise Refused("request-applied")
        return publish

    def _requests(self, action: str, values: dict) -> dict:
        team, request = self.team(), self.request
        if action == "request-cleanup":
            request.cleanup(team, self._applied())
            return {"result": "changed"}
        rid = values["request"]
        if action == "transfer-accept":
            request.accept_transfer(team, rid)
            return {"result": "changed"}
        if action in ("request-decline", "request-withdraw"):
            request.decline(team, rid)
            return {"result": "changed"}
        from secret_store.policy import object_hash
        if object_hash(request.read_request(team, rid)) != values["hash"]:
            raise Refused("preview-changed")
        doc = self.relay_doc()
        snap = request.snapshot(team, doc, self._applied())
        done = request.approve(team, rid, snap, values["hash"], publish=self._publish())
        return {"result": "applied-cleanup-pending" if done.get("state") == "applied-cleanup-pending" else "changed"}

    # the migration (M2 to M4)

    def _relay_status(self) -> dict | None:
        """The relay's status for migrate_templates.gate; None when it could not be reached."""
        try:
            return self.client().admin("status")
        except Exception:  # noqa: BLE001 - the gate says the relay could not be reached
            return None

    def _migration(self, action: str, values: dict) -> dict:
        team, mt = self.team(), self.migrate
        comparison = None
        if action == "migration-publish":
            comparison = getattr(self, "comparison", None)
            if comparison is None:
                raise Refused("not-compared")
            found = comparison.to_dict()
            if found["policy_hash"] != values["policy_hash"]:
                raise Refused("not-compared")
            if values["accepted"] != len(found["differences"]):
                raise Refused("not-accepted")
        if action in ("migration-gate", "migration-compare", "migration-publish"):
            # M3: the same gate as migrate-templates, run here, before Compare computes anything and
            # again before Publish pushes the policy; a comparison is kept only when the gate it
            # followed returned nothing, and a failing gate drops it (compare again).
            if action != "migration-gate":
                self.comparison = None
            problems = mt.gate(team, self._relay_status())
            for problem in problems:
                print(f"migration gate: {problem}", file=sys.stderr)  # the terminal keeps the words
            if action == "migration-gate":
                return {"result": "checked", "problems": [codes.of_gate(p) for p in problems]}
            if problems:
                raise Refused(codes.of_gate(problems[0]))
        if action == "migration-compare":
            comparison = mt.compare(team, self.relay_doc())
            self.comparison = comparison
            found = comparison.to_dict()
            rows = [d for d in (_difference(r) for r in found["differences"]) if d is not None]
            if len(rows) != len(found["differences"]):
                self.comparison = None  # a difference the page cannot show cannot be accepted here
                raise Refused("unregistered")
            return {"result": "compared", "comparison": {
                "policy_epoch": found["policy_epoch"], "policy_hash": found["policy_hash"],
                "relay_epoch": found["relay_epoch"], "differences": rows,
                "templates": [{"id": tid, "name": t["name"] if inventory._LABEL.fullmatch(str(t.get("name"))) else tid,
                               "people": inventory._names(t.get("people"))}
                              for tid, t in sorted(found["templates"].items(), key=lambda i: str(i[1].get("name")).lower())]}}
        if action == "migration-publish":
            clone, _client = self.relay()
            mt.publish(team, self.relay_doc(), comparison, clone=clone, check=self.check() if clone else None)
            return {"result": "changed"}
        if action == "migration-finish":
            clone, _client = self.relay()
            if clone is None:
                raise Refused("relay-not-reachable")
            done = mt.finish(team, clone, self.check())
            return {"result": "changed" if done else "unchanged"}
        raise Refused("unknown-action")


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

    moves = moves if moves is not None else Moves(Operations())
    homes = moves.homes(True, test=test)
    start = moves.move.to_team if kind == "to-team" else moves.move.to_personal
    result = start(homes, name, source="relay", group=group, values=values, kinds=kinds or None)
    values = None  # noqa: F841
    print(result.message, file=sys.stderr)
    return 0 if result.stage == "finished" else 1


# ---------------------------------------------------------------- Stage 4: the update offer (decision 3a)

UPDATE_JOB = "install-update"   # brain_secrets.py install-update: launch.install_update, the installed start.py install
UPDATE_SECONDS = 60             # the offer is read again at most once a minute, as the tray reads its mirror
_AUTHOR = re.compile(r"[^\x00-\x1f\x7f]{1,128}")
_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}T[0-9]{2}:[0-9]{2}:[0-9]{2}(Z|[+-][0-9]{2}:[0-9]{2})")
_FILE = re.compile(r"[A-Za-z0-9_][A-Za-z0-9_./ -]{0,299}")


def installed_root() -> Path | None:
    """This login's installed root, or None before an install, off Windows or with a broken layout (the page
    then shows no offer; it never writes to the terminal, start.py status names the fault)."""
    try:
        import portable_vault

        paths = portable_vault.installed_layout()
    except Exception:  # noqa: BLE001 - None: the page shows no offer
        return None
    return None if paths is None else Path(paths.root)


def current_name(root: Any) -> str | None:
    """The version folder current.json names, or None; read as data, never trusted beyond the comparison."""
    try:
        data = json.loads((Path(root) / "current.json").read_text("utf-8"))
    except (OSError, ValueError, TypeError):
        return None
    name = data.get("current") if isinstance(data, dict) else None
    return name if type(name) is str and len(name) <= 200 else None


def offer_view(found: Any) -> dict | None:
    """launch.update_offer's dict as the page shows it: None unless version and commit have their shape; an
    author or a date without its shape is null, a file name without its shape is left out."""
    if not (isinstance(found, dict) and all(type(found.get(k)) is str and re.fullmatch(forms.RULES[k], found[k])
                                            for k in ("version", "commit"))):
        return None
    files = [f for f in found.get("files") or [] if type(f) is str and _FILE.fullmatch(f)]
    changed, author, date = found.get("changed"), found.get("author"), found.get("date")
    return {"version": found["version"], "commit": found["commit"],
            "author": author if type(author) is str and _AUTHOR.fullmatch(author) else None,
            "date": date if type(date) is str and _DATE.fullmatch(date) else None,
            "changed": changed if type(changed) is int and changed >= 0 else len(files), "files": files[:20]}


class Update:
    """The offer of this login's installed copy: git on its mirror only (install/source.offer), at most once a
    minute or when current.json names another version; never an install. root None: nothing is installed."""

    def __init__(self, root: Path | None, git_env: dict | None, *, offer: Callable[..., Any] | None = None,
                 clock: Callable[[], float] = time.monotonic) -> None:
        self.root, self.git_env, self._offer, self.clock = root, dict(git_env or {}), offer, clock
        self._seen, self._at, self._name = None, 0.0, None
        self._lock = threading.Lock()

    def _read(self) -> dict:
        from . import launch

        try:
            found = offer_view(launch.update_offer(self.root, self.git_env, offer=self._offer))
        except Exception:  # noqa: BLE001 - the page says the offer could not be read; no terminal line
            return {"state": "unavailable"}
        return {"state": "offered", "offer": found} if found is not None else {"state": "current"}

    def state(self, fresh: bool = False) -> dict:
        """{"state": "not-installed" | "current" | "offered" | "unavailable", "offer": {...} when offered}."""
        if self.root is None:
            return {"state": "not-installed"}
        with self._lock:
            now, name = self.clock(), current_name(self.root)
            if fresh or self._seen is None or name != self._name or now - self._at >= UPDATE_SECONDS:
                self._seen, self._at, self._name = self._read(), now, name
            return json.loads(json.dumps(self._seen))

    def check(self, values: dict) -> list[str]:
        """The job's argv once the offer read afresh is the one the page showed; else Refused, nothing starts."""
        if self.root is None:
            raise Refused("no-installed-copy")
        offer = self.state(fresh=True).get("offer") or {}
        if offer.get("version") != values.get("version") or offer.get("commit") != values.get("commit"):
            raise Refused("update-changed")
        return [UPDATE_JOB, "--commit", offer["commit"]]


def update_main(argv: list[str], hooks: dict, run: Callable[..., Any], root: Path,
                lock_free: Callable[[Path], bool] | None = None) -> int:
    """The Install update job: brain_secrets.py install-update (run), the installed start.py install, whose typed
    confirmation window is the last word. The result, told by current.json before and after, goes to the page
    as the typed event install-update, whose result code is the page's only word on it."""
    from .launch import install_lock_free

    before = current_name(root)
    if not (lock_free or install_lock_free)(root):
        result, code = "install-running", 1
    else:
        returned = run(argv, **hooks)
        code = returned if isinstance(returned, int) else 0
        result = "update-installed" if current_name(root) not in (None, before) else "update-not-installed"
    version = str(current_name(root)).split("-", 1)[0] if result == "update-installed" else None
    hooks["event"](UPDATE_JOB, {"result": result, "version": version})
    return code
