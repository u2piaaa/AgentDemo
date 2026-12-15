"""Pin the workspace selected at scheduling time. Existing schedules remain compatible."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0012_schedule_workspace"
down_revision = "0011_memory_workspace"
branch_labels = depends_on = None


def upgrade():
    op.add_column("task_schedules", sa.Column("workspace", JSONB(), nullable=True))


def downgrade():
    op.drop_column("task_schedules", "workspace")
