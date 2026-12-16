"""Keep a short working title for hosted research while the report is pending."""

import sqlalchemy as sa
from alembic import op

revision = "a21720261215"
down_revision = "a21620261215"


def upgrade():
    op.add_column("hosted_research", sa.Column("title", sa.String(36), nullable=True))


def downgrade():
    op.drop_column("hosted_research", "title")
