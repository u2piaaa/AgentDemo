"""Shared source checks for typed relations and literal document references."""

import re
from uuid import UUID

from sqlalchemy import Integer, case, func, select

from app.models import (
    KnowledgeChunk as Chunk,
    KnowledgeDocument as Doc,
    LibraryItem as Item,
    MemorySpace,
    SpaceLink,
)
from app.services.body_index import eligibility, normalize
from app.services.rag import Citation
from app.workspace_schemas import MemoryScope

_LAYERS = {
    "book": re.compile(r"原著|小说|原作|书版|书籍|書版|小說|\b(?:books?|novels?)\b"),
    "screen": re.compile(
        r"改编|剧版|剧集|电视剧|影视|影版|电影|劇集|影視|\b(?:tv|series|screen|film)\b"
    ),
    "wiki": re.compile(r"维基|維基|wiki"),
}
_EDITION = re.compile(r"(?:来源|版本|source|edition|version)\s*[:=]\s*.+|第.{1,4}版|v\d+(?:\.\d+)*")


def layers(text: str) -> set[str]:
    return {key for key, cue in _LAYERS.items() if cue.search(text)}


def provenance(row) -> set[str] | None:
    # Topic tags need not agree. An explicitly labelled edition, including
    # an article source suffix, must agree. Never silently mix book and screen.
    labels = set()
    if not isinstance(row.tags, list) or not all(isinstance(t, str) for t in row.tags):
        return None
    suffixes = re.findall(r"〔([^〔〕\r\n]+)〕$", row.title)
    for value in [*row.tags, *suffixes]:
        label = normalize(value)
        labels.update(layers(label.replace("_", " ")))
        if _EDITION.fullmatch(label):
            labels.add(label)
    return labels


def compatible(a, b) -> bool:
    if a.document_id == b.document_id:
        return False
    if (a.spaces or b.spaces) and not set(a.spaces or ()).intersection(b.spaces or ()):
        return False
    labels = provenance(a)
    return labels is not None and labels == provenance(b) and not {"book", "screen"} <= labels


def permitted(owner: UUID, scope: MemoryScope, limit: int) -> bool:
    return (
        bool(owner)
        and limit >= 2
        and scope.mode in {"spaces", "universal", "items"}
        and scope.edition == "current"
    )


def visibility(owner: UUID, scope: MemoryScope):
    """Apply ACLs before both limits. Share only spaces within the requested scope."""
    # An explicit allow-list also avoids PostgreSQL generic plans estimating a
    # "decision != parameter" as one row and scanning every link before the title.
    memberships = (
        select(SpaceLink.space_id)
        .join(MemorySpace, MemorySpace.id == SpaceLink.space_id)
        .where(
            SpaceLink.item_id == Item.id,
            SpaceLink.decision.in_(("manual", "automatic")),
            MemorySpace.user_id == owner,
        )
        .correlate(Item)
    )
    rules = [*eligibility(owner, None), Doc.conversation_id.is_(None), Doc.title == Item.title]
    if scope.mode == "spaces":
        memberships = memberships.where(SpaceLink.space_id.in_(scope.space_ids))
        rules.append(memberships.exists())
    elif scope.mode == "items":
        rules.append(Item.id.in_(scope.item_ids))
    spaces = memberships.with_only_columns(func.array_agg(SpaceLink.space_id)).scalar_subquery()
    return rules, spaces.label("spaces")


def offset(key: str):
    # Legacy or malformed chunk metadata cannot supply a reliable passage number.
    value = Chunk.metadata_[key].astext
    valid = (func.jsonb_typeof(Chunk.metadata_[key]) == "number") & value.regexp_match(
        r"^[0-9]{1,9}$"
    )
    return case((valid, value.cast(Integer)))


def quote(row, step: int, predicate: str, piece: str, start: int) -> Citation:
    # The local item ID and version locate the source; a path/URL is unnecessary.
    return Citation(
        document_id=str(row.document_id),
        title=row.title,
        chunk_index=row.chunk_index,
        content=piece,
        source_type=row.source_type,
        source_uri=None,
        score=1.0,
        retrieval_method="graph",
        evidence={
            "graph_step": step,
            "graph_predicate": predicate,
            "item_id": str(row.item_id),
            "version": row.version,
            "start_char": start,
            "end_char": start + len(piece),
        },
    )


def attach(
    scope: MemoryScope,
    documents: list[Citation],
    pair: list[Citation],
    limit: int,
) -> list[Citation]:
    if len(pair) != 2:
        return documents
    linked = {c.document_id: c for c in pair}
    keep = []
    for hit in documents:
        graph = linked.get(hit.document_id)
        if graph and (hit.chunk_index == graph.chunk_index or graph.content in hit.content):
            continue
        keep.append(hit)
    if scope.mode == "items":
        # Preserve a result per explicitly selected document, even when one
        # source occupied several positions in the original list.
        covered = {c.document_id for c in pair}
        primary, extras = [], []
        for hit in keep:
            (extras if hit.document_id in covered else primary).append(hit)
            covered.add(hit.document_id)
        if len(primary) + len(pair) > limit:
            return documents
        keep = primary + extras
    return [*pair, *keep[: limit - len(pair)]]
