"""Per-user publishing rules and private-content review decisions; no historical publication."""
import sqlalchemy as sa
from alembic import op

revision = "a902c6d81f33"
down_revision = "f41d56a81370"
branch_labels = depends_on = None


def upgrade():
    op.create_table("publication_rules",
        sa.Column("user_id", sa.String(128), primary_key=True),
        sa.Column("kind", sa.String(24), primary_key=True),
        sa.Column("enabled", sa.Boolean(), nullable=False),
        sa.Column("enabled_since", sa.DateTime(timezone=True)),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("updated_by", sa.String(128), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.CheckConstraint("kind IN ('brief','topic_report')", name="publication_rule_kind"))
    op.create_table("user_content_reviews",
        sa.Column("content_id", sa.Uuid(), primary_key=True),
        sa.Column("content_revision", sa.Integer(), primary_key=True),
        sa.Column("status", sa.String(24), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("reason", sa.Text(), nullable=False),
        sa.Column("actor", sa.String(128), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["content_id", "content_revision"], ["content_revisions.content_id", "content_revisions.revision"]),
        sa.CheckConstraint("status IN ('pending','rejected','approved')", name="user_review_status"))


def downgrade():
    op.drop_table("user_content_reviews")
    op.drop_table("publication_rules")
