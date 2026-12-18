"""One explicitly enabled Quick Tunnel to the current process's visitor gateway."""

import asyncio
from contextlib import suppress
import http.client
import json
import os
from pathlib import Path
import re
import socket
import tempfile
from typing import Literal

from . import cloudflared_windows as windows
from .cloudflared import (
    CONNECTOR_ASSET_URL,
    CONNECTOR_SHA256,
    CONNECTOR_URL,
    CONNECTOR_VERSION,
    TunnelError,
    connector_status,
    install_connector,
    program_path,
    verify,
)

__all__ = [
    "CONNECTOR_ASSET_URL",
    "CONNECTOR_SHA256",
    "CONNECTOR_URL",
    "CONNECTOR_VERSION",
    "RESERVED_PORTS",
    "QuickTransport",
    "QuickTunnel",
    "TunnelError",
    "connector_status",
    "install_connector",
]

QuickTransport = Literal["auto", "http2"]

_LOCAL = "127.0.0.1"
RESERVED_PORTS = frozenset({5173, 5432, 8000})
_START_SECONDS = 35
_POLL_SECONDS = 1.0
_ADDRESS = re.compile(r"(?:https://)?([a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.trycloudflare\.com)")


def _metrics_port(gateway: int) -> int:
    try:
        with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
            sock.bind((_LOCAL, 0))
            port = sock.getsockname()[1]
    except OSError:
        raise TunnelError("launch") from None
    if port == gateway or port in RESERVED_PORTS:
        raise TunnelError("launch")
    return port


def _local_request(pid: int, port: int, endpoint: str | None = None) -> bytes | None:
    """Check the actual connected peer before sending even a local HTTP request."""
    connection = http.client.HTTPConnection(_LOCAL, port, timeout=1)
    connection.set_debuglevel(0)
    try:
        connection.connect()
        peer = connection.sock.getsockname()[1]
        if not windows.owns_connection(port, peer, pid):
            raise TunnelError("disconnected" if endpoint else "invalid_port")
        if not endpoint:
            return b""  # Gateway ownership probe. Do not submit an HTTP request.
        connection.request("GET", endpoint)
        with connection.getresponse() as response:
            return response.read(1024) if response.status == 200 else None
    except (OSError, http.client.HTTPException):
        return None
    finally:
        connection.close()


def _probe(pid: int, port: int, current: str | None) -> str | None:
    # Pinned cloudflared metrics/metrics.go and metrics/readiness.go. Never parse logs.
    if _local_request(pid, port, "/ready") is None:
        return None
    if current:
        return current
    data = _local_request(pid, port, "/quicktunnel")
    try:
        host = json.loads(data or b"")["hostname"]
        match = _ADDRESS.fullmatch(host)
    except (KeyError, ValueError, TypeError):
        match = None
    if not match:
        raise TunnelError("disconnected")
    return f"https://{match[1]}"


def _arguments(port: int, metrics: int, transport: QuickTransport) -> list[str]:
    return [
        "tunnel",
        "--no-autoupdate",
        "--loglevel",
        "error",
        *(["--protocol", "http2"] if transport == "http2" else []),
        "--metrics",
        f"{_LOCAL}:{metrics}",
        "--url",
        f"http://{_LOCAL}:{port}",
    ]


class QuickTunnel:
    """A single owned process. Keep the gateway bound until wait_closed/stop returns."""

    def __init__(self, home: Path):
        self._home = home
        self._url: str | None = None
        self._task: asyncio.Task[str] | None = None
        self._stop = asyncio.Event()

    @property
    def url(self) -> str | None:
        return self._url

    @property
    def running(self) -> bool:
        return self._url is not None

    async def start(self, port: int, *, transport: QuickTransport = "auto") -> str:
        if type(port) is not int or not 1024 <= port <= 65535 or port in RESERVED_PORTS:
            raise TunnelError("invalid_port")
        if type(transport) is not str or transport not in ("auto", "http2"):
            raise TunnelError("invalid_transport")
        if self._task and not self._task.done():
            raise TunnelError("busy")
        self._stop = asyncio.Event()
        ready = asyncio.get_running_loop().create_future()
        task = self._task = asyncio.create_task(self._run(port, ready, transport))
        try:
            await asyncio.wait({ready, task}, return_when=asyncio.FIRST_COMPLETED)
        except asyncio.CancelledError:
            await self.stop()
            raise
        if task.done() or self._stop.is_set() or not self._url:
            raise TunnelError(await asyncio.shield(task))
        return self._url

    async def stop(self) -> None:
        self._stop.set()
        await self.wait_closed()

    async def wait_closed(self) -> None:
        if self._task:
            await asyncio.shield(self._task)

    async def _run(self, port: int, ready: asyncio.Future, transport: QuickTransport) -> str:
        process = folder = None
        try:
            async with asyncio.timeout(_START_SECONDS) as deadline:
                program = program_path(self._home)
                with windows.lock_program(program):
                    await asyncio.to_thread(verify, program)
                    if await asyncio.to_thread(_local_request, os.getpid(), port) is None:
                        raise TunnelError("invalid_port")
                    if self._stop.is_set():
                        return "disconnected"
                    folder = Path(tempfile.mkdtemp(prefix="session-", dir=program.parent))
                    metrics = _metrics_port(port)
                    process = windows.launch(program, _arguments(port, metrics, transport), folder)

                while process.alive() and not self._stop.is_set():
                    address = await asyncio.to_thread(_probe, process.pid, metrics, self._url)
                    if self._stop.is_set() or not process.alive():
                        break
                    if not self._url and address:
                        self._url = address
                        deadline.reschedule(None)
                        ready.set_result(None)
                    elif self._url and not address:
                        break
                    with suppress(TimeoutError):
                        await asyncio.wait_for(
                            self._stop.wait(), _POLL_SECONDS if self._url else 0.2
                        )
                if not self._stop.is_set() and not self._url and not process.alive():
                    # Diagnostics are only for an exited child. Neither access nor the
                    # public address can ever be established by process output.
                    reason = await asyncio.to_thread(process.startup_error)
                    if reason in {"quick_rate_limit", "quick_rejected", "quick_unavailable"}:
                        return reason
                    return "quick_setup"
                return "disconnected"
        except TunnelError as error:
            return error.code
        except TimeoutError:
            return "timeout"
        except OSError:
            return "storage"
        except Exception:
            return "launch"
        finally:
            self._url = None
            if process is not None:
                await asyncio.to_thread(process.close)
            if folder is not None:
                with suppress(OSError):
                    folder.rmdir()
