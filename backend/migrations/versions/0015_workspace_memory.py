"""Sourced workspace memory and independent, on-device document vectors."""

from alembic import op
from pgvector.sqlalchemy import Vector
import sqlalchemy as sa

revision = "0015_workspace_memory"
down_revision = "0014_episode_ranges"
branch_labels = depends_on = None


def upgrade():
    op.add_column("knowledge_chunks", sa.Column("local_embedding", Vector(512)))
    op.add_column("workspace_preferences", sa.Column(
        "memory_enabled", sa.Boolean(), nullable=False, server_default=sa.true(),
    ))
    op.create_table(
        "memory_facts",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
        sa.Column("message_id", sa.Uuid(), sa.ForeignKey("messages.id", ondelete="CASCADE"), nullable=False),
        sa.Column("space_id", sa.Uuid(), sa.ForeignKey("memory_spaces.id", ondelete="CASCADE")),
        sa.Column("assignment", sa.String(16), nullable=False),
        sa.Column("category", sa.String(32), nullable=False),
        sa.Column("subject", sa.String(80), nullable=False),
        sa.Column("slot", sa.String(64), nullable=False),
        sa.Column("fingerprint", sa.String(64), nullable=False),
        sa.Column("content", sa.String(400), nullable=False),
        sa.Column("quote", sa.String(400), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("recorded_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("retired_at", sa.DateTime(timezone=True)),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("embedding", Vector(512)),
        sa.UniqueConstraint("user_id", "message_id", "fingerprint"),
    )
    op.create_index("ix_memory_facts_message_id", "memory_facts", ["message_id"])
    op.create_index("ix_memory_scope", "memory_facts", ["user_id", "space_id", "retired_at"])
    op.create_index("ix_memory_chronology", "memory_facts", ["user_id", "recorded_at"])
    op.create_index("uq_memory_project", "memory_facts", ["user_id", "space_id", "slot"],
                    unique=True, postgresql_where=sa.text("retired_at IS NULL AND space_id IS NOT NULL"))
    op.create_index("uq_memory_personal", "memory_facts", ["user_id", "slot"],
                    unique=True, postgresql_where=sa.text("retired_at IS NULL AND space_id IS NULL"))


def downgrade():
    op.drop_table("memory_facts")
    op.drop_column("workspace_preferences", "memory_enabled")
    op.drop_column("knowledge_chunks", "local_embedding")
