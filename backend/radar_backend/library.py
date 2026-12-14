"""Saved briefs and a curated, public catalogue backed by existing research definitions."""
from copy import deepcopy
from contextlib import nullcontext
from uuid import UUID

from fastapi import HTTPException
from pydantic import Field
from sqlalchemy import and_, func, select, text

from .schemas import BriefChannelRequest, GenerateRequest
from .services import readable_platform_content, topic_view
from .storage import AdminAudit, Content, ContentCitation, ContentReuse, ContentRevision, GenerationJob, Topic, now


class CurateRequest(GenerateRequest):
    title: str = Field(min_length=1, max_length=200)
    expected_revision: int = Field(ge=1)
    expected_moderation_revision: int = Field(ge=1)
    target_topic_id: UUID | None = None


class LibraryService:
    def __init__(self, db, *, hide_demo=False):
        self.db, self.hide_demo = db, hide_demo

    def save_brief(self, owner, payload: BriefChannelRequest, topic_id=None):
        with self.db.session.begin() as session:
            session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": f"brief-save:{owner}"})
            if topic_id:
                topic = session.scalar(select(Topic).where(
                    Topic.id == topic_id, Topic.source == "user", Topic.owner_user_id == owner,
                    Topic.kind == "brief", Topic.status == "active").with_for_update())
                if not topic:
                    raise HTTPException(404, "定制快讯不存在或无权修改")
                if payload.expected_revision != topic.config_revision:
                    raise HTTPException(409, "配置已改变，请重新打开后修改")
                topic.config_revision += 1
            else:
                # Retrying an identical save after a lost response does not create another channel.
                existing = session.scalar(select(Topic).where(
                    Topic.owner_user_id == owner, Topic.kind == "brief", Topic.status == "active",
                    Topic.title == payload.title, Topic.prompt == payload.prompt,
                    Topic.scope_json == payload.scope, Topic.lookback_days == payload.lookback_days))
                if existing:
                    return existing
                topic = Topic(source="user", owner_user_id=owner, kind="brief", title=payload.title, prompt=payload.prompt)
                session.add(topic)
            topic.title, topic.prompt = payload.title, payload.prompt
            topic.scope_json, topic.lookback_days = payload.scope, payload.lookback_days
            topic.recipe_json = {**(topic.recipe_json or {}), "objective": payload.prompt,
                                 "scope": payload.scope, "questions": [payload.prompt]}
            session.flush()
            return topic

    def briefs(self, owner, limit=20, offset=0):
        with self.db.session() as session:
            rows = session.scalars(select(Topic).where(
                Topic.owner_user_id == owner, Topic.kind == "brief", Topic.status == "active"
            ).order_by(Topic.created_at.desc(), Topic.id).offset(offset).limit(limit + 1)).all()
            return {"items": [topic_view(t) for t in rows[:limit]],
                    "next_offset": offset + limit if len(rows) > limit else None}

    def directory(self, *, kind, q="", limit=20, offset=0):
        published_query = select(Content.topic_id, func.count().label("count"), func.max(Content.published_at).label("latest")).where(
            Content.source == "platform", Content.kind == kind,
            Content.status == "published", Content.published_at.is_not(None)
        )
        if kind == "topic_report":
            published_query = published_query.where(Content.id.in_(readable_platform_content(self.hide_demo)))
        elif self.hide_demo:
            published_query = published_query.where(Content.is_demo.is_(False))
        published = published_query.group_by(Content.topic_id).subquery()
        query = select(Topic, func.coalesce(published.c.count, 0), published.c.latest).outerjoin(
            published, published.c.topic_id == Topic.id
        ).where(Topic.source == "platform", Topic.kind == kind, Topic.status == "active")
        if kind == "topic_report":
            query = query.where(published.c.count > 0)
        if q.strip():
            query = query.where(Topic.title.icontains(q.strip(), autoescape=True) | Topic.prompt.icontains(q.strip(), autoescape=True))
        with self.db.session() as session:
            rows = session.execute(query.order_by(func.coalesce(published.c.count, 0).desc(),
                                                 published.c.latest.desc().nulls_last(), Topic.id)
                                   .offset(offset).limit(limit + 1)).all()
            return {"items": [{**topic_view(t), "managed_by_preset": bool(t.preset_key), "available_content_count": count, "latest_published_at": latest,
                               "recommendation_reason": f"已有 {count} 篇内容可直接阅读" if count else "平台研究主题"}
                              for t, count, latest in rows[:limit]],
                    "next_offset": offset + limit if len(rows) > limit else None}

    def adopt(self, topic_id, owner):
        with self.db.session.begin() as session:
            # One adopter lock serializes double taps across API processes.
            session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key, 0))"), {"key": f"adopt:{owner}"})
            source = session.scalar(select(Topic).where(Topic.id == topic_id, Topic.source == "platform",
                                                       Topic.status == "active").with_for_update())
            if not source:
                raise HTTPException(404, "推荐主题已撤下或不存在")
            existing = session.scalar(select(Topic).where(Topic.owner_user_id == owner, Topic.origin_topic_id == source.id))
            if existing:
                return existing
            topic = Topic(source="user", owner_user_id=owner, kind=source.kind, title=source.title,
                          prompt=source.prompt, scope_json=deepcopy(source.scope_json),
                          recipe_json=deepcopy(source.recipe_json), lookback_days=source.lookback_days,
                          origin_topic_id=source.id, schedule_config={"enabled": False})
            session.add(topic)
            session.flush()
            return topic

    def candidates(self, *, limit=20, offset=0):
        query = select(Content, ContentRevision).join(ContentRevision, and_(
            ContentRevision.content_id == Content.id, ContentRevision.revision == Content.current_revision
        )).where(Content.source == "user", Content.status == "published", Content.published_at.is_not(None))
        with self.db.session() as session:
            total = session.scalar(select(func.count()).select_from(query.subquery()))
            rows = session.execute(query.order_by(Content.published_at.desc(), Content.id).offset(offset).limit(limit)).all()
            return {"items": [{"id": c.id, "kind": c.kind, "title": r.title, "summary": r.summary,
                               "revision": c.current_revision, "moderation_revision": c.moderation_revision,
                               "published_at": c.published_at, "is_demo": c.is_demo} for c, r in rows], "total": total}

    def candidate(self, content_id):
        with self.db.session() as session:
            c = session.get(Content, content_id)
            if not c or c.source != "user" or c.status != "published":
                raise HTTPException(404, "可收录的个人内容不存在")
            r = session.get(ContentRevision, (c.id, c.current_revision))
            return {"id": c.id, "kind": c.kind, "title": r.title, "summary": r.summary, "body": r.body,
                    "revision": c.current_revision, "moderation_revision": c.moderation_revision,
                    "is_demo": c.is_demo}

    def curate(self, content_id, payload: CurateRequest, actor, *, _session=None):
        from .sync import assert_current_materials

        if not payload.title.strip():
            raise HTTPException(422, "请填写公开主题名称")
        with (nullcontext(_session) if _session is not None else self.db.session.begin()) as session:
            assert_current_materials(session, [])
            source = session.get(Content, content_id, with_for_update=True)
            if not source or source.source != "user" or source.status != "published":
                raise HTTPException(404, "可收录的个人内容不存在")
            if (source.current_revision, source.moderation_revision) != (payload.expected_revision, payload.expected_moderation_revision):
                raise HTTPException(409, "原稿已改变，请重新预览后收录")
            existing = session.scalar(select(ContentReuse).where(ContentReuse.source_content_id == source.id,
                                                                  ContentReuse.source_revision == source.current_revision))
            if existing:
                public = session.get(Content, existing.content_id)
                if payload.target_topic_id and public.topic_id != str(payload.target_topic_id):
                    raise HTTPException(409, "该版本已收录到其他主题，请查看已有公开稿")
                return {"topic_id": public.topic_id, "content_id": public.id, "status": public.status}
            job = session.scalar(select(GenerationJob).where(GenerationJob.result_content_id == source.id,
                                                             GenerationJob.status == "succeeded"))
            revision = session.get(ContentRevision, (source.id, source.current_revision))
            if not job or not revision:
                raise HTTPException(409, "缺少可追溯的生成任务，不能收录")
            # The public research definition is deliberately supplied by the editor, not the user's raw request.
            if payload.target_topic_id:
                topic = session.scalar(select(Topic).where(Topic.id == str(payload.target_topic_id),
                    Topic.source == "platform", Topic.status == "active", Topic.kind == source.kind).with_for_update())
                if not topic:
                    raise HTTPException(409, "所选公共主题不存在、已停用或类型不匹配")
            else:
                topic = Topic(source="platform", kind=source.kind, title=payload.title.strip(), prompt=payload.prompt,
                              scope_json=payload.scope, recipe_json={"objective": payload.prompt, "scope": payload.scope,
                                                                   "questions": [payload.prompt]},
                              status="active", pin_to_home=False)
                session.add(topic)
                session.flush()
            public = Content(kind=source.kind, source="platform", topic_id=topic.id, status="draft",
                             requested_at=source.requested_at, input_scope=topic.scope_json,
                             dedupe_key=source.dedupe_key, is_demo=source.is_demo)
            session.add(public)
            session.flush()
            session.add(ContentRevision(content_id=public.id, revision=1, title=revision.title,
                                        summary=revision.summary, body=revision.body,
                                        sections_json=deepcopy(revision.sections_json), subject_tags=deepcopy(revision.subject_tags),
                                        as_of_date=revision.as_of_date, coverage_json=deepcopy(revision.coverage_json),
                                        document_json=deepcopy(revision.document_json)))
            session.flush()
            citations = session.scalars(select(ContentCitation).where(ContentCitation.content_id == source.id,
                                                                      ContentCitation.revision == source.current_revision)).all()
            assert_current_materials(session, [c.snapshot_json for c in citations])
            for citation in citations:
                session.add(ContentCitation(content_id=public.id, revision=1, citation_no=citation.citation_no,
                                            upstream_card_id=citation.upstream_card_id,
                                            upstream_card_revision=citation.upstream_card_revision,
                                            evidence_version_id=citation.evidence_version_id,
                                            result_nature=citation.result_nature, snapshot_json=deepcopy(citation.snapshot_json)))
            session.add(ContentReuse(content_id=public.id, source_content_id=source.id,
                                     source_revision=source.current_revision, approved_by=actor))
            session.add(AdminAudit(actor=actor, action="library.curate", object_id=public.id,
                                   details={"source_content_id": source.id, "source_revision": source.current_revision,
                                            "topic_id": topic.id}))
            return {"topic_id": topic.id, "content_id": public.id, "status": "draft"}

    def archive(self, topic_id, actor):
        with self.db.session.begin() as session:
            topic = session.get(Topic, topic_id, with_for_update=True)
            if not topic or topic.source != "platform":
                raise HTTPException(404, "平台主题不存在")
            if topic.preset_key:
                raise HTTPException(409, "预置主题请在平台研究规则中修改或删除")
            topic.status = "archived"
            session.add(AdminAudit(actor=actor, action="library.archive", object_id=topic.id, details={}))
            return {"topic_id": topic.id, "status": topic.status}
