"""Authenticated, account-scoped long-term memory and local indexing."""

from typing import Annotated
from uuid import UUID

from fastapi import APIRouter, Depends, Query
from pydantic import Field, StringConstraints
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.routes.auth import CurrentUser
from app.db.database import get_session
from app.services import memory_review, workspace_index
from app.services.library import workspace_write
from app.workspace_schemas import StrictInput

router = APIRouter(prefix="/workspace/memories", tags=["workspace"])
DB = Annotated[AsyncSession, Depends(get_session)]


class Correction(StrictInput):
    revision: int = Field(ge=1)
    content: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=400)]
    space_id: UUID | None = None


class ReviewSelection(StrictInput):
    keys: list[Annotated[str, StringConstraints(pattern=r"^[a-f0-9]{64}$")]] = Field(
        min_length=1,
        max_length=40,
    )


@router.get("")
async def memories(
    user: CurrentUser,
    db: DB,
    q: Annotated[str, Query(max_length=160)] = "",
    history: bool = False,
    space_id: UUID | None = None,
    unfiled: bool = False,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=100)] = 30,
    focus: UUID | None = None,
):
    return await memory_review.page(
        db,
        user.id,
        q=q,
        space_id=space_id,
        unfiled=unfiled,
        history=history,
        offset=offset,
        limit=limit,
        focus=focus,
    )


@router.post("/preview")
async def preview(user: CurrentUser, db: DB):
    return await memory_review.review(db, user.id)


@router.post("/apply")
async def apply(selection: ReviewSelection, user: CurrentUser, db: DB):
    async with workspace_write(db, user.id):
        return await memory_review.review(db, user.id, set(selection.keys))


@router.get("/index")
async def status(user: CurrentUser, db: DB):
    return await workspace_index.summary(db, user.id)


@router.post("/index")
async def backfill(user: CurrentUser, db: DB):
    async with workspace_write(db, user.id):
        return await workspace_index.batch(db, user.id)


@router.patch("/{fact_id}")
async def correct(fact_id: UUID, payload: Correction, user: CurrentUser, db: DB):
    async with workspace_write(db, user.id):
        return await memory_review.correct(db, user.id, fact_id, payload)


@router.delete("/{fact_id}", status_code=204)
async def forget(fact_id: UUID, user: CurrentUser, db: DB, revision: Annotated[int, Query(ge=1)]):
    async with workspace_write(db, user.id):
        await memory_review.forget(db, user.id, fact_id, revision)
