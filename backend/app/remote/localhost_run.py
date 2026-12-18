"""An explicitly requested, anonymous localhost.run forward to one visitor gateway."""

import asyncio
from contextlib import ExitStack, contextmanager, suppress
import ctypes
import json
import os
from pathlib import Path
import re
import stat
import tempfile
from typing import BinaryIO

from . import cloudflared_windows as windows
from .cloudflared import TunnelError, _supported
from .tunnel import RESERVED_PORTS, _local_request

_START_SECONDS = 35
_POLL_SECONDS = 0.2
_MAX_LINE = 16384
_HOST_KEY = (
    b"localhost.run ssh-ed25519 "
    b"AAAAC3NzaC1lZDI1NTE5AAAAILVqOuSMnyeGDVO1lG6EaG5In/dXABCchhmHKkuRU2s9\n"
)
_OPTIONS = (
    "UserKnownHostsFile=known_hosts",
    "GlobalKnownHostsFile=none",
    "StrictHostKeyChecking=yes",
    "HostKeyAlgorithms=ssh-ed25519",
    "CheckHostIP=no",
    "VerifyHostKeyDNS=no",
    "UpdateHostKeys=no",
    "IdentityAgent=none",
    "IdentityFile=none",
    "IdentitiesOnly=yes",
    "PreferredAuthentications=none",
    "PasswordAuthentication=no",
    "KbdInteractiveAuthentication=no",
    "PubkeyAuthentication=no",
    "GSSAPIAuthentication=no",
    "HostbasedAuthentication=no",
    "ForwardAgent=no",
    "ForwardX11=no",
    "ClearAllForwardings=no",
    "ControlMaster=no",
    "PermitLocalCommand=no",
    "BatchMode=yes",
    "ExitOnForwardFailure=yes",
    "ServerAliveInterval=15",
    "ServerAliveCountMax=2",
    "ConnectTimeout=14",
)


def _arguments(port: int) -> list[str]:
    return [
        "-F",
        "none",
        "-T",
        *(arg for option in _OPTIONS for arg in ("-o", option)),
        "-p",
        "22",
        "-R",
        f"80:127.0.0.1:{port}",
        "nokey@localhost.run",
        "--",
        "--output",
        "json",
        "--inject-http-proxy-headers",
    ]


def valid_origin(url: str) -> bool:
    return isinstance(url, str) and bool(
        re.fullmatch(r"https://[a-f0-9]{10,40}\.app\.lhr\.life", url)
    )


def _unique_keys(pairs: list[tuple]) -> dict:
    obj = dict(pairs)
    if len(obj) != len(pairs):
        raise ValueError
    return obj


class _Registration:
    """Only the reader thread writes these fields. Revocation is terminal."""

    origin: str | None = None
    invalid = False

    def read(self, stdout: BinaryIO) -> None:
        try:
            while row := stdout.readline(_MAX_LINE + 1):
                self._accept(row)
                del row  # Do not keep the last event while waiting for the next one.
        except (ValueError, KeyError, TypeError, RecursionError):
            self.invalid = True
            self.origin = None

    def _accept(self, row: bytes) -> None:
        if len(row) > _MAX_LINE:
            raise ValueError
        if not row.lstrip().startswith(b"{"):
            return
        event = json.loads(row.decode("utf-8"), object_pairs_hook=_unique_keys)
        if event.get("type") != "run.localhost.tunnel.registered":
            return
        origin = "https://" + event["data"]["address"]
        if not valid_origin(origin) or self.origin not in (None, origin):
            raise ValueError
        self.origin = origin


def _plain(path: Path, *, file: bool = False) -> None:
    info = path.lstat()
    expected = stat.S_ISREG if file else stat.S_ISDIR
    if not expected(info.st_mode) or (
        getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT
    ):
        raise OSError


def _directory(path: Path) -> None:
    if not path.is_absolute() or path.drive.startswith("\\\\") or ".." in path.parts:
        raise OSError
    for parent in reversed(path.parents):
        _plain(parent)
    _plain(path)


def _system_directory() -> Path:
    import win32api

    return Path(win32api.GetSystemDirectory())


def _protected(program: Path) -> bool:
    """The inbox Windows client is an OS component, often catalog-signed only."""
    import win32api
    import win32security

    sfc = ctypes.WinDLL(str(program.parents[1] / "sfc.dll"))
    if not sfc.SfcIsFileProtected(None, str(program)):
        return False
    installer = win32security.ConvertStringSidToSid(
        "S-1-5-80-956008885-3418522649-1831038044-1853292631-2271478464"  # TrustedInstaller
    )
    security = win32security.GetFileSecurity(str(program), win32security.OWNER_SECURITY_INFORMATION)
    if security.GetSecurityDescriptorOwner() != installer:
        return False
    translations = win32api.GetFileVersionInfo(str(program), "\\VarFileInfo\\Translation")
    return any(
        win32api.GetFileVersionInfo(
            str(program), f"\\StringFileInfo\\{lang:04x}{page:04x}\\ProductName"
        )
        == "OpenSSH for Windows"
        for lang, page in translations
    )


@contextmanager
def _client():
    if not _supported():
        raise TunnelError("ssh_unsupported")
    with ExitStack() as stack:
        try:
            program = _system_directory() / "OpenSSH" / "ssh.exe"
            _directory(program.parent)
            _plain(program, file=True)
            stack.enter_context(windows.lock_program(program))
            if not _protected(program):
                raise OSError
        except FileNotFoundError:
            raise TunnelError("ssh_missing") from None
        except Exception:
            raise TunnelError("ssh_unverified") from None
        yield program


def _status() -> str:
    try:
        with _client():
            return "ready"
    except TunnelError as error:
        return error.code.removeprefix("ssh_")


async def openssh_status() -> str:
    return await asyncio.to_thread(_status)


@contextmanager
def _session(home: Path):
    _directory(home)
    folder = home
    for name in (".local", "desktop", "connectors"):
        folder /= name
        folder.mkdir(exist_ok=True)
        _plain(folder)
    folder = Path(tempfile.mkdtemp(prefix="ssh-", dir=folder))
    known = folder / "known_hosts"
    created = False
    try:
        _plain(folder)
        with known.open("xb") as output:
            created = True
            output.write(_HOST_KEY)
        with windows.lock_program(known):
            _plain(known, file=True)
            with known.open("rb") as source:
                if source.read(len(_HOST_KEY) + 1) != _HOST_KEY:
                    raise TunnelError("ssh_unverified")
            yield folder
    finally:
        if created:
            with suppress(OSError):
                known.unlink()
        with suppress(OSError):
            folder.rmdir()


class LocalhostRunTunnel:
    """Release the visitor port only after stop() or wait_closed() completes."""

    def __init__(self, home: Path):
        self._home = home
        self._task: asyncio.Task[str] | None = None
        self._stop = asyncio.Event()
        self._process: windows.Process | None = None
        self._registration = _Registration()

    @property
    def running(self) -> bool:
        return (
            self._registration.origin is not None
            and not self._registration.invalid
            and not self._stop.is_set()
            and self._process is not None
            and self._process.alive()
        )

    @property
    def url(self) -> str | None:
        return self._registration.origin if self.running else None

    async def start(self, port: int) -> str:
        if type(port) is not int or not 1024 <= port <= 65535 or port in RESERVED_PORTS:
            raise TunnelError("invalid_port")
        if self._task and not self._task.done():
            raise TunnelError("busy")
        self._stop = asyncio.Event()
        self._registration = _Registration()
        ready = asyncio.get_running_loop().create_future()
        task = self._task = asyncio.create_task(self._run(port, ready))
        try:
            await asyncio.wait({ready, task}, return_when=asyncio.FIRST_COMPLETED)
            url = self.url
            if task.done() or not url:
                raise TunnelError(await asyncio.shield(task))
            return url
        except asyncio.CancelledError:
            await self.stop()
            raise

    async def stop(self) -> None:
        self._stop.set()
        await self.wait_closed()

    async def wait_closed(self) -> None:
        if self._task:
            await asyncio.shield(self._task)

    async def _run(self, port: int, ready: asyncio.Future) -> str:
        with ExitStack() as stack:
            try:
                async with asyncio.timeout(_START_SECONDS) as deadline:
                    with _client() as program:
                        if await asyncio.to_thread(_local_request, os.getpid(), port) is None:
                            raise TunnelError("invalid_port")
                        if self._stop.is_set():
                            return "disconnected"
                        folder = stack.enter_context(_session(self._home))
                        self._process = windows.launch(
                            program, _arguments(port), folder, stdout=self._registration.read
                        )
                    while self._process.alive() and not self._stop.is_set():
                        if self._registration.invalid:
                            break
                        if not ready.done() and self._registration.origin:
                            deadline.reschedule(None)
                            ready.set_result(None)
                        with suppress(TimeoutError):
                            await asyncio.wait_for(self._stop.wait(), _POLL_SECONDS)
                    if self._stop.is_set() or ready.done():
                        return "disconnected"
                    return "ssh_address" if self._registration.invalid else "ssh_connect"
            except TunnelError as error:
                return error.code
            except TimeoutError:
                return "ssh_timeout"
            except OSError:
                return "storage"
            except Exception:
                return "launch"
            finally:
                process, self._process = self._process, None
                if process is not None:
                    await asyncio.to_thread(process.close)
