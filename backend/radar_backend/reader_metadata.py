"""Project optional upstream v1.2 fields. Entity identities are never inferred."""

from datetime import datetime, timedelta, timezone

COMMENT_FIELDS = (
    "commentary_id",
    "author_name",
    "author_handle",
    "platform",
    "account_tier",
    "posted_at",
    "source_url",
    "quote_original",
    "points_zh",
    "stance",
    "has_image_unread",
)
LEAD_FIELDS = (
    "claim_zh",
    "claimed_by",
    "unverified_note",
    "alternatives",
    "confirm_if",
    "refute_if",
    "promoted_to_card_id",
    "lead_days",
)


def verification(cards):
    values = {(card.get("verify") or {}).get("biocheck_status") or "unknown" for card in cards}
    return next(iter(values)) if len(values) == 1 else "mixed" if values else "unknown"


def project_cards(cards):
    from .media import cards_media
    from .navigation import TOPIC_ALIASES
    tags, comments, mentions, labels, columns, leads = {}, {}, [], [], [], []
    topics = set()
    preprint = False
    for card in cards:
        for tag in card.get("entity_tags") or []:
            if isinstance(tag, dict) and all(
                isinstance(tag.get(k), str) and tag[k] for k in ("tag_id", "kind", "label")
            ):
                tags.setdefault(tag["tag_id"], {k: tag[k] for k in ("tag_id", "kind", "label")})
        for key, target in (("unlinked_mentions", mentions), ("tags", labels)):
            for value in card.get(key) or []:
                if isinstance(value, str) and value and value not in target:
                    target.append(value)
        column = card.get("column_code")
        if isinstance(column, str) and column and column not in columns:
            columns.append(column)
        for topic in [card.get("topic_id"), *(card.get("watchlist_ids") or [])]:
            if isinstance(topic, str) and 0 < len(topic) <= 128:
                topics.add(TOPIC_ALIASES.get(topic, topic))
        preprint |= bool(card.get("preprint_notice") or card.get("is_preprint") is True)
        for comment in card.get("commentary") or []:
            if isinstance(comment, dict) and isinstance(comment.get("commentary_id"), str):
                comments[comment["commentary_id"]] = {
                    **{k: comment[k] for k in COMMENT_FIELDS if k in comment},
                    "verify_status": "opinion_extracted_unverified",
                }
        if card.get("card_type") == "lead_card" and isinstance(card.get("lead"), dict):
            leads.append({k: card["lead"][k] for k in LEAD_FIELDS if k in card["lead"]})
    stats = [c["commentary_stats"] for c in cards if isinstance(c.get("commentary_stats"), dict)]
    first = cards[0] if cards else {}
    rank = first.get("rank_score")
    if rank is None:
        rank = (first.get("topic_fields") or {}).get("rank_score")
    return {
        "media": cards_media(cards),
        "verify_status": verification(cards),
        "rank_score": rank,
        "rec_features": cards[0].get("rec_features") if cards else None,
        "subtags": sorted({value for card in cards
                           if isinstance(value := (card.get("topic_fields") or {}).get("subtag"), str) and value}),
        "original_event_date": next((str(c["event_time"])[:10] for c in cards
                                       if c.get("_backfill") and c.get("event_time")), None),
        "backfill": any(bool(c.get("_backfill")) for c in cards),
        "entity_tags": list(tags.values()),
        "unlinked_mentions": mentions,
        "upstream_labels": labels,
        "columns": columns,
        "upstream_topics": sorted(topics),
        "preprint_notice": "预印本，未经同行评议" if preprint else None,
        "column_code": columns[0] if len(columns) == 1 else None,
        "card_kind": "lead"
        if any(c.get("card_type") == "lead_card" for c in cards)
        else "judgment"
        if any(c.get("card_type") == "judgment_card" for c in cards)
        else "fact",
        "commentary": list(comments.values()),
        "lead_notices": leads,
        "commentary_stats": {
            "primary_source_count": max([s.get("primary_source_count", 0) for s in stats] or [0]),
            "commentator_count": max(
                [len({(c.get("platform"), c.get("author_handle")) for c in comments.values()})]
                + [s.get("commentator_count", 0) for s in stats]
            ),
            "folded_mention_count": max([s.get("folded_mention_count", 0) for s in stats] or [0]),
        },
    }


def public_metadata(data, read_at=None):
    comments = data.get("commentary") or []
    unread = 0
    if read_at:
        for comment in comments:
            try:
                posted = datetime.fromisoformat(comment["posted_at"].replace("Z", "+00:00"))
                if posted.tzinfo is None:
                    posted = posted.replace(tzinfo=timezone(timedelta(hours=8)))
                unread += posted > read_at
            except (ValueError, KeyError, TypeError):
                pass  # An absent/invalid timestamp cannot establish that a comment is new.
    return {
        "original_event_date": data.get("original_event_date"),
        **({"byline": data["editorial_author"], "original_url": data["editorial_url"],
            "pinned": bool(data.get("editorial_pin"))} if data.get("editorial_author") else {}),
        "backfill": bool(data.get("backfill")),
        "subtags": data.get("subtags", []),
        "entity_tags": data.get("entity_tags", []),
        **({"column_code": data["column_code"]} if isinstance(data.get("column_code"), str) else {}),
        "card_kind": data.get("card_kind", "fact"),
        **({"kind": "judgment", "nature_label": "judgment", "judgment_state": data["judgment"].get("state")}
           if isinstance(data.get("judgment"), dict) else {}),
        "preprint_notice": data.get("preprint_notice"),
        "commentary_count": len(comments),
        "new_commentary_count": unread,
        "has_new_commentary": unread > 0,
    }


def social_blocks(data):
    return [
        {**lead, "block_id": f"lead-{i}", "type": "lead_notice"}
        for i, lead in enumerate(data.get("lead_notices", []))
    ] + [
        {**comment, "block_id": f"comment-{i}", "type": "expert_commentary"}
        for i, comment in enumerate(data.get("commentary", []))
    ]
