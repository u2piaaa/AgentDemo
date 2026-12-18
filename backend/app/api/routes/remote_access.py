"""Owner-only controls. Never mounted on the visitor application or development API."""

from fastapi import APIRouter, HTTPException, Request

from app.api.routes.local_access import Changing
from app.remote.service import CancelInstall, Current, Install, RemoteService, Start, Status

router = APIRouter(prefix="/auth/local/remote")


def service(request: Request) -> RemoteService:
    remote = getattr(request.app.state, "remote", None)
    if remote is None:
        raise HTTPException(404, "请从 Windows 客户端或它的本机网页管理访问。")
    if request.query_params:
        raise HTTPException(400, "请通过设置页操作。")
    return remote


@router.post("/status")
async def status(request: Request, access: Changing, payload: Status):
    return await service(request).status(refresh=payload.refresh)


@router.post("/install")
async def install(request: Request, access: Changing, payload: Install):
    return await service(request).install()


@router.post("/cancel-install")
async def cancel_install(request: Request, access: Changing, payload: CancelInstall):
    return await service(request).cancel_install(payload.install_id)


@router.post("/start")
async def start(request: Request, access: Changing, payload: Start):
    return await service(request).start(payload, access.user.id)


@router.post("/invite")
async def invite(request: Request, access: Changing, payload: Current):
    return await service(request).invite(payload.share_id)


@router.post("/stop")
async def stop(request: Request, access: Changing, payload: Current):
    return await service(request).stop(payload.share_id)
