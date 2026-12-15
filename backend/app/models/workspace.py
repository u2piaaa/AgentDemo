"""Personal library. A stable item can have multiple immutable indexed revisions."""

from uuid import UUID

from sqlalchemy import CheckConstraint, ForeignKey, Index, String, Text, UniqueConstraint, func
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base, TimestampMixin, UUIDPrimaryKeyMixin


class MemorySpace(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "memory_spaces"
    __table_args__ = (UniqueConstraint("user_id", "name"),)

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    name: Mapped[str] = mapped_column(String(60))
    description: Mapped[str] = mapped_column(Text)
    color: Mapped[str] = mapped_column(String(20))
    icon: Mapped[str] = mapped_column(String(20))
    keywords: Mapped[list[str]] = mapped_column(JSONB, default=list)
    revision: Mapped[int] = mapped_column(default=1)


class LibraryItem(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "library_items"
    __table_args__ = (CheckConstraint("kind IN ('document', 'episode')", name="kind"),)

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))
    title: Mapped[str] = mapped_column(String(260))
    tags: Mapped[list[str]] = mapped_column(JSONB, default=list)
    # Saving a message is explicit. Deleting its source also removes the saved copy.
    message_id: Mapped[UUID | None] = mapped_column(ForeignKey("messages.id", ondelete="CASCADE"))
    first_message_id: Mapped[UUID | None] = mapped_column(
        ForeignKey("messages.id", ondelete="CASCADE")
    )
    answer_index: Mapped[int | None]
    version: Mapped[int] = mapped_column(default=1)


Index(
    "uq_episode_span",
    LibraryItem.user_id,
    LibraryItem.message_id,
    func.coalesce(LibraryItem.first_message_id, LibraryItem.message_id),
    func.coalesce(LibraryItem.answer_index, -1),
    unique=True,
    postgresql_where=LibraryItem.message_id.is_not(None),
)


class SpaceLink(TimestampMixin, Base):
    __tablename__ = "space_links"
    __table_args__ = (
        CheckConstraint("decision IN ('manual', 'automatic', 'excluded')", name="decision"),
    )

    item_id: Mapped[UUID] = mapped_column(
        ForeignKey("library_items.id", ondelete="CASCADE"), primary_key=True
    )
    space_id: Mapped[UUID] = mapped_column(
        ForeignKey("memory_spaces.id", ondelete="CASCADE"), primary_key=True, index=True
    )
    decision: Mapped[str] = mapped_column(String(16))


class WorkspacePreset(UUIDPrimaryKeyMixin, TimestampMixin, Base):
    __tablename__ = "workspace_presets"
    __table_args__ = (
        CheckConstraint("kind IN ('persona', 'workflow')", name="kind"),
        UniqueConstraint("user_id", "kind", "name"),
    )

    user_id: Mapped[UUID] = mapped_column(ForeignKey("users.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(16))
    name: Mapped[str] = mapped_column(String(60))
    instructions: Mapped[str] = mapped_column(Text)
    traits: Mapped[list[dict]] = mapped_column(JSONB, default=list)
    color: Mapped[str] = mapped_column(String(20))
    icon: Mapped[str] = mapped_column(String(20))


class WorkspacePreference(TimestampMixin, Base):
    __tablename__ = "workspace_preferences"

    user_id: Mapped[UUID] = mapped_column(
        ForeignKey("users.id", ondelete="CASCADE"), primary_key=True
    )
    revision: Mapped[int] = mapped_column(default=0)
    traits: Mapped[list[dict]] = mapped_column(JSONB, default=list)
    defaults: Mapped[dict | None] = mapped_column(JSONB)
