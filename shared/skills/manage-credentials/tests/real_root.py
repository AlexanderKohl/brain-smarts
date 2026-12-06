"""The real installed root every row test of the recovery table runs on (review round 6, Y3; design
credential-admin-stage-4.md "Recovery table").

RealRootCase builds, once per test module (setUpClass), what the owner's first install builds, with real processes
and no stub of start.py: a local bare origin over file:// holding this skill at two versions (real git), a checkout
cloned from it, the private Python copied from this interpreter's installation, the first version installed by
the real first.py as a child (its prompts answered on stdin), the second by the real `start.py install` as a child
(the mirror fetched from origin, the offer, the export, the locked dependencies from a local wheelhouse, the
compile, the new copy's own --self-check, the switch). The result is the template; setUp copies it, whole, for
each row (the same absolute paths each time, since config\\layout.json pins them) and tearDown removes the copy.

Every row test then runs the printed step as printed and `start.py cli brain_secrets --version` as a child of the
root's own Python with -I -B (assertStarts): the real boot, recover, interpreter check, verify, tools and entry.
admit_tools, BOOT, check_interpreter, RUN_ENTRY and verify are never replaced here or in a row test.

What stands in, by name, and why (each a process or a file at the boundary of the test, never a function of
start.py):
  - install_confirm.py in the committed skill answers the typed version without a window (the one fake the
    paper check of round 6 allows, by name); BRAIN_TEST_TYPED in the child's environment is what is typed.
  - install_vault_agent_login.ps1 in the committed skill records the Python and the root it would register in
    <root>\\autostart-record.json and registers nothing: the real script writes the owner's Startup shortcut and
    logon task, which no test may touch. The record is what a test reads for "the shortcut's Python".
  - the Vault tray is never started: a tray would open the owner's keychain and ask for the unlock. The first.py
    child (run_first) replaces migrate.stop_tray and migrate.start_tray alone, by name (FIRST_DRIVER); migrate.finish
    looks both up when it runs (review round 7, Z8), so the stand-ins are the ones used.
  - the children's keyring backend is the allowlisted Windows Credential Manager class (KEYRING), because the new
    copy's own --self-check resolves the class by name (admin_page.inventory.keyring_backend) and reads nothing;
    the refusing keyring of tests/run_all.py would fail every install. No row test opens a credential.
  - the network: pip installs the locked wheels from a local wheelhouse (install/deps.py, CREDENTIAL_WHEELHOUSE),
    filled once per computer by pip download (the one step that reaches the index), with the hashes checked;
    git fetches from the local origin. gh is the refusing gh.exe of tests/run_all.py, in a folder that proves.

The fixture lives under the real profile folder (SHGetKnownFolderPath, or BRAIN_TEST_PROVED_BASE), never under
TEMP: the proof of every start checks the folders above the root, and this computer's TEMP grants other
accounts the right to delete in it. A killed run leaves its <short>-<hex> folder there; setUpClass sweeps those
older than a day (sweep_old_roots; review round 7, Z8), never the wheelhouse. A base that fails the proof, a missing
git, gh or ssh, or a wheelhouse that cannot be filled fails the module loudly; nothing is skipped. Windows only, as
Stage 4 is (decision 6).
"""
from __future__ import annotations

import ctypes
import json
import os
import re
import secrets
import shutil
import stat
import subprocess
import sys
import time
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
SKILL = HERE.parent
SCRIPTS = SKILL / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))
from admin_page import proof  # noqa: E402
from install import deps, first, layout, manifest, recovery, source, start, switch  # noqa: E402

ENTRY = ["cli", "brain_secrets", "--version"]
TESTS_FOLDER = ".pab-tests"  # under the profile: short, since the row's paths go deep
BASE_VARIABLE = "BRAIN_TEST_PROVED_BASE"
TYPED_VARIABLE = "BRAIN_TEST_TYPED"
KEYRING = "keyring.backends.Windows.WinVaultKeyring"
COMMIT_A = "a" * 40
IGNORED = shutil.ignore_patterns("__pycache__", "*.pyc", ".pytest_cache")
DROPPED = frozenset({"PORTABLE_VAULT_PATH", "PORTABLE_VAULT_PASSPHRASE", "GH_TOKEN", "GITHUB_TOKEN", "GH_HOST",
                     "GH_ENTERPRISE_TOKEN", "GITHUB_ENTERPRISE_TOKEN"})
GIT_IDENTITY = ("-c", "user.name=real root fixture", "-c", "user.email=fixture@example.com", "-c", "core.autocrlf=false",
                "-c", "commit.gpgsign=false", "-c", "init.defaultBranch=main")
# admin_page/proof.py ends its own lines with a repair; they are not rows of the table (round 4).
PROOF_REPAIRS = ("remove that right", "create it, or start from where it exists", "check the path and its rights",
                 "replace the link or junction")
# The answers first.py reads from stdin, in the order it asks: a first install types the URL back, the version and
# yes to the move; a repair types the version; a repair of an unproven layout types the URL first; a first install over
# a journal that holds `launched` types the URL and the version, and is asked for no move (review round 7, Z1).
FIRST, REPAIR, REPAIR_UNPROVEN, LAUNCHED = ("url", "version", "yes"), ("version",), ("url", "version"), ("url", "version")
ROOT_FOLDER = re.compile(r"^[a-z][a-z0-9]*-[0-9a-f]{4}$")  # <short>-<hex>: a module's base folder (setUpClass)
SWEEP_SECONDS = 24 * 3600.0
WINDOWS = unittest.skipUnless(sys.platform == "win32", "Stage 4 installs on Windows only (decision 6)")

CONFIRM_STAND_IN = '''"""Stand-in of tests/real_root.py for install_confirm.py: the typed confirmation of an install or a go-back
answered without a window (the one fake the paper check of review round 6 allows, by name). BRAIN_TEST_TYPED in the
environment is what is typed; else the offered version. Standard library only; nothing here holds a credential."""
from __future__ import annotations

import os
import re
from typing import Any

CHANGED_SHOWN = 20
_VERSION = re.compile(r"[0-9]+\\.[0-9]+\\.[0-9]+")


def accepted(typed: str | None, version: str) -> bool:
    return isinstance(typed, str) and bool(_VERSION.fullmatch(version or "")) and typed.strip() == version


def summary(offer: Any, *, note: str = "") -> str:
    return f"Credential skill {offer.version}" + (f"\\n{note}" if note else "")


def ask(offer: Any, *, verb: str = "Install", note: str = "", window: Any = None) -> bool:
    return accepted(os.environ.get("BRAIN_TEST_TYPED", offer.version), offer.version)
'''

AUTOSTART_STAND_IN = r'''# Stand-in of tests/real_root.py for install_vault_agent_login.ps1: records the Python and the root the real
# script would register (the Startup shortcut and the logon task of the owner, which no test may write) in
# <Root>\autostart-record.json, and registers nothing. The same parameters as the real script.
param(
    [string]$PythonExe = "",
    [string]$Root = "",
    [switch]$Print,
    [switch]$Uninstall
)
$ErrorActionPreference = "Stop"
if (-not $Root) { throw "-Root is required by the stand-in of tests/real_root.py" }
$record = Join-Path $Root "autostart-record.json"
if ($Uninstall) {
    if (Test-Path -LiteralPath $record) { Remove-Item -LiteralPath $record -Force }
    exit 0
}
$data = [ordered]@{ target = $PythonExe; arguments = "-I -B `"$(Join-Path $Root 'start.py')`" tray"; working_directory = $Root }
if ($Print) { $data | ConvertTo-Json -Compress; exit 0 }
$data | ConvertTo-Json -Compress | Set-Content -LiteralPath $record -Encoding UTF8
PLANTED_LINE
'''
# A version whose autostart writes a file into the version's own scripts folder: once switched to, its manifest no
# longer verifies (an extra file), so the switch is undone (the rebuilt-copy-fails row of review round 5).
PLANTED = 'New-Item -ItemType File -Path (Join-Path $PSScriptRoot "planted-by-autostart.txt") -Force | Out-Null'

FIRST_DRIVER = r'''
import sys
scripts, argv = sys.argv[1], sys.argv[2:]
sys.path.insert(0, scripts)
from install import first, migrate
# The Vault tray is not started in a test (it would open the owner's keychain): the two tray steps alone stand in.
migrate.stop_tray = lambda root, **kw: None
migrate.start_tray = lambda root, **kw: "Vault Agent (stand-in of tests/real_root.py)"
sys.exit(first.main(argv))
'''


# -- where the fixture may live ---------------------------------------------------------------------------------
def real_profile() -> Path:
    """The profile folder of the signed-in user from the shell (FOLDERID_Profile), whatever USERPROFILE says now
    (tests/run_all.py points it into the container); HOMEDRIVE and HOMEPATH when the shell cannot be asked."""
    try:
        import ctypes.wintypes as w
        import uuid

        class GUID(ctypes.Structure):
            _fields_ = [("a", w.DWORD), ("b", w.WORD), ("c", w.WORD), ("d", ctypes.c_ubyte * 8)]
        raw = uuid.UUID("{5E6C858F-0E22-4760-9AFE-EA3317B67173}").bytes_le
        guid = GUID(int.from_bytes(raw[:4], "little"), int.from_bytes(raw[4:6], "little"),
                    int.from_bytes(raw[6:8], "little"), (ctypes.c_ubyte * 8)(*raw[8:]))
        found = ctypes.c_wchar_p()
        if ctypes.windll.shell32.SHGetKnownFolderPath(ctypes.byref(guid), 0, None, ctypes.byref(found)) == 0 and found.value:
            return Path(found.value)
    except (AttributeError, OSError):
        pass
    return Path(os.environ.get("HOMEDRIVE", "") + os.environ.get("HOMEPATH", "")) if os.environ.get("HOMEPATH") \
        else Path.home()


def tests_folder() -> Path:
    """<profile>\\.pab-tests, or the folder BRAIN_TEST_PROVED_BASE names."""
    named = os.environ.get(BASE_VARIABLE)
    return Path(named) if named else real_profile() / TESTS_FOLDER


def prove_or_fail(path: Path) -> None:
    """The real proof over path and its ancestors; AssertionError naming every line otherwise (never a skip)."""
    problems = proof.prove([path])
    if problems:
        raise AssertionError(f"{path} does not prove, so no real root can be built under it (set {BASE_VARIABLE} to a "
                             f"folder only you, SYSTEM and Administrators can change):\n" + "\n".join(problems))


def remove_tree(folder: Path) -> None:
    """rmtree that first makes git's read-only objects writable."""
    def retry(function, path, _info):
        try:
            os.chmod(path, stat.S_IWRITE)
            function(path)
        except OSError:
            pass
    if folder.exists():
        if sys.version_info >= (3, 12):
            shutil.rmtree(folder, onexc=retry)
        else:
            shutil.rmtree(folder, onerror=retry)


def sweep_old_roots(folder: Path, now: float | None = None) -> list[Path]:
    """Review round 7, Z8: the <short>-<hex> base folders under folder (a killed run leaves one: its name is random and
    its cleanup never ran) whose change time is older than a day are removed; the wheelhouse, and anything else not
    named that way, never. The folders removed."""
    now = time.time() if now is None else now
    removed = []
    for item in sorted(folder.iterdir()) if folder.is_dir() else []:
        if item.is_dir() and ROOT_FOLDER.match(item.name) and now - item.stat().st_mtime > SWEEP_SECONDS:
            remove_tree(item)
            removed.append(item)
    return removed


def system_path() -> list[str]:
    """PATH without the test container's folders (tests/run_all.py's refusing gh lives in TEMP, which does not prove)."""
    container = os.environ.get("BRAIN_TEST_CONTAINER")
    entries = [entry for entry in os.environ.get("PATH", "").split(os.pathsep) if entry]
    if container:
        base = os.path.normcase(container)
        entries = [entry for entry in entries if not os.path.normcase(entry).startswith(base)]
    return entries


def require_tools() -> dict[str, str]:
    """git, gh and ssh as the system PATH finds them; AssertionError when one is missing (never a skip)."""
    found = {name: shutil.which(name, path=os.pathsep.join(system_path())) for name in ("git", "gh", "ssh")}
    missing = [name for name, path in found.items() if not path]
    if missing:
        raise AssertionError(f"{', '.join(missing)} is not installed or not on PATH; the real root needs the real tools")
    return {name: os.path.abspath(path) for name, path in found.items()}


def git(*args: str, cwd: Path | None = None, env: dict | None = None) -> str:
    done = subprocess.run([require_tools()["git"], *GIT_IDENTITY, *args], cwd=cwd, capture_output=True, text=True,
                          env=env, timeout=300)
    if done.returncode != 0:
        raise AssertionError(f"git {' '.join(args)} failed: {done.stderr.strip() or done.stdout.strip()}")
    return done.stdout.strip()


def ensure_wheelhouse() -> Path:
    """<tests folder>\\wheelhouse holding every wheel of requirements.lock: checked with pip's own dry run against it,
    filled by pip download when it is not (the one step of the fixture that reaches the package index, once per
    computer); AssertionError when it cannot be filled."""
    folder = tests_folder() / "wheelhouse"
    folder.parent.mkdir(parents=True, exist_ok=True)
    pip = [sys.executable, "-m", "pip", "--disable-pip-version-check", "--no-input"]
    check = [*pip, "install", "--dry-run", "--no-index", "--find-links", str(folder), "--require-hashes", "--no-deps",
             "--only-binary=:all:", "-q", "-r", str(deps.LOCK)]
    if folder.is_dir() and subprocess.run(check, capture_output=True, timeout=600).returncode == 0:
        return folder
    partial = folder.with_name(f"wheelhouse.{os.getpid()}")
    remove_tree(partial)
    done = subprocess.run([*pip, "download", "-q", "-r", str(deps.LOCK), "-d", str(partial), "--only-binary=:all:",
                          "--no-deps", "--require-hashes"], capture_output=True, text=True, timeout=900)
    if done.returncode != 0:
        remove_tree(partial)
        raise AssertionError(f"the wheelhouse {folder} could not be filled from the index: {done.stderr.strip()[-600:]}")
    if folder.exists():  # another module filled it meanwhile
        remove_tree(partial)
    else:
        os.rename(partial, folder)
    if subprocess.run(check, capture_output=True, timeout=600).returncode != 0:
        raise AssertionError(f"the wheelhouse {folder} does not hold every locked wheel")
    return folder


def gh_shim(folder: Path) -> Path:
    """tests/run_all.py's refusing gh.exe, in a folder that proves."""
    import importlib.util

    spec = importlib.util.spec_from_file_location("real_root_run_all", HERE / "run_all.py")
    run_all = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = run_all  # dataclasses look their module up while the file runs
    spec.loader.exec_module(run_all)
    return run_all._gh_shim(folder)


def table_repairs(text: str) -> int:
    """How many rows of the recovery table text prints (proof.py's own repairs not counted)."""
    return text.count("Repair: ") - sum(text.count(f"Repair: {tail}") for tail in PROOF_REPAIRS)


# -- the case ---------------------------------------------------------------------------------------------------
@WINDOWS
class RealRootCase(unittest.TestCase):
    """A row test's base: the template built once (setUpClass), copied per test (setUp) into the same place."""

    SHORT = "real"  # the module's short name in the base folder; a subclass sets it
    maxDiff = None

    @classmethod
    def setUpClass(cls) -> None:
        if cls is RealRootCase:
            raise unittest.SkipTest("the base class itself has no rows")
        cls.tools = require_tools()
        folder = tests_folder()
        folder.mkdir(parents=True, exist_ok=True)
        prove_or_fail(folder)
        sweep_old_roots(folder)
        cls.base = folder / f"{cls.SHORT}-{secrets.token_hex(2)}"
        remove_tree(cls.base)
        cls.base.mkdir()
        cls.addClassCleanup(remove_tree, cls.base)
        cls.wheelhouse = ensure_wheelhouse()
        cls.bin = cls.base / "bin"
        gh_shim(cls.bin)
        (cls.base / "tmp").mkdir()
        cls.row, cls.template = cls.base / "row", cls.base / "template"
        cls.row.mkdir()
        cls.origin = cls.row / "origin.git"
        cls.URL = cls.origin.as_uri()
        cls.checkout = cls.row / "checkout"
        cls.home = cls.row / "profile"
        cls.root = cls.home.joinpath(*layout.ROOT_PARTS)
        cls.python = cls.root / "python" / first.python_name()
        cls._build_template()
        os.rename(cls.row, cls.template)

    @classmethod
    def _build_template(cls) -> None:
        cls.work = cls.base / "work"
        cls.work.mkdir()
        git("init", "--quiet", "--bare", str(cls.origin))
        git("init", "--quiet", str(cls.work))
        git("remote", "add", "origin", str(cls.origin), cwd=cls.work)
        (cls.work / "CONTRACT.md").write_text("# Contract stand-in of tests/real_root.py\n", "utf-8")
        cls.commit_a = cls.push_version("1.0.0")
        git("clone", "--quiet", str(cls.origin), str(cls.checkout))
        cls.make_home(cls.home)
        code, out = cls._run_first(cls.home, ("--origin", cls.URL), cls._answers(FIRST, "1.0.0"))
        if code != 0:
            raise AssertionError(f"the first install of the template failed:\n{out}")
        cls.first = f"1.0.0-{cls.commit_a[:12]}"
        cls.commit_b = cls.push_version("1.1.0")
        cls.second = f"1.1.0-{cls.commit_b[:12]}"
        done = cls._start(cls.home, cls.python / "python.exe", ["install"])
        if done.returncode != 0 or json.loads((cls.root / layout.CURRENT).read_text("utf-8")) != \
                {"current": cls.second, "previous": cls.first}:
            raise AssertionError(f"start.py install of the second version failed:\n{done.stdout}{done.stderr}")

    @classmethod
    def make_home(cls, home: Path) -> Path:
        """A profile folder a first install can run under: AppData\\Roaming and Local, and git's identity."""
        for sub in (("AppData", "Roaming"), ("AppData", "Local")):
            home.joinpath(*sub).mkdir(parents=True, exist_ok=True)
        (home / ".gitconfig").write_text("[user]\n\tname = real root fixture\n\temail = fixture@example.com\n", "utf-8")
        return home

    # -- the origin ----------------------------------------------------------------------------------------------
    @classmethod
    def push_version(cls, version: str, *, autostart: str = AUTOSTART_STAND_IN, planted: bool = False,
                     recorded: bool = True) -> str:
        """A commit of this skill at version on origin's main (the stand-ins in place of the confirmation window and
        the autostart script, the ledger recorded unless recorded=False); its id. planted: the autostart writes a file
        into the version's own scripts folder, so the copy fails its manifest once switched to."""
        skill = cls.work / "shared" / "skills" / "manage-credentials"
        remove_tree(skill)
        shutil.copytree(SKILL, skill, ignore=IGNORED)
        (skill / "scripts" / "install_vault_agent_login.ps1").write_text(
            autostart.replace("PLANTED_LINE", PLANTED if planted else ""), "utf-8", newline="\n")
        (skill / "scripts" / "install_confirm.py").write_text(CONFIRM_STAND_IN, "utf-8", newline="\n")
        skill_md = skill / "SKILL.md"
        text, count = re.subn(r"^(\s+version:\s*)[0-9]+\.[0-9]+\.[0-9]+\s*$", rf"\g<1>{version}", skill_md.read_text("utf-8"),
                              count=1, flags=re.MULTILINE)
        if count != 1:
            raise AssertionError("SKILL.md names no metadata.version to set")
        skill_md.write_text(text, "utf-8", newline="\n")
        ledger = {"fingerprint": source.fingerprint(skill) if recorded else "0" * 64, "version": version}
        (skill / source.LEDGER_NAME).write_text(json.dumps(ledger, indent=2) + "\n", "utf-8", newline="\n")
        git("add", "-A", cwd=cls.work)
        git("commit", "--quiet", "--allow-empty", "-m", f"credential skill {version}", cwd=cls.work)
        git("push", "--quiet", "origin", "HEAD:main", cwd=cls.work)
        return git("rev-parse", "HEAD", cwd=cls.work)

    @classmethod
    def offered(cls) -> str:
        """The version origin's main holds now (the row's origin, which a push changed or the template left)."""
        skill_md = git("--git-dir", str(cls.origin), "show", f"main:{source.SKILL_PATH}/SKILL.md")
        return source.version_of(skill_md + "\n")

    # -- the children --------------------------------------------------------------------------------------------
    @classmethod
    def environment(cls, home: Path, **extra: str) -> dict[str, str]:
        """A child's environment: this one without the Python and dropped variables, the profile at home, TEMP in the
        base, gh's shim first on PATH, the allowlisted keyring class, the wheelhouse."""
        env = {k: v for k, v in os.environ.items() if not k.upper().startswith("PYTHON") and k.upper() not in DROPPED}
        env.update({"HOME": str(home), "USERPROFILE": str(home), "APPDATA": str(home / "AppData" / "Roaming"),
                    "LOCALAPPDATA": str(home / "AppData" / "Local"), "TEMP": str(cls.base / "tmp"),
                    "TMP": str(cls.base / "tmp"), "PATH": os.pathsep.join([str(cls.bin), *system_path()]),
                    "PYTHON_KEYRING_BACKEND": KEYRING, deps.WHEELHOUSE_VARIABLE: str(cls.wheelhouse),
                    "GIT_CONFIG_NOSYSTEM": "1", "GIT_TERMINAL_PROMPT": "0"})
        env.update(extra)
        return env

    @classmethod
    def _start(cls, home: Path, python: Path, argv: list[str], *, script: Path | None = None, env: dict | None = None,
               timeout: float = 900) -> subprocess.CompletedProcess:
        root = home.joinpath(*layout.ROOT_PARTS)
        return subprocess.run([str(python), "-I", "-B", str(script or root / start.START), *argv], capture_output=True,
                              text=True, encoding="utf-8", errors="replace", stdin=subprocess.DEVNULL, timeout=timeout,
                              cwd=str(root) if root.is_dir() else str(home), env=cls.environment(home, **(env or {})))

    @classmethod
    def _answers(cls, answers: tuple, version: str) -> str:
        return "".join(({"url": cls.URL, "version": version}.get(answer, answer)) + "\n" for answer in answers)

    @classmethod
    def _run_first(cls, home: Path, argv: tuple, answers: str, *, scripts: Path | None = None,
                   env: dict | None = None) -> tuple[int, str]:
        done = subprocess.run([sys.executable, "-I", "-B", "-c", FIRST_DRIVER, str(scripts or cls.checkout_scripts()), *argv],
                              input=answers, capture_output=True, text=True, encoding="utf-8", errors="replace",
                              timeout=900, cwd=str(home), env=cls.environment(home, **(env or {})))
        return done.returncode, done.stdout + done.stderr

    @classmethod
    def checkout_scripts(cls) -> Path:
        return cls.checkout / "shared" / "skills" / "manage-credentials" / "scripts"

    # -- per test ------------------------------------------------------------------------------------------------
    def setUp(self) -> None:
        remove_tree(self.row)
        shutil.copytree(self.template, self.row, copy_function=shutil.copyfile)
        self.addCleanup(remove_tree, self.row)
        from install import acl

        acl.protect(self.root)  # the copy inherits the row's list; the installed root's is its own (first.py's step 3)

    def start(self, *argv: str, python: Path | None = None, script: Path | None = None, env: dict | None = None,
              timeout: float = 900) -> subprocess.CompletedProcess:
        """The root's start.py (or script) run by the current copy's python.exe (or python) with -I -B, as a child."""
        return self._start(self.home, python or self.python_exe(), list(argv), script=script, env=env, timeout=timeout)

    def python_exe(self, name: str | None = None) -> Path:
        """The python.exe of the copy named (current.json's current by default; the template's when it cannot be read)."""
        name = name or start._name(self.root)
        if name:
            try:
                return switch.python_of(self.root, name) / "python.exe"
            except switch.SwitchError:
                pass
        return self.python / "python.exe"

    def own_start(self, name: str) -> Path:
        return self.root.joinpath("versions", name, *start.VERSION_START)

    def refusal(self, argv: list[str], *, script: Path | None = None, python: Path | None = None, **env: str) -> tuple[int, str]:
        """(exit code, stderr) of the root's start.py (or script, by python) run with argv."""
        done = self.start(*argv, script=script, python=python, env=env or None)
        self.last = done
        return done.returncode, done.stderr

    def assertStarts(self) -> None:
        """start.py cli brain_secrets --version exits 0 and names the version of the copy now current."""
        done = self.start(*ENTRY)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        self.assertIn(f"manage-credentials {(start._name(self.root) or '').partition('-')[0]}", done.stdout)

    def assertRowAlone(self, text: str, key: str, **values) -> str:
        line = recovery.repair(key, start, **values)
        self.assertIn(line, text)
        self.assertEqual(table_repairs(text), 1, text)
        return line

    def run_first(self, *argv: str, answers: tuple = REPAIR, version: str | None = None, scripts: Path | None = None,
                  home: Path | None = None, **env: str) -> tuple[int, str]:
        """The checkout's first.py as a child (--origin <the origin> unless argv says otherwise), its prompts answered
        from stdin in the order given; (exit code, output)."""
        argv = argv or ("--origin", self.URL)
        return self._run_first(home or self.home, argv, self._answers(answers, version or self.offered()),
                               scripts=scripts, env=env or None)

    def run_step(self, command: str) -> subprocess.CompletedProcess:
        """A printed by-hand command line (icacls, rmdir, del, takeown), run as printed, through cmd."""
        return subprocess.run(command, shell=True, capture_output=True, text=True, timeout=120)

    def step(self, command: str) -> subprocess.CompletedProcess:
        """run_step, which must exit 0."""
        done = self.run_step(command)
        self.assertEqual(done.returncode, 0, command + "\n" + done.stdout + done.stderr)
        return done

    def ok(self, *argv: str, **options) -> subprocess.CompletedProcess:
        """start(*argv), which must exit 0."""
        done = self.start(*argv, **options)
        self.assertEqual(done.returncode, 0, done.stdout + done.stderr)
        return done

    def current(self) -> tuple[str | None, str | None]:
        data = json.loads((self.root / layout.CURRENT).read_text("utf-8"))
        return data.get("current"), data.get("previous")

    def autostart_record(self) -> dict:
        """What the stand-in autostart script recorded last (the real one's shortcut and task)."""
        return json.loads((self.root / "autostart-record.json").read_text("utf-8-sig"))

    def break_current(self) -> None:
        """The current copy fails its boot check and its verification: one byte of a boot module changed."""
        path = self.root / "versions" / self.second / "skill" / "scripts" / "install" / "switch.py"
        path.write_bytes(path.read_bytes() + b"#")

    def break_previous(self) -> None:
        path = self.root / "versions" / self.first / "skill" / "scripts" / "install" / "layout.py"
        path.write_bytes(path.read_bytes() + b"#")

    def break_current_verify_only(self) -> None:
        """The current copy boots (its boot modules stand) but fails its verification: one dependency changed."""
        (self.root / "versions" / self.second / "site-packages" / "six.py").write_text("# changed\n", "utf-8")

    def journal(self, steps, **values) -> None:
        data = {"steps": list(steps), "started": "2026-12-06T04:00:00+10:00", **values}
        (self.root / "migration.json").write_text(json.dumps(data), "utf-8")

    def make_partial(self, name: str, source_name: str | None = None) -> Path:
        """versions\\<name>.partial, a copy of an installed version (the current one by default)."""
        partial = self.root / "versions" / f"{name}.partial"
        remove_tree(partial)
        shutil.copytree(self.root / "versions" / (source_name or self.second), partial, copy_function=shutil.copyfile)
        return partial

    def make_version(self, version: str, commit: str) -> str:
        """versions\\<version>-<commit12>.partial that verifies: a copy of the current version with SKILL.md at version,
        its ledger recorded over the files and its manifest written again; the name."""
        name = f"{version}-{commit[:12]}"
        partial = self.make_partial(name)
        skill = partial / "skill"
        skill_md = skill / "SKILL.md"
        skill_md.write_text(re.sub(r"^(\s+version:\s*)[0-9]+\.[0-9]+\.[0-9]+\s*$", rf"\g<1>{version}",
                                   skill_md.read_text("utf-8"), count=1, flags=re.MULTILINE), "utf-8", newline="\n")
        (skill / source.LEDGER_NAME).write_text(json.dumps({"fingerprint": source.fingerprint(skill), "version": version}),
                                                "utf-8", newline="\n")
        manifest.write(partial, version=version, commit=commit, python=self.python, start=partial.joinpath(*start.VERSION_START))
        return name

    def scratch(self, name: str) -> Path:
        """A folder beside the profile, in the row (it proves, as the row does); made empty."""
        folder = self.row / name
        remove_tree(folder)
        folder.mkdir(parents=True)
        return folder
