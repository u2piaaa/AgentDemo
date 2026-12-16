"""Windows-only support for the desktop host. Never imported by the public API."""

import ctypes
from hashlib import sha256
import os
from pathlib import Path
import secrets
import socket
import struct

import pywintypes
import win32api
import win32crypt
import win32security
import win32ts


def _identity(pid: int) -> tuple[int, str]:
    handle = win32api.OpenProcess(0x1000, False, pid)  # PROCESS_QUERY_LIMITED_INFORMATION
    try:
        token = win32security.OpenProcessToken(handle, 8)  # TOKEN_QUERY
        try:
            sid = win32security.GetTokenInformation(token, win32security.TokenUser)[0]
            return win32ts.ProcessIdToSessionId(pid), win32security.ConvertSidToStringSid(sid)
        finally:
            token.Close()
    finally:
        handle.Close()


def _client_pid(client: int, server: int) -> int | None:
    """Find only the client half of the established IPv4 loopback connection."""
    get_table = ctypes.WinDLL("iphlpapi").GetExtendedTcpTable
    get_table.restype = ctypes.c_uint32
    size = ctypes.c_uint32()
    table = None
    for _ in range(4):
        # TCP_TABLE_OWNER_PID_CONNECTIONS returns MIB_TCPROW_OWNER_PID rows.
        result = get_table(table, ctypes.byref(size), 0, socket.AF_INET, 4, 0)
        if result == 122 and 4 <= size.value <= 32 * 1024 * 1024:  # ERROR_INSUFFICIENT_BUFFER
            table = ctypes.create_string_buffer(size.value)
            continue
        if result != 0 or table is None:
            return None
        count, = struct.unpack_from("<I", table)
        loopback = socket.inet_aton("127.0.0.1")
        for i in range(count):
            state, src, first, dst, second, pid = struct.unpack_from("<I4sI4sII", table, 4 + i * 24)
            if (state == 5 and src == dst == loopback
                    and socket.ntohs(first & 65535) == client and socket.ntohs(second & 65535) == server):
                return pid
        return None
    return None


class WindowsAccount:
    """Persist the binding for this Windows user. Always fail closed on an unreadable file."""

    def __init__(self, folder: Path):
        self.owner = _identity(os.getpid())
        label = sha256(self.owner[1].encode("ascii")).hexdigest()[:24]
        self.path = folder / f"account-{label}.dat"

    def owns_connection(self, client: int, server: int) -> bool:
        try:
            pid = _client_pid(client, server)
            return bool(pid and _identity(pid) == self.owner and _client_pid(client, server) == pid)
        except (OSError, pywintypes.error, struct.error):
            return False

    def read(self) -> bytes | None:
        try:
            with self.path.open("rb") as f:
                encrypted = f.read(16385)
        except FileNotFoundError:
            return None
        if not encrypted or len(encrypted) > 16384:
            raise ValueError("Invalid local account file")
        # CRYPTPROTECT_UI_FORBIDDEN. The scope is the current Windows user.
        return win32crypt.CryptUnprotectData(encrypted, None, None, None, 1)[1]

    def write(self, payload: bytes) -> None:
        encrypted = win32crypt.CryptProtectData(payload, "AgentDemo Local", None, None, None, 1)
        temp = self.path.with_suffix(f".{secrets.token_hex(8)}.tmp")
        try:
            with temp.open("xb") as f:
                f.write(encrypted)
                f.flush()
                os.fsync(f.fileno())
            temp.replace(self.path)
        finally:
            temp.unlink(missing_ok=True)
