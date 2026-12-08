"""Whole-entry operations of the store wrapper (design credential-xero-relay-per-person.md, section 4; build plan
interface 1): entry_fields, delete_entry and client_id of BrokerOAuthStore and PortableVaultJsonStore, which
take them from the two classes below, with the checks of the Vault Agent's answers and the old vault's
whole-entry delete. Kept here because portable_vault.py is at its size limit (SMART-RULE-0041).

entry_fields answers field names only, never a value; delete_entry deletes the whole entry in one write, or on
a store the person does not administer files the member's delete request; client_id reads the one field
client_id and nothing else. None of them goes through the old token relay, which holds no entry."""

from __future__ import annotations

from typing import Any

DELETE_OUTCOMES = ("absent", "deleted", "requested")


def _refused(message: str) -> Exception:
    from portable_vault import CredentialError  # at call time: portable_vault imports this module

    return CredentialError(message)


def field_names(answer: Any, entry: str) -> list[str]:
    """entry_fields' answer: a list of field names, returned sorted; anything else is refused."""
    if not isinstance(answer, list) or not all(isinstance(name, str) and name for name in answer):
        raise _refused(f"the Vault Agent's field names of {entry} are malformed; nothing was read")
    return sorted(answer)


def deletion(answer: Any, entry: str) -> dict[str, str]:
    """delete_entry's answer: {"status": "deleted"}, {"status": "absent"} or {"status": "requested",
    "request_id": <id>}; anything else is refused, so no caller reads an unknown outcome as done."""
    status = answer.get("status") if isinstance(answer, dict) else None
    request_id = answer.get("request_id") if isinstance(answer, dict) else None
    if status not in DELETE_OUTCOMES or (status == "requested") != (isinstance(request_id, str) and bool(request_id)):
        raise _refused(f"the Vault Agent's answer to deleting {entry} is malformed; it may or may not be deleted")
    return {"status": status, "request_id": request_id} if status == "requested" else {"status": status}


def client_id_value(value: Any, entry: str) -> str:
    """The entry's client_id: non-empty text, else refused naming the entry and the field, never the value."""
    if not isinstance(value, str) or not value:
        raise _refused(f"{entry}#client_id is not text; nothing was compared")
    return value


def delete_or_absent(vault: Any, entry: str, passphrase: str) -> dict[str, str]:
    """The old vault's whole entry in one write (PortableVault.delete_entry, under its file lock), or "absent"
    when the vault holds no entry of that name. The Vault Agent's vault path and the wrapper's in-process path."""
    from portable_vault import _validate_name

    name = _validate_name(entry, "Entry name")
    if name not in vault.entry_names(passphrase):
        return {"status": "absent"}
    vault.delete_entry(name, passphrase)
    return {"status": "deleted"}


class BrokerEntryOps:
    """BrokerOAuthStore's whole-entry requests, sent through broker_request as its load and save are."""

    entry: str
    _broker_request: Any

    def entry_fields(self) -> list[str]:
        """The entry's field names, sorted; [] when it does not exist."""
        return field_names(self._broker_request("entry_fields", entry=self.entry), self.entry)

    def delete_entry(self) -> dict[str, str]:
        """The whole entry: deleted, absent, or requested with its request_id."""
        return deletion(self._broker_request("delete_entry", entry=self.entry), self.entry)

    def client_id(self) -> str:
        """The entry's client_id field alone (get_fields), for a caller that has seen the name in entry_fields."""
        values = self._broker_request("get_fields", entry=self.entry, fields=["client_id"])
        return client_id_value(values.get("client_id") if isinstance(values, dict) else None, self.entry)


class JsonStoreEntryOps:
    """PortableVaultJsonStore's whole-entry operations: answered by the broker when one is set, else by the
    old vault with the in-process passphrase, as its _local_load is; never through its token relay."""

    entry: str
    passphrase: str
    vault: Any
    _broker: Any

    def entry_fields(self) -> list[str]:
        """The entry's field names, sorted, never a value; [] when the entry does not exist."""
        if self._broker is not None:
            return self._broker.entry_fields()
        return self.vault.entry_fields(self.entry, self.passphrase)

    def delete_entry(self) -> dict[str, str]:
        """{"status": "deleted"}, {"status": "absent"}, or through the agent on a store the person does not
        administer {"status": "requested", "request_id": <id>}: the member's delete request."""
        if self._broker is not None:
            return self._broker.delete_entry()
        return delete_or_absent(self.vault, self.entry, self.passphrase)

    def client_id(self) -> str | None:
        """The entry's client_id field, None when the entry or the field is absent; never another field."""
        if "client_id" not in self.entry_fields():
            return None
        if self._broker is not None:
            return self._broker.client_id()
        return client_id_value(self.vault.get(self.entry, "client_id", self.passphrase), self.entry)
