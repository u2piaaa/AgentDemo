"""Build a bounded graph projection from current owner-scoped sources.

No shadow copy of private records is kept. A correction, exclusion, deletion or
scope change is reflected in the next query, including vocabulary and edges.
"""

from collections import defaultdict
from uuid import UUID

import numpy as np
from sqlalchemy import Text, cast, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import (
    KnowledgeChunk as Chunk,
    KnowledgeDocument as Doc,
    LibraryItem as Item,
    MemoryFact as Fact,
    MemorySpace as Space,
    Message,
    SpaceLink as Link,
)
from app.models.base import utc_now
from app.services import memory_facts
from app.services.library import require_spaces
from app.services.memory_extract import LABELS, extract, normalize, sensitive
from app.workspace_schemas import MemoryScope

WINDOW = 120
ASSIGNMENTS = {
    "selected": "指定空间",
    "name": "项目名称",
    "keyword": "匹配关键词",
    "manual": "手动归类",
    "automatic": "匹配关键词",
    "semantic": "语义归类",
}
VALUE_TYPES = {
    "owner": "person",
    "contact": "person",
    "name": "person",
    "pet": "entity",
    "database": "entity",
    "frontend": "entity",
    "backend": "entity",
    "technology": "entity",
    "launch": "date",
    "delivery": "date",
    "deadline": "date",
    "meeting": "date",
    "budget": "amount",
    "location": "entity",
    "place": "entity",
}


def topic(label: str, kind: str, relation: str, *, space_id=None, inferred=False):
    return {
        "label": label,
        "kind": kind,
        "relation": relation,
        "space_id": space_id,
        "inferred": inferred,
    }


def space_topic(space: Space, reason: str):
    return topic(
        space.name,
        "space",
        ASSIGNMENTS.get(reason, "空间"),
        space_id=space.id,
        inferred=reason == "semantic",
    )


def attributes(text: str, *, category: str | None = None, subject: str = "") -> list[dict]:
    """Only label values supported by the current text. Never expose stale quotes."""
    if sensitive(text):
        return []
    result = []
    if category:
        result.append(topic(LABELS.get(category, "记事"), "topic", "记忆类别"))
    if subject:
        result.append(topic(subject, "project", "项目"))
    for item in extract(text):
        if category and item.category != category:
            continue
        if item.subject and normalize(item.subject) != normalize(subject):
            result.append(topic(item.subject, "project", "提及项目"))
        kind = VALUE_TYPES.get(item.category)
        if kind and len(item.value) <= 36 and normalize(item.value) in normalize(text):
            result.append(
                topic(item.value, kind, LABELS[item.category] if category else "原文提及")
            )
    return result


def unique_topics(rows):
    seen = set()
    items = []
    for row in rows:
        key = normalize(row["label"])
        if not key or key in seen:
            continue
        seen.add(key)
        if row["kind"] == "space":
            seen.add(key.removesuffix("项目"))
        items.append(row)
    return items


def semantic_edges(vectors: dict, groups: dict) -> list[dict]:
    """Mutual two-nearest neighbours, never a factual or membership assertion."""
    if len(vectors) < 2:
        return []
    keys = list(vectors)
    matrix = np.asarray([vectors[k] for k in keys], dtype=np.float32)
    norms = np.linalg.norm(matrix, axis=1, keepdims=True)
    matrix /= np.maximum(norms, 1e-6)
    scores = matrix @ matrix.T
    np.fill_diagonal(scores, -1)
    for i, left in enumerate(keys):
        for j, right in enumerate(keys[:i]):
            if groups[left] and groups[right] and groups[left].isdisjoint(groups[right]):
                scores[i, j] = scores[j, i] = -1
    neighbours = np.argsort(-scores, axis=1, kind="stable")[:, :2]
    return [
        {"left": keys[i], "right": keys[j], "score": round(float(scores[i, j]), 3)}
        for i, indices in enumerate(neighbours)
        for j in indices
        if j > i and scores[i, j] >= 0.76 and i in neighbours[j]
    ]


def preview_map(text: str) -> dict:
    """Project only the supplied draft. No workspace lookup, model, or stored result."""
    now = utc_now()
    sources = []
    for i, item in enumerate(extract(text)):
        terms = attributes(item.content, category=item.category, subject=item.subject)
        sources.append(
            {
                "id": f"draft-{i}",
                "kind": "memory",
                "title": LABELS.get(item.category, "记事"),
                "preview": item.content,
                "updated_at": now,
                "links": unique_topics(terms),
                "revision": 0,
            }
        )
    return {
        "sources": sources,
        "counts": {"memory": len(sources), "episode": 0, "document": 0},
        "similar": [],
        "limited": False,
        "window": 6,
        "memory_enabled": True,
    }


async def knowledge_map(
    db: AsyncSession,
    owner: UUID,
    *,
    space_id: UUID | None,
    q: str,
    kind: str,
):
    if space_id:
        await require_spaces(db, owner, [space_id])
    sources, vectors, groups = [], {}, {}
    counts = {"document": 0, "episode": 0, "memory": 0}
    query = q.strip().lower()
    active = await memory_facts.enabled(db, owner)
    if active and kind in ("all", "memory"):
        scope = MemoryScope(mode="spaces", space_ids=[space_id]) if space_id else MemoryScope()
        stmt = memory_facts.visible(
            select(Fact, Fact.embedding, Message.conversation_id, Space, func.count().over())
            .join(Message, Message.id == Fact.message_id)
            .outerjoin(Space, (Space.id == Fact.space_id) & (Space.user_id == owner))
            .where(Fact.retired_at.is_(None)),
            owner,
            scope,
        )
        if query:
            stmt = stmt.where(
                or_(
                    func.lower(Fact.content).contains(query, autoescape=True),
                    func.lower(Fact.subject).contains(query, autoescape=True),
                    func.lower(Space.name).contains(query, autoescape=True),
                    Fact.category.in_([k for k, label in LABELS.items() if query in label]),
                )
            )
        rows = await db.execute(stmt.order_by(Fact.updated_at.desc(), Fact.id).limit(WINDOW))
        for fact, vector, cid, space, count in rows:
            counts["memory"] = count
            key = str(fact.id)
            if vector is not None:
                vectors[key] = vector
            groups[key] = {space.id} if space else set()
            terms = [space_topic(space, fact.assignment)] if space else []
            terms.extend(attributes(fact.content, category=fact.category, subject=fact.subject))
            sources.append(
                {
                    "id": key,
                    "kind": "memory",
                    "title": LABELS.get(fact.category, "记事"),
                    "preview": fact.content,
                    "updated_at": fact.updated_at,
                    "message_id": fact.message_id,
                    "conversation_id": cid,
                    "links": unique_topics(terms),
                    "revision": fact.revision,
                }
            )
    if kind != "memory":
        predicates = [
            Item.user_id == owner,
            Doc.user_id == owner,
            Doc.status == "indexed",
            Doc.version == Item.version,
        ]
        if space_id:
            predicates.append(
                Item.id.in_(
                    select(Link.item_id).where(
                        Link.space_id == space_id,
                        Link.decision != "excluded",
                    )
                )
            )
        if kind != "all":
            predicates.append(Item.kind == kind)
        preview = func.left(Doc.library_text, 480)
        if query:
            predicates.append(
                or_(
                    *(
                        func.lower(f).contains(query, autoescape=True)
                        for f in (Item.title, Doc.library_text, cast(Item.tags, Text))
                    ),
                    Item.id.in_(
                        select(Link.item_id)
                        .join(Space, Space.id == Link.space_id)
                        .where(
                            Space.user_id == owner,
                            Link.decision != "excluded",
                            Space.id == space_id if space_id else True,
                            func.lower(Space.name).contains(query, autoescape=True),
                        )
                    ),
                )
            )
            start = func.greatest(1, func.strpos(func.lower(Doc.library_text), query) - 100)
            preview = func.substr(Doc.library_text, start, 480)
        base = (
            select(
                Item.id.label("key"),
                func.count().over(partition_by=Item.kind).label("total"),
                func.row_number()
                .over(partition_by=Item.kind, order_by=(Item.updated_at.desc(), Item.id))
                .label("position"),
            )
            .join(Doc, Doc.item_id == Item.id)
            .where(*predicates)
            .subquery()
        )
        stmt = (
            select(Item, Doc.id, preview, base.c.total, Message.conversation_id)
            .join(Doc, Doc.item_id == Item.id)
            .join(base, base.c.key == Item.id)
            .outerjoin(Message, Item.message_id == Message.id)
            .where(
                base.c.position <= WINDOW,
                Doc.user_id == owner,
                Doc.status == "indexed",
                Doc.version == Item.version,
            )
            .order_by(Item.updated_at.desc(), Item.id)
        )
        docs = (await db.execute(stmt)).all()
        if docs:
            matches = defaultdict(list)
            ids = {row[0].id for row in docs}
            memberships = await db.execute(
                select(Link, Space)
                .join(Space, Space.id == Link.space_id)
                .where(
                    Link.item_id.in_(ids),
                    Space.user_id == owner,
                    Link.decision != "excluded",
                    Space.id == space_id if space_id else True,
                )
                .order_by(Space.name)
            )
            for link, space in memberships:
                matches[link.item_id].append(space_topic(space, link.decision))
            doc_ids = {row[1]: str(row[0].id) for row in docs}
            chunks = await db.execute(
                select(Chunk.document_id, Chunk.local_embedding).where(
                    Chunk.document_id.in_(doc_ids),
                    Chunk.chunk_index == 0,
                    Chunk.local_embedding.is_not(None),
                )
            )
            for doc_id, vector in chunks:
                vectors[doc_ids[doc_id]] = vector
            for item, _, body, count, cid in docs:
                counts[item.kind] = count
                key = str(item.id)
                terms = matches[item.id]
                groups[key] = {t["space_id"] for t in terms}
                terms.extend(topic(t, "tag", "资料标签") for t in item.tags if not sensitive(t))
                # A quoted question/answer is an excerpt, never an authoritative decision.
                content = (body or "").strip()
                redacted = sensitive(content)
                if item.kind == "document" and not redacted:
                    terms.extend(attributes(content))
                if redacted:
                    vectors.pop(key, None)
                sources.append(
                    {
                        "id": key,
                        "kind": item.kind,
                        "title": item.title,
                        "preview": "" if redacted else content,
                        "updated_at": item.updated_at,
                        "message_id": item.message_id,
                        "conversation_id": cid,
                        "links": unique_topics(terms),
                        "revision": item.version,
                    }
                )
    sources.sort(key=lambda row: row["updated_at"], reverse=True)
    return {
        "sources": sources,
        "counts": counts,
        "window": WINDOW,
        "memory_enabled": active,
        "similar": semantic_edges(vectors, groups),
        "limited": sum(counts.values()) > len(sources),
    }
