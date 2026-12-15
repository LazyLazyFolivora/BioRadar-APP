import sqlalchemy as sa
from alembic import op

revision = "a21520261215"
down_revision = "f71ac891a215"


def upgrade():
    op.create_table(
        "card_feedback_deliveries",
        sa.Column("id", sa.String(64), primary_key=True),
        sa.Column("card_id", sa.String(160), nullable=False),
        sa.Column("verdict", sa.String(10), nullable=False),
        sa.Column("attempts", sa.Integer(), nullable=False),
        sa.Column("due", sa.DateTime(timezone=True)),
        sa.Column("delivered", sa.Boolean(), nullable=False),
    )
    op.create_index("ix_card_feedback_deliveries_due", "card_feedback_deliveries", ["due"])


def downgrade():
    op.drop_table("card_feedback_deliveries")
