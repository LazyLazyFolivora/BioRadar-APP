"""Persist monthly MCP calendar snapshots and the last refresh attempt."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "3c4f79e2a810"
down_revision = "a902c6d81f33"
branch_labels = depends_on = None


def upgrade():
    op.create_table(
        "calendar_month_snapshots",
        sa.Column("month", sa.String(7), primary_key=True),
        sa.Column("attempted_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("sources", JSONB(), nullable=False),
        sa.Column("historical_complete", sa.Boolean(), nullable=False, server_default=sa.false()),
    )


def downgrade():
    op.drop_table("calendar_month_snapshots")
