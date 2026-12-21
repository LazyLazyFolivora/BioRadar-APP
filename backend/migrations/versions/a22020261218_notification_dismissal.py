"""Per-recipient notification dismissal."""

import sqlalchemy as sa
from alembic import op

revision = "a22020261218"
down_revision = "a21920261218"


def upgrade():
    op.add_column("notifications", sa.Column("dismissed", sa.Boolean(), nullable=False, server_default=sa.false()))


def downgrade():
    op.drop_column("notifications", "dismissed")
