"""The launch proof of the credential admin page (design credential-admin-page.md 1.5): every path the
page's process runs or reads code and configuration from is writable only by this user, SYSTEM and
Administrators, and no path on the way to it is a link.

prove(required) checks each required path strictly and every ancestor of it for the rights that would
let someone else replace what lies below. It returns one line per problem, each naming the path, the
reason and the repair; an empty list is the proof. Standard library only, and no other module of the
skill: the launcher runs it before any skill import. Nothing is changed.

Strict (a required path): no allow entry for anyone but this user, SYSTEM, Administrators or
TrustedInstaller grants a right that changes the object or what it holds (write or append data, add a
file or a folder, delete a child, delete, change the access list or the owner, generic write or all);
the owner is one of them; the path is not a reparse point (a link or a junction). An ancestor: the same
for the owner and links, and no other account may delete a child, delete or rename the ancestor itself,
or change its access list or owner. Adding a new file or folder to an ancestor is allowed there, since
it cannot replace an existing entry (the drive root grants it to every signed-in user by default).
Deny entries are not credited and inherit-only entries do not apply to the object itself; app package
and capability entries are passed over (APP_CONTAINER_PREFIXES).

POSIX: owner root or this user; a required path writable by group or others refuses; an ancestor
writable by group or others refuses unless its sticky bit is set; a symbolic link anywhere refuses.
Access lists beyond the mode (POSIX ACLs, the macOS extended list) are not read: a known limit. With
trust_admin_group=True (stage 3, card C2, H1: the tools and the checkout outside the vault root, never the root
itself), a path owned by this user or root whose group is admin (gid 80 on a Mac) may have g+w as long as it has no
o+w: a Mac's administrators can change anything on the computer already, the trust Windows places in
Administrators. real_paths(path) gives the real path and the real folder holding each link met on the way, so a
chain of links (a Homebrew interpreter) is proved where it lands.

Every line prove returns is a Line: the text a person reads (a str), carrying as data the path it is
about, its kind (ABSENT: the path does not exist; LINK: a link or junction; OWNER: the owner is not this
user, SYSTEM, Administrators or TrustedInstaller, or there is none; LIST: an entry of the access list, or
a list that cannot be read), whether it is about a folder above a required path, for a LIST line the
trustee of the first entry it objects to, in the form icacls takes (*S-1-5-32-545), and, when that entry
is inherited, the folder it comes from (the nearest folder above holding an entry of its own for that
trustee; review round 6, Y7: /remove:g on the path does nothing to an inherited entry, so the caller
names the source and acts on the path). A caller decides by these, never by the text (review round 5,
X2 and X10).
"""
from __future__ import annotations

import functools
import os
import stat
from pathlib import Path
from typing import Any, Iterable

SYSTEM, ADMINISTRATORS = "S-1-5-18", "S-1-5-32-544"
TRUSTED_INSTALLER = "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464"
CREATOR_OWNER, OWNER_RIGHTS = "S-1-3-0", "S-1-3-4"
# App package (S-1-15-2) and capability (S-1-15-3) SIDs: Windows grants through them only to an app
# container process whose own user and groups pass the ordinary check as well, so they open nothing to
# another account (the user's AppData carries one with full access by default).
APP_CONTAINER_PREFIXES = ("S-1-15-2-", "S-1-15-3-")

FILE_WRITE_DATA, FILE_APPEND_DATA, FILE_DELETE_CHILD = 0x2, 0x4, 0x40
DELETE, WRITE_DAC, WRITE_OWNER = 0x10000, 0x40000, 0x80000
GENERIC_ALL, GENERIC_WRITE = 0x10000000, 0x40000000
STRICT_RIGHTS = (FILE_WRITE_DATA | FILE_APPEND_DATA | FILE_DELETE_CHILD | DELETE | WRITE_DAC | WRITE_OWNER
                 | GENERIC_ALL | GENERIC_WRITE)
ANCESTOR_RIGHTS = FILE_DELETE_CHILD | DELETE | WRITE_DAC | WRITE_OWNER | GENERIC_ALL
REPARSE_POINT = 0x400  # FILE_ATTRIBUTE_REPARSE_POINT

_ALLOW, _DENY, _ALLOW_CALLBACK, _DENY_CALLBACK = 0, 1, 9, 10
_INHERIT_ONLY = 0x08
_INHERITED = 0x10  # INHERITED_ACE: the entry came from a folder above
_SE_FILE_OBJECT, _OWNER_INFO, _DACL_INFO = 1, 0x1, 0x4
_SE_DACL_PRESENT = 0x0004

REPAIR_RIGHTS = ("remove that right (icacls on the path or the folder it inherits from), or move the folder to "
                 "one only you, SYSTEM and Administrators can change")
REPAIR_RIGHTS_POSIX = "make it not writable by group or others (chmod go-w), or move it to a folder only you can change"
REPAIR_LINK = "replace the link or junction with a real folder or file"
ADMIN_GROUP, ADMIN_GID = "admin", 80  # the Mac's administrators (H1)
LINK_LIMIT = 40
# The kinds of a Line (review round 5, X2): what fails, as data.
ABSENT, LINK, OWNER, LIST = "absent", "link", "owner", "list"


class Line(str):
    """One line of prove: the text, with the path it is about, its kind, whether the path is a folder above
    a required one, for a LIST line the trustee of the first entry it objects to (*SID), else None, and the
    folder that entry is inherited from, else None."""

    path: Path
    kind: str
    above: bool
    trustee: str | None
    inherited_from: Path | None

    def __new__(cls, text: str, path: Path, kind: str, above: bool, trustee: str | None = None,
                inherited_from: Path | None = None) -> "Line":
        self = super().__new__(cls, text)
        self.path, self.kind, self.above, self.trustee = path, kind, above, trustee
        self.inherited_from = inherited_from
        return self


class Reason:
    """One thing wrong with a path's owner or list: the text, its kind (OWNER or LIST), the trustee, and for an
    inherited entry the folder it comes from."""

    def __init__(self, text: str, kind: str, trustee: str | None = None, inherited_from: Path | None = None) -> None:
        self.text, self.kind, self.trustee, self.inherited_from = text, kind, trustee, inherited_from


class Unreadable(Exception):
    """The security of a path could not be read; the path counts as not proved."""


def _admin_gid() -> int:
    """The admin group's id, read from grp once per proof (80 when it cannot be read)."""
    try:
        import grp

        return int(grp.getgrnam(ADMIN_GROUP).gr_gid)
    except (ImportError, KeyError, OSError, AttributeError, ValueError):
        return ADMIN_GID


def real_paths(path: str | os.PathLike) -> list[Path]:
    """[path] on Windows. On POSIX the real path of path, then the real folder holding each symbolic link met while
    resolving it (each once, in resolution order); Unreadable naming the link for a dangling link or a loop."""
    given = os.path.abspath(os.fspath(path))
    if os.name == "nt":
        return [Path(given)]
    parts = list(Path(given).parts)
    current, pending, holders, hops = parts[0], parts[1:], [], 0
    while pending:
        part = pending.pop(0)
        if part in ("", "."):
            continue
        if part == "..":
            current = os.path.dirname(current)
            continue
        candidate = os.path.join(current, part)
        if os.path.islink(candidate):
            hops += 1
            if hops > LINK_LIMIT:
                raise Unreadable(f"{given}: {candidate} is a link that cannot be followed (a loop of links)")
            if current not in holders:
                holders.append(current)
            target = Path(os.readlink(candidate))
            if target.is_absolute():
                current, pending = target.parts[0], list(target.parts[1:]) + pending
            else:
                pending = list(target.parts) + pending
        else:
            current = candidate
    if not os.path.lexists(current):
        raise Unreadable(f"{given}: a link on the way to it cannot be followed ({current} does not exist)")
    found: list[Path] = []
    for item in (current, *holders):
        if all(os.path.normcase(str(item)) != os.path.normcase(str(seen)) for seen in found):
            found.append(Path(item))
    return found


def prove(required: Iterable[str | os.PathLike], *, trust_admin_group: bool = False) -> list[Line]:
    """Problems found on the required paths and their ancestors, one Line per path; [] is the proof. With
    trust_admin_group (POSIX only; ignored on Windows) the admin-group rule of H1 applies to every path checked."""
    strict: dict[str, Path] = {}
    for item in required:
        path = Path(os.path.abspath(os.fspath(item)))  # absolute, links not resolved: they must be seen
        strict.setdefault(os.path.normcase(str(path)), path)
    above: dict[str, Path] = {}
    for path in strict.values():
        for parent in path.parents:
            key = os.path.normcase(str(parent))
            if key not in strict:
                above.setdefault(key, parent)
    admin = _admin_gid() if trust_admin_group and os.name != "nt" else None
    problems = [line for path in strict.values() for line in _check(path, True, admin)]
    return problems + [line for path in above.values() for line in _check(path, False, admin)]


def _check(path: Path, strict: bool, admin: int | None = None) -> list[Line]:
    where = "" if strict else " (a folder above a required path)"
    try:
        info = os.lstat(path)
    except FileNotFoundError:
        return [Line(f"{path}{where}: it does not exist. Repair: create it, or start from where it exists", path,
                     ABSENT, not strict)]
    except OSError as exc:
        return [Line(f"{path}{where}: it cannot be read ({exc.strerror}). Repair: check the path and its rights", path,
                     LIST, not strict)]
    if stat.S_ISLNK(info.st_mode) or getattr(info, "st_file_attributes", 0) & REPARSE_POINT:
        return [Line(f"{path}{where}: it is a link or junction. Repair: {REPAIR_LINK}", path, LINK, not strict)]
    try:
        reasons = _windows(path, strict) if os.name == "nt" else _posix(info, strict, admin)
    except Unreadable as exc:
        reasons = [Reason(f"its owner and access list cannot be read ({exc})", LIST)]
    if not reasons:
        return []
    kind = OWNER if any(reason.kind == OWNER for reason in reasons) else LIST  # the owner first: it sets the list
    first = next((reason for reason in reasons if reason.trustee), None)
    repair = REPAIR_RIGHTS if os.name == "nt" else REPAIR_RIGHTS_POSIX
    text = f"{path}{where}: {'; '.join(reason.text for reason in reasons)}. Repair: {repair}"
    return [Line(text, path, kind, not strict, first.trustee if first else None, first.inherited_from if first else None)]


def _posix(info: os.stat_result, strict: bool, admin: int | None = None) -> list[Reason]:
    reasons = []
    if info.st_uid not in (0, os.geteuid()):
        reasons.append(Reason(f"its owner is user id {info.st_uid}, not this user or root", OWNER))
    writable = stat.S_IMODE(info.st_mode) & 0o022
    if admin is not None and not reasons and getattr(info, "st_gid", None) == admin:
        writable &= 0o002  # H1: the admin group may write; other users may not
    if writable and (strict or not info.st_mode & stat.S_ISVTX):
        reasons.append(Reason("its group or other users may write to it", LIST))
    return reasons


# -- Windows ---------------------------------------------------------------------------------------
def _bind(function: Any, restype: Any, *argtypes: Any) -> Any:
    function.restype, function.argtypes = restype, argtypes
    return function


@functools.lru_cache(maxsize=None)
def _api() -> Any:
    import ctypes
    from ctypes import wintypes as w
    from types import SimpleNamespace

    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    p, out = ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)

    class AclSize(ctypes.Structure):
        _fields_ = [("AceCount", w.DWORD), ("AclBytesInUse", w.DWORD), ("AclBytesFree", w.DWORD)]

    class AceHead(ctypes.Structure):  # ACE_HEADER and the access mask; the SID starts at byte 8
        _fields_ = [("AceType", ctypes.c_ubyte), ("AceFlags", ctypes.c_ubyte), ("AceSize", ctypes.c_ushort),
                    ("Mask", w.DWORD)]

    return SimpleNamespace(
        AclSize=AclSize, AceHead=AceHead,
        GetCurrentProcess=_bind(kernel32.GetCurrentProcess, w.HANDLE),
        CloseHandle=_bind(kernel32.CloseHandle, w.BOOL, w.HANDLE),
        LocalFree=_bind(kernel32.LocalFree, p, p),
        OpenProcessToken=_bind(advapi32.OpenProcessToken, w.BOOL, w.HANDLE, w.DWORD, ctypes.POINTER(w.HANDLE)),
        GetTokenInformation=_bind(advapi32.GetTokenInformation, w.BOOL, w.HANDLE, ctypes.c_int, p, w.DWORD,
                                  ctypes.POINTER(w.DWORD)),
        ConvertSidToStringSidW=_bind(advapi32.ConvertSidToStringSidW, w.BOOL, p, ctypes.POINTER(w.LPWSTR)),
        LookupAccountSidW=_bind(advapi32.LookupAccountSidW, w.BOOL, w.LPCWSTR, p, w.LPWSTR,
                                ctypes.POINTER(w.DWORD), w.LPWSTR, ctypes.POINTER(w.DWORD), ctypes.POINTER(w.DWORD)),
        GetNamedSecurityInfoW=_bind(advapi32.GetNamedSecurityInfoW, w.DWORD, w.LPCWSTR, ctypes.c_int, w.DWORD, out,
                                    out, out, out, out),
        GetSecurityDescriptorControl=_bind(advapi32.GetSecurityDescriptorControl, w.BOOL, p, ctypes.POINTER(w.WORD),
                                           ctypes.POINTER(w.DWORD)),
        GetAclInformation=_bind(advapi32.GetAclInformation, w.BOOL, p, p, w.DWORD, ctypes.c_int),
        GetAce=_bind(advapi32.GetAce, w.BOOL, p, w.DWORD, out),
    )


def _sid_text(sid: int) -> str:
    import ctypes
    from ctypes import wintypes

    api, text = _api(), wintypes.LPWSTR()
    if not api.ConvertSidToStringSidW(sid, ctypes.byref(text)) or not text.value:
        raise Unreadable(f"ConvertSidToStringSidW, Windows error {ctypes.get_last_error()}")
    try:
        return text.value
    finally:
        api.LocalFree(ctypes.cast(text, ctypes.c_void_p))


def _sid_name(sid: int, text: str) -> str:
    """DOMAIN\\name for a SID when Windows knows it, with the SID; the SID alone otherwise."""
    import ctypes
    from ctypes import wintypes

    name, domain = ctypes.create_unicode_buffer(256), ctypes.create_unicode_buffer(256)
    name_size, domain_size, use = wintypes.DWORD(256), wintypes.DWORD(256), wintypes.DWORD()
    if _api().LookupAccountSidW(None, sid, name, ctypes.byref(name_size), domain, ctypes.byref(domain_size),
                                ctypes.byref(use)) and name.value:
        return f"{domain.value}\\{name.value} ({text})" if domain.value else f"{name.value} ({text})"
    return text


@functools.lru_cache(maxsize=None)
def current_user_sid() -> str:
    """The user SID of this process's token (never an environment variable)."""
    import ctypes
    from ctypes import wintypes

    api, token = _api(), wintypes.HANDLE()
    if not api.OpenProcessToken(api.GetCurrentProcess(), 0x0008, ctypes.byref(token)):  # TOKEN_QUERY
        raise Unreadable(f"OpenProcessToken, Windows error {ctypes.get_last_error()}")
    try:
        needed = wintypes.DWORD(0)
        api.GetTokenInformation(token, 1, None, 0, ctypes.byref(needed))  # TokenUser, size only
        if not needed.value:
            raise Unreadable(f"GetTokenInformation, Windows error {ctypes.get_last_error()}")
        buffer = ctypes.create_string_buffer(needed.value)
        if not api.GetTokenInformation(token, 1, buffer, needed, ctypes.byref(needed)):
            raise Unreadable(f"GetTokenInformation, Windows error {ctypes.get_last_error()}")
        return _sid_text(ctypes.c_void_p.from_buffer(buffer).value)
    finally:
        api.CloseHandle(token)


def trusted_sids() -> frozenset[str]:
    return frozenset({current_user_sid(), SYSTEM, ADMINISTRATORS, TRUSTED_INSTALLER})


def _windows(path: Path, strict: bool) -> list[Reason]:
    import ctypes
    from ctypes import wintypes

    api, trusted = _api(), trusted_sids()
    owner, dacl, descriptor = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    code = api.GetNamedSecurityInfoW(str(path), _SE_FILE_OBJECT, _OWNER_INFO | _DACL_INFO, ctypes.byref(owner), None,
                                     ctypes.byref(dacl), None, ctypes.byref(descriptor))
    if code != 0:
        raise Unreadable(f"Windows error {code}")
    try:
        reasons = []
        control, revision = wintypes.WORD(), wintypes.DWORD()
        if not api.GetSecurityDescriptorControl(descriptor, ctypes.byref(control), ctypes.byref(revision)):
            raise Unreadable(f"GetSecurityDescriptorControl, Windows error {ctypes.get_last_error()}")
        owner_wrong = False
        if not owner.value:
            reasons.append(Reason("it has no owner", OWNER))
            owner_wrong = True
        else:
            owner_sid = _sid_text(owner.value)
            if owner_sid not in trusted:
                reasons.append(Reason(f"its owner is {_sid_name(owner.value, owner_sid)}, who may change its access list",
                                      OWNER, f"*{owner_sid}"))
                owner_wrong = True
        if not control.value & _SE_DACL_PRESENT or not dacl.value:
            return reasons + [Reason("it has no access list, which lets everyone change it", LIST)]
        size = api.AclSize()
        if not api.GetAclInformation(dacl, ctypes.byref(size), ctypes.sizeof(size), 2):  # AclSizeInformation
            raise Unreadable(f"GetAclInformation, Windows error {ctypes.get_last_error()}")
        rights = STRICT_RIGHTS if strict else ANCESTOR_RIGHTS
        for index in range(size.AceCount):
            ace = ctypes.c_void_p()
            if not api.GetAce(dacl, index, ctypes.byref(ace)) or not ace.value:
                raise Unreadable(f"GetAce, Windows error {ctypes.get_last_error()}")
            head = api.AceHead.from_address(ace.value)
            if head.AceType in (_DENY, _DENY_CALLBACK) or head.AceFlags & _INHERIT_ONLY:
                continue
            if head.AceType not in (_ALLOW, _ALLOW_CALLBACK):
                reasons.append(Reason(f"its access list holds an entry of type {head.AceType}, which the proof does not read",
                                      LIST))
                continue
            sid = _sid_text(ace.value + 8)
            if sid.startswith(APP_CONTAINER_PREFIXES):
                continue  # an app package or capability SID grants only beside the user's own access check
            if sid in trusted or sid == CREATOR_OWNER or (sid == OWNER_RIGHTS and not owner_wrong):
                continue
            if head.Mask & rights:
                source = _inherited_from(path, sid) if head.AceFlags & _INHERITED else None
                came = f", inherited from {source}" if source else ""
                reasons.append(Reason(f"{_sid_name(ace.value + 8, sid)} holds a right to change it (mask {head.Mask:#x}{came})",
                                      LIST, f"*{sid}", source))
        return reasons
    finally:
        api.LocalFree(descriptor)


def _own_entries(path: Path) -> set[str]:
    """The SIDs of the allow entries path holds of its own (not inherited); empty when its list cannot be read."""
    import ctypes

    api = _api()
    dacl, descriptor = ctypes.c_void_p(), ctypes.c_void_p()
    if api.GetNamedSecurityInfoW(str(path), _SE_FILE_OBJECT, _DACL_INFO, None, None, ctypes.byref(dacl), None,
                                 ctypes.byref(descriptor)) != 0:
        return set()
    try:
        found: set[str] = set()
        size = api.AclSize()
        if not dacl.value or not api.GetAclInformation(dacl, ctypes.byref(size), ctypes.sizeof(size), 2):
            return found
        for index in range(size.AceCount):
            ace = ctypes.c_void_p()
            if not api.GetAce(dacl, index, ctypes.byref(ace)) or not ace.value:
                return found
            head = api.AceHead.from_address(ace.value)
            if head.AceType in (_ALLOW, _ALLOW_CALLBACK) and not head.AceFlags & _INHERITED:
                try:
                    found.add(_sid_text(ace.value + 8))
                except Unreadable:
                    pass
        return found
    finally:
        api.LocalFree(descriptor)


def _inherited_from(path: Path, sid: str) -> Path | None:
    """The nearest folder above path holding an entry of its own for sid: where an inherited entry comes from
    (review round 6, Y7); None when no folder above holds one."""
    for parent in path.parents:
        if sid in _own_entries(parent):
            return parent
    return None

