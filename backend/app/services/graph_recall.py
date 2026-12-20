"""A bounded second lookup in the existing, owner-scoped document graph.

Follow a typed edge only when the question names its origin and requests a
specific property of its destination. The graph is a locator: the two actual
passages, not inferred triples or nearby text, become the answer context.
"""

from uuid import UUID

from sqlalchemy import BigInteger, func, literal, select, union_all
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    BodyIndex,
    BodyLink as Edge,
    KnowledgeChunk as Chunk,
    KnowledgeDocument as Doc,
    LibraryItem as Item,
)
from app.services import graph_evidence as evidence
from app.services.body_index import indexed, normalize
from app.services.graph_intent import Intent, recognize
from app.services.memory_extract import sensitive
from app.services.rag import RRF_K, Citation
from app.workspace_schemas import MemoryScope

# One extra row is an overflow sentinel. Never infer uniqueness from a truncated fan-out.
_CAP = 24


def may_expand(query: str) -> bool:
    return recognize(query) is not None


def _edges(owner: UUID, scope: MemoryScope, keys, predicates):
    rules, spaces = evidence.visibility(owner, scope)
    return (
        select(
            Edge.document_id,
            Edge.left_node,
            Edge.right_node,
            Edge.predicate,
            Edge.start_char,
            Edge.end_char,
            Item.tags,
            spaces,
        )
        .select_from(Edge)
        .join(Doc, Doc.id == Edge.document_id)
        .join(Item, Item.id == Doc.item_id)
        .join(BodyIndex, indexed())
        .where(
            *rules,
            Edge.left_node.in_(keys),
            Edge.predicate.in_(predicates),
            Edge.inferred.is_(False),
            Edge.start_char >= 0,
            (Edge.end_char.cast(BigInteger) - Edge.start_char).between(1, 480),
        )
        .limit(_CAP + 1)
    )


def _paths(owner: UUID, scope: MemoryScope, intent: Intent):
    # One DB snapshot for both hops, their ACLs and their actual text. Avoid a
    # self-join's Cartesian blow-up on large hubs. Keep dead ends for ambiguity checks.
    first = _edges(owner, scope, [intent.start], intent.first).cte("first_hop")
    second = _edges(owner, scope, select(first.c.right_node), intent.second).cte("second_hop")
    links = union_all(
        select(literal(1).label("step"), first),
        select(literal(2).label("step"), second),
    ).subquery()
    row = links.c
    start, end = evidence.offset("start_char"), evidence.offset("end_char")
    chunk = (
        select(Chunk.chunk_index)
        .where(
            Chunk.document_id == row.document_id,
            start <= row.start_char,
            end >= row.end_char,
            end - start == func.length(Chunk.content),
            func.substr(Chunk.content, row.start_char - start + 1, row.end_char - row.start_char)
            == func.substr(Doc.library_text, row.start_char + 1, row.end_char - row.start_char),
        )
        .order_by(Chunk.chunk_index)
        .limit(1)
        .correlate(links, Doc)
        .scalar_subquery()
    )
    # One extra character allows a terminal full stop, never another sentence.
    return (
        select(
            links,
            Doc.title,
            Doc.item_id,
            Doc.source_type,
            Doc.version,
            chunk.label("chunk_index"),
            func.substr(
                Doc.library_text, row.start_char + 1, row.end_char - row.start_char + 1
            ).label("piece"),
        )
        .select_from(links)
        .join(Doc, Doc.id == row.document_id)
    )


def _citation(row) -> Citation | None:
    length = row.end_char - row.start_char
    piece = row.piece[:length]
    left, right = [key.partition(":")[2] for key in (row.left_node, row.right_node)]
    text = normalize(piece)
    if (
        row.chunk_index is None
        or row.chunk_index < 0
        or not 1 <= length == len(piece) <= 480
        or any(c in piece for c in "\n\r\0")
        or sensitive(piece)
        or sensitive(row.title)
        or not left
        or not right
        # Both literals must appear separately, even in a clause with reversed wording.
        or not (right in text.partition(left)[2] or left in text.partition(right)[2])
    ):
        return None
    if row.piece[length:] in {"。", "？", "！", ".", "?", "!"}:
        piece = row.piece
    return evidence.quote(row, row.step, row.predicate, piece, row.start_char)


def _choose(rows, intent: Intent, query: str, documents: list[Citation]) -> list[Citation]:
    requested = evidence.layers(normalize(query))
    first, second = [], []
    for row in rows:
        target = first if row.step == 1 else second
        target.append(row)
        if len(target) > _CAP:
            return []
    # Two namesakes can make a convincing false path even if only one has a
    # recorded destination. Require an unambiguous bridge before taking step 2.
    first = [
        a
        for a in first
        if a.right_node.partition(":")[0] in intent.via
        and requested <= (evidence.provenance(a) or set())
    ]
    if len({a.right_node for a in first}) != 1:
        return []
    pairs = [
        (a, b)
        for a in first
        for b in second
        if a.right_node == b.left_node and a.left_node != b.right_node and evidence.compatible(a, b)
    ]
    if len({b.right_node for _, b in pairs}) != 1:
        return []

    # Prefer a path supported by the existing ranked results. Never compare a
    # graph match score to a raw keyword/vector score. Resolve ties consistently.
    prior = {}
    for rank, hit in enumerate(documents, 1):
        prior.setdefault(hit.document_id, 1 / (RRF_K + rank))

    def priority(pair):
        return (
            -sum(prior.get(str(r.document_id), 0) for r in pair),
            sum(len(r.piece) for r in pair),
            pair[0].document_id,
            pair[1].document_id,
        )

    for a, b in sorted(pairs, key=priority):
        if (origin := _citation(a)) and (target := _citation(b)):
            return [origin, target]
    return []


async def augment(
    session: AsyncSession,
    user_id: UUID,
    scope: MemoryScope,
    query: str,
    documents: list[Citation],
    *,
    limit: int = 4,
) -> list[Citation]:
    """Return the untouched shortlist or one complete pair plus direct hits."""
    if not evidence.permitted(user_id, scope, limit) or not (intent := recognize(query)):
        return documents
    rows = await session.execute(_paths(user_id, scope, intent))
    pair = _choose(rows, intent, query, documents)
    return evidence.attach(scope, documents, pair, limit)
