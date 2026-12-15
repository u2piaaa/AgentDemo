"""Search and continue native threads and read-only archive imports."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Form, HTTPException, Query, UploadFile
from pydantic import BaseModel, Field, StrictInt, TypeAdapter, ValidationError
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.api.routes.auth import CurrentUser
from app.db.database import get_session
from app.models import Conversation, Message
from app.schemas import ConversationRead
from app.services.file_import import read_file
from app.services.history_import import (
    MAX_HISTORY_BYTES,
    fork,
    import_threads,
    parse_threads,
    preview_threads,
)
from app.services.history_window import MessageWindow, matching_text, message_window
from app.services.library import workspace_write

router = APIRouter(prefix="/workspace/history", tags=["history"])
DB = Annotated[AsyncSession, Depends(get_session)]


class ForkRequest(BaseModel):
    message_id: UUID | None = None
    answer_index: int | None = Field(None, ge=0, le=2)


class HistoryRow(BaseModel):
    id: UUID
    title: str
    platform: str
    original_title: str | None
    archived: bool
    updated_at: datetime
    count: int
    snippet: str


class HistoryPage(BaseModel):
    total: int
    items: list[HistoryRow]


@router.get("", response_model=HistoryPage)
async def history(
    user: CurrentUser,
    db: DB,
    q: str = Query("", max_length=160),
    platform: Literal["ChatGPT", "Claude", "JSON", "AgentDemo", "Codex", "Claude Code"]
    | None = None,
    thread_id: UUID | None = None,
    imported: bool = False,
    offset: int = Query(0, ge=0),
    limit: int = Query(30, ge=1, le=100),
):
    c = Conversation
    meta = c.metadata_
    filters = [c.user_id == user.id]
    source = func.coalesce(meta["platform"].astext, "AgentDemo")
    order = c.updated_at.desc()
    if imported:
        filters.append(meta["import_digest"].astext.is_not(None))
        order = meta["imported_at"].astext.desc()
    if thread_id:
        filters.append(c.id == thread_id)
    if platform:
        filters.append(source == platform)
    visible = [
        Message.conversation_id == c.id,
        Message.role.in_(("user", "assistant")),
        Message.content != "",
    ]
    match = select(Message.content).where(*visible)
    keyword = q.strip().lower()
    if keyword:
        text, matched = matching_text(keyword)
        match = select(text).where(*visible, matched)
        filters.append(
            or_(
                func.lower(c.title).contains(keyword, autoescape=True),
                func.lower(meta["original_title"].astext).contains(keyword, autoescape=True),
                match.exists(),
            )
        )
    first = match.order_by(Message.created_at, Message.id).limit(1).scalar_subquery()
    snippet = func.substr(
        first, func.greatest(1, func.strpos(func.lower(first), keyword) - 36), 140
    )
    count = select(func.count(Message.id)).where(*visible).scalar_subquery()
    total = await db.scalar(select(func.count(c.id)).where(*filters))
    result = await db.execute(
        select(c, source, count, snippet)
        .where(*filters)
        .order_by(order, c.id)
        .offset(offset)
        .limit(limit)
    )
    return HistoryPage(
        total=total,
        items=[
            HistoryRow(
                id=row.id,
                title=row.title,
                platform=name,
                count=n,
                snippet=preview or "",
                updated_at=row.updated_at,
                archived=bool(row.metadata_.get("import_digest")),
                original_title=row.metadata_.get("original_title"),
            )
            for row, name, n, preview in result
        ],
    )


@router.get("/{conversation_id}/window", response_model=MessageWindow)
async def read_window(
    conversation_id: UUID,
    user: CurrentUser,
    db: DB,
    view: Literal["chat", "history"] = "history",
    q: str = Query("", max_length=160),
    anchor: UUID | None = None,
    offset: int | None = Query(None, ge=0),
    limit: int = Query(48, ge=1, le=100),
):
    return await message_window(db, user.id, conversation_id, view, q, anchor, offset, limit)


@router.post("/preview")
async def preview_history(file: UploadFile, user: CurrentUser, db: DB):
    name, raw = await read_file(file, MAX_HISTORY_BYTES)
    threads = await run_in_threadpool(parse_threads, name, raw)
    return await preview_threads(db, user.id, threads)


@router.post("/import/selected")
async def import_selected(
    file: UploadFile,
    user: CurrentUser,
    db: DB,
    stamp: Annotated[str, Form(pattern="^[a-f0-9]{64}$")],
    selection: Annotated[str, Form(max_length=32768)],
):
    name, raw = await read_file(file, MAX_HISTORY_BYTES)
    threads = await run_in_threadpool(parse_threads, name, raw)
    try:
        indices = TypeAdapter(list[StrictInt]).validate_json(selection)
    except ValidationError as exc:
        raise HTTPException(422, "请选择要导入的对话") from exc
    if (
        not indices
        or len(indices) != len(set(indices))
        or min(indices) < 0
        or max(indices) >= len(threads)
    ):
        raise HTTPException(422, "所选对话无效，请重新选择")
    async with workspace_write(db, user.id):
        plan = await preview_threads(db, user.id, threads)
        if plan["stamp"] != stamp:
            raise HTTPException(409, "文件或历史记录已变化，请重新选择文件并预览")
        if any(plan["items"][i]["duplicate"] for i in indices):
            raise HTTPException(422, "请取消选择重复对话")
        return await import_threads(db, user.id, [threads[i] for i in indices])


@router.post("/import")
async def import_history(user: CurrentUser, db: DB, file: UploadFile = File(...)):
    name, raw = await read_file(file, MAX_HISTORY_BYTES)
    threads = await run_in_threadpool(parse_threads, name, raw)
    async with workspace_write(db, user.id):
        return await import_threads(db, user.id, threads)


@router.post("/{conversation_id}/continue", response_model=ConversationRead, status_code=201)
async def continue_history(conversation_id: UUID, payload: ForkRequest, user: CurrentUser, db: DB):
    async with workspace_write(db, user.id):
        return await fork(db, user.id, conversation_id, payload.message_id, payload.answer_index)
