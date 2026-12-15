from datetime import UTC, datetime
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routes.auth import CurrentUser
from app.api.routes.tasks import _agent_task_name
from app.services.conversation_access import get_owned_conversation
from app.core.config import get_settings
from app.db.database import get_session
from app.models.task import Task
from app.models.task_schedule import TaskSchedule
from app.schemas import TaskRead, TaskScheduleCreate, TaskScheduleRead, TaskScheduleUpdate
from app.services.workspace_turn import task_workspace
from app.services.task_schedules import active_schedule_task, build_scheduled_task, initial_next_run

router = APIRouter(prefix="/task-schedules", tags=["task-schedules"])


@router.get("", response_model=list[TaskScheduleRead])
async def list_task_schedules(
    current_user: CurrentUser,
    conversation_id: UUID | None = Query(default=None),
    session: AsyncSession = Depends(get_session),
) -> list[TaskSchedule]:
    statement = select(TaskSchedule).where(TaskSchedule.user_id == current_user.id)
    if conversation_id is not None:
        conversation = await get_owned_conversation(session, conversation_id, current_user.id)
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
        statement = statement.where(TaskSchedule.conversation_id == conversation_id)
    result = await session.execute(statement.order_by(TaskSchedule.created_at.desc()))
    return list(result.scalars().all())


@router.post("", response_model=TaskScheduleRead, status_code=201)
async def create_task_schedule(
    payload: TaskScheduleCreate,
    current_user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> TaskSchedule:
    if payload.conversation_id is not None:
        conversation = await get_owned_conversation(
            session, payload.conversation_id, current_user.id, lock=True,
        )
        if conversation is None:
            raise HTTPException(status_code=404, detail="Conversation not found")
    prompt = payload.prompt.strip()
    interval_seconds = payload.interval_minutes * 60 if payload.interval_minutes else None
    try:
        next_run_at = initial_next_run(
            schedule_kind=payload.schedule_kind,
            timezone_name=payload.timezone,
            now=datetime.now(UTC),
            run_at=payload.run_at,
            interval_seconds=interval_seconds,
            daily_time=payload.daily_time,
        )
    except ValueError as exc:
        raise HTTPException(status_code=422, detail=str(exc)) from exc
    workspace = await task_workspace(
        session, current_user.id, get_settings(),
        conversation if payload.conversation_id is not None else None, payload.workspace, prompt,
    )
    schedule = TaskSchedule(
        workspace=workspace,
        user_id=current_user.id,
        conversation_id=payload.conversation_id,
        name=(payload.name or _agent_task_name(prompt)).strip(),
        prompt=prompt,
        schedule_kind=payload.schedule_kind,
        timezone=payload.timezone.strip(),
        run_at=payload.run_at,
        interval_seconds=interval_seconds,
        daily_time=payload.daily_time,
        max_attempts=payload.max_attempts or get_settings().agent_task_default_max_attempts,
        next_run_at=next_run_at,
        enabled=True,
        misfire_grace_seconds=payload.misfire_grace_seconds,
    )
    session.add(schedule)
    await session.commit()
    await session.refresh(schedule)
    return schedule


@router.delete("/{schedule_id}", status_code=204)
async def delete_schedule(
    schedule_id: UUID, current_user: CurrentUser, session: AsyncSession = Depends(get_session)
) -> None:
    schedule = await get_owned_schedule(session, schedule_id, current_user.id)
    if schedule is None:
        raise HTTPException(status_code=404, detail="找不到此计划")
    await session.delete(schedule)
    await session.commit()


@router.patch("/{schedule_id}", response_model=TaskScheduleRead)
async def update_task_schedule(
    schedule_id: UUID,
    payload: TaskScheduleUpdate,
    current_user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> TaskSchedule:
    schedule = await get_owned_schedule(session, schedule_id, current_user.id)
    if schedule is None:
        raise HTTPException(status_code=404, detail="Task schedule not found")
    schedule.last_dispatch_error = None
    if payload.enabled and (
        schedule.next_run_at is None or schedule.next_run_at <= datetime.now(UTC)
    ):
        try:
            schedule.next_run_at = initial_next_run(
                schedule_kind=schedule.schedule_kind,
                timezone_name=schedule.timezone,
                now=datetime.now(UTC),
                run_at=schedule.run_at,
                interval_seconds=schedule.interval_seconds,
                daily_time=schedule.daily_time,
            )
        except ValueError as exc:
            raise HTTPException(status_code=409, detail=str(exc)) from exc
    schedule.enabled = payload.enabled
    await session.commit()
    await session.refresh(schedule)
    return schedule


@router.post("/{schedule_id}/run", response_model=TaskRead, status_code=202)
async def run_task_schedule_now(
    schedule_id: UUID,
    request: Request,
    current_user: CurrentUser,
    session: AsyncSession = Depends(get_session),
) -> Task:
    schedule = await get_owned_schedule(session, schedule_id, current_user.id)
    if schedule is None:
        raise HTTPException(status_code=404, detail="Task schedule not found")
    existing = await active_schedule_task(session, schedule.id)
    if existing is not None:
        return existing
    task = build_scheduled_task(schedule, occurrence=datetime.now(UTC), manual=True)
    session.add(task)
    await session.flush()
    schedule.last_task_id = task.id
    schedule.last_run_at = datetime.now(UTC)
    schedule.last_dispatch_at = schedule.last_run_at
    schedule.last_dispatch_status = "queued"
    schedule.last_dispatch_error = None
    await session.commit()
    await session.refresh(task)
    scheduler = getattr(request.app.state, "task_scheduler", None)
    if scheduler is not None:
        scheduler.enqueue(task.id)
    return task


async def get_owned_schedule(
    session: AsyncSession, schedule_id: UUID, user_id: UUID
) -> TaskSchedule | None:
    result = await session.execute(
        select(TaskSchedule).where(
            TaskSchedule.id == schedule_id,
            TaskSchedule.user_id == user_id,
        ).with_for_update().execution_options(populate_existing=True)
    )
    return result.scalar_one_or_none()
