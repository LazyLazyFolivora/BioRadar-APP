"""Merge calendar and campus revisions and add account reading state."""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "ce12897f4210"
down_revision = ("3c4f79e2a810", "9e72daf94d62")


def upgrade():
    actions = op.create_table(
        "reader_actions",
        sa.Column("user_id", sa.String(128), primary_key=True),
        sa.Column("action", sa.String(16), primary_key=True),
        sa.Column("content_id", sa.Uuid(), sa.ForeignKey("contents.id", ondelete="CASCADE"), primary_key=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_reader_recent", actions.name, ["user_id", "action", "updated_at", "content_id"])
    op.create_index("ix_reader_counts", actions.name, ["content_id", "action"])
    op.create_table(
        "reader_profiles",
        sa.Column("user_id", sa.String(128), primary_key=True),
        sa.Column("nickname", sa.String(30), nullable=False),
        sa.Column("searches", JSONB, nullable=False),
    )


def downgrade():
    op.drop_table("reader_profiles")
    op.drop_table("reader_actions")
