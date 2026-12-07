"""The admin page's Operations (the commands behind /api/act and the relay ticks) and the helpers only
they use, split out of server.py to keep each file under the size limit.

Moved unchanged from server.py. server.py imports these names back, so everything that uses server
sees the same names.

Stage 3 (design credential-admin-stage-3.md, packet 3D: Moves, stage3_state, move_main) is in moves.py and
Stage 4 (design credential-admin-stage-4.md, decision 3a: installed_root, Update, update_main) in update.py,
split out to keep each file under the size limit; their names are imported back at the end of this file.
"""

from __future__ import annotations

import json
import re
import sys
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
            if values.get("confirmation") != "DELETE ANYWAY":  # the other-copy warning (credential-move-fix.md)
                from secret_store import move_warning
                warning = move_warning.prompt(move_warning.local_homes(self.client().admin), "relay",
                                              values["credential"])
                if warning is not None:
                    print(warning, file=sys.stderr)
                    raise Refused("other-copy-not-serving")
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


# Stage 3 and Stage 4 live in moves.py and update.py (SMART-RULE-0041); their names are imported back here.
from .moves import (STAGE3_RELAY, _OPERATION, _OUTCOMES, _RELAY_STAGES, Moves, _handover_view,  # noqa: E402,F401
                    _move_view, _name, _relay_operation, _relay_records, _time, _version, gate, move_main,
                    stage3_state)
from .update import (UPDATE_JOB, UPDATE_SECONDS, _AUTHOR, _DATE, _FILE, Update, current_name,  # noqa: E402,F401
                     installed_root, offer_view, update_main)
