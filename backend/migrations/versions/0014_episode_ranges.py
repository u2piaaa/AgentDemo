"""Allow overlapping, attributed conversation excerpts and model variants."""

import sqlalchemy as sa
from alembic import op

revision = "0014_episode_ranges"
down_revision = "0013_workspace_preferences"
branch_labels = depends_on = None


def upgrade():
    op.add_column("library_items", sa.Column("first_message_id", sa.Uuid(), nullable=True))
    op.create_foreign_key(
        "fk_library_items_first_message_id_messages",
        "library_items",
        "messages",
        ["first_message_id"],
        ["id"],
        ondelete="CASCADE",
    )
    op.add_column("library_items", sa.Column("answer_index", sa.Integer(), nullable=True))
    op.create_index(
        "uq_episode_span",
        "library_items",
        [
            "user_id",
            "message_id",
            sa.text("coalesce(first_message_id, message_id)"),
            sa.text("coalesce(answer_index, -1)"),
        ],
        unique=True,
        postgresql_where=sa.text("message_id IS NOT NULL"),
    )
    op.drop_constraint("uq_library_items_user_id", "library_items", type_="unique")


def downgrade():
    # Restore the stricter key first. If an owner has saved overlapping ranges with
    # the same end message this must fail atomically, never discard or unlink data.
    op.create_unique_constraint(
        "uq_library_items_user_id", "library_items", ["user_id", "message_id"]
    )
    op.drop_index("uq_episode_span", table_name="library_items")
    op.drop_column("library_items", "answer_index")
    op.drop_column("library_items", "first_message_id")
