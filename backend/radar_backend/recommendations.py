"""Private home order. Recheck visibility on every page, even for frozen IDs."""

import math
from collections import Counter
from datetime import timedelta
from hashlib import sha256
from uuid import UUID

import jwt
from fastapi import HTTPException
from sqlalchemy import and_, delete, select
from sqlalchemy.orm import load_only

from .schemas import ArticlePage
from .storage import (
    Content,
    ContentRevision,
    DocumentReceipt,
    FeedSnapshot,
    ReaderSegment,
    ReadingEvent,
    Topic,
    TopicSubscription,
    now,
)

WEIGHTS = {
    "impression": 0,
    "click": 1,
    "evidence": 2,
    "favorite": 4,
    "unfavorite": -4,
    "like": 3,
    "unlike": -3,
    "share": 3,
    "positive": 2,
    "negative": -5,
    "report": -3,
}
SEGMENTS = {
    "leader": {"regulatory", "industry"},
    "industry": {"industry", "clinical"},
    "research": {"research", "pharmacy", "clinical"},
}


def feature_keys(data):
    if not isinstance(data, dict):
        return set()
    types = data.get("look_types")
    return {
        key
        for key in [data.get("focus_region"), *(types if isinstance(types, list) else [])]
        if isinstance(key, str) and key
    }


def order_rows(rows, owner, segment, follows, recent, reads, anchor, interests):
    scores = []
    for row in rows:
        try:
            rank = float(row.rank or 0)
        except (TypeError, ValueError):
            rank = 0
        if not math.isfinite(rank):
            rank = 0
        base = rank * 100 if 0 < rank <= 1 else rank
        features = getattr(row, "features", None) or {}
        if not isinstance(features, dict):
            features = {}
        if not rank:
            try:
                position = int(features.get("subtag_rank") or features.get("column_rank") or 0)
                base = 20 / math.sqrt(position) if position > 0 else 0
            except (ValueError, TypeError, OverflowError):
                base = 0
        age = max(0, (anchor - row.published_at).total_seconds() / 86400)
        score = min(100, max(0, base)) + 24 / (1 + age)
        reasons = []
        if interests.intersection(feature_keys(features)):
            score += 8
            reasons.append("匹配关注地区或看点")
        if row.column_code in SEGMENTS.get(segment, set()):
            score += 6
        if (
            follows.intersection(row.topics or [])
            or row.topic_id in follows
            or interests.intersection(row.tags or [])
        ):
            score += 24
            reasons.append("匹配关注主题")
        affinity = recent[row.column_code] + recent[row.subtag] + recent[row.subject]
        affinity += sum(recent[("feature", key)] for key in feature_keys(features))
        score += max(-20, min(18, affinity))
        if affinity > 0:
            reasons.append("与近期阅读相关")
        if row.id in reads:
            score -= 45
        seed = sha256(f"{owner}/{anchor.date()}/{row.id}".encode()).digest()
        scores.append((score, seed, row, reasons))
    scores.sort(key=lambda x: (-x[0], x[1]))
    # Interleave the eighth slot with an unseen, less familiar article.
    ordered = []
    exploration = sorted(
        (x for x in scores if x[2].id not in reads),
        key=lambda x: (recent[x[2].column_code], x[1]),
        reverse=True,
    )
    used = set()
    pos = 0
    while len(ordered) < len(scores):
        while exploration and exploration[-1][2].id in used:
            exploration.pop()
        if (len(ordered) + 1) % 8 == 0 and exploration:
            _, _, chosen, reasons = exploration.pop()
            reasons = ["探索新方向"]
        else:
            while scores[pos][2].id in used:
                pos += 1

            # Look ahead only a bounded window, even on a single-column feed.
            def priority(item):
                score, _, row, _ = item
                for previous, _ in ordered[-3:]:
                    if row.subject and previous.subject == row.subject:
                        score -= 18
                    if row.subtag and previous.subtag == row.subtag:
                        score -= 9
                return score

            _, _, chosen, reasons = max(
                (x for x in scores[pos : pos + 24] if x[2].id not in used), key=priority
            )
        used.add(chosen.id)
        ordered.append((chosen, reasons))
    return [[row.id, reasons] for row, reasons in ordered]


def ordered_ids(session, base, owner, anchor, interests):
    doc = ContentRevision.document_json
    column = doc["column_code"].as_string()
    subtag = doc["subtags"][0].as_string()
    subject = doc["entity_tags"][0]["tag_id"].as_string()
    rows = session.execute(
        base.with_only_columns(
            Content.id,
            Content.published_at,
            Content.topic_id,
            doc["editorial_pin"].as_boolean().label("pinned"),
            ContentRevision.subject_tags.label("tags"),
            doc["rec_features"].label("features"),
            doc["rank_score"].as_string().label("rank"),
            doc["upstream_topics"].label("topics"),
            column.label("column_code"),
            subtag.label("subtag"),
            subject.label("subject"),
        )
    ).all()
    follows = set()
    for tid, key in session.execute(
        select(Topic.id, Topic.preset_key)
        .join(TopicSubscription)
        .where(TopicSubscription.user_id == owner, Topic.status == "active")
    ):
        follows.add(tid)
        if key:
            follows.add(key)
    reads = set(
        session.scalars(
            select(DocumentReceipt.content_id).where(
                DocumentReceipt.user_id == owner, DocumentReceipt.read_at >= anchor - timedelta(days=30)
            )
        )
    )
    events = (
        select(ReadingEvent.kind, ReadingEvent.dwell_ms, column, subtag, subject, doc["rec_features"])
        .select_from(ReadingEvent)
        .join(Content, Content.id == ReadingEvent.content_id)
        .join(
            ContentRevision,
            and_(
                ContentRevision.content_id == Content.id, ContentRevision.revision == Content.current_revision
            ),
        )
        .where(
            ReadingEvent.user_id == owner,
            ReadingEvent.created_at >= anchor - timedelta(days=14),
            Content.source == "platform",
            Content.status == "published",
            ReadingEvent.kind != "impression",
        )
        .order_by(ReadingEvent.created_at.desc())
        .limit(300)
    )
    recent = Counter()
    for kind, ms, col, tag, entity, features in session.execute(events):
        weight = min(3, (ms or 0) // 15000) if kind == "dwell" else WEIGHTS.get(kind, 0)
        for feature in feature_keys(features):
            recent[("feature", feature)] += weight
        for key in (col, tag, entity):
            if key:
                recent[key] += weight
    profile = session.get(ReaderSegment, owner)
    pinned = sorted((r for r in rows if r.pinned), key=lambda r: (r.published_at, r.id), reverse=True)
    return [[r.id, ["编辑置顶"]] for r in pinned] + order_rows(
        [r for r in rows if not r.pinned], owner, profile.segment if profile else None,
        follows, recent, reads, anchor, set(interests)
    )


def personalized_page(db, settings, base, owner, limit, cursor, fingerprint, anchor, interests):
    from .services import article_summary

    with db.session.begin() as session:
        if cursor:
            try:
                data = jwt.decode(cursor, settings.auth_secret, algorithms=["HS256"], audience="home-order")
                if data["filter"] != fingerprint:
                    raise ValueError
                snapshot = session.get(FeedSnapshot, str(UUID(data["snapshot"])))
                if not snapshot or snapshot.user_id != owner or snapshot.expires_at <= now():
                    raise ValueError
                entries = snapshot.content_ids
                offset = int(data["offset"])
            except (jwt.PyJWTError, ValueError, KeyError, TypeError) as exc:
                raise HTTPException(400, "推荐分页已过期，请刷新首页") from exc
        else:
            entries = ordered_ids(session, base, owner, anchor, interests)
            offset = 0
            snapshot = None
            session.execute(
                delete(FeedSnapshot).where(
                    FeedSnapshot.id.in_(
                        select(FeedSnapshot.id).where(FeedSnapshot.expires_at < now()).limit(100)
                    )
                )
            )
        items = []
        while offset < len(entries) and len(items) < limit:
            # A stale snapshot may contain many withdrawn rows. Refill in chunks
            # even when only one slot remains, advancing only past consumed IDs.
            size = max(20, limit) if offset else limit
            batch = entries[offset : offset + size]
            current = {
                c.id: (c, r)
                for c, r in session.execute(
                    base.where(Content.id.in_([x[0] for x in batch])).options(
                        load_only(
                            ContentRevision.content_id,
                            ContentRevision.revision,
                            ContentRevision.title,
                            ContentRevision.summary,
                            ContentRevision.subject_tags,
                            ContentRevision.as_of_date,
                        )
                    )
                )
            }
            for cid, reasons in batch:
                offset += 1
                if cid in current:
                    summary = article_summary(*current[cid])
                    summary.recommendation_reasons = reasons
                    items.append(summary)
                    if len(items) == limit:
                        break
        token = None
        if offset < len(entries):
            if not snapshot:
                snapshot = FeedSnapshot(
                    user_id=owner, content_ids=entries, expires_at=anchor + timedelta(hours=2)
                )
                session.add(snapshot)
                session.flush()
            token = jwt.encode(
                {
                    "aud": "home-order",
                    "filter": fingerprint,
                    "snapshot": snapshot.id,
                    "offset": offset,
                    "exp": int(snapshot.expires_at.timestamp()),
                },
                settings.auth_secret,
                algorithm="HS256",
            )
        return ArticlePage(items=items, next_cursor=token)
