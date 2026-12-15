"""Reader activity, short-lived feed order and private question history."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "f71ac891a215"
down_revision = "ef1453f7cab1"


def upgrade():
    op.create_table(
        "ask_threads",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.String(128), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("follow_secret", sa.LargeBinary()),
        sa.Column("busy_until", sa.DateTime(timezone=True)),
        sa.Column("version", sa.Integer(), nullable=False),
    )
    op.create_index("ix_ask_owner_recent", "ask_threads", ["user_id", "updated_at", "id"])
    op.create_table(
        "ask_turns",
        sa.Column(
            "thread_id", sa.Uuid(), sa.ForeignKey("ask_threads.id", ondelete="CASCADE"), primary_key=True
        ),
        sa.Column("number", sa.Integer(), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("payload", sa.LargeBinary(), nullable=False),
    )
    op.create_table(
        "reading_events",
        sa.Column("user_id", sa.String(128), primary_key=True),
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("content_id", sa.Uuid(), sa.ForeignKey("contents.id", ondelete="CASCADE"), nullable=False),
        sa.Column("kind", sa.String(20), nullable=False),
        sa.Column("dwell_ms", sa.Integer()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_reading_recent", "reading_events", ["user_id", "created_at"])
    op.create_table(
        "reader_segments",
        sa.Column("user_id", sa.String(128), primary_key=True),
        sa.Column("segment", sa.String(20), nullable=False),
    )
    op.create_table(
        "feed_snapshots",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("user_id", sa.String(128), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), index=True, nullable=False),
        sa.Column("content_ids", JSONB(), nullable=False),
    )


def downgrade():
    for name in ("feed_snapshots", "reader_segments", "reading_events", "ask_turns", "ask_threads"):
        op.drop_table(name)
