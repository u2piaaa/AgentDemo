"""Optional, time-bounded document graph access after normal retrieval."""

import asyncio
import logging
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import BodyIndex, KnowledgeDocument as Doc, LibraryItem as Item
from app.services import body_index, graph_evidence, graph_intent, graph_recall, graph_references
from app.services.rag import Citation
from app.workspace_schemas import MemoryScope

logger = logging.getLogger(__name__)
# Never start a whole-library rebuild in a chat request. Large backlogs use
# the existing resumable graph view, where the user controls the work.
MAX_MISSING = 12
MAX_BYTES = 96 * 1024


async def _prepare(db: AsyncSession, owner: UUID, scope: MemoryScope) -> bool:
    """Index a small, bounded backlog, including documents missed by first-pass search."""
    rules, _ = graph_evidence.visibility(owner, scope)
    missing = (
        await db.execute(
            select(Doc.id, func.octet_length(Doc.library_text))
            .join(Item, Item.id == Doc.item_id)
            .outerjoin(BodyIndex, body_index.indexed())
            .where(*rules, BodyIndex.document_id.is_(None))
            .limit(MAX_MISSING + 1)
        )
    ).all()
    if len(missing) > MAX_MISSING or sum(size for _, size in missing) > MAX_BYTES:
        return False
    if missing:
        count = await body_index.index_documents(db, rules, [uid for uid, _ in missing])
        if count:
            await db.commit()
        return count == len(missing)
    return True


async def supplement(
    db: AsyncSession, owner: UUID, scope: MemoryScope, query: str, documents: list[Citation],
    *, snapshot: dict, deadline: float, history: list[dict] | None = None,
) -> list[Citation]:
    """Keep the ordinary shortlist on ambiguity, missing index or a slow graph."""
    limit = 8 if scope.mode == "items" else 4
    if not snapshot.get("graph_recall") or not graph_evidence.permitted(owner, scope, limit):
        return documents
    previous = graph_intent.followup(query, history or [])
    typed = graph_recall.may_expand(previous or query)
    if not typed and not graph_references.has_link(documents):
        return documents
    available = min(2.0, deadline - asyncio.get_running_loop().time() - 0.25)
    if available <= 0:
        snapshot["graph_status"] = "fallback"
        return documents
    try:
        async with asyncio.timeout(available):
            if not typed:
                return await graph_references.augment(db, owner, scope, query, documents, limit=limit)
            # A missing article could contradict an apparently unique path.
            # Explicit links above use current source text directly.
            if not await _prepare(db, owner, scope):
                snapshot["graph_status"] = "fallback"
                return documents
            augmented = await graph_recall.augment(db, owner, scope, previous or query, documents, limit=limit)
            if previous and augmented is not documents:
                snapshot["graph_followup"] = True
            return augmented
    except (TimeoutError, SQLAlchemyError) as exc:
        # The user message was committed before retrieval. Never discard the
        # already materialized ordinary citations on a failed optional query.
        await db.rollback()
        logger.warning("Optional graph lookup skipped (%s)", type(exc).__name__)
        snapshot["graph_status"] = "fallback"
        return documents
