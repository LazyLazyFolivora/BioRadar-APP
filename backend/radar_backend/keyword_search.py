"""Keyword search over visible local content and the upstream public search API."""

from urllib.parse import urlsplit

import httpx
from fastapi import HTTPException
from sqlalchemy import String, cast, func, or_, select, true
from sqlalchemy.dialects.postgresql import JSONB, JSONPATH

from .storage import Content, ContentRevision, UpstreamCardState
from .sync import upstream_namespace


def local_search(db, settings, owner, query, column, topic, limit):
    def text(field):
        return field.icontains(query, autoescape=True)
    articles = (
        select(Content, ContentRevision)
        .join(ContentRevision, (ContentRevision.content_id == Content.id)
              & (ContentRevision.revision == Content.current_revision))
        .where(
            or_(Content.source == "platform", Content.owner_user_id == owner),
            Content.status == "published",
            Content.published_at.is_not(None),
            or_(text(ContentRevision.title), text(ContentRevision.summary), text(ContentRevision.body),
                text(cast(ContentRevision.subject_tags, String))),
        )
    )
    if settings.environment == "production":
        articles = articles.where(Content.is_demo.is_(False))
    if column:
        articles = articles.where(ContentRevision.document_json.contains({"columns": [column]}))
    if topic:
        articles = articles.where(or_(cast(Content.topic_id, String) == topic,
            ContentRevision.document_json.contains({"upstream_topics": [topic]})))

    payload = UpstreamCardState.payload
    card_fields = [payload[key].as_string() for key in ("headline_template", "summary_zh", "key_point")]
    card_fields += [cast(payload[key], String) for key in ("tags", "subject_names")]
    card_fields += [cast(func.jsonb_path_query_array(payload, cast(path, JSONPATH)), String) for path in (
        "$.entity_tags[*].label", "$.commentary[*].title", "$.commentary[*].quote_original",
        "$.commentary[*].points_zh",
    )]
    cards = select(payload).where(
        UpstreamCardState.namespace == upstream_namespace(settings),
        UpstreamCardState.blocked.is_(False),
        payload["is_preview"].as_boolean().is_(False),
        payload["verify"]["allow_auto_publish"].as_boolean().is_(True),
        payload["card_type"].as_string() == "fact_card",
        or_(*(text(field) for field in card_fields)),
    )
    if column:
        cards = cards.where(UpstreamCardState.column_code == column)
    if topic:
        cards = cards.where(payload["topic_id"].as_string() == topic)
    with db.session() as session:
        results = [{
            "kind": row.kind, "id": row.id, "title": revision.title, "summary": revision.summary,
            "published_at": row.published_at,
        } for row, revision in session.execute(
            articles.order_by(Content.published_at.desc().nullslast(), Content.id).limit(limit)
        )]
        results.extend(card_result(card) for card in session.scalars(
            cards.order_by(UpstreamCardState.event_time.desc().nullslast(), UpstreamCardState.card_id).limit(limit)
        ))
    return results


def local_objects(db, settings, owner, query, limit):
    tags = func.jsonb_path_query(
        ContentRevision.document_json, cast("$.entity_tags[*]", JSONPATH)
    ).table_valued("tag").render_derived().lateral()
    tag = cast(tags.c.tag, JSONB)
    label = tag["label"].as_string()
    ident = tag["tag_id"].as_string()
    kind = tag["kind"].as_string()
    statement = (
        select(ident, label, kind).select_from(Content)
        .join(ContentRevision, (ContentRevision.content_id == Content.id)
              & (ContentRevision.revision == Content.current_revision))
        .join(tags, true())
        .where(Content.kind == "brief", Content.status == "published", Content.published_at.is_not(None),
               or_(Content.source == "platform", Content.owner_user_id == owner),
               ident.is_not(None), label.icontains(query, autoescape=True))
        .distinct().order_by(label, ident).limit(limit)
    )
    if settings.environment == "production":
        statement = statement.where(Content.is_demo.is_(False))
    with db.session() as session:
        return [{"tag_id": ident, "name": label, "object_layer": kind}
                for ident, label, kind in session.execute(statement)]


def card_result(card):
    return {
        "kind": "card", "id": card.get("card_id"),
        "title": card.get("title") or card.get("headline_template") or "上游卡片",
        "summary": card.get("key_point") or (card.get("fact") or {}).get("key_point") or card.get("summary_zh"),
        "published_at": card.get("event_time") or card.get("as_of"),
        "column_code": card.get("column_code"),
        "source_url": next((valid_url(ref.get("source_url") or ref.get("url"))
                            for ref in card.get("citations") or []
                            if valid_url(ref.get("source_url") or ref.get("url"))), None),
    }


def valid_url(value):
    if isinstance(value, str):
        try:
            url = urlsplit(value)
            if url.scheme in {"http", "https"} and url.hostname and not (url.username or url.password):
                return value
        except ValueError:
            pass
    return None


async def upstream_search(settings, query, scope, column, topic, limit, offset):
    origin = urlsplit(settings.hosted_upstream_url)
    authorization = next((value for key, value in settings.effective_mcp_headers().items()
                          if key.lower() == "authorization"), None)
    if (not authorization or origin.scheme not in {"https", "http"} or not origin.hostname
            or origin.username or origin.password or origin.path not in {"", "/"}
            or origin.query or origin.fragment):
        raise HTTPException(503, "上游搜索尚未配置")
    params = {"q": query, "scope": scope, "limit": limit, "offset": offset}
    if column:
        params["column_code"] = column
    if topic:
        params["topic_id"] = topic
    try:
        async with httpx.AsyncClient(
            base_url=origin.geturl(), headers={"Authorization": authorization},
            # Archive queries can take ~10 s. Keep connection and card timeouts short.
            timeout=httpx.Timeout(6, read=30 if scope == "archive" else 6),
            follow_redirects=False, trust_env=False,
        ) as client:
            response = await client.get("/api/v1/upstream/search", params=params)
            response.raise_for_status()
        data = response.json()
        if (not isinstance(data, dict) or data.get("status") != "ok" or data.get("scope") != scope
                or not isinstance(data.get("items"), list)):
            raise ValueError("Malformed upstream search")
        rows = [item for item in data["items"][:limit] if isinstance(item, dict)]
        if scope == "archive":
            items = [{
                "kind": "archive", "id": item.get("version_id"), "title": item.get("title") or "历史原件",
                "source_id": item.get("source_id"), "published_at": item.get("published_at"),
                "source_url": valid_url(item.get("source_url")),
            } for item in rows if item.get("version_id")]
        else:
            items = [card_result(item) for item in rows if item.get("card_id") and item.get("is_preview") is not True]
        return {"items": items, "total": data.get("total"), "has_more": data.get("has_more") is True}
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(502, "上游搜索暂不可用，请稍后重试") from exc
