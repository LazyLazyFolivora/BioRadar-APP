"""Persistent per-user scheduling turns."""
import sqlalchemy as sa
from alembic import op

revision = "e83f190ac252"
down_revision = "1e8f0e328bf4"
branch_labels = depends_on = None

def upgrade():
    op.create_table("notification_outbox",
                    sa.Column("event_key", sa.String(160), primary_key=True),
                    sa.Column("content_id", sa.Uuid(), sa.ForeignKey("contents.id"), nullable=False),
                    sa.Column("after_user", sa.String(128), nullable=False),
                    sa.Column("done", sa.Boolean(), nullable=False),
                    sa.Column("created_at", sa.DateTime(timezone=True), nullable=False))
    op.create_table("scheduler_users", sa.Column("principal", sa.String(180), primary_key=True),
                    sa.Column("last_served", sa.DateTime(timezone=True), nullable=False))
    op.create_table("cache_epoch", sa.Column("id", sa.Integer(), primary_key=True),
                    sa.Column("version", sa.BigInteger(), nullable=False))
    op.execute("INSERT INTO cache_epoch VALUES (1, (extract(epoch from clock_timestamp()) * 1000000)::bigint)")
    op.execute("""CREATE FUNCTION radar_bump_cache_epoch() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN UPDATE cache_epoch SET version=version+1 WHERE id=1; RETURN NULL; END $$""")
    for table in ("contents", "content_revisions", "content_citations", "admin_configuration"):
        op.execute(f"CREATE TRIGGER radar_cache_changed AFTER INSERT OR UPDATE OR DELETE ON {table} "
                   "FOR EACH STATEMENT EXECUTE FUNCTION radar_bump_cache_epoch()")

def downgrade():
    op.drop_table("notification_outbox")
    for table in ("contents", "content_revisions", "content_citations", "admin_configuration"):
        op.execute(f"DROP TRIGGER radar_cache_changed ON {table}")
    op.execute("DROP FUNCTION radar_bump_cache_epoch()")
    op.drop_table("cache_epoch")
    op.drop_table("scheduler_users")
