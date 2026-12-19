"""Read-only, revision-bound excerpts for an explicit selection of library documents."""

from dataclasses import dataclass
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import Integer, Uuid, column, func, literal, select, values
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased, load_only

from app.models import KnowledgeChunk as Chunk, KnowledgeDocument as Doc, LibraryItem, SpaceLink
from app.services.library import require_spaces
from app.services.rag import Citation, RagService, _citation_passage
from app.workspace_schemas import (
    ComparisonPassage,
    ComparisonQuery,
    ComparisonResult,
    ComparisonSelection,
    ComparisonSource,
    MemoryScope,
)


@dataclass(frozen=True)
class _Source:
    item_id: UUID
    document_id: UUID
    title: str
    version: int


def _changed():
    return HTTPException(409, "对照资料、范围或原文位置已变化，请刷新后重新选择。")


async def _sources(
    db: AsyncSession, user_id: UUID, selection: ComparisonSelection, *, first: bool = False
) -> list[_Source]:
    ids = [item.id for item in selection.items]
    if len(ids) != len(set(ids)):
        raise HTTPException(422, "请勿重复选择同一份资料")
    if selection.space_id and selection.unfiled:
        raise HTTPException(422, "不能同时指定空间和未归档范围")

    links = select(SpaceLink.item_id).where(
        SpaceLink.item_id == LibraryItem.id, SpaceLink.decision != "excluded"
    )
    allowed = literal(True)
    if selection.space_id:
        await require_spaces(db, user_id, [selection.space_id])
        allowed = links.where(SpaceLink.space_id == selection.space_id).exists()
    elif selection.unfiled:
        allowed = ~links.exists()

    # The card must still be current even when the reader requests its first revision.
    current = aliased(Doc)
    rows = await db.execute(
        select(LibraryItem.id, LibraryItem.version, Doc.id, Doc.title, Doc.version, allowed)
        .join_from(LibraryItem, current, current.item_id == LibraryItem.id)
        .join_from(LibraryItem, Doc, Doc.item_id == LibraryItem.id)
        .where(
            LibraryItem.user_id == user_id,
            LibraryItem.kind == "document",
            LibraryItem.id.in_(ids),
            current.user_id == user_id,
            current.version == LibraryItem.version,
            current.status == "indexed",
            current.library_text.is_not(None),
            Doc.user_id == user_id,
            Doc.version == (1 if first else LibraryItem.version),
            Doc.status.in_(("indexed", "superseded")),
            Doc.library_text.is_not(None),
        )
    )
    found = {}
    expected = {item.id: item.version for item in selection.items}
    for key, current_version, doc_id, title, version, in_scope in rows:
        if current_version != expected[key] or not in_scope:
            raise _changed()
        found[key] = _Source(key, doc_id, title, version)
    if len(found) != len(ids):
        raise HTTPException(404, "所选资料已不可用，请重新选择")
    return [found[key] for key in ids]


async def preview(db: AsyncSession, user_id: UUID, selection: ComparisonSelection):
    sources = await _sources(db, user_id, selection)
    return [
        ComparisonSource(slot=i, title=source.title, version=source.version)
        for i, source in enumerate(sources, 1)
    ]


def _passage(source: _Source, role: str, hit: Citation) -> ComparisonPassage:
    meta = hit.evidence or {}
    start, end = meta.get("start_char"), meta.get("end_char")
    if (
        role not in ("primary", "match", "context")
        or (role == "context") != (hit.retrieval_method == "selected_context")
        or (role == "match" and hit.retrieval_method != "local_multilingual")
        or hit.document_id != str(source.document_id)
        or hit.title != source.title
        or meta.get("item_id") != str(source.item_id)
        or type(meta.get("version")) is not int
        or meta.get("version") != source.version
        or type(hit.chunk_index) is not int
        or not 0 <= hit.chunk_index < 1_000_000
        or (hit.retrieval_method == "selected_excerpt" and hit.chunk_index != 0)
        or type(start) is not int
        or type(end) is not int
        or not 0 <= start < end <= 1_000_000
        or end - start != len(hit.content)
    ):
        raise _changed()
    return ComparisonPassage(
        role=role,
        passage=hit.chunk_index + 1,
        start=start,
        end=end,
        content=hit.content,
        opening=hit.retrieval_method == "selected_excerpt",
        matching={
            "local_multilingual": "multilingual",
            "local_vector": "semantic",
            "hybrid_rrf": "hybrid",
        }.get(hit.retrieval_method),
    )


async def _verify(db: AsyncSession, user_id: UUID, hits: dict[tuple[UUID, int], Citation]):
    # Check at most 24 slices in one query. Never load entire books or locate a repeated
    # quotation by text search. PostgreSQL substr uses one-based Unicode positions.
    wanted = values(
        column("doc_id", Uuid),
        column("idx", Integer),
        column("pos", Integer),
        column("size", Integer),
        name="wanted",
    ).data(
        [
            (doc_id, idx, hit.evidence["start_char"] + 1, len(hit.content))
            for (doc_id, idx), hit in hits.items()
        ]
    )
    rows = await db.execute(
        select(Chunk, Doc, func.substr(Doc.library_text, wanted.c.pos, wanted.c.size))
        .join_from(Chunk, Doc, Doc.id == Chunk.document_id)
        .join(wanted, (Doc.id == wanted.c.doc_id) & (Chunk.chunk_index == wanted.c.idx))
        .where(Doc.user_id == user_id)
        .options(
            load_only(Chunk.document_id, Chunk.chunk_index, Chunk.content, Chunk.metadata_),
            load_only(Doc.metadata_),
        )
        .execution_options(populate_existing=True)
    )
    pending = hits.copy()
    for chunk, doc, original in rows:
        hit = pending.pop((doc.id, chunk.chunk_index), None)
        if hit is None or original != hit.content:
            raise _changed()
        # A match on a precise identifier can legitimately trim a split identifier
        # at either edge. Recompute those bounds from the indexed chunk as well.
        indexed, meta = _citation_passage(chunk, doc, bool(hit.evidence.get("truncated")))
        if indexed != original or any(
            meta.get(field) != hit.evidence[field] for field in ("start_char", "end_char")
        ):
            raise _changed()
    if pending:
        raise _changed()


async def passages(db: AsyncSession, user_id: UUID, selection: ComparisonQuery):
    first = selection.edition == "first"
    sources = await _sources(db, user_id, selection, first=first)
    scope = MemoryScope(
        mode="items", item_ids=[s.item_id for s in sources], edition=selection.edition
    )
    grouped = await RagService(db, user_id, scope=scope, offline=True).comparison_passages(
        selection.query
    )
    if set(grouped) != {str(s.item_id) for s in sources}:
        raise _changed()
    hits = {}
    result = []
    for slot, source in enumerate(sources, 1):
        group = grouped[str(source.item_id)]
        if not 1 <= len(group) <= 3:
            raise _changed()
        excerpts = []
        for index, (role, hit) in enumerate(group):
            part = _passage(source, role, hit)
            key = (source.document_id, hit.chunk_index)
            if (index == 0) != (role == "primary") or key in hits:
                raise _changed()
            if role == "context" and abs(part.passage - excerpts[0].passage) != 1:
                raise _changed()
            hits[key] = hit
            excerpts.append(part)
        result.append(
            ComparisonResult(
                slot=slot,
                title=source.title,
                version=source.version,
                passages=[excerpts[0], *sorted(excerpts[1:], key=lambda part: part.passage)],
            )
        )

    await _verify(db, user_id, hits)
    # Recheck ownership, active links and current revisions after potentially slow
    # retrieval. Never hold a workspace write lock across a local model call.
    if sources != await _sources(db, user_id, selection, first=first):
        raise _changed()
    return result
