"""Read normalized attachment text using the existing immutable, overlapping chunks."""

from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel
from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Conversation, KnowledgeChunk, KnowledgeDocument
from app.services.file_import import MAX_CHARS


class AttachmentPreview(BaseModel):
    title: str
    content: str
    contiguous: bool


def document_query(owner: UUID, conversation: UUID, attachment: UUID):
    # A library version and a legacy shared document must never be treated as
    # attachments, even when the caller supplies a valid conversation id.
    return (
        select(KnowledgeDocument)
        .join(Conversation, Conversation.id == KnowledgeDocument.conversation_id)
        .where(
            Conversation.id == conversation,
            Conversation.user_id == owner,
            KnowledgeDocument.user_id == owner,
            KnowledgeDocument.id == attachment,
            KnowledgeDocument.item_id.is_(None),
        )
    )


def reassemble(chunks) -> tuple[str, bool]:
    parts = []
    length = 0
    for index, (number, text, meta) in enumerate(chunks):
        start, end = (meta or {}).get("start_char"), (meta or {}).get("end_char")
        if (
            number != index
            or type(start) is not int
            or type(end) is not int
            or not 0 <= start <= length < end
            or end - start != len(text)
            or (length > start and not parts[-1].endswith(text[: length - start]))
        ):
            # Older chunks may not carry offsets. Never guess which repeated
            # words to remove or highlight a range we cannot substantiate.
            return "\n\n".join(chunk[1] for chunk in chunks), False
        parts.append(text[length - start :])
        length = end
    return "".join(parts), True


async def preview(db: AsyncSession, owner: UUID, conversation: UUID, attachment: UUID):
    doc = await db.scalar(document_query(owner, conversation, attachment))
    if doc is None:
        raise HTTPException(404, "附件已移除，或不属于本对话。已保存的引用仍可查看。")
    where = KnowledgeChunk.document_id == attachment
    size = await db.scalar(select(func.sum(func.length(KnowledgeChunk.content))).where(where))
    if not size:
        raise HTTPException(409, "这份附件没有可读的索引文字")
    if size > MAX_CHARS * 2:
        raise HTTPException(413, "附件过大，无法在浏览器中预览")
    rows = (
        await db.execute(
            select(KnowledgeChunk.chunk_index, KnowledgeChunk.content, KnowledgeChunk.metadata_)
            .where(where)
            .order_by(KnowledgeChunk.chunk_index)
        )
    ).all()
    if not rows:
        raise HTTPException(404, "附件已移除")
    content, exact = reassemble(rows)
    return AttachmentPreview(title=doc.title, content=content, contiguous=exact)


async def remove(db: AsyncSession, owner: UUID, conversation: UUID, attachment: UUID):
    # Delete only the document and its associated index. Keep previous messages
    # and citation snapshots, and leave explicitly saved library copies intact.
    doc = await db.scalar(document_query(owner, conversation, attachment).with_for_update())
    if doc is None:
        raise HTTPException(404, "找不到这份对话附件")
    await db.execute(delete(KnowledgeChunk).where(KnowledgeChunk.document_id == attachment))
    await db.execute(delete(KnowledgeDocument).where(KnowledgeDocument.id == attachment))
    await db.commit()
