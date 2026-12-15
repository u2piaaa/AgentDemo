from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Form, HTTPException, Response, UploadFile
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.api.routes.auth import CurrentUser
from app.db.database import get_session
from app.services import transfer
from app.services.file_import import read_file
from app.services.library import workspace_write

router = APIRouter(prefix="/workspace/transfer", tags=["workspace"])
DB = Annotated[AsyncSession, Depends(get_session)]


@router.get("/export")
async def export(user: CurrentUser, db: DB, space_id: UUID | None = None, profiles: bool = False):
    async with workspace_write(db, user.id):
        raw = await transfer.export_bundle(db, user.id, space_id, profiles)
    return Response(
        raw,
        media_type="application/json",
        headers={
            "Content-Disposition": 'attachment; filename="AgentDemo.memory.json"',
        },
    )


async def read_bundle(file: UploadFile):
    _, raw = await read_file(file, transfer.MAX_BYTES)
    return await run_in_threadpool(transfer.parse, raw), raw


@router.post("/preview")
async def preview(file: UploadFile, user: CurrentUser, db: DB):
    bundle, raw = await read_bundle(file)
    return (await transfer.preview(db, user.id, bundle, raw)).report


@router.post("/import")
async def restore(
    file: UploadFile,
    stamp: Annotated[str, Form(pattern="^[a-f0-9]{64}$")],
    user: CurrentUser,
    db: DB,
    restore_links: Annotated[bool, Form()] = False,
):
    bundle, raw = await read_bundle(file)
    async with workspace_write(db, user.id):
        plan = await transfer.preview(db, user.id, bundle, raw)
        if plan.report["stamp"] != stamp:
            raise HTTPException(409, "文件或目标资料库已变化，请重新预览后确认")
        await transfer.restore(db, user.id, plan, restore_links=restore_links)
    return plan.report
