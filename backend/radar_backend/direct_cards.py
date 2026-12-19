"""Publish complete upstream reader cards without a second model rewrite."""

from __future__ import annotations

import logging
import re
from datetime import datetime

from sqlalchemy import select

from .card_contract import app_blocks, event_timestamp
from .reader_metadata import project_cards
from .storage import (
    Content,
    ContentCitation,
    ContentRevision,
    UpstreamCardState,
    UpstreamEvent,
    new_id,
    now,
)
from .upstream import digest, extract_cards

log = logging.getLogger(__name__)
DIRECT_KIND = "upstream_direct"
BLOCKING_VERIFY = {"flagged", "insufficient", "blocked"}


def _text(value) -> str:
    return value.strip() if isinstance(value, str) else ""


def _has_han(value: str) -> bool:
    return bool(re.search(r"[\u4e00-\u9fff]", value))


def _first_sentence(value: str, limit: int = 180) -> str:
    text = " ".join(value.split())
    match = re.search(r"[。！？!?](?:[”」』）)]*)", text)
    result = text[:match.end()] if match else text
    return result if len(result) <= limit else result[: limit - 1].rstrip() + "…"


def _normal(card: dict) -> dict | None:
    try:
        extracted = extract_cards({"cards": [card]})
    except (KeyError, TypeError, ValueError):
        return None
    return extracted[0] if extracted else None


def _publish_time(card: dict, received_at: datetime | None = None) -> datetime:
    if received_at is not None:
        return received_at
    topic = card.get("topic_fields") if isinstance(card.get("topic_fields"), dict) else {}
    for value in (topic.get("published_at"), card.get("event_time"), card.get("as_of")):
        parsed = event_timestamp(value)
        if parsed:
            return parsed
    return now()


def _blocks(card: dict, core: str, implications: list, points: list) -> list[dict]:
    card_id = card["card_id"]
    lead = card.get("lead") if isinstance(card.get("lead"), dict) else {}
    verify = card.get("verify") if isinstance(card.get("verify"), dict) else {}
    is_lead = card.get("card_type") == "lead_card"
    blocks: list[dict] = []
    if is_lead:
        notice = _text(lead.get("unverified_note")) or _text(verify.get("reason")) or "该线索尚未核实"
        blocks.append({"type": "coverage_note", "text": notice})
    blocks.append({"type": "heading", "level": 1, "text": "核心内容"})
    blocks.append(
        {
            "type": "paragraph",
            "text": core,
            "nature": "judgment" if card.get("card_type") == "judgment_card" else "clue" if is_lead else "fact",
            "citation_ids": [card_id],
        }
    )
    if points:
        items = []
        for point in points:
            text = _text(point.get("text")) if isinstance(point, dict) else ""
            if not text:
                continue
            kind = _text(point.get("type"))
            prefix = "与原件不一致 · " if point.get("comparison") is not None else (
                f"{kind} · " if kind and kind not in {"事实", "fact"} else ""
            )
            items.append(
                {
                    "text": prefix + text,
                    "nature": "fact" if kind in {"", "事实", "fact"} and point.get("comparison") is None
                    else "inference",
                    "citation_ids": [card_id],
                }
            )
        if items:
            blocks.extend(
                [
                    {"type": "heading", "level": 1, "text": "联网补充"},
                    {"type": "bullet_list", "items": items},
                ]
            )
    if implications:
        blocks.append({"type": "heading", "level": 1, "text": "读者拷问"})
        for item in implications:
            if not isinstance(item, dict):
                continue
            question = _text(item.get("question"))
            persona = _text(item.get("persona"))
            answer = _text(item.get("so_what"))
            watch = _text(item.get("watch_next"))
            if question:
                blocks.append(
                    {
                        "type": "heading",
                        "level": 2,
                        "text": f"{persona}：{question}" if persona else question,
                    }
                )
            if answer:
                blocks.append(
                    {
                        "type": "paragraph",
                        "text": answer,
                        "nature": "inference",
                        "citation_ids": [card_id],
                    }
                )
            if watch:
                blocks.append(
                    {
                        "type": "paragraph",
                        "text": f"接下来关注：{watch}",
                        "nature": "inference",
                        "citation_ids": [card_id],
                    }
                )
    return blocks


def _sections(blocks: list[dict]) -> list[dict]:
    sections: list[dict] = []
    heading = ""
    for block in blocks:
        if block.get("type") == "heading":
            heading = block.get("text", "")
            continue
        pieces: list[str] = []
        if block.get("type") == "paragraph":
            pieces = [block.get("text", "")]
        elif block.get("type") == "bullet_list":
            pieces = [item.get("text", "") for item in block.get("items", []) if item.get("text")]
        elif block.get("type") == "coverage_note":
            pieces = [block.get("text", "")]
        if not pieces:
            continue
        sections.append(
            {
                "heading": heading or "说明",
                "text": "\n".join(pieces),
                "nature": block.get("nature", "inference"),
                "citation_ids": block.get("citation_ids", []),
            }
        )
    return sections


def _judgment(card):
    source = next(iter(app_blocks(card, "judgment")), None)
    if not source or not _text(source.get("claim")):
        return None
    result = {key: _text(source.get(key)) for key in (
        "claim", "why_flagged", "state", "methodology_note", "evidence_strength", "replay_status"
    )}
    for key in ("alternatives", "falsifiers"):
        lines = source.get(key)
        result[key] = [_text(line) for line in lines if _text(line)] if isinstance(lines, list) else []
    result["review_by"] = _text(source.get("review_due_date"))
    result["alert_level"] = _text(card.get("alert_level"))
    result["judgment_id"] = card["card_id"]
    return result


def project(card: dict) -> dict | None:
    """Project one complete upstream card into reader-facing APP content."""
    card = _normal(card)
    if not card:
        return None
    verify = card.get("verify") if isinstance(card.get("verify"), dict) else {}
    grilling = ((card.get("mining") or {}).get("grilling_assessment") or {})
    if not isinstance(grilling, dict):
        grilling = {}
    points = (card.get("internet_context") or {}).get("points") or []
    if not isinstance(points, list):
        points = []
    implications = grilling.get("reader_implications") or []
    if not isinstance(implications, list):
        implications = []
    core = _text(grilling.get("core_zh"))
    judgment = None
    if card.get("card_type") == "judgment_card":
        # Only replay verified, delivered alerts. Do not promote unverified leads to news.
        judgment = _judgment(card)
        if not judgment or verify.get("biocheck_status") != "supported" or verify.get("mode") == "dry_run":
            return None
        core = _text(next(iter(app_blocks(card, "core_fact")), {}).get("fact_sentence")) or judgment["claim"]
    fact = card.get("fact") if isinstance(card.get("fact"), dict) else {}
    lead = card.get("lead") if isinstance(card.get("lead"), dict) else {}
    if not core and (points or implications):
        core = _text(fact.get("key_point")) or _text(lead.get("claim_zh")) or _text(card.get("summary_zh"))
    # Older multi-target archives delivered the reader text only in the core_fact block.
    if (
        not core
        and card.get("_backfill") is True
        and card.get("topic_id") == "multi_target"
        and card.get("card_type") == "fact_card"
        and card.get("result_nature") == "fact"
        and card.get("state") == "open"
        and verify.get("mode") == "biocheck_live"
        and verify.get("biocheck_status") == "supported"
        and verify.get("status") == "supported"
        and verify.get("allow_auto_publish") is True
        and any(isinstance(c, dict) and _text(c.get("source_url")) for c in card.get("citations") or [])
    ):
        core = _text(next(iter(app_blocks(card, "core_fact")), {}).get("fact_sentence"))
    if not core:
        return None
    raw_status = verify.get("biocheck_status") or verify.get("status")
    status = card.get("verification_status") or raw_status or "pending"
    if (
        card.get("is_preview")
        or card.get("parse_gate_blocked")
        or card.get("card_type") == "update_notice_card"
        or status in BLOCKING_VERIFY
        or raw_status in BLOCKING_VERIFY
    ):
        return None

    title = (
        _text(card.get("display_title"))
        or _text(next(iter(app_blocks(card, "header")), {}).get("title"))
        or _text(card.get("title"))
        or _text(card.get("headline_template"))
        or _text(card.get("summary_zh"))
        or _first_sentence(core, 90)
    )
    summary_source = _text(card.get("summary_zh"))
    if not _has_han(summary_source):
        summary_source = core
    summary = _first_sentence(summary_source)
    is_lead = not judgment and (card.get("card_type") == "lead_card" or card.get("result_nature") == "clue")
    if is_lead:
        summary = "未核实｜" + summary

    blocks = _blocks(card, core, implications, points)
    if judgment:
        if core == judgment["claim"]:
            blocks = blocks[2:]
            blocks.insert(0, {"type": "judgment_box", "block_id": "judgment"})
        else:
            blocks.insert(2, {"type": "judgment_box", "block_id": "judgment"})
    document = {
        **project_cards([card]),
        **({"judgment": judgment, "upstream_topics": ["fixed_risk_signals"]} if judgment else {}),
        "blocks": blocks,
        "paragraph_trace": [],
        "direct_card": {
            "kind": DIRECT_KIND,
            "card_id": card["card_id"],
            "card_revision": card.get("card_revision"),
            "seq": card.get("seq"),
            "original_title": title,
        },
    }
    tags = []
    for value in [
        *[tag.get("label") for tag in card.get("entity_tags") or [] if isinstance(tag, dict)],
        *(card.get("tags") or []),
    ]:
        text = _text(value)
        if text and text not in tags:
            tags.append(text[:80])
    body = core
    if points:
        body += "\n\n联网补充\n" + "\n".join(
            f"- {_text(point.get('text'))}" for point in points
            if isinstance(point, dict) and _text(point.get("text"))
        )
    if implications:
        parts = []
        for item in implications:
            if not isinstance(item, dict):
                continue
            question = _text(item.get("question"))
            answer = _text(item.get("so_what"))
            if question and answer:
                parts.append(f"{question}\n{answer}")
            if watch := _text(item.get("watch_next")):
                parts.append(f"接下来关注：{watch}")
        if parts:
            body += "\n\n读者拷问\n" + "\n\n".join(parts)
    return {
        "title": title,
        "summary": summary,
        "body": body,
        "sections": _sections(blocks),
        "document": document,
        "tags": tags[:20],
        "as_of_date": card.get("as_of_date"),
        "published_at": _publish_time(card),
        "is_demo": bool(card.get("is_demo")),
        "card": card,
    }


def _revision_for(content: Content, projected: dict, revision: int) -> ContentRevision:
    return ContentRevision(
        content_id=content.id,
        revision=revision,
        title=projected["title"][:300],
        summary=projected["summary"],
        body=projected["body"],
        sections_json=projected["sections"],
        subject_tags=projected["tags"],
        as_of_date=projected["as_of_date"],
        coverage_json={
            "sources": {"upstream": [projected["card"].get("source_name") or "upstream"]},
            "gaps": [],
            "stop_reason": DIRECT_KIND,
            "is_demo": projected["is_demo"],
            "review": {"supported": True, "mode": DIRECT_KIND},
        },
        document_json=projected["document"],
    )


def _citation_for(content_id: str, revision: int, card: dict) -> ContentCitation:
    return ContentCitation(
        content_id=content_id,
        revision=revision,
        citation_no=1,
        upstream_card_id=card["card_id"],
        upstream_card_revision=card.get("card_revision"),
        evidence_version_id=card.get("evidence_version_id"),
        result_nature="judgment" if card.get("card_type") == "judgment_card" else card.get("result_nature") or "clue",
        snapshot_json=card,
    )


def _linked(session, namespace: str, card_id: str) -> tuple[Content, ContentRevision, ContentCitation] | None:
    row = session.execute(
        select(Content, ContentRevision, ContentCitation)
        .join(ContentRevision, (ContentRevision.content_id == Content.id)
              & (ContentRevision.revision == Content.current_revision))
        .join(ContentCitation, (ContentCitation.content_id == Content.id)
              & (ContentCitation.revision == Content.current_revision))
        .where(
            Content.source == "platform",
            ContentCitation.upstream_card_id == card_id,
            ContentCitation.snapshot_json["upstream_namespace"].as_string() == namespace,
        )
        .order_by(Content.requested_at.desc(), Content.id.desc())
        .limit(1)
    ).first()
    return tuple(row) if row else None


def sync_card(session, raw: dict, namespace: str) -> str:
    """Create or update the direct content for a card; return created/updated/skipped."""
    projected = project(raw)
    if not projected:
        return "skipped"
    card = {**projected["card"], "upstream_namespace": namespace}
    seq = card.get("seq")
    received_at = (
        session.scalar(
            select(UpstreamEvent.received_at)
            .where(
                UpstreamEvent.namespace == namespace,
                UpstreamEvent.is_preview.is_(False),
                UpstreamEvent.seq == seq,
            )
            .limit(1)
        )
        if isinstance(seq, int)
        else None
    )
    if received_at is not None:
        projected["published_at"] = received_at
    projected = {**projected, "card": card}
    existing = _linked(session, namespace, card["card_id"])
    if existing:
        content, current, _ = existing
        document = current.document_json or {}
        if not (document.get("direct_card") or {}).get("kind") == DIRECT_KIND:
            if content.status != "draft":
                return "generated"
            revision = content.current_revision + 1
            content.current_revision = revision
            content.moderation_revision += 1
            content.status = "published"
            content.published_at = projected["published_at"]
            content.dedupe_key = digest(["direct", card["card_id"]])
            session.add(_revision_for(content, projected, revision))
            session.flush()
            session.add(_citation_for(content.id, revision, card))
            return "upgraded"
        if document["direct_card"].get("card_revision") == card.get("card_revision"):
            if content.published_at != projected["published_at"]:
                content.published_at = projected["published_at"]
                return "updated"
            return "unchanged"
        if content.status not in {"draft", "published"}:
            return "unchanged"
        revision = content.current_revision + 1
        content.current_revision = revision
        content.moderation_revision += 1
        content.dedupe_key = digest(["direct", card["card_id"]])
        session.add(_revision_for(content, projected, revision))
        session.flush()
        session.add(_citation_for(content.id, revision, card))
        return "updated"

    content = Content(
        id=new_id(),
        kind="brief",
        source="platform",
        owner_user_id=None,
        topic_id=None,
        current_revision=1,
        status="published",
        requested_at=projected["published_at"],
        published_at=projected["published_at"],
        moderation_revision=1,
        input_scope={"direct_card": True, "upstream_seq": card.get("seq")},
        dedupe_key=digest(["direct", card["card_id"]]),
        is_demo=projected["is_demo"],
    )
    session.add(content)
    session.flush()
    session.add(_revision_for(content, projected, 1))
    session.flush()
    session.add(_citation_for(content.id, 1, card))
    return "created"


def backfill(db, namespace: str) -> dict[str, int]:
    """Project stored cards once; published or withdrawn generated content stays untouched."""
    counts = {"created": 0, "updated": 0, "upgraded": 0, "unchanged": 0, "generated": 0, "skipped": 0}
    with db.session.begin() as session:
        linked = {
            card_id: (content_id, status, direct, published_at)
            for card_id, content_id, status, direct, published_at in session.execute(
                select(
                    ContentCitation.upstream_card_id,
                    Content.id,
                    Content.status,
                    ContentRevision.document_json.has_key("direct_card"),
                    Content.published_at,
                )
                .join(Content, Content.id == ContentCitation.content_id)
                .join(
                    ContentRevision,
                    (ContentRevision.content_id == Content.id)
                    & (ContentRevision.revision == Content.current_revision),
                )
                .where(
                    Content.source == "platform",
                    ContentCitation.revision == Content.current_revision,
                    ContentCitation.snapshot_json["upstream_namespace"].as_string() == namespace,
                )
            )
        }
        received = {
            seq: received_at
            for seq, received_at in session.execute(
                select(UpstreamEvent.seq, UpstreamEvent.received_at).where(
                    UpstreamEvent.namespace == namespace,
                    UpstreamEvent.is_preview.is_(False),
                )
            )
        }
        rows = session.scalars(
            select(UpstreamCardState)
            .where(UpstreamCardState.namespace == namespace)
            .order_by(UpstreamCardState.last_seq)
        ).all()
        for row in rows:
            existing = linked.get(row.card_id)
            if existing:
                _, status, direct, published_at = existing
                if not direct and status != "draft":
                    counts["unchanged"] += 1
                    continue
                if direct and (received.get(row.last_seq) is None or published_at == received[row.last_seq]):
                    counts["unchanged"] += 1
                    continue
            if row.blocked or (row.payload or {}).get("card_type") == "update_notice_card":
                counts["skipped"] += 1
                continue
            outcome = sync_card(session, row.payload, namespace)
            counts[outcome] += 1
    log.info("direct_cards_backfill counts=%s", counts)
    return counts
