import asyncio
import os
import unittest
from contextlib import contextmanager
from datetime import timedelta
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch
from uuid import uuid4

import sqlalchemy as sa

from radar_backend.card_contract import BEIJING, CARD_V1
from radar_backend.config import Configuration, Settings
from radar_backend.content_moderation import ModerationHold
from radar_backend.errors import PipelineError
from radar_backend.jobs import Jobs
from radar_backend.production import check_release, enqueue, groups, load_sources, run_cycle
from radar_backend.storage import Base, Database, GenerationJob, Topic, now
from radar_backend.sync import cursor_state, ingest_page, upstream_namespace


@contextmanager
def jobs():
    if not os.getenv("RADAR_TEST_DATABASE_URL"):
        raise unittest.SkipTest("requires isolated PostgreSQL")
    admin = sa.create_engine(os.environ["RADAR_TEST_DATABASE_URL"])
    schema = "editorial_" + uuid4().hex
    with admin.begin() as c:
        c.execute(sa.schema.CreateSchema(schema))
    url = admin.url.update_query_dict({"options": "-csearch_path=" + schema})
    db = Database(url)
    try:
        Base.metadata.create_all(db.engine)
        settings = Settings(
            _env_file=None,
            auth_secret="x" * 44,
            mcp_mode="http",
            mcp_url="https://example.invalid/mcp",
            editorial_consumer="test",
            editorial_publication="auto",
            editorial_daily_reports=1,
            editorial_daily_briefs=2,
        )
        with db.session.begin() as session:
            session.add(
                Topic(source="platform", title="受理对照", prompt="受理", preset_key="editorial-cde-cases")
            )
        yield Jobs(db, Configuration(settings))
    finally:
        db.close()
        with admin.begin() as c:
            c.execute(sa.schema.DropSchema(schema, cascade=True))
        admin.dispose()


def card(i, col="regulatory"):
    return dict(
        card_id=f"c{i}",
        event_key=f"e{i}",
        seq=i,
        revision=1,
        schema_version=CARD_V1,
        event_time=(now() - timedelta(hours=2)).isoformat(),
        column_code=col,
        title=f"药物{i}申请获受理",
        entity_tags=[dict(kind="org", tag_id="org:1", label="甲公司")],
        is_preview=False,
        result_nature="fact",
        card_type="fact_card",
        citations=[dict(version_id=f"v{i}")],
        verify=dict(
            allow_auto_publish=True,
            mode="biocheck_live",
            biocheck_status="supported",
            receipt=dict(hard_fact_passed=True),
        ),
        confidence_parts=dict(fact_verification=dict(status="present")),
    )


def page(seq, cards):
    return dict(
        consumer_id="test",
        mode="pull",
        is_preview=False,
        since_seq=seq,
        next_since_seq=cards[-1]["seq"] if cards else seq,
        cards=cards,
        status="normal",
        has_more=False,
    )


class SelectionTests(unittest.TestCase):
    def test_groups_require_distinct_related_events(self):
        a, b = card(1), card(2)
        assert list(groups([a, b]))
        assert not list(groups([a, {**b, "event_key": "e1"}]))
        assert not list(groups([a, {**b, "entity_tags": []}]))

    def test_nested_card_layers_and_conflict_boundaries(self):
        from radar_backend.polish import reader_evidence
        data = dict(card(1), metrics={"items": [{"value": 5, "unit": "项"}]},
                    topic_fields={"look_points": [{"text": "已受理"}]},
                    mining={"ordinal_rank": {"status": "ok", "summary": "排序", "evidence_ids": ["e1"]},
                            "deal_amount": {"status": "ok", "summary": "冲突", "evidence_ids": ["e2"],
                                            "conflict_with_source": True},
                            "grilling_assessment": {
                                "evidence_grounding": {"sources": {"原1": {"kind": "source", "text": "已受理"}}},
                                "reader_implications": [{"persona": "研发", "so_what": "关注", "references": ["原1"]}]}},
                    internet_context={"points": [{"text": "报道", "evidence": [
                        {"url": "https://example.org/report", "quote": "引文"}, {"url": "javascript:alert(1)"}]}]})
        result = reader_evidence(data)
        layers = result["layers"]
        assert layers["L2_numbers"][0]["text"] == "5项"
        assert layers["L3_original_points"][0]["text"] == "已受理"
        assert [m["text"] for m in layers["L4_mining_and_graph"]["mined"]] == ["排序"]
        assert layers["L5_readers"][0]["role"] == "研发（推断）"
        assert result["web_references"] == [{"label":"W1", "quote":"引文", "url":"https://example.org/report"}]
        data["internet_context"]["points"][0]["comparison"] = "冲突"
        assert not reader_evidence(data)["layers"]["L5_readers"]

    def test_missing_citation_held(self):
        job = SimpleNamespace(kind="topic_report", input_json={"editorial_sources": [card(1), card(2)]})
        with self.assertRaises(ModerationHold):
            check_release(
                None,
                job,
                dict(
                    citations=[dict(card(1), evidence_version_id="v1")],
                    review=dict(supported=True),
                    is_demo=False,
                ),
            )


def lead(i):
    return dict(
        card(i, "frontline"),
        card_type="lead_card",
        result_nature="clue",
        state="open",
        lead=dict(claim_zh="据称双方拟开展合作", unverified_note="待核实", claimed_by="测试来源"),
        verify=dict(
            mode="social_opinion_only",
            status="opinion_extracted_unverified",
            biocheck_status="opinion_extracted_unverified",
            allow_auto_publish=False,
        ),
        citations=[dict(version_id=f"v{i}", source_url="https://example.org/source")],
    )


class ProductionTests(unittest.TestCase):
    def test_backfill_upgrades_a_generated_draft_and_keeps_the_old_revision(self):
        from radar_backend.card_contract import event_timestamp
        from radar_backend.direct_cards import backfill
        from radar_backend.storage import (
            Content,
            ContentCitation,
            ContentRevision,
            UpstreamCardState,
            UpstreamEvent,
        )
        from radar_backend.upstream import extract_cards

        jobs = self.jobs
        namespace = upstream_namespace(jobs.config.settings)
        complete = dict(
            card(1, "industry"),
            display_title="底座成品标题",
            mining={"grilling_assessment": {"core_zh": "底座直接生成的完整中文正文。"}},
        )
        content_id = str(uuid4())
        received_at = now()
        with jobs.db.session.begin() as session:
            session.add(
                UpstreamCardState(
                    namespace=namespace,
                    card_id="c1",
                    last_seq=1,
                    revision="1",
                    blocked=False,
                    payload=complete,
                    event_time=event_timestamp(complete["event_time"]),
                    column_code="industry",
                )
            )
            session.add(
                UpstreamEvent(
                    namespace=namespace,
                    consumer_id="test",
                    is_preview=False,
                    seq=1,
                    card_id="c1",
                    payload=complete,
                    received_at=received_at,
                )
            )
            session.add(
                Content(
                    id=content_id,
                    kind="brief",
                    source="platform",
                    requested_at=now(),
                    dedupe_key="old-draft",
                    status="draft",
                )
            )
            session.flush()
            session.add(
                ContentRevision(
                    content_id=content_id,
                    revision=1,
                    title="旧模型稿",
                    summary="旧摘要",
                    body="旧正文",
                    sections_json=[],
                )
            )
            session.flush()
            snapshot = dict(extract_cards({"cards": [complete]})[0], upstream_namespace=namespace)
            session.add(
                ContentCitation(
                    content_id=content_id,
                    revision=1,
                    citation_no=1,
                    upstream_card_id="c1",
                    upstream_card_revision="1",
                    result_nature="fact",
                    snapshot_json=snapshot,
                )
            )
        assert backfill(jobs.db, namespace)["upgraded"] == 1
        with jobs.db.session() as session:
            content = session.get(Content, content_id)
            old = session.get(ContentRevision, (content_id, 1))
            latest = session.get(ContentRevision, (content_id, content.current_revision))
            assert content.status == "published" and content.current_revision == 2
            assert content.published_at == received_at
            assert old.body == "旧正文"
            assert latest.title == "底座成品标题"
            assert latest.document_json["direct_card"]["kind"] == "upstream_direct"

    def test_complete_fact_card_is_published_directly_without_secondary_generation(self):
        from radar_backend.storage import Content, ContentCitation, ContentRevision, UpstreamEvent

        jobs = self.jobs
        namespace = upstream_namespace(jobs.config.settings)
        complete = dict(
            card(1, "industry"),
            display_title="完整成品卡标题",
            mining={
                "grilling_assessment": {
                    "core_zh": "底座已经生成完整的中文正文，不需要 APP 再改写。",
                    "reader_implications": [
                        {"persona": "药企研发", "question": "怎么看？", "so_what": "关注后续节点。"}
                    ],
                }
            },
        )
        ingest_page(jobs.db, namespace, "test", 0, page(0, [complete]))
        assert enqueue(jobs, namespace) == []
        with jobs.db.session() as session:
            assert session.scalar(sa.select(sa.func.count()).select_from(GenerationJob)) == 0
            content = session.scalar(sa.select(Content))
            revision = session.scalar(sa.select(ContentRevision))
            citation = session.scalar(sa.select(ContentCitation))
            event = session.scalar(sa.select(UpstreamEvent))
            assert content.status == "published"
            assert content.published_at == event.received_at
            assert revision.title == "完整成品卡标题"
            assert "底座已经生成完整的中文正文" in revision.body
            assert citation.snapshot_json["mining"]["grilling_assessment"]

    def test_complete_lead_card_publishes_directly_and_reaches_the_column_feed(self):
        from radar_backend.services import ContentService
        from radar_backend.storage import Content, ContentCitation, ContentRevision

        jobs = self.jobs
        namespace = upstream_namespace(jobs.config.settings)
        rich = dict(
            lead(1),
            column_code="industry",
            display_title="太阳制药完成收购欧加隆",
            mining={
                "grilling_assessment": {
                    "core_zh": "这是底座直接生成的完整中文正文。",
                    "reader_implications": [
                        {
                            "persona": "药企研发",
                            "question": "这笔交易意味着什么？",
                            "so_what": "需要关注整合后的现金流。",
                            "watch_next": "下一份季报。",
                        }
                    ],
                }
            },
            internet_context={"points": [{"text": "联网补充事实", "type": "事实"}]},
        )
        assert ingest_page(jobs.db, namespace, "test", 0, page(0, [rich]))["inserted"] == 1
        assert enqueue(jobs, namespace) == []  # already published directly; no second model rewrite
        with jobs.db.session() as session:
            content = session.scalar(sa.select(Content).where(Content.source == "platform"))
            revision = session.scalar(sa.select(ContentRevision).where(ContentRevision.content_id == content.id))
            citation = session.scalar(sa.select(ContentCitation).where(ContentCitation.content_id == content.id))
            assert content.status == "published"
            assert revision.title == "太阳制药完成收购欧加隆"
            assert [block["type"] for block in revision.document_json["blocks"]][:3] == [
                "coverage_note", "heading", "paragraph"
            ]
            assert citation.snapshot_json["mining"]["grilling_assessment"]["core_zh"] in revision.body
        feed = ContentService(jobs.db, jobs.config).page("reader", column="industry", brief_only=True)
        assert [item.title for item in feed.items] == ["太阳制药完成收购欧加隆"]

    def test_deepseek_editorial_queue(self):
        service = self.jobs
        service.config = Configuration(Settings.model_validate({
            **service.config.settings.model_dump(),
            "llm_mode": "deepseek", "llm_model": "deepseek-flash",
            "llm_base_url": "https://api.deepseek.com", "llm_tokenize_url": "",
            "deepseek_api_key": "test-provider-secret", "llm_json_mode": "json_object",
        }))
        ns = upstream_namespace(service.config.settings)
        ingest_page(service.db, ns, "test", 0, page(0, [card(1)]))
        ids = enqueue(service, ns)
        assert len(ids) == 1
        job = service.claim(ids[0])
        assert job.input_json["config"]["model"]["llm_mode"] == "deepseek"
        assert "test-provider-secret" not in repr(job.input_json)

    def test_backfill_refreshes_published_citation_without_notifying_readers(self):
        from radar_backend.storage import (
            Content,
            ContentCitation,
            ContentRevision,
            DocumentChange,
            DocumentReceipt,
            Notification,
            NotificationOutbox,
            UpstreamCardState,
        )
        from radar_backend.upstream import extract_cards

        db = self.jobs.db
        ns = upstream_namespace(self.jobs.config.settings)
        original = card(1)
        ingest_page(db, ns, "test", 0, page(0, [original]))
        snapshot = dict(extract_cards({"cards": [original]})[0], upstream_namespace=ns)
        cid = str(uuid4())
        with db.session.begin() as session:
            session.add(Content(id=cid, kind="brief", source="platform", requested_at=now(),
                                published_at=now(), dedupe_key="backfill"))
            session.flush()
            session.add(ContentRevision(content_id=cid, revision=1, title="标题", summary="摘要",
                                        body="原文", sections_json=[]))
            session.flush()
            session.add(DocumentReceipt(user_id="reader", content_id=cid, read_at=now()))
            session.add(ContentCitation(content_id=cid, revision=1, citation_no=1,
                                        upstream_card_id="c1", upstream_card_revision="1",
                                        result_nature="fact", snapshot_json=snapshot))
        updated = dict(original, seq=2, revision=2, internet_context={}, mining_context={},
                       rec_features={}, rank_score=1, rank_reasons=[], display_title="展示",
                       names=[], numbers=[], look_points=[], web_suggested_title="建议",
                       readers=[], _backfill=True, app_blocks=[], mining={})
        assert ingest_page(db, ns, "test", 1, page(1, [updated]))["invalidated"] == 0
        with db.session() as session:
            article = session.get(Content, cid)
            assert article.status == "published" and article.current_revision == 2
            assert not session.get(UpstreamCardState, (ns, "c1")).blocked
            assert session.get(ContentRevision, (cid, 2)).body == "原文"
            assert session.get(ContentCitation, (cid, 2, 1)).upstream_card_revision == "2"
            for table in (Notification, NotificationOutbox, DocumentChange):
                assert session.scalar(sa.select(table)) is None
        labeled = dict(updated, seq=3, revision=3, topic_fields={"subtag": "审评审批"})
        assert ingest_page(db, ns, "test", 2, page(2, [labeled]))["invalidated"] == 0
        with db.session() as session:
            assert session.scalar(sa.select(Notification)) is None
        changed = dict(labeled, seq=4, revision=4, key_point="实质变更")
        assert ingest_page(db, ns, "test", 3, page(3, [changed]))["invalidated"] == 1
        with db.session() as session:
            assert session.get(Content, cid).status == "withdrawn"
            assert session.scalar(sa.select(Notification.kind)) == "withdrawal"

    def test_feedback_outbox_idempotent_retry(self):
        from radar_backend.card_feedback import done, queue_feedback, reserve
        from radar_backend.storage import CardFeedbackDelivery, Content, ContentCitation, ContentRevision
        db=self.jobs.db
        cid=str(uuid4())
        with db.session.begin() as session:
            session.add(Content(id=cid,kind="brief",source="platform",requested_at=now(),
                                published_at=now(),dedupe_key="feedback"))
            session.flush()
            session.add(ContentRevision(content_id=cid,revision=1,title="标题",summary="摘要",
                                        body="正文",sections_json=[]))
            session.flush()
            for number in (1,2):
                session.add(ContentCitation(content_id=cid,revision=1,citation_no=number,
                    upstream_card_id=f"crd_{number}",upstream_card_revision="1",result_nature="fact",
                    snapshot_json={}))
            session.flush()
            assert not queue_feedback(session,"owner",cid,"wrong","crd_3")
            assert not queue_feedback(session,"owner",cid,"wrong")
            key=queue_feedback(session,"owner",cid,"wrong","crd_2")
            assert key and queue_feedback(session,"owner",cid,"wrong","crd_2")==key
        first=reserve(db)
        assert first["card_id"]=="crd_2" and not reserve(db)
        with db.session.begin() as session:
            session.get(CardFeedbackDelivery,key).due=now()-timedelta(seconds=1)
        assert reserve(db)==first
        done(db,key)
        assert not reserve(db)

    def test_backfill_excluded_from_ack_and_live_rank(self):
        from unittest.mock import patch

        from radar_backend.card_contract import CARD_V13
        from radar_backend.storage import UpstreamCardState
        from radar_backend.sync import cursor_state
        db = self.jobs.db
        base = dict(card(1), column_rank=5)
        historical = dict(card(2),schema_version=CARD_V13,_backfill=True)
        with patch("radar_backend.sync.card_validator") as validator:
            validator.return_value.iter_errors.side_effect=lambda c: iter(())
            batch = [base, historical, dict(historical,card_id="c1",seq=3,column_rank=1)]
            ingest_page(db,"ns","test",0,page(0,batch))
        assert cursor_state(db,"ns","test")== (1,0)
        with db.session() as session:
            assert session.get(UpstreamCardState,("ns","c1")).payload["column_rank"]==5
            assert session.get(UpstreamCardState,("ns","c2")).last_seq==0

    def test_frontline_manual_only(self):
        from fastapi import HTTPException

        from radar_backend.config import Skill
        from radar_backend.generation import Evidence, validate_draft
        from radar_backend.publication import check_publication
        from radar_backend.schemas import Draft
        from radar_backend.storage import Content, UpstreamCardState

        jobs = self.jobs
        settings = jobs.config.settings
        ns = upstream_namespace(settings)
        ingest_page(
            jobs.db,
            ns,
            "test",
            0,
            page(
                0,
                [
                    lead(1),
                    lead(2),
                    lead(3),
                    dict(lead(4), parse_gate_blocked=True),
                    dict(lead(5), state="closed"),
                    dict(lead(6), citations=[dict(version_id="v6")]),
                ],
            ),
        )
        ids = enqueue(jobs, ns)
        assert len(ids) == 1
        job = jobs.claim(ids[0])
        assert job.input_json["publication_mode"] == "manual"
        refs = job.input_json["editorial_sources"]
        assert refs[0]["card_id"] in {"c1", "c2", "c3"}
        assert not enqueue(jobs, ns, frontline_ids=[refs[0]["card_id"]])
        assert len(enqueue(jobs, ns, frontline_ids=["c1", "c2", "c3"])) == 1
        assert not enqueue(jobs, ns, frontline_ids=["c1", "c2", "c3"])
        with self.assertRaises(PipelineError):
            load_sources(jobs.db, settings, refs)
        cards = load_sources(jobs.db, settings, refs, frontline=True)
        draft = Draft(
            title="双方或将合作",
            summary="合作消息未经核实。",
            sections=[
                dict(
                    heading="线索",
                    text="据称双方拟开展合作。",
                    nature="clue",
                    citation_ids=[refs[0]["card_id"]],
                )
            ],
        )
        skill = Skill.model_validate(job.input_json["config"]["skill"])
        evidence = Evidence(cards=cards)
        with self.assertRaises(PipelineError):
            validate_draft(draft, evidence, skill, platform=True)
        assert validate_draft(draft, evidence, skill, platform=True, frontline=True) == cards
        draft.sections[0].nature = "fact"
        with self.assertRaises(PipelineError):
            validate_draft(draft, evidence, skill, platform=True, frontline=True)
        draft.sections[0].nature = "clue"
        assert jobs.finish(
            job,
            dict(
                draft=draft.model_dump(),
                citations=cards,
                is_demo=False,
                review=dict(supported=True, issues=[]),
                query=evidence.summary(),
            ),
        )
        with jobs.db.session.begin() as session:
            content = session.scalar(sa.select(Content))
            assert content.status == "draft" and not content.published_at
            with self.assertRaises(HTTPException):
                check_publication(session, content, settings)
            with self.assertRaises(HTTPException):
                check_publication(session, content, settings, automatic=True, acknowledge_lead=True)
            check_publication(session, content, settings, acknowledge_lead=True)
            session.get(UpstreamCardState, (ns, refs[0]["card_id"])).blocked = True
            session.flush()
            with self.assertRaises(HTTPException):
                check_publication(session, content, settings, acknowledge_lead=True)

    def setUp(self):
        self.jobs = self.enterContext(jobs())

    def test_editorial_ack_rechecks_dry_run_and_retries_committed_only(self):
        jobs = self.jobs
        settings = jobs.config.settings
        settings.editorial_ack = True
        ns = upstream_namespace(settings)

        def cursor():
            return cursor_state(jobs.db, ns, "test")

        receipt = dict(consumer_id="test", mode="ack", acked_seq=1, dry_run=True)

        async def confirm(_, **query):
            assert cursor() == (1, 0)
            assert query["consumer_id"] == "test"
            if "ack_seq" in query:
                assert query["ack_seq"] == 1
                return receipt
            assert query == dict(consumer_id="test", since_seq=1, limit=1)
            return dict(page(1, []), acked_seq=observed)

        observed = 0
        with patch("radar_backend.sync.http_updates", side_effect=confirm) as ack:
            with patch("radar_backend.production.http_updates", return_value=page(0, [dict(card(1), is_preview=True)])):
                with self.assertRaises(PipelineError):
                    asyncio.run(run_cycle(jobs))
                ack.assert_not_awaited()
            with patch("radar_backend.production.http_updates", return_value=page(0, [card(1)])):
                with self.assertRaises(PipelineError):
                    asyncio.run(run_cycle(jobs))
                assert cursor() == (1, 0)
            observed = 1
            with patch("radar_backend.production.http_updates", return_value=page(1, [])):
                asyncio.run(run_cycle(jobs))
            assert cursor() == (1, 1)
            assert ack.await_count == 4

    def test_special_topic_not_scheduled_as_home_news(self):
        special = dict(card(1), topic_id="glp1_metabolic")
        with patch("radar_backend.production.http_updates", return_value=page(0, [special])):
            assert asyncio.run(run_cycle(self.jobs)) == []

    def test_hourly_limits_and_revalidation(self):
        jobs = self.jobs
        settings = jobs.config.settings
        ns = upstream_namespace(settings)
        cards = [
            card(1),
            card(2),
            card(3, "research"),
            card(4, "clinical"),
            card(5, "pharmacy"),
            card(6, "industry"),
            card(7),
            card(8),
        ]
        with patch("radar_backend.production.http_updates", new=AsyncMock(return_value=page(0, cards))):
            ids = asyncio.run(run_cycle(jobs))
        assert len(ids) == 3
        assert cursor_state(jobs.db, ns, "test") == (8, 0)
        assert enqueue(jobs, ns) == []
        with jobs.db.session.begin() as session:
            rows = session.scalars(sa.select(GenerationJob)).all()
            assert sorted(j.kind for j in rows) == ["brief", "brief", "topic_report"]
            refs = next(j.input_json["editorial_sources"] for j in rows if j.kind == "topic_report")
            day = now().astimezone(BEIJING).replace(hour=0, minute=0, second=0, microsecond=0)
            for j in rows:
                j.status = "failed"
                j.created_at = day
        with patch("radar_backend.production.now", return_value=day + timedelta(hours=23)):
            assert enqueue(jobs, ns) == []
        with patch("radar_backend.production.now", return_value=day + timedelta(days=1)):
            assert len(enqueue(jobs, ns)) == 3
        assert len(load_sources(jobs.db, settings, refs)) == 2
        notice = dict(
            card(9),
            card_type="update_notice_card",
            notice_kind="withdrawal",
            original_card_id=refs[0]["card_id"],
        )
        ingest_page(jobs.db, ns, "test", 8, {**page(8, [notice]), "is_preview": False})
        with self.assertRaises(PipelineError):
            load_sources(jobs.db, settings, refs)

    def test_empty_unverified_and_preview(self):
        jobs = self.jobs
        rows = [
            dict(card(1), verify={}),
            dict(card(2), card_type="lead_card"),
            dict(card(3), is_preview=True),
        ]
        with patch("radar_backend.production.http_updates", new=AsyncMock(return_value=page(0, rows))):
            with self.assertRaises(PipelineError):
                asyncio.run(run_cycle(jobs))
        with patch("radar_backend.production.http_updates", new=AsyncMock(return_value=page(0, rows[:2]))):
            assert asyncio.run(run_cycle(jobs)) == []

    def test_home_subtags_and_cursor(self):
        from radar_backend.navigation import HOME_COLUMNS
        from radar_backend.services import ContentService
        from radar_backend.storage import Content, ContentCitation, ContentRevision

        service = ContentService(self.jobs.db, self.jobs.config)
        labels = [(c["column_code"], subtag) for c in HOME_COLUMNS for subtag in c["labels"]]
        assert len(labels) == 22
        with self.jobs.db.session.begin() as session:
            for column, label in labels:
                cid = str(uuid4())
                session.add(Content(id=cid, kind="brief", source="platform", requested_at=now(),
                                    published_at=now(), dedupe_key=cid))
                session.flush()
                session.add(ContentRevision(content_id=cid, revision=1, title=label, summary="摘要",
                                            body="正文", sections_json=[], document_json={"columns": [column]}))
                session.flush()
                session.add(ContentCitation(content_id=cid, revision=1, citation_no=1,
                                            upstream_card_id=cid, result_nature="fact",
                                            snapshot_json={"topic_fields":{"subtag":label},
                                                           "column_code":column, "tags":["化学药"]}))
        for column, label in labels:
            result = service.page("reader", column=column, label=label, brief_only=True)
            assert [i.title for i in result.items] == [label]
            assert label in result.available_labels
        first = service.page("reader", brief_only=True, limit=20)
        assert first.next_cursor and len(first.items) == 20
        second = service.page("reader", brief_only=True, limit=20, cursor=first.next_cursor)
        assert len(second.items) == 2 and second.next_cursor is None
        assert len({i.id for i in first.items + second.items}) == 22

    def test_no_default_daily_limit_and_frontline_facts(self):
        jobs = self.jobs
        jobs.config.settings.editorial_daily_briefs = None
        ns = upstream_namespace(jobs.config.settings)
        start = now().astimezone(BEIJING).replace(hour=0, minute=0, second=0, microsecond=0)
        cards = [dict(card(i, "frontline"), event_time=start.isoformat()) for i in range(1, 38)]
        ingest_page(jobs.db, ns, "test", 0, page(0, cards))
        count = 0
        for hour in range(5):
            tick = start + timedelta(hours=hour)
            with patch("radar_backend.production.now", return_value=tick):
                ids = enqueue(jobs, ns)
                count += len(ids)
                with jobs.db.session.begin() as session:
                    for job in session.scalars(sa.select(GenerationJob).where(GenerationJob.id.in_(ids))):
                        job.status = "failed"
                        job.created_at = tick
        assert count == 37

    def test_full_day_budget_across_restarts(self):
        jobs = self.jobs
        settings = jobs.config.settings
        settings.editorial_daily_reports = 15
        settings.editorial_daily_briefs = 30
        ns = upstream_namespace(settings)
        with jobs.db.session.begin() as session:
            for key in ("editorial-metabolic", "editorial-trials", "editorial-adc-landscape"):
                session.add(Topic(source="platform", title=key, prompt=key, preset_key=key))
        start = now().astimezone(BEIJING).replace(hour=0, minute=0, second=0, microsecond=0)
        cards = []
        for i in range(1, 101):
            col, name = [
                ("clinical", "ADC"),
                ("clinical", "肥胖"),
                ("clinical", "新登记"),
                ("regulatory", "申请获受理"),
                ("research", "科研"),
            ][i % 5]
            cards.append(dict(card(i, col), title=f"{name}{i}", event_time=start.isoformat()))
        ingest_page(jobs.db, ns, "test", 0, {**page(0, cards), "is_preview": False})
        for hour in range(24):
            tick = start + timedelta(hours=hour)
            with patch("radar_backend.production.now", return_value=tick):
                ids = enqueue(jobs, ns)
                with jobs.db.session.begin() as session:
                    for job in session.scalars(sa.select(GenerationJob).where(GenerationJob.id.in_(ids))):
                        job.status = "failed"
                        job.created_at = tick
                assert not enqueue(Jobs(jobs.db, jobs.config), ns)
        with jobs.db.session() as session:
            counts = session.execute(
                sa.select(GenerationJob.kind, sa.func.count()).group_by(GenerationJob.kind)
            )
            assert dict(counts.all()) == {"brief": 30, "topic_report": 15}
