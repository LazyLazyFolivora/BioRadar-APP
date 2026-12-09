"""Index current upstream cards by their event time."""

import sqlalchemy as sa
from alembic import op

revision = "1e8f0e328bf4"
down_revision = "c34d890fa126"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column("upstream_card_states", sa.Column("event_time", sa.DateTime(timezone=True)))
    op.add_column("upstream_card_states", sa.Column("column_code", sa.String(32)))
    op.create_index(
        "ix_upstream_cards_by_event", "upstream_card_states", ["namespace", "column_code", "event_time"]
    )


def downgrade():
    op.drop_index("ix_upstream_cards_by_event", table_name="upstream_card_states")
    op.drop_column("upstream_card_states", "column_code")
    op.drop_column("upstream_card_states", "event_time")
