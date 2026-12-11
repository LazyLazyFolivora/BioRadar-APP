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
            copy = Content(kind="topic_report", source="platform", topic_id=public.id,
                requested_at=now(), published_at=now(), dedupe_key="copy")
            session.add(copy); session.flush()
            session.add(ContentRevision(content_id=copy.id, revision=1, title="公开报告", summary="摘要", body="正文", sections_json=[]))
            session.flush()
            session.add(ContentReuse(content_id=copy.id, source_content_id=private.id, source_revision=1, approved_by="editor"))
            session.add(UserContentReview(content_id=private.id, content_revision=1, status="approved", actor="editor"))
        recommendations = directory("B", view="recommended")["live_topics"]
        self.assertEqual([r["latest_report"]["doc_id"] for r in recommendations], [copy.id])
        self.assertIsNone(recommendations[0]["latest_job"])
        self.assertEqual(directory()["live_topics"][0]["publication_status"], "published")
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
            citation.snapshot_json = {**citation.snapshot_json, "topic_id": "adc_global_biweekly"}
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
        self.assertEqual([row.id for row in editorial_rows], [curated["content_id"]])
        self.assertFalse(self.contents.page("B", upstream_topic=canonical, label="化学药").items)
        with self.db.session() as session:
            self.assertEqual(local_official_topic(session, canonical).id, curated["topic_id"])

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
