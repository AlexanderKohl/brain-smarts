"""Stage 3, slice S1 (card CARD-20261215-110006, the Mac installed copy): the ground every Mac path stands on, tested
on Windows behind tests/mac_seams.py. T1 (E25) the Windows table byte for byte beside a POSIX rendering; T2 (E1) the
interpreter seam; T3 (E26) the POSIX rows; T4 (E7) the repair commands naming only the copy's own folders; T5 (E6) the
proof of a version folder on a Mac; T6 and T7 (E4, E5) the pinned Python; T8 (E27) real_paths and the admin-group rule;
T9 (E28) the Mac's dependencies; T28 (E31, layout part) HOME; T29 (E34, the parts of child_process, layout, deps,
tray_steps and agent_update) R1, the one way a Mac process starts, and the scan of every process call site. Every
value is invented; every test failed on the code before the build."""
from __future__ import annotations

import hermetic  # noqa: F401 (first: plan R24, tests/hermetic.py)
import hashlib
import inspect
import io
import json
import os
import shlex
import subprocess
import sys
import tarfile
import unittest
from pathlib import Path, PurePosixPath
from types import SimpleNamespace
from unittest import mock

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
sys.path.insert(0, str(SCRIPTS))
sys.path.insert(0, str(HERE))
import mac_seams  # noqa: E402
from mac_seams import BASE_KEYS, DEFAULT_PATH, TOOL_LINE, WINDOWS_BRANCH, as_mac, key, users  # noqa: E402
from mac_seams import (ALLOWED_CALL_SITES, LATER_SLICES, OPTIONAL, SCRUBBED, TYPE_ONLY, scan_source,  # noqa: E402
                       scan_tree, scrubbed_files)
import child_process  # noqa: E402
from admin_page import proof  # noqa: E402
from install import deps, layout, manifest, recovery, rollback, start  # noqa: E402

SNAPSHOT = HERE / "data" / "recovery-table-windows.md"
DANGEROUS = ("TCL_LIBRARY", "DYLD_INSERT_LIBRARIES", "PYTHONPATH", "PIP_INDEX_URL")
SIGNALS = ("SIGTERM", "SIGINT", "SIGHUP", "SIGPIPE", "SIGCHLD", "SIGUSR1", "SIGUSR2")
CLEARED = {name: None for name in ("GH_TOKEN", "CREDENTIAL_WHEELHOUSE", "SSH_AUTH_SOCK", "TERM", "LC_ALL", "LC_CTYPE",
                                   "TMPDIR", "PYTHONDONTWRITEBYTECODE", "HTTP_PROXY", "NO_PROXY")}


def snapshot_body() -> str:
    """The table as Windows rendered it before stage 3: the snapshot without its front matter."""
    text = SNAPSHOT.read_text("utf-8")
    return text.split("\n---\n", 1)[1].strip("\n")


def pyfetch():
    from install import pyfetch as module  # new in S1: imported per test so one missing module fails each test alone

    return module


# -- T1, T3: the recovery table -----------------------------------------------------------------------------------
class RecoveryTable(unittest.TestCase):
    @WINDOWS_BRANCH
    def test_t1_e25_windows_renders_every_row_byte_for_byte_beside_a_posix_rendering(self):
        windows = snapshot_body()
        self.assertEqual(recovery.markdown(start), windows)
        line = recovery.repair("rights-outside", start, path="P", source="", command="C")
        self.assertEqual(line, "Repair: by hand: give P to you, SYSTEM and Administrators alone: C, then start again")
        home = mac_seams.temporary(self, "t1-")
        with as_mac(home):
            posix = recovery.markdown(start)
        self.assertNotEqual(posix, windows, "off Windows markdown() renders the POSIX table (C11)")
        self.assertIn("macOS login keychain", posix)
        self.assertEqual(recovery.markdown(start), windows, "the Windows rendering after a POSIX one is unchanged")

    def test_t3_e26_the_posix_rows(self):
        root = PurePosixPath("/", "Users", "n", ".portable-ai-brain", "vault")
        with as_mac(mac_seams.temporary(self, "t3-")):
            self.assertEqual(recovery.repair("current-json-no-copy", start, root=root),
                             f'Repair: by hand: delete it (rm "{root}/current.json"), then run first.py from the checkout, '
                             "which installs again")
            self.assertIn("macOS login keychain", recovery.repair("keyring", start))
            self.assertIn("-I -S -B", recovery.repair("not-isolated", start, root=root))
            self.assertNotIn("Windows Credential Manager", recovery.repair("keyring", start))
            posix = recovery.posix(recovery.rows(start)["checkout-not-proving"])
            mac_interpreter = recovery.repair("wrong-interpreter", start, python="P", script="S", args="")
        self.assertEqual(mac_interpreter, "Repair: start with P -I -S -B S")  # its posix step (answer 4)
        self.assertIn("chmod go-w {path}", posix["step"])
        self.assertNotIn("powershell", posix["step"].lower())

    @WINDOWS_BRANCH
    def test_t3_e26_the_windows_text_is_unchanged(self):
        with as_mac(mac_seams.temporary(self, "t3-")):
            recovery.repair("wrong-interpreter", start, python="P", script="S", args="")
        self.assertEqual(recovery.repair("wrong-interpreter", start, python="P", script="S", args=""),
                         "Repair: start with P -I -B S", "the Windows text unchanged")


# -- T2 (layout part): the interpreter seam -----------------------------------------------------------------------
class Interpreter(unittest.TestCase):
    @WINDOWS_BRANCH
    def test_t2_e1_interpreter_and_flags_on_windows(self):
        folder = Path(mac_seams.temporary(self, "t2-")) / "python" / "3.13.9"
        self.assertEqual(layout.interpreter(folder), folder / "python.exe")
        self.assertEqual(layout.interpreter(folder, windowless=True), folder / "pythonw.exe")
        self.assertEqual(layout.python_flags(), ("-I", "-B"))

    def test_t2_e1_interpreter_and_flags_on_a_mac(self):
        folder = Path(mac_seams.temporary(self, "t2-")) / "python" / "3.13.9"
        self.assertEqual(layout.PYTHON_FLAGS, ("-I", "-B"))
        with as_mac(folder.parent.parent):
            self.assertEqual(layout.interpreter(folder), folder / "bin" / "python3.13")
            self.assertEqual(layout.interpreter(folder, windowless=True), folder / "bin" / "python3.13")
            self.assertEqual(layout.python_flags(), ("-I", "-S", "-B"))

    def test_t2_e1_compile_and_the_self_check_child_carry_dash_s_on_a_mac(self):
        home = mac_seams.temporary(self, "t2c-")
        python = mac_seams.make_mac_python(home)
        partial = home / "versions" / "2.4.0-abcdefabcdef.partial"
        partial.mkdir(parents=True)
        children = mac_seams.Children()
        with as_mac(home), children.active():
            manifest.compile(partial, layout.interpreter(python))
            rollback.check_child(partial, python)
        self.assertEqual(len(children.started), 2, children.started)
        for child in children.started:
            self.assertEqual(Path(child.argv[0]), python / "bin" / "python3.13")
            self.assertEqual(child.argv[1:4], ["-I", "-S", "-B"], child.argv)


# -- T4, T5: the proof and the repair commands on a Mac ---------------------------------------------------------------
class RepairCommands(unittest.TestCase):
    def setUp(self):
        self.home, self.root, self.name = mac_seams.installed_mac_root(self)

    def test_t4_e7_commands_name_only_the_copys_own_folders(self):
        root, start_py, config = self.root, self.root / "start.py", self.root / "config"
        own = self.root.parent  # ~/.portable-ai-brain: the person's own folder, outside the root
        with as_mac(self.home) as mac:
            mac.folder("/Users", 0o777, 0, 80)
            mac.mode(own, 0o777)
            mac.folder("/opt/homebrew/Cellar", 0o755, 502, 80)
            mac.mode(root / "versions", 0o700, 502, 20)
            lines = {
                "file": rollback.rights_command(start_py, root),
                "folder": rollback.rights_command(config, root),
                "users": rollback.rights_command(Path("/Users"), root),
                "own": rollback.rights_command(own, root),
                "cellar": rollback.owner_command(Path("/opt/homebrew/Cellar"), root),
                "versions": rollback.owner_command(root / "versions", root),
                "root": rollback.owner_command(root, root),
            }
            self.assertTrue(rollback.outside_root(Path("/Users"), root))
            self.assertFalse(rollback.outside_root(config, root))
            self.assertFalse(rollback.outside_root(root, root))
        self.assertEqual(lines["file"], f'chmod go-w {shlex.quote(str(start_py))}')
        self.assertEqual(lines["folder"], f'chmod -R go-w {shlex.quote(str(config))}')
        for name in ("users", "cellar"):
            for word in ("chmod", "chown", "sudo", "-R"):
                self.assertNotIn(word, lines[name], name)
        self.assertIn("the Vault changes nothing outside its root: this Mac's administrator makes it not writable by "
                      "others", lines["users"])
        self.assertEqual(lines["own"], f'chmod go-w {shlex.quote(str(own))}')
        self.assertEqual(lines["versions"], f'sudo chown -R "$(id -un)" {shlex.quote(str(root / "versions"))}')
        self.assertEqual(lines["root"], f'sudo chown "$(id -un)" {shlex.quote(str(root))}')
        for name, line in lines.items():
            self.assertNotIn("icacls", line, name)
            self.assertNotIn("takeown", line, name)

    def test_t4_e7_a_writable_root_start_py_chooses_rights_outside_with_chmod(self):
        with as_mac(self.home) as mac:
            mac.mode(self.root / "start.py", 0o664)
            problems = start.verify(self.root)
            row = rollback.root_row(self.root, start, problems)
        self.assertIn(f'chmod go-w {shlex.quote(str(self.root / "start.py"))}', row)
        self.assertNotIn("icacls", row)
        self.assertNotIn("-R", row)

    def test_t5_e6_a_writable_file_in_the_version_folder_is_the_rebuilds(self):
        target = self.root / "versions" / self.name / "skill" / "scripts" / "vault_tray.py"
        with as_mac(self.home) as mac:
            mac.mode(target, 0o664)
            problems = start.verify(self.root)
            row = rollback.root_row(self.root, start, problems)
        rights = [line for line in problems if getattr(line, "kind", None) == manifest.RIGHTS]
        self.assertEqual([key(line.path) for line in rights], [key(target)], problems)
        self.assertIn("its group or other users may write to it", rights[0])
        self.assertNotIn("chmod", row)
        self.assertIn("moves the failing copy aside and installs again", row)  # no-copy-starts, as on Windows


# -- T6, T7: the pinned Python ------------------------------------------------------------------------------------
def archive(extra: bytes = b"") -> bytes:
    """The fake install_only archive of E4: python/ with a binary, a two-step link chain, a link to a folder (dropped),
    the standard library, a site-packages pip (removed) and ensurepip's wheel."""
    data = io.BytesIO()
    with tarfile.open(fileobj=data, mode="w:gz") as tar:
        def add(name: str, kind: bytes = tarfile.REGTYPE, body: bytes = b"", mode: int = 0o644, target: str = "") -> None:
            info = tarfile.TarInfo(name)
            info.type, info.mode, info.size, info.linkname = kind, mode, len(body), target
            tar.addfile(info, io.BytesIO(body) if body else None)
        for folder in ("python", "python/bin", "python/lib", "python/lib/python3.13", "python/lib/python3.13/site-packages",
                       "python/lib/python3.13/site-packages/pip", "python/lib/python3.13/ensurepip",
                       "python/lib/python3.13/ensurepip/_bundled"):
            add(folder, tarfile.DIRTYPE, mode=0o755)
        add("python/bin/python3", tarfile.SYMTYPE, target="python3.13")
        add("python/bin/python", tarfile.SYMTYPE, target="python3")
        add("python/lib/libpython3.13.dylib", tarfile.SYMTYPE, target="python3.13")
        add("python/bin/python3.13", body=b"\xcf\xfa\xed\xfe interpreter" + extra, mode=0o755)
        add("python/lib/python3.13/os.py", body=b"# os\n")
        add("python/lib/python3.13/site-packages/pip/__init__.py", body=b"# pip\n")
        add("python/lib/python3.13/ensurepip/_bundled/pip-25.0-py3-none-any.whl", body=b"PK wheel")
    return data.getvalue()


class PinnedPython(unittest.TestCase):
    def setUp(self):
        self.home = mac_seams.temporary(self, "pyfetch-")
        self.root = self.home / "vault"
        self.root.mkdir()
        self.data = archive()
        self.pins = self.home / "python-pins.json"
        self.pin(("test", self.data))
        self.lines: list[str] = []

    def pin(self, *builds: tuple[str, bytes]) -> None:
        tag, data = builds[-1]
        entry = {"version": "3.13.9", "tag": tag, "sha256": hashlib.sha256(data).hexdigest(),
                 "url": f"https://example.com/cpython-3.13.9+{tag}-aarch64-apple-darwin-install_only.tar.gz"}
        self.pins.write_text(json.dumps({"format": 1, "binary": "bin/python3.13", "darwin": {"arm64": entry}}), "utf-8")

    def fetch(self, data: bytes, answer=(0, "8.6.15\ntk ok (3, 13, 9)\n", "")):
        module = pyfetch()

        def download(url, into=None):
            if into is not None:
                Path(into).write_bytes(data)
            return data
        children = mac_seams.Children(lambda argv, options: answer if "-c" in argv else (0, "", ""))
        pinned = module.pin
        with as_mac(self.home) as mac, children.active(), mac_seams.spawn_recorder() as calls, \
                mock.patch.object(module, "pin", lambda machine, pins=None: pinned(machine, self.pins)), \
                mock.patch.object(module, "PINS", self.pins), mock.patch.object(module, "DOWNLOAD", download):
            try:
                return module.fetch(self.root, machine="arm64", say=self.lines.append), calls, children, mac, None
            except Exception as exc:  # noqa: BLE001 - the refusal is what some tests look at
                return None, calls, children, mac, exc

    def test_t6_e4_the_archive_becomes_a_proved_folder_named_by_version_and_tag(self):
        dest, calls, _children, mac, error = self.fetch(self.data)
        self.assertIsNone(error)
        self.assertEqual(dest, self.root / "python" / "3.13.9+test")
        binary = (dest / "bin" / "python3.13").read_bytes()
        for name in ("python3", "python"):
            path = dest / "bin" / name
            self.assertTrue(path.is_file() and not path.is_symlink(), name)
            self.assertEqual(path.read_bytes(), binary, name)
            self.assertTrue(any(where.endswith(os.path.normcase(os.path.join("bin", name))) and mode == 0o700
                                for where, mode in mac.chmods), mac.chmods)
        self.assertFalse((dest / "lib" / "libpython3.13.dylib").exists())
        self.assertEqual([line for line in self.lines if line.startswith("dropped link")],
                         ["dropped link lib/libpython3.13.dylib -> python3.13"])
        self.assertFalse((dest / "lib" / "python3.13" / "site-packages" / "pip").exists())
        files = manifest.read(dest)["files"]
        for name in ("bin/python3.13", "bin/python3", "bin/python", "lib/python3.13/os.py",
                     "lib/python3.13/ensurepip/_bundled/pip-25.0-py3-none-any.whl"):
            self.assertIn(name, files)
        first = calls[0]
        self.assertEqual(Path(first.argv[0]).name, "python3.13")
        self.assertIn(".partial", str(first.argv[0]))
        self.assertEqual(first.argv[1:5], ["-I", "-S", "-B", "-c"])
        self.assertIn('Tcl().eval("info patchlevel")', first.argv[5])
        self.assertIn("tkinter.Tk()", first.argv[5])
        self.assertIs(first.options.get("tools"), False)
        self.assertEqual(sorted(path.name for path in (self.root / "python").iterdir()), ["3.13.9+test"])
        other = archive(b" rebuilt")
        self.pin(("test2", other))
        second, _calls, _children, _mac, error = self.fetch(other)
        self.assertIsNone(error)
        self.assertEqual(second, self.root / "python" / "3.13.9+test2")
        self.assertTrue(dest.is_dir(), "the first build stays beside it")

    def test_t7_e5_a_changed_byte_is_refused_before_anything_is_extracted(self):
        changed = bytearray(self.data)
        changed[len(changed) // 2] ^= 0xFF
        _dest, calls, children, _mac, error = self.fetch(bytes(changed))
        self.assertEqual(type(error).__name__, "Refused", error)
        self.assertIn(f"its SHA-256 is {hashlib.sha256(bytes(changed)).hexdigest()}", str(error))
        self.assertIn(f"not the pinned {hashlib.sha256(self.data).hexdigest()}", str(error))
        self.assertEqual(calls, [])
        self.assertEqual(children.started, [])
        self.assertEqual(list((self.root / "python").iterdir()) if (self.root / "python").exists() else [], [])

    def test_t7_e5_a_probe_without_tk_or_that_aborts_is_refused_and_cleaned_up(self):
        for answer, needle in (((0, "8.6.15\n", ""), "exit 0"), ((134, "", "Abort trap"), "exit 134: Abort trap")):
            with self.subTest(answer):
                _dest, _calls, _children, _mac, error = self.fetch(self.data, answer)
                self.assertEqual(type(error).__name__, "Refused", error)
                self.assertIn("the probe failed", str(error))
                self.assertIn(needle, str(error))
                left = [path.name for path in (self.root / "python").iterdir()]
                self.assertFalse([name for name in left if name.endswith((".partial", ".download"))], left)


# -- T8: real_paths and the admin-group rule ----------------------------------------------------------------------
class AdminGroup(unittest.TestCase):
    CELLAR = "/opt/homebrew/Cellar/python@3.13/3.13.9/bin/python3.13"

    def mac(self, mac, bin_mode=0o775, gid=80):
        for folder in ("/", "/opt"):
            mac.folder(folder, 0o755, 0, 0)
        for folder in ("/opt/homebrew", "/opt/homebrew/Cellar"):
            mac.folder(folder, 0o775, 501, 80)
        mac.folder("/opt/homebrew/bin", bin_mode, 501, gid)
        for folder in ("/opt/homebrew/Cellar/python@3.13", "/opt/homebrew/Cellar/python@3.13/3.13.9",
                       "/opt/homebrew/Cellar/python@3.13/3.13.9/bin"):
            mac.folder(folder, 0o755, 501, 20)
        mac.file(self.CELLAR, 0o755, 501, 20)
        mac.link("/opt/homebrew/bin/python3.13", "../Cellar/python@3.13/3.13.9/bin/python3.13")
        mac.link("/opt/homebrew/bin/python3.12", "../Cellar/gone/python3.12")

    def test_t8_e27_real_paths_and_the_flag(self):
        with as_mac(mac_seams.temporary(self, "t8-")) as mac:
            self.mac(mac)
            found = proof.real_paths("/opt/homebrew/bin/python3.13")
            self.assertEqual([key(path) for path in found], [key(self.CELLAR), key("/opt/homebrew/bin")])
            with self.assertRaises(proof.Unreadable) as caught:
                proof.real_paths("/opt/homebrew/bin/python3.12")
            self.assertIn("python3.12", str(caught.exception))
            self.assertEqual(proof.prove(found, trust_admin_group=True), [])
            strict = {key(line.path) for line in proof.prove(found)}
            self.assertTrue({key("/opt/homebrew/bin"), key("/opt/homebrew/Cellar")} <= strict, strict)
        for bin_mode, gid in ((0o777, 80), (0o775, 20)):
            with self.subTest(mode=oct(bin_mode), gid=gid), as_mac(mac_seams.temporary(self, "t8b-")) as mac:
                self.mac(mac, bin_mode, gid)
                for flag in (True, False):
                    named = {key(line.path) for line in proof.prove(found, trust_admin_group=flag)}
                    self.assertIn(key("/opt/homebrew/bin"), named, flag)

    def test_t8_the_flag_is_ignored_on_windows(self):
        folder = mac_seams.temporary(self, "t8w-")
        self.assertEqual(proof.prove([folder], trust_admin_group=True), proof.prove([folder]))


# -- T9: the Mac's dependencies ------------------------------------------------------------------------------------
PINNED = {"cffi": "1.17.1", "pycparser": "2.22", "pystray": "0.19.5"}


def report(path: Path, pinned: dict[str, str]) -> None:
    items = [{"metadata": {"name": name, "version": version},
              "download_info": {"archive_info": {"hashes": {"sha256": hashlib.sha256(name.encode()).hexdigest()}}}}
             for name, version in sorted(pinned.items())]
    path.write_text(json.dumps({"install": items, "environment": {"sys_platform": "darwin",
                                                                  "platform_machine": "arm64"}}), "utf-8")


class Dependencies(unittest.TestCase):
    def setUp(self):
        self.home = mac_seams.temporary(self, "deps-")
        self.wheelhouse = self.home / "wheelhouse"
        self.wheelhouse.mkdir()
        self.python = mac_seams.make_mac_python(self.home) / "bin" / "python3.13"
        self.previous = self.home / "versions" / "2.3.9-aaaaaaaaaaaa"
        (self.previous / "site-packages").mkdir(parents=True)
        (self.previous / "site-packages" / "marker.py").write_text("OLD = 1\n", "utf-8")
        (self.previous / "skill").mkdir()
        (self.previous / "skill" / "requirements-darwin.txt").write_text(self.text(PINNED), "utf-8")
        (self.previous / "requirements-darwin-arm64.lock").write_text("# the previous lock\n", "utf-8")
        self.calls: list[list[str]] = []
        self.resolved = dict(PINNED)

    @staticmethod
    def text(pinned: dict[str, str]) -> str:
        return "".join(f"{name}=={version}\n" for name, version in sorted(pinned.items()))

    def partial(self, label: str, pinned: dict[str, str], lock: bool = False) -> Path:
        partial = self.home / "versions" / f"{label}.partial"
        (partial / "skill").mkdir(parents=True)
        (partial / "skill" / "requirements-darwin.txt").write_text(self.text(pinned), "utf-8")
        if lock:
            (partial / "skill" / "requirements-darwin-arm64.lock").write_text("# the reviewed lock\n", "utf-8")
        return partial

    def pip(self, python, args):
        self.calls.append([str(item) for item in args])
        if "--report" in args:
            report(Path(args[args.index("--report") + 1]), self.resolved)
        return subprocess.CompletedProcess([str(python), *args], 0, b"", b"")

    def install(self, partial: Path, previous: Path | None):
        lock = partial / "skill" / deps.lock_name("darwin", "arm64")
        with as_mac(self.home, environ={"CREDENTIAL_WHEELHOUSE": str(self.wheelhouse)}), \
                mock.patch.object(deps, "_pip", self.pip):
            return deps.install(lock, partial, previous, python=self.python)

    def test_t9_e28_the_whole_set_is_pinned_exactly(self):
        lines = [line.strip() for line in (SCRIPTS.parent / "requirements-darwin.txt").read_text("utf-8").splitlines()
                 if line.strip() and not line.startswith("#")]
        names = set()
        for line in lines:
            self.assertRegex(line, r"^[A-Za-z0-9_.-]+==[0-9][0-9A-Za-z.]*$", line)
            names.add(line.split("==")[0].lower())
        for name in ("cffi", "cryptography", "keyring", "pillow", "pycparser", "pyobjc-core", "pyobjc-framework-cocoa",
                     "pyobjc-framework-quartz", "pystray"):
            self.assertIn(name, names)
        self.assertEqual(sorted(path.name for path in SCRIPTS.parent.glob("requirements-darwin-*.lock")),  # 2.5.3: committed
                         ["requirements-darwin-arm64.lock", "requirements-darwin-x86_64.lock"])
        self.assertEqual(deps.lock_name("win32", "AMD64"), "requirements.lock")
        self.assertEqual(deps.lock_name("darwin", "arm64"), "requirements-darwin-arm64.lock")
        self.assertEqual(deps.lock_name("darwin", "x86_64"), "requirements-darwin-x86_64.lock")
        with self.assertRaises(deps.Refused) as caught:
            deps.lock_name("linux", "x86_64")
        self.assertIn("no lock file for linux x86_64", str(caught.exception))

    def test_t9_e28_the_previous_copy_is_copied_when_the_pinned_set_is_the_same(self):
        partial = self.partial("same", PINNED)
        self.install(partial, self.previous)
        self.assertEqual(self.calls, [])
        self.assertTrue((partial / "site-packages" / "marker.py").is_file())
        self.assertEqual((partial / "requirements-darwin-arm64.lock").read_bytes(),
                         (self.previous / "requirements-darwin-arm64.lock").read_bytes())

    def test_t9_e28_a_changed_set_resolves_against_the_index_then_installs_by_hash(self):
        changed = {**PINNED, "pystray": "0.19.6"}
        self.resolved = changed
        partial = self.partial("changed", changed)
        self.install(partial, self.previous)
        self.assertEqual(len(self.calls), 2, self.calls)
        resolve, install = self.calls
        for word in ("install", "--dry-run", "--ignore-installed", "--only-binary=:all:", "--report"):
            self.assertIn(word, resolve)
        self.assertNotIn("--no-index", resolve)
        self.assertNotIn("--find-links", resolve)
        lock = partial / "requirements-darwin-arm64.lock"
        body = [line for line in lock.read_text("utf-8").splitlines() if line.strip() and not line.startswith("#")]
        pairs = set()
        for first, second in zip(body[::2], body[1::2]):
            self.assertRegex(first, r"^[a-z0-9_.-]+==[^ ]+ \\$")
            self.assertRegex(second.strip(), r"^--hash=sha256:[0-9a-f]{64}$")
            pairs.add(tuple(first.split(" ")[0].split("==")))
        self.assertEqual(pairs, set(changed.items()))
        for word in ("install", "--require-hashes", "--no-deps", "--only-binary=:all:", "--no-compile", "--no-cache-dir",
                     "--no-index", "--find-links"):
            self.assertIn(word, install)
        self.assertEqual(install[install.index("--find-links") + 1], str(self.wheelhouse))
        self.assertEqual(key(install[install.index("-r") + 1]), key(lock))
        self.assertEqual(key(install[install.index("--target") + 1]), key(partial / "site-packages"))

    def test_t9_e28_an_exported_lock_installs_as_on_windows(self):
        partial = self.partial("exported", PINNED, lock=True)
        self.install(partial, None)
        self.assertEqual(len(self.calls), 1, self.calls)
        self.assertNotIn("--dry-run", self.calls[0])
        self.assertIn("--require-hashes", self.calls[0])
        self.assertEqual(key(self.calls[0][self.calls[0].index("-r") + 1]),
                         key(partial / "skill" / "requirements-darwin-arm64.lock"))

    def test_t9_e28_a_resolution_off_the_pinned_set_installs_nothing(self):
        for label, resolved in (("moved", {**PINNED, "pystray": "0.19.4"}),
                                ("missing", {k: v for k, v in PINNED.items() if k != "cffi"}),
                                ("extra", {**PINNED, "six": "1.17.0"})):
            with self.subTest(label):
                self.calls, self.resolved = [], resolved
                with self.assertRaises(deps.Refused) as caught:
                    self.install(self.partial(label, {**PINNED, "pystray": "0.19.6"} if label != "moved" else PINNED),
                                 None)
                self.assertIn("is not the pinned set of requirements-darwin.txt", str(caught.exception))
                self.assertFalse([call for call in self.calls if "--require-hashes" in call], self.calls)

    def test_t9_e28_pip_runs_through_spawn_with_the_proxies_and_without_a_cache(self):
        environ = {**CLEARED, "HTTPS_PROXY": "http://proxy.example:3128", "NO_PROXY": "localhost", "PIP_INDEX_URL": "x",
                   "TCL_LIBRARY": "/evil"}
        children = mac_seams.Children()
        with as_mac(self.home, environ=environ), children.active(), mac_seams.spawn_recorder() as calls:
            self.assertEqual(deps.pip_wheel(self.python).name, "pip-25.0-py3-none-any.whl")
            deps._pip(self.python, ["--version"])
        self.assertEqual(len(calls), 1)
        options = calls[0].options
        self.assertIs(options.get("tools"), False)
        self.assertIs(options.get("capture_output"), True)
        self.assertEqual(options.get("timeout"), deps.PIP_TIMEOUT)
        self.assertEqual(options.get("env_add"), {"HTTPS_PROXY": "http://proxy.example:3128", "NO_PROXY": "localhost",
                                                  "PYTHONIOENCODING": "utf-8"})
        self.assertIn("--no-cache-dir", calls[0].argv)
        env = children.started[0].env
        self.assertLessEqual(set(env), BASE_KEYS | {"HTTPS_PROXY", "NO_PROXY", "PYTHONIOENCODING"}, env)
        self.assertNotIn("PIP_INDEX_URL", env)
        with as_mac(self.home), self.assertRaises(deps.Refused):
            deps.pip_wheel(self.home / "no-python" / "bin" / "python3.13")

    @WINDOWS_BRANCH
    def test_t9_e28_on_windows_pip_has_no_cache_flag_added(self):
        children = mac_seams.Children()
        with children.active(), mock.patch.object(deps, "pip_wheel", lambda python: Path("pip.whl")):
            deps._pip(sys.executable, ["--version"])
        self.assertNotIn("--no-cache-dir", children.started[0].argv)
        self.assertIsNotNone(layout.SPAWN, "the seam exists beside the Windows branch")


# -- T28 (layout part): HOME on a Mac ------------------------------------------------------------------------------
class Home(unittest.TestCase):
    def test_t28_e31_a_missing_or_relative_home_refuses_with_the_posix_row(self):
        with as_mac(mac_seams.temporary(self, "t28-")):
            for environ in ({}, {"HOME": "relative/folder"}):
                with self.subTest(environ), self.assertRaises(layout.LayoutError) as caught:
                    layout.root(environ)
                self.assertIn("HOME is not set to an absolute folder", str(caught.exception))
                self.assertIn("sign in normally (HOME set to your home folder)", str(caught.exception))


# -- T29: R1, the one way a Mac process starts ------------------------------------------------------------------------
class Spawn(unittest.TestCase):
    ADMITTED = {"PATH": "/opt/homebrew/bin", "GIT_CONFIG_GLOBAL": "runtime/gitconfig",
                "GIT_EXEC_PATH": "/opt/homebrew/libexec/git-core", "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"}

    def setUp(self):
        self.home, self.root, self.name = mac_seams.installed_mac_root(self)
        self.environ = {**CLEARED, "TCL_LIBRARY": "/tmp/evil", "DYLD_INSERT_LIBRARIES": "x", "PYTHONPATH": "/p",
                        "PIP_INDEX_URL": "https://index.example", "HTTPS_PROXY": "http://proxy:3128",
                        "PATH": "/usr/local/bin:/usr/bin", "LANG": "en_AU.UTF-8"}
        self.addCleanup(child_process.admit, {}, {})

    def run_mac(self, body, environ=None, answer=None):
        children, logs = mac_seams.Children(answer), mac_seams.Logs()
        with as_mac(self.home, environ={**self.environ, **(environ or {})}), children.active(), \
                mac_seams.spawn_recorder() as calls, logs.active():
            result = body()
        return result, calls, children, logs

    def test_t29_e34_the_signature_and_the_safe_base(self):
        names = set(inspect.signature(layout.spawn).parameters)
        for name in ("tools", "env_add", "env_replace", "allow_scrubbed", "stdin", "stdout", "stderr", "capture_output",
                     "cwd", "new_session", "input", "text", "check", "timeout", "root", "wait", "source"):
            self.assertIn(name, names)
        self.assertEqual(layout.DEFAULT_PATH, DEFAULT_PATH)
        _result, _calls, children, _logs = self.run_mac(lambda: layout.spawn(["/usr/bin/true"], tools=False))
        child = children.started[0]
        self.assertEqual(set(child.env), {"HOME", "LANG", "PATH", "HTTPS_PROXY"}, child.env)
        self.assertEqual(child.env["PATH"], DEFAULT_PATH)
        self.assertIsInstance(child.argv, list)
        self.assertFalse(child.options.get("shell", False))
        self.assertIs(child.options.get("close_fds"), True)
        recorded = []
        fake = {"pthread_sigmask": lambda how, mask: recorded.append(("mask", how, set(mask))),
                "signal": lambda number, handler: recorded.append(("signal", number, handler))}
        with as_mac(self.home), mock.patch.multiple("signal", **fake):
            child.options["preexec_fn"]()
            import signal
            wanted = [("mask", signal.SIG_SETMASK, set())] + [("signal", getattr(signal, name), signal.SIG_DFL)
                                                             for name in SIGNALS]
        self.assertEqual(sorted(recorded, key=str), sorted(wanted, key=str))

    def test_t29_e34_dangerous_names_are_dropped_and_logged_never_raised(self):
        _result, _calls, children, logs = self.run_mac(
            lambda: layout.spawn(["/x"], tools=False, env_add={"TCL_LIBRARY": "/evil", "PYTHONPATH": "/p"}))
        env = children.started[0].env
        self.assertNotIn("TCL_LIBRARY", env)
        self.assertNotIn("PYTHONPATH", env)
        lines = [line for line in logs.text().splitlines() if "spawn dropped" in line]
        self.assertEqual(len(lines), 1, logs.text())
        self.assertIn("TCL_LIBRARY", lines[0])
        self.assertIn("PYTHONPATH", lines[0])

    def test_t29_e34_an_admitted_git_gets_its_own_environment_behind_the_tool_path(self):
        clone = users("n", "clones", "a")

        def body():
            child_process.admit({"git": "/opt/homebrew/bin/git"}, {"git": self.ADMITTED})  # an absolute path on a Mac
            return child_process.run(["git", "status"], capture_output=True, cwd=clone)
        result, calls, children, _logs = self.run_mac(body, answer=lambda argv, options: (0, b"clean\n", b""))
        self.assertIsInstance(result, subprocess.CompletedProcess)
        self.assertEqual(result.stdout, b"clean\n")
        child = children.started[0]
        self.assertEqual(child.argv[0], "/opt/homebrew/bin/git")
        self.assertEqual(child.options.get("cwd"), clone)
        self.assertEqual(child.env["PATH"], TOOL_LINE + ":/opt/homebrew/bin")
        for name, value in self.ADMITTED.items():
            if name != "PATH":
                self.assertEqual(child.env.get(name), value, name)
        for name in DANGEROUS:
            self.assertNotIn(name, child.env)
        self.assertIs(calls[0].options.get("new_session"), False)
        self.assertIs(calls[0].options.get("tools"), True)

    def test_t29_e34_a_caller_environment_is_env_replace_and_the_options_map_one_to_one(self):
        given = {"GIT_CONFIG_NOSYSTEM": "1", "PATH": "/usr/local/bin"}
        log = self.home / "agent.log"

        def body():
            with open(log, "ab") as stream:
                child_process.run(["/usr/local/bin/git", "status"], env=given, stdin=subprocess.DEVNULL)
                child_process.popen_detached(["/bin/sleep", "1"])
                child_process.popen(["/bin/x"], start_new_session=True, stdout=stream)
                child_process.popen(["/bin/x"], stdin=subprocess.DEVNULL, stdout=stream, stderr=subprocess.STDOUT,
                                    start_new_session=True)
                child_process.run(["/bin/x"], creationflags=8)
                child_process.run(["/bin/vaultctl"], cwd=str(self.root))
        _result, calls, children, _logs = self.run_mac(body, environ={"TERM": "xterm-256color"})
        self.assertEqual(calls[0].options.get("env_replace"), given)
        self.assertEqual(calls[0].options.get("stdin"), subprocess.DEVNULL)
        detached = calls[1].options
        self.assertEqual((detached.get("stdin"), detached.get("stdout"), detached.get("stderr")), (subprocess.DEVNULL,) * 3)
        self.assertIs(detached.get("wait"), False)
        self.assertIs(detached.get("new_session"), True)
        self.assertIs(children.started[1].options.get("start_new_session"), True)
        self.assertIs(calls[2].options.get("new_session"), True)
        logged = calls[3].options
        self.assertEqual((logged.get("stdin"), logged.get("stderr")), (subprocess.DEVNULL, subprocess.STDOUT))
        self.assertIsNotNone(logged.get("stdout"))
        self.assertNotIn("creationflags", calls[4].options)
        self.assertNotIn("creationflags", children.started[4].options)
        terminal = calls[5].options
        self.assertEqual((terminal.get("stdin"), terminal.get("stdout"), terminal.get("stderr")), (None, None, None))
        self.assertIs(terminal.get("new_session"), False)
        self.assertEqual(children.started[5].env.get("TERM"), "xterm-256color")
        with as_mac(self.home), mac_seams.spawn_recorder() as refused, self.assertRaises(TypeError):
            child_process.run(["/bin/x"], preexec_fn=lambda: None)
        self.assertEqual(refused, [])

    def test_t29_e34_without_an_installed_copy_the_callers_path_stays(self):
        (self.root / "current.json").unlink()
        (self.root / "runtime" / "tool-path").unlink()
        _result, calls, children, _logs = self.run_mac(lambda: child_process.run(["gh", "--version"], capture_output=True))
        self.assertEqual(calls[0].options["env_replace"]["PATH"], "/usr/local/bin:/usr/bin")
        self.assertEqual(calls[0].options["env_replace"]["HTTPS_PROXY"], "http://proxy:3128")
        self.assertIs(calls[0].options.get("new_session"), False)
        self.assertTrue(children.started[0].env["PATH"].endswith("/usr/local/bin:/usr/bin"))

    def test_t29_e34_no_home_or_no_tool_path_falls_back_and_logs_once(self):
        for label in ("no HOME", "no tool-path"):
            with self.subTest(label):
                environ = {"HOME": None} if label == "no HOME" else {}
                if label == "no tool-path":
                    (self.root / "runtime" / "tool-path").unlink()
                _result, calls, children, logs = self.run_mac(
                    lambda: child_process.run(["gh", "--version"], capture_output=True), environ=environ)
                self.assertEqual(len(calls), 1)
                self.assertIn("/usr/local/bin:/usr/bin", children.started[0].env["PATH"])
                self.assertEqual(len([line for line in logs.text().splitlines() if "check --fix" in line]), 1,
                                 logs.text())

    def test_t29_e34_start_py_children_get_the_tool_path_from_the_root_of_this_sign_in(self):
        import agent_update
        from install import tray_steps

        offer = SimpleNamespace(commit="b" * 40, version="2.4.1")
        extra = {"PYTHONDONTWRITEBYTECODE": "1", "CREDENTIAL_WHEELHOUSE": "/w", "GH_TOKEN": "gh-invented"}
        _r, calls, children, logs = self.run_mac(lambda: (agent_update.install(self.root, offer),
                                                          agent_update.launch_tray(self.root, []),
                                                          tray_steps.launch_tray(self.root, [])), environ=extra)
        self.assertEqual(len(calls), 3, calls)
        install, tray, steps = children.started
        for child in (install, tray):
            self.assertEqual(child.env["PATH"], TOOL_LINE, child)
        for name in ("HTTPS_PROXY", "CREDENTIAL_WHEELHOUSE", "GH_TOKEN"):
            self.assertIn(name, install.env)
        self.assertNotIn("PIP_INDEX_URL", install.env)
        self.assertTrue(steps.env["PATH"].startswith(TOOL_LINE), steps.env["PATH"])
        for name in ("PYTHONDONTWRITEBYTECODE", "TCL_LIBRARY"):
            self.assertNotIn(name, steps.env)
        dropped = [line for line in logs.text().splitlines() if "spawn dropped" in line]
        self.assertTrue(any("TCL_LIBRARY" in line and "PYTHONDONTWRITEBYTECODE" in line for line in dropped), dropped)

    def test_t29_e34_a_child_that_outlives_its_timeout_is_killed(self):
        hanging: list[mac_seams.FakePopen] = []

        def answer(argv, options):
            hanging.append(mac_seams.FakePopen(argv, options, (0, b"", b""), hang=True))
            return hanging[-1]
        with self.assertRaises(subprocess.TimeoutExpired):
            self.run_mac(lambda: child_process.run(["/bin/forever"], timeout=0.1), answer=answer)
        self.assertTrue(hanging[0]._killed)

    def test_t29_e34_linux_and_windows_keep_todays_path(self):
        children = mac_seams.Children()
        with as_mac(self.home), mock.patch.object(sys, "platform", "linux"), children.active(), \
                mac_seams.spawn_recorder() as calls:
            child_process.run(["git", "--version"])
        self.assertEqual(calls, [])
        self.assertEqual(children.started[0].options, {"creationflags": child_process.NO_WINDOW})
        children = mac_seams.Children()
        with children.active(), mac_seams.spawn_recorder() as calls:
            child_process.run(["git", "--version"])
        self.assertEqual(calls, [])
        self.assertEqual(children.started[0].options, {"creationflags": child_process.NO_WINDOW})


# -- T29: the scan of every process call site (ALLOWED_CALL_SITES, in tests/mac_seams.py) ---------------------
class CallSites(unittest.TestCase):
    def test_t29_e34_every_process_site_is_listed_with_a_reason(self):
        sites, wrong = scan_tree(skip=LATER_SLICES)
        self.assertEqual(wrong, [])
        wanted = {site for site in ALLOWED_CALL_SITES if site[0] not in LATER_SLICES and site not in OPTIONAL}
        self.assertEqual(set(sites), wanted)
        for relative in TYPE_ONLY:
            self.assertEqual(scan_source((SCRIPTS / relative).read_text("utf-8")), [], relative)
        others = [path for path in SCRIPTS.rglob("*.py") if path.relative_to(SCRIPTS).as_posix() not in SCRUBBED]
        self.assertEqual(scrubbed_files(others), set(), "allow_scrubbed=True only for the person's own command")

        self.planted_sites_fail_the_scan()

    def planted_sites_fail_the_scan(self):
        planted = ['from os import system\nsystem("x")\n', 'import webbrowser\nwebbrowser.open("x")\n',
                   "import webbrowser\ndef f(opener=webbrowser.open):\n    return opener\n",
                   "import functools, subprocess\nrun = functools.partial(subprocess.run)\n",
                   'import subprocess\nsubprocess.getoutput("x")\n',
                   "from concurrent.futures import ProcessPoolExecutor\nProcessPoolExecutor()\n",
                   'import os\ngetattr(os, "system")("x")\n',
                   "import multiprocessing\nmultiprocessing.get_context('spawn').Process()\n"]
        for text in planted:
            with self.subTest(text):
                self.assertTrue(scan_source(text), text)
        self.assertEqual(scan_source("import subprocess\ndef f() -> subprocess.CompletedProcess:\n    "
                                     "return subprocess.CompletedProcess([], 0)\n"), [])


if __name__ == "__main__":
    unittest.main()
