from datetime import datetime, timedelta
from threading import Lock
from typing import TYPE_CHECKING, Any
from uuid import UUID

from sqlalchemy import DateTime, ForeignKey, Index, String, Text
from sqlalchemy.dialects.postgresql import JSONB, UUID as PgUUID
from sqlalchemy.orm import Mapped, mapped_column, relationship

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin, utc_now

if TYPE_CHECKING:
    from app.models.user import User


class Conversation(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "conversations"

    user_id: Mapped[UUID | None] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("users.id", ondelete="CASCADE"), index=True
    )
    title: Mapped[str] = mapped_column(String(200), default="New conversation")
    metadata_: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB, default=dict)

    @property
    def memory_scope(self) -> dict | None:
        return (self.metadata_ or {}).get("memory_scope")

    @property
    def last_workspace(self) -> dict | None:
        return (self.metadata_ or {}).get("last_workspace")

    @property
    def fork_from(self) -> str | None:
        return (self.metadata_ or {}).get("fork_from")

    user: Mapped["User"] = relationship(back_populates="conversations")
    messages: Mapped[list["Message"]] = relationship(back_populates="conversation")
    memory_summaries: Mapped[list["MemorySummary"]] = relationship(back_populates="conversation")


_message_clock = Lock()
_last_created: datetime | None = None


def _message_created_at() -> datetime:
    # Windows wall-clock ticks can span multiple SQL flushes. Keep the existing
    # (created_at, id) cursor ordered for new messages from this writer. Explicit
    # import timestamps and previously saved rows are never touched.
    global _last_created
    with _message_clock:
        now = utc_now()
        if _last_created is not None and now <= _last_created < now + timedelta(seconds=1):
            now = _last_created + timedelta(microseconds=1)
        _last_created = now
        return now


class Message(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "messages"

    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_message_created_at)

    conversation_id: Mapped[UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    role: Mapped[str] = mapped_column(String(32), index=True)
    content: Mapped[str] = mapped_column(Text)
    model_name: Mapped[str | None] = mapped_column(String(120))
    token_count: Mapped[int | None]
    metadata_: Mapped[dict[str, Any]] = mapped_column("metadata", JSONB, default=dict)

    conversation: Mapped[Conversation] = relationship(back_populates="messages")


class MemorySummary(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "memory_summaries"

    conversation_id: Mapped[UUID] = mapped_column(
        PgUUID(as_uuid=True), ForeignKey("conversations.id", ondelete="CASCADE"), index=True
    )
    summary: Mapped[str] = mapped_column(Text)
    valid_from: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    valid_to: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))

    conversation: Mapped[Conversation] = relationship(back_populates="memory_summaries")

    @property
    def disabled(self) -> bool:
        return self.valid_to is not None


Index("ix_messages_conversation_created", Message.conversation_id, Message.created_at)

Index(
    "ix_conversations_import_digest", Conversation.user_id,
    Conversation.metadata_["import_digest"].astext, unique=True,
    postgresql_where=Conversation.metadata_.has_key("import_digest"),
)
