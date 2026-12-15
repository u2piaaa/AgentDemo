"""Account-scoped communication preferences and explicit new-chat defaults."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB, UUID

revision = "0013_workspace_preferences"
down_revision = "0012_schedule_workspace"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "workspace_preferences",
        sa.Column(
            "user_id",
            UUID(as_uuid=True),
            sa.ForeignKey("users.id", ondelete="CASCADE"),
            primary_key=True,
        ),
        sa.Column("revision", sa.Integer, nullable=False),
        sa.Column("traits", JSONB, nullable=False),
        sa.Column("defaults", JSONB),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )


def downgrade():
    op.drop_table("workspace_preferences")
