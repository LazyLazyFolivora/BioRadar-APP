"""Keep mobile question runs and hosted research handles across disconnects."""

import sqlalchemy as sa
from alembic import op

revision = "a21620261215"
down_revision = "a21520261215"


def upgrade():
    op.create_table(
        "ask_runs",
        sa.Column("id", sa.Uuid(as_uuid=False), primary_key=True),
        sa.Column("user_id", sa.String(128), nullable=False),
        sa.Column("thread_id", sa.Uuid(as_uuid=False), sa.ForeignKey("ask_threads.id", ondelete="CASCADE")),
        sa.Column("turn_number", sa.Integer()),
        sa.Column("question", sa.LargeBinary(), nullable=False),
        sa.Column("preview", sa.LargeBinary()),
        sa.Column("status", sa.String(12), nullable=False),
        sa.Column("error", sa.Integer()),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_ask_runs_queue", "ask_runs", ["status", "created_at"])
    op.create_index("ix_ask_runs_owner", "ask_runs", ["user_id", "created_at"])
    op.create_table(
        "hosted_research",
        sa.Column("user_id", sa.String(128), primary_key=True),
        sa.Column("job_id", sa.String(200), primary_key=True),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_hosted_research_owner", "hosted_research", ["user_id", "created_at"])


def downgrade():
    op.drop_table("hosted_research")
    op.drop_table("ask_runs")
