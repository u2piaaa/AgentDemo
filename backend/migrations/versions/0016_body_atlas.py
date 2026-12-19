"""Reconstructible in-app index of body mentions and short, sourced relations."""

from alembic import op
import sqlalchemy as sa

revision = "0016_body_atlas"
down_revision = "0015_workspace_memory"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "body_indexes",
        sa.Column(
            "document_id",
            sa.Uuid(),
            sa.ForeignKey("knowledge_documents.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("source_time", sa.DateTime(timezone=True), nullable=False),
        sa.Column("algorithm", sa.SmallInteger(), nullable=False),
        sa.Column("redacted", sa.Boolean(), nullable=False),
    )
    op.create_table(
        "body_terms",
        sa.Column(
            "document_id",
            sa.Uuid(),
            sa.ForeignKey("body_indexes.document_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("node", sa.String(144), primary_key=True),
        sa.Column("label", sa.String(108), nullable=False),
        sa.Column("kind", sa.String(12), nullable=False),
        sa.Column("mentions", sa.Integer(), nullable=False),
        sa.Column("start_char", sa.Integer(), nullable=False),
        sa.Column("end_char", sa.Integer(), nullable=False),
    )
    op.create_index("ix_body_terms_node", "body_terms", ["node"])
    op.create_table(
        "body_links",
        sa.Column(
            "document_id",
            sa.Uuid(),
            sa.ForeignKey("body_indexes.document_id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("left_node", sa.String(144), primary_key=True),
        sa.Column("right_node", sa.String(144), primary_key=True),
        sa.Column("predicate", sa.String(40), primary_key=True),
        sa.Column("inferred", sa.Boolean(), nullable=False),
        sa.Column("start_char", sa.Integer(), nullable=False),
        sa.Column("end_char", sa.Integer(), nullable=False),
    )
    for column in ("left_node", "right_node"):
        op.create_index("ix_body_links_" + column, "body_links", [column])


def downgrade():
    op.drop_table("body_links")
    op.drop_table("body_terms")
    op.drop_table("body_indexes")
