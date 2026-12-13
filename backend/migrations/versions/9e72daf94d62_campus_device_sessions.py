"""School-verified BioRadar device sessions."""

import sqlalchemy as sa
from alembic import op

revision = "9e72daf94d62"
down_revision = "a902c6d81f33"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "campus_device_sessions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.String(80), nullable=False),
        sa.Column("name", sa.String(80), nullable=False),
        sa.Column("department", sa.String(120), nullable=False),
        sa.Column("access_id", sa.String(64), nullable=False),
        sa.Column("refresh_hash", sa.String(64), nullable=False, unique=True),
        sa.Column("refresh_until", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_campus_device_sessions_refresh_until", "campus_device_sessions", ["refresh_until"])


def downgrade():
    op.drop_table("campus_device_sessions")
