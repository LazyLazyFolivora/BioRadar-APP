"""Idempotently index v1.2 metadata from saved citations; does not fetch or generate content."""

from sqlalchemy import select

from radar_backend.config import Settings
from radar_backend.reader_metadata import project_cards
from radar_backend.storage import ContentCitation, ContentRevision, Database

db = Database.from_settings(Settings())
count = 0
with db.session.begin() as session:
    for revision in session.scalars(select(ContentRevision).execution_options(yield_per=100)):
        cards = list(
            session.scalars(
                select(ContentCitation.snapshot_json)
                .where(
                    ContentCitation.content_id == revision.content_id,
                    ContentCitation.revision == revision.revision,
                )
                .order_by(ContentCitation.citation_no)
            )
        )
        projected = project_cards(cards)
        updated = {**(revision.document_json or {}), **projected}
        if updated != revision.document_json:
            revision.document_json = updated
            count += 1
print(f"Indexed {count} existing revisions from saved upstream citations.")
db.close()
