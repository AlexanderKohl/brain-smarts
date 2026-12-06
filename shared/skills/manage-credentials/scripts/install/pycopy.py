"""The private copy of CPython the installed copy runs on (design credential-admin-stage-4.md decision 5,
R2-6).

copy(src, dest) copies the system installation at src (C:\\Python313) into dest (root\\python\\<version>)
without Lib\\test, Lib\\site-packages, Doc, include, libs, Scripts and every __pycache__, keeping tcl\\,
Lib\\tkinter, DLLs\\_tkinter.pyd and Lib\\ensurepip (whose pip wheel installs the dependencies). It
writes python3XY._pth beside python.exe listing python3XY.zip, ., Lib and DLLs and no "import site", so
no .pth file and no site-packages runs at interpreter start. Then it precompiles the standard library
with the copy itself (python.exe -I -B -m compileall), and only then writes the folder's MANIFEST.json,
so nothing writes into the folder afterwards: every later call of the private Python carries -B.
dest must not exist; links are refused. Windows only, as Stage 4 is (decision 6).
"""
from __future__ import annotations

import os
import shutil
import subprocess
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from install import manifest  # noqa: E402

NO_WINDOW = getattr(subprocess, "CREATE_NO_WINDOW", 0)  # as child_process.NO_WINDOW; the standard library only here
LEFT_OUT = (("Lib", "test"), ("Lib", "site-packages"), ("Doc",), ("include",), ("libs",), ("Scripts",))
KEPT = (("tcl",), ("Lib", "tkinter"), ("DLLs", "_tkinter.pyd"), ("Lib", "ensurepip"), ("python.exe",),
        ("pythonw.exe",))


class Refused(Exception):
    """The copy cannot be made; the message names the path and the repair."""


def dll_stem(src: str | os.PathLike) -> str:
    """python3XY of the installation (from its python3XY.dll)."""
    found = sorted(path.stem for path in Path(src).glob("python3*.dll") if path.stem != "python3")
    if len(found) != 1:
        raise Refused(f"{src} holds no single python3XY.dll. Repair: name a CPython installation folder")
    return found[0]


def _ignore(src: Path):
    left_out = {os.path.normcase(str(src.joinpath(*parts))) for parts in LEFT_OUT}

    def ignore(folder: str, names: list[str]) -> set[str]:
        skipped = {name for name in names if name == "__pycache__"}
        for name in names:
            path = os.path.join(folder, name)
            if os.path.normcase(path) in left_out:
                skipped.add(name)
            elif os.path.islink(path) or (os.name == "nt" and os.lstat(path).st_file_attributes
                                          & manifest.REPARSE_POINT):
                raise Refused(f"{path} is a link or junction. Repair: repair the Python installation")
        return skipped
    return ignore


def pth_text(stem: str) -> str:
    return f"{stem}.zip\n.\nLib\nDLLs\n"


def copy(src: str | os.PathLike, dest: str | os.PathLike) -> Path:
    """Copy, write the ._pth, precompile, then the manifest; dest."""
    src, dest = Path(src), Path(dest)
    if not (src / "python.exe").is_file():
        raise Refused(f"{src} holds no python.exe. Repair: name a CPython installation folder")
    if dest.exists():
        raise Refused(f"{dest} exists. Repair: a Python folder is made once; remove it only when no version names it")
    stem = dll_stem(src)
    dest.parent.mkdir(parents=True, exist_ok=True)
    partial = dest.with_name(dest.name + ".partial")
    if partial.exists():
        shutil.rmtree(partial)
    try:
        shutil.copytree(src, partial, ignore=_ignore(src))
        missing = [os.path.join(*parts) for parts in KEPT if not partial.joinpath(*parts).exists()]
        if missing:
            raise Refused(f"the copy lacks {', '.join(missing)}. Repair: install CPython with tcl/tk")
        (partial / f"{stem}._pth").write_text(pth_text(stem), "ascii", newline="\n")
        done = subprocess.run([str(partial / "python.exe"), "-I", "-B", "-m", "compileall", "-q", "-j", "0",
                               str(partial / "Lib")], capture_output=True, stdin=subprocess.DEVNULL, timeout=1800, creationflags=NO_WINDOW,
                              env={k: v for k, v in os.environ.items() if k.upper() in ("SYSTEMROOT", "TEMP", "TMP")})
        if done.returncode != 0:
            raise Refused(f"the standard library did not compile: {done.stdout.decode('utf-8', 'replace')[-600:]}. "
                          "Repair: repair the Python installation")
        os.replace(partial, dest)
    except BaseException:
        shutil.rmtree(partial, ignore_errors=True)
        raise
    manifest.write(dest)
    return dest
