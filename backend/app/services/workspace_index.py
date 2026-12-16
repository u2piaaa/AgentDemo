"""User-initiated local-only backfill for libraries created before desktop 1.2."""

from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import KnowledgeChunk as Chunk, KnowledgeDocument as Doc
from app.services import local_encoder


def library(statement, user_id: UUID):
    return (
        statement.select_from(Chunk)
        .join(Doc, Doc.id == Chunk.document_id)
        .where(
            Doc.user_id == user_id,
            Doc.item_id.is_not(None),
            Doc.status.in_(("indexed", "superseded")),
        )
    )


async def summary(db: AsyncSession, user_id: UUID) -> dict:
    total, missing = (
        await db.execute(
            library(
                select(func.count(), func.count().filter(Chunk.local_embedding.is_(None))),
                user_id,
            )
        )
    ).one()
    return {"total": total, "missing": missing, "available": local_encoder.available()}


async def batch(db: AsyncSession, user_id: UUID) -> dict:
    """Bound memory and lock duration. Each completed batch can be safely resumed."""
    rows = (
        await db.execute(
            library(select(Chunk, Doc), user_id)
            .where(Chunk.local_embedding.is_(None))
            .order_by(Doc.status, Doc.created_at.desc(), Chunk.chunk_index)
            .limit(16)
            .with_for_update()
        )
    ).all()
    if not rows:
        return await summary(db, user_id)
    texts = []
    for chunk, doc in rows:
        context = (chunk.metadata_ or {}).get("retrieval_context", doc.title)
        count = (doc.metadata_ or {}).get("chunk_count", 1)
        texts.append(chunk.content if count == 1 else f"{context}\n\n{chunk.content}")
    vectors = await local_encoder.encode(texts)
    if not vectors:
        raise HTTPException(503, "本机语义模型尚未就绪，原索引保持不变")
    for (chunk, _), vec in zip(rows, vectors, strict=True):
        chunk.local_embedding = vec
    await db.flush()
    docs = {doc.id: doc for _, doc in rows}
    counts = await db.execute(
        select(Chunk.document_id, func.count())
        .where(Chunk.document_id.in_(docs), Chunk.local_embedding.is_not(None))
        .group_by(Chunk.document_id)
    )
    for key, count in counts:
        doc = docs[key]
        doc.metadata_ = {
            **(doc.metadata_ or {}),
            "local_chunks": count,
            "local_model": local_encoder.MODEL_ID,
        }
    return await summary(db, user_id)
