"""Read current public briefs as daily inputs for the weekly and monthly reader."""

import hashlib
import re
from datetime import date, datetime, time, timedelta
from zoneinfo import ZoneInfo

from sqlalchemy import func, select

from .reader_sources import reader_sources
from .storage import Content, ContentCitation, ContentRevision

BEIJING = ZoneInfo("Asia/Shanghai")
NATURE = {"fact": "事实", "lead": "线索", "judgment": "研判"}
DOMAINS = {
    "frontline": "一线", "regulatory": "监管", "clinical": "临床", "research": "科研",
    "pharmacy": "药学", "industry": "产业", "general": "综合",
}
REFERENCE = re.compile(r"brief-([a-f0-9]{32})-([0-9]{1,9})-([0-9]{1,9})-([0-9]{1,9})")


def published(*columns):
    return (
        select(*columns).select_from(Content).join(
            ContentRevision, (ContentRevision.content_id == Content.id)
            & (ContentRevision.revision == Content.current_revision),
        ).where(
            Content.source == "platform", Content.owner_user_id.is_(None), Content.kind == "brief",
            Content.status == "published", Content.is_demo.is_(False), Content.published_at <= func.now(),
        )
    )


def brief_dates(db):
    day = func.date(func.timezone(BEIJING.key, Content.published_at))
    with db.session() as session:
        return set(session.scalars(published(day).distinct()))


def with_citations(query):
    return query.outerjoin(
        ContentCitation, (ContentCitation.content_id == Content.id)
        & (ContentCitation.revision == Content.current_revision),
    )


def sources(citations):
    # Only expose the same public links and metadata as the article reader.
    return [item for item in reader_sources({"citations": citations}) if item["url"]]


def brief_evidence(db, key):
    match = REFERENCE.fullmatch(key)
    if not match:
        return None
    content_id, revision, citation_no, index = match.groups()
    query = with_citations(published(ContentCitation.snapshot_json["citations"])).where(
        Content.id == content_id, Content.current_revision == int(revision),
        ContentCitation.citation_no == int(citation_no),
    )
    with db.session() as session:
        links = sources(session.scalar(query))
    if int(index) >= len(links):
        return None
    link = links[int(index)]
    return {
        "id": key, "label": link["name"], "url": link["url"], "locator": link["title"] or None,
        "versionId": link.get("version_id"), "disclosedAt": link["published_at"],
    }


def brief_issue(db, day: date):
    if day == date.max or day == date.min:
        return None
    start = datetime.combine(day, time.min, BEIJING)
    snapshot = ContentCitation.snapshot_json
    doc = ContentRevision.document_json
    query = with_citations(published(
        Content.id, Content.current_revision, ContentRevision.title, ContentRevision.summary,
        doc["column_code"].as_string().label("domain"), doc["card_kind"].as_string().label("kind"),
        ContentCitation.citation_no, ContentCitation.result_nature,
        snapshot["event_key"].as_string().label("event_key"),
        snapshot["importance_score"].label("score"), snapshot["citations"].label("citations"),
    )).where(Content.published_at >= start, Content.published_at < start + timedelta(days=1)).order_by(
        Content.published_at.desc(), Content.id, ContentCitation.citation_no,
    )
    with db.session() as session:
        rows = session.execute(query).all()
    # Latest publication supplies the text. Keep distinct source versions across updates.
    posts = {}
    event_keys = {}
    for row in rows:
        _, links = posts.setdefault(row.id, (row, {}))
        event_keys.setdefault(row.id, set()).add(row.event_key)
        for index, link in enumerate(sources(row.citations)):
            key = f"brief-{row.id.replace('-', '')}-{row.current_revision}-{row.citation_no}-{index}"
            links[link["url"], link.get("version_id")] = (key, link["name"])
    unique = {}
    for row, links in posts.values():
        # A roundup covering several events must not replace a single-event article.
        event = row.event_key if row.event_key and len(event_keys[row.id]) == 1 else row.id
        if event not in unique:
            unique[event] = (row, {})
        for identity, reference in links.items():
            unique[event][1].setdefault(identity, reference)
    sections = {}
    for event, (row, links) in unique.items():
        domain = row.domain if row.domain in DOMAINS else "general"
        card = {
            "id": "event-" + hashlib.sha256(event.encode()).hexdigest(),
            "domain": domain, "title": row.title, "summary": row.summary,
            "nature": NATURE.get(row.kind or row.result_nature),
            "importance": row.score if isinstance(row.score, (int, float)) else 0,
            "references": [
                {"id": key, "source": name, "key": hashlib.sha256(f"{url}\n{version}".encode()).hexdigest()[:24]}
                for (url, version), (key, name) in links.items()
            ],
        }
        if links:
            card["currentEvidenceId"], card["source"] = next(iter(links.values()))
        sections.setdefault(domain, []).append(card)
    if not sections:
        return None
    return {"date": day, "sections": [
        {"title": DOMAINS[domain], "cards": cards} for domain, cards in sections.items()
    ]}
