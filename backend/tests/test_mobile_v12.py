from datetime import timedelta
from urllib.parse import quote

from test_mobile_v11 import P, contract_check, seed

from radar_backend.documents import document_lines
from radar_backend.evidence_adapter import card_fields
from radar_backend.reader_metadata import project_cards, public_metadata
from radar_backend.storage import Content, ContentRevision, DocumentReceipt, now

TAG = {"tag_id": "org:registry_name:a b/研发", "kind": "org", "label": "示例公司"}


def card():
    return {
        "entity_tags": [TAG, TAG],
        "tags": ["药学与质量"],
        "column_code": "regulatory",
        "unlinked_mentions": ["未认准药物"],
        "card_type": "lead_card",
        "lead": {
            "claim_zh": "社媒提出一条线索",
            "claimed_by": "甲",
            "unverified_note": "未经官方证实",
            "alternatives": ["可能是计划"],
            "confirm_if": "出现公告",
            "refute_if": "官方否认",
            "promoted_to_card_id": None,
            "lead_days": None,
        },
        "commentary": [
            {
                "commentary_id": "x:1",
                "author_name": "甲",
                "author_handle": "@a",
                "platform": "x",
                "account_tier": "expert",
                "posted_at": now().isoformat(),
                "source_url": "https://example.org/post/1",
                "quote_original": "个人看法",
                "points_zh": ["有待进一步观察"],
                "stance": "question",
                "has_image_unread": True,
                "verify_status": "opinion_extracted_unverified",
            }
        ],
    }


def attach(h, cid, data):
    with h.db.session.begin() as session:
        session.get(ContentRevision, (cid, 1)).document_json = project_cards([data])


def test_tags_filters_privacy_and_unread_commentary(h):
    public, _ = seed(h)
    private, _ = seed(h, owner="alice")
    secret, _ = seed(h, owner="bob")
    for cid in (public, private, secret):
        attach(h, cid, card())
    with h.db.session.begin() as session:
        session.get(Content, public).status = "withdrawn"
        session.add(DocumentReceipt(user_id="alice", content_id=public, read_at=now() - timedelta(days=1)))
    path = P + "/tags/" + quote(TAG["tag_id"], safe="")
    response = h.client.get(path + "/feed?page_size=1", headers=h.a)
    assert response.status_code == 200, response.text
    assert response.json()["total"] == 2
    second = h.client.get(path + "/feed?page_size=1&page=2", headers=h.a).json()["data"]
    items = response.json()["data"]["items"] + second["items"]
    assert {i["doc_id"] for i in items} == {public, private}
    assert second["next_page"] is None
    item = next(i for i in items if i["doc_id"] == public)
    assert item["withdrawn"] and item["new_commentary_count"] == 1
    assert item["entity_tags"] == [TAG] and item["card_kind"] == "lead"
    contract_check("FeedItem", item)
    summary = h.client.get(path + "/summary", headers=h.a).json()
    assert summary["status"] == "normal" and summary["data"]["counts_by_column"]["regulatory"] == 2
    assert h.client.get(path + "/feed?column=unknown", headers=h.a).json()["total"] == 0
    assert h.client.get(P + "/feed?column=regulatory&label=药学与质量", headers=h.a).json()["total"] == 1
    assert h.client.get(P + "/feed?column=clinical&label=药学与质量", headers=h.a).json()["total"] == 0
    assert h.client.get(P + "/tags/unknown/feed", headers=h.a).json()["data"]["tag"]["label"] is None
    absent = h.client.get(P + "/tags/unknown/summary", headers=h.a).json()
    assert absent["status"] == "summary_unavailable" and absent["data"]["blocks"] == []
    doc = h.client.get(P + "/articles/" + public, headers=h.a).json()["data"]
    assert isinstance(doc["lead"], str)
    contract_check("Doc", doc)
    assert {b["type"] for b in doc["blocks"]} >= {"expert_commentary", "lead_notice"}
    assert doc["unlinked_mentions"] == ["未认准药物"]
    exported = "\n".join(document_lines(doc))
    assert "观点摘录，未核实" in exported and "未经官方证实" in exported
    assert "https://example.org/post/1" in exported
    after = h.client.get(path + "/feed", headers=h.a).json()["data"]["items"]
    assert not next(i for i in after if i["doc_id"] == public)["has_new_commentary"]
    assert h.client.get(path + "/feed").status_code == 401
    future = card()
    future["column_code"] = "future-column"
    attach(h, private, future)
    assert h.client.get(path + "/feed?column=future-column", headers=h.a).json()["total"] == 0
    assert h.client.get(path + "/feed", headers=h.a).json()["total"] == 2


def test_projection_open_enums_and_timezones():
    raw = card()
    raw["schema_version"] = "bioradar.upstream_card.v1"
    assert card_fields(raw, {})["entity_tags"] == raw["entity_tags"]
    projected = project_cards([raw, raw])
    assert len(projected["entity_tags"]) == len(projected["commentary"]) == 1
    raw["commentary_stats"] = {"primary_source_count": 1, "commentator_count": 5, "folded_mention_count": 4}
    assert project_cards([raw])["commentary_stats"]["commentator_count"] == 5
    projected["commentary"][0]["posted_at"] = "2026-12-08 10:00"
    from datetime import datetime, timezone

    assert public_metadata(projected, datetime(2026, 12, 8, 1, tzinfo=timezone.utc))["has_new_commentary"]
    assert not public_metadata(projected, datetime(2026, 12, 8, 3, tzinfo=timezone.utc))["has_new_commentary"]
    assert not public_metadata(projected)["has_new_commentary"]
    projected["commentary"][0]["posted_at"] = "bad"
    assert not public_metadata(projected, now())["has_new_commentary"]


def test_feed_cursor_keeps_same_order_as_first_page(h):
    first_id, _ = seed(h)
    second_id, _ = seed(h)
    first = h.client.get(P + "/feed?limit=1", headers=h.a).json()["data"]
    second = h.client.get(
        P + "/feed", params={"limit": 1, "cursor": first["next_cursor"]}, headers=h.a
    ).json()["data"]
    assert {first["items"][0]["doc_id"], second["items"][0]["doc_id"]} == {first_id, second_id}


def test_commentary_sync_preserves_text_and_immutable_history(h):
    from sqlalchemy import select
    from test_real_upstream import page, raw_card

    from radar_backend.storage import ContentCitation
    from radar_backend.sync import ingest_page, upstream_namespace
    from radar_backend.upstream import extract_cards

    namespace = upstream_namespace(h.settings)
    original = raw_card(entity_tags=[TAG])
    old = {**extract_cards(page([original]))[0], "upstream_namespace": namespace}
    cid, _ = seed(h)
    with h.db.session.begin() as session:
        citation = session.scalar(select(ContentCitation).where(ContentCitation.content_id == cid))
        citation.upstream_card_id = original["card_id"]
        citation.upstream_card_revision = "1"
        citation.snapshot_json = old
    h.client.get(P + "/articles/" + cid, headers=h.a)
    updated = raw_card(revision=2, entity_tags=[TAG], commentary=card()["commentary"])
    result = ingest_page(h.db, namespace, "test-consumer", 0, page([updated]))
    assert result["invalidated"] == 0
    with h.db.session() as session:
        content = session.get(Content, cid)
        assert content.status == "published" and content.current_revision == 2
        assert session.get(ContentRevision, (cid, 1)).body == session.get(ContentRevision, (cid, 2)).body
        assert session.get(ContentCitation, (cid, 1, 1)).snapshot_json == old
        assert session.get(ContentCitation, (cid, 2, 1)).snapshot_json["commentary"]
    doc = h.client.get(P + "/articles/" + cid, headers=h.a).json()["data"]
    assert doc["commentary_count"] == 1 and not doc["withdrawn"]
    # Actual evidence changes still withdraw the old article.
    changed = raw_card(seq=2, revision=3, headline_template="事实已变化")
    assert ingest_page(h.db, namespace, "test-consumer", 1, page([changed], since=1))["invalidated"] == 1
    # Lead cards are valid inbox events, not a fatal schema error.
    lead = raw_card(
        seq=3, revision=1, card_id="lead-2", card_type="lead_card", result_nature="lead", lead=card()["lead"]
    )
    assert ingest_page(h.db, namespace, "test-consumer", 2, page([lead], since=2))["inserted"] == 1
