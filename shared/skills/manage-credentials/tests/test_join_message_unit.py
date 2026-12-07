"""The invitation message is one line that carries the team fingerprint: pasted as it is, setup_store
--join gets the same fingerprint the administrator's message shows, so the person is not asked for it."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import contextlib
import io
import json
import shlex
import sys
import unittest
from pathlib import Path
from unittest import mock

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import brain_secrets  # noqa: E402
import setup_store  # noqa: E402

FINGERPRINT = "e555 770d b952 48e2 659d 01ac 087f 5163 ac29 2373 2bfc b0de 5497 b72b 9dcd 6183"
ADDRESS = "https://github.com/example-team/brain-team-secrets.git"


def command_lines(text: str) -> list[str]:
    return [line.strip() for line in text.splitlines() if "setup_store.py --join" in line]


class JoinMessage(unittest.TestCase):
    def check(self, line: str):
        argv = shlex.split(line, posix=True)[2:]  # past "python" and the script path
        parse = setup_store.argparse.ArgumentParser.parse_args
        seen = {}

        def capture(parser, args=None, namespace=None):
            seen["args"] = parse(parser, args, namespace)
            raise SystemExit(0)
        with mock.patch.object(setup_store.argparse.ArgumentParser, "parse_args", capture),                 self.assertRaises(SystemExit):
            setup_store.main(argv)
        self.assertEqual(seen["args"].join, ADDRESS)
        self.assertEqual("".join(seen["args"].fingerprint.split()), "".join(FINGERPRINT.split()))

    def test_the_terminal_message_carries_the_fingerprint_in_the_command(self):
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            brain_secrets.print_event("invitation", {"login": "erin", "fingerprint": FINGERPRINT, "address": ADDRESS})
        windows, mac = command_lines(out.getvalue())
        self.assertTrue(windows.startswith("python shared\skills\\"), windows)
        self.assertTrue(mac.startswith("python3 shared/skills/"), mac)  # a Mac's shell reads a backslash as an escape
        for line in (windows.replace("\\", "/"), mac):
            self.assertIn(f'--fingerprint "{FINGERPRINT}"', line)
            self.check(line)

    def test_the_page_message_matches(self):
        explain = json.loads((SCRIPTS / "admin_page" / "static" / "explain.json").read_text("utf-8"))
        lines = [x.format(fingerprint=FINGERPRINT, address=ADDRESS) for x in explain["events"]["invitation"]["lines"]]
        out = io.StringIO()
        with contextlib.redirect_stdout(out):
            brain_secrets.print_event("invitation", {"login": "erin", "fingerprint": FINGERPRINT, "address": ADDRESS})
        self.assertEqual(command_lines("\n".join(lines)), command_lines(out.getvalue()))  # page and terminal agree


if __name__ == "__main__":
    unittest.main()
