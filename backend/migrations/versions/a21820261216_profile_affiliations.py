"""Optional reader affiliations for upstream answer personalization."""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "a21820261216"
down_revision = "a21720261215"


def upgrade():
    op.add_column(
        "reader_profiles",
        sa.Column(
            "affiliations",
            postgresql.JSONB(astext_type=sa.Text()),
            nullable=False,
            server_default=sa.text("'[]'::jsonb"),
        ),
    )


def downgrade():
    op.drop_column("reader_profiles", "affiliations")
