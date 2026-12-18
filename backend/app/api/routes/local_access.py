"""Browser entry for the verified Windows desktop instance only."""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, Field
from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routes.auth import (
    CurrentUser, authenticate_credentials, create_user_session, require_session_token,
)
from app.core.security import hash_password, password_work, verify_password
from app.db.database import get_session
from app.models.user import User, UserSession
from app.schemas import AuthCredentials, AuthResponse, UserRead
from app.services.auth_limits import admit_auth_request
from app.services.local_access import Binding, LocalAccess, PersonalProfile, local_origin

router = APIRouter(prefix="/auth/local")


def require_desktop(request: Request) -> LocalAccess:
    device = getattr(request.app.state, "local_access", None)
    if device is None:
        raise HTTPException(404, "本机快速进入未启用。")
    device.check_origin(request)
    return device


Desktop = Annotated[LocalAccess, Depends(require_desktop)]
Database = Annotated[AsyncSession, Depends(get_session)]


class OpenRequest(BaseModel):
    password: str | None = Field(default=None, max_length=128, repr=False)


class ChangePassword(BaseModel):
    current_password: str | None = Field(default=None, max_length=128, repr=False)
    new_password: str | None = Field(..., min_length=8, max_length=128, repr=False)


class Locked(BaseModel):
    locked: Literal[True] = True


class Ready(AuthResponse):
    locked: Literal[False] = False
    protected: bool
    linked: bool
    lost_link: bool = False


async def check_password(
    profile: PersonalProfile, password: str | None, session: AsyncSession, request: Request,
):
    if profile.lock_hash is not None:
        await admit_auth_request(session, request, "@local-unlock")
        if not password or not await password_work(verify_password, password, profile.lock_hash):
            raise HTTPException(403, "启动密码不正确，请重新输入。")


async def revoke_local(session: AsyncSession, device: LocalAccess):
    hashes = device.invalidate()
    if hashes:
        await session.execute(update(UserSession).where(
            UserSession.token_hash.in_(hashes), UserSession.revoked_at.is_(None),
        ).values(revoked_at=datetime.now(UTC)))


async def enter(
    session: AsyncSession, device: LocalAccess, profile: PersonalProfile, user: User,
    *, changed=False, lost_link=False,
) -> Ready:
    if changed:
        await revoke_local(session, device)
    token, expires = await create_user_session(session, user, local=True)
    await session.commit()
    if changed:
        device.save(profile)
    device.remember(token, user.id)
    return Ready(
        user=UserRead.model_validate(user), token=token, expires_at=expires,
        protected=bool(profile.lock_hash), linked=bool(profile.linked), lost_link=lost_link,
    )


@router.get("/current", status_code=204)
async def current(request: Request, token: Annotated[str, Depends(require_session_token)]) -> Response:
    # Observe lock/switch events even when the data refresh loop is paused by an edit.
    # No account data, disk/SQL work or extension of idle time.
    device = getattr(request.app.state, "local_access", None)
    if not device or not local_origin(request, device.port):
        raise HTTPException(404)
    if not device.accepts(token):
        raise HTTPException(401, "Authentication required", headers={"X-AgentDemo-Reopen": "1"})
    remote = getattr(request.app.state, "remote", None)
    sharing = "off"
    if remote and remote.visit and remote.visit.active and remote.state in {"starting", "active"}:
        sharing = remote.state
    return Response(status_code=204, headers={"X-AgentDemo-Remote": sharing})


@router.post("/open")
async def open_local(
    payload: OpenRequest, request: Request, device: Desktop, session: Database,
) -> Locked | Ready:
    async with device.mutex:
        profile = await device.load(session)
        if profile.lock_hash and payload.password is None:
            return Locked()
        await check_password(profile, payload.password, session, request)
        user = await device.resolve(session, profile)
        if user is None:
            # Never point a saved binding at a replacement account with the same username.
            profile = profile.model_copy(update={"linked": None})
            user = await device.resolve(session, profile)
            return await enter(session, device, profile, user, changed=True, lost_link=True)
        return await enter(session, device, profile, user)


@dataclass
class LocalContext:
    session: AsyncSession
    device: LocalAccess
    profile: PersonalProfile
    user: User


async def changing(
    device: Desktop, user: CurrentUser, session: Database,
    token: Annotated[str, Depends(require_session_token)],
):
    async with device.mutex:
        # A regular password session cannot change a device binding. Recheck after
        # waiting for another tab that may have locked or switched the account.
        if not device.accepts(token):
            raise HTTPException(403, "请在本机工作区中操作。")
        profile = await device.load(session)
        expected = profile.linked.user if profile.linked else profile.personal
        if user.id != expected:
            raise HTTPException(409, "工作区已切换，请重新打开。")
        yield LocalContext(session, device, profile, user)


Changing = Annotated[LocalContext, Depends(changing)]


@router.post("/model-settings", status_code=204)
async def open_model_settings(request: Request, access: Changing) -> Response:
    """The verified local owner may ask Windows to show the dialog. Never transport model data."""
    show = getattr(request.app.state, "show_model_settings", None)
    if show is None:
        raise HTTPException(404, "请在客户端打开模型设置。")
    if request.query_params or (await request.body()).strip() != b"{}":
        raise HTTPException(400, "此操作仅打开客户端窗口，不接受配置。")
    show()
    return Response(status_code=204)


@router.post("/link")
async def link_account(payload: AuthCredentials, request: Request, access: Changing) -> Ready:
    try:
        account = await authenticate_credentials(payload, request, access.session)
    except HTTPException as exc:
        if exc.status_code != 401:
            raise
        # The attempted association failed. The current local session is still valid.
        raise HTTPException(403, "账号或密码不正确，当前工作区保持不变。") from exc
    profile = access.profile.model_copy(update={"linked": Binding.from_account(account)})
    return await enter(access.session, access.device, profile, account, changed=True)


@router.post("/unlink")
async def unlink_account(access: Changing) -> Ready:
    profile = access.profile.model_copy(update={"linked": None})
    user = await access.device.resolve(access.session, profile)
    return await enter(access.session, access.device, profile, user, changed=True)


@router.post("/password")
async def change_password(payload: ChangePassword, request: Request, access: Changing) -> Ready:
    await check_password(access.profile, payload.current_password, access.session, request)
    password = payload.new_password
    if password is not None and not password.strip():
        raise HTTPException(400, "启动密码不能全是空格。")
    hashed = await password_work(hash_password, password) if password else None
    profile = access.profile.model_copy(update={"lock_hash": hashed})
    return await enter(access.session, access.device, profile, access.user, changed=True)


@router.post("/lock", status_code=204)
async def lock_all(access: Changing) -> Response:
    if not access.profile.lock_hash:
        raise HTTPException(409, "请先设置启动密码。")
    await revoke_local(access.session, access.device)
    await access.session.commit()
    return Response(status_code=204)
