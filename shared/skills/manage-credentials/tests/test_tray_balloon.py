"""A tray that stops takes its balloon down first, so no notice is left in the notification list for a
tray that has ended (the owner's report of 15 Dec 2026: old update notices kept coming back and did
nothing when clicked). The icon is a stand-in; no real tray is shown."""
from __future__ import annotations

import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import sys
import unittest
from pathlib import Path
from unittest import mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import vault_tray_message  # noqa: E402


class StopIconTest(unittest.TestCase):
    def test_the_balloon_goes_before_the_icon_stops(self):
        icon, order = mock.Mock(), []
        icon.remove_notification.side_effect = lambda: order.append("balloon removed")
        icon.stop.side_effect = lambda: order.append("icon stopped")
        vault_tray_message.stop_icon(icon)
        self.assertEqual(order, ["balloon removed", "icon stopped"])

    def test_a_balloon_that_cannot_be_removed_still_stops_the_icon(self):
        icon = mock.Mock()
        icon.remove_notification.side_effect = NotImplementedError("no balloons here")
        vault_tray_message.stop_icon(icon)
        icon.stop.assert_called_once_with()

    def test_the_tray_stops_its_icon_through_stop_icon(self):
        import vault_tray

        self.assertIs(vault_tray.stop_icon, vault_tray_message.stop_icon)
        source = open(vault_tray.__file__, encoding="utf-8").read()
        self.assertNotIn("self._ui(self._icon.stop)", source)


if __name__ == "__main__":
    unittest.main()
