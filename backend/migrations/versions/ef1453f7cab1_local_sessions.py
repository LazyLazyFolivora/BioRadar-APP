"""Revocable sessions for local development accounts."""
import sqlalchemy as sa
from alembic import op

revision = "ef1453f7cab1"
down_revision = "cc45e6931adb"


def upgrade():
    op.create_table("local_device_sessions",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.String(128), nullable=False, index=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("refresh_until", sa.DateTime(timezone=True), nullable=False, index=True))


def downgrade():
    op.drop_table("local_device_sessions")
