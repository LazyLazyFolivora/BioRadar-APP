"""Saved brief definitions and curated content reuse."""
import sqlalchemy as sa
from alembic import op

revision = "f41d56a81370"
down_revision = "e83f190ac252"
branch_labels = depends_on = None


def upgrade():
    op.add_column("topics", sa.Column("kind", sa.String(24), nullable=False, server_default="topic_report"))
    op.add_column("topics", sa.Column("lookback_days", sa.Integer(), nullable=False, server_default="7"))
    op.add_column("topics", sa.Column("origin_topic_id", sa.Uuid(), nullable=True))
    op.create_foreign_key("fk_topic_origin", "topics", "topics", ["origin_topic_id"], ["id"])
    op.create_index("ix_topics_origin_topic_id", "topics", ["origin_topic_id"])
    op.create_index("ix_topics_directory", "topics", ["kind", "source", "status", "created_at"])
    op.create_check_constraint("topic_kind", "topics", "kind IN ('brief', 'topic_report')")
    op.create_check_constraint("topic_lookback", "topics", "lookback_days BETWEEN 1 AND 365")
    op.create_unique_constraint("uq_topic_adoption", "topics", ["owner_user_id", "origin_topic_id"])
    op.create_table("content_reuses",
                    sa.Column("content_id", sa.Uuid(), sa.ForeignKey("contents.id"), primary_key=True),
                    sa.Column("source_content_id", sa.Uuid(), sa.ForeignKey("contents.id"), nullable=False),
                    sa.Column("source_revision", sa.Integer(), nullable=False),
                    sa.Column("approved_by", sa.String(128), nullable=False),
                    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
                    sa.ForeignKeyConstraint(["source_content_id", "source_revision"],
                                            ["content_revisions.content_id", "content_revisions.revision"]),
                    sa.UniqueConstraint("source_content_id", "source_revision", name="uq_content_reuse_source"),
                    sa.CheckConstraint("content_id <> source_content_id", name="content_reuse_distinct"))


def downgrade():
    op.drop_table("content_reuses")
    op.drop_constraint("uq_topic_adoption", "topics", type_="unique")
    op.drop_constraint("topic_lookback", "topics", type_="check")
    op.drop_constraint("topic_kind", "topics", type_="check")
    op.drop_index("ix_topics_directory", table_name="topics")
    op.drop_index("ix_topics_origin_topic_id", table_name="topics")
    op.drop_constraint("fk_topic_origin", "topics", type_="foreignkey")
    op.drop_column("topics", "origin_topic_id")
    op.drop_column("topics", "lookback_days")
    op.drop_column("topics", "kind")
