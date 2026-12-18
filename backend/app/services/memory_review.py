"""Owner-only projection, corrections, forgetting, and opt-in historical review."""

from dataclasses import replace
import re
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Conversation, MemoryFact as Fact, Message, MemorySpace
from app.services import local_encoder
from app.services.library import owned, require_spaces
from app.services.memory_extract import Candidate, LABELS, digest, extract, project_name, sensitive
from app.services.memory_facts import Classifier, enabled, newer_than, permitted, persist, proposals
from app.workspace_schemas import MemoryScope


def view(fact: Fact, conversation_id: UUID) -> dict:
    return {
        "id": fact.id,
        "space_id": fact.space_id,
        "category": fact.category,
        "label": LABELS.get(fact.category, "记忆"),
        "subject": fact.subject,
        "assignment": fact.assignment,
        "content": fact.content,
        "quote": fact.quote,
        "message_id": fact.message_id,
        "conversation_id": conversation_id,
        "revision": fact.revision,
        "recorded_at": fact.recorded_at,
        "retired_at": fact.retired_at,
        "updated_at": fact.updated_at,
    }


async def page(
    db: AsyncSession,
    user_id: UUID,
    *,
    q: str,
    space_id: UUID | None,
    unfiled: bool,
    history: bool,
    offset: int,
    limit: int,
    focus: UUID | None,
):
    stmt = (
        select(Fact, Message.conversation_id)
        .join(Message, Message.id == Fact.message_id)
        .where(Fact.user_id == user_id)
    )
    if space_id:
        await require_spaces(db, user_id, [space_id])
        stmt = stmt.where(Fact.space_id == space_id)
    if unfiled:
        stmt = stmt.where(Fact.space_id.is_(None))
    if focus:
        target = await owned(db, Fact, user_id, focus)
        stmt = stmt.where(Fact.space_id == target.space_id, Fact.slot == target.slot)
    elif not history:
        stmt = stmt.where(Fact.retired_at.is_(None))
    if needle := q.strip().lower():
        stmt = stmt.where(
            or_(
                func.lower(Fact.content).contains(needle, autoescape=True),
                func.lower(Fact.subject).contains(needle, autoescape=True),
                Fact.category.in_([k for k, v in LABELS.items() if needle in v]),
            )
        )
    total = await db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = await db.execute(
        stmt.order_by(Fact.recorded_at.desc(), Fact.id).offset(offset).limit(limit)
    )
    return {"items": [view(fact, cid) for fact, cid in rows], "total": total}


async def checked(db: AsyncSession, user_id: UUID, fact_id: UUID, revision: int):
    fact = await owned(db, Fact, user_id, fact_id)
    if fact.revision != revision:
        raise HTTPException(409, "这条记忆已经修改，请刷新后重试")
    return fact


def _parsed(content: str, category: str) -> Candidate | None:
    # Candidate.content prefixes an inherited subject on a separate clause.
    prefix = re.fullmatch(r"([\w·-]{1,32}) · (.+)", content)
    items = [i for i in extract(prefix[2] if prefix else content) if i.category == category]
    if len(items) != 1:
        return None
    item = items[0]
    if prefix and not item.subject:
        return replace(item, subject=project_name(prefix[1]) or prefix[1])
    return item


def _correction(fact: Fact, source: str, content: str) -> Candidate:
    edited = _parsed(content, fact.category)
    if edited and edited.subject:
        return edited
    # A shortened edit, e.g. just a person's name, keeps the latest subject
    # and role. The source quote stays immutable, even across repeated moves.
    previous = _parsed(fact.content, fact.category) or next(
        (i for i in extract(source) if i.quote == fact.quote and i.category == fact.category),
        None,
    )
    topic = (edited.topic if edited else "") or (previous.topic if previous else "")
    return Candidate(
        fact.category, fact.subject, fact.quote, edited.value if edited else content, topic
    )


async def correct(db: AsyncSession, user_id: UUID, fact_id: UUID, update):
    fact = await checked(db, user_id, fact_id, update.revision)
    if fact.retired_at:
        raise HTTPException(409, "这条记忆已被更新，请修改当前记录")
    if sensitive(update.content):
        raise HTTPException(422, "请不要在记忆里保存敏感信息或系统指令")
    source = await db.get(Message, fact.message_id)
    candidate = _correction(fact, source.content, update.content)
    space_id = update.space_id if "space_id" in update.model_fields_set else fact.space_id
    space = await owned(db, MemorySpace, user_id, space_id) if space_id else None
    slot = candidate.slot(space_name=space.name if space else "")
    fingerprint = digest(slot, candidate.value)
    # Match both uniqueness constraints before changing a fact or embedding.
    conflict = await db.scalar(
        select(Fact.id).where(
            Fact.user_id == user_id,
            Fact.id != fact.id,
            or_(
                (Fact.space_id == space_id) & (Fact.slot == slot) & Fact.retired_at.is_(None),
                (Fact.message_id == fact.message_id) & (Fact.fingerprint == fingerprint),
            ),
        )
    )
    if conflict:
        raise HTTPException(409, "目标空间或原消息已有同一事项，请先核对已有记忆")
    if fact.space_id != space_id:
        fact.space_id, fact.assignment = space_id, "manual"
    if fact.content != update.content:
        fact.embedding = await local_encoder.one(update.content)
        fact.content = update.content
    fact.subject, fact.slot, fact.fingerprint = candidate.subject, slot, fingerprint
    fact.revision += 1
    await db.flush()
    return view(fact, source.conversation_id)


async def forget(db: AsyncSession, user_id: UUID, fact_id: UUID, revision: int):
    fact = await checked(db, user_id, fact_id, revision)
    source = await db.get(Message, fact.message_id)
    if source:
        # A non-reversible marker prevents the next explicit review from
        # resurrecting forgotten evidence. Never copy its value to the marker.
        excluded = set((source.metadata_ or {}).get("memory_excluded", []))
        excluded.update(i.fingerprint for i in extract(source.content) if i.quote == fact.quote)
        source.metadata_ = {**(source.metadata_ or {}), "memory_excluded": sorted(excluded)}
    await db.delete(fact)


def review_scope(message: Message, conversation: Conversation) -> MemoryScope | None:
    meta = message.metadata_ or {}
    snapshot = meta.get("workspace") or {}
    if (
        meta.get("agent_task_id")
        or snapshot.get("auto_memory") is False
        or conversation.metadata_.get("import_digest")
        or conversation.fork_from
    ):
        return None
    try:
        original = (snapshot.get("options") or {}).get("scope")
        bound = conversation.memory_scope
        scope = MemoryScope.model_validate(original or bound or {})
        if bound and scope != MemoryScope.model_validate(bound):
            return None
    except ValueError:
        return None
    return scope if permitted(scope, write=True) else None


async def review(db: AsyncSession, user_id: UUID, selected: set[str] | None = None):
    """Preview recent messages, and recompute under the writer lock when applying."""
    if not await enabled(db, user_id):
        raise HTTPException(409, "长期记忆已暂停")
    rows = (
        await db.execute(
            select(Message, Conversation)
            .join(Conversation, Conversation.id == Message.conversation_id)
            .where(
                Conversation.user_id == user_id,
                Message.role == "user",
                func.length(Message.content).between(1, 1600),
            )
            .order_by(Message.created_at.desc(), Message.id.desc())
            .limit(100)
        )
    ).all()
    classifier = await Classifier.owned(db, user_id)
    found = {}
    seen = set()
    reviewed = 0
    candidates = []
    for message, chat in rows:
        scope = review_scope(message, chat)
        if not scope or any(sid not in classifier.by_id for sid in scope.space_ids):
            continue
        reviewed += 1
        items = extract(message.content)
        if not items:
            continue
        for proposal in await proposals(classifier, message, scope, items):
            identity = (proposal.slot, proposal.assignment.space_id)
            if identity in seen:
                continue
            seen.add(identity)
            candidates.append(proposal)
    slots = {p.slot for p in candidates}
    messages = {p.message.id for p in candidates}
    existing = await db.scalars(
        select(Fact).where(
            Fact.user_id == user_id,
            or_(Fact.message_id.in_(messages), Fact.slot.in_(slots) & Fact.retired_at.is_(None)),
        )
    )
    active, captured = {}, set()
    for fact in existing:
        if not fact.retired_at:
            active[fact.slot, fact.space_id] = fact
        captured.add((fact.message_id, fact.quote))
    items = []
    for p in candidates:
        if (p.message.id, p.item.quote) in captured:
            continue
        current = active.get((p.slot, p.assignment.space_id))
        if current and (
            p.fingerprint == current.fingerprint or newer_than(current, p.message.created_at)
        ):
            continue
        key = digest(
            p.key, str(current.id) if current else "", str(current.revision) if current else ""
        )
        found[key] = p
        items.append(
            {
                "key": key,
                "message_id": p.message.id,
                "conversation_id": p.message.conversation_id,
                "recorded_at": p.message.created_at,
                "space_id": p.assignment.space_id,
                "content": p.item.content,
                "label": LABELS[p.item.category],
                "replaces": current.content if current else None,
            }
        )
        if len(items) == 40:
            break
    if selected is None:
        return {"items": items, "scanned": reviewed}
    if not selected.issubset(found):
        raise HTTPException(409, "候选记忆已发生变化，请重新预览")
    saved = []
    for key in selected:
        if receipt := await persist(db, user_id, found[key]):
            saved.append(receipt)
    return {"saved": saved}
