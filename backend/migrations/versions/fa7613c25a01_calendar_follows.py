"""Persist a reader's calendar selections separately from shared snapshots."""
import sqlalchemy as sa
from alembic import op

revision = "fa7613c25a01"
down_revision = "ce12897f4210"


def upgrade():
    op.create_table(
        "calendar_follows",
        sa.Column("user_id", sa.String(128), primary_key=True),
        sa.Column("month", sa.String(7), primary_key=True),
        sa.Column("milestone_id", sa.String(73), primary_key=True),
    )


def downgrade():
    op.drop_table("calendar_follows")
