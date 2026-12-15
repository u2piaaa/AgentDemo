"""One ownership check for new chat turns, task creation and schedule admission."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.conversation import Conversation


async def get_owned_conversation(
    session: AsyncSession,
    conversation_id: UUID,
    user_id: UUID,
    *,
    lock: bool = False,
) -> Conversation | None:
    query = select(Conversation).where(
        Conversation.id == conversation_id,
        Conversation.user_id == user_id,
    )
    if lock:
        # A legacy caller also needs to observe a concurrently established scope.
        query = query.with_for_update().execution_options(populate_existing=True)
    return (await session.execute(query)).scalar_one_or_none()
