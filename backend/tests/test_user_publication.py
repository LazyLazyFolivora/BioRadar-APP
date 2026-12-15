import asyncio
import importlib.util
import os
import unittest
from concurrent.futures import ThreadPoolExecutor
from threading import Event, current_thread
from unittest.mock import patch
from uuid import uuid4

import sqlalchemy as sa
from fastapi import HTTPException
from alembic.migration import MigrationContext
from alembic.operations import Operations
import test_library

from radar_backend.config import ROOT
from radar_backend.generation import Pipeline
from radar_backend.library import CurateRequest
from radar_backend.storage import AdminAudit, Content, ContentReuse, GenerationJob, PublicationRule, UserContentReview, now
from radar_backend.user_content import RuleRequest, ReviewRequest, list_user_content, review_content, save_rule, user_detail


@unittest.skipUnless(os.environ.get("RADAR_TEST_DATABASE_URL"), "requires isolated PostgreSQL")
class UserPublicationTests(unittest.TestCase):
    setUp = test_library.LibraryTests.setUp
    tearDown = test_library.LibraryTests.tearDown

    def rule(self, enabled=True, expected=0):
        return save_rule(self.db,RuleRequest(user_id="A",kind="brief",enabled=enabled,expected_revision=expected),"editor")

    def submit(self):
        return self.jobs.submit(kind="brief",owner="A",key=str(uuid4()),prompt="研究监管进展",scope={})

    def finish(self, submitted, *, title=None):
        job=self.jobs.claim(submitted.id)
        output=asyncio.run(Pipeline(self.settings,self.db).run(job.input_json,"A"))
        if title is not None:
            output["draft"]["title"]=title
        self.assertTrue(self.jobs.finish(job,output))
        with self.db.session() as session:
            return session.get(GenerationJob,job.id).result_content_id

    def test_default_pending_manual_approval_keeps_original_private(self):
        identity=self.finish(self.submit())
        detail=user_detail(self.db,identity)
        self.assertEqual(detail["status"],"pending")
        with self.assertRaises(HTTPException): self.contents.detail(identity,"B")
        request=ReviewRequest(action="approve",expected_revision=1,expected_moderation_revision=1,
            expected_review_revision=detail["review_revision"],title="公开监管主题",prompt="持续关注监管进展")
        result=review_content(self.db,self.settings,identity,request,"editor")
        self.assertEqual(self.contents.detail(result["public_id"],"B").source,"platform")
        self.assertEqual(self.contents.detail(identity,"A").source,"user")
        with self.assertRaises(HTTPException): self.contents.detail(identity,"B")
        with self.assertRaises(HTTPException): review_content(self.db,self.settings,identity,request,"editor")
        self.assertEqual(len(list_user_content(self.db,self.settings,status="published")["items"]),1)

    def test_owner_withdraws_only_public_brief(self):
        from fastapi.testclient import TestClient
        from radar_backend.api import create_app

        self.rule()
        source = self.finish(self.submit())
        public = user_detail(self.db, source)["public_id"]
        root = "/api/v1/mobile/articles/"
        path = root + public + "/withdraw"
        with TestClient(create_app(self.settings, self.db)) as client:
            self.assertEqual(client.post(path, json={"expected_revision": 1}).status_code, 401)
            with patch("radar_backend.auth.Auth.user", return_value="A"):
                info = client.get(root + source).json()["data"]["own_publication"]
                self.assertEqual(info["id"], public)
                self.assertEqual(client.get(root + public).json()["data"]["own_publication"], info)
                payload = {"expected_revision": info["revision"]}
                self.assertEqual(client.post(root + source + "/withdraw", json=payload).status_code, 404)
                self.assertEqual(client.post(path, json={"expected_revision": info["revision"]+1}).status_code, 409)
            with patch("radar_backend.auth.Auth.user", return_value="B"):
                self.assertNotIn("own_publication", client.get(root + public).json()["data"])
                self.assertEqual(client.post(path, json=payload).status_code, 404)
            with patch("radar_backend.auth.Auth.user", return_value="A"):
                for _ in range(2):
                    self.assertEqual(client.post(path, json=payload).status_code, 200)
                self.assertEqual(client.get(root + source).json()["data"]["own_publication"]["status"], "withdrawn")
        self.assertEqual(self.contents.detail(source,"A").source, "user")
        with self.assertRaises(HTTPException):
            self.contents.detail(public,"B")
        self.assertEqual(user_detail(self.db,source)["status"], "withdrawn")
        with self.db.session() as session:
            self.assertEqual(len(session.scalars(sa.select(AdminAudit).where(
                AdminAudit.action=="user.brief.withdraw", AdminAudit.object_id==public)).all()), 1)

    def test_rule_auto_only_new_work_and_revocation(self):
        old=self.submit()
        self.rule()
        first=self.finish(old)
        self.assertEqual(user_detail(self.db,first)["status"],"pending")
        second=self.finish(self.submit())
        detail=user_detail(self.db,second)
        self.assertEqual(detail["status"],"published")
        self.assertIsNotNone(detail["public_id"])
        self.rule(False,1)
        third=self.finish(self.submit())
        self.assertEqual(user_detail(self.db,third)["status"],"pending")
        # Removing a rule never withdraws already-public copies.
        self.assertEqual(user_detail(self.db,second)["status"],"published")

    def test_auto_gate_failure_rolls_back_copy_and_remains_reviewable(self):
        self.rule()
        with patch("radar_backend.user_content.check_publication",side_effect=HTTPException(409,"证据需确认")):
            identity=self.finish(self.submit())
        detail=user_detail(self.db,identity)
        self.assertEqual(detail["status"],"pending")
        self.assertIn("证据需确认",detail["review_reason"])
        self.assertIsNone(detail["public_id"])
        with self.db.session() as session:
            self.assertEqual(session.scalar(sa.select(sa.func.count()).select_from(ContentReuse)),0)

    def test_political_hit_holds_allowlist_and_manual_approval(self):
        import ahocorasick

        term="测试红线"
        automaton=ahocorasick.Automaton()
        automaton.add_word(term,(len(term),"政治类型",False))
        automaton.make_automaton()
        self.rule()
        with patch("radar_backend.content_moderation.load_lexicon",
                   return_value=(automaton,"fixture")):
            identity=self.finish(self.submit(),title=term)
            detail=user_detail(self.db,identity)
            self.assertEqual(detail["status"],"pending")
            self.assertIn("命中政治红线",detail["review_reason"])
            self.assertEqual(self.contents.detail(identity,"A").source,"user")
            request=ReviewRequest(action="approve",expected_revision=1,expected_moderation_revision=1,
                expected_review_revision=detail["review_revision"],title="公开主题",prompt="持续关注研究进展")
            with self.assertRaisesRegex(HTTPException,"命中政治红线"):
                review_content(self.db,self.settings,identity,request,"editor")
        self.assertIsNone(user_detail(self.db,identity)["public_id"])

    def test_platform_auto_publish_preserves_draft_when_scanner_is_unavailable(self):
        submitted=self.jobs.submit(kind="brief",owner=None,key=str(uuid4()),prompt="研究监管进展",
                                   scope={},publication_mode="auto")
        job=self.jobs.claim(submitted.id)
        output=asyncio.run(Pipeline(self.settings,self.db).run(job.input_json,None))
        with patch("radar_backend.content_moderation.load_lexicon",side_effect=FileNotFoundError):
            self.assertTrue(self.jobs.finish(job,output))
        with self.db.session() as session:
            finished=session.get(GenerationJob,job.id)
            draft=session.get(Content,finished.result_content_id)
            self.assertEqual(finished.status,"succeeded")
            self.assertEqual(draft.status,"draft")
            self.assertIsNone(draft.published_at)
            audit=session.scalar(sa.select(AdminAudit).where(AdminAudit.object_id==draft.id,
                AdminAudit.action=="publication.held"))
            self.assertIn("词库暂不可用",audit.details["reason"])

    def test_auto_updates_reuse_theme_and_respect_archived_theme(self):
        self.rule()
        topic=test_library.LibraryTests.brief(self)
        first=self.finish(self.topics.run(topic.id,"A","first",expected_kind="brief"))
        second=self.finish(self.topics.run(topic.id,"A","second",expected_kind="brief"))
        with self.db.session() as session:
            one=session.get(Content,user_detail(self.db,first)["public_id"])
            two=session.get(Content,user_detail(self.db,second)["public_id"])
            self.assertEqual(one.topic_id,two.topic_id)
            target=one.topic_id
        self.library.archive(target,"editor")
        third=self.finish(self.topics.run(topic.id,"A","third",expected_kind="brief"))
        self.assertEqual(user_detail(self.db,third)["status"],"pending")
        self.assertIn("停止推荐",user_detail(self.db,third)["review_reason"])

    def test_rejection_does_not_remove_private_article_and_rule_conflict(self):
        identity=self.finish(self.submit())
        detail=user_detail(self.db,identity)
        request=ReviewRequest(action="reject",expected_revision=1,expected_moderation_revision=1,
            expected_review_revision=detail["review_revision"],reason="暂不适合公开")
        review_content(self.db,self.settings,identity,request,"editor")
        self.assertEqual(user_detail(self.db,identity)["status"],"rejected")
        self.assertEqual(self.contents.detail(identity,"A").source,"user")
        self.rule()
        with self.assertRaises(HTTPException): self.rule(False,0)
        with self.db.session() as session:
            self.assertTrue(session.get(PublicationRule,("A","brief")).enabled)

    def test_migration_is_empty_policy_and_preserves_content(self):
        identity=self.finish(self.submit())
        spec=importlib.util.spec_from_file_location("pub_migration",ROOT/"migrations/versions/a902c6d81f33_user_publication_rules.py")
        migration=importlib.util.module_from_spec(spec);spec.loader.exec_module(migration)
        with self.db.engine.begin() as connection:
            with Operations.context(MigrationContext.configure(connection)):
                migration.downgrade();migration.upgrade()
        self.assertEqual(user_detail(self.db,identity)["status"],"pending")
        with self.db.session() as session:
            self.assertEqual(session.scalar(sa.select(sa.func.count()).select_from(PublicationRule)),0)

    def test_withdrawn_cannot_be_rejected_and_republish_records_correction(self):
        from radar_backend.documents import record_change
        from radar_backend.storage import DocumentChange
        self.rule();identity=self.finish(self.submit());detail=user_detail(self.db,identity)
        with self.db.session.begin() as session:
            public=session.get(Content,detail["public_id"])
            public.status="withdrawn";record_change(session,public,"withdrawal","人工下架")
        request=ReviewRequest(action="reject",expected_revision=1,expected_moderation_revision=1,
            expected_review_revision=detail["review_revision"],reason="退回")
        with self.assertRaises(HTTPException):review_content(self.db,self.settings,identity,request,"editor")
        approved=request.model_copy(update={"action":"approve","title":"监管主题","prompt":"监管进展研究"})
        review_content(self.db,self.settings,identity,approved,"editor")
        with self.db.session() as session:
            self.assertEqual(session.get(Content,detail["public_id"]).status,"published")
            self.assertEqual(session.scalars(sa.select(DocumentChange.kind).where(DocumentChange.content_id==detail["public_id"])).all(),["withdrawal","correction"])

    def test_reject_waits_for_concurrent_publication_and_rechecks_status(self):
        identity=self.finish(self.submit());detail=user_detail(self.db,identity)
        copied=self.library.curate(identity,CurateRequest(title="监管主题",prompt="监管进展研究",expected_revision=1,expected_moderation_revision=1),"editor")
        request=ReviewRequest(action="reject",expected_revision=1,expected_moderation_revision=1,
            expected_review_revision=detail["review_revision"],reason="退回")
        waiting=Event()
        def observe(conn,cursor,statement,parameters,context,executemany):
            if current_thread().name.startswith("publication-race") and "FOR UPDATE" in statement and copied["content_id"] in str(parameters):
                waiting.set()
        sa.event.listen(self.db.engine,"before_cursor_execute",observe)
        try:
            with ThreadPoolExecutor(max_workers=1,thread_name_prefix="publication-race") as pool:
                with self.db.session.begin() as session:
                    public=session.get(Content,copied["content_id"],with_for_update=True)
                    future=pool.submit(review_content,self.db,self.settings,identity,request,"editor")
                    self.assertTrue(waiting.wait(5),"review must acquire the public copy lock")
                    public.status="published";public.published_at=now()
                with self.assertRaises(HTTPException) as conflict: future.result(timeout=5)
                self.assertEqual(conflict.exception.status_code,409)
        finally: sa.event.remove(self.db.engine,"before_cursor_execute",observe)

    def test_admin_routes_require_admin_and_expose_review_controls(self):
        import jwt,time
        from fastapi.testclient import TestClient
        from radar_backend.api import create_app
        from radar_backend.storage import Administrator
        identity=self.finish(self.submit())
        with self.db.session.begin() as session:
            admin=Administrator(username="editor",password_hash="unused");session.add(admin);session.flush()
        token=jwt.encode({"sub":admin.id,"ver":1,"iat":int(time.time()),"exp":int(time.time())+3600,
            "iss":"bioradar-mobile","aud":"bioradar-admin"},self.settings.auth_secret,algorithm="HS256")
        prefix="/api/v1/admin"
        with TestClient(create_app(self.settings,self.db)) as client:
            self.assertEqual(client.get(prefix+"/user-contents").status_code,401)
            headers={"Authorization":"Bearer "+token}
            result=client.get(prefix+"/user-contents?status=pending&owner=A",headers=headers)
            self.assertEqual(result.status_code,200,result.text)
            self.assertEqual(result.json()["data"]["items"][0]["id"],identity)
            rule=client.post(prefix+"/publication-rules",headers=headers,json={"user_id":"A","kind":"topic_report","enabled":True,"expected_revision":0})
            self.assertEqual(rule.status_code,200,rule.text)
            self.assertEqual(client.get(prefix+"/publication-rules",headers=headers).json()["data"]["total"],1)
