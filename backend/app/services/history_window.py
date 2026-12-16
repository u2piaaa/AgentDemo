"""Chronological windows for conversation history, search and the live chat."""

from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import case, func, or_, select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Conversation, Message
from app.schemas import MessageRead
from app.services.library import owned


class MessageWindow(BaseModel):
    total: int
    offset: int
    items: list[MessageRead]
    matches: list[int]
    earlier_tools: list[dict]


def matching_text(keyword: str):
    """Do not match serialised metadata, hidden instructions or rejected tool requests."""
    fields = [Message.content] + [
        Message.metadata_["answers"][i]["content"].astext for i in range(3)
    ]
    checks = [func.lower(field).contains(keyword, autoescape=True) for field in fields]
    return case(*zip(checks, fields, strict=True)), or_(*checks)


async def earlier_tools(session: AsyncSession, cid: UUID, first: Message) -> list[dict]:
    # Keep the inspector useful and old approvals actionable without resending
    # older chat bodies, summaries, document excerpts or continuation payloads.
    meta = Message.metadata_
    traces = await session.execute(
        select(
            Message.id,
            meta["tool_calls"],
            meta["agent_run"],
            case(
                (meta["approval"]["status"].astext == "pending", meta["approval"]["message"].astext)
            ),
        )
        .where(
            Message.conversation_id == cid,
            Message.role == "assistant",
            tuple_(Message.created_at, Message.id) < tuple_(first.created_at, first.id),
            meta["tool_calls"][0].is_not(None),
        )
        .order_by(Message.created_at, Message.id)
    )
    return [
        {
            "id": str(mid),
            "role": "assistant",
            "content": "",
            "metadata": {
                "tool_calls": calls,
                **({"agent_run": run} if run else {}),
                **({"approval": {"message": prompt}} if prompt else {}),
            },
        }
        for mid, calls, run, prompt in traces
    ]


async def message_window(
    db: AsyncSession,
    user_id: UUID,
    conversation_id: UUID,
    view: Literal["chat", "history"],
    query: str,
    anchor: UUID | None,
    offset: int | None,
    limit: int,
) -> MessageWindow:
    await owned(db, Conversation, user_id, conversation_id)
    filters = [Message.conversation_id == conversation_id]
    order = [Message.created_at, Message.id]
    if view == "history":
        filters.extend([Message.role.in_(("user", "assistant")), Message.content != ""])
    elif anchor or query.strip():
        raise HTTPException(422, "请在历史视图中定位原文")
    total = await db.scalar(select(func.count(Message.id)).where(*filters)) or 0
    matches = []
    keyword = query.strip().lower()
    if keyword:
        _, matched = matching_text(keyword)
        positions = (
            select(
                (func.row_number().over(order_by=order) - 1).label("idx"),
                matched.label("hit"),
            )
            .where(*filters)
            .subquery()
        )
        matches = list(
            await db.scalars(
                select(positions.c.idx).where(positions.c.hit).order_by(positions.c.idx)
            )
        )
    if offset is None:
        if view == "chat":
            offset = max(0, total - limit)
        elif anchor:
            at = (
                await db.execute(select(*order).where(*filters, Message.id == anchor))
            ).one_or_none()
            if not at:
                raise HTTPException(404, "找不到这条来源消息")
            earlier = await db.scalar(
                select(func.count(Message.id)).where(
                    *filters, tuple_(*order) < tuple_(at.created_at, at.id)
                )
            )
            # A saved range may span up to twenty messages. Keep the range
            # together even when its first message falls on a page boundary.
            offset = max(0, min((earlier or 0) - 4, total - limit))
        else:
            offset = (matches[0] // limit) * limit if matches else 0
    offset = min(offset, total)
    rows = list(
        await db.scalars(
            select(Message).where(*filters).order_by(*order).offset(offset).limit(limit)
        )
    )
    tools = (
        await earlier_tools(db, conversation_id, rows[0])
        if offset and rows and view == "chat"
        else []
    )
    return MessageWindow(
        total=total, offset=offset, items=rows, matches=matches, earlier_tools=tools
    )
