"""Where the admin page's data comes from (design credential-admin-page.md 1.7), split out of
admin_page/server.py without a change of behaviour (credential skill 1.2.0, SMART-RULE-0041).

  Sources().load() -> dict          the inventory, through inventory.load
  Sources().history(relay) -> dict   the activity history (1.2.0), through activity.load
  Sources().assigner()              the relay assigner of this computer
  Sources().operations(), .moves()  the commands behind the page's actions

Each store and the relay client is built on demand; one that cannot be built is None and its
traceback goes to this terminal only, never to the browser.
"""

from __future__ import annotations

import sys
import traceback
from pathlib import Path
from typing import Any

from . import inventory, operations
from .operations import Operations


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

    def history(self, relay: Any) -> dict:
        """The activity history (credential skill 1.2.0, activity.load); relay is what /api/state sent last."""
        from . import activity
        team, _personal = self._stores()
        clone, _client = self._relay()
        return activity.load(team, clone, relay)

    def assigner(self) -> Any:
        from team_relay import page
        return page.for_this_computer()

    def operations(self) -> "Operations":
        return Operations()

    def moves(self, ops: "Operations") -> "operations.Moves":
        return operations.Moves(ops)
