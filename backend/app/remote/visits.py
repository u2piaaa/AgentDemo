"""Short-lived grants. State belongs to one listener, not to an AgentDemo user."""

import asyncio
import base64
from collections import deque
from dataclasses import dataclass, field
from datetime import UTC, datetime
from hashlib import sha256
import hmac
import re
import secrets
import time
from typing import TYPE_CHECKING
from urllib.parse import urlsplit

from fastapi import HTTPException

from app.core.loopback import BROWSER_BLOCKED_PORTS

if TYPE_CHECKING:
    from app.services.workspace_turn import ModelTarget

MAX_VISITORS = 5
CODE_TTL = 600
IDLE_TTL = 1800
MAX_TURNS = 12
LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


def public_origin(value: str) -> str:
    """Accept a dedicated HTTPS origin. No IP literals, URL credentials or routing paths."""
    error = ValueError("请填写独立的 HTTPS 域名，不含路径、账号、查询参数或片段。")
    if (
        not value
        or len(value) > 270
        or not value.isascii()
        or not re.fullmatch(r"https://[a-zA-Z0-9.-]+(?::[1-9][0-9]{0,4})?/?", value)
    ):
        raise error
    parsed = urlsplit(value)
    try:
        port = parsed.port
    except ValueError:
        raise error from None
    if port in BROWSER_BLOCKED_PORTS:
        raise ValueError("浏览器禁止访问此公开端口，请改用标准 HTTPS 地址或其他允许的端口。")
    host = parsed.hostname or ""
    labels = host.split(".")
    if (
        len(labels) < 2
        or len(host) > 253
        or not all(LABEL.fullmatch(label) for label in labels)
        or not re.fullmatch(r"[a-z]{2,63}|xn--[a-z0-9-]+", labels[-1])
        or labels[-1] in {"localhost", "local", "internal", "onion"}
    ):
        raise error
    return "https://" + host + (f":{port}" if port not in (443, None) else "")


def stamp(seconds: float | None) -> str | None:
    return (
        datetime.fromtimestamp(seconds, UTC).isoformat(timespec="microseconds") if seconds else None
    )


def digest(value: str) -> bytes:
    return sha256(value.encode()).digest()


def admitted(hits: deque, limit: int, seconds: int = 60) -> bool:
    now = time.monotonic()
    while hits and hits[0] <= now - seconds:
        hits.popleft()
    if len(hits) >= limit:
        return False
    hits.append(now)
    return True


@dataclass(repr=False)
class Visitor:
    viewer: str = field(default_factory=lambda: secrets.token_hex(16))
    last_use: float = field(default_factory=time.time)
    text: str = ""
    history: list[dict] = field(default_factory=list)
    generating: asyncio.Task | None = None
    requests: deque = field(default_factory=deque)
    turns: deque = field(default_factory=deque)
    revision: int = 0
    text_revision: int = 0

    def set_text(self, text: str) -> None:
        self.text = text
        self.revision += 1
        self.text_revision = self.revision

    def cancel(self) -> None:
        if self.generating:
            self.generating.cancel()
            self.generating = None
        if self.history and self.history[-1]["state"] == "working":
            self.history[-1]["state"] = "stopped"
            self.revision += 1

    def clear(self) -> None:
        self.cancel()
        self.history.clear()
        self.set_text("")


class Visit:
    """Single-loop changes have no await between checking a code and consuming it."""

    def __init__(self, mode: str, minutes: int, model: "ModelTarget", *, transport: str = "auto"):
        self.mode = mode
        self.transport = transport if mode == "quick" else None
        self.share_id = secrets.token_hex(16)
        self.origin: str | None = None
        self.port: int | None = None
        self.model = model
        self.expires = time.time() + minutes * 60
        self.deadline = time.monotonic() + minutes * 60
        self.closed = False
        self.visitors: dict[bytes, Visitor] = {}
        self.invite_until: float | None = None
        self._invite: bytes | None = None
        self.invite_id: str | None = None
        self._attempts: deque = deque()
        self.turns: deque = deque()

    @property
    def active(self) -> bool:
        return not self.closed and time.time() < self.expires and time.monotonic() < self.deadline

    def prune(self):
        if not self.active:
            self.close()
            return
        now = time.time()
        if self.invite_until is not None and now >= self.invite_until:
            self.invite_until = self._invite = self.invite_id = None
        for token, guest in list(self.visitors.items()):
            if now - guest.last_use >= IDLE_TTL:
                guest.clear()
                del self.visitors[token]

    def invite(self) -> str:
        self.prune()
        if self.closed:
            raise HTTPException(409, "本次访问已结束。")
        if len(self.visitors) >= MAX_VISITORS:
            raise HTTPException(409, "目前已有 5 位访客，请等有人退出后再邀请。")
        # 120 random bits. Only show the plaintext to the local issuer once.
        code = base64.b32encode(secrets.token_bytes(15)).decode("ascii")
        self.invite_id = secrets.token_hex(12)
        self._invite = digest(code)
        self.invite_until = min(self.expires, time.time() + CODE_TTL)
        self._attempts.clear()
        return "-".join(code[i : i + 4] for i in range(0, len(code), 4))

    def join(self, value: str) -> str:
        self.prune()
        if not admitted(self._attempts, 12):
            raise HTTPException(429, "尝试次数过多，请稍后再试或联系邀请人。")
        normalized = re.sub(r"[- ]", "", value.strip()).upper() if value.isascii() else ""
        matches = hmac.compare_digest(digest(normalized), self._invite or bytes(32))
        if (
            not matches
            or self._invite is None
            or len(self.visitors) >= MAX_VISITORS
            or self.closed
            or not self.origin
        ):
            raise HTTPException(401, "安全码无效、已使用或已过期，请向邀请人索取新码。")
        self._invite = self.invite_until = self.invite_id = None
        token = secrets.token_urlsafe(32)
        self.visitors[digest(token)] = Visitor()
        return token

    def forget(self, token: str):
        guest = self.visitors.pop(digest(token), None)
        if guest:
            guest.clear()

    def close(self):
        self.closed = True
        self._invite = self.invite_until = self.invite_id = None
        for guest in self.visitors.values():
            guest.clear()
        self.visitors.clear()
