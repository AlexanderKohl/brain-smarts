"""The invitation message is one line that carries the team fingerprint: pasted as it is, setup_store
--join gets the same fingerprint the administrator's message shows, so the person is not asked for it.
2.5.0: one message names the installed command by its full path and the install line pinned to this version."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import contextlib
import io
import json
import sys
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import brain_secrets  # noqa: E402
import brain_vault_join  # noqa: E402
import skill_version  # noqa: E402

COMMAND = ("brain-vault join --login erin --team https://github.com/example-team/brain-team-secrets.git "
           "--team-fingerprint " + "ab" * 32 + " --join 0123456789abcdef")
INVITATION = {"login": "erin", "fingerprint": " ".join(["abab"] * 16), "command": COMMAND, "join": "0123456789abcdef",
              "address": "https://github.com/example-team/brain-team-secrets.git", "expect": "2.5.0:" + "cd" * 32}


def printed() -> str:
    out = io.StringIO()
    with contextlib.redirect_stdout(out):
        brain_secrets.print_event("invitation", INVITATION)
    return out.getvalue()


class JoinMessage(unittest.TestCase):
    def test_each_system_gets_the_installed_command_by_its_full_path(self):
        lines = [line.strip() for line in printed().splitlines() if " join --login " in line]
        mac, windows = lines
        self.assertTrue(mac.startswith("~/.portable-ai-brain/vault/brain-vault join "), mac)
        self.assertTrue(windows.startswith('& "$env:USERPROFILE\\.portable-ai-brain\\vault\\brain-vault.cmd" join '), windows)
        for line in lines:  # what follows is what brain-vault join reads
            found = brain_vault_join.parse(line.split(" join ", 1)[1].split())
            self.assertEqual((found["--login"], found["--join"]), ("erin", "0123456789abcdef"))

    def test_the_install_line_is_pinned_and_the_old_command_is_gone(self):
        text = printed()
        self.assertEqual(text.count("first.py --expect " + INVITATION["expect"]), 1)  # a Mac's; not yet on Windows
        self.assertIn("\\install\\first.py\n", text)
        self.assertNotIn("setup_store.py", text)

    def test_the_page_message_matches(self):
        explain = json.loads((SCRIPTS / "admin_page" / "static" / "explain.json").read_text("utf-8"))
        words = COMMAND.removeprefix("brain-vault ")
        page = [x.replace("{words}", words).replace("{expect}", INVITATION["expect"])
                for x in explain["events"]["invitation"]["lines"]]
        shown = printed().splitlines()
        self.assertEqual(page, shown[2:2 + len(page)])

    def test_the_pin_is_this_computers_own_version(self):
        ledger = skill_version.recorded()
        self.assertEqual(brain_secrets._expect(), f"{ledger['version']}:{ledger['fingerprint']}")


if __name__ == "__main__":
    unittest.main()
