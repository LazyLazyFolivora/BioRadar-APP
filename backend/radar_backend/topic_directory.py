"""Reader cards: one topic, its latest readable report and its own task state."""
from sqlalchemy import and_, func, or_, select, text
from sqlalchemy.orm import load_only

from . import featured
from .documents import decorate_summaries
from .navigation import OFFICIAL_BY_ID
from .services import article_summary, readable_platform_content, summary_columns, topic_view, visible
from .storage import Content, ContentReuse, ContentRevision, GenerationJob, Topic, UserContentReview, now


def latest_reports(session, ids, readable):
    if not ids:
        return []
    # PostgreSQL DISTINCT ON selects one current revision per topic.
    query = (select(Content, ContentRevision)
        .join(ContentRevision, and_(Content.id == ContentRevision.content_id,
                                    Content.current_revision == ContentRevision.revision))
        .options(summary_columns(), load_only(
            Content.id, Content.kind, Content.topic_id, Content.source, Content.owner_user_id,
            Content.published_at, Content.is_demo, raiseload=True))
        .where(Content.topic_id.in_(ids), *readable)
        .distinct(Content.topic_id)
        .order_by(Content.topic_id, Content.requested_at.desc(), Content.id.desc()))
    by_topic = {c.topic_id: (c, r) for c, r in session.execute(query)}
    return [by_topic[key] for key in ids if key in by_topic]


def topic_previews(db, settings, owner, ids):
    readable = [visible(Content, owner), Content.published_at <= now(),
                Content.status.in_(["published", "withdrawn"])]
    if settings.environment == "production":
        readable.append(Content.is_demo.is_(False))
    with db.session() as session:
        items = [article_summary(c, r) for c, r in latest_reports(session, ids, readable)]
        for item in items:
            item.recommendation_reasons = ["近期平台内容"]
        return items


def publication_states(session, owner, ids):
    if not ids:
        return {}
    # A public copy's actual state takes precedence over its original approval.
    public_copy = Content.__table__.alias("directory_public_copy")
    query = (
        select(Content.id, func.coalesce(public_copy.c.status, UserContentReview.status, "pending"))
        .select_from(Content)
        .outerjoin(UserContentReview, and_(Content.id == UserContentReview.content_id,
                                           Content.current_revision == UserContentReview.content_revision))
        .outerjoin(ContentReuse, and_(Content.id == ContentReuse.source_content_id,
                                     Content.current_revision == ContentReuse.source_revision))
        .outerjoin(public_copy, public_copy.c.id == ContentReuse.content_id)
        .where(Content.id.in_(ids), Content.owner_user_id == owner)
    )
    return dict(session.execute(query).all())


def local_directory(db, config, owner, *, view, include_navigation=True, **paging):
    if include_navigation:
        selection, navigation = featured.navigation(db, production=config.settings.environment == "production")
    else:
        with db.session() as session:
            selection, navigation = featured.read(session), {}
    if view == "recommended" and not selection.automatic:
        return {**navigation, "live_topics": [], "next_offset": None, "recommended_report": None}
    result = reader_directory(db, config, owner, view=view, excluded=selection.local_ids(), **paging)
    return {**result, **navigation}


def directory_key(item):
    title = "".join((item.get("label") or item.get("title") or "").split())
    return {"首页推送流": "news_home", "多靶标前沿追踪": "multi_target",
            "江苏重点药企与区域对标": "jiangsu_pharma"}.get(title, item["topic_id"])


def recommended_page(local, public, offset):
    hidden = {"news_home", "multi_target"}
    page = {"live_topics": [t for t in local["live_topics"] if directory_key(t) not in hidden],
            "next_offset": local["next_offset"]}
    if offset:
        return page
    official = [{"topic_id": "multi_target", "title": OFFICIAL_BY_ID["multi_target"]["label"], "hosted": True}]
    tracking = []
    regional = None
    seen = hidden.copy()
    for item in [local.get("judgment_banner"), *local.get("official_topics", []), *public]:
        if not item:
            continue
        key = directory_key(item)
        if key in seen or item["topic_id"] in seen:
            continue
        seen.update((key, item["topic_id"]))
        if key == "jiangsu_pharma":
            regional = item
        elif item.get("hosted"):
            tracking.append(item)
        else:
            official.append(item)
    if regional:
        tracking.insert(1, regional)
    return {**page, "official_topics": official, "tracking_topics": tracking,
            "personal_topics_label": local.get("personal_topics_label") or "我的定制专题"}


def reader_directory(db, config, owner, *, view, scope=None, limit=8, offset=0, pinned_only=False, excluded=()):
    with db.session.begin() as session:
        # A completion must not appear between the report and job reads, otherwise
        # a client could see succeeded + no report and stop watching too early.
        session.execute(text("SET TRANSACTION ISOLATION LEVEL REPEATABLE READ, READ ONLY"))
        readable = [Content.kind == "topic_report", Content.published_at.is_not(None), visible(Content, owner)]
        production = config.settings.environment == "production"
        if view == "recommended":
            readable.append(Content.id.in_(readable_platform_content(production)))
        else:
            if production:
                readable.append(Content.is_demo.is_(False))
            readable.append(Content.status.in_(["published", "withdrawn"]))
        query = select(Topic).where(Topic.kind == "topic_report", Topic.status == "active", visible(Topic, owner))
        if view == "recommended":
            if excluded:
                query = query.where(Topic.id.not_in(excluded))
            query = query.where(Topic.source == "platform", select(Content.id).where(
                Content.topic_id == Topic.id, *readable).exists())
        elif view == "mine":
            query = query.where(Topic.source == "user", Topic.owner_user_id == owner)
        else:
            public = readable_platform_content(production).where(Content.kind == "topic_report")
            query = query.where(or_(Topic.source == "user", public.where(Content.topic_id == Topic.id).exists()))
            readable.append(or_(Content.source == "user", Content.id.in_(public)))
        if scope:
            query = query.where(Topic.scope_json.contains(scope))
        if pinned_only:
            query = query.where(Topic.pin_to_home.is_(True))
        rows = session.scalars(query.order_by(Topic.created_at.desc(), Topic.id).offset(offset).limit(limit + 1)).all()
        more, rows = len(rows) > limit, rows[:limit]
        ids = [t.id for t in rows]
        reports = latest_reports(session, ids, readable)
        # Opening a report records delivery. Polling the directory must stay read-only
        # and must not lock private originals together with their public copies.
        summaries = {r["topic_id"]: r for r in decorate_summaries(session,
            [article_summary(c, r) for c, r in reports], owner)}
        own_ids = [t.id for t in rows if t.owner_user_id == owner]
        jobs = {j.topic_id: j for j in session.scalars(select(GenerationJob).options(load_only(
            GenerationJob.id, GenerationJob.topic_id, GenerationJob.status, GenerationJob.created_at,
            GenerationJob.finished_at, GenerationJob.result_content_id)).where(
            GenerationJob.topic_id.in_(own_ids), GenerationJob.owner_user_id == owner,
            GenerationJob.kind == "topic_report").distinct(GenerationJob.topic_id)
            .order_by(GenerationJob.topic_id, GenerationJob.created_at.desc(), GenerationJob.id.desc()))} if own_ids else {}
        own_report_ids = [report.id for report, _ in reports if report.owner_user_id == owner]
        states = publication_states(session, owner, own_report_ids)
        entries = []
        for topic in rows:
            report, job = summaries.get(topic.id), jobs.get(topic.id)
            publication = None
            if report and topic.owner_user_id == owner:
                publication = states.get(report["doc_id"], "pending")
            entries.append({**topic_view(topic), "latest_report": report,
                "latest_job": ({"job_id": job.id, "status": job.status, "created_at": job.created_at,
                    "finished_at": job.finished_at, "result_id": job.result_content_id} if job else None),
                "publication_status": publication})
        return {"live_topics": entries, "next_offset": offset + limit if more else None,
                "recommended_report": entries[0]["latest_report"] if entries and view == "recommended" else None}
