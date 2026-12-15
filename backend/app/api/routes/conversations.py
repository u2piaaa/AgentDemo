from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sse_starlette.sse import EventSourceResponse

from app.api.routes.auth import CurrentUser
from app.agent.runtime import AgentRuntime
from app.db.database import get_session
from app.models.conversation import Conversation, MemorySummary, Message
from app.models.knowledge import KnowledgeChunk, KnowledgeDocument
from app.models.base import utc_now
from app.models.task_schedule import TaskSchedule
from app.models.task import Task, TASK_STATUS_QUEUED, TASK_STATUS_RUNNING, TASK_STATUS_CANCELLED
from app.models.tool import ToolCall
from app.services.tool_approvals import ToolApprovalStore
from app.core.config import get_settings
from app.services.workspace_turn import bind_scope, resolve_turn
from app.workspace_schemas import WorkspaceOptions
from app.schemas import (
    ChatRequest,
    ConversationCreate,
    ConversationRead,
    ConversationUpdate,
    MessageRead,
    ToolConfirmationRequest,
    ToolApprovalCancellation,
)

router = APIRouter(prefix="/conversations", tags=["conversations"])


@router.get("", response_model=list[ConversationRead])
async def list_conversations(
    current_user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> list[Conversation]:
    result = await session.execute(
        select(Conversation)
        .where(Conversation.user_id == current_user.id)
        .where(Conversation.metadata_["import_digest"].astext.is_(None))
        .order_by(Conversation.updated_at.desc())
    )
    return list(result.scalars().all())


@router.post("", response_model=ConversationRead)
async def create_conversation(
    payload: ConversationCreate,
    current_user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> Conversation:
    conversation = Conversation(title=payload.title, user_id=current_user.id)
    session.add(conversation)
    if payload.workspace:
        turn = await resolve_turn(session, current_user.id, get_settings(), payload.workspace)
        await session.flush()
        await bind_scope(session, conversation, turn)
    await session.commit()
    await session.refresh(conversation)
    return conversation


@router.patch("/{conversation_id}", response_model=ConversationRead)
async def update_conversation(
    conversation_id: UUID,
    payload: ConversationUpdate,
    current_user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> Conversation:
    conversation = await get_owned_conversation(session, conversation_id, current_user.id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    conversation.title = payload.title.strip()
    await session.commit()
    await session.refresh(conversation)
    return conversation


@router.delete("/{conversation_id}", status_code=204)
async def delete_conversation(
    conversation_id: UUID,
    current_user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> None:
    conversation = await get_owned_conversation(session, conversation_id, current_user.id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    await cleanup_conversation_records(session, conversation_id)
    await session.delete(conversation)
    await session.commit()


@router.get("/{conversation_id}/messages", response_model=list[MessageRead])
async def list_messages(
    conversation_id: UUID,
    current_user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> list[Message]:
    conversation = await get_owned_conversation(session, conversation_id, current_user.id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    result = await session.execute(
        select(Message)
        .where(Message.conversation_id == conversation_id)
        .order_by(Message.created_at.asc(), Message.id.asc())
    )
    return list(result.scalars().all())


@router.post("/chat/stream")
async def chat_stream(
    payload: ChatRequest,
    request: Request,
    current_user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> EventSourceResponse:
    conversation = None
    if payload.conversation_id is not None:
        conversation = await get_owned_conversation(session, payload.conversation_id, current_user.id)
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")

        if (getattr(conversation, "metadata_", None) or {}).get("import_digest"):
            raise HTTPException(409, "请先从归档记录开启独立对话")

    runtime = AgentRuntime(
        session=session,
        plugin_registry=request.app.state.tool_registry,
        user_id=current_user.id,
    )
    if payload.workspace is not None or (
        payload.conversation_id and getattr(conversation, "memory_scope", None)
    ):
        if payload.conversation_id:
            conversation = await session.scalar(
                select(Conversation).where(Conversation.id == payload.conversation_id,
                                           Conversation.user_id == current_user.id)
                .with_for_update().execution_options(populate_existing=True)
            )
            if conversation is None:
                raise HTTPException(404, "Conversation not found")
        options = payload.workspace or WorkspaceOptions.model_validate(
            conversation.last_workspace or {"scope": conversation.memory_scope}
        )
        await runtime.prepare_workspace(options, prompt=payload.message)
        if payload.conversation_id:
            await bind_scope(session, conversation, runtime.turn)
    return EventSourceResponse(runtime.stream(payload))


@router.post("/chat/confirm/stream")
async def confirm_tool_stream(
    payload: ToolConfirmationRequest,
    request: Request,
    current_user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> EventSourceResponse:
    conversation = await get_owned_conversation(session, payload.conversation_id, current_user.id)
    if conversation is None:
        raise HTTPException(status_code=404, detail="Conversation not found")

    runtime = AgentRuntime(
        session=session,
        plugin_registry=request.app.state.tool_registry,
        user_id=current_user.id,
    )
    approval = await runtime.approvals.claim(current_user.id, payload)
    return EventSourceResponse(runtime.stream_confirmed_tool(payload, approval=approval))


@router.post("/chat/confirm/cancel")
async def cancel_tool_approval(
    payload: ToolApprovalCancellation,
    current_user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> dict[str, str]:
    await ToolApprovalStore(session).cancel(
        current_user.id, payload.conversation_id, payload.approval_id,
    )
    return {"status": "cancelled"}


async def get_owned_conversation(
    session: AsyncSession, conversation_id: UUID, user_id: UUID
) -> Conversation | None:
    result = await session.execute(
        select(Conversation).where(
            Conversation.id == conversation_id,
            Conversation.user_id == user_id,
        )
    )
    return result.scalar_one_or_none()


async def cleanup_conversation_records(session: AsyncSession, conversation_id: UUID) -> None:
    document_ids = select(KnowledgeDocument.id).where(KnowledgeDocument.conversation_id == conversation_id)
    # Prevent a deleted project schedule or queued prompt from starting a new unrestricted chat.
    # Existing tool and task audit rows survive. Clearing the lease also fences active workers.
    await session.execute(delete(TaskSchedule).where(TaskSchedule.conversation_id == conversation_id))
    await session.execute(
        update(Task)
        .where(
            Task.conversation_id == conversation_id,
            Task.status.in_([TASK_STATUS_QUEUED, TASK_STATUS_RUNNING]),
        )
        .values(
            status=TASK_STATUS_CANCELLED, finished_at=utc_now(), run_token=None,
            lease_expires_at=None, next_attempt_at=None, error="关联对话已删除，任务已停止",
        )
    )
    await session.execute(
        update(Task).where(Task.conversation_id == conversation_id).values(conversation_id=None)
    )
    await session.execute(
        update(ToolCall).where(ToolCall.conversation_id == conversation_id).values(conversation_id=None)
    )
    await session.execute(delete(KnowledgeChunk).where(KnowledgeChunk.document_id.in_(document_ids)))
    await session.execute(delete(KnowledgeDocument).where(KnowledgeDocument.conversation_id == conversation_id))
    await session.execute(delete(MemorySummary).where(MemorySummary.conversation_id == conversation_id))
    await session.execute(delete(Message).where(Message.conversation_id == conversation_id))
