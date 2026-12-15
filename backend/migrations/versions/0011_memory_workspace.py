"""Spaces, item-level membership and revisioned library alongside legacy attachments."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0011_memory_workspace"
down_revision = "0010_auth_sessions"
branch_labels = depends_on = None


def timestamps():
    return [
        sa.Column(k, sa.DateTime(timezone=True), nullable=False)
        for k in ("created_at", "updated_at")
    ]


def owned():
    return [
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column(
            "user_id", sa.Uuid(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False
        ),
        *timestamps(),
    ]


def appearance():
    return [sa.Column(k, sa.String(20), nullable=False) for k in ("color", "icon")]


def upgrade() -> None:
    op.create_table(
        "memory_spaces",
        *owned(),
        *appearance(),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("description", sa.Text(), nullable=False),
        sa.Column("keywords", JSONB, nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.UniqueConstraint("user_id", "name"),
    )
    op.create_table(
        "library_items",
        *owned(),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("title", sa.String(260), nullable=False),
        sa.Column("tags", JSONB, nullable=False),
        sa.Column("version", sa.Integer(), nullable=False),
        sa.Column("message_id", sa.Uuid(), sa.ForeignKey("messages.id", ondelete="CASCADE")),
        sa.CheckConstraint("kind IN ('document', 'episode')", name="kind"),
        sa.UniqueConstraint("user_id", "message_id"),
    )
    op.create_index("ix_library_items_user_id", "library_items", ["user_id"])
    op.create_table(
        "space_links",
        sa.Column(
            "item_id",
            sa.Uuid(),
            sa.ForeignKey("library_items.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column(
            "space_id",
            sa.Uuid(),
            sa.ForeignKey("memory_spaces.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("decision", sa.String(16), nullable=False),
        sa.CheckConstraint("decision IN ('manual', 'automatic', 'excluded')", name="decision"),
        *timestamps(),
    )
    op.create_index("ix_space_links_space_id", "space_links", ["space_id"])
    op.create_table(
        "workspace_presets",
        *owned(),
        *appearance(),
        sa.Column("kind", sa.String(16), nullable=False),
        sa.Column("name", sa.String(60), nullable=False),
        sa.Column("instructions", sa.Text(), nullable=False),
        sa.Column("traits", JSONB, nullable=False),
        sa.CheckConstraint("kind IN ('persona', 'workflow')", name="kind"),
        sa.UniqueConstraint("user_id", "kind", "name"),
    )
    op.add_column("knowledge_documents", sa.Column("item_id", sa.Uuid(), nullable=True))
    op.add_column("knowledge_documents", sa.Column("version", sa.Integer(), nullable=True))
    op.add_column("knowledge_documents", sa.Column("library_text", sa.Text(), nullable=True))
    op.create_foreign_key(
        "fk_knowledge_documents_item_id_library_items",
        "knowledge_documents",
        "library_items",
        ["item_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.create_unique_constraint(
        "uq_knowledge_documents_item_id", "knowledge_documents", ["item_id", "version"]
    )
    op.create_index(
        "ix_conversations_import_digest",
        "conversations",
        ["user_id", sa.text("(metadata ->> 'import_digest')")],
        unique=True,
        postgresql_where=sa.text("metadata ? 'import_digest'"),
    )


def downgrade() -> None:
    # Never turn workspace-scoped documents into legacy global documents.
    op.drop_index("ix_conversations_import_digest", table_name="conversations")
    op.execute("DELETE FROM knowledge_documents WHERE item_id IS NOT NULL")
    op.drop_constraint("uq_knowledge_documents_item_id", "knowledge_documents", type_="unique")
    op.drop_constraint(
        "fk_knowledge_documents_item_id_library_items", "knowledge_documents", type_="foreignkey"
    )
    for name in ("library_text", "version", "item_id"):
        op.drop_column("knowledge_documents", name)
    for table in ("workspace_presets", "space_links", "library_items", "memory_spaces"):
        op.drop_table(table)
