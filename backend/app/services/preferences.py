"""Communication style is opt-in. Source links are for the owner, never model input."""

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Conversation, Message
from app.workspace_schemas import Trait


def sources(user_id: UUID):
    return (
        select(Message.id, Message.conversation_id, Message.content, Conversation.title)
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(Conversation.user_id == user_id, Message.role == "user", Message.content != "")
    )


async def source_preview(session: AsyncSession, user_id: UUID, message_id: UUID):
    row = (await session.execute(sources(user_id).where(Message.id == message_id))).one_or_none()
    if not row:
        raise HTTPException(404, "来源消息已不可用")
    return {
        "conversation_id": row.conversation_id,
        "title": row.title,
        "preview": row.content[:600],
    }


async def validated_traits(
    session: AsyncSession, user_id: UUID, traits: list[Trait], existing: list[dict] | None = None
) -> list[dict]:
    if len({t.label.casefold() for t in traits}) != len(traits):
        raise HTTPException(422, "特征重复，请合并或修改")
    refs = {t.source_message_id for t in traits if t.source_message_id}
    if refs:
        found = set(await session.scalars(sources(user_id).where(Message.id.in_(refs))))
        saved = {t.get("source_message_id") for t in existing or []}
        if any(str(key) not in saved for key in refs - found):
            raise HTTPException(404, "请选择自己发出的消息作为来源")
    return [t.model_dump(mode="json", exclude_none=True) for t in traits]
