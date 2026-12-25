"""Transactional inbox for MCP updates. Preview data never advances a live cursor."""

from __future__ import annotations

import asyncio
import logging
from urllib.parse import urlsplit, urlunsplit

import httpx
from sqlalchemy import select, text, tuple_

from .card_contract import CARD_TYPES, CARD_V13, CARD_VERSIONS, card_validator, event_timestamp
from .errors import PipelineError
from .evidence_adapter import envelope
from .storage import (
    AdminAudit,
    Content,
    ContentCitation,
    ContentRevision,
    DocumentChange,
    UpstreamCardState,
    UpstreamCursor,
    UpstreamEvent,
    now,
)
from .upstream import digest, normalized_status

PUBLICATION_LOCK = 48131621
logger = logging.getLogger(__name__)
INVALIDATING_NOTICES = {"correction", "retraction", "withdrawal", "lead_refuted_withdrawn"}


def metadata_only(old, new):
    """Display and ranking changes do not change the facts supporting an article."""
    ignored = {
        "internet_context", "mining_context", "rec_features", "rank_score", "rank_reasons",
        "display_title", "names", "numbers", "look_points", "web_suggested_title",
        "readers", "_backfill", "app_blocks", "mining",
        "seq",
        "revision",
        "card_revision",
        "upstream_namespace",
        "commentary",
        "commentary_stats",
        "entity_tags",
        "unlinked_mentions",
        "tags",
        "column_code",
        "watchlist_ids",
        "cover_media", "cover_media_sha256", "cover_media_url", "cover_media_caption",
        "cover_media_kind", "cover_media_license", "cover_media_attribution",
        "cover_media_id", "preprint_notice", "is_preprint",
    }
    def facts(card):
        result = {k: v for k, v in card.items() if k not in ignored}
        # A new navigation label can arrive on cards with no previous topic_fields.
        fields = result.get("topic_fields")
        if isinstance(fields, dict):
            result["topic_fields"] = {k: v for k, v in fields.items() if k != "subtag"}
            if not result["topic_fields"]:
                result.pop("topic_fields")
        return result

    return facts(old) == facts(new)


def upstream_namespace(settings):
    return digest([settings.mcp_mode, settings.mcp_url, settings.effective_mcp_headers()])


def assert_current_materials(session, cards):
    # Shared with commit/publication; sync takes the exclusive side of this lock.
    session.execute(text("SELECT pg_advisory_xact_lock_shared(:lock)"), {"lock": PUBLICATION_LOCK})
    references = [(card["upstream_namespace"], card["card_id"], str(card.get("card_revision", "")))
                  for card in cards if card.get("upstream_namespace")]
    if not references:
        return
    table = UpstreamCardState
    keys = {(namespace, key) for namespace, key, _ in references}
    states = {(row.namespace, row.card_id): row for row in session.execute(
        select(table.namespace, table.card_id, table.blocked, table.revision)
        .where(tuple_(table.namespace, table.card_id).in_(keys))
    )}
    for namespace, key, revision in references:
        state = states.get((namespace, key))
        if state and (state.blocked or state.revision != revision):
            raise PipelineError("upstream_material_changed", "引用的上游卡片已更正或撤回，需重新生成")


def cursor_state(db, namespace, consumer_id):
    with db.session() as session:
        row = session.get(UpstreamCursor, (namespace, consumer_id))
        return (row.committed_seq, row.acked_seq) if row else (0, 0)


def _validate_card(card, preview):
    if (
        not isinstance(card, dict)
        or type(card.get("seq")) is not int
        or card["seq"] <= 0
        or not isinstance(card.get("card_id"), str)
        or not card["card_id"].strip()
        or card.get("is_preview", preview) is not preview
        or not isinstance(card.get("schema_version"), str)
        or card.get("schema_version") not in CARD_VERSIONS
        or not isinstance(card.get("card_type"), str)
        or card.get("card_type") not in CARD_TYPES
    ):
        raise PipelineError("sync_schema_error", "增量卡片格式异常，未确认消费")
    if card["card_type"] == "update_notice_card":
        if not isinstance(card.get("original_card_id"), str) or not card["original_card_id"].strip():
            raise PipelineError("sync_schema_error", "更正通知缺少原卡号，未确认消费")
    elif not isinstance(card.get("revision"), (int, str)):
        raise PipelineError("sync_schema_error", "卡片缺少版本，未确认消费")
    if card["schema_version"] == CARD_V13:
        error = next(card_validator().iter_errors(card), None)
        if error is None:
            column = card.get("column_code")
            if column and column not in card_validator().schema["properties"]["column_code"]["x-known-values"]:
                logger.warning("unknown_column_accepted seq=%s column=%.80r", card["seq"], column)
            return
        logger.error("card_validation_failed seq=%s rule=%s path=%s extra_keys=%s",
                     card["seq"], error.validator, list(error.absolute_path),
                     sorted(set(card) - card_validator().schema["properties"].keys())[:15])
        raise PipelineError("sync_schema_error", "增量卡片未通过 v1.3 契约校验，未确认消费")


def ingest_page(db, namespace, consumer_id, since_seq, payload):
    cards = payload.get("cards")
    v13 = payload.get("schema_version") == CARD_V13
    preview = payload.get("is_preview", False if v13 else None)
    notices = payload.get("update_notices", [])
    plain_v13 = v13 and "status" not in envelope(payload)
    if (
        (not plain_v13 and normalized_status(payload) != "normal")
        or not isinstance(cards, list)
        or not isinstance(notices, list)
        or type(preview) is not bool
        or payload.get("consumer_id") != consumer_id
        or payload.get("mode") != "pull"
        or payload.get("since_seq") != since_seq
    ):
        raise PipelineError("sync_schema_error", "增量信封不符合已验证协议，未确认消费")
    # Backfilled cards can be older than since_seq. They never advance the live ACK.
    end = since_seq
    live, historical = [], []
    for card in cards:
        _validate_card(card, preview)
        if card["schema_version"] == CARD_V13 and card.get("_backfill") is True:
            if card["card_type"] == "update_notice_card":
                raise PipelineError("sync_schema_error", "通知不可作为回补卡")
            historical.append(card)
            continue
        live.append(card)
        if card["seq"] <= end:
            raise PipelineError("sync_schema_error", "增量卡片顺序异常，未确认消费")
        end = card["seq"]
    if payload.get("next_since_seq") != end and not (
        historical and payload.get("next_since_seq") == max([end, *(c["seq"] for c in historical)])
    ):
        raise PipelineError("sync_schema_error", "增量游标超过已收到的材料，未确认消费")
    events = {card["seq"]: card for card in live}
    for notice in notices:
        _validate_card(notice, preview)
        if notice["card_type"] != "update_notice_card" or events.setdefault(notice["seq"], notice) != notice:
            raise PipelineError("sync_schema_error", "独立追更通知格式异常，未确认消费")
    inserted = invalidated = 0
    with db.session.begin() as session:
        session.execute(text("SELECT pg_advisory_xact_lock(:lock)"), {"lock": PUBLICATION_LOCK})
        cursor = session.get(UpstreamCursor, (namespace, consumer_id))
        if not cursor:
            cursor = UpstreamCursor(
                namespace=namespace, consumer_id=consumer_id, committed_seq=0, acked_seq=0
            )
            session.add(cursor)
        if cursor.committed_seq != since_seq:
            raise PipelineError("sync_conflict", "另一轮同步已推进游标，请重试")
        # A historical copy must never overwrite a live card or replace a live rank.
        if not preview:
            for item in historical:
                if session.get(UpstreamCardState, (namespace,item["card_id"])) is None:
                    session.add(UpstreamCardState(namespace=namespace,card_id=item["card_id"],
                        last_seq=0,revision=str(item["revision"]),blocked=False,payload=item,
                        event_time=event_timestamp(item.get("event_time")),column_code=item.get("column_code")))
                    session.flush()
                    inserted+=1
        for _, card in sorted(events.items()):
            key = (namespace, consumer_id, preview, card["seq"])
            existing = session.get(UpstreamEvent, key)
            if existing:
                if existing.payload != card:
                    raise PipelineError("sync_conflict", "同一增量序号内容改变，未确认消费")
                continue
            session.add(
                UpstreamEvent(
                    namespace=namespace,
                    consumer_id=consumer_id,
                    is_preview=preview,
                    seq=card["seq"],
                    card_id=card["card_id"],
                    payload=card,
                )
            )
            inserted += 1
            if preview:
                continue
            notice = card["card_type"] == "update_notice_card"
            topic_fields = card.get("topic_fields") or {}
            notice_kind = card.get("notice_kind")
            metadata_notice = (
                notice_kind == "non_substantive_clarification"
                or topic_fields.get("revision_kind") == "non_substantive_metadata_update"
                or topic_fields.get("revision_note_zh") == "非实质更新"
            )
            closure = notice and notice_kind == "terminal_closure"
            if notice and card["schema_version"] == CARD_V13 and (metadata_notice or (
                not closure and notice_kind not in INVALIDATING_NOTICES
            )):
                if not metadata_notice and notice_kind not in {
                    "lead_promoted_to_official", "lead_promoted_to_literature",
                }:
                    logger.warning("未识别上游通知类别，按普通信息保留 card_id=%s", card["card_id"])
                continue
            target = card["original_card_id"] if notice else card["card_id"]
            state = session.get(UpstreamCardState, (namespace, target))
            if state and state.last_seq >= card["seq"]:
                continue
            previous_block = bool(state and state.blocked)
            previous_revision = state.revision if state else None
            if not closure:
                if state is None:
                    state = UpstreamCardState(namespace=namespace, card_id=target)
                    session.add(state)
                state.last_seq, state.payload = card["seq"], card
                state.blocked = notice or (
                    previous_block
                    and (previous_revision is None or previous_revision == str(card.get("revision")))
                )
                if not notice:
                    state.revision = str(card["revision"])
                    state.event_time = event_timestamp(card.get("event_time"))
                    state.column_code = card.get("column_code")
            if not notice and not state.blocked:
                from .direct_cards import sync_card

                sync_card(session, card, namespace)
            # A published direct-query card may predate this consumer's first pull.
            # Compare each citation even if no local state existed for the card.
            citations = session.scalars(
                select(ContentCitation)
                .join(Content, Content.id == ContentCitation.content_id)
                .where(ContentCitation.upstream_card_id == target, ContentCitation.revision == Content.current_revision)
            ).all()
            for citation in citations:
                if citation.snapshot_json.get("upstream_namespace") != namespace:
                    continue
                if not closure and not state.blocked and citation.snapshot_json.get("card_revision") == state.revision:
                    continue
                content = session.get(Content, citation.content_id, with_for_update=True)
                if content.current_revision != citation.revision or content.status == "withdrawn":
                    continue
                from .documents import record_change
                from .reader_metadata import project_cards
                from .upstream import extract_cards

                if closure:
                    details = {"upstream_notice_id": card["card_id"]}
                    if not session.scalar(select(DocumentChange.id).where(
                        DocumentChange.content_id == content.id, DocumentChange.details.contains(details),
                    ).limit(1)):
                        record_change(session, content, "terminal_closure", "所引用的事项已有终态结案。", details)
                    continue
                explicit_metadata_update = (
                    not notice and topic_fields.get("revision_kind") == "non_substantive_metadata_update"
                )
                updated_card = extract_cards({"cards": [card]})[0]
                updated_card["upstream_namespace"] = namespace
                if not state.blocked and (explicit_metadata_update or metadata_only(citation.snapshot_json, updated_card)):
                    record_change(
                        session, content, None,
                        "引用资料的评议、标签或配图已更新，正文内容未改变。",
                    )
                    session.flush()
                    current_citations = session.scalars(
                        select(ContentCitation)
                        .where(
                            ContentCitation.content_id == content.id,
                            ContentCitation.revision == content.current_revision,
                        )
                        .order_by(ContentCitation.citation_no)
                    ).all()
                    for current_citation in current_citations:
                        if current_citation.upstream_card_id == target:
                            current_citation.snapshot_json = updated_card
                            current_citation.upstream_card_revision = state.revision
                            current_citation.evidence_version_id = updated_card.get("evidence_version_id")
                    revision = session.get(ContentRevision, (content.id, content.current_revision))
                    revision.document_json = {
                        **(revision.document_json or {}),
                        **project_cards([c.snapshot_json for c in current_citations]),
                    }
                    continue
                content.status = "withdrawn"
                content.moderation_revision += 1
                record_change(
                    session,
                    content,
                    "withdrawal",
                    "所引用的资料已更新，本文暂时撤回，等待重新整理。",
                    {"event_key": card.get("event_key"), "field_diffs": card.get("field_diffs", [])},
                )
                invalidated += 1
                session.add(
                    AdminAudit(
                        actor="upstream-sync",
                        action="content.upstream_changed",
                        object_id=content.id,
                        details={
                            "card_id": target,
                            "seq": card["seq"],
                            "reason": "原材料变更，保留旧稿及引用快照，等待重新生成",
                        },
                    )
                )
        if not preview:
            cursor.committed_seq = end
        cursor.updated_at = now()
    return {
        "inserted": inserted,
        "invalidated": invalidated,
        "is_preview": preview,
        "committed_seq": since_seq if preview else end,
        "has_more": bool(payload.get("has_more")),
        "preview_notice": payload.get("preview_notice"),
    }


async def http_updates(settings, *, ack_seq=None, **params):
    origin = urlsplit(settings.mcp_url)
    if origin.scheme not in {"http", "https"} or not origin.hostname or origin.username or origin.password:
        raise PipelineError("sync_connection_invalid", "拉卡 HTTP 地址未配置")
    path = "/api/v1/upstream/updates" + ("/ack" if ack_seq is not None else "")
    url = urlunsplit((origin.scheme, origin.netloc, path, "", ""))
    try:
        async with httpx.AsyncClient(timeout=20, trust_env=False, follow_redirects=False,
                                     headers=settings.effective_mcp_headers()) as transport:
            response = await (transport.get(url, params=params) if ack_seq is None else
                              transport.post(url, json={**params, "ack_seq": ack_seq}))
            response.raise_for_status()
            payload = response.json()
            if not isinstance(payload, dict):
                raise ValueError("Invalid updates response")
            return payload
    except (ValueError, httpx.HTTPError) as exc:
        raise PipelineError("sync_http_unavailable", "上游拉卡或水位确认暂不可用", retryable=True) from exc


async def sync_configured_feed(db, settings, consumer_id, limit=20):
    if settings.upstream_updates_http:
        return await sync_once(db, settings, None, consumer_id, limit)
    from .upstream import connect_mcp

    async with connect_mcp(settings) as client:
        return await sync_once(db, settings, client, consumer_id, limit)


async def acknowledge(db, settings, client, consumer_id, committed):
    namespace = upstream_namespace(settings)
    local, confirmed = await asyncio.to_thread(cursor_state, db, namespace, consumer_id)
    if committed > local:
        raise PipelineError("sync_ack_unconfirmed", "水位尚未落库")
    if committed <= confirmed:
        return

    def save_ack(committed):
        with db.session.begin() as session:
            row = session.get(UpstreamCursor, (namespace, consumer_id), with_for_update=True)
            row.acked_seq = max(row.acked_seq, committed)

    receipt = await http_updates(settings, consumer_id=consumer_id, ack_seq=committed) if (
        client is None
    ) else await client.call(
        "updates_pull", {"consumer_id": consumer_id, "mode": "ack", "ack_seq": committed}
    )
    if (
        ("status" in envelope(receipt) and normalized_status(receipt) != "normal")
        or receipt.get("consumer_id") != consumer_id
        or receipt.get("mode") != "ack"
        or receipt.get("is_preview") is True
        or type(receipt.get("acked_seq")) is not int
        or receipt.get("acked_seq") != committed
    ):
        raise PipelineError("sync_ack_unconfirmed", "已落库，但上游未确认消费水位；下次重试确认")
    if receipt.get("dry_run"):
        # The student endpoint may accept a simulated write. Verify its own cursor.
        query = dict(consumer_id=consumer_id, since_seq=committed, limit=1)
        page = (await http_updates(settings, **query) if client is None
                else await client.call("updates_pull", {**query, "mode": "pull"}))
        if (
            page.get("consumer_id") != consumer_id or page.get("mode") != "pull"
            or page.get("since_seq") != committed or page.get("acked_seq") != committed
            or page.get("is_preview") is True
            or ("status" in envelope(page) and normalized_status(page) != "normal")
        ):
            raise PipelineError("sync_ack_unconfirmed", "回读未确认消费水位")
    await asyncio.to_thread(save_ack, committed)


async def sync_once(db, settings, client, consumer_id, limit=20):
    if not 1 <= len(consumer_id) <= 128 or not 1 <= limit <= 100:
        raise PipelineError("sync_arguments_invalid", "消费者编号或条数不合法")
    namespace = upstream_namespace(settings)

    committed, acknowledged = await asyncio.to_thread(cursor_state, db, namespace, consumer_id)
    if committed > acknowledged:
        await acknowledge(db, settings, client, consumer_id, committed)
    payload = await http_updates(settings, consumer_id=consumer_id, since_seq=committed, limit=limit) if (
        settings.upstream_updates_http
    ) else await client.call(
        "updates_pull",
        {
            "consumer_id": consumer_id,
            "mode": "pull",
            "since_seq": committed,
            "limit": limit,
            "response_format": "detailed",
        },
    )
    if settings.upstream_updates_http and "is_preview" not in payload:
        entries = [*payload.get("cards", []), *payload.get("update_notices", [])]
        if all(isinstance(item,dict) and item.get("is_preview") is False for item in entries):
            payload = {**payload, "is_preview": False}
    result = await asyncio.to_thread(ingest_page, db, namespace, consumer_id, committed, payload)
    if not result["is_preview"] and result["committed_seq"] > committed:
        await acknowledge(db, settings, client, consumer_id, result["committed_seq"])
    _, result["acked_seq"] = await asyncio.to_thread(cursor_state, db, namespace, consumer_id)
    return result
