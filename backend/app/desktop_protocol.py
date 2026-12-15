"""Local app discovery and parent lifetime. No network shutdown endpoint."""

from contextlib import contextmanager
from hashlib import sha256
import hmac
import os
from pathlib import Path
import secrets
from threading import Thread

from fastapi import HTTPException, Query, Request
from fastapi.responses import PlainTextResponse
from typing import Annotated

ROOT = Path(__file__).resolve().parents[2]


@contextmanager
def publish_instance(home: Path, ui_port: int, api_port: int):
    """Called only after both listeners are reserved. Never put this file in dist."""
    directory = home / ".local" / "desktop"
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"instance-{ui_port}-{api_port}.key"
    key = secrets.token_bytes(32)
    temp = path.with_suffix(f".{secrets.token_hex(6)}.tmp")
    try:
        temp.write_bytes(key)
        temp.replace(path)
        yield key
    finally:
        temp.unlink(missing_ok=True)
        try:
            if path.read_bytes() == key:
                path.unlink()
        except OSError:
            # A stale key cannot identify any new server. Replaced on next start.
            pass


async def identity(request: Request, challenge: Annotated[str, Query(pattern="^[0-9a-f]{64}$")]):
    key = getattr(request.app.state, "desktop_key", None)
    if key is None:
        raise HTTPException(404)
    # Sign the socket's port, never a Host header or a proxy's forwarded port.
    port = request.scope["server"][1]
    message = f"AgentDemo/1/{port}/{challenge}".encode("ascii")
    return PlainTextResponse(hmac.digest(key, message, sha256).hex())


def watch_parent(server, pipe: int = 0) -> Thread:
    """The desktop host owns the write end. Exit on close, including parent failure."""

    def read():
        try:
            while True:
                data = os.read(pipe, 64)
                if not data or b"\n" in data:
                    break
        except OSError:
            pass
        server.should_exit = True

    thread = Thread(target=read, name="desktop-parent", daemon=True)
    thread.start()
    return thread
