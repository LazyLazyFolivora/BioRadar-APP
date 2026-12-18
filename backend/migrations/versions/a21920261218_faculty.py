"""Private faculty summaries."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "a21920261218"
down_revision = "a21820261216"


def upgrade():
    op.create_table(
        "faculty_summaries",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("department", sa.Text(), nullable=False),
        sa.Column("majors", postgresql.JSONB(), nullable=False),
        sa.Column("periods", postgresql.JSONB(), nullable=False),
        sa.Column("portrait", sa.Text()),
    )


def downgrade():
    op.drop_table("faculty_summaries")
