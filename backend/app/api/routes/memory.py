from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException
from pydantic import AwareDatetime, Field
from sqlalchemy import Select, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.agent.response_policy import PROTOCOL_TAG_RE
from app.api.routes.auth import CurrentUser
from app.db.database import get_session
from app.models.conversation import Conversation, MemorySummary
from app.schemas import MemorySummaryRead
from app.workspace_schemas import StrictInput

router = APIRouter(prefix="/memory", tags=["memory"])


@router.get("/summaries", response_model=list[MemorySummaryRead])
async def list_memory_summaries(
    current_user: CurrentUser,
    conversation_id: UUID | None = None,
    include_disabled: bool = False,
    session: AsyncSession = Depends(get_session),
) -> list[MemorySummary]:
    result = await session.execute(
        _owned_memory_statement(
            user_id=current_user.id,
            conversation_id=conversation_id,
            include_disabled=include_disabled,
        )
    )
    return list(result.scalars().all())


@router.get("/summaries/{summary_id}", response_model=MemorySummaryRead)
async def get_memory_summary(
    summary_id: UUID,
    current_user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> MemorySummary:
    summary = await _get_owned_memory_summary(session, summary_id, current_user.id)
    if summary is None:
        raise HTTPException(status_code=404, detail="Memory summary not found")
    return summary


class SummaryCorrection(StrictInput):
    summary: str = Field(min_length=1, max_length=8000)
    expected_updated_at: AwareDatetime


async def _for_change(session, summary_id, user_id, expected_updated_at):
    result = await session.execute(
        _owned_memory_statement(user_id, summary_id=summary_id, include_disabled=True)
        .with_for_update(of=MemorySummary)
        .execution_options(populate_existing=True)
    )
    row = result.scalar_one_or_none()
    if not row:
        raise HTTPException(404, "找不到这条摘要")
    if expected_updated_at is not None and row.updated_at != expected_updated_at:
        raise HTTPException(409, "摘要已更新，请重新加载并核对")
    return row


@router.patch("/summaries/{summary_id}", response_model=MemorySummaryRead)
async def correct_summary(
    summary_id: UUID,
    payload: SummaryCorrection,
    current_user: CurrentUser,
    session: AsyncSession = Depends(get_session),
):
    text = payload.summary.strip()
    if not text or PROTOCOL_TAG_RE.search(text):
        raise HTTPException(422, "请输入不含内部工具标记的有效摘要")
    row = await _for_change(session, summary_id, current_user.id, payload.expected_updated_at)
    if row.valid_to is not None:
        raise HTTPException(409, "此摘要已停用")
    row.summary = text
    await session.commit()
    await session.refresh(row)
    return row


@router.post("/summaries/{summary_id}/disable", response_model=MemorySummaryRead)
async def disable_memory_summary(
    summary_id: UUID,
    current_user: CurrentUser,
    session: AsyncSession = Depends(get_session),
    expected_updated_at: datetime | None = None,
) -> MemorySummary:
    summary = await _for_change(session, summary_id, current_user.id, expected_updated_at)
    if summary.valid_to is None:
        summary.valid_to = datetime.now(UTC)
    await session.commit()
    await session.refresh(summary)
    return summary


@router.delete("/summaries/{summary_id}", status_code=204)
async def delete_memory_summary(
    summary_id: UUID,
    current_user: CurrentUser,
    session: AsyncSession = Depends(get_session),
    expected_updated_at: datetime | None = None,
) -> None:
    summary = await _get_owned_memory_summary(session, summary_id, current_user.id)
    if summary is None:
        raise HTTPException(status_code=404, detail="Memory summary not found")
    # Lock in the same order as compaction (conversation, then summary). A
    # legacy summary has no cursor: persist a forget boundary before deleting it.
    conversation = (
        await session.execute(
            select(Conversation)
            .where(
                Conversation.id == summary.conversation_id, Conversation.user_id == current_user.id
            )
            .with_for_update()
            .execution_options(populate_existing=True)
        )
    ).scalar_one_or_none()
    summary = await _for_change(session, summary_id, current_user.id, expected_updated_at)
    if conversation is not None and not (conversation.metadata_ or {}).get("memory_cursor"):
        conversation.metadata_ = {
            **(conversation.metadata_ or {}),
            "memory_cursor": {"after_time": datetime.now(UTC).isoformat()},
        }
    await session.delete(summary)
    await session.commit()


async def _get_owned_memory_summary(
    session: AsyncSession,
    summary_id: UUID,
    user_id: UUID,
) -> MemorySummary | None:
    result = await session.execute(
        _owned_memory_statement(user_id=user_id, summary_id=summary_id, include_disabled=True)
    )
    return result.scalar_one_or_none()


def _owned_memory_statement(
    user_id: UUID,
    summary_id: UUID | None = None,
    conversation_id: UUID | None = None,
    include_disabled: bool = False,
) -> Select[tuple[MemorySummary]]:
    statement = (
        select(MemorySummary)
        .join(Conversation, Conversation.id == MemorySummary.conversation_id)
        .where(Conversation.user_id == user_id)
        .order_by(MemorySummary.updated_at.desc(), MemorySummary.created_at.desc())
    )
    if summary_id is not None:
        statement = statement.where(MemorySummary.id == summary_id)
    if conversation_id is not None:
        statement = statement.where(MemorySummary.conversation_id == conversation_id)
    if not include_disabled:
        statement = statement.where(MemorySummary.valid_to.is_(None))
    return statement
