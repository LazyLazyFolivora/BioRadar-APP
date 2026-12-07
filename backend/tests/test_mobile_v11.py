import json
from datetime import datetime, timezone
from io import BytesIO
from pathlib import Path
from zipfile import ZipFile

from jsonschema import Draft7Validator
from sqlalchemy import func, select

from radar_backend.config import Budget, Configuration
from radar_backend.documents import document_lines, notify_publication, record_change
from radar_backend.errors import PipelineError
from radar_backend.generation import query
from radar_backend.storage import (
    Content,
    ContentCitation,
    ContentRevision,
    DocumentReceipt,
    Notification,
    Topic,
)

P = "/api/v1/mobile"


def contract_check(name, value):
    def nullable(schema):
        if isinstance(schema, list):
            return [nullable(item) for item in schema]
        if not isinstance(schema, dict):
            return schema
        converted = {key: nullable(item) for key, item in schema.items() if key != "nullable"}
        return {"anyOf": [converted, {"type": "null"}]} if schema.get("nullable") else converted

    contract = json.loads((Path(__file__).parent / "fixtures/mobile-v11-schemas.json").read_text("utf-8"))
    schema = {"$ref": f"#/components/schemas/{name}", "components": nullable(contract["components"])}
    Draft7Validator(schema).validate(value)


def seed(h, *, owner=None, report=False, topic=None):
    with h.db.session.begin() as session:
        if report and not topic:
            topic = Topic(source="platform", title="研究专题", prompt="研究问题")
            session.add(topic)
            session.flush()
        c = Content(
            kind="topic_report" if report else "brief",
            source="user" if owner else "platform",
            owner_user_id=owner,
            topic_id=topic.id if topic else None,
            dedupe_key="test",
            requested_at=datetime(2026, 12, 7, tzinfo=timezone.utc),
            published_at=datetime.now(timezone.utc),
        )
        session.add(c)
        session.flush()
        session.add(
            ContentRevision(
                content_id=c.id,
                revision=1,
                title="研究文章",
                summary="资料整理",
                body="正文",
                sections_json=[
                    {
                        "heading": "发生了什么",
                        "text": "第一段。\n第二段。",
                        "nature": "fact",
                        "citation_ids": ["upstream-1"],
                    }
                ],
            )
        )
        session.flush()
        session.add(
            ContentCitation(
                content_id=c.id,
                revision=1,
                citation_no=1,
                upstream_card_id="upstream-1",
                evidence_version_id="version-1",
                result_nature="fact",
                snapshot_json={
                    "source_name": "药审中心",
                    "support_level": "stated_plan",
                    "support_note": "公告仅披露计划。",
                },
            )
        )
        return c.id, topic


def test_document_contract_feedback_export_and_permissions(h):
    cid, _ = seed(h, owner="alice", report=True)
    result = h.client.get(f"{P}/reports/{cid}", headers=h.a)
    assert result.status_code == 200
    doc = result.json()["data"]
    contract_check("ReportDoc", doc)
    assert doc["doc_id"] == cid and doc["doc_type"] == "report" and doc["kind"] == "special"
    assert len(doc["blocks"]) == 3 and doc["toc"] == [{"block_id": "h0", "text": "发生了什么"}]
    assert "T" not in doc["published_at"] and len(doc["published_at"]) == 16
    assert doc["blocks"][1]["citation_ids"] == ["c1"]
    assert doc["citations"][0]["support_note"] == "公告仅披露计划。"
    assert "snapshot" not in doc["citations"][0]
    assert "checked_sentences" not in doc["verify"]
    for suffix in [f"/reports/{cid}", f"/reports/{cid}/export?format=docx"]:
        assert h.client.get(P + suffix, headers=h.b).status_code == 404
    mark = h.client.post(f"{P}/docs/{cid}/feedback", json={"mark": "useful"}, headers=h.a)
    assert mark.json()["data"]["my_mark"] == "useful"
    assert h.client.get(f"{P}/reports/{cid}", headers=h.a).json()["data"]["my_mark"] == "useful"
    assert h.client.post(f"{P}/docs/{cid}/feedback", json={"mark": "known"}, headers=h.b).status_code == 404
    assert h.client.post(f"{P}/docs/{cid}/feedback", json={"mark": None}, headers=h.a).status_code == 200
    exported = h.client.get(f"{P}/reports/{cid}/export?format=docx", headers=h.a)
    with ZipFile(BytesIO(exported.content)) as archive:
        assert "研究文章" in archive.read("word/document.xml").decode()
    assert "第一段" in h.client.get(f"{P}/reports/{cid}/export?format=md", headers=h.a).text


def test_withdrawal_retains_history_and_targeted_notifications(h):
    cid, _ = seed(h)
    h.client.get(f"{P}/articles/{cid}", headers=h.a)
    with h.db.session.begin() as session:
        content = session.get(Content, cid, with_for_update=True)
        content.status = "withdrawn"
        record_change(session, content, "withdrawal", "原件已更正。")
    notices = h.client.get(P + "/notifications", headers=h.a).json()["data"]["items"]
    assert len(notices) == 1 and notices[0]["type"] == "withdrawal"
    assert h.client.get(P + "/notifications", headers=h.b).json()["data"]["items"] == []
    detail = h.client.get(f"{P}/articles/{cid}", headers=h.a).json()["data"]
    contract_check("Doc", detail)
    contract_check("NoticeItem", notices[0])
    assert (
        detail["withdrawn"]
        and detail["revision"] == 2
        and detail["corrections"][0]["reason"] == "原件已更正。"
    )
    feed = h.client.get(P + "/feed", headers=h.a).json()["data"]
    contract_check("FeedItem", feed["items"][0])
    assert feed["items"][0]["withdrawn"] and feed["items"][0]["has_correction"]
    assert len(h.client.get(P + "/notifications", headers=h.a).json()["data"]["items"]) == 1
    h.client.post(P + "/notifications/read", json={"notice_ids": [notices[0]["notice_id"]]}, headers=h.b)
    assert h.client.get(P + "/notifications?unread_only=true", headers=h.a).json()["total"] == 1
    h.client.post(P + "/notifications/read", json={"all": True}, headers=h.a)
    assert h.client.get(P + "/notifications?unread_only=true", headers=h.a).json()["total"] == 0
    with h.db.session() as session:
        assert session.get(ContentRevision, (cid, 1)).body == "正文"
        assert session.get(ContentRevision, (cid, 2)).body == "正文"


def test_subscription_only_notifies_visible_content(h):
    cid, topic = seed(h, report=True)
    response = h.client.post(f"{P}/topics/{topic.id}/subscribe", headers=h.a, json={"push": True})
    assert response.json()["data"]["subscribed"]
    assert "系统推送未启用" in response.json()["data"]["effective_status_after_action"]
    private, _ = seed(h, owner="bob", report=True, topic=topic)
    with h.db.session.begin() as session:
        notify_publication(session, session.get(Content, private))
        notify_publication(session, session.get(Content, cid))
        notify_publication(session, session.get(Content, cid))
    notices = h.client.get(P + "/notifications", headers=h.a).json()["data"]["items"]
    assert len(notices) == 1 and notices[0]["doc_id"] == cid
    with h.db.session() as session:
        assert session.get(DocumentReceipt, ("alice", private)) is None
        assert session.scalar(select(func.count()).select_from(Notification)) == 1


def test_feed_page_filters_and_empty_capabilities(h):
    ids = {seed(h)[0] for _ in range(3)}
    seen = set()
    for page in (1, 2, 3):
        result = h.client.get(f"{P}/feed?page={page}&page_size=1", headers=h.a).json()
        assert result["total"] == 3
        seen.add(result["data"]["items"][0]["doc_id"])
    assert seen == ids
    assert h.client.get(P + "/feed?kind=alert", headers=h.a).json()["data"]["items"] == []
    assert h.client.get(P + "/feed?since=not-a-date", headers=h.a).status_code == 422
    assert h.client.get(P + "/judgments", headers=h.a).json()["data"]["items"] == []
    assert h.client.get(P + "/meta", headers=h.a).json()["data"]["contract_version"] == "v1.1"


def test_provenance_and_judgments_do_not_expose_unpublished_withdrawals(h):
    cid, _ = seed(h)
    assert h.client.get(P + "/provenance/version-1", headers=h.a).status_code == 200
    with h.db.session.begin() as session:
        content = session.get(Content, cid)
        content.status, content.published_at = "withdrawn", None
        revision = session.get(ContentRevision, (cid, 1))
        revision.document_json = {"judgment": {"judgment_id": "private-draft", "claim": "尚未发布"}}
    assert h.client.get(P + "/provenance/version-1", headers=h.a).status_code == 404
    assert h.client.get(P + "/judgments", headers=h.a).json()["data"]["items"] == []
    assert h.client.get(P + "/judgments/private-draft", headers=h.a).status_code == 404


async def test_query_follows_all_pages_and_reports_budget_or_loop(h):
    class Model:
        count = 0

        async def complete(self, *args, **kwargs):
            self.count += 1
            if self.count > 1:
                return {"content": '{"stop_reason":"evidence_sufficient"}'}
            return {
                "tool_calls": [
                    {
                        "id": "one",
                        "type": "function",
                        "function": {"name": "facts_fetch", "arguments": '{"mode":"profile"}'},
                    }
                ]
            }

    class MCP:
        settings = h.settings
        tools = {
            "facts_fetch": {
                "function": {
                    "name": "facts_fetch",
                    "parameters": {"properties": {"cursor": {"type": "string"}}},
                }
            }
        }

        def __init__(self, repeat=False):
            self.calls = []
            self.repeat = repeat

        async def list_tools(self):
            return list(self.tools.values())

        async def call(self, name, args):
            self.calls.append(dict(args))
            page = int(args.get("cursor", "1"))
            return {
                "ontology_envelope": {"status": "ok", "result_nature": "fact"},
                "items": [{"found": True, "title": f"第{page}页"}],
                "next_cursor": "2" if self.repeat else (str(page + 1) if page < 3 else None),
            }, False

    skill = Configuration(h.settings).select_skill("监管")
    mcp = MCP()
    result = await query(Model(), mcp, {"kind": "brief"}, skill, Budget(max_calls=6, max_seconds=10))
    assert len(mcp.calls) == 3 and len(result.cards) == 3
    assert not result.gaps and result.stop_reason == "evidence_sufficient"
    assert len(result.trace) == 3
    limited = await query(Model(), MCP(), {}, skill, Budget(max_calls=2, max_seconds=10))
    assert any("分页达到" in g for g in limited.gaps)
    loop = await query(Model(), MCP(repeat=True), {}, skill, Budget(max_calls=6, max_seconds=10))
    assert any("游标重复" in g for g in loop.gaps)
    assert len(loop.trace) == 2 and loop.stop_reason != "evidence_sufficient"
    assert json.dumps(loop.summary(), ensure_ascii=False)

    class FailingPage(MCP):
        async def call(self, name, args):
            if args.get("cursor"):
                raise PipelineError("mcp_schema_error", "后续页缺少结构化信封")
            return await super().call(name, args)

    failed = await query(Model(), FailingPage(), {}, skill, Budget(max_calls=6, max_seconds=10))
    assert len(failed.cards) == 1 and failed.stop_reason == "coverage_gap"
    assert any("读取失败" in g for g in failed.gaps)
    assert failed.trace[-1]["arguments"]["cursor"] == "2"
    assert len(failed.trace) == 2


def test_all_export_block_references_and_judgment_conditions():
    doc = {
        "title": "报告",
        "lead": "导语",
        "published_at": "2026-12-07 10:00",
        "blocks": [
            {"type": "paragraph", "text": "段落", "citation_ids": ["c1"]},
            {"type": "bullet_list", "items": [{"text": "列表", "citation_ids": ["c2"]}]},
            {"type": "stat_row", "items": [{"label": "人数", "value": "1.00", "citation_ids": ["c3"]}]},
            {"type": "table", "columns": ["字段"], "rows": [["值"]], "citation_ids": ["c4"]},
            {"type": "figure", "caption": "配图", "citation_id": "c5"},
            {"type": "judgment_box"},
        ],
        "judgment": {"claim": "需关注", "alternatives": ["其他解释"], "falsifiers": ["明确反证"]},
        "citations": [],
    }
    output = "\n".join(document_lines(doc))
    for cid in range(1, 6):
        assert f"[c{cid}]" in output
    assert "1.00" in output and "其他解释" in output and "明确反证" in output


def test_source_metadata_uses_coverage_dates_and_reader_labels():
    from radar_backend.reader_sources import source_metadata

    sources, missing, dates = source_metadata(
        {
            "sources_fresh_to": {"cde": "2026-12-05"},
            "sources_latest_fetched_at": {
                "cde": {"latest_fetched_at": "2026-12-07T01:00:00Z", "health_status": "healthy"}
            },
            "phase2b_slot_empty": [{"code": "nhsa_price_negotiation", "note": "slot_empty 内部字段"}],
        }
    )
    assert sources[0]["name"] == "国家药监局药品审评中心" and sources[0]["state"] == "active"
    assert dates["cde"] == "2026-12-05"
    assert missing[0]["name"] == "医保谈判价格与支付标准"
    assert "slot_empty" not in missing[0]["note"]
