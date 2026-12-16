"""Stage 3, slice S4 (card CARD-20261215-110006, the Mac installed copy): brain-vault, the readers of the layout, check,
the skill text and the acceptance checklist on a Mac, tested on Windows behind tests/mac_seams.py. T21 (E10) the
checkout script fails closed; T22 (E11) the root launcher; T23 (E12, E13) the forward and the terminal it keeps; T24
(E23) Setup on an installed Mac; T25 (E29) the launcher on PATH and the login item in check; T26 (E32) the readers of
the layout and the macOS keyring; T27 (E33) SKILL.md and MAC-ACCEPTANCE.md; T29 (E34, the parts of brain_vault and
admin_page/launch.py). Every value is invented; every test failed on the code before the build."""
from __future__ import annotations

import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import contextlib
import io
import os
import shlex
import plistlib
import re
import subprocess
import sys
import unittest
from pathlib import Path
from unittest import mock

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
SCRIPTS = SKILL / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(HERE))
import mac_seams  # noqa: E402
from mac_seams import TOOL_LINE, WINDOWS_BRANCH, as_mac, key  # noqa: E402
import brain_vault  # noqa: E402
import brain_vault_check  # noqa: E402
import child_process  # noqa: E402
import portable_vault  # noqa: E402
import setup_store  # noqa: E402
from admin_page import inventory, launch  # noqa: E402
from install import launcher, layout, recovery, switch  # noqa: E402
from secret_store import SecretStoreError, store_ops  # noqa: E402

LABEL = "com.portableaibrain.vaultagent"
LINK = "/usr/local/bin/brain-vault"


@contextlib.contextmanager
def captured():
    out, err = io.StringIO(), io.StringIO()
    with mock.patch.object(sys, "stdout", out), mock.patch.object(sys, "stderr", err):
        yield out, err


# -- T21, T22: the scripts ---------------------------------------------------------------------------------------------
class Scripts(unittest.TestCase):
    def test_t21_e10_the_checkout_script_fails_closed_once_a_copy_is_installed(self):
        text = (SCRIPTS / "brain-vault").read_text("utf-8")
        self.assertIn('root="${HOME}/.portable-ai-brain/vault"', text)
        guard = '[ -f "$root/current.json" ]'
        self.assertIn(guard, text)
        self.assertIn('exec "$root/brain-vault" "$@"', text)
        self.assertIn('[ -x "$root/brain-vault" ]', text)
        self.assertNotIn("plutil", text)
        lines = text.splitlines()
        begin = next(index for index, line in enumerate(lines) if guard in line)
        end = next(index for index in range(begin, len(lines)) if lines[index].strip() == "fi")
        block = "\n".join(lines[begin:end + 1])
        self.assertNotIn("python3", block)
        self.assertIn(launcher.INCOMPLETE, block)
        self.assertIn("exit 2", block)
        fallback = [index for index, line in enumerate(lines) if "python3" in line and not line.lstrip().startswith("#")]
        self.assertTrue(fallback and min(fallback) > end, fallback)
        self.assertIn('exec /usr/bin/env python3 -I -B "$scripts/brain_vault.py" "$@"', text)

    def test_t22_e11_the_root_launcher_on_a_mac(self):
        home, root, _name = mac_seams.installed_mac_root(self)
        python = root / "python" / mac_seams.PYTHON / "bin" / "python3.13"
        expected = "\n".join([
            "#!/bin/sh",
            "# brain-vault: written by the installed Vault copy (install/launcher.py); rewritten at every switch.",
            f"python='{python}'",
            f"start='{root / 'start.py'}'",
            f"toolpath='{TOOL_LINE}'",
            'if [ ! -x "$python" ] || [ ! -f "$start" ]; then',
            f"  echo '{launcher.INCOMPLETE}' 1>&2",
            "  exit 2",
            "fi",
            'exec /usr/bin/env -i HOME="$HOME" TMPDIR="${TMPDIR:-/tmp}" LANG="${LANG:-en_US.UTF-8}" LC_ALL="${LC_ALL:-}" '
            'LC_CTYPE="${LC_CTYPE:-}" TERM="${TERM:-xterm}" SSH_AUTH_SOCK="${SSH_AUTH_SOCK:-}" PATH="$toolpath" \\',
            '  "$python" -I -S -B "$start" cli brain_vault.py "$@"'])
        with as_mac(home) as mac:
            written = launcher.write(root)
            stale = launcher.stale(root)
            command = launcher.command(root, ["join", "--login", "it's"])
        self.assertEqual(Path(written), root / "brain-vault")
        data = (root / "brain-vault").read_bytes()
        self.assertNotIn(b"\r", data)
        self.assertTrue(data.endswith(b"\n"))
        self.assertEqual(data.decode("utf-8").rstrip("\n"), expected)
        self.assertIn(0o700, mac.chmod_of(root / "brain-vault") or [mode for _p, mode in mac.chmods])
        self.assertIsNone(stale)
        self.assertEqual(command, "brain-vault join --login 'it'\\''s'")

    @WINDOWS_BRANCH
    def test_t22_e11_windows_keeps_its_batch_file(self):
        _home, root, _name = mac_seams.installed_mac_root(self)
        self.assertTrue(launcher.text(root).startswith("@echo off\r\n"), "Windows keeps its batch file")


# -- T23 and T29 (brain_vault's part): the forward ------------------------------------------------------------------------
class Forward(unittest.TestCase):
    def setUp(self):
        self.home, self.root, self.name = mac_seams.installed_mac_root(self)
        self.ran: list = []

    def test_t23_e12_a_copy_without_a_manifest_refuses_and_runs_nothing(self):
        (self.root / "versions" / self.name / "MANIFEST.json").unlink()
        with as_mac(self.home), mock.patch.object(brain_vault, "_run_in_console", lambda argv: self.ran.append(argv) or 0), \
                captured() as (out, err):
            code = brain_vault.main(["version"])
        self.assertEqual(code, 2)
        self.assertIn("MANIFEST.json names no Python folder", err.getvalue())
        self.assertEqual(self.ran, [])
        self.assertEqual(out.getvalue(), "")

    def test_t23_e13_check_is_forwarded_to_the_copys_python(self):
        with as_mac(self.home), mock.patch.object(brain_vault, "_run_in_console", lambda argv: self.ran.append(argv) or 7):
            code = brain_vault.main(["check"])
        self.assertEqual(code, 7)
        python = self.root / "python" / mac_seams.PYTHON / "bin" / "python3.13"
        argv = self.ran[0]
        self.assertEqual([Path(argv[0]), *argv[1:4], Path(argv[4]), *argv[5:]],
                         [python, "-I", "-S", "-B", self.root / "start.py", "cli", "brain_vault.py", "check"])

    def test_t29_e34_run_in_console_keeps_the_terminal(self):
        children = mac_seams.Children(lambda argv, options: (5, None, None))
        environ = {"TERM": "xterm-256color", "SSH_AUTH_SOCK": "/private/tmp/agent.sock", "TCL_LIBRARY": "/evil"}
        with as_mac(self.home, environ=environ), children.active(), mac_seams.spawn_recorder() as calls:
            code = brain_vault._run_in_console(["/x/python3.13", "-I", "-S", "-B", "start.py", "cli", "brain_vault.py"])
        self.assertEqual(code, 5)
        options = calls[0].options
        self.assertIs(options.get("tools"), True)
        self.assertIs(options.get("new_session"), False)
        for name in ("stdin", "stdout", "stderr", "input", "timeout"):
            self.assertIsNone(options.get(name), name)
        child = children.started[0]
        self.assertFalse(child.options.get("start_new_session", False))
        self.assertEqual((child.env.get("TERM"), child.env.get("SSH_AUTH_SOCK")), ("xterm-256color", "/private/tmp/agent.sock"))
        self.assertNotIn("TCL_LIBRARY", child.env)
        children = mac_seams.Children(lambda argv, options: (0, None, None))
        with children.active(), mac_seams.spawn_recorder() as calls:
            brain_vault._run_in_console(["python.exe", "-I", "-B"])
        self.assertEqual(calls, [])
        self.assertEqual(children.started[0].options, {"shell": False})


# -- T24, T26: the readers of the installed layout ----------------------------------------------------------------------
class Readers(unittest.TestCase):
    def test_t24_e23_an_installed_mac_has_the_tray_and_writes_no_login_item(self):
        home, root, _name = mac_seams.installed_mac_root(self)
        agents = home / "Library" / "LaunchAgents"
        with as_mac(home):
            setup = setup_store.Setup(root, say=lambda line: None, platform="darwin", installed=root)
            self.assertTrue(setup.tray)
            setup.login_item()
            self.assertFalse(agents.exists())
            setup_store.Setup(root, say=lambda line: None, platform="darwin", installed=None).login_item()
        plist = (agents / f"{LABEL}.plist").read_text("utf-8")
        self.assertIn("vault_agent.py", plist)
        self.assertIn("serve", plist)

    def test_t26_e32_the_four_readers_follow_the_layout_once_installed(self):
        home, root, _name = mac_seams.installed_mac_root(self)
        with as_mac(home):
            self.assertEqual(key(portable_vault.installed_layout().root), key(root))
            self.assertEqual(key(store_ops.installed_layout().root), key(root))
            self.assertEqual(key(launch._layout().root), key(root))
            self.assertEqual(key(setup_store._installed_root("darwin")), key(root))
            row = recovery.repair("layout-unproven")
            (root / "config" / "layout.json").unlink()
            for call, error in ((portable_vault.installed_layout, portable_vault.CredentialError),
                                (store_ops.installed_layout, SecretStoreError), (launch._layout, launch.LaunchRefused)):
                with self.subTest(call.__qualname__), self.assertRaises(error) as caught:
                    call()
                args = caught.exception.args
                text = "\n".join(args[0]) if args and isinstance(args[0], list) else str(caught.exception)
                self.assertIn(row, text)
        with as_mac(mac_seams.temporary(self, "empty-home-")):
            self.assertIsNone(portable_vault.installed_layout())
            self.assertIsNone(store_ops.installed_layout())
            self.assertIsNone(launch._layout())
            self.assertIsNone(setup_store._installed_root("darwin"))
        backend = type("Keyring", (), {"__module__": "keyring.backends.macOS"})()
        self.assertEqual(inventory.keyring_backend(lambda: backend), "keyring.backends.macOS.Keyring")

    def test_t29_e34_install_update_resolves_child_process_at_call_time(self):
        home, root, _name = mac_seams.installed_mac_root(self)
        ran, said = [], []

        def run(argv, **options):
            ran.append((argv, options))
            return subprocess.CompletedProcess(argv, 0, "installed\n", "")
        children = mac_seams.Children()
        with as_mac(home), children.active(), mock.patch.object(child_process, "run", run):
            code = launch.install_update(root, say=said.append, lock_free=lambda folder: True)
        self.assertEqual(code, 0)
        self.assertEqual(len(ran), 1)
        self.assertIn("install", ran[0][0])
        self.assertEqual(children.started, [])
        sites, wrong = mac_seams.scan_tree(only={"admin_page/launch.py"})
        self.assertEqual(wrong, [])
        self.assertLessEqual(set(sites), {("admin_page/launch.py", "install_update")})


# -- T25: check on a Mac -----------------------------------------------------------------------------------------------
class Check(unittest.TestCase):
    def setUp(self):
        self.home, self.root, self.name = mac_seams.installed_mac_root(self)
        self.plist = self.home / "Library" / "LaunchAgents" / f"{LABEL}.plist"
        self.plist.parent.mkdir(parents=True)
        self.plist.write_bytes(plistlib.dumps({"Label": LABEL, "EnvironmentVariables": {"PATH": "/usr/bin:/bin"}}))
        self.links, self.rewritten = [], []

    def items(self, writable: bool, exists: bool = True):
        children = mac_seams.Children()

        def symlink(source, target, *a, **k):
            self.links.append((key(source), key(target)))
            mac.link(target, str(source))

        def access(path, mode, *a, **k):
            return writable if key(path) == key("/usr/local/bin") else True
        from install import tools
        with as_mac(self.home) as mac, children.active(), \
                mock.patch.object(os, "symlink", symlink, create=True), mock.patch.object(os, "access", access), \
                mock.patch.object(brain_vault_check, "_user_path", lambda: self.fail("the Windows registry read off Windows")), \
                mock.patch.object(switch, "AUTOSTART", lambda root, name: self.rewritten.append((key(root), name))), \
                mock.patch.object(tools, "admit", lambda *a, **k: {"tools": {}}), \
                mock.patch.object(tools, "record_tool_path", lambda *a, **k: None, create=True):
            if exists:
                mac.folder("/usr/local/bin", 0o755)
            else:
                mac.absent("/usr/local/bin")  # a fresh Apple-silicon Mac has none; a Linux test runner has one
            launcher.write(self.root)
            before = {item.name: item for item in brain_vault_check._launcher_items(self.root)}
            for item in before.values():
                if item.ok is False and item.fix is not None:
                    try:
                        item.fix()
                    except brain_vault_check.FixFailed:
                        pass
            after = {item.name: item for item in brain_vault_check._launcher_items(self.root)}
        return before, after, children

    def test_t25_e29_fix_links_the_launcher_and_rewrites_the_login_item(self):
        before, after, children = self.items(writable=True)
        self.assertIs(before["Launcher on PATH"].ok, False)
        self.assertEqual(self.links, [(key(self.root / "brain-vault"), key(LINK))])
        self.assertIs(after["Launcher on PATH"].ok, True)
        self.assertIs(before["Login item current"].ok, False)
        self.assertEqual(self.rewritten, [(key(self.root), self.name)])
        self.assertEqual(children.started, [])

    def test_t25_e29_an_unwritable_or_missing_folder_says_the_line_and_runs_nothing(self):
        line = (f'sudo mkdir -p /usr/local/bin && sudo ln -sf {shlex.quote(str(self.root / "brain-vault"))} /usr/local/bin/brain-vault')
        for writable, exists in ((False, True), (True, False)):
            with self.subTest(writable=writable, exists=exists):
                self.links.clear()
                _before, after, children = self.items(writable, exists)
                item = after["Launcher on PATH"]
                self.assertIs(item.ok, False)
                self.assertIn(line, item.line())
                self.assertEqual(self.links, [])
                self.assertEqual(children.started, [])


# -- T27: the skill's text ---------------------------------------------------------------------------------------------
class Text(unittest.TestCase):
    def test_t27_e33_skill_md_and_the_acceptance_checklist(self):
        text = (SKILL / "SKILL.md").read_text("utf-8")
        version = re.search(r"(?m)^\s+version:\s*['\"]?(\d+)\.(\d+)\.(\d+)['\"]?\s*$", text)
        self.assertGreaterEqual(tuple(int(part) for part in version.groups()), (2, 4, 0), "the Mac copy arrived in 2.4.0")
        self.assertNotIn("Not yet run on a Mac", text)
        self.assertNotIn("refuses off Windows", text)
        headings = [match.start() for match in re.finditer(r"(?m)^#+ On macOS\b", text)]
        self.assertTrue(headings, "a section On macOS")
        section = text[headings[0]:]
        heading_end = section.index("\n") + 1  # the next heading after the On macOS line itself
        following = re.search(r"(?m)^#+ ", section[heading_end:])
        section = section[:heading_end + following.start()] if following else section
        for words in ("installed copy", "tray", "login item", "brain-vault"):
            self.assertIn(words, section.lower(), words)
        checklist = (SKILL / "MAC-ACCEPTANCE.md").read_text("utf-8")
        steps = re.findall(r"(?m)^(\d+)\. (.*)$", checklist)
        self.assertEqual([int(number) for number, _text in steps], list(range(1, 13)))
        self.assertIn("first.py", steps[0][1])
        self.assertIn("test_state_private_posix.py", steps[5][1])
        self.assertIn("the join line does not install the copy", checklist)


if __name__ == "__main__":
    unittest.main()
