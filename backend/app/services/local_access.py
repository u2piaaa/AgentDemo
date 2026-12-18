"""Personal workspace identity. Only the Windows launcher supplies an identity store."""

import asyncio
from collections import OrderedDict
from collections.abc import Callable
from hashlib import sha256
import secrets
from typing import Literal, Protocol
from uuid import UUID, uuid4

from fastapi import HTTPException, Request
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.core.security import hash_password, hash_session_token, password_work, secrets_equal
from app.models.user import User


class AccountStore(Protocol):
    def owns_connection(self, client: int, server: int) -> bool: ...
    def read(self) -> bytes | None: ...
    def write(self, payload: bytes) -> None: ...


class Binding(BaseModel):
    user: UUID
    credential: str = Field(pattern=r"^[0-9a-f]{64}$", repr=False)

    @classmethod
    def from_account(cls, user: User):
        return cls(user=user.id, credential=sha256(user.password_hash.encode()).hexdigest())


class PersonalProfile(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    version: Literal[1] = 1
    personal: UUID
    linked: Binding | None = None
    lock_hash: str | None = Field(default=None, min_length=32, max_length=512, repr=False)

    @property
    def personal_name(self) -> str:
        # This namespace is outside the registration and password login grammar.
        return "@local-" + self.personal.hex


def local_origin(request: Request, port: int) -> bool:
    server = request.scope.get("server")
    return bool(
        request.client and request.client.host == "127.0.0.1"
        and server and tuple(server) == ("127.0.0.1", port)
        and request.headers.get("host") in {f"127.0.0.1:{port}", f"localhost:{port}"}
        and not any(name in request.headers for name in (
            "forwarded", "x-forwarded-for", "x-forwarded-host", "x-forwarded-proto", "x-real-ip",
        ))
    )


class LocalAccess:
    def __init__(self, store: AccountStore, port: int, *, on_lock: Callable | None = None):
        self.on_lock = on_lock
        self.store = store
        self.port = port
        self.mutex = asyncio.Lock()
        self._sessions: OrderedDict[str, UUID] = OrderedDict()
        self._loaded = False

    def check_origin(self, request: Request) -> None:
        if not local_origin(request, self.port):
            raise HTTPException(403, "本机工作区仅接受客户端的本机地址。")
        host = request.headers["host"]
        if (request.headers.getlist("origin") != [f"http://{host}"]
                or request.headers.get("sec-fetch-site") != "same-origin"
                or request.headers.get("x-agentdemo-local") != "1"
                or request.headers.get("content-type", "").split(";")[0] != "application/json"):
            raise HTTPException(403, "请通过本机工作区页面操作。")
        if not self.store.owns_connection(request.client.port, self.port):
            raise HTTPException(403, "请使用启动工作区的 Windows 用户打开客户端或网页版。")

    def remember(self, token: str, owner: UUID) -> None:
        if len(self._sessions) >= 100:  # same upper bound as auth_max_sessions
            self._sessions.popitem(last=False)
        self._sessions[hash_session_token(token)] = owner

    def accepts(self, token: str) -> bool:
        return hash_session_token(token) in self._sessions

    def forget(self, token: str) -> None:
        # Each browser tab releases only its own credential on pagehide.
        self._sessions.pop(hash_session_token(token), None)

    def forget_user(self, owner: UUID) -> None:
        for key, user in tuple(self._sessions.items()):
            if user == owner:
                del self._sessions[key]

    def invalidate(self) -> tuple[str, ...]:
        if self.on_lock:
            self.on_lock()
        previous = tuple(self._sessions)
        self._sessions.clear()
        return previous

    def save(self, profile: PersonalProfile) -> None:
        try:
            self.store.write(profile.model_dump_json().encode())
        except Exception as exc:
            raise HTTPException(503, "未能保存本机设置。请检查资料目录的写入权限。") from exc
        self._loaded = True

    async def load(self, session: AsyncSession) -> PersonalProfile:
        try:
            raw = self.store.read()
            if raw is not None:
                profile = PersonalProfile.model_validate_json(raw)
                self._loaded = True
                return profile
        except Exception as exc:
            raise HTTPException(503, "无法读取本机身份。请使用原 Windows 用户或恢复备份。") from exc
        if self._loaded:
            raise HTTPException(503, "本机身份文件已丢失，请恢复备份。")
        # The single host and mutex serialize simultaneous first launches. No existing
        # account is eligible for automatic selection, even in a single-user database.
        profile = PersonalProfile(personal=uuid4())
        session.add(User(
            id=profile.personal, username=profile.personal_name,
            username_normalized=profile.personal_name,
            password_hash=await password_work(hash_password, secrets.token_urlsafe(48)),
        ))
        await session.commit()
        self.save(profile)
        return profile

    async def resolve(self, session: AsyncSession, profile: PersonalProfile) -> User | None:
        user = await session.get(User, profile.personal)
        if user is None or user.username_normalized != profile.personal_name:
            raise HTTPException(503, "本机身份与资料库不匹配。请检查所用的工作区与备份。")
        if profile.linked is None:
            return user
        account = await session.get(User, profile.linked.user)
        if account and secrets_equal(Binding.from_account(account).credential, profile.linked.credential):
            return account
        # A removed account or changed credential requires fresh verification.
        return None
