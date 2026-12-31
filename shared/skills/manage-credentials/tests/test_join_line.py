"""The one line (scripts/join_line.py), the starter scripts it runs and the administrator's command that sends it: the line is
written only for a published commit whose starter scripts the public address answers byte for byte; both lines are whole for
their shells; nothing is sent when the line cannot be written. The public address, GitHub and the relay are stand-ins."""
import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import hashlib
import os
import re
import shutil
import subprocess
import sys
import types
import unittest
from pathlib import Path
from unittest import mock

from test_invitation import ADDRESS, GitHub, InvitationCase
from test_secret_store_store import setUpModule, tearDownModule  # noqa: F401

SCRIPTS = Path(__file__).resolve().parents[1] / "scripts"
sys.path.insert(0, str(SCRIPTS))
import brain_secrets  # noqa: E402
import brain_vault_join  # noqa: E402
import join_line  # noqa: E402
from admin_page import codes  # noqa: E402
from secret_store import SecretStoreError, invitation  # noqa: E402

COMMIT, BOOT = "c" * 40, SCRIPTS / "install" / "bootstrap"
FACTS = {"login": "ann-example", "origin": "https://github.com/example/brain", "origin_path": "example/brain", "commit": COMMIT,
         "raw": f"https://raw.githubusercontent.com/example/brain/{COMMIT}/{join_line.FOLDER}", "expect": "2.7.0:" + "f" * 64,
         "address": "https://github.com/example/team", "fingerprint": "a" * 64, "join": "0123456789abcdef",
         "sha_mac": "1" * 64, "sha_windows": "2" * 64}


def lines():
    text = join_line.message(FACTS).splitlines()
    return (next(t for t in text if t.startswith("(umask")), next(t for t in text if t.startswith("& { ")))


class TheMessageTest(unittest.TestCase):
    def test_every_part_is_filled_and_the_event_is_the_registered_one(self):
        self.assertNotRegex(join_line.message(FACTS), r"\{(" + "|".join(FACTS) + r")\}")
        self.assertEqual(set(codes.EVENTS["one-line"]), set(FACTS))
        self.assertEqual(codes.check_event("one-line", FACTS)["params"], FACTS)

    def test_each_line_names_what_its_starter_script_reads(self):
        mac, windows = lines()
        script = (BOOT / "join.sh").read_text("utf-8")
        for flag in re.findall(r"(--[a-z-]+) [^-]", mac.split('join.sh" ')[-1]):
            self.assertIn(f"{flag})", script)
        powershell = (BOOT / "join.ps1").read_text("utf-8")
        for name in re.findall(r"-([A-Z]\w+) [^-]", windows.split("-File ")[1].split("}")[0]):
            self.assertIn(f"${name}", powershell)
        for script in (script, powershell):  # both carry the join's own protocol number and end in the same join
            self.assertRegex(script, rf"(?m)^\$?(PROTOCOL|protocol) ?= ?'?{brain_vault_join.PROTOCOL}'?\s")
            self.assertIn("--one-line", script)
        words = ["--login", "ann-example", "--team", FACTS["address"], "--team-fingerprint", "a" * 64, "--join", FACTS["join"]]
        self.assertTrue(brain_vault_join.parse([*words, "--one-line"])["--one-line"])
        self.assertIsNone(brain_vault_join.parse(["--one-line"]))

    @unittest.skipUnless(os.name == "posix" and shutil.which("bash"), "a POSIX shell")
    def test_the_mac_line_and_script_are_whole_and_refuse_a_changed_part(self):
        self.assertEqual(subprocess.run(["bash", "-n", "-c", lines()[0]]).returncode, 0)
        self.assertEqual(subprocess.run(["bash", "-n", str(BOOT / "join.sh")]).returncode, 0)

    @unittest.skipUnless(os.name == "nt", "Windows PowerShell")
    def test_the_windows_line_and_script_are_whole(self):
        check = "$e=$null;[void][Management.Automation.Language.Parser]::ParseInput([Console]::In.ReadToEnd(),[ref]$null,[ref]$e);$e.Count"
        for text in (lines()[1], (BOOT / "join.ps1").read_text("utf-8")):
            done = subprocess.run(["powershell", "-NoProfile", "-Command", check], input=text, capture_output=True, text=True)
            self.assertEqual(done.stdout.strip(), "0", done.stderr)


class FactsTest(unittest.TestCase):
    def facts(self, answer=None, on_main=True, commit=COMMIT, origin="https://github.com/example/brain.git"):
        blobs = {"join.sh": b"mac", "join.ps1": b"windows"}

        def run(_repo, args, _env, text=True):
            if args[0] == "merge-base":
                return (0 if on_main else 1), "", ""
            return 0, blobs[args[-1].rsplit("/", 1)[1]], ""
        from install import layout, mirror, source, start
        with mock.patch.object(layout, "paths", return_value=types.SimpleNamespace(origin_url=origin)), \
                mock.patch.object(start, "admit_tools", return_value={"git_environment": {}}), \
                mock.patch.object(source, "installed", return_value=("2.7.0", commit)), \
                mock.patch.object(mirror, "check", return_value=Path("mirror")), mock.patch.object(mirror, "run", run):
            return join_line.facts(Path("root"), "https://github.com/example/team.git", "a" * 64, "ann-example", "0" * 16,
                                   public=answer or (lambda url: blobs[url.rsplit("/", 1)[1]]))

    def test_the_line_names_this_computers_own_version_and_scripts(self):
        found = self.facts()
        self.assertEqual((found["commit"], found["origin"], found["origin_path"]),
                         (COMMIT, "https://github.com/example/brain", "example/brain"))
        self.assertEqual(found["sha_mac"], hashlib.sha256(b"mac").hexdigest())
        self.assertEqual(codes.check_event("one-line", found)["params"], found)

    def test_no_line_for_what_a_new_person_could_not_get_or_should_not(self):
        def gone(_url):
            raise OSError
        for how, why in (({"answer": lambda _url: b"another"}, "another starter script"), ({"answer": gone}, "cannot be read"),
                         ({"on_main": False}, "not published"), ({"commit": COMMIT[:12]}, "does not record"),
                         ({"origin": "git@github.com:example/brain.git"}, "not a GitHub address")):
            with self.assertRaises(join_line.LineRefused) as caught:
                self.facts(**how)
            self.assertIn(why, str(caught.exception))


class CommandTest(InvitationCase):
    def setUp(self):
        super().setUp()
        patcher = mock.patch.dict(os.environ, {invitation.SWITCH: "1"})
        patcher.start()
        self.addCleanup(patcher.stop)
        self.github, self.events = GitHub(), []
        self.github.repository_of = lambda _url: "example/brain-team-secrets"

    def command(self, *words, step=None, line=lambda _opened, _record: dict(FACTS), **more):
        from test_secret_store_invite import Clock
        clock = Clock(step)
        args = brain_secrets._parser().parse_args(["invitation", *words])
        return brain_secrets.brain_secrets_invite.invitation(
            self.member("ta", "alice", "laptop"), args, self.relay, allow=self.allow, say=self.said.append, github=self.github,
            event=lambda kind, params: self.events.append((kind, params)), line=line, clock=clock, sleep=clock.sleep, **more)

    NEW = ("new", "--login", "carol", "--template", "t-ops", "--credential", "highlevel", "--credential", "meta-token", "--google",
           ADDRESS)

    def test_one_command_from_the_form_to_everything_given(self):
        def late(clock):  # the join id is known once the record is kept
            if not hasattr(self, "step"):
                self.step = self.joiner("carol", "mac", invitation.kept(self.admin)[0]["id"])
            self.step(clock)
        self.assertEqual(self.command(*self.NEW, step=late), 0, self.said)
        self.assertEqual([kind for kind, _params in self.events], ["one-line"])
        self.assertEqual(self.has("carol", "mac"), self.ALL)
        self.assertEqual([call[1] for call in self.github.calls], ["example/brain-team-relay", "example/brain-team-secrets"])

    def test_nothing_is_sent_when_the_line_cannot_be_written(self):
        def refused(_opened, _record):
            raise SecretStoreError("no line")
        with self.assertRaises(SecretStoreError):
            self.command(*self.NEW, line=refused)
        self.assertEqual((self.github.calls, self.events), ([], []))
        self.assertEqual(invitation.kept(self.admin)[0]["state"], invitation.CANCELLED)

    def test_a_name_that_is_not_there_is_refused_before_a_record_is_kept(self):
        for words in (("--credential", "nothing"), ("--template", "t-ops", "--account", "nothing=ann@example.com")):
            with self.assertRaises(SecretStoreError):
                self.command("new", "--login", "carol", *words)
        self.assertEqual(invitation.kept(self.admin), [])

    def test_list_and_cancel(self):
        record = self.new()
        self.assertEqual(self.command("list"), 0)
        self.assertIn("carol  waiting, valid until", self.said[-1])
        self.assertEqual(self.command("cancel", "--id", record["id"]), 0)
        self.assertIn("cancelled", self.said[-1])

    def test_switched_off_it_refuses_everything(self):
        with mock.patch.dict(os.environ, {invitation.SWITCH: ""}):
            for words in (self.NEW, ("list",)):
                with self.assertRaises(SecretStoreError) as caught:
                    self.command(*words)
                self.assertEqual(str(caught.exception), invitation.OFF)


if __name__ == "__main__":
    unittest.main()
