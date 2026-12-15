"""The access list of the installed root (design credential-admin-stage-4.md decisions 1 and 2).

protect(path) gives path an explicit, protected (non-inherited) list: full control for this user (the SID
of the process token, never an environment variable), SYSTEM and Administrators, inherited by every file
and folder below, and nothing else. On Windows it is set with SetNamedSecurityInfoW from the SDDL

  D:P(A;OICI;FA;;;<user SID>)(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)

which also propagates the inheritable entries to what the folder already holds; an explicit entry a
file below carries is not removed (the proof of every start finds it). Then it reads the list back
with admin_page.proof.prove and raises AclError naming what does not hold, with the root-acl-failed row
when the folder is missing, cannot be set, or is owned by another account although the list is set
(review round 6, Y8). No elevation is needed: the owner may change the list of what it owns.

POSIX (macOS from stage 3, card C2): CHMOD(path, 0o700), then the same proof of mode and owner; any line about the
path raises AclError with the POSIX root-acl-failed row (sudo chown "$(id -un)" "<root>", then chmod 700 "<root>":
the root alone, the copy's own folder in the person's home). CHMOD is the seam a test replaces.
"""
from __future__ import annotations

import os
import sys
from pathlib import Path

if __package__ in (None, ""):
    sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

_SE_FILE_OBJECT = 1
_DACL_SECURITY_INFORMATION = 0x00000004
_PROTECTED_DACL_SECURITY_INFORMATION = 0x80000000


class AclError(Exception):
    """The list cannot be set or does not read back; the message names the path, the reason and, when a step by
    hand gets out of it, its row of the recovery table (root-acl-failed; review round 5, X9)."""


def CHMOD(path: str | os.PathLike, mode: int) -> None:  # noqa: N802 - the seam a test replaces (card C16)
    os.chmod(path, mode)


def _row(path: Path) -> str:
    from install import recovery, rollback

    return recovery.repair("root-acl-failed", root=path, command=rollback.owner_command(path, path, reset=False))


def sddl(user_sid: str) -> str:
    return f"D:P(A;OICI;FA;;;{user_sid})(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)"


def _set_windows(path: Path, user_sid: str) -> None:
    import ctypes
    from ctypes import wintypes

    advapi = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel = ctypes.WinDLL("kernel32", use_last_error=True)
    convert = advapi.ConvertStringSecurityDescriptorToSecurityDescriptorW
    convert.restype, convert.argtypes = wintypes.BOOL, (wintypes.LPCWSTR, wintypes.DWORD,
                                                        ctypes.POINTER(ctypes.c_void_p), ctypes.c_void_p)
    get_dacl = advapi.GetSecurityDescriptorDacl
    get_dacl.restype, get_dacl.argtypes = wintypes.BOOL, (ctypes.c_void_p, ctypes.POINTER(wintypes.BOOL),
                                                          ctypes.POINTER(ctypes.c_void_p),
                                                          ctypes.POINTER(wintypes.BOOL))
    set_info = advapi.SetNamedSecurityInfoW
    set_info.restype, set_info.argtypes = wintypes.DWORD, (wintypes.LPWSTR, ctypes.c_int, wintypes.DWORD,
                                                           ctypes.c_void_p, ctypes.c_void_p, ctypes.c_void_p,
                                                           ctypes.c_void_p)
    kernel.LocalFree.restype, kernel.LocalFree.argtypes = ctypes.c_void_p, (ctypes.c_void_p,)
    descriptor = ctypes.c_void_p()
    if not convert(sddl(user_sid), 1, ctypes.byref(descriptor), None):  # SDDL_REVISION_1
        raise AclError(f"{path}: the access list cannot be built (Windows error {ctypes.get_last_error()})")
    try:
        present, defaulted, dacl = wintypes.BOOL(), wintypes.BOOL(), ctypes.c_void_p()
        if not get_dacl(descriptor, ctypes.byref(present), ctypes.byref(dacl), ctypes.byref(defaulted)) \
                or not present.value or not dacl.value:
            raise AclError(f"{path}: the access list cannot be built (Windows error {ctypes.get_last_error()})")
        code = set_info(str(path), _SE_FILE_OBJECT,
                        _DACL_SECURITY_INFORMATION | _PROTECTED_DACL_SECURITY_INFORMATION, None, None, dacl, None)
        if code != 0:
            raise AclError(f"{path}: the access list cannot be set (Windows error {code}). {_row(path)}")
    finally:
        kernel.LocalFree(descriptor)


def protect(path: str | os.PathLike) -> None:
    """Give path the explicit list of the owner, SYSTEM and Administrators, and prove it."""
    from admin_page import proof

    target = Path(os.path.abspath(path))
    if not target.exists():
        raise AclError(f"{target} does not exist. {_row(target)}")
    if os.name == "nt":
        _set_windows(target, proof.current_user_sid())
    else:
        CHMOD(target, 0o700)
    problems = [line for line in proof.prove([target]) if line.startswith(str(target) + ":")]
    if problems and os.name != "nt":  # ACL01: the mode or the owner does not hold; the root alone is put right
        raise AclError("; ".join(problems) + f". {_row(target)}")
    if any(getattr(line, "kind", None) == proof.OWNER for line in problems):  # review round 6, Y8: the list is set,
        raise AclError("; ".join(problems) + f". {_row(target)}")  # but a foreign owner may change it: the owner row
    if problems:
        raise AclError("; ".join(problems))
