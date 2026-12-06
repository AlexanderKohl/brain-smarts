"""The Vault Agent's named pipes on Windows: the pipe's descriptor, its proof and the listener."""

from __future__ import annotations

import functools
import time
from multiprocessing import AuthenticationError
from types import SimpleNamespace
from typing import Any

from vault_agent_runtime import (
    NotPrivate,
    _ACL_SIZE_INFORMATION,
    _ALLOW_ACE,
    _DACL_INFO,
    _FILE_ALL_ACCESS,
    _INHERITED_ACE,
    _OWNER_INFO,
    _SE_DACL_PRESENT,
    _SE_DACL_PROTECTED,
    _SYSTEM_SID,
    _bind,
    _failed,
    _local_free,
    _sid_text,
    _win_api,
    current_user_sid,
)

# -- the agent's named pipes on Windows (Stage 4, decision 7a; vault review M1) --------------------
_SE_KERNEL_OBJECT = 6
_PIPE_REJECT_REMOTE_CLIENTS = 0x00000008
_PIPE_BUFFER = 8192


@functools.lru_cache(maxsize=None)
def _pipe_api() -> SimpleNamespace:
    import ctypes
    from ctypes import wintypes as w

    advapi32 = ctypes.WinDLL("advapi32", use_last_error=True)
    out = ctypes.POINTER(ctypes.c_void_p)

    class SecurityAttributes(ctypes.Structure):
        _fields_ = [("nLength", w.DWORD), ("lpSecurityDescriptor", ctypes.c_void_p), ("bInheritHandle", w.BOOL)]

    return SimpleNamespace(
        SecurityAttributes=SecurityAttributes,
        GetSecurityInfo=_bind(advapi32.GetSecurityInfo, w.DWORD, w.HANDLE, ctypes.c_int, w.DWORD, out, out, out, out,
                              out),
    )


def pipe_descriptor_text(sid: str) -> str:
    """The pipe's descriptor in SDDL: owner the user; a protected list of two full-access allow entries,
    the user and SYSTEM, and nothing else (no Everyone, no anonymous, no Administrators)."""
    return f"O:{sid}D:P(A;;FA;;;{sid})(A;;FA;;;SY)"


def pipe_descriptor_entries(handle: int, address: str) -> tuple[str, int, list[tuple[int, int, int, str]]]:
    """Read back the descriptor of an open pipe handle: (owner SID, control bits, [(entry type, entry
    flags, access mask, trustee SID)] in list order). Raises NotPrivate when a call fails."""
    import ctypes
    from ctypes import wintypes

    api, pipe = _win_api(), _pipe_api()
    owner, dacl, descriptor = ctypes.c_void_p(), ctypes.c_void_p(), ctypes.c_void_p()
    code = pipe.GetSecurityInfo(handle, _SE_KERNEL_OBJECT, _OWNER_INFO | _DACL_INFO, ctypes.byref(owner), None,
                                ctypes.byref(dacl), None, ctypes.byref(descriptor))
    if code != 0:
        raise _failed(address, "reading the pipe's owner and access list", code)
    try:
        control, revision = wintypes.WORD(), wintypes.DWORD()
        if not api.GetSecurityDescriptorControl(descriptor, ctypes.byref(control), ctypes.byref(revision)):
            raise _failed(address, "GetSecurityDescriptorControl", ctypes.get_last_error())
        owner_sid = _sid_text(api, owner.value, address) if owner.value else ""
        entries: list[tuple[int, int, int, str]] = []
        if control.value & _SE_DACL_PRESENT and dacl.value:
            size = api.AclSize()
            if not api.GetAclInformation(dacl, ctypes.byref(size), ctypes.sizeof(size), _ACL_SIZE_INFORMATION):
                raise _failed(address, "GetAclInformation", ctypes.get_last_error())
            for index in range(size.AceCount):
                ace = ctypes.c_void_p()
                if not api.GetAce(dacl, index, ctypes.byref(ace)) or not ace.value:
                    raise _failed(address, "GetAce", ctypes.get_last_error())
                head = api.AceHead.from_address(ace.value)
                trustee = _sid_text(api, ace.value + 8, address) if head.AceType == _ALLOW_ACE else ""
                entries.append((head.AceType, head.AceFlags, head.Mask, trustee))
        return owner_sid, control.value, entries
    finally:
        _local_free(api, descriptor, address)


def prove_pipe_private(handle: int, address: str, sid: str) -> None:
    """The proof of the pipe's descriptor, read back from the handle: an access list present and
    protected, owner the user, only allow entries for the user and SYSTEM, none inherited, the user's
    with full access. Raises NotPrivate otherwise."""
    owner, control, entries = pipe_descriptor_entries(handle, address)
    if not control & _SE_DACL_PRESENT:
        raise NotPrivate(address, "the pipe has no access list, which lets everyone in")
    if not control & _SE_DACL_PROTECTED:
        raise NotPrivate(address, "the pipe's access list is not protected")
    if owner != sid:
        raise NotPrivate(address, "the pipe's owner is not this user")
    user_full = False
    for kind, flags, mask, trustee in entries:
        if kind != _ALLOW_ACE:
            raise NotPrivate(address, "the pipe's access list holds an entry that is not an allow entry")
        if flags & _INHERITED_ACE:
            raise NotPrivate(address, "the pipe's access list holds an inherited entry")
        if trustee not in (sid, _SYSTEM_SID):
            raise NotPrivate(address, f"the pipe's access list grants a right to {trustee}")
        if trustee == sid and mask & _FILE_ALL_ACCESS == _FILE_ALL_ACCESS:
            user_full = True
    if not user_full:
        raise NotPrivate(address, "this user's entry on the pipe does not grant full access")


class PipeListener:
    """The agent's listener on Windows: one or more pipe names, accepted on together.

    Every instance of every name is created with the explicit descriptor of pipe_descriptor_text (never
    the system's default, which lets Everyone read and the anonymous account in) and with
    PIPE_REJECT_REMOTE_CLIENTS; the first instance of each name with FILE_FLAG_FIRST_PIPE_INSTANCE, so a
    name another process holds is never shared, and its descriptor is read back and proved
    (prove_pipe_private) before anything is accepted. A name in `optional` that cannot be taken is left
    out and named in `skipped` (the fixed name of 1.0.0); any other failure closes what was made and
    raises. accept() hands back the connection without any handshake: the agent runs the challenge in
    the connection's worker thread under a time limit, so a client that stalls holds up only its own
    worker (vault review M1). As with multiprocessing's listener, close() does not end an accept that
    waits: the agent's _wake_accept connects once, that accept returns, and the names are released then."""

    def __init__(self, addresses: list[str], optional: frozenset[str] | set[str] = frozenset()) -> None:
        import ctypes
        import threading
        import _winapi

        self._winapi = _winapi
        self._guard = threading.Lock()
        self._closed = False
        self._released = False
        self._accepting = False
        self._names: list[str] = []
        self._pending: dict[str, list[Any]] = {}  # address -> [handle or None, overlapped or None]
        self.skipped: dict[str, str] = {}
        self._sid = current_user_sid()
        api, pipe = _win_api(), _pipe_api()
        self._descriptor = ctypes.c_void_p()
        if not api.ConvertSd(pipe_descriptor_text(self._sid), 1, ctypes.byref(self._descriptor), None):
            raise _failed(addresses[0] if addresses else "the pipe", "building the pipe's descriptor",
                          ctypes.get_last_error())
        self._attributes = pipe.SecurityAttributes(ctypes.sizeof(pipe.SecurityAttributes), self._descriptor.value,
                                                   False)
        try:
            for address in addresses:
                try:
                    handle = self._create(address, first=True)
                except OSError as exc:
                    if address in optional:
                        self.skipped[address] = str(exc)
                        continue
                    raise
                self._names.append(address)
                self._pending[address] = [handle, None]
                prove_pipe_private(handle, address, self._sid)
            if not self._names:
                raise OSError(f"no pipe could be created at {', '.join(addresses)}")
        except BaseException:
            self.close()
            raise

    @property
    def addresses(self) -> list[str]:
        """The names listened on, in the order given."""
        return list(self._names)

    def _create(self, address: str, first: bool = False) -> int:
        import ctypes

        w = self._winapi
        flags = w.PIPE_ACCESS_DUPLEX | w.FILE_FLAG_OVERLAPPED | (w.FILE_FLAG_FIRST_PIPE_INSTANCE if first else 0)
        mode = w.PIPE_TYPE_MESSAGE | w.PIPE_READMODE_MESSAGE | w.PIPE_WAIT | _PIPE_REJECT_REMOTE_CLIENTS
        return w.CreateNamedPipe(address, flags, mode, w.PIPE_UNLIMITED_INSTANCES, _PIPE_BUFFER, _PIPE_BUFFER,
                                 w.NMPWAIT_WAIT_FOREVER, ctypes.addressof(self._attributes))

    def accept(self) -> Any:
        from multiprocessing.connection import PipeConnection

        w = self._winapi
        with self._guard:
            if self._closed:
                raise OSError("listener is closed")
            self._accepting = True
        try:
            events, order = [], []
            for address in self._names:
                slot = self._pending[address]
                if slot[0] is None:
                    slot[0] = self._create(address)
                if slot[1] is None:
                    try:
                        slot[1] = w.ConnectNamedPipe(slot[0], overlapped=True)
                    except OSError as exc:
                        if exc.winerror != w.ERROR_NO_DATA:
                            raise
                        # A client connected and left already: handed over, its challenge fails at once.
                        return PipeConnection(self._hand_over(address))
                events.append(slot[1].event)
                order.append(address)
            address = order[w.WaitForMultipleObjects(events, False, w.INFINITE)]
            _, error = self._pending[address][1].GetOverlappedResult(True)
            handle = self._hand_over(address)
            if error != 0:
                w.CloseHandle(handle)
                raise OSError(error, f"connecting a client to {address} failed")
            return PipeConnection(handle)
        finally:
            with self._guard:
                self._accepting = False
                release = self._closed
            if release:
                self._release()

    def _hand_over(self, address: str) -> int:
        """Take the connected instance of `address` out of the listener and put a new instance in its
        place first, as multiprocessing's PipeListener does, so the name never stops existing between
        two accepts. When the new instance cannot be made, the connected one is closed and OSError
        raised; the next accept tries again."""
        handle = self._pending[address][0]
        self._pending[address] = [None, None]
        try:
            self._pending[address][0] = self._create(address)
        except OSError:
            self._winapi.CloseHandle(handle)
            raise
        return handle

    def close(self) -> None:
        """Close every name, at once or, while an accept waits, when it returns. Idempotent."""
        with self._guard:
            if self._closed:
                return
            self._closed = True
            accepting = self._accepting
        if not accepting:
            self._release()

    def _release(self) -> None:
        with self._guard:
            if self._released:
                return
            self._released = True
        w = self._winapi
        for handle, overlapped in self._pending.values():
            if overlapped is not None:
                try:
                    overlapped.cancel()
                    overlapped.GetOverlappedResult(True)
                except OSError:
                    pass
            if handle is not None:
                try:
                    w.CloseHandle(handle)
                except OSError:
                    pass
        self._pending.clear()
        if self._descriptor.value:
            _local_free(_win_api(), self._descriptor, "the pipe's descriptor")
            self._descriptor = None


class _TimedChallenge:
    """A connection seen through a deadline, for the handshake only (vault review M1): every receive
    first waits for data until the deadline and raises AuthenticationError when none came. The pipe is
    in message mode, so a message that has arrived is read whole without waiting."""

    def __init__(self, connection: Any, deadline: float) -> None:
        self._connection = connection
        self._deadline = deadline

    def send_bytes(self, data: bytes) -> None:
        self._connection.send_bytes(data)

    def recv_bytes(self, maxlength: int | None = None) -> bytes:
        remaining = self._deadline - time.monotonic()
        if remaining <= 0 or not self._connection.poll(remaining):
            raise AuthenticationError("the client did not answer the challenge in time")
        return self._connection.recv_bytes(maxlength)
