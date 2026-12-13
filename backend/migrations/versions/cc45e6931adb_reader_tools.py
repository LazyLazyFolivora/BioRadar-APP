"""Reader avatars, feedback, campus login times and calendar notices."""
import sqlalchemy as sa
from alembic import op

revision = "cc45e6931adb"
down_revision = "fa7613c25a01"


def upgrade():
    op.add_column("reader_profiles", sa.Column("avatar", sa.LargeBinary()))
    op.add_column("campus_device_sessions", sa.Column(
        "created_at", sa.DateTime(timezone=True), nullable=False, server_default=sa.func.now()))
    op.alter_column("notifications", "content_id", nullable=True)
    op.create_index("ix_calendar_due", "calendar_follows", ["month", "milestone_id"])
    op.create_table("reader_feedback",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.String(128), nullable=False, index=True),
        sa.Column("content_id", sa.Uuid(), sa.ForeignKey("contents.id", ondelete="SET NULL")),
        sa.Column("message", sa.Text(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False, index=True),
        sa.Column("resolved_at", sa.DateTime(timezone=True)))


def downgrade():
    op.drop_table("reader_feedback")
    op.drop_index("ix_calendar_due", table_name="calendar_follows")
    op.execute("DELETE FROM notifications WHERE content_id IS NULL AND kind = 'calendar_due'")
    op.alter_column("notifications", "content_id", nullable=False)
    op.drop_column("campus_device_sessions", "created_at")
    op.drop_column("reader_profiles", "avatar")
