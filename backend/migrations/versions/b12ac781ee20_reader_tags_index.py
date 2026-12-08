"""Index additive v1.2 reader metadata."""

from alembic import op

revision = "b12ac781ee20"
down_revision = "9d834679e63a"
branch_labels = None
depends_on = None


def upgrade():
    op.create_index(
        "ix_content_revision_document", "content_revisions", ["document_json"], postgresql_using="gin"
    )


def downgrade():
    op.drop_index("ix_content_revision_document", table_name="content_revisions")
