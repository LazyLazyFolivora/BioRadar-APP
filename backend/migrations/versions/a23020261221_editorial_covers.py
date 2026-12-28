"""Store uploaded editorial covers separately from article metadata."""

import sqlalchemy as sa
from alembic import op

revision = "a23020261221"
down_revision = "a22020261218"


def upgrade():
    op.create_table(
        "editorial_covers",
        sa.Column("sha256", sa.String(64), primary_key=True),
        sa.Column("jpeg", sa.LargeBinary(), nullable=False),
    )


def downgrade():
    op.drop_table("editorial_covers")
