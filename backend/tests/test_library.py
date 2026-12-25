import importlib.util
import asyncio
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timedelta, timezone
from unittest.mock import patch
from uuid import uuid4

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi import HTTPException
from fastapi.testclient import TestClient

from radar_backend.api import create_app
from radar_backend.config import ROOT, Configuration, Settings
from radar_backend.jobs import Jobs
from radar_backend.library import CurateRequest, LibraryService
from radar_backend.runtime_config import sync_topics
from radar_backend.schemas import BriefChannelRequest, ResearchStartRequest
from radar_backend.research_start import start_research
from radar_backend.services import ContentService, TopicService
from radar_backend.storage import Base, Content, ContentCitation, ContentReuse, ContentRevision, Database, GenerationJob, Topic, now
from radar_backend.topic_schedule import TopicScheduleRequest


@unittest.skipUnless(os.environ.get("RADAR_TEST_DATABASE_URL"), "requires isolated PostgreSQL test URL")
class LibraryTests(unittest.TestCase):
    def setUp(self):
        self.admin = sa.create_engine(os.environ["RADAR_TEST_DATABASE_URL"])
        self.schema = "library_test_" + uuid4().hex
        with self.admin.begin() as connection:
            connection.execute(sa.schema.CreateSchema(self.schema))
        url = sa.engine.make_url(os.environ["RADAR_TEST_DATABASE_URL"]).update_query_dict({"options": "-csearch_path=" + self.schema})
        self.settings = Settings(_env_file=None, database_url=url.render_as_string(hide_password=False),
                                 auth_secret="library-test-" + "x"*40, llm_tokenize_url="", llm_mode="fixture")
        self.db = Database.from_settings(self.settings)
        Base.metadata.create_all(self.db.engine)
        self.config = Configuration(self.settings)
        self.jobs = Jobs(self.db, self.config)
        self.topics = TopicService(self.db, self.config, self.jobs)
        self.library = LibraryService(self.db)
        self.contents = ContentService(self.db, self.config)

    def tearDown(self):
        self.db.close()
        with self.admin.begin() as connection:
            connection.execute(sa.schema.DropSchema(self.schema, cascade=True))
        self.admin.dispose()

    def brief(self, owner="A", **kwargs):
        return self.library.save_brief(owner, BriefChannelRequest(title="ADC 动态", prompt="研究 ADC 监管进展", **kwargs))

    def start(self, **kwargs):
        payload = ResearchStartRequest(request_id=uuid4(), kind="brief", prompt="研究 ADC 监管进展", **kwargs)
        return start_research(self.db, self.config, self.jobs, "A", payload)

    def test_start_brief_is_one_submission_and_retry_is_idempotent(self):
        payload = ResearchStartRequest(request_id=uuid4(), kind="brief", prompt="研究 ADC 监管进展")
        first = start_research(self.db, self.config, self.jobs, "A", payload)
        self.assertIsNone(first.topic_id)
        with self.db.session.begin() as session:
            session.get(GenerationJob, first.id).status = "succeeded"
        again = start_research(self.db, self.config, self.jobs, "A", payload)
        self.assertEqual(first.id, again.id)
        with self.assertRaises(HTTPException) as conflict:
            start_research(self.db, self.config, self.jobs, "A", payload.model_copy(update={"prompt":"不同的问题"}))
        self.assertEqual(conflict.exception.status_code, 409)

    def test_start_automatic_brief_and_topic_rollback_on_submit_failure(self):
        job = self.start(date_range={"start":"2026-12-01", "end":"2026-12-10"},
                         schedule=TopicScheduleRequest(enabled=True, frequency="daily", hour=9, lookback_days=3))
        topic = self.topics.get(job.topic_id, "A")
        self.assertEqual(topic.lookback_days, 10)
        self.assertEqual(topic.schedule_config["lookback_days"], 10)
        self.assertTrue(topic.schedule_config["next_run_at"])
        with self.db.session() as session:
            count = session.scalar(sa.select(sa.func.count()).select_from(Topic))
        with patch.object(self.jobs, "submit", side_effect=HTTPException(429, "busy")):
            with self.assertRaises(HTTPException):
                self.start(schedule=TopicScheduleRequest(enabled=True, frequency="daily", hour=9))
        with self.db.session() as session:
            self.assertEqual(session.scalar(sa.select(sa.func.count()).select_from(Topic)), count)

    def test_failed_brief_retry_reuses_one_card_and_does_not_duplicate_schedule(self):
        first = self.start(title="我的监管快讯", scope={"space_code":"CN"},
                           date_range={"start":"2026-12-01", "end":"2026-12-10"},
                           schedule=TopicScheduleRequest(enabled=True, frequency="daily", hour=9))
        def retry_payload(**kwargs):
            return ResearchStartRequest(request_id=uuid4(), kind="brief", retry_job_id=first.id,
                                        prompt="研究 ADC 监管进展", **kwargs)
        with self.assertRaises(HTTPException) as still_queued:
            start_research(self.db, self.config, self.jobs, "A", retry_payload())
        self.assertEqual(still_queued.exception.status_code, 409)
        with self.db.session.begin() as session:
            session.get(GenerationJob, first.id).status = "failed"
        with self.assertRaises(HTTPException) as wrong_owner:
            start_research(self.db, self.config, self.jobs, "B", retry_payload())
        self.assertEqual(wrong_owner.exception.status_code, 404)
        retry = start_research(self.db, self.config, self.jobs, "A", retry_payload())
        replay = start_research(self.db, self.config, self.jobs, "A", retry_payload())
        self.assertEqual(retry.id, replay.id)
        self.assertEqual(retry.topic_id, first.topic_id)
        self.assertEqual(retry.input_json["brief_group_id"], first.id)
        self.assertEqual(retry.input_json["brief_title"], "我的监管快讯")
        self.assertEqual(retry.input_json["window"], first.input_json["window"])
        self.assertEqual(retry.input_json["scope"], {"space_code":"CN"})
        with self.db.session.begin() as session:
            self.assertEqual(session.scalar(sa.select(sa.func.count()).select_from(Topic)), 1)
            session.get(GenerationJob, retry.id).status = "failed"
        edited = ResearchStartRequest(request_id=uuid4(), kind="brief", retry_job_id=retry.id,
            prompt="研究 ADC 监管进展", date_range={"start":"2026-11-01", "end":"2026-12-10"})
        third = start_research(self.db, self.config, self.jobs, "A", edited)
        self.assertEqual(third.input_json["brief_group_id"], first.id)
        self.assertEqual(third.input_json["window"], edited.date_range.window())
        self.assertEqual(self.topics.get(first.topic_id, "A").schedule_config["lookback_days"], 10)

    def test_article_read_loads_one_revision_and_only_records_authorized_reads(self):
        from radar_backend.storage import DocumentReceipt, ReaderAction
        from test_hosted_v134 import token

        identity = self.source().id
        path = "/api/v1/mobile/articles/" + identity
        with TestClient(create_app(self.settings, self.db), base_url="https://testserver") as client:
            client.headers["Authorization"] = token(self.settings, "B")
            self.assertEqual(client.get(path).status_code, 404)
            client.headers["Authorization"] = token(self.settings, "A")
            self.assertEqual(client.get("/api/v1/mobile/reports/" + identity).status_code, 404)
            queries = []

            def capture(conn, cursor, statement, *args):
                if "FROM content_revisions" in statement:
                    queries.append(statement)

            sa.event.listen(self.db.engine, "before_cursor_execute", capture)
            try:
                response = client.get(path)
            finally:
                sa.event.remove(self.db.engine, "before_cursor_execute", capture)
            response.raise_for_status()
            self.assertEqual(response.json()["data"]["title"], "原文标题")
            self.assertEqual(len(queries), 1)
        with self.db.session() as session:
            receipts = session.scalars(sa.select(DocumentReceipt)).all()
            self.assertEqual([r.user_id for r in receipts if r.read_at], ["A"])
            self.assertEqual(session.scalars(sa.select(ReaderAction.user_id).where(
                ReaderAction.action == "history")).all(), ["A"])

    def test_report_toc_resolves_stored_blocks_without_ids(self):
        from test_hosted_v134 import token

        blocks = [
            {"type": "heading", "level": 1, "text": "核心内容"},
            {"type": "paragraph", "text": "正文"},
            {"type": "heading", "level": 2, "text": "进展", "block_id": None},
            {"type": "heading", "level": 1, "text": "参考资料", "block_id": "stored-0"},
            {"type": "paragraph", "text": "资料来源", "block_id": "stored-0"},
            {"type": "heading", "level": 1, "block_id": ""},
        ]
        with self.db.session.begin() as session:
            topic = Topic(source="platform", kind="topic_report", title="公开专题", prompt="研究进展")
            session.add(topic)
            session.flush()
            report = Content(kind="topic_report", source="platform", topic_id=topic.id,
                             requested_at=now(), published_at=now(), dedupe_key="report-blocks")
            session.add(report)
            session.flush()
            report_id = report.id
            session.add(ContentRevision(content_id=report_id, revision=1, title="专题报告", summary="摘要",
                                        body="正文", sections_json=[], document_json={"blocks": blocks}))
        with TestClient(create_app(self.settings, self.db), base_url="https://testserver") as client:
            client.headers["Authorization"] = token(self.settings, "reader-a")
            path = "/api/v1/mobile/reports/" + report_id
            response = client.get(path)
            response.raise_for_status()
            doc = response.json()["data"]
            ids = [block["block_id"] for block in doc["blocks"]]
            self.assertTrue(all(ids))
            self.assertEqual(len(set(ids)), len(blocks))
            self.assertEqual(ids[3], "stored-0")
            self.assertEqual(doc["toc"], [{"block_id": ids[0], "text": "核心内容"},
                                          {"block_id": ids[3], "text": "参考资料"}])
            self.assertEqual(client.get(path).json()["data"]["toc"], doc["toc"])
        with self.db.session() as session:
            self.assertEqual(session.get(ContentRevision, (report_id, 1)).document_json["blocks"], blocks)

    def test_new_report_plans_and_writes_without_separate_compile(self):
        from radar_backend.generation import Pipeline
        payload = ResearchStartRequest(request_id=uuid4(), kind="topic_report", prompt="研究 ADC 监管进展")
        submitted = start_research(self.db, self.config, self.jobs, "A", payload)
        job = self.jobs.claim(submitted.id)
        output = asyncio.run(Pipeline(self.settings, self.db).run(job.input_json, "A"))
        self.assertIn("draft", output)
        self.assertTrue(self.jobs.finish(job, output))
        with self.db.session() as session:
            finished = session.get(GenerationJob, job.id)
            self.assertIsNotNone(finished.result_content_id)
            self.assertEqual(session.get(Content, finished.result_content_id).kind, "topic_report")
            self.assertEqual(session.scalar(sa.select(sa.func.count()).select_from(GenerationJob)), 1)
        self.assertEqual(self.topics.list("B", view="mine"), [])

    def test_reader_topic_retains_requirements_and_window_when_retrying(self):
        payload = ResearchStartRequest(request_id=uuid4(), kind="topic_report", prompt="比较 ADC 管线",
            additional_requirements="关注中国市场", date_range={"start":"2021-01-01", "end":"2026-12-10"})
        first = start_research(self.db, self.config, self.jobs, "A", payload)
        with self.db.session.begin() as session:
            session.get(GenerationJob, first.id).status = "failed"
        retry = self.topics.run(first.topic_id, "A", "retry-reader")
        self.assertEqual(retry.topic_id, first.topic_id)
        self.assertEqual(retry.input_json["window"], first.input_json["window"])
        self.assertEqual(retry.input_json["prompt"], first.input_json["prompt"])
        self.assertIn("关注中国市场", retry.input_json["prompt"])
        self.assertEqual(self.topics.run(first.topic_id, "A", "double-click").id, retry.id)
        unrestricted = start_research(self.db, self.config, self.jobs, "A",
            ResearchStartRequest(request_id=uuid4(), kind="topic_report", prompt="比较历史管线"))
        self.assertIsNone(unrestricted.input_json["window"])

    def test_notification_continuation_survives_deletes_and_new_arrivals(self):
        from test_hosted_v134 import token
        from radar_backend.storage import Notification

        stamp = now()
        with self.db.session.begin() as session:
            article = Content(kind="brief", source="platform", requested_at=stamp,
                              published_at=stamp, dedupe_key="notice")
            session.add(article)
            session.flush()
            for i in range(5):
                session.add(Notification(user_id="A", event_key=str(i), content_id=article.id,
                                         kind="correction" if i < 2 else "topic_update",
                                         title=str(i), summary="", created_at=stamp))

        path = "/api/v1/mobile/notifications"
        with TestClient(create_app(self.settings, self.db)) as client:
            client.headers["Authorization"] = token(self.settings, "A")
            original = client.get(path).json()["data"]["items"]
            first = client.get(path, params={"page_size": 2}).json()["data"]
            self.assertEqual(first["next_page"], 2)
            self.assertEqual(first["items"], original[:2])
            anchor = first["items"][-1]["notice_id"]
            self.assertEqual(client.post(f"{path}/{anchor}/dismiss").status_code, 200)
            second = client.get(path, params={"after_id": anchor, "page_size": 2}).json()["data"]
            self.assertEqual(second["items"], original[2:4])
            self.assertEqual(first["next_after_id"], anchor)
            with self.db.session.begin() as session:
                session.add(Notification(user_id="A", event_key="new", kind="calendar_due",
                                         title="new", summary="", created_at=stamp + timedelta(seconds=1)))
            last = client.get(path, params={"after_id": second["next_after_id"], "page_size": 2}).json()["data"]
            self.assertEqual(last["items"], original[4:])
            self.assertIsNone(last["next_after_id"])
            client.headers["Authorization"] = token(self.settings, "B")
            self.assertEqual(client.get(path, params={"after_id": anchor}).status_code, 404)

    def test_batch_delivery_keeps_reads_and_dismissed_corrections(self):
        from radar_backend.documents import receive_many
        from radar_backend.storage import DocumentChange, DocumentReceipt, Notification, ReaderAction

        with self.db.session.begin() as session:
            cards = [Content(kind="brief", source="platform", requested_at=now(),
                             published_at=now(), dedupe_key=str(i)) for i in range(36)]
            session.add_all(cards)
            session.flush()
            ids = [card.id for card in cards]
            session.add(DocumentChange(content_id=ids[1], revision=1, kind="correction",
                                       summary="更正", reason="修订"))
        with self.db.session.begin() as session:
            receive_many(session, "A", ids + ids[:1])
            self.assertEqual(session.scalar(sa.select(sa.func.count()).select_from(DocumentReceipt)), 36)
            notice = session.scalars(sa.select(Notification)).one()
            self.assertEqual(notice.content_id, ids[1])
            notice.dismissed = True
            receive_many(session, "A", ids[:1], read=True)
        with self.db.session.begin() as session:
            receive_many(session, "A", reversed(ids))
            self.assertTrue(session.scalars(sa.select(Notification)).one().dismissed)
            self.assertEqual(session.scalars(sa.select(ReaderAction)).one().content_id, ids[0])
            self.assertIsNotNone(session.get(DocumentReceipt, ("A", ids[0])).read_at)
            self.assertIsNone(session.get(DocumentReceipt, ("A", ids[1])).read_at)

    def test_topic_previews_match_individual_pages_in_one_query(self):
        from radar_backend.topic_directory import topic_previews

        with self.db.session.begin() as session:
            topics = [Topic(source="platform", kind="topic_report", title=str(i), prompt="公开需求")
                      for i in range(3)]
            session.add_all(topics)
            session.flush()
            first, empty, last = sorted((t.id for t in topics), reverse=True)
            for i, topic_id in enumerate([first, last, first, first, last]):
                content = Content(kind="topic_report", topic_id=topic_id, dedupe_key=str(i),
                    source="user" if i == 3 else "platform", owner_user_id="B" if i == 3 else None,
                    status="withdrawn" if i == 2 else "published",
                    requested_at=now() - timedelta(hours=5-i),
                    published_at=now() + timedelta(days=1) if i == 4 else now())
                session.add(content)
                session.flush()
                session.add(ContentRevision(content_id=content.id, revision=1, title=str(i),
                                            summary="摘要", body="正文", sections_json=[]))
        ids = [first, empty, last]
        expected = [item for key in ids for item in
                    self.contents.page("A", topic_id=key, limit=1, include_withdrawn=True).items]
        statements = []
        def record(conn, cursor, statement, *args):
            statements.append(statement)
        sa.event.listen(self.db.engine, "before_cursor_execute", record)
        try:
            items = topic_previews(self.db, self.settings, "A", ids)
        finally:
            sa.event.remove(self.db.engine, "before_cursor_execute", record)
        self.assertEqual(len(statements), 1)
        self.assertEqual([item.title for item in items], ["2", "1"])
        self.assertEqual(items, expected)

    def test_reader_directory_state_privacy_publication_and_paging(self):
        from radar_backend.topic_directory import reader_directory
        from radar_backend.storage import TopicSubscription, UserContentReview
        def directory(owner="A", view="mine", **kwargs):
            return reader_directory(self.db, self.config, owner, view=view, **kwargs)
        payload = ResearchStartRequest(request_id=uuid4(), kind="topic_report", prompt="比较 ADC 管线")
        job = start_research(self.db, self.config, self.jobs, "A", payload)
        self.assertEqual(directory()["live_topics"][0]["latest_job"]["status"], "queued")
        self.assertIsNone(directory()["live_topics"][0]["latest_report"])
        self.assertEqual(directory("B")["live_topics"], [])
        with self.db.session.begin() as session:
            public = Topic(source="platform", kind="topic_report", title="公开专题", prompt="公开需求")
            empty = Topic(source="platform", kind="topic_report", title="空专题", prompt="公开需求")
            session.add_all([public, empty]); session.flush()
            session.add(TopicSubscription(topic_id=public.id, user_id="A", push=True))
            private = Content(kind="topic_report", source="user", owner_user_id="A", topic_id=job.topic_id,
                requested_at=now(), published_at=now(), dedupe_key="private-report")
            session.add(private); session.flush()
            session.add(ContentRevision(content_id=private.id, revision=1, title="我的报告", summary="摘要", body="正文", sections_json=[]))
            row = session.get(GenerationJob, job.id)
            row.status, row.result_content_id = "succeeded", private.id
        mine = directory()["live_topics"]
        self.assertEqual(len(mine), 1)  # Following public topics must not pollute My Topics.
        self.assertEqual(mine[0]["latest_report"]["doc_id"], private.id)
        self.assertEqual(mine[0]["publication_status"], "pending")
        self.assertEqual(directory(view="recommended")["live_topics"], [])
        with self.db.session.begin() as session:
            session.add(UserContentReview(content_id=private.id, content_revision=1, status="rejected", actor="editor"))
        self.assertEqual(directory()["live_topics"][0]["publication_status"], "rejected")
        with self.db.session.begin() as session:
            copy = Content(kind="topic_report", source="platform", topic_id=public.id,
                requested_at=now(), published_at=now(), dedupe_key="copy")
            session.add(copy); session.flush()
            session.add(ContentRevision(content_id=copy.id, revision=1, title="公开报告", summary="摘要", body="正文", sections_json=[]))
            session.flush()
            session.add(ContentReuse(content_id=copy.id, source_content_id=private.id, source_revision=1, approved_by="editor"))
            session.get(UserContentReview, (private.id, 1)).status = "approved"
        recommendations = directory("B", view="recommended")["live_topics"]
        self.assertEqual([r["latest_report"]["doc_id"] for r in recommendations], [copy.id])
        self.assertIsNone(recommendations[0]["latest_job"])
        status_queries = []

        def capture(conn, cursor, statement, *args):
            if "user_content_reviews" in statement or "content_reuses" in statement:
                status_queries.append(statement)

        sa.event.listen(self.db.engine, "before_cursor_execute", capture)
        try:
            self.assertEqual(directory()["live_topics"][0]["publication_status"], "published")
        finally:
            sa.event.remove(self.db.engine, "before_cursor_execute", capture)
        self.assertEqual(len(status_queries), 1)
        self.assertNotIn("user_content_reviews.reason", status_queries[0])
        with self.db.session.begin() as session:
            session.get(Content, copy.id).status = "withdrawn"
        self.assertEqual(directory("B", view="recommended")["live_topics"], [])
        self.assertEqual(directory()["live_topics"][0]["publication_status"], "withdrawn")
        self.assertEqual(self.contents.detail(private.id, "A").title, "我的报告")
        with self.assertRaises(HTTPException):
            self.contents.detail(private.id, "B")
        second = start_research(self.db, self.config, self.jobs, "A", payload.model_copy(update={"request_id":uuid4()}))
        page1 = directory(limit=1)
        page2 = directory(limit=1, offset=page1["next_offset"])
        self.assertEqual(page1["live_topics"][0]["topic_id"], second.topic_id)
        self.assertEqual(page2["live_topics"][0]["topic_id"], job.topic_id)
        self.assertIsNone(page2["next_offset"])

    def test_reader_directory_has_consistent_snapshot_during_completion(self):
        from radar_backend.topic_directory import reader_directory
        from radar_backend.documents import decorate_summaries
        job = start_research(self.db, self.config, self.jobs, "A", ResearchStartRequest(
            request_id=uuid4(), kind="topic_report", prompt="比较 ADC 管线"))
        def complete_while_reading(session, items, owner):
            with self.db.session.begin() as writer:
                report = Content(kind="topic_report", source="user", owner_user_id="A", topic_id=job.topic_id,
                    requested_at=now(), published_at=now(), dedupe_key="concurrent-report")
                writer.add(report); writer.flush()
                writer.add(ContentRevision(content_id=report.id, revision=1, title="完成的报告", summary="摘要", body="正文", sections_json=[]))
                row = writer.get(GenerationJob, job.id)
                row.status, row.result_content_id = "succeeded", report.id
            return decorate_summaries(session, items, owner)
        with patch("radar_backend.topic_directory.decorate_summaries", side_effect=complete_while_reading):
            before = reader_directory(self.db, self.config, "A", view="mine")["live_topics"][0]
        self.assertEqual(before["latest_job"]["status"], "queued")
        self.assertIsNone(before["latest_report"])
        after = reader_directory(self.db, self.config, "A", view="mine")["live_topics"][0]
        self.assertEqual(after["latest_job"]["status"], "succeeded")
        self.assertEqual(after["latest_job"]["result_id"], after["latest_report"]["doc_id"])

    def test_start_template_privacy_kind_and_followed_directory(self):
        from radar_backend.storage import TopicSubscription
        private = self.brief()
        with self.assertRaises(HTTPException):
            self.start(template_id=private.id)
        with self.db.session.begin() as session:
            public = Topic(source="platform", kind="brief", title="公共快讯", prompt="研究监管")
            report = Topic(source="platform", kind="topic_report", title="公共专题", prompt="研究监管")
            session.add_all([public, report]); session.flush()
            session.add(TopicSubscription(topic_id=public.id, user_id="A", push=True))
        with self.assertRaises(HTTPException):
            self.start(template_id=report.id)
        self.start(template_id=public.id)
        self.assertEqual([x["topic_id"] for x in self.topics.list("A", kind="brief", view="following")], [public.id])
        self.assertEqual(self.topics.list("B", kind="brief", view="following"), [])
        self.assertEqual([x["topic_id"] for x in self.topics.list("A", kind="brief", view="recommended")], [public.id])

    def test_save_update_owner_and_snapshot(self):
        topic = self.brief(lookback_days=10)
        self.assertEqual(self.brief(lookback_days=10).id, topic.id)
        with self.assertRaises(HTTPException):
            self.topics.get(topic.id, "B")
        job = self.topics.run(topic.id, "A", "first", expected_kind="brief")
        self.assertEqual(job.kind, "brief")
        self.assertEqual(job.topic_id, topic.id)
        start, end = [datetime.fromisoformat(job.input_json["window"][k]) for k in ("start", "end")]
        self.assertEqual(end - start, timedelta(days=10))
        changed = BriefChannelRequest(title="新名称", prompt="关注新的监管变化", lookback_days=3, expected_revision=1)
        with self.assertRaises(HTTPException):
            self.library.save_brief("B", changed, topic.id)
        self.library.save_brief("A", changed, topic.id)
        with self.assertRaises(HTTPException) as conflict:
            self.library.save_brief("A", changed, topic.id)
        self.assertEqual(conflict.exception.status_code, 409)
        with self.db.session() as session:
            self.assertEqual(session.get(GenerationJob, job.id).input_json["prompt"], "研究 ADC 监管进展")

    def test_terminal_job_retry_reuses_frozen_window(self):
        topic = self.brief()
        first = self.topics.run(topic.id, "A", "same-key")
        with self.db.session.begin() as session:
            session.get(GenerationJob, first.id).status = "succeeded"
        with patch("radar_backend.services.now", return_value=now()+timedelta(days=1)):
            again = self.topics.run(topic.id, "A", "same-key")
        self.assertEqual(first.id, again.id)
        self.assertEqual(first.input_json["window"], again.input_json["window"])

    def test_schedule_uses_brief_queue_and_does_not_stack(self):
        self.config.presets = []
        topic = self.brief()
        stamp = datetime(2026, 12, 10, 0, tzinfo=timezone.utc)
        with patch("radar_backend.services.now", return_value=stamp):
            self.topics.configure_schedule(topic.id, "A", TopicScheduleRequest(enabled=True, frequency="daily", hour=9, lookback_days=3))
        with patch("radar_backend.services.now", return_value=stamp+timedelta(hours=2)):
            ids = self.topics.schedule()
            self.assertEqual(len(ids), 1)
            self.assertEqual(self.topics.schedule(), [])
            self.assertEqual(self.topics.run(topic.id, "A", "manual").id, ids[0])
        with self.db.session() as session:
            self.assertEqual(session.get(GenerationJob, ids[0]).kind, "brief")

    def test_import_existing_presets_creates_brief_topics_and_keeps_curated_topics(self):
        with self.db.session.begin() as session:
            curated = Topic(source="platform", title="Curated", prompt="Research", kind="brief")
            session.add(curated)
            sync_topics(session, [p for p in self.config.presets if p.kind == "topic"])
        self.topics.import_presets()
        with self.db.session() as session:
            rows = session.scalars(sa.select(Topic).where(Topic.preset_key.is_not(None))).all()
            self.assertEqual(len(rows), len(self.config.presets))
            self.assertEqual(session.get(Topic, curated.id).status, "active")
        self.assertTrue(self.topics.schedule(force=True))

    def test_adoption_concurrent_independent_preserves_method(self):
        skill = next(iter(self.config.skills))
        with self.db.session.begin() as session:
            public = Topic(source="platform", kind="brief", title="公共主题", prompt="研究监管进展", recipe_json={"skill_id": skill})
            session.add(public)
            session.flush()
        with ThreadPoolExecutor(max_workers=2) as pool:
            adopted = list(pool.map(lambda _: self.library.adopt(public.id, "A"), range(2)))
        self.assertEqual(adopted[0].id, adopted[1].id)
        other = self.library.adopt(public.id, "B")
        self.assertNotEqual(adopted[0].id, other.id)
        self.assertFalse(other.schedule_config["enabled"])
        changed = self.library.save_brief("A", BriefChannelRequest(title="改个名字", prompt=public.prompt,
                                           expected_revision=1), adopted[0].id)
        self.assertEqual(changed.recipe_json["skill_id"], skill)
        job = self.topics.run(changed.id, "A", "run")
        self.assertEqual(job.input_json["config"]["skill"]["id"], skill)
        self.assertEqual(self.library.directory(kind="brief")["items"][0]["topic_id"], public.id)
        self.library.archive(public.id, "editor")
        self.assertEqual(self.library.directory(kind="brief")["items"], [])
        with self.assertRaises(HTTPException):
            self.library.adopt(public.id, "C")
        self.assertEqual(self.topics.get(other.id, "B").status, "active")

    def test_change_notices_and_citation_checks_are_batched(self):
        from radar_backend.documents import receive_many
        from radar_backend.errors import PipelineError
        from radar_backend.storage import DocumentChange, Notification, UpstreamCardState
        from radar_backend.sync import assert_current_materials

        source = self.source()
        cards = [dict(upstream_namespace="test", card_id=str(i), card_revision="1") for i in range(20)]
        with self.db.session.begin() as session:
            session.add_all(DocumentChange(content_id=source.id, revision=1, kind="correction",
                                           summary=str(i), reason="test") for i in range(40))
            session.add_all(UpstreamCardState(namespace="test", card_id=c["card_id"], revision="1",
                                              last_seq=1, payload={}) for c in cards)
        statements = []
        def count(conn, cursor, statement, *args):
            statements.append(statement.lower())
        sa.event.listen(self.db.engine, "before_cursor_execute", count)
        try:
            with self.db.session.begin() as session:
                receive_many(session, "A", [source.id])
                assert_current_materials(session, cards)
        finally:
            sa.event.remove(self.db.engine, "before_cursor_execute", count)
        self.assertEqual(sum("insert into notifications" in q for q in statements), 1)
        self.assertEqual(sum("from upstream_card_states" in q for q in statements), 1)
        with self.db.session.begin() as session:
            receive_many(session, "A", [source.id])
            receive_many(session, "B", [source.id])
            self.assertEqual(session.scalars(sa.select(Notification.user_id)).all(), ["A"] * 40)
            with self.assertRaises(PipelineError):
                assert_current_materials(session, [dict(cards[0], card_revision="2"), *cards])

    def source(self):
        with self.db.session.begin() as session:
            content = Content(kind="brief", source="user", owner_user_id="A", requested_at=now(),
                              published_at=now(), dedupe_key="test")
            session.add(content)
            session.flush()
            session.add(ContentRevision(content_id=content.id, revision=1, title="原文标题", summary="摘要", body="正文",
                                        sections_json=[{"heading":"事实","text":"正文","citation_ids":["card"]}],
                                        coverage_json={"review":{"supported":True}}))
            session.flush()
            session.add(ContentCitation(content_id=content.id, revision=1, citation_no=1, upstream_card_id="card",
                                        result_nature="fact", snapshot_json={"card_id":"card","source_name":"公开来源"}))
        job = self.jobs.submit(kind="brief", owner="A", key="source", prompt="私有需求", scope={})
        with self.db.session.begin() as session:
            row = session.get(GenerationJob, job.id)
            row.status, row.result_content_id = "succeeded", content.id
        return content

    def test_official_alias_uses_published_card_membership_and_existing_subscription_topic(self):
        from radar_backend.navigation import TOPIC_ALIASES, local_official_topic

        private = self.source()
        curated = self.library.curate(private.id, CurateRequest(title="公开主题", prompt="公开研究需求",
            expected_revision=1, expected_moderation_revision=1), "editor")
        with self.db.session.begin() as session:
            public = session.get(Content, curated["content_id"])
            public.status, public.published_at = "published", now()
            citation = session.get(ContentCitation, (public.id, 1, 1))
            citation.snapshot_json = {**citation.snapshot_json, "topic_id": "adc_global_biweekly",
                                      "column_code": "pharmacy", "topic_fields": {"subtag": "制剂递送"},
                                      "tags": ["化学药"]}
            revision = session.get(ContentRevision, (public.id, 1))
            revision.document_json = {
                "columns": ["pharmacy"],
                "upstream_labels": ["制剂递送"],
                "editorial_labels": ["加快通道"],
            }
        canonical = TOPIC_ALIASES["adc_global_biweekly"]
        rows = self.contents.page("B", upstream_topic=canonical, column="pharmacy", label="制剂递送").items
        self.assertEqual([row.id for row in rows], [curated["content_id"]])
        editorial_rows = self.contents.page("B", column="pharmacy", label="加快通道").items
        self.assertFalse(editorial_rows)
        self.assertEqual(self.contents.page("B", column="pharmacy", brief_only=True).available_labels, ["制剂递送"])
        self.assertFalse(self.contents.page("B", upstream_topic=canonical, label="化学药").items)
        with self.db.session() as session:
            self.assertEqual(local_official_topic(session, canonical).id, curated["topic_id"])

    def test_featured_directory_and_membership(self):
        from types import SimpleNamespace

        self.topics.import_presets()
        with self.db.session.begin() as session:
            local = Topic(source="platform", title="本地专题", prompt="研究")
            private = Topic(source="user", owner_user_id="A", title="私人专题", prompt="研究")
            session.add_all([local, private])
            session.flush()
            report = Content(kind="topic_report", source="platform", topic_id=local.id,
                             requested_at=now(), published_at=now(), dedupe_key="new-report")
            session.add(report)
            session.flush()
            session.add(ContentRevision(content_id=report.id, revision=1, title="示例报告", summary="摘要",
                body="正文", sections_json=[], coverage_json={}, document_json={"upstream_topics": ["new_watch"]}))
        route = "/api/v1/admin/featured"
        prefix = "/api/v1/mobile"
        with TestClient(create_app(self.settings, self.db)) as client:
            self.assertEqual(client.get(route).status_code, 401)
            with patch("radar_backend.admin.AdminAuth.authenticate", return_value=SimpleNamespace(username="editor")), \
                    patch("radar_backend.auth.Auth.user", return_value="A"):
                initial = client.get(route).json()["data"]
                self.assertEqual(len(initial["items"]), 5)
                directory = prefix + "/topics?directory=true&view=recommended"
                empty = client.get(directory).json()["data"]
                self.assertFalse(empty["official_topics"] or empty["judgment_banner"])
                self.assertEqual([t["topic_id"] for t in empty["live_topics"]], [local.id])
                self.assertNotIn(private.id, [x["topic_id"] for x in initial["choices"]])
                payload = {"revision":initial["revision"], "automatic":True, "items":[
                    {"source":"local", "topic_id":private.id, "label":"平台报告"},
                    {"source":"upstream", "topic_id":"new_watch", "label":"新精选", "cover":3, "pinned":True},
                    {**initial["items"][0], "enabled":False}]}
                self.assertEqual(client.put(route, json=payload).status_code, 422)
                payload["items"][0]["topic_id"] = local.id
                client.put(route, json=payload).raise_for_status()
                self.assertEqual(client.put(route, json=payload).status_code, 409)
                self.topics.import_presets()
                stats = client.get(route).json()["data"]["stats"]
                for key in ("new_watch",local.id):
                    self.assertEqual(stats[key]["count"], 1)
                    result = client.get(prefix+"/feed", params={"topic_id":key,"page":1})
                    self.assertEqual(result.json()["data"]["items"][0]["title"], "示例报告")
                result = client.get(directory).json()["data"]
                self.assertIsNone(result["judgment_banner"])
                self.assertEqual([item["topic_id"] for item in result["official_topics"]], ["new_watch",local.id])
                self.assertEqual(result["live_topics"], [])
                self.assertEqual(client.get(prefix+"/topics/new_watch").json()["data"]["title"], "新精选")
                for status, published_at, body in [
                    ("draft", None, "正文"), ("withdrawn", now(), "正文"),
                    ("published", now() + timedelta(hours=1), "正文"), ("published", now(), "  \n"),
                ]:
                    with self.db.session.begin() as session:
                        row = session.get(Content, report.id)
                        row.status, row.published_at = status, published_at
                        session.get(ContentRevision, (report.id, 1)).body = body
                    hidden = client.get(directory).json()["data"]
                    self.assertFalse(hidden["official_topics"] or hidden["live_topics"] or hidden["judgment_banner"])
                    self.assertNotIn(local.id, [t["topic_id"] for t in self.topics.list("A")])
                    self.assertFalse(self.library.directory(kind="topic_report")["items"])
                    combined = client.get(prefix + "/topics?directory=true").json()["data"]
                    self.assertEqual([t["topic_id"] for t in combined["live_topics"]], [private.id])
                self.assertEqual(len(client.get(route).json()["data"]["items"]), 3)
                with self.db.session.begin() as session:
                    session.get(ContentRevision, (report.id, 1)).body = "恢复正文"
                self.assertEqual(len(client.get(directory).json()["data"]["official_topics"]), 2)
                client.put(route, json={"revision":1, "automatic":False, "items":[]}).raise_for_status()
                result = client.get(directory).json()["data"]
                self.assertFalse(result["official_topics"] or result["live_topics"] or result["judgment_banner"])

    def test_keyword_search_mobile_routes(self):
        self.source()
        prefix = "/api/v1/mobile"
        with TestClient(create_app(self.settings, self.db)) as client:
            self.assertEqual(client.get(prefix + "/search", params={"q": "标题"}).status_code, 401)
            with patch("radar_backend.auth.Auth.user", return_value="A"):
                local = client.get(prefix + "/search", params={"q": "标题", "scope": "local"})
                self.assertEqual(local.status_code, 200, local.text)
                self.assertEqual(local.json()["data"]["items"][0]["title"], "原文标题")
                objects = client.get(prefix + "/objects/search", params={"q": "ADC", "limit": 5})
                self.assertEqual(objects.status_code, 200, objects.text)
                self.assertEqual(objects.json()["data"]["items"], [])
                with patch("radar_backend.keyword_search.upstream_search", return_value={"items": []}) as search:
                    for scope in ("cards", "archive"):
                        result = client.get(prefix + "/search", params={"q": "ADC", "scope": scope})
                        self.assertEqual(result.status_code, 200, result.text)
                        self.assertEqual(search.await_args.args[1:3], ("ADC", scope))

    def test_keyword_search_preserves_privacy_and_matches_literal_keywords(self):
        from radar_backend.keyword_search import local_objects, local_search
        from radar_backend.storage import UpstreamCardState
        from radar_backend.sync import upstream_namespace

        private = self.source()
        with self.db.session.begin() as session:
            article = session.get(ContentRevision, (private.id, 1))
            article.body = "ADC response 33%"
            article.document_json = {"entity_tags": [{"tag_id": "drug:adc", "label": "ADC", "kind": "drug"}]}
            namespace = upstream_namespace(self.settings)
            shared = {
                "is_preview": False, "card_type": "fact_card", "verify": {"allow_auto_publish": True},
                "headline_template": "监管快讯", "entity_tags": [{"tag_id": "drug:adc", "label": "ADC"}],
            }
            session.add_all([
                UpstreamCardState(namespace=namespace, card_id="published", last_seq=1, blocked=False,
                                  payload={**shared, "card_id": "published"}),
                UpstreamCardState(namespace=namespace, card_id="blocked", last_seq=2, blocked=True,
                                  payload={**shared, "card_id": "blocked"}),
            ])
        self.assertEqual([item["id"] for item in local_search(self.db, self.settings, "A", "adc", None, None, 20)],
                         [private.id, "published"])
        self.assertEqual([item["id"] for item in local_search(self.db, self.settings, "B", "adc", None, None, 20)],
                         ["published"])
        self.assertEqual([item["id"] for item in local_search(self.db, self.settings, "A", "%", None, None, 20)],
                         [private.id])
        self.assertEqual(local_objects(self.db, self.settings, "A", "adc", 5)[0]["tag_id"], "drug:adc")
        self.assertEqual(local_objects(self.db, self.settings, "B", "adc", 5), [])

    def test_keyword_search_upstream_uses_student_auth_and_normalizes_archive_links(self):
        import httpx
        from pydantic import SecretStr
        from radar_backend.keyword_search import upstream_search

        settings = self.settings.model_copy(update={"mcp_student_token": SecretStr("test-student"), "hosted_upstream_url": "https://upstream.test"})
        def answer(request):
            self.assertEqual(request.url.path, "/api/v1/upstream/search")
            self.assertEqual(request.headers["Authorization"], "Bearer test-student")
            self.assertEqual(dict(request.url.params),
                             {"q": "恒瑞 GLP-1", "scope": "archive", "limit": "20", "offset": "0"})
            return httpx.Response(200, json={"status": "ok", "scope": "archive", "total": 2, "has_more": False,
                "items": [{"version_id": "a", "source_url": "https://example.test/paper"},
                          {"version_id": "b", "source_url": "javascript:alert(1)"}]})
        client = httpx.AsyncClient(base_url=settings.hosted_upstream_url,
            headers=settings.effective_mcp_headers(), transport=httpx.MockTransport(answer))
        with patch("radar_backend.keyword_search.httpx.AsyncClient", return_value=client) as factory:
            result = asyncio.run(upstream_search(settings, "恒瑞 GLP-1", "archive", None, None, 20, 0))
        timeout = factory.call_args.kwargs["timeout"]
        self.assertEqual((timeout.connect, timeout.read), (6, 30))
        self.assertEqual([item["source_url"] for item in result["items"]], ["https://example.test/paper", None])

    def test_curate_copies_reviewed_version_no_model_or_owner_change(self):
        source = self.source()
        payload = CurateRequest(title="公开主题", prompt="公开研究需求", expected_revision=1, expected_moderation_revision=1)
        before = None
        with self.db.session() as session:
            before = session.scalar(sa.select(sa.func.count()).select_from(GenerationJob))
        public = self.library.curate(source.id, payload, "editor")
        self.assertEqual(self.library.curate(source.id, payload, "editor"), public)
        with self.db.session() as session:
            self.assertEqual(session.scalar(sa.select(sa.func.count()).select_from(GenerationJob)), before)
            self.assertEqual(session.get(Content, source.id).owner_user_id, "A")
            self.assertEqual(session.get(ContentReuse, public["content_id"]).source_content_id, source.id)
            self.assertEqual(session.get(ContentRevision, (public["content_id"], 1)).body, "正文")
        for identity in (source.id, public["content_id"]):
            with self.assertRaises(HTTPException):
                self.contents.detail(identity, "B")
        self.assertEqual(self.library.directory(kind="brief")["items"][0]["available_content_count"], 0)
        with self.db.session.begin() as session:
            published = session.get(Content, public["content_id"])
            published.status, published.published_at = "published", now()
        self.assertEqual(self.contents.detail(public["content_id"], "B").body, "正文")
        self.assertEqual(self.library.directory(kind="brief")["items"][0]["available_content_count"], 1)
        with self.db.session.begin() as session:
            session.get(Content, public["content_id"]).is_demo = True
        self.assertEqual(LibraryService(self.db, hide_demo=True).directory(kind="brief")["items"][0]["available_content_count"], 0)

    def test_curate_stale_revision_and_withdrawal_are_rejected(self):
        source = self.source()
        payload = CurateRequest(title="公开", prompt="公开需求", expected_revision=2, expected_moderation_revision=1)
        with self.assertRaises(HTTPException) as conflict:
            self.library.curate(source.id, payload, "editor")
        self.assertEqual(conflict.exception.status_code, 409)
        with self.db.session.begin() as session:
            session.get(Content, source.id).status = "withdrawn"
        with self.assertRaises(HTTPException):
            self.library.curate(source.id, payload.model_copy(update={"expected_revision":1}), "editor")

    def test_operator_stop_fences_worker_and_preserves_private_jobs(self):
        import jwt
        import time
        from radar_backend.storage import Administrator
        with self.db.session.begin() as session:
            account = Administrator(username="editor", password_hash="unused")
            session.add(account)
            session.flush()
        token = jwt.encode({"sub": account.id, "ver": 1, "iat": int(time.time()), "exp": int(time.time())+3600,
                            "iss": "bioradar-mobile", "aud": "bioradar-admin"},
                           self.settings.auth_secret, algorithm="HS256")
        headers = {"Authorization": "Bearer "+token}
        submitted = self.jobs.submit(kind="brief", owner=None, prompt="监管快讯", scope={}, key="stop")
        worker = self.jobs.claim(submitted.id)
        private = self.jobs.submit(kind="brief", owner="private", prompt="监管快讯", scope={}, key="stop")
        with TestClient(create_app(self.settings, self.db)) as client:
            def stop(job):
                return client.post(f"/api/v1/admin/jobs/{job.id}/cancel", headers=headers)
            self.assertEqual(stop(private).status_code, 404)
            self.assertEqual(stop(submitted).status_code, 200)
            self.assertFalse(self.jobs.renew(worker))
            self.assertFalse(self.jobs.finish(worker, {}))
            self.assertEqual(stop(submitted).status_code, 409)
            with self.db.session() as session:
                self.assertEqual(session.get(GenerationJob, submitted.id).error_code, "operator_cancelled")
                self.assertEqual(session.get(GenerationJob, private.id).status, "queued")

    def test_real_fixture_generation_curate_publish_and_withdraw(self):
        import jwt
        import time
        from radar_backend.generation import Pipeline
        from radar_backend.storage import Administrator
        topic = self.brief()
        submitted = self.topics.run(topic.id, "A", "generate")
        job = self.jobs.claim(submitted.id)
        output = asyncio.run(Pipeline(self.settings, self.db).run(job.input_json, "A"))
        self.assertTrue(self.jobs.finish(job, output))
        with self.db.session.begin() as session:
            source_id = session.get(GenerationJob, job.id).result_content_id
            account = Administrator(username="editor", password_hash="unused")
            session.add(account)
            session.flush()
        token = jwt.encode({"sub":account.id,"ver":1,"iat":int(time.time()),"exp":int(time.time())+3600,
                            "iss":"bioradar-mobile","aud":"bioradar-admin"},self.settings.auth_secret,algorithm="HS256")
        headers = {"Authorization":"Bearer "+token}
        prefix = "/api/v1/admin"
        with TestClient(create_app(self.settings, self.db)) as client:
            curated = client.post(prefix+f"/library/candidates/{source_id}/curate", headers=headers, json={
                "title":"公开监管主题", "prompt":"持续关注监管动态", "expected_revision":1,"expected_moderation_revision":1})
            self.assertEqual(curated.status_code, 200, curated.text)
            public_id = curated.json()["data"]["content_id"]
            published = client.post(prefix+f"/contents/{public_id}/moderation", headers=headers,
                                    json={"action":"publish","expected_revision":1})
            self.assertEqual(published.status_code, 200, published.text)
            self.assertEqual(self.contents.detail(public_id, "B").kind, "brief")
            self.assertEqual(self.library.directory(kind="brief")["items"][0]["available_content_count"], 1)
            withdrawn = client.post(prefix+f"/contents/{public_id}/moderation", headers=headers,
                                    json={"action":"withdraw","expected_revision":2,"reason":"编辑撤回"})
            self.assertEqual(withdrawn.status_code, 200, withdrawn.text)
            with self.assertRaises(HTTPException):
                self.contents.detail(public_id, "B")
            self.assertEqual(self.library.directory(kind="brief")["items"][0]["available_content_count"], 0)
        with self.db.session() as session:
            self.assertEqual(session.get(Content, source_id).status, "published")

    def test_curate_into_existing_topic_requires_matching_public_kind(self):
        source = self.source()
        with self.db.session.begin() as session:
            public = Topic(source="platform",kind="brief",title="已有主题",prompt="研究监管")
            private = Topic(source="user",owner_user_id="A",kind="brief",title="私人主题",prompt="私有需求")
            session.add_all([public, private])
            session.flush()
        payload = CurateRequest(title="无需覆盖原主题",prompt="无需覆盖原需求",expected_revision=1,
                                expected_moderation_revision=1,target_topic_id=private.id)
        with self.assertRaises(HTTPException):
            self.library.curate(source.id, payload, "editor")
        result = self.library.curate(source.id, payload.model_copy(update={"target_topic_id":public.id}), "editor")
        self.assertEqual(result["topic_id"], public.id)
        self.assertEqual(self.topics.get(public.id, "B").title, "已有主题")

    def test_calendar_follows(self):
        base = "/api/v1/mobile/calendar"
        item = {"milestone_id": "schedule:" + "a" * 64, "date": "2026-12-03", "title": "节点", "type": "trial"}
        params = {"month": "2026-12", "include_follows": True}
        payload = {"month": "2026-12", "milestone_id": item["milestone_id"], "enabled": True}
        with TestClient(create_app(self.settings, self.db)) as client:
            self.assertEqual(client.post(base + "/follow", json=payload).status_code, 401)
            with patch("radar_backend.auth.Auth.user", return_value="A") as auth, patch(
                "radar_backend.calendar.read_month", return_value={"trial": {"entries": [item]}}
            ):
                def selected():
                    return client.get(base, params=params).json()["data"]["milestones"][0]["is_reminded"]

                with patch("radar_backend.calendar.mobile_calendar", side_effect=AssertionError("rebuilt calendar")):
                    for _ in range(2):
                        self.assertEqual(client.post(base + "/follow", json=payload).status_code, 200)
                    wrong_month = {**payload, "month": "2026-11"}
                    self.assertEqual(client.post(base + "/follow", json=wrong_month).status_code, 404)
                self.assertTrue(selected())
                self.assertNotIn("is_reminded", item)
                from radar_backend.calendar import send_due_notices
                item["date_precision"] = "exact"
                when = datetime(2026, 12, 3, 9)
                self.assertEqual(send_due_notices(self.db, self.settings, when), 1)
                self.assertEqual(send_due_notices(self.db, self.settings, when), 0)
                notices = client.get("/api/v1/mobile/notifications").json()["data"]["items"]
                self.assertEqual(notices[0]["calendar_date"], "2026-12-03")
                auth.return_value = "B"
                self.assertFalse(selected())
                auth.return_value = "A"
                with patch("radar_backend.calendar.read_month", side_effect=AssertionError("unexpected lookup")):
                    client.post(base + "/follow", json={**payload, "enabled": False})
                self.assertFalse(selected())
                invalid = {**payload, "milestone_id": "schedule:" + "b" * 64}
                self.assertEqual(client.post(base + "/follow", json=invalid).status_code, 404)

    def test_local_sessions(self):
        from radar_backend.auth import password_hash

        settings = self.settings.model_copy(update={"auth_users": {
            "reader": {"user_id": "A", "password_hash": password_hash("test-only")}
        }})
        base = "/api/v1/mobile"
        with TestClient(create_app(settings, self.db)) as client:
            def login():
                response = client.post(base + "/auth/login", json={"username":"reader", "password":"test-only"})
                return {"Authorization": "Bearer " + response.json()["data"]["token"]}

            first, second = login(), login()
            sessions = client.get(base + "/me/devices", headers=first).json()["data"]["items"]
            other = next(s for s in sessions if not s["current"])
            client.post(base + "/me/devices/" + other["id"] + "/revoke", headers=first).raise_for_status()
            self.assertEqual(client.get(base + "/me/profile", headers=second).status_code, 401)
            client.post(base + "/me/logout", headers=first).raise_for_status()
            self.assertEqual(client.get(base + "/me/profile", headers=first).status_code, 401)

    def test_reader_tools(self):
        import base64
        base = "/api/v1/mobile"
        article = self.source()
        with TestClient(create_app(self.settings, self.db)) as client:
            with patch("radar_backend.auth.Auth.user", return_value="A") as auth:
                avatar = base64.b64encode(bytes(65536)).decode()
                self.assertEqual(client.post(base + "/me/avatar", json={"pixels": "xyz"}).status_code, 422)
                client.post(base + "/me/avatar", json={"pixels": avatar}).raise_for_status()
                self.assertEqual(client.get(base + "/me/profile").json()["data"]["avatar"], avatar)
                url = base + "/docs/" + article.id + "/share"
                self.assertEqual(client.post(url).status_code, 404)
                auth.return_value = "B"
                self.assertNotIn("avatar", client.get(base + "/me/profile").json()["data"])
                feedback = {"message": "核对标题", "doc_id": article.id}
                self.assertEqual(client.post(base + "/me/feedback", json=feedback).status_code, 404)
                auth.return_value = "A"
                client.post(base + "/me/avatar", json={"pixels": ""}).raise_for_status()
                self.assertNotIn("avatar", client.get(base + "/me/profile").json()["data"])
                client.post(base + "/me/feedback", json=feedback).raise_for_status()
                self.assertEqual(client.get("/api/v1/admin/feedback").status_code, 401)
                with patch("radar_backend.admin.AdminAuth.authenticate", return_value=object()):
                    inbox = "/api/v1/admin/feedback"
                    submitted = client.get(inbox).json()["data"]["items"][0]
                    self.assertEqual(submitted["message"], feedback["message"])
                    client.post(inbox + "/" + submitted["id"] + "/resolve").raise_for_status()
                    self.assertFalse(client.get(inbox).json()["data"]["items"])
                    self.assertTrue(client.get(inbox + "?resolved=true").json()["data"]["items"])
                with self.db.session.begin() as session:
                    row = session.get(Content, article.id)
                    row.source, row.owner_user_id = "platform", None
                    session.get(ContentRevision, (article.id, 1)).body = "<script>unsafe</script>"
                link = client.post(url).json()["data"]["path"]
            self.assertIn("&lt;script&gt;", client.get(link).text)
            self.assertEqual(client.get(link+"invalid").status_code, 404)
            with self.db.session.begin() as session:
                session.get(Content, article.id).status = "withdrawn"
            self.assertEqual(client.get(link).status_code, 410)

    def test_discovery_and_related_use_summaries_but_keep_all_terms(self):
        from test_hosted_v134 import token

        with self.db.session.begin() as session:
            for i in range(7):
                article = Content(kind="brief", source="platform", requested_at=now(),
                                  published_at=now() - timedelta(minutes=i+1), dedupe_key=f"news-{i}")
                session.add(article)
                session.flush()
                session.add(ContentRevision(content_id=article.id, revision=1, title=f"标题{i}", summary="摘要",
                                            body="正文", subject_tags=[f"标签{i}"], sections_json=[],
                                            document_json={"column_code": "clinical"}))
        queries = []

        def capture(conn, cursor, statement, *args):
            if "content_revisions.body" in statement:
                queries.append(statement)

        with TestClient(create_app(self.settings, self.db), base_url="https://testserver") as client:
            client.headers["Authorization"] = token(self.settings, "A")
            sa.event.listen(self.db.engine, "before_cursor_execute", capture)
            try:
                data = client.get("/api/v1/mobile/discovery").json()["data"]
                self.assertEqual([item["title"] for item in data["items"]], [f"标题{i}" for i in range(5)])
                self.assertEqual(data["terms"], [f"标签{i}" for i in range(7)])
                path = "/api/v1/mobile/docs/" + data["items"][0]["doc_id"] + "/related"
                related = client.get(path).json()["data"]
                self.assertTrue(related["has_more"])
                self.assertEqual([item["title"] for item in related["items"]], [f"标题{i}" for i in range(1, 6)])
                self.assertEqual(client.get(path + "?page=2").json()["data"]["items"][0]["title"], "标题6")
            finally:
                sa.event.remove(self.db.engine, "before_cursor_execute", capture)
        self.assertFalse(queries)

    def test_judgments_page_and_lookup_only_visible_current_revisions(self):
        from test_hosted_v134 import token

        with self.db.session.begin() as session:
            topic = Topic(source="platform", kind="topic_report", title="专题", prompt="跟踪")
            session.add(topic)
            session.flush()
            topic_id = topic.id
            for i, state in enumerate(["open", "closed", "open", "private", None]):
                content = Content(kind="topic_report" if i == 1 else "brief", topic_id=topic_id if i == 1 else None,
                                  source="user" if i == 3 else "platform", owner_user_id="A" if i == 3 else None,
                                  status="withdrawn" if i == 1 else "published", requested_at=now(),
                                  published_at=now() - timedelta(minutes=i+1), dedupe_key=f"judgment-{i}")
                session.add(content)
                session.flush()
                judgment = {"judgment_id": f"j{i}", "state": state} if state else []
                session.add(ContentRevision(content_id=content.id, revision=1, title="标题", summary="摘要",
                                            body="正文", sections_json=[], document_json={"judgment": judgment}))

        queries = []

        def capture(conn, cursor, statement, *args):
            if "content_revisions" in statement:
                queries.append(statement)

        with TestClient(create_app(self.settings, self.db), base_url="https://testserver") as client:
            base = "/api/v1/mobile/judgments"
            client.headers["Authorization"] = token(self.settings, "B")
            sa.event.listen(self.db.engine, "before_cursor_execute", capture)
            try:
                first = client.get(base, params={"page_size": 1}).json()
                report = client.get(base + "/j1").json()["data"]
            finally:
                sa.event.remove(self.db.engine, "before_cursor_execute", capture)
            self.assertEqual(len(queries), 2)
            self.assertTrue(all("LIMIT" in query and "content_revisions.body" not in query for query in queries))
            self.assertEqual(first["total"], 3)
            self.assertEqual(first["data"]["next_page"], 2)
            self.assertEqual(first["data"]["items"][0]["judgment_id"], "j0")
            self.assertEqual(report["related_docs"], [{"doc_id": report["doc_id"], "doc_type": "report"}])
            page = client.get(base, params={"state": "open", "page_size": 1, "page": 2}).json()
            self.assertEqual(page["total"], 2)
            self.assertEqual(page["data"]["items"][0]["judgment_id"], "j2")
            self.assertIsNone(page["data"]["next_page"])
            empty = client.get(base, params={"state": "open,closed", "topic_id": topic_id, "page": 2}).json()
            self.assertEqual(empty["total"], 1)
            self.assertEqual(empty["data"]["items"], [])
            self.assertEqual(client.get(base + "/j3").status_code, 404)
            client.headers["Authorization"] = token(self.settings, "A")
            self.assertEqual(client.get(base + "/j3").json()["data"]["state"], "private")

    def test_tag_summary_counts_overlapping_columns_in_two_queries(self):
        from test_hosted_v134 import token

        tag = {"tag_id": "drug:adc", "kind": "drug", "label": "ADC"}
        with self.db.session.begin() as session:
            for i, (owner, columns) in enumerate([(None, ["clinical", "research"]), ("A", ["clinical"])]):
                content = Content(kind="brief", source="user" if owner else "platform", owner_user_id=owner,
                                  status="withdrawn" if owner else "published", is_demo=bool(owner),
                                  requested_at=now(), published_at=now(), dedupe_key=f"tag-{i}")
                session.add(content)
                session.flush()
                session.add(ContentRevision(content_id=content.id, revision=1, title="标题", summary="摘要",
                                            body="正文", sections_json=[], document_json={
                                                "entity_tags": [tag], "columns": columns}))
        statements = []

        def capture(conn, cursor, statement, *args):
            if "content_revisions" in statement:
                statements.append(statement)

        with TestClient(create_app(self.settings, self.db), base_url="https://testserver") as client:
            path = "/api/v1/mobile/tags/drug:adc"
            client.headers["Authorization"] = token(self.settings, "A")
            sa.event.listen(self.db.engine, "before_cursor_execute", capture)
            try:
                summary = client.get(path + "/summary").json()
            finally:
                sa.event.remove(self.db.engine, "before_cursor_execute", capture)
            self.assertEqual(len(statements), 2)
            self.assertNotIn("content_revisions.body", "".join(statements))
            self.assertTrue(summary["mock"])
            self.assertIn("2 篇", summary["data"]["blocks"][0]["text"])
            counts = summary["data"]["counts_by_column"]
            self.assertEqual((counts["clinical"], counts["research"], counts["industry"]), (2, 1, 0))
            self.assertEqual(client.get(path + "/feed").json()["data"]["tag"], tag)
            client.headers["Authorization"] = token(self.settings, "B")
            public = client.get(path + "/summary").json()
            self.assertFalse(public["mock"])
            self.assertEqual(public["data"]["counts_by_column"]["clinical"], 1)
            empty = client.get("/api/v1/mobile/tags/absent/summary").json()
            self.assertEqual(empty["status"], "summary_unavailable")
            self.assertFalse(any(empty["data"]["counts_by_column"].values()))

    def test_search_and_saved_lists_match_body_without_loading_it(self):
        from radar_backend.storage import ReaderAction
        from test_hosted_v134 import token

        article = self.source()
        kinds = ("favorites", "likes", "history")
        with self.db.session.begin() as session:
            for kind in kinds:
                session.add(ReaderAction(user_id="A", content_id=article.id, action=kind))

        def check_projection(conn, cursor, statement, *args):
            self.assertNotIn("content_revisions.body", statement.partition("FROM")[0])

        with TestClient(create_app(self.settings, self.db), base_url="https://testserver") as client:
            client.headers["Authorization"] = token(self.settings, "A")
            sa.event.listen(self.db.engine, "before_cursor_execute", check_projection)
            try:
                for kind in kinds:
                    data = client.get("/api/v1/mobile/me/reading/" + kind).json()["data"]
                    self.assertEqual([item["doc_id"] for item in data["items"]], [article.id])
                    self.assertTrue(data["items"][0]["saved_at"])
                result = client.get("/api/v1/mobile/search", params={"q": "正文", "scope": "local"})
                self.assertEqual(result.json()["data"]["items"][0]["id"], article.id)
            finally:
                sa.event.remove(self.db.engine, "before_cursor_execute", check_projection)

    def test_reader_actions(self):
        article = self.source()
        base = "/api/v1/mobile"
        with TestClient(create_app(self.settings, self.db)) as client:
            self.assertEqual(client.get(base + "/me/reading/favorites").status_code, 401)
            with patch("radar_backend.auth.Auth.user", return_value="A") as auth:
                for kind in ("favorites", "likes"):
                    url = base + f"/docs/{article.id}/{kind}/state"
                    for _ in range(2):
                        response = client.post(url, json={"enabled": True})
                        self.assertEqual(response.status_code, 200, response.text)
                    listing = base + "/me/reading/" + kind
                    self.assertEqual(len(client.get(listing).json()["data"]["items"]), 1)
                    self.assertFalse(client.get(listing + "?page=2").json()["data"]["items"])
                    auth.return_value = "B"
                    self.assertFalse(client.get(listing).json()["data"]["items"])
                    self.assertEqual(client.post(url, json={"enabled": True}).status_code, 404)
                    auth.return_value = "A"
                imported = client.post(base + "/me/favorites/import", json={"ids": [article.id, article.id, str(uuid4())]})
                self.assertEqual(imported.json()["data"]["ids"], [article.id])
                detail = base + "/articles/" + article.id
                doc = client.get(detail).json()["data"]
                self.assertTrue(doc["liked"] and doc["favorited"])
                self.assertIsNone(doc["my_mark"])
                self.assertTrue(client.get(base + "/me/reading/history").json()["data"]["items"])
                client.post(base + "/me/history/clear")
                self.assertFalse(client.get(base + "/me/reading/history").json()["data"]["items"])
                client.post(url, json={"enabled": False})
                doc = client.get(detail).json()["data"]
                self.assertTrue(doc["favorited"])
                self.assertFalse(doc["liked"])
                self.assertFalse(client.get(base + "/discovery").json()["data"]["items"])
                self.assertFalse(client.get(base + f"/docs/{article.id}/related").json()["data"]["items"])
                with self.db.session.begin() as session:
                    row = session.get(Content, article.id)
                    row.source, row.owner_user_id = "platform", None
                    session.get(ContentRevision, (article.id, 1)).document_json = {"column_code": "clinical"}
                discovery = client.get(base + "/discovery").json()["data"]
                self.assertEqual(discovery["weekly_counts"], {"clinical": 1})
                self.assertEqual(discovery["items"][0]["doc_id"], article.id)
                self.assertFalse(client.get(base + f"/docs/{article.id}/related").json()["data"]["items"])
                profile = base + "/me/profile"
                client.post(profile, json={"nickname": "用户", "search": "ADC"})
                self.assertEqual(client.get(profile).json()["data"], {
                    "nickname": "用户", "searches": ["ADC"], "affiliations": [],
                })
                updated = client.post(profile, json={"affiliations": [
                    " 中国药科大学 ", "XX医药有限公司", "中国药科大学",
                ]})
                self.assertEqual(updated.json()["data"]["affiliations"], ["中国药科大学", "XX医药有限公司"])
                self.assertEqual(client.get(profile).json()["data"]["affiliations"],
                                 ["中国药科大学", "XX医药有限公司"])
                auth.return_value = "B"
                self.assertFalse(client.get(profile).json()["data"]["searches"])

    def test_job_stage_uses_one_scoped_query_and_current_lease(self):
        from test_hosted_v134 import token

        job = self.start()
        path = f"/api/v1/mobile/jobs/{job.id}/status"
        lease = str(uuid4())
        progress = {"stage": "research", "events": [{"message": "diagnostic"}]}
        with self.db.session.begin() as session:
            row = session.get(GenerationJob, job.id)
            row.status, row.lease_token = "running", lease
            row.result_json = {"progress": progress, "draft": "full result"}

        queries = []
        def capture(conn, cursor, statement, *args):
            if "FROM generation_jobs" in statement:
                queries.append(statement)

        with TestClient(create_app(self.settings, self.db), base_url="https://testserver") as client, \
                patch("radar_backend.response_cache.cache_for") as cache_for:
            client.headers["Authorization"] = token(self.settings, "A")
            cache = cache_for.return_value
            cache.get.return_value = None
            sa.event.listen(self.db.engine, "before_cursor_execute", capture)
            try:
                data = client.get(path + "?stage_only=true").json()["data"]
            finally:
                sa.event.remove(self.db.engine, "before_cursor_execute", capture)
            self.assertEqual(len(queries), 1)
            self.assertNotIn("input_json", queries[0])
            self.assertEqual(data["progress"], {"stage": "research"})
            cache.key.assert_called_once_with(["progress", job.id, lease])
            self.assertEqual(client.get(path).json()["data"]["progress"], progress)
            cache.get.return_value = {"stage": "draft", "events": [1, 2]}
            self.assertEqual(client.get(path + "?stage_only=true").json()["data"]["progress"], {"stage": "draft"})
            cache.get.reset_mock()
            with self.db.session.begin() as session:
                session.get(GenerationJob, job.id).status = "failed"
            self.assertEqual(client.get(path).json()["data"]["status"], "failed")
            client.headers["Authorization"] = token(self.settings, "B")
            self.assertEqual(client.get(path + "?stage_only=true").status_code, 404)
            cache.get.assert_not_called()

    def test_api_auth_kind_and_private_boundaries(self):
        import jwt
        import time
        def headers(owner):
            token = jwt.encode({"sub":owner,"iat":int(time.time()),"exp":int(time.time())+3600,
                                "iss":"bioradar-mobile","aud":"bioradar-app"},self.settings.auth_secret,algorithm="HS256")
            return {"Authorization":"Bearer "+token}
        base = "/api/v1/mobile"
        with TestClient(create_app(self.settings, self.db)) as client:
            self.assertEqual(client.get(base+"/brief-channels").status_code, 401)
            request = {"request_id":str(uuid4()), "kind":"topic_report", "prompt":"研究监管进展"}
            self.assertEqual(client.post(base+"/research/start", json=request).status_code, 401)
            started = client.post(base+"/research/start", headers=headers("A"), json=request)
            self.assertEqual(started.status_code, 202, started.text)
            self.assertEqual(started.json()["data"]["job"]["kind"], "topic_report")
            repeated = client.post(base+"/research/start", headers=headers("A"), json=request)
            self.assertEqual(repeated.json()["data"]["job"]["job_id"], started.json()["data"]["job"]["job_id"])
            topic_job_id = started.json()["data"]["job"]["job_id"]
            brief_job = self.start(title="监管快讯")
            with self.db.session.begin() as session:
                session.get(GenerationJob, brief_job.id).result_json = {"draft":{"text":"正文"}, "query":{"trace":["测试依据"]}}
            jobs = client.get(base+"/jobs", headers=headers("A")).json()["data"]
            self.assertEqual([item["job_id"] for item in jobs], [brief_job.id, topic_job_id])
            self.assertEqual(jobs[0]["result"], {})
            self.assertEqual(jobs[0]["brief_request"]["title"], "监管快讯")
            self.assertEqual(jobs[0]["window"], brief_job.input_json["window"])
            only_briefs = client.get(base+"/jobs?kind=brief", headers=headers("A")).json()["data"]
            self.assertEqual(only_briefs, jobs[:1])
            self.assertEqual(client.get(base+"/jobs", headers=headers("B")).json()["data"], [])
            detail = client.get(base+"/jobs/"+brief_job.id, headers=headers("A")).json()["data"]
            self.assertEqual(detail["result"]["draft"]["text"], "正文")
            expanded = client.get(base+"/jobs?include_result=true", headers=headers("A")).json()["data"]
            self.assertEqual(expanded[0]["result"], detail["result"])
            mine = client.get(base+"/topics?directory=true&view=mine", headers=headers("B"))
            self.assertEqual(mine.json()["data"]["live_topics"], [])
            saved = client.post(base+"/brief-channels", headers=headers("A"), json={"title":"快讯", "prompt":"研究监管"})
            self.assertEqual(saved.status_code, 200, saved.text)
            identity = saved.json()["data"]["topic_id"]
            self.assertEqual(client.get(base+"/brief-channels/"+identity, headers=headers("B")).status_code, 404)
            self.assertEqual(client.post(base+"/topics/"+identity+"/runs", headers=headers("A"), json={}).status_code, 404)
            detail = client.get(base+"/brief-channels/"+identity, headers=headers("A"))
            self.assertEqual(detail.status_code, 200, detail.text)
            self.assertEqual(detail.json()["data"]["kind"], "brief")

    def test_migration_preserves_legacy_topics(self):
        # Round trip on empty new tables, then insert a legacy topic before upgrade.
        spec = importlib.util.spec_from_file_location("library_migration", ROOT/"migrations/versions/f41d56a81370_brief_channels_and_reuse.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with self.db.engine.begin() as connection:
            # ORM constraint is unnamed; give it the migration name for downgrade parity.
            inspector = sa.inspect(connection)
            constraint = next(f["name"] for f in inspector.get_foreign_keys("topics") if f["constrained_columns"] == ["origin_topic_id"])
            connection.execute(sa.text(f'ALTER TABLE topics RENAME CONSTRAINT "{constraint}" TO fk_topic_origin'))
            module.op = Operations(MigrationContext.configure(connection))
            module.downgrade()
            identity = str(uuid4())
            connection.execute(sa.text("""INSERT INTO topics (id,source,title,prompt,scope_json,recipe_json,config_revision,
                upstream_save_status,schedule_config,status,pin_to_home,created_at)
                VALUES (:id,'platform','Legacy','Research','{}','{}',1,'not_requested','{}','active',true,now())"""), {"id":identity})
            module.upgrade()
            row = connection.execute(sa.text("SELECT kind,lookback_days,origin_topic_id FROM topics WHERE id=:id"), {"id":identity}).one()
            self.assertEqual(tuple(row), ("topic_report", 7, None))
