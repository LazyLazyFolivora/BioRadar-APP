from radar_backend import direct_cards
from radar_backend.card_contract import CARD_V13


def complete_card(seq=8831, column="frontline"):
    return {
        "card_id": f"crd_direct_{seq}",
        "seq": seq,
        "revision": 2,
        "schema_version": CARD_V13,
        "card_type": "lead_card",
        "result_nature": "lead",
        "state": "open",
        "is_preview": False,
        "column_code": column,
        "topic_id": "news_home",
        "event_key": f"topic:news_home:{seq}",
        "event_time": "2026-12-16T00:51:07+00:00",
        "topic_fields": {"published_at": "2026-12-16", "subtag": None, "column_code": "news_home"},
        "display_title": "FDA受理Kyverna的miv-cel优先审评",
        "summary_zh": "英文社媒原始摘录",
        "fact": {"key_point": "原始事实", "version_id": "v1"},
        "lead": {
            "claim_zh": "社媒称FDA已受理",
            "claimed_by": "测试社媒",
            "unverified_note": "社媒线索，未经官方证实",
        },
        "verify": {
            "mode": "social_opinion_only",
            "status": "opinion_extracted_unverified",
            "biocheck_status": "opinion_extracted_unverified",
            "allow_auto_publish": False,
            "reason": "据社媒公开帖文，未经官方证实。",
        },
        "citations": [
            {
                "version_id": "v1",
                "source_id": "social_x",
                "source_url": "https://example.org/source",
                "quote": "原始引文",
            }
        ],
        "internet_context": {
            "points": [
                {"text": "联网补充事实", "type": "事实"},
                {"text": "与原件冲突的说法", "type": "推断", "comparison": "冲突"},
            ]
        },
        "mining": {
            "grilling_assessment": {
                "core_zh": "这是底座生成的完整中文正文。它保留所有事实与边界。",
                "reader_implications": [
                    {
                        "persona": "药企研发",
                        "question": "申报节点意味着什么？",
                        "so_what": "这是模型推断出的产业含义。",
                        "watch_next": "关注审评结论。",
                    }
                ],
            }
        },
        "rec_features": {"column_code": column, "weight": 2},
    }


def test_complete_upstream_card_projects_directly_with_original_layers():
    projected = direct_cards.project(complete_card())
    assert projected["title"] == "FDA受理Kyverna的miv-cel优先审评"
    assert projected["summary"].startswith("未核实｜")
    assert projected["document"]["card_kind"] == "lead"
    assert projected["document"]["direct_card"]["kind"] == direct_cards.DIRECT_KIND
    blocks = projected["document"]["blocks"]
    assert [block["type"] for block in blocks] == [
        "coverage_note",
        "heading",
        "paragraph",
        "heading",
        "bullet_list",
        "heading",
        "heading",
        "paragraph",
        "paragraph",
    ]
    assert blocks[2]["text"] == "这是底座生成的完整中文正文。它保留所有事实与边界。"
    assert blocks[4]["items"][1]["nature"] == "inference"
    assert "与原件不一致" in blocks[4]["items"][1]["text"]
    assert blocks[-1]["text"] == "接下来关注：关注审评结论。"
    assert projected["card"]["citations"][0]["quote"] == "原始引文"
    assert "联网补充" in projected["body"] and "读者拷问" in projected["body"]


def test_verified_multi_target_archive_uses_original_fact_block_only_for_backfill():
    verify = {
        "mode": "biocheck_live",
        "status": "supported",
        "biocheck_status": "supported",
        "allow_auto_publish": True,
    }
    card = {
        **complete_card(),
        "_backfill": True,
        "topic_id": "multi_target",
        "card_type": "fact_card",
        "result_nature": "fact",
        "verify": verify,
        "lead": {},
        "mining": {},
        "internet_context": {},
        "app_blocks": {"blocks": [{"block_type": "core_fact", "fact_sentence": "原始事实正文。"}]},
    }
    projected = direct_cards.project(card)
    assert projected["body"] == "原始事实正文。"
    assert projected["document"]["blocks"][1]["citation_ids"] == [card["card_id"]]
    for change in (
        {"_backfill": False}, {"topic_id": "news_home"}, {"card_type": "lead_card"},
        {"is_preview": True}, {"parse_gate_blocked": True}, {"state": "retracted"},
        {"citations": []}, {"app_blocks": {}}, {"verify": {**verify, "mode": "dry_run"}},
        {"verify": {**verify, "biocheck_status": "insufficient"}},
        {"verify": {**verify, "allow_auto_publish": False}},
    ):
        assert direct_cards.project({**card, **change}) is None, change


def test_a_card_without_complete_body_stays_on_the_existing_pipeline():
    card = complete_card()
    card["mining"] = {}
    card["fact"] = {}
    card["lead"] = {}
    card["summary_zh"] = ""
    assert direct_cards.project(card) is None


def test_overlong_title_is_truncated_for_the_revision_but_kept_in_the_original_projection():
    from radar_backend.storage import Content, now

    card = complete_card()
    card["display_title"] = "长标题" * 120
    projected = direct_cards.project(card)
    content = Content(
        id="content-id",
        kind="brief",
        source="platform",
        requested_at=now(),
        published_at=now(),
        dedupe_key="x",
    )
    revision = direct_cards._revision_for(content, projected, 1)
    assert len(revision.title) == 300
    assert revision.document_json["direct_card"]["original_title"] == card["display_title"]


def test_preview_or_blocked_cards_are_not_directly_published():
    assert direct_cards.project({**complete_card(), "is_preview": True}) is None
    assert direct_cards.project({**complete_card(), "parse_gate_blocked": True}) is None
    card = complete_card()
    card["verify"] = {**card["verify"], "biocheck_status": "blocked"}
    assert direct_cards.project(card) is None
