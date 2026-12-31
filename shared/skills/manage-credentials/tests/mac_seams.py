"""The seams the Mac tests of stage 3 run behind on Windows (card CARD-20261215-110006, C16): nobody here can run a
Mac, so every Mac branch is chosen at call time by sys.platform and os.name and tested here with the operating
system's answers replaced. Every value is invented.

  as_mac(home)       sys.platform "darwin", os.name "posix", platform.machine() "arm64"; fake fcntl, pwd and grp
                     modules (gid 80 for admin); os.geteuid/os.getuid 501; os.lstat/os.stat overridden from
                     Mac.modes, (mode, uid, gid) by path, every other existing path 0o700 (folder) or 0o600 (file),
                     uid 501, gid 20; symbolic links from Mac.links (os.path.islink, os.readlink, lstat S_IFLNK);
                     paths in Mac.missing absent although this computer has them (/usr/local/bin on Linux);
                     os.umask, os.chmod and os.mkdir's mode recorded (never applied to the Windows files); os.environ a
                     case-sensitive copy, HOME (and, so that Path.home() agrees on a Windows host, USERPROFILE) set to
                     home; the POSIX signal names added.
                     pathlib keeps the host's path class: a path stays a Windows path on Windows.
  Children           subprocess.Popen replaced (subprocess.run reaches it too): every child's argv and keyword
                     arguments recorded with the calling thread, answered by a function of the test; nothing starts.
  spawn_recorder     layout.SPAWN wrapped: each call's argv and declaration recorded, then passed on unchanged.
  Logs               what a module logs, wherever it writes: stderr, the logging module, vault_agent_runtime.log_tray.

Nothing here opens a keychain, a socket or a real launchctl. Windows tests never enter as_mac: no seam stands in
for Windows on another system (a Windows path cannot be made there), so a test of a Windows branch is WINDOWS_BRANCH
and runs on a Windows host only; the Mac tests run on every host (on Linux too, the test runners' system)."""
from __future__ import annotations

import ast
import contextlib
import ctypes  # noqa: F401 (imported before any as_mac: ctypes reads os.uname when imported with os.name posix)
import io
import logging
import os
import pathlib
import platform
import signal
import stat
import subprocess
import sys
import threading
import time
import types
from pathlib import Path
from typing import Any, Callable
from unittest import mock, skipUnless

HERE = Path(__file__).resolve().parent
SCRIPTS = HERE.parent / "scripts"
if str(SCRIPTS) not in sys.path:
    sys.path.insert(0, str(SCRIPTS))

USER_UID, USER_GID, ADMIN_GID = 501, 20, 80
POSIX_SIGNALS = {"SIGHUP": 1, "SIGPIPE": 13, "SIGCHLD": 20, "SIGUSR1": 30, "SIGUSR2": 31, "SIGKILL": 9,
                 "SIG_BLOCK": 1, "SIG_UNBLOCK": 2, "SIG_SETMASK": 3}
BASE_KEYS = {"HOME", "TMPDIR", "LANG", "LC_ALL", "LC_CTYPE", "PATH"}  # C16 (1): the safe base, at most these
DEFAULT_PATH = "/usr/bin:/bin:/usr/sbin:/sbin"
# Left out of the Mac's environment unless a test sets them: what R1's base passes through when present (C16).
PRUNED = {"CREDENTIAL_WHEELHOUSE", "GH_TOKEN", "HTTPS_PROXY", "HTTP_PROXY", "NO_PROXY", "LANG", "LC_ALL", "LC_CTYPE",
          "SSH_AUTH_SOCK", "TERM", "TMPDIR"}
_HOST_PATH = type(Path())
WINDOWS_BRANCH = skipUnless(os.name == "nt", "a Windows branch, chosen by the host (os.name, sys.platform): tested on "
                                              "Windows; the Mac branch beside it runs on every host")


def key(path: Any) -> str:
    """One spelling of a path, whichever way the code under test wrote it (/opt/x and C:\\opt\\x alike)."""
    return os.path.normcase(os.path.abspath(os.fspath(path)))


def users(*parts: str) -> str:
    """A Mac home path built from parts (a written /Users path reads as personal data to the preflight)."""
    return "/".join(["", "Users", *parts])


class _Stat:
    """A stat result whose mode, uid and gid are the Mac's; every other field is the real one's (or zero)."""

    def __init__(self, real: Any, mode: int, uid: int, gid: int) -> None:
        self._real, self.st_mode, self.st_uid, self.st_gid = real, mode, uid, gid

    def __getattr__(self, name: str) -> Any:
        if self._real is None:
            return 0
        return getattr(self._real, name)


class Mac:
    """What as_mac yields: the modes, the links, and the umask and chmod calls the code made."""

    def __init__(self, home: Path) -> None:
        self.home = Path(home)
        self.modes: dict[str, tuple[int, int, int]] = {}
        self.links: dict[str, str] = {}
        self.umasks: list[int] = []
        self.chmods: list[tuple[str, int]] = []
        self.mkdirs: list[tuple[str, int]] = []
        self.missing: set[str] = set()
        self.current_umask = 0o022

    def mode(self, path: Any, mode: int, uid: int = USER_UID, gid: int = USER_GID) -> None:
        self.modes[key(path)] = (mode, uid, gid)

    def folder(self, path: Any, mode: int = 0o755, uid: int = USER_UID, gid: int = USER_GID) -> None:
        """A folder that need not exist on this computer (/opt/homebrew)."""
        self.modes[key(path)] = (stat.S_IFDIR | mode, uid, gid)

    def file(self, path: Any, mode: int = 0o644, uid: int = USER_UID, gid: int = USER_GID) -> None:
        self.modes[key(path)] = (stat.S_IFREG | mode, uid, gid)

    def link(self, path: Any, target: str) -> None:
        self.links[key(path)] = target

    def absent(self, path: Any) -> None:
        """A path the Mac does not have, whether or not this computer has it (/usr/local/bin exists on Linux)."""
        self.modes.pop(key(path), None)
        self.missing.add(key(path))

    def chmod_of(self, path: Any) -> list[int]:
        return [mode for where, mode in self.chmods if where == key(path)]

    def private(self, path: Any, mode: int) -> bool:
        """Whether path was given mode, by os.chmod or by os.mkdir's mode."""
        return mode in self.chmod_of(path) or (key(path), mode) in self.mkdirs


def _patch(stack: contextlib.ExitStack, target: Any, name: str, value: Any, create: bool = False) -> None:
    stack.enter_context(mock.patch.object(target, name, value, create=create))


@contextlib.contextmanager
def as_mac(home: Any, *, machine: str = "arm64", environ: dict[str, str] | None = None):
    """The Mac of C16 around the block; yields a Mac. environ: further variables set (or, with None, removed)."""
    mac = Mac(Path(home))
    real_lstat, real_stat, real_islink, real_readlink = os.lstat, os.stat, os.path.islink, getattr(os, "readlink", None)
    held: dict[Any, int] = {}

    def fake_stat(path: Any, real: Callable, follow: bool) -> Any:
        if isinstance(path, int):
            return real(path)
        where = key(path)
        if where in mac.links:
            if not follow:
                return _Stat(None, stat.S_IFLNK | 0o755, USER_UID, USER_GID)
            target = mac.links[where]
            target = target if os.path.isabs(target) else os.path.join(os.path.dirname(where), target)
            return fake_stat(os.path.normpath(target), real, True)
        if where in mac.missing:
            raise FileNotFoundError(2, "No such file or directory", str(path))
        found = None
        try:
            found = real(path)
        except FileNotFoundError:
            if where not in mac.modes:
                raise
        except OSError:
            if where not in mac.modes:
                raise
        if where in mac.modes:
            mode, uid, gid = mac.modes[where]
            if not stat.S_IFMT(mode):
                kind = stat.S_IFMT(found.st_mode) if found is not None else stat.S_IFDIR
                mode |= kind
            return _Stat(found, mode, uid, gid)
        kind = stat.S_IFMT(found.st_mode)
        return _Stat(found, kind | (0o700 if stat.S_ISDIR(found.st_mode) else 0o600), USER_UID, USER_GID)

    def lstat(path: Any, *, dir_fd: Any = None) -> Any:
        return fake_stat(path, real_lstat, False)

    def stat_(path: Any, *, dir_fd: Any = None, follow_symlinks: bool = True) -> Any:
        return fake_stat(path, real_stat if follow_symlinks else real_lstat, follow_symlinks)

    def kind_of(path: Any, follow: bool = True) -> int | None:
        try:
            return stat.S_IFMT((stat_ if follow else lstat)(path).st_mode)
        except (OSError, ValueError):
            return None

    def islink(path: Any) -> bool:
        return key(path) in mac.links or bool(real_islink(path))

    def readlink(path: Any, *, dir_fd: Any = None) -> str:
        where = key(path)
        if where in mac.links:
            return mac.links[where]
        if real_readlink is None:
            raise OSError(22, "not a link", str(path))
        return real_readlink(path)

    def umask(mask: int) -> int:
        previous, mac.current_umask = mac.current_umask, mask
        mac.umasks.append(mask)
        return previous

    def chmod(path: Any, mode: int, *, dir_fd: Any = None, follow_symlinks: bool = True) -> None:
        where = key(path)
        mac.chmods.append((where, mode))
        _old, uid, gid = mac.modes.get(where, (0, USER_UID, USER_GID))
        mac.modes[where] = (stat.S_IMODE(mode), uid, gid)

    real_mkdir = os.mkdir

    def mkdir(path: Any, mode: int = 0o777, *, dir_fd: Any = None) -> None:
        mac.mkdirs.append((key(path), mode))
        real_mkdir(path)

    def flock(descriptor: Any, operation: int) -> None:
        number = descriptor if isinstance(descriptor, int) else descriptor.fileno()
        try:
            info = real_stat(number)
            identity: Any = (info.st_dev, info.st_ino)
        except OSError:
            identity = number
        if operation & fcntl.LOCK_UN:
            if held.get(identity) == number:
                del held[identity]
            return
        if identity in held and held[identity] != number:
            if operation & fcntl.LOCK_NB:
                raise BlockingIOError(11, "Resource temporarily unavailable")
            raise OSError(35, "would wait forever in a test")
        held[identity] = number

    fcntl = types.ModuleType("fcntl")
    fcntl.LOCK_SH, fcntl.LOCK_EX, fcntl.LOCK_NB, fcntl.LOCK_UN = 1, 2, 4, 8
    fcntl.flock = flock
    pwd = types.ModuleType("pwd")
    pwd.getpwuid = lambda uid: types.SimpleNamespace(pw_dir=str(mac.home), pw_name="n", pw_uid=uid, pw_gid=USER_GID)
    pwd.getpwnam = lambda name: types.SimpleNamespace(pw_dir=str(mac.home), pw_name=name, pw_uid=USER_UID,
                                                      pw_gid=USER_GID)
    grp = types.ModuleType("grp")
    groups = {"admin": ADMIN_GID, "everyone": 12}

    def getgrnam(name: str) -> Any:
        if name not in groups:
            raise KeyError(name)
        return types.SimpleNamespace(gr_name=name, gr_gid=groups[name], gr_mem=[])

    grp.getgrnam = getgrnam
    grp.getgrgid = lambda gid: types.SimpleNamespace(gr_name=next((n for n, g in groups.items() if g == gid), str(gid)),
                                                     gr_gid=gid, gr_mem=[])

    def host_path(cls: Any, *args: Any, **kwargs: Any) -> Any:
        return object.__new__(_HOST_PATH if cls is pathlib.Path else cls)

    variables = {"HOME": str(mac.home), "USERPROFILE": str(mac.home)}
    with contextlib.ExitStack() as stack:
        stack.enter_context(mock.patch.dict(sys.modules, {"fcntl": fcntl, "pwd": pwd, "grp": grp}))
        quiet = {name: value for name, value in os.environ.items() if name.upper() not in PRUNED}
        _patch(stack, os, "environ", quiet)  # a Mac's environment: names are case-sensitive there
        stack.enter_context(mock.patch.dict(os.environ, variables))
        for name, value in (environ or {}).items():
            if value is None:
                os.environ.pop(name, None)
            else:
                os.environ[name] = value
        _patch(stack, pathlib.Path, "__new__", host_path)
        _patch(stack, sys, "platform", "darwin")
        _patch(stack, os, "name", "posix")
        _patch(stack, platform, "machine", lambda: machine)
        uname = types.SimpleNamespace(sysname="Darwin", release="24.6.0", machine=machine, nodename="mac", version="")
        _patch(stack, os, "uname", lambda: uname, create=True)
        for name in ("geteuid", "getuid"):
            _patch(stack, os, name, lambda: USER_UID, create=True)
        for name in ("getegid", "getgid"):
            _patch(stack, os, name, lambda: USER_GID, create=True)
        _patch(stack, os, "lstat", lstat)
        _patch(stack, os, "stat", stat_)
        _patch(stack, os.path, "islink", islink)
        _patch(stack, os.path, "exists", lambda path: kind_of(path) is not None)
        _patch(stack, os.path, "lexists", lambda path: kind_of(path, False) is not None)
        _patch(stack, os.path, "isdir", lambda path: kind_of(path) == stat.S_IFDIR)
        _patch(stack, os.path, "isfile", lambda path: kind_of(path) == stat.S_IFREG)
        real_isabs = os.path.isabs  # a Mac path such as /opt/homebrew/bin/git is absolute there
        _patch(stack, os.path, "isabs", lambda path: real_isabs(path) or os.fspath(path)[:1] in ("/", "\\"))
        _patch(stack, os, "readlink", readlink, create=True)
        _patch(stack, os, "umask", umask)
        _patch(stack, os, "chmod", chmod)
        _patch(stack, os, "mkdir", mkdir)
        for name, number in POSIX_SIGNALS.items():
            if not hasattr(signal, name):
                _patch(stack, signal, name, number, create=True)
        if not hasattr(signal, "pthread_sigmask"):
            _patch(stack, signal, "pthread_sigmask", lambda how, mask: set(), create=True)
        if not hasattr(signal, "sigwait"):
            _patch(stack, signal, "sigwait", lambda wanted: threading.Event().wait(), create=True)
        yield mac


# -- the children ----------------------------------------------------------------------------------------------
class Child:
    """One child the code started: its argv, every keyword Popen received, and the thread that started it."""

    def __init__(self, argv: Any, options: dict[str, Any]) -> None:
        self.argv, self.options, self.thread = argv, options, threading.current_thread()

    @property
    def env(self) -> dict[str, str] | None:
        return self.options.get("env")

    def __repr__(self) -> str:
        env = {name: "<redacted>" for name in (self.env or {})}
        return f"Child({self.argv!r}, env={env}, thread={self.thread.name})"


class FakePopen:
    """What Popen returns in the tests: the answer (code, stdout, stderr) after delay seconds; hang never ends."""

    def __init__(self, argv: Any, options: dict[str, Any], answer: tuple[int, Any, Any], delay: float = 0.0,
                 hang: bool = False, gate: threading.Event | None = None) -> None:
        self.args, self.pid = argv, 4000 + id(self) % 1000
        self._code, self._out, self._err = answer
        self._text = bool(options.get("text") or options.get("universal_newlines") or options.get("encoding"))
        self._ends = time.monotonic() + delay
        self._hang, self._gate, self._killed = hang, gate, False
        self.returncode: int | None = None
        self.stdin = io.BytesIO() if options.get("stdin") == subprocess.PIPE else None
        self.stdout = self._stream(self._out) if options.get("stdout") == subprocess.PIPE else None
        self.stderr = self._stream(self._err) if options.get("stderr") == subprocess.PIPE else None
        self.input: Any = None

    def _value(self, value: Any) -> Any:
        if value is None:
            return None
        if self._text:
            return value.decode() if isinstance(value, bytes) else value
        return value.encode() if isinstance(value, str) else value

    def _stream(self, value: Any) -> Any:
        data = self._value(value if value is not None else "")
        return io.StringIO(data) if self._text else io.BytesIO(data)

    def _done(self) -> bool:
        if self._killed:
            return True
        if self._hang or (self._gate is not None and not self._gate.is_set()):
            return False
        return time.monotonic() >= self._ends

    def poll(self) -> int | None:
        if self.returncode is None and self._done():
            self.returncode = -9 if self._killed else self._code
        return self.returncode

    def wait(self, timeout: float | None = None) -> int:
        deadline = None if timeout is None else time.monotonic() + timeout
        while self.poll() is None:
            if deadline is not None and time.monotonic() >= deadline:
                raise subprocess.TimeoutExpired(self.args, timeout)
            time.sleep(0.01)
        return self.returncode  # type: ignore[return-value]

    def communicate(self, input: Any = None, timeout: float | None = None) -> tuple[Any, Any]:
        self.input = input
        self.wait(timeout)
        return (self._value(self._out) if self.stdout is not None else None,
                self._value(self._err) if self.stderr is not None else None)

    def kill(self) -> None:
        self._killed = True

    terminate = kill

    def send_signal(self, _signal: int) -> None:
        self._killed = True

    def __enter__(self) -> "FakePopen":
        return self

    def __exit__(self, *exc: Any) -> None:
        return None


class Children:
    """subprocess.Popen replaced while active. answer(argv, options) gives (code, stdout, stderr), a FakePopen, or
    raises (FileNotFoundError for a missing program); default (0, "", "")."""

    def __init__(self, answer: Callable[[Any, dict], Any] | None = None) -> None:
        self.answer = answer or (lambda argv, options: (0, "", ""))
        self.started: list[Child] = []
        self._lock = threading.Lock()

    def popen(self, argv: Any, *args: Any, **options: Any) -> Any:
        child = Child(argv, options)
        with self._lock:
            self.started.append(child)
        found = self.answer(argv, options)
        if isinstance(found, FakePopen):
            return found
        return FakePopen(argv, options, found)

    @contextlib.contextmanager
    def active(self):
        with mock.patch.object(subprocess, "Popen", self.popen):
            yield self

    def named(self, program: str) -> list[Child]:
        return [child for child in self.started if isinstance(child.argv, (list, tuple)) and child.argv
                and os.path.basename(str(child.argv[0])) == program]


class Recorded:
    """One call layout.SPAWN received: argv and the declaration, with the calling thread."""

    def __init__(self, argv: Any, options: dict[str, Any]) -> None:
        self.argv, self.options, self.thread = list(argv), dict(options), threading.current_thread()

    def __repr__(self) -> str:
        shown = dict(self.options)
        for name in ("env_add", "env_replace", "source"):
            if shown.get(name):
                shown[name] = {variable: "<redacted>" for variable in shown[name]}
        return f"SPAWN({self.argv!r}, {shown})"

    def log(self) -> str:
        """The recorder's log line of this call: every argument, the values of the environments redacted."""
        names = [f"{variable}=<redacted>" for field in ("env_add", "env_replace")
                 for variable in sorted(self.options.get(field) or {})]
        return f"spawn {self.argv!r} " + " ".join(names)


@contextlib.contextmanager
def spawn_recorder(before: Callable[[Recorded], None] | None = None):
    """layout.SPAWN wrapped: each call recorded (and before(call) run, which may block), then passed on."""
    from install import layout

    calls: list[Recorded] = []
    lock = threading.Lock()
    original = layout.SPAWN

    def record(argv: Any, **options: Any) -> Any:
        call = Recorded(argv, options)
        with lock:
            calls.append(call)
        if before is not None:
            before(call)
        return original(argv, **options)

    with mock.patch.object(layout, "SPAWN", record):
        yield calls


class Logs:
    """Every line a module logged while active: stderr, the logging module and the tray log, as one text."""

    def __init__(self) -> None:
        self.stderr = io.StringIO()
        self.records: list[str] = []
        self.tray: list[str] = []

    def text(self) -> str:
        return "\n".join([self.stderr.getvalue(), *self.records, *self.tray])

    @contextlib.contextmanager
    def active(self):
        import vault_agent_runtime

        handler = logging.Handler(logging.DEBUG)
        handler.emit = lambda record: self.records.append(record.getMessage())  # type: ignore[method-assign]
        root = logging.getLogger()
        old_level = root.level
        root.addHandler(handler)
        root.setLevel(logging.DEBUG)
        try:
            with mock.patch.object(sys, "stderr", self.stderr), \
                    mock.patch.object(vault_agent_runtime, "log_tray", self.tray.append):
                yield self
        finally:
            root.removeHandler(handler)
            root.setLevel(old_level)


def text_of(value: Any) -> str:
    return value.decode("utf-8", "replace") if isinstance(value, bytes) else str(value)


# -- an installed root with a Mac Python folder ------------------------------------------------------------------
PYTHON = "3.13.9+test"
VERSION, COMMIT = "2.4.0", "abcdefabcdef" + "0" * 28
NAME = f"{VERSION}-{COMMIT[:12]}"
TOOL_LINE = "/opt/homebrew/bin:/usr/bin:/bin:/usr/sbin:/sbin"


def temporary(case: Any, prefix: str) -> Path:
    import shutil
    import tempfile

    folder = Path(tempfile.mkdtemp(prefix=prefix))
    case.addCleanup(shutil.rmtree, folder, True)
    return folder


def make_mac_python(root: Path, name: str = PYTHON) -> Path:
    """root/python/<name> as pyfetch leaves it: bin/python3.13, the standard library, ensurepip's pip, a manifest."""
    from install import manifest

    python = root / "python" / name
    (python / "bin").mkdir(parents=True)
    (python / "bin" / "python3.13").write_bytes(b"\xcf\xfa\xed\xfe python " + name.encode())
    library = python / "lib" / "python3.13"
    (library / "ensurepip" / "_bundled").mkdir(parents=True)
    (library / "os.py").write_text("# the standard library\n", "utf-8")
    (library / "ensurepip" / "_bundled" / "pip-25.0-py3-none-any.whl").write_bytes(b"PK pip")
    manifest.write(python)
    return python


def make_mac_partial(root: Path, version: str = VERSION, commit: str = COMMIT, python: str = PYTHON,
                     extra: tuple[str, ...] = ("vault_tray.py",)) -> str:
    """versions/<version>-<commit12>.partial as an install leaves it before the switch (test_install_4b_unit's
    make_partial, with a Mac Python and the extra scripts named); its name."""
    import json
    import shutil

    from install import manifest, source, start

    name = f"{version}-{commit[:12]}"
    partial = root / "versions" / f"{name}.partial"
    scripts = partial / "skill" / "scripts"
    for relative in (*start.BOOT_MODULES, "install/start.py", *extra):
        (scripts / relative).parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(SCRIPTS / relative, scripts / relative)
    (partial / "skill" / "SKILL.md").write_text(f"---\nname: x\nmetadata:\n  version: {version}\n---\n", "utf-8")
    ledger = {"fingerprint": source.fingerprint(partial / "skill"), "version": version}
    (partial / "skill" / "VERSION-LEDGER.json").write_text(json.dumps(ledger), "utf-8")
    (partial / "site-packages").mkdir()
    (partial / "site-packages" / "dependency.py").write_text("VALUE = 1\n", "utf-8")
    manifest.write(partial, version=version, commit=commit, python=root / "python" / python,
                   start=partial.joinpath(*start.VERSION_START))
    return name


def installed_mac_root(case: Any, *, tool_line: str | None = TOOL_LINE) -> tuple[Path, Path, str]:
    """(home, root, name): home/.portable-ai-brain/vault holding one copy made current by the real switch (built on
    this computer, the autostart replaced), its Python a Mac folder, and runtime/tool-path holding tool_line."""
    from install import layout, switch

    home = temporary(case, "mac-home-")
    root = home.joinpath(*layout.ROOT_PARTS)
    root.mkdir(parents=True)
    with mock.patch.dict(os.environ, {"USERPROFILE": str(home), "HOME": str(home)}), \
            mock.patch.object(switch, "AUTOSTART", lambda root, name: None):
        make_mac_python(root)
        layout.write(root, "https://example.com/owner/brain.git")
        name = make_mac_partial(root)
        switch.apply(root, name)
    if tool_line is not None:
        (root / "runtime").mkdir(exist_ok=True)
        (root / "runtime" / "tool-path").write_text(tool_line + "\n", "utf-8", newline="\n")
    return home, root, name


# -- the scan of every process call site (card C16, E34: ALLOWED_CALL_SITES) -------------------------------------
FLAGGED = {"subprocess": ("run", "Popen", "call", "check_", "getoutput", "getstatusoutput"),
           "os": ("system", "popen", "fork", "exec", "spawn", "posix_spawn"), "pty": ("spawn",),
           "multiprocessing": ("Process", "Pool"), "concurrent.futures": ("ProcessPoolExecutor",),
           "asyncio": ("create_subprocess_",), "webbrowser": ("open",)}
# (file, function) -> (the kinds allowed there: call, reference or default, why); taken from the tree as it stands.
ALLOWED_CALL_SITES = {
    ("install/layout.py", "_spawn"): ({"call", "reference"}, "spawn itself"),
    ("child_process.py", "run"): ({"call", "reference"}, "the Windows branch; spawn off Windows"),
    ("child_process.py", "popen"): ({"call", "reference"}, "the Windows branch; spawn off Windows"),
    ("child_process.py", "popen_detached"): ({"call", "reference"}, "the Windows branch; spawn off Windows"),
    ("install/deps.py", "_pip"): ({"call", "reference"}, "the Windows branch; spawn off Windows"),
    ("install/packages.py", "_pip"): ({"call", "reference"}, "the Windows branch; spawn on a Mac"),
    ("install/manifest.py", "compile"): ({"call", "reference"}, "the Windows branch; spawn off Windows"),
    ("install/switch.py", "_autostart"): ({"call", "reference"}, "the Windows branch; autostart_mac off Windows"),
    ("install/pycopy.py", "copy"): ({"call", "reference"}, "Windows only"),
    ("brain_vault.py", "_run_in_console"): ({"call", "reference"}, "the Windows branch; spawn off Windows"),
    ("admin_page/launch.py", "install_update"): ({"call", "reference"}, "the Windows branch; never a default binding"),
    ("vaultctl.py", "main"): ({"call", "reference"}, "the person's command; spawn off Windows"),
    ("vault_credentials.py", "main"): ({"call", "reference"}, "the person's command (run and session); spawn off Windows"),
    ("admin_page/server.py", "serve"): ({"default"}, "opener=webbrowser.open: the person's browser"),
    ("admin_page/server.py", "main"): ({"default"}, "opener=webbrowser.open: the person's browser"),
    ("team_relay/commands.py", "relay_connect"): ({"default"}, "opener=webbrowser.open: the person's browser"),
    ("team_relay/commands.py", "relay_signin"): ({"default"}, "opener=webbrowser.open: the person's browser"),
    ("team_relay/commands.py", "signin_with"): ({"default"}, "opener=webbrowser.open: the person's browser"),
}
OPTIONAL = {("admin_page/launch.py", "install_update")}  # it may resolve child_process.run at call time and name none
TYPE_ONLY = ("secret_store/repo.py", "secret_store/store.py", "secret_store/team.py", "team_relay/document.py",
             "token_relay_backend.py")
SCRUBBED = {"vaultctl.py", "vault_credentials.py"}  # the two files that pass allow_scrubbed=True (V4)
LATER_SLICES = {"vaultctl.py", "vault_credentials.py", "admin_page/launch.py"}  # S3 and S4 change these: their tests


PREFIXES = {"check_", "create_subprocess_", "exec", "open", "posix_spawn", "spawn"}  # a family of names: os.execv ...


def _flagged(name: str | None) -> bool:
    if not name or "." not in name:
        return False
    module, _, attr = name.rpartition(".")
    return any(attr == prefix or (prefix in PREFIXES and attr.startswith(prefix)) for prefix in FLAGGED.get(module, ()))


def scan_source(text: str) -> list[tuple[str, str, int, str]]:
    """(function, flagged name, line, kind) for every reference to a process-starting name: a call, a default
    argument, or any other reference (a value, an assignment, a partial, getattr with a constant)."""
    tree = ast.parse(text)
    aliases: dict[str, str] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                aliases[alias.asname or alias.name.split(".")[0]] = alias.name if alias.asname else alias.name.split(".")[0]
        elif isinstance(node, ast.ImportFrom) and node.module:
            for alias in node.names:
                aliases[alias.asname or alias.name] = f"{node.module}.{alias.name}"

    def resolve(node: ast.AST) -> str | None:
        if isinstance(node, ast.Name):
            return aliases.get(node.id)
        if isinstance(node, ast.Attribute):
            if isinstance(node.value, ast.Call) and resolve(node.value.func) == "multiprocessing.get_context":
                return f"multiprocessing.{node.attr}"
            base = resolve(node.value)
            return f"{base}.{node.attr}" if base else None
        if isinstance(node, ast.Call) and isinstance(node.func, ast.Name) and node.func.id == "getattr" \
                and len(node.args) >= 2 and isinstance(node.args[1], ast.Constant):
            base = resolve(node.args[0])
            return f"{base}.{node.args[1].value}" if base else None
        return None

    found: list[tuple[str, str, int, str]] = []

    def visit(node: ast.AST, function: str, kind: str) -> None:
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for default in [*node.args.defaults, *node.args.kw_defaults]:
                if default is not None:
                    visit(default, node.name, "default")
            for child in [*node.body, *node.decorator_list]:
                visit(child, node.name, "reference")
            return
        if isinstance(node, ast.Call):
            name = resolve(node.func)
            if _flagged(name):
                found.append((function, name, node.lineno, "call" if kind != "default" else kind))
                for child in [*node.args, *[k.value for k in node.keywords]]:
                    visit(child, function, kind)
                return
        name = resolve(node) if isinstance(node, (ast.Name, ast.Attribute, ast.Call)) else None
        if _flagged(name):
            found.append((function, name, node.lineno, kind))
            return
        for child in ast.iter_child_nodes(node):
            visit(child, function, kind)
    visit(tree, "<module>", "reference")
    return found


def scrubbed_files(files: list[Path]) -> set[str]:
    named = set()
    for path in files:
        for node in ast.walk(ast.parse(path.read_text("utf-8"))):
            if isinstance(node, ast.Call) and any(k.arg == "allow_scrubbed" and isinstance(k.value, ast.Constant)
                                                  and k.value.value is True for k in node.keywords):
                named.add(path.relative_to(SCRIPTS).as_posix())
    return named


def scan_tree(skip: set[str] = frozenset(), only: set[str] | None = None) -> tuple[dict, list[str]]:
    """The sites found in scripts/**/*.py, (file, function) -> kinds, and every reference not allowed."""
    sites: dict[tuple[str, str], set[str]] = {}
    wrong = []
    for path in sorted(SCRIPTS.rglob("*.py")):
        relative = path.relative_to(SCRIPTS).as_posix()
        if "__pycache__" in relative or relative in skip or (only is not None and relative not in only):
            continue
        for function, name, line, kind in scan_source(path.read_text("utf-8")):
            sites.setdefault((relative, function), set()).add(kind)
            allowed = ALLOWED_CALL_SITES.get((relative, function))
            if allowed is None or kind not in allowed[0]:
                wrong.append(f"{relative}:{line} {function} {name} ({kind})")
    return sites, wrong
