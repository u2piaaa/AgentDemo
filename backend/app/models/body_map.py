"""Rebuildable document-only atlas. Source text and scope stay on the existing records."""

from datetime import datetime
from uuid import UUID

from sqlalchemy import Boolean, DateTime, ForeignKey, Integer, SmallInteger, String
from sqlalchemy.orm import Mapped, mapped_column

from app.models.base import Base


class BodyIndex(Base):
    __tablename__ = "body_indexes"
    document_id: Mapped[UUID] = mapped_column(
        ForeignKey("knowledge_documents.id", ondelete="CASCADE"), primary_key=True
    )
    source_time: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    algorithm: Mapped[int] = mapped_column(SmallInteger)
    redacted: Mapped[bool] = mapped_column(Boolean)


class BodyTerm(Base):
    __tablename__ = "body_terms"
    document_id: Mapped[UUID] = mapped_column(
        ForeignKey("body_indexes.document_id", ondelete="CASCADE"), primary_key=True
    )
    node: Mapped[str] = mapped_column(String(144), primary_key=True, index=True)
    label: Mapped[str] = mapped_column(String(108))
    kind: Mapped[str] = mapped_column(String(12))
    mentions: Mapped[int] = mapped_column(Integer)
    start_char: Mapped[int] = mapped_column(Integer)
    end_char: Mapped[int] = mapped_column(Integer)


class BodyLink(Base):
    __tablename__ = "body_links"
    document_id: Mapped[UUID] = mapped_column(
        ForeignKey("body_indexes.document_id", ondelete="CASCADE"), primary_key=True
    )
    left_node: Mapped[str] = mapped_column(String(144), primary_key=True, index=True)
    right_node: Mapped[str] = mapped_column(String(144), primary_key=True, index=True)
    predicate: Mapped[str] = mapped_column(String(40), primary_key=True)
    inferred: Mapped[bool] = mapped_column(Boolean)
    start_char: Mapped[int] = mapped_column(Integer)
    end_char: Mapped[int] = mapped_column(Integer)
