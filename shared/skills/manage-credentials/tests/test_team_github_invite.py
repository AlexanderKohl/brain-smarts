"""team_github.invite: read only where GitHub allows it, write on a person's account, and GitHub's own
reason when an invitation fails."""
from __future__ import annotations

import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import subprocess
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
import team_github  # noqa: E402


def _gh(owner_type: str, put_code: int = 0, put_error: bytes = b""):
    calls = []

    def gh(*args):
        calls.append(args)
        if args[:2] == ("api", "repos/o/r"):
            return subprocess.CompletedProcess(args, 0, owner_type.encode(), b"")
        return subprocess.CompletedProcess(args, put_code, b"", put_error)
    return gh, calls


class InviteTest(unittest.TestCase):
    def test_read_only_on_a_persons_repository_becomes_write(self):
        gh, calls = _gh("User")
        team_github.invite("o/r", "neil", gh=gh, permission="pull")
        self.assertEqual(calls[-1][-1], "permission=push")

    def test_read_only_stays_read_only_in_an_organisation(self):
        gh, calls = _gh("Organization")
        team_github.invite("o/r", "neil", gh=gh, permission="pull")
        self.assertEqual(calls[-1][-1], "permission=pull")

    def test_write_asks_nothing_about_the_owner(self):
        gh, calls = _gh("User")
        team_github.invite("o/r", "neil", gh=gh)
        self.assertEqual(len(calls), 1)
        self.assertEqual(calls[0][-1], "permission=push")

    def test_a_failure_carries_githubs_reason(self):
        gh, _ = _gh("Organization", 1, b"gh: Not Found (HTTP 404)\n")
        with self.assertRaises(team_github.GitHubError) as raised:
            team_github.invite("o/r", "nobody", gh=gh)
        self.assertIn("GitHub said: gh: Not Found (HTTP 404)", str(raised.exception))


if __name__ == "__main__":
    unittest.main()
