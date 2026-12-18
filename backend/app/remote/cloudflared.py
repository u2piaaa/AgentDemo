"""Opt-in acquisition of one pinned Windows connector. No discovery on PATH."""

import asyncio
from collections.abc import Callable
from contextlib import contextmanager
import hashlib
import http.client
import os
from pathlib import Path
import ssl
import stat
import sys
import sysconfig
import tempfile
import threading
from typing import BinaryIO
from urllib.parse import urlsplit


# GitHub release, Windows amd64 EXE. Pin version, digest, asset ID and length together.
CONNECTOR_VERSION = "2026.12.2"
CONNECTOR_SHA256 = "6957105acaf646bd45a85f651057bde93738a7124dc41d6324f8abfe530a7264"
CONNECTOR_URL = (
    "https://github.com/cloudflare/cloudflared/releases/download/"
    f"{CONNECTOR_VERSION}/cloudflared-windows-amd64.exe"
)
CONNECTOR_ASSET_URL = (
    "https://api.github.com/repos/cloudflare/cloudflared/releases/assets/896961150"
)
_MAX_BYTES = 56_006_800
_DOWNLOAD_SECONDS = 600
_CHUNK = 256 * 1024


class TunnelError(RuntimeError):
    """Only these fixed codes cross the local API boundary."""

    def __init__(self, code: str):
        super().__init__(code)
        self.code = code


def _supported() -> bool:
    return (
        sys.platform == "win32" and sys.maxsize > 2**32 and sysconfig.get_platform() == "win-amd64"
    )


def _check(path: Path, *, directory: bool) -> None:
    info = path.lstat()
    if getattr(info, "st_file_attributes", 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT:
        raise TunnelError("unverified")
    if directory:
        if not stat.S_ISDIR(info.st_mode):
            raise TunnelError("unverified")
    elif not stat.S_ISREG(info.st_mode) or info.st_size != _MAX_BYTES:
        raise TunnelError("unverified")


def program_path(home: Path, *, install: bool = False) -> Path:
    if not _supported():
        raise TunnelError("unsupported")
    if not home.is_absolute() or home.drive.startswith("\\\\") or ".." in home.parts:
        raise TunnelError("storage")
    try:
        folder = home
        _check(folder, directory=True)
        for name in (".local", "desktop", "connectors"):
            folder = folder / name
            if install:
                try:
                    folder.mkdir()
                except FileExistsError:
                    pass
            _check(folder, directory=True)
        path = folder / "cloudflared.exe"
        if not install:
            _check(path, directory=False)
        return path
    except FileNotFoundError:
        raise TunnelError("storage" if install else "missing") from None
    except OSError:
        raise TunnelError("storage") from None


def verify(path: Path) -> None:
    try:
        _check(path, directory=False)
        with path.open("rb") as source:
            digest = hashlib.file_digest(source, "sha256")
    except FileNotFoundError:
        raise TunnelError("missing") from None
    except OSError:
        raise TunnelError("storage") from None
    if digest.hexdigest() != CONNECTOR_SHA256:
        raise TunnelError("unverified")


def _status(home: Path) -> str:
    try:
        verify(program_path(home))
        return "ready"
    except TunnelError as error:
        return error.code


async def connector_status(home: Path) -> str:
    return await asyncio.to_thread(_status, home)


class _Transfer:
    """Gate worker writes and publication against cancellation on the API event loop."""

    def __init__(self, progress: Callable[[int, int], None] | None):
        self.loop = asyncio.get_running_loop()
        self.progress = progress
        self.lock = threading.Lock()
        self.stopped = False

    def check_active(self):
        if self.stopped:
            raise TunnelError("network")

    @contextmanager
    def writing(self):
        with self.lock:
            self.check_active()
            yield

    def report(self, total: int):
        if not self.stopped and self.progress:
            self.progress(total, _MAX_BYTES)

    def stop(self):
        with self.lock:
            self.stopped = True


def _receive(
    response: http.client.HTTPResponse, output: BinaryIO, transfer: _Transfer, offset: int
):
    if offset:
        expected = f"bytes {offset}-{_MAX_BYTES - 1}/{_MAX_BYTES}"
        if response.status != 206 or response.getheader("Content-Range") != expected:
            raise TunnelError("release")
    elif response.status != 200:
        raise TunnelError("release")
    length = response.getheader("Content-Length")
    if length not in (None, str(_MAX_BYTES - offset)):
        raise TunnelError("release")
    if response.getheader("Content-Encoding") not in (None, "identity"):
        raise TunnelError("release")
    total = last_report = offset
    while True:
        transfer.check_active()
        chunk = response.read1(_CHUNK)
        if not chunk:
            break
        total += len(chunk)
        if total > _MAX_BYTES:
            raise TunnelError("release")
        try:
            with transfer.writing():
                if output.write(chunk) != len(chunk):
                    raise TunnelError("storage")
                if transfer.progress and (
                    not last_report or total == _MAX_BYTES or total - last_report >= _CHUNK
                ):
                    transfer.loop.call_soon_threadsafe(transfer.report, total)
                    last_report = total
        except OSError:
            raise TunnelError("storage") from None
    if length and total < _MAX_BYTES:
        raise ConnectionError("truncated")
    if total != _MAX_BYTES:
        raise TunnelError("checksum")


def _download(output: BinaryIO, transfer: _Transfer):
    # Direct TLS only. No environment proxy, cookies, credentials, key log or signed URL logging.
    context = ssl.SSLContext(ssl.PROTOCOL_TLS_CLIENT)
    context.load_default_certs()
    for attempt in range(3):
        try:
            return _request(context, output, transfer)
        except (TimeoutError, ConnectionError, http.client.IncompleteRead, ssl.SSLEOFError):
            # Resume only within this approved download. Neither partial data nor signed
            # release URLs are reused in another installation.
            if attempt == 2 or not 0 < output.tell() < _MAX_BYTES:
                raise


def _request(context: ssl.SSLContext, output: BinaryIO, transfer: _Transfer):
    url = urlsplit(CONNECTOR_ASSET_URL)
    offset = output.tell()
    headers = {"User-Agent": "AgentDemo-connector", "Accept": "application/octet-stream"}
    if offset:
        headers["Range"] = f"bytes={offset}-"
    for hop in range(2):
        transfer.check_active()
        target = url.path + ("?" + url.query if url.query else "")
        connection = http.client.HTTPSConnection(url.netloc, timeout=20, context=context)
        connection.set_debuglevel(0)  # The Location header contains a short-lived signed URL.
        try:
            connection.request("GET", target, headers=headers)
            with connection.getresponse() as response:
                if response.status in (200, 206):
                    return _receive(response, output, transfer, offset)
                if response.status in (403, 429):
                    raise TunnelError("rate_limit")
                if response.status >= 500 or response.status == 408:
                    raise TunnelError("network")
                if hop or response.status not in (301, 302, 303, 307, 308):
                    raise TunnelError("release")
                url = urlsplit(response.getheader("Location", ""))
                if (
                    url.scheme != "https"
                    or url.fragment
                    or not url.path.startswith("/")
                    or url.netloc
                    not in {"release-assets.githubusercontent.com", "objects.githubusercontent.com"}
                ):
                    raise TunnelError("release")
        finally:
            connection.close()


def _install(home: Path, transfer: _Transfer) -> None:
    path = program_path(home, install=True)
    try:
        verify(path)
        return
    except TunnelError as error:
        if error.code != "missing":
            raise

    transfer.check_active()
    output = tempfile.NamedTemporaryFile(dir=path.parent, suffix=".part", delete=False)
    pending = Path(output.name)
    try:
        with output:
            try:
                _download(output, transfer)
            except ssl.SSLError:
                raise TunnelError("network") from None
            except (ValueError, http.client.InvalidURL):
                raise TunnelError("release") from None
            except (OSError, http.client.HTTPException):
                raise TunnelError("network") from None
            with transfer.writing():
                output.flush()
            os.fsync(output.fileno())
            output.seek(0)
            if hashlib.file_digest(output, "sha256").hexdigest() != CONNECTOR_SHA256:
                raise TunnelError("checksum")
        try:
            # Both operations atomically refuse to replace an existing destination.
            with transfer.writing():
                if os.name == "nt":
                    pending.rename(path)
                else:
                    os.link(pending, path)
        except FileExistsError:
            verify(path)
    finally:
        pending.unlink(missing_ok=True)


async def install_connector(
    home: Path,
    *,
    progress: Callable[[int, int], None] | None = None,
) -> None:
    """Called exclusively after local approval of this specific release."""
    transfer = _Transfer(progress)
    try:
        async with asyncio.timeout(_DOWNLOAD_SECONDS):
            await asyncio.to_thread(_install, home, transfer)
    except TimeoutError:
        raise TunnelError("network") from None
    except OSError:
        raise TunnelError("storage") from None
    finally:
        transfer.stop()
