from datetime import UTC, datetime, timedelta
from uuid import UUID

from sqlalchemy import select

from app.models import Conversation, Message
from app.models import conversation


async def test_coarse_clock_keeps_a_whole_exchange_in_order_and_preserves_imports(ws, monkeypatch):
    tick = datetime(2026, 1, 3, tzinfo=UTC)
    monkeypatch.setattr(conversation, "_last_created", None)
    monkeypatch.setattr(conversation, "utc_now", lambda: tick)
    async with ws.sessions() as db:
        chat = Conversation(user_id=ws.owner, title="Test")
        db.add(chat)
        await db.flush()
        for i in range(8):
            db.add(Message(
                id=UUID(int=ws.owner.int - i), conversation_id=chat.id,
                role="assistant" if i % 2 else "user", content=str(i),
            ))
            await db.flush()
        original = tick - timedelta(days=1)
        db.add(Message(conversation_id=chat.id, role="user", content="old", created_at=original))
        await db.flush()
        rows = (await db.execute(
            select(Message.content, Message.created_at).where(Message.conversation_id == chat.id)
            .order_by(Message.created_at, Message.id)
        )).all()
        assert rows[0] == ("old", original)
        assert [r.content for r in rows[1:]] == [str(i) for i in range(8)]
        assert len({r.created_at for r in rows}) == len(rows)
        await db.rollback()
