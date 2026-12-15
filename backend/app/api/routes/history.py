"""Search and continue native threads and read-only archive imports."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, File, Query, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.concurrency import run_in_threadpool

from app.api.routes.auth import CurrentUser
from app.db.database import get_session
from app.models import Conversation, Message
from app.schemas import ConversationRead
from app.services.file_import import read_file
from app.services.history_import import MAX_HISTORY_BYTES, fork, import_threads, parse_threads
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
    platform: Literal["ChatGPT", "Claude", "JSON", "AgentDemo"] | None = None,
    thread_id: UUID | None = None,
    offset: int = Query(0, ge=0),
    limit: int = Query(30, ge=1, le=100),
):
    c = Conversation
    meta = c.metadata_
    filters = [c.user_id == user.id]
    source = func.coalesce(meta["platform"].astext, "AgentDemo")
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
        # Search only user-visible answer bodies, never arbitrary tool or approval metadata.
        fields = [Message.content] + [
            Message.metadata_["answers"][i]["content"].astext for i in range(3)
        ]
        checks = [func.lower(field).contains(keyword, autoescape=True) for field in fields]
        match = select(case(*zip(checks, fields, strict=True))).where(*visible, or_(*checks))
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
        .order_by(c.updated_at.desc(), c.id)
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
