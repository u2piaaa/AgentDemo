"""User-selected, contiguous conversation excerpts. No approvals or hidden tool data."""

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select, tuple_
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Conversation, Message
from app.workspace_schemas import BookmarkInput

WINDOW = 20


async def message_window(session: AsyncSession, user_id: UUID, end_id: UUID) -> list[Message]:
    end = await session.scalar(
        select(Message)
        .join(Conversation)
        .where(
            Message.id == end_id,
            Conversation.user_id == user_id,
            Message.role.in_(("user", "assistant")),
            Message.content != "",
        )
    )
    if end is None:
        raise HTTPException(404, "未找到可保存的消息")
    rows = await session.scalars(
        select(Message)
        .where(
            Message.conversation_id == end.conversation_id,
            Message.role.in_(("user", "assistant")),
            Message.content != "",
            tuple_(Message.created_at, Message.id) <= (end.created_at, end.id),
        )
        .order_by(Message.created_at.desc(), Message.id.desc())
        .limit(WINDOW)
    )
    result = list(rows)
    if not result or result[0].id != end.id:
        raise HTTPException(409, "对话已发生变化，请重新打开")
    return result[::-1]


def choices(message: Message) -> list[dict]:
    if message.role != "assistant":
        return []
    return (message.metadata_ or {}).get("answers") or []


async def bookmark_context(session: AsyncSession, user_id: UUID, end_id: UUID) -> dict:
    messages = await message_window(session, user_id, end_id)
    return {
        "messages": [
            {
                "id": str(m.id),
                "role": m.role,
                "preview": m.content[:300],
                "created_at": m.created_at,
                "length": len(m.content),
            }
            for m in messages
        ],
        "answers": [
            {
                "index": i,
                "name": a["name"],
                "primary": bool(a.get("primary")),
                "preview": a["content"][:300],
                "length": len(a["content"]),
            }
            for i, a in enumerate(choices(messages[-1]))
            if a.get("content") and not a.get("error")
        ],
    }


async def extract(session: AsyncSession, user_id: UUID, data: BookmarkInput):
    messages = await message_window(session, user_id, data.message_id)
    if data.first_message_id:
        start = next((i for i, m in enumerate(messages) if m.id == data.first_message_id), None)
        if start is None:
            raise HTTPException(422, "请选择同一对话中连续的 1 至 20 条可见消息")
        messages = messages[start:]
    else:
        messages = messages[-1:]
    end = messages[-1]
    text, name, index = end.content, end.model_name, data.answer_index
    if index is not None:
        alternatives = choices(end)
        if index >= len(alternatives):
            raise HTTPException(422, "所选回答不可用")
        chosen = alternatives[index]
        if not chosen.get("content") or chosen.get("error"):
            raise HTTPException(422, "不能保存失败的回答")
        text, name = chosen["content"], chosen["name"]
        if chosen.get("primary"):
            index = None
    first = messages[0].id if len(messages) > 1 else None
    if first:
        parts = []
        for m in messages:
            model = name if m.id == end.id else m.model_name
            role = "提问" if m.role == "user" else ("回答 · " + model if model else "回答")
            parts.append(f"{role}\n{text if m.id == end.id else m.content}")
        text = "\n\n".join(parts)
    return end, first, index, text
