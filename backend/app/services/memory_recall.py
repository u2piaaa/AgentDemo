"""Scoped, time-aware selection of user evidence for the existing citation channel."""

from dataclasses import dataclass, replace
from datetime import UTC, datetime
import re
from uuid import UUID

from sqlalchemy import case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import MemoryFact as Fact, MemorySpace, Message, SpaceLink
from app.services import memory_facts
from app.services.graph_intent import recognize
from app.services.memory_extract import (
    LABELS,
    extract,
    normalize,
    preference_topic,
    sensitive,
)
from app.services.memory_query import (
    NOISE,
    actor,
    intents,
    project_names,
    quoted_subject,
    timeline,
    attribute_matches,
)
from app.services.identifier_matching import identifier_match, identifiers
from app.services.rag import Citation, RagService
from app.workspace_schemas import MemoryScope


@dataclass
class Match:
    fact: Fact
    conversation_id: UUID
    space_name: str | None
    score: float
    similarity: float

    def citation(self):
        f = self.fact
        label = LABELS.get(f.category, "记忆")
        subject = self.space_name or f.subject
        state = "历史" if f.retired_at else "当前"
        title = " · ".join(t for t in (subject, label, state) if t)
        return Citation(
            document_id=str(f.id),
            title=title,
            source_type="memory",
            chunk_index=0,
            content=f.content,
            source_uri=None,
            score=round(self.score, 4),
            retrieval_method="memory",
            evidence={
                "memory_id": str(f.id),
                "category": f.category,
                "revision": f.revision,
                "conversation_id": str(self.conversation_id),
                "source_message_id": str(f.message_id),
                "space_id": str(f.space_id) if f.space_id else None,
                "recorded_at": f.recorded_at.isoformat(),
                "retired_at": f.retired_at.isoformat() if f.retired_at else None,
                "local_score": round(self.similarity, 4),
            },
        )


async def from_person(
    db: AsyncSession,
    user_id: UUID,
    scope: MemoryScope,
    person: str,
    keys: set[str],
    limit: int,
) -> list[Citation]:
    """Follow a supported person → project → attribute path with both citations.

    A guessed semantic neighbour is never used to infer project membership.
    An unlabelled fact in universal scope cannot connect two unrelated records.
    """
    base = memory_facts.visible(
        select(Fact, Message.conversation_id, MemorySpace.name)
        .join(Message, Message.id == Fact.message_id)
        .outerjoin(MemorySpace, MemorySpace.id == Fact.space_id)
        .where(Fact.retired_at.is_(None), Fact.assignment != "semantic"),
        user_id,
        scope,
    )
    edges = await db.execute(
        base.where(
            Fact.category.in_(("owner", "contact")),
            func.lower(Fact.content).contains(person.lower(), autoescape=True),
        )
        .order_by(Fact.recorded_at.desc())
        .limit(24)
    )
    targets = keys - {"owner", "contact"}
    path = []
    for fact, cid, name in edges:
        if not (fact.space_id or fact.subject):
            continue
        if not any(
            item.category == fact.category and normalize(item.value) == normalize(person)
            for item in extract(fact.content)
        ):
            continue
        path.append(Match(fact, cid, name, 2, 0).citation())
        if targets and len(path) < limit:
            subjects = {fact.subject}
            if name and (
                not fact.subject or normalize(name).removesuffix("项目") == normalize(fact.subject)
            ):
                subjects.update(["", name, name.removesuffix("项目")])
            found = await db.execute(
                base.where(
                    Fact.category.in_(targets),
                    Fact.space_id == fact.space_id,
                    Fact.subject.in_(subjects),
                )
                .order_by(Fact.recorded_at.desc())
                .limit(limit - len(path))
            )
            for linked, origin, project in found:
                hit = Match(linked, origin, project, 1.5, 0).citation()
                path.append(replace(hit, evidence={**hit.evidence, "via_memory_id": str(fact.id)}))
        if len(path) >= limit:
            break
    return path


async def recall(
    db: AsyncSession,
    owner: UUID,
    scope: MemoryScope,
    query: str,
    vector: list[float] | None,
    limit: int = 4,
) -> list[Citation]:
    if (
        not memory_facts.permitted(scope)
        or sensitive(query)
        or not await memory_facts.enabled(db, owner)
    ):
        return []
    history = timeline(query)
    keys = intents(query)
    if person := actor(query):
        # A historical join requires overlapping validity intervals.
        if history != "current":
            return []
        return await from_person(db, owner, scope, person, keys, limit)
    projects = project_names(query)
    quote = quoted_subject(query)
    normalized = normalize(query)
    topic = preference_topic(query)
    terms = [t for t in RagService._keyword_terms(query) if t not in NOISE]
    codes = identifiers(query)
    broad = bool(
        re.search(
            r"记住了什么|关于我.{0,3}知道|有哪些记忆|你记得什么|记得哪些|what do you remember",
            query,
            re.I,
        )
    )
    field = func.lower(Fact.content)
    lexical = [field.contains(t, autoescape=True) for t in terms]
    focus = (Fact.subject != "") & (func.strpos(normalized, func.lower(Fact.subject)) > 0)
    space_named = func.strpos(normalized, func.lower(MemorySpace.name)) > 0
    filters = [*lexical, focus, space_named]
    ordering = [case((focus | space_named, 1), else_=0).desc()]
    if quote:
        filters.append(field.contains(quote, autoescape=True))
    if keys:
        filters.append(Fact.category.in_(keys))
        ordering.append(case((Fact.category.in_(keys), 1), else_=0).desc())
    columns = [Fact, Message.conversation_id, MemorySpace.name]
    if vector:
        distance = Fact.embedding.cosine_distance(vector).label("distance")
        columns.append(distance)
        filters.append(distance <= 0.49)
        ordering.append(distance.asc().nulls_last())
    elif lexical:
        ordering.append(sum(case((e, 1), else_=0) for e in lexical).desc())
    stmt = (
        select(*columns)
        .join(Message, Message.id == Fact.message_id)
        .outerjoin(MemorySpace, MemorySpace.id == Fact.space_id)
    )
    stmt = memory_facts.visible(stmt, owner, scope)
    if codes:
        stmt = stmt.where(identifier_match(codes, Fact.content))
    if history == "current":
        stmt = stmt.where(Fact.retired_at.is_(None))
    elif history == "previous":
        stmt = stmt.where(Fact.retired_at.is_not(None))
    if not broad:
        stmt = stmt.where(or_(*filters))
    if history == "first":
        ordering.insert(0, Fact.recorded_at.asc())
    rows = await db.execute(stmt.order_by(*ordering, Fact.recorded_at.desc(), Fact.id).limit(96))
    hits = []
    named_hits = []
    now = datetime.now(UTC)
    for row in rows:
        f, cid, space_name = row[:3]
        dense = max(0, 1 - row[3]) if vector and row[3] is not None else 0
        name = normalize(f.subject)
        space = normalize(space_name or "")
        text = normalize(f.content)
        if (
            quote
            and quote not in text
            and quote not in (space, name, normalize(LABELS.get(f.category, "")))
        ):
            continue
        subjects = {n.removesuffix("项目") for n in (name, space) if n}
        explicit = any(subject and subject in normalized for subject in subjects)
        if projects and not projects.intersection(subjects):
            if subjects or not any(p in text for p in projects):
                continue
        relevant = f.category in keys
        matched = {term for term in terms if term in f.content.casefold()}
        topical = topic and topic == preference_topic(f.content)
        if f.category == "preference" and topic and not topical:
            continue
        if (
            keys
            and not relevant
            and not codes
            and (
                f.category not in {"note", "decision", "project"}
                or not attribute_matches(keys, f.content)
            )
        ):
            continue
        # A shared project name alone is not evidence of an unrelated attribute.
        anchor = bool(explicit and not keys or codes or topical or quote)
        strong = any(len(t) >= 3 for t in matched) or len(matched) > 1
        named_attribute = relevant and (
            explicit
            or scope.mode == "spaces"
            or not (name or space)
            or f.category in {"location", "name", "pet", "occupation"}
            or bool(matched)
        )
        if not (
            broad
            or anchor
            or named_attribute
            or strong
            or dense >= 0.53
            or (matched and dense >= 0.44)
        ):
            continue
        age = max(0, (now - f.recorded_at).days)
        strength = (
            1.5 * explicit
            + relevant
            + 0.8 * bool(topical)
            + 0.22 * min(3, len(matched))
            + dense
            + 0.12 / (1 + age / 60)
        )
        hit = Match(f, cid, space_name, strength, dense)
        hits.append(hit)
        if explicit:
            named_hits.append(hit)
    if named_hits and not projects and not broad:
        hits = named_hits
    if history in {"previous", "first"}:
        # Relevant slots first, then select their actual temporal boundaries.
        grouped: dict[tuple, Match] = {}
        for hit in sorted(hits, key=lambda h: h.fact.recorded_at, reverse=history == "previous"):
            grouped.setdefault((hit.fact.space_id, hit.fact.slot), hit)
        hits = list(grouped.values())
    hits.sort(key=lambda h: (h.score, h.fact.recorded_at), reverse=True)
    hits = hits[:limit]
    if history == "timeline":
        hits.sort(key=lambda h: h.fact.recorded_at)
    return [hit.citation() for hit in hits]


async def supporting_documents(
    db: AsyncSession,
    owner: UUID,
    scope: MemoryScope,
    query: str,
    documents: list[Citation],
    facts: list[Citation],
) -> list[Citation]:
    """Keep attached evidence and avoid filling a targeted answer with nearby topics."""
    if not documents:
        return []
    names, person, keys = project_names(query), actor(query), intents(query)
    relation = recognize(query) if "owner" in keys else None
    dependency = (
        relation.start.removeprefix("group:") if relation and relation.first == ("依赖",) else ""
    )
    quote = quoted_subject(query)
    if quote:
        names.add(quote)
    if not (names or person or facts or timeline(query) != "current"):
        return documents

    # A library item's explicit membership may name the requested project even
    # if its excerpt only says "budget". Never inspect other spaces for hints.
    items = {UUID(item) for doc in documents if (item := (doc.evidence or {}).get("item_id"))}
    linked = set()
    if names and items:
        stmt = (
            select(SpaceLink.item_id, MemorySpace.name)
            .join(MemorySpace, MemorySpace.id == SpaceLink.space_id)
            .where(
                SpaceLink.item_id.in_(items),
                SpaceLink.decision != "excluded",
                MemorySpace.user_id == owner,
            )
        )
        if scope.mode == "spaces":
            stmt = stmt.where(MemorySpace.id.in_(scope.space_ids))
        linked = {
            str(item)
            for item, name in await db.execute(stmt)
            if normalize(name).removesuffix("项目") in names
        }

    def supports(doc: Citation) -> bool:
        evidence = doc.evidence or {}
        if evidence.get("attachment"):
            return True
        text = doc.title + "\n" + doc.content
        if dependency and normalize(dependency) in normalize(doc.content) and re.search(
            r"依赖|\bdepends on\b", doc.content, re.I
        ):
            # The original service and its dependency can be relevant even
            # before an owner has been identified, including with graph off.
            return True
        if person and normalize(person) not in normalize(text):
            return False
        if names and evidence.get("item_id") not in linked:
            if not any(name in normalize(text) for name in names):
                return False
        if (
            facts
            and keys == {"preference"}
            and not re.search(r"喜[爱欢]|偏好|习惯|讨厌|我(?:想|要|不)|prefer|like", text, re.I)
        ):
            return False
        return attribute_matches(keys, text)

    return [d for d in documents if supports(d)]
