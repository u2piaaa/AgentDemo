"""Turn a supported user assertion into one account-owned, sourced fact."""

from dataclasses import dataclass
from datetime import datetime
from math import fsum
from uuid import UUID

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Conversation, MemoryFact, MemorySpace, Message, WorkspacePreference
from app.services import local_encoder
from app.services.library import lock_workspace
from app.services.memory_extract import Candidate, LABELS, digest, extract, normalize
from app.workspace_schemas import MemoryScope


def permitted(scope: MemoryScope, *, write=False) -> bool:
    if scope.edition != "current":
        return False
    return scope.mode == "universal" or (
        scope.mode == "spaces" and (len(scope.space_ids) == 1 or not write)
    )


async def enabled(db: AsyncSession, user_id: UUID) -> bool:
    return (
        await db.scalar(
            select(WorkspacePreference.memory_enabled).where(WorkspacePreference.user_id == user_id)
        )
        is not False
    )


def visible(statement, user_id: UUID, scope: MemoryScope):
    if not permitted(scope):
        return statement.where(False)
    statement = statement.where(MemoryFact.user_id == user_id)
    if scope.mode == "spaces":
        statement = statement.where(MemoryFact.space_id.in_(scope.space_ids))
    return statement


@dataclass(frozen=True)
class Assignment:
    space: MemorySpace | None
    reason: str

    @property
    def space_id(self) -> UUID | None:
        return self.space.id if self.space else None


class Classifier:
    """Explicit scope wins, then unique named/keyword matches, then dense similarity."""

    def __init__(self, spaces: list[MemorySpace]):
        self.spaces = spaces
        self.by_id = {s.id: s for s in spaces}
        self.vectors = None

    @classmethod
    async def owned(cls, db: AsyncSession, user_id: UUID):
        return cls(
            list(
                await db.scalars(
                    select(MemorySpace)
                    .where(MemorySpace.user_id == user_id)
                    .order_by(MemorySpace.id)
                )
            )
        )

    async def assign(
        self,
        scope: MemoryScope,
        text: str,
        vector: list[float] | None,
        *,
        subject="",
    ) -> Assignment:
        if scope.mode == "spaces":
            chosen = self.by_id.get(scope.space_ids[0])
            if not chosen:
                raise HTTPException(409, "来源空间已删除")
            return Assignment(chosen, "selected")
        whole, focus = normalize(text), normalize(subject)
        if not self.spaces:
            return Assignment(None, "general")
        for reason in ("name", "keyword"):
            matches = []
            for space in self.spaces:
                if reason == "name":
                    name = normalize(space.name)
                    matched = bool(
                        (focus and name.removesuffix("项目") == focus)
                        or (len(name) >= 2 and name in whole)
                    )
                else:
                    matched = any(
                        len(k) >= 2 and k in whole for k in map(normalize, space.keywords)
                    )
                if matched:
                    matches.append(space)
            if len(matches) == 1:
                return Assignment(matches[0], reason)
            if matches:
                return Assignment(None, "ambiguous")
        # Do not guess a project from a short name or an ambiguous cluster.
        if vector and len(self.spaces) <= 100 and len(whole) >= 6:
            if self.vectors is None:
                self.vectors = await local_encoder.encode(
                    [
                        " ".join([s.name, s.description[:320], *s.keywords]).strip()
                        for s in self.spaces
                    ]
                )
            ranks = sorted(
                (
                    (fsum(a * b for a, b in zip(vector, other, strict=True)), idx)
                    for idx, other in enumerate(self.vectors)
                ),
                reverse=True,
            )
            if (
                ranks
                and ranks[0][0] >= 0.66
                and (len(ranks) == 1 or ranks[0][0] - ranks[1][0] >= 0.08)
            ):
                return Assignment(self.spaces[ranks[0][1]], "semantic")
        return Assignment(None, "general")


@dataclass
class Proposal:
    item: Candidate
    assignment: Assignment
    vector: list[float] | None
    message: Message

    @property
    def slot(self):
        space = self.assignment.space
        return self.item.slot(space_name=space.name if space else "")

    @property
    def fingerprint(self):
        return digest(self.slot, self.item.value)

    @property
    def key(self):
        return digest(str(self.message.id), self.fingerprint, str(self.assignment.space_id))


async def proposals(
    classifier: Classifier,
    message: Message,
    scope: MemoryScope,
    items: list[Candidate],
) -> list[Proposal]:
    if not items or not permitted(scope, write=True):
        return []
    vectors = await local_encoder.encode([i.content for i in items])
    choices = []
    for n, item in enumerate(items):
        vector = vectors[n] if vectors else None
        assignment = await classifier.assign(scope, item.content, vector, subject=item.subject)
        proposal = Proposal(item, assignment, vector, message)
        if item.fingerprint not in (message.metadata_ or {}).get("memory_excluded", []):
            choices.append(proposal)
    return choices


def newer_than(fact: MemoryFact, timestamp: datetime) -> bool:
    return (fact.updated_at if fact.revision > 1 else fact.recorded_at) >= timestamp


async def persist(db: AsyncSession, user_id: UUID, proposal: Proposal) -> dict | None:
    """Caller holds lock_workspace. Replayed or older evidence cannot replace newer corrections."""
    item, assignment, message = proposal.item, proposal.assignment, proposal.message
    same = await db.scalar(
        select(MemoryFact.id).where(
            MemoryFact.user_id == user_id,
            MemoryFact.message_id == message.id,
            MemoryFact.fingerprint == proposal.fingerprint,
        )
    )
    if same:
        return None
    current = await db.scalar(
        select(MemoryFact)
        .where(
            MemoryFact.user_id == user_id,
            MemoryFact.space_id == assignment.space_id,
            MemoryFact.slot == proposal.slot,
            MemoryFact.retired_at.is_(None),
        )
        .with_for_update()
    )
    if current:
        if current.fingerprint == proposal.fingerprint or newer_than(current, message.created_at):
            return None
        current.retired_at = message.created_at
        await db.flush()  # free the unique active slot before inserting its successor
    fact = MemoryFact(
        user_id=user_id,
        message_id=message.id,
        space_id=assignment.space_id,
        assignment=assignment.reason,
        recorded_at=message.created_at,
        category=item.category,
        subject=item.subject,
        slot=proposal.slot,
        fingerprint=proposal.fingerprint,
        content=item.content,
        quote=item.quote,
        embedding=proposal.vector,
    )
    db.add(fact)
    await db.flush()
    return {
        "id": str(fact.id),
        "label": LABELS[item.category],
        "action": "updated" if current else "added",
        "space_id": str(fact.space_id) if fact.space_id else None,
    }


async def capture(
    db: AsyncSession,
    user_id: UUID,
    conversation_id: UUID,
    message_id: UUID,
    scope: MemoryScope,
) -> list[dict]:
    if not permitted(scope, write=True):
        return []
    await lock_workspace(db, user_id)
    if not await enabled(db, user_id):
        return []
    source = await db.scalar(
        select(Message)
        .join(Conversation)
        .where(
            Message.id == message_id,
            Message.conversation_id == conversation_id,
            Message.role == "user",
            Conversation.user_id == user_id,
        )
    )
    if not source or (source.metadata_ or {}).get("agent_task_id"):
        return []
    items = extract(source.content)
    if not items:
        return []
    classifier = await Classifier.owned(db, user_id)
    saved = []
    for proposal in await proposals(classifier, source, scope, items):
        if receipt := await persist(db, user_id, proposal):
            saved.append(receipt)
    return saved
