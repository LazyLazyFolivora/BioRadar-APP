"""Transactional inbox for MCP updates. Preview data never advances a live cursor."""

from __future__ import annotations

from sqlalchemy import select, text

from .errors import PipelineError
from .storage import (
    AdminAudit,
    Content,
    ContentCitation,
    ContentRevision,
    UpstreamCardState,
    UpstreamCursor,
    UpstreamEvent,
    now,
)
from .upstream import digest, normalized_status

PUBLICATION_LOCK = 48131621


def metadata_only(old, new):
    """Only reader annotations may change without rewriting the supported article."""
    ignored = {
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
    }
    return {k: v for k, v in old.items() if k not in ignored} == {
        k: v for k, v in new.items() if k not in ignored
    }


def upstream_namespace(settings):
    return digest([settings.mcp_mode, settings.mcp_url, settings.effective_mcp_headers()])


def assert_current_materials(session, cards):
    # Shared with commit/publication; sync takes the exclusive side of this lock.
    session.execute(text("SELECT pg_advisory_xact_lock_shared(:lock)"), {"lock": PUBLICATION_LOCK})
    for card in cards:
        namespace = card.get("upstream_namespace")
        if not namespace:
            continue
        state = session.get(UpstreamCardState, (namespace, card["card_id"]))
        if state and (state.blocked or state.revision != str(card.get("card_revision", ""))):
            raise PipelineError("upstream_material_changed", "引用的上游卡片已更正或撤回，需重新生成")


def cursor_state(db, namespace, consumer_id):
    with db.session() as session:
        row = session.get(UpstreamCursor, (namespace, consumer_id))
        return (row.committed_seq, row.acked_seq) if row else (0, 0)


def ingest_page(db, namespace, consumer_id, since_seq, payload):
    cards = payload.get("cards")
    preview = payload.get("is_preview")
    if (
        normalized_status(payload) != "normal"
        or not isinstance(cards, list)
        or type(preview) is not bool
        or payload.get("consumer_id") != consumer_id
        or payload.get("mode") != "pull"
        or payload.get("since_seq") != since_seq
    ):
        raise PipelineError("sync_schema_error", "增量信封不符合已验证协议，未确认消费")
    end = since_seq
    for card in cards:
        if (
            not isinstance(card, dict)
            or type(card.get("seq")) is not int
            or card["seq"] <= end
            or not isinstance(card.get("card_id"), str)
            or not card["card_id"]
            or card.get("is_preview", preview) is not preview
            or card.get("schema_version") != "bioradar.upstream_card.v1"
            or card.get("card_type") not in {"fact_card", "judgment_card", "update_notice_card", "lead_card"}
        ):
            raise PipelineError("sync_schema_error", "增量卡片格式或顺序异常，未确认消费")
        if card["card_type"] == "update_notice_card" and (
            not isinstance(card.get("original_card_id"), str) or not card["original_card_id"].strip()
        ):
            raise PipelineError("sync_schema_error", "更正通知缺少原卡号，未确认消费")
        if card["card_type"] != "update_notice_card" and not isinstance(card.get("revision"), (int, str)):
            raise PipelineError("sync_schema_error", "卡片缺少版本，未确认消费")
        end = card["seq"]
    if payload.get("next_since_seq") != end:
        raise PipelineError("sync_schema_error", "增量游标超过已收到的材料，未确认消费")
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
        for card in cards:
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
            target = card["original_card_id"] if notice else card["card_id"]
            state = session.get(UpstreamCardState, (namespace, target))
            if state and state.last_seq >= card["seq"]:
                continue
            previous_block = bool(state and state.blocked)
            previous_revision = state.revision if state else None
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
            # A published direct-query card may predate this consumer's first pull.
            # Compare each citation even if no local state existed for the card.
            citations = session.scalars(
                select(ContentCitation).where(ContentCitation.upstream_card_id == target)
            ).all()
            for citation in citations:
                if citation.snapshot_json.get("upstream_namespace") != namespace:
                    continue
                if not state.blocked and citation.snapshot_json.get("card_revision") == state.revision:
                    continue
                content = session.get(Content, citation.content_id, with_for_update=True)
                if content.current_revision != citation.revision or content.status == "withdrawn":
                    continue
                from .documents import record_change
                from .reader_metadata import project_cards
                from .upstream import extract_cards

                updated_card = extract_cards({"cards": [card]})[0]
                updated_card["upstream_namespace"] = namespace
                if not state.blocked and metadata_only(citation.snapshot_json, updated_card):
                    record_change(session, content, "correction", "评议或标签已更新，正文内容未改变。")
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


async def sync_once(db, settings, client, consumer_id, limit=20):
    if not 1 <= len(consumer_id) <= 128 or not 1 <= limit <= 100:
        raise PipelineError("sync_arguments_invalid", "消费者编号或条数不合法")
    namespace = upstream_namespace(settings)

    async def ack(committed):
        receipt = await client.call(
            "updates_pull", {"consumer_id": consumer_id, "mode": "ack", "ack_seq": committed}
        )
        if (
            normalized_status(receipt) != "normal"
            or receipt.get("consumer_id") != consumer_id
            or receipt.get("mode") != "ack"
            or receipt.get("is_preview") is True
            or receipt.get("acked_seq") != committed
        ):
            raise PipelineError("sync_ack_unconfirmed", "已落库，但上游未确认消费水位；下次重试确认")
        with db.session.begin() as session:
            row = session.get(UpstreamCursor, (namespace, consumer_id), with_for_update=True)
            row.acked_seq = max(row.acked_seq, committed)

    committed, acknowledged = cursor_state(db, namespace, consumer_id)
    if committed > acknowledged:
        await ack(committed)
    payload = await client.call(
        "updates_pull",
        {
            "consumer_id": consumer_id,
            "mode": "pull",
            "since_seq": committed,
            "limit": limit,
            "response_format": "detailed",
        },
    )
    result = ingest_page(db, namespace, consumer_id, committed, payload)
    if not result["is_preview"] and result["committed_seq"] > committed:
        await ack(result["committed_seq"])
    result["acked_seq"] = cursor_state(db, namespace, consumer_id)[1]
    return result
