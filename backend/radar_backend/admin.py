"""Operator API. All content operations are restricted to platform-owned resources."""

import secrets
import time
from collections import defaultdict, deque
from typing import Annotated, Literal
from uuid import UUID

import jwt
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, func, select

from .content_moderation import moderation_report
from . import manual_briefs
from .editorial_import import import_source
from .editorial_word import MAX_UPLOAD, import_word
from . import featured
from .auth import password_hash, password_valid
from .deepseek_probe import DeepSeekProbe, probe_deepseek
from .runtime_config import ConfigUpdate, RuntimeConfigService, configuration_snapshot
from .schemas import Envelope, LoginRequest, TimeRangeRequest
from .services import job_view
from .storage import (
    AdminAudit,
    Administrator,
    ReaderSegment,
    Content,
    ContentCitation,
    ContentRevision,
    GenerationJob,
    ReaderFeedback,
    Topic,
    now,
)
from .workers import worker_status
from .library import CurateRequest, LibraryService


def admin_job_progress(job, *, include_events=False):
    saved = job.result_json.get("progress") or {}
    result = {key: value for key, value in saved.items() if include_events or key != "events"}
    if job.status == "running" and job.lease_until and job.lease_until < now():
        result.update(lease_expired=True, active_call=None, stage_finished_at=job.lease_until.isoformat())
    return result


class SegmentChange(BaseModel):
    user_id: str = Field(min_length=1, max_length=128)
    segment: Literal["standard","leader","research","industry"]


class ModerationRequest(BaseModel):
    acknowledge_lead: bool = False
    model_config = ConfigDict(extra="forbid")
    action: Literal["publish", "reject", "withdraw"]
    expected_revision: int = Field(ge=1)
    reason: str = Field(default="", max_length=2000)


class PasswordRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    current_password: str = Field(min_length=1, max_length=200)
    new_password: str = Field(min_length=12, max_length=200)


class AdminAuth:
    def __init__(self, db, settings):
        self.db, self.settings = db, settings
        self.attempts = defaultdict(deque)
        self.dummy = password_hash(secrets.token_urlsafe(32))

    def login(self, payload, client):
        attempts = self.attempts[client]
        moment = time.monotonic()
        while attempts and attempts[0] < moment - 60:
            attempts.popleft()
        if len(attempts) >= 8:
            raise HTTPException(429, "登录尝试过多，请稍后重试")
        attempts.append(moment)
        with self.db.session() as session:
            account = session.execute(
                select(Administrator.id, Administrator.password_hash, Administrator.token_version)
                .where(Administrator.username == payload.username)
            ).one_or_none()
        valid = password_valid(payload.password, account.password_hash if account else self.dummy)
        if not account or not valid:
            raise HTTPException(401, "管理员账号或密码错误")

        with self.db.session.begin() as session:
            row = session.get(Administrator, account.id, with_for_update=True)
            if (
                not row or not row.active or row.username != payload.username
                or row.token_version != account.token_version or row.password_hash != account.password_hash
            ):
                raise HTTPException(401, "管理员账号或密码错误")
            username = row.username
            session.add(AdminAudit(actor=username, action="auth.login", object_id=account.id))
        issued = int(time.time())
        expiry = min(28800, self.settings.token_expire_seconds)
        token = jwt.encode(
            {
                "sub": account.id,
                "ver": account.token_version,
                "iat": issued,
                "exp": issued + expiry,
                "iss": "bioradar-mobile",
                "aud": "bioradar-admin",
            },
            self.settings.auth_secret,
            algorithm="HS256",
        )
        return {"access_token": token, "expires_in": expiry, "username": username}

    def authenticate(self, authorization):
        if not authorization or not authorization.startswith("Bearer "):
            raise HTTPException(401, "请先登录管理后台")
        try:
            claims = jwt.decode(
                authorization[7:],
                self.settings.auth_secret,
                algorithms=["HS256"],
                audience="bioradar-admin",
                issuer="bioradar-mobile",
                options={"require": ["sub", "ver", "iat", "exp", "iss", "aud"]},
            )
            admin_id = str(UUID(claims["sub"]))
        except (jwt.PyJWTError, ValueError, TypeError) as exc:
            raise HTTPException(401, "管理员会话无效或已过期") from exc
        with self.db.session() as session:
            row = session.get(Administrator, admin_id)
            if not row or not row.active or row.token_version != claims["ver"]:
                raise HTTPException(401, "管理员会话已失效")
            return row


def content_row(content, revision):
    return {
        "id": content.id,
        "kind": content.kind,
        "status": content.status,
        "title": revision.title,
        "summary": revision.summary,
        "tags": revision.subject_tags,
        "card_kind": (revision.document_json or {}).get("card_kind"),
        "manual": bool(content.input_scope.get("manual_brief")),
        "pinned": bool((revision.document_json or {}).get("editorial_pin")),
        "topic_id": content.topic_id,
        "revision": revision.revision,
        "moderation_revision": content.moderation_revision,
        "is_demo": content.is_demo,
        "requested_at": content.requested_at,
        "published_at": content.published_at,
    }


def make_admin_router(db, config, jobs, dashboards=None, releases=None):
    router = APIRouter(prefix="/api/v1/admin", tags=["Administration"])
    auth, configs = AdminAuth(db, config.settings), RuntimeConfigService(db, config)

    def administrator(authorization: Annotated[str | None, Header()] = None):
        return auth.authenticate(authorization)

    Admin = Annotated[Administrator, Depends(administrator)]

    @router.get("/reader-segment", response_model=Envelope[dict])
    def reader_segment(admin: Admin, user_id: str = Query(min_length=1, max_length=128)):
        with db.session() as session:
            row=session.get(ReaderSegment,user_id)
            return Envelope(data={"segment":row.segment if row else "standard"})

    @router.post("/reader-segment", response_model=Envelope[dict])
    def change_segment(payload: SegmentChange, admin: Admin):
        with db.session.begin() as session:
            session.merge(ReaderSegment(user_id=payload.user_id,segment=payload.segment))
            session.add(AdminAudit(actor=admin.username,action="reader.segment",object_id=payload.user_id,
                                   details={"segment":payload.segment}))
        return Envelope(data={"segment":payload.segment})

    from .insight_reports import JOURNAL_MONTH, JournalPublisher

    journal_publisher = JournalPublisher(config.settings.insight_reports_dir)

    @router.get("/journals", response_model=Envelope[dict])
    def admin_journals(admin: Admin):
        return Envelope(data=journal_publisher.inspect())

    @router.post("/journals", response_model=Envelope[dict], status_code=201)
    async def publish_journal(request: Request, admin: Admin,
                              month: Annotated[str, Query(pattern=JOURNAL_MONTH)],
                              title: Annotated[str, Query(min_length=1, max_length=200)]):
        journal = await journal_publisher.receive(request, month, title, admin.username)
        return Envelope(data={"issue": journal})

    @router.get("/featured", response_model=Envelope[dict])
    def featured_topics(admin: Admin):
        return Envelope(data=featured.inspect(db, config.settings.environment == "production"))

    @router.put("/featured", response_model=Envelope[dict])
    def update_featured(payload: featured.Featured, admin: Admin):
        return Envelope(data=featured.publish(db, payload, admin.username))

    @router.get("/feedback", response_model=Envelope[dict])
    def feedback_list(admin: Admin, offset: int = Query(0, ge=0), resolved: bool = False):
        with db.session() as session:
            query = select(ReaderFeedback).where(ReaderFeedback.resolved_at.is_not(None) if resolved
                                                 else ReaderFeedback.resolved_at.is_(None))
            rows = session.scalars(query.order_by(ReaderFeedback.created_at.desc(), ReaderFeedback.id)
                                   .offset(offset).limit(21)).all()
            return Envelope(data={"items": [{"id": row.id, "message": row.message,
                                             "created_at": row.created_at, "doc_id": row.content_id}
                                            for row in rows[:20]], "more": len(rows) > 20})

    @router.post("/feedback/{feedback_id}/resolve", response_model=Envelope[dict])
    def resolve_feedback(feedback_id: UUID, admin: Admin):
        with db.session.begin() as session:
            item = session.get(ReaderFeedback, str(feedback_id), with_for_update=True)
            if not item:
                raise HTTPException(404, "未找到反馈")
            item.resolved_at = item.resolved_at or now()
        return Envelope(data={"resolved": True})

    @router.get("/calendar", response_model=Envelope[dict])
    def get_calendar(
        admin: Admin, month: str | None = Query(default=None, pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$"),
    ):
        from .calendar import admin_calendar_status, month_dates

        if month is not None:
            try:
                month_dates(month)
            except ValueError as exc:
                raise HTTPException(422, "月份无效") from exc
        return Envelope(data=admin_calendar_status(db, config.settings, month))

    from .app_updates import AppReleaseStore, ReleaseUpdate
    releases = releases or AppReleaseStore(config.settings)

    @router.get("/app-updates", response_model=Envelope[dict])
    def get_app_update(admin: Admin):
        return Envelope(data={**releases.current(), "max_apk_bytes": releases.max_bytes})

    @router.post("/app-updates/apks", response_model=Envelope[dict])
    async def upload_app_update(request: Request, admin: Admin):
        return Envelope(data=await releases.upload(request))

    @router.put("/app-updates", response_model=Envelope[dict])
    def publish_app_update(payload: ReleaseUpdate, admin: Admin):
        return Envelope(data={**releases.publish(payload, admin.username), "max_apk_bytes": releases.max_bytes})

    from .dashboard import DashboardStore, DashboardUpdate
    from redis.exceptions import RedisError
    dashboards = dashboards or DashboardStore(config.settings)

    def dashboard_action(work):
        try:
            return work()
        except (OSError, ValueError, RedisError) as exc:
            raise HTTPException(503, "看板配置或 Redis 暂不可用，请检查配置文件权限与缓存连接") from exc

    @router.get("/dashboard", response_model=Envelope[dict])
    def dashboard_config(admin: Admin):
        return Envelope(data=dashboard_action(dashboards.inspect))

    @router.put("/dashboard", response_model=Envelope[dict])
    def publish_dashboard(payload: DashboardUpdate, admin: Admin):
        return Envelope(data=dashboard_action(lambda: dashboards.publish(payload, admin.username)))

    @router.post("/dashboard/validate", response_model=Envelope[dict])
    def validate_dashboard(payload: DashboardUpdate, admin: Admin):
        return Envelope(data={"publication": payload.publication.model_dump(mode="json", exclude_none=True)})

    @router.post("/dashboard/sync", response_model=Envelope[dict])
    def sync_dashboard(admin: Admin):
        dashboard_action(dashboards.warm)
        return Envelope(data=dashboard_action(dashboards.inspect))

    def key(value: Annotated[str, Header(alias="Idempotency-Key", min_length=1, max_length=128)]):
        if not value.isascii():
            raise HTTPException(400, "幂等键须为 ASCII 字符")
        return value

    Key = Annotated[str, Depends(key)]

    library = LibraryService(db)

    from .user_content import (RuleRequest, ReviewRequest, list_rules, save_rule,
                               list_user_content, user_detail, review_content)

    @router.get("/user-contents", response_model=Envelope[dict])
    def user_contents(admin: Admin, status: Literal["all","pending","published","rejected","withdrawn"]="all",
                      kind: Literal["all","brief","topic_report"]="all", owner: str=Query("",max_length=128),
                      q: str=Query("",max_length=200), offset: int=Query(0,ge=0), limit: int=Query(20,ge=1,le=100)):
        return Envelope(data=list_user_content(db,config.settings,status=status,kind=kind,owner=owner,q=q,offset=offset,limit=limit))

    @router.get("/user-contents/{content_id}", response_model=Envelope[dict])
    def user_content_detail(content_id: UUID, admin: Admin):
        return Envelope(data=user_detail(db,str(content_id)))

    @router.post("/user-contents/{content_id}/review", response_model=Envelope[dict])
    def review_user_content(content_id: UUID, payload: ReviewRequest, admin: Admin):
        return Envelope(data=review_content(db,config.settings,str(content_id),payload,admin.username))

    @router.get("/publication-rules", response_model=Envelope[dict])
    def publication_rules(admin: Admin, q: str=Query("",max_length=128), offset: int=Query(0,ge=0), limit: int=Query(20,ge=1,le=100)):
        return Envelope(data=list_rules(db,config.settings,q,offset,limit))

    @router.post("/publication-rules", response_model=Envelope[dict])
    def update_publication_rule(payload: RuleRequest, admin: Admin):
        return Envelope(data=save_rule(db,payload,admin.username))

    @router.get("/media/{handle}")
    def admin_media(handle: str, admin: Admin):
        from .media import authorized_image
        return authorized_image(db,config.effective(db).settings,handle,admin=True)

    @router.get("/library/candidates", response_model=Envelope[dict])
    def library_candidates(admin: Admin, offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100)):
        return Envelope(data=library.candidates(offset=offset, limit=limit))

    @router.get("/library/candidates/{content_id}", response_model=Envelope[dict])
    def library_candidate(content_id: UUID, admin: Admin):
        return Envelope(data=library.candidate(str(content_id)))

    @router.post("/library/candidates/{content_id}/curate", response_model=Envelope[dict])
    def curate_content(content_id: UUID, payload: CurateRequest, admin: Admin):
        return Envelope(data=library.curate(str(content_id), payload, admin.username))

    @router.get("/library", response_model=Envelope[dict])
    def library_topics(admin: Admin, kind: Literal["brief", "topic_report"] = "brief",
                       offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100), q: str = Query("", max_length=100)):
        return Envelope(data=library.directory(kind=kind, limit=limit, offset=offset, q=q))

    @router.post("/library/{topic_id}/archive", response_model=Envelope[dict])
    def archive_library_topic(topic_id: UUID, admin: Admin):
        return Envelope(data=library.archive(str(topic_id), admin.username))

    @router.post("/auth/login", response_model=Envelope[dict])
    def login(payload: LoginRequest, request: Request):
        return Envelope(data=auth.login(payload, request.client.host if request.client else "local"))

    @router.get("/auth/me", response_model=Envelope[dict])
    def me(admin: Admin):
        return Envelope(data={"username": admin.username})

    @router.post("/auth/logout", response_model=Envelope[dict])
    def logout(admin: Admin):
        with db.session.begin() as session:
            row = session.get(Administrator, admin.id, with_for_update=True)
            row.token_version += 1
            session.add(AdminAudit(actor=admin.username, action="auth.logout", object_id=admin.id))
        return Envelope(data={"signed_out": True})

    @router.post("/auth/password", response_model=Envelope[dict])
    def change_password(payload: PasswordRequest, admin: Admin):
        with db.session.begin() as session:
            row = session.get(Administrator, admin.id, with_for_update=True)
            if not password_valid(payload.current_password, row.password_hash):
                raise HTTPException(403, "当前密码不正确")
            row.password_hash = password_hash(payload.new_password)
            row.token_version += 1
            session.add(AdminAudit(actor=admin.username, action="auth.password", object_id=admin.id))
        return Envelope(data={"sign_in_required": True})

    @router.get("/overview", response_model=Envelope[dict])
    def overview(admin: Admin):
        effective = config.effective(db)
        with db.session() as session:
            content_counts = dict(
                session.execute(
                    select(Content.status, func.count())
                    .where(Content.source == "platform")
                    .group_by(Content.status)
                ).all()
            )
            job_counts = dict(
                session.execute(
                    select(GenerationJob.status, func.count())
                    .where(GenerationJob.owner_user_id.is_(None))
                    .group_by(GenerationJob.status)
                ).all()
            )
            latest = session.scalar(
                select(GenerationJob)
                .where(GenerationJob.owner_user_id.is_(None))
                .order_by(GenerationJob.created_at.desc())
                .limit(1)
            )
        return Envelope(
            data={
                "contents": content_counts,
                "jobs": job_counts,
                "rules": len(effective.presets),
                "scheduled_rules": sum(p.enabled for p in effective.presets),
                "environment": effective.settings.environment,
                "mcp_mode": effective.settings.mcp_mode,
                "llm_mode": effective.settings.llm_mode,
                "model": effective.settings.llm_model,
                "worker": worker_status(db),
                "latest_job": job_view(latest).model_dump() if latest else None,
            }
        )

    @router.get("/configuration", response_model=Envelope[dict])
    def get_config(admin: Admin):
        return Envelope(data=configs.get())

    @router.post("/configuration/test-deepseek", response_model=Envelope[dict])
    async def test_deepseek(payload: DeepSeekProbe, admin: Admin):
        return Envelope(data=await probe_deepseek(configs, payload))

    @router.put("/configuration", response_model=Envelope[dict])
    def save_config(payload: ConfigUpdate, admin: Admin):
        return Envelope(data=configs.save(payload, admin.username))

    @router.post("/presets/{preset_key}/runs", response_model=Envelope[dict], status_code=202)
    def run_preset(preset_key: str, admin: Admin, request_key: Key, payload: TimeRangeRequest | None = None):
        with configuration_snapshot(config, db) as (effective, session):
            preset = next((p for p in effective.presets if p.key == preset_key), None)
            if not preset:
                raise HTTPException(404, "预置规则不存在")
            topic = session.scalar(select(Topic).where(Topic.preset_key == preset.key))
            if not topic or topic.status != "active":
                raise HTTPException(409, "专题尚未同步，请先保存配置")
            job = jobs.submit(
                kind="topic_report" if preset.kind == "topic" else "brief",
                owner=None,
                prompt=preset.prompt,
                scope=preset.scope,
                key=request_key,
                date_range=payload.date_range.model_dump() if payload and payload.date_range else None,
                skill_id=preset.skill_id,
                preset_key=preset.key,
                topic_id=topic.id if topic else None,
                recipe={**topic.recipe_json, "config_revision": topic.config_revision} if topic else None,
                publication_mode=preset.publication_mode,
                _config=effective,
                _session=session,
            )
            # One audit entry per idempotent run.
            if not session.scalar(
                select(AdminAudit.id).where(AdminAudit.action == "preset.run", AdminAudit.object_id == job.id)
            ):
                session.add(
                    AdminAudit(
                        actor=admin.username,
                        action="preset.run",
                        object_id=job.id,
                        details={"preset_key": preset.key},
                    )
                )
        return Envelope(data=job_view(job).model_dump())

    @router.get("/manual-briefs/columns", response_model=Envelope[list])
    def manual_columns(admin: Admin):
        from .navigation import HOME_COLUMNS
        return Envelope(data=HOME_COLUMNS)

    @router.post("/manual-briefs/import", response_model=Envelope[dict])
    async def import_brief(payload: manual_briefs.Source, admin: Admin):
        return Envelope(data=await import_source(payload))

    @router.post("/manual-briefs/docx", response_model=Envelope[dict])
    async def word_brief(request: Request, admin: Admin):
        data = bytearray()
        async for chunk in request.stream():
            if len(data) + len(chunk) > MAX_UPLOAD:
                raise HTTPException(413, "Word 文件不能超过 10 MB")
            data.extend(chunk)
        return Envelope(data=await run_in_threadpool(import_word, data))

    @router.post("/manual-briefs/rewrite", response_model=Envelope[dict])
    async def rewrite_brief(payload: manual_briefs.Rewrite, admin: Admin):
        return Envelope(data=await manual_briefs.rewrite(config.effective(db).settings, payload))

    @router.post("/manual-briefs", response_model=Envelope[dict])
    def publish_brief(payload: manual_briefs.ManualBrief, admin: Admin):
        with db.session.begin() as session:
            return Envelope(data=manual_briefs.publish(session, payload, admin.username))

    @router.post("/manual-briefs/{content_id}/edit", response_model=Envelope[dict])
    def edit_brief(content_id: UUID, payload: manual_briefs.EditBrief, admin: Admin):
        with db.session.begin() as session:
            return Envelope(data=manual_briefs.edit(session, str(content_id), payload, admin.username))

    @router.post("/manual-briefs/{content_id}/pin", response_model=Envelope[dict])
    def pin_brief(content_id: UUID, payload: manual_briefs.Pin, admin: Admin):
        with db.session.begin() as session:
            return Envelope(data=manual_briefs.change_pin(session, str(content_id), payload, admin.username))

    @router.get("/contents", response_model=Envelope[dict])
    def contents(
        admin: Admin,
        status: Literal["all", "draft", "published", "rejected", "withdrawn"] = "all",
        kind: Literal["all", "brief", "topic_report"] = "all",
        q: str = Query("", max_length=200),
        offset: int = Query(0, ge=0),
        limit: int = Query(20, ge=1, le=100),
    ):
        query = (
            select(Content, ContentRevision)
            .join(
                ContentRevision,
                and_(
                    ContentRevision.content_id == Content.id,
                    ContentRevision.revision == Content.current_revision,
                ),
            )
            .where(Content.source == "platform")
        )
        if status != "all":
            query = query.where(Content.status == status)
        if kind != "all":
            query = query.where(Content.kind == kind)
        if q:
            query = query.where(ContentRevision.title.contains(q, autoescape=True))
        with db.session() as session:
            total = session.scalar(select(func.count()).select_from(query.subquery()))
            rows = session.execute(
                query.order_by(Content.requested_at.desc(), Content.id.desc()).offset(offset).limit(limit)
            ).all()
        return Envelope(data={"items": [content_row(*row) for row in rows], "total": total})

    @router.get("/contents/{content_id}", response_model=Envelope[dict])
    def detail(content_id: UUID, admin: Admin):
        with db.session() as session:
            content = session.get(Content, str(content_id))
            if not content or content.source != "platform":
                raise HTTPException(404, "平台内容不存在")
            revision = session.get(ContentRevision, (content.id, content.current_revision))
            citations = session.scalars(
                select(ContentCitation)
                .where(
                    ContentCitation.content_id == content.id,
                    ContentCitation.revision == content.current_revision,
                )
                .order_by(ContentCitation.citation_no)
            ).all()
            job = session.scalar(select(GenerationJob).where(GenerationJob.result_content_id == content.id))
            data = {
                **content_row(content, revision),
                "moderation": moderation_report(
                    revision.title, revision.summary, revision.body,
                    review_medical=bool(job and job.input_json.get("config", {}).get("policy", {}).get(
                        "review_medical_phrases", False))),
                "body": revision.body,
                "sections": revision.sections_json,
                "coverage": revision.coverage_json,
                "citations": [
                    {
                        "number": c.citation_no,
                        "card_id": c.upstream_card_id,
                        "evidence_version_id": c.evidence_version_id,
                        "snapshot": c.snapshot_json,
                    }
                    for c in citations
                ],
                "job_id": job.id if job else None,
            }
            from .media import revision_media
            data["media"] = revision_media(session, content)
            if data["manual"] and content.status == "published" and citations:
                data["editor"] = manual_briefs.editor_data(session, revision, citations[0].snapshot_json)
        return Envelope(data=data)

    @router.post("/contents/{content_id}/moderation", response_model=Envelope[dict])
    def moderate(content_id: UUID, payload: ModerationRequest, admin: Admin):
        with db.session.begin() as session:
            from .sync import assert_current_materials

            assert_current_materials(session, [])
            content = session.get(Content, str(content_id), with_for_update=True)
            if not content or content.source != "platform":
                raise HTTPException(404, "平台内容不存在")
            if content.moderation_revision != payload.expected_revision:
                raise HTTPException(409, "内容状态已改变，请刷新后操作")
            allowed = {
                "publish": {"draft", "withdrawn", "rejected"},
                "reject": {"draft"},
                "withdraw": {"published"},
            }
            if content.status not in allowed[payload.action]:
                raise HTTPException(409, "当前状态不能执行此操作")
            if payload.action != "publish" and not payload.reason.strip():
                raise HTTPException(422, "请填写退回或下架原因")
            if payload.action == "publish":
                from .publication import check_publication
                check_publication(session, content, config.settings,
                                  acknowledge_lead=payload.acknowledge_lead and bool(payload.reason.strip()))
                content.published_at = now()
            previous = content.status
            content.status = {"publish": "published", "reject": "rejected", "withdraw": "withdrawn"}[
                payload.action
            ]
            content.moderation_revision += 1
            from .documents import notify_publication, record_change

            if payload.action == "withdraw":
                if content.input_scope.get("manual_brief"):
                    revision = session.get(ContentRevision, (content.id, content.current_revision))
                    revision.document_json = {**revision.document_json, "editorial_pin": False}
                record_change(session, content, "withdrawal", payload.reason)
            elif payload.action == "publish":
                if previous == "withdrawn":
                    record_change(session, content, "correction", payload.reason or "本文已重新发布。")
                notify_publication(session, content)
            session.add(
                AdminAudit(
                    actor=admin.username,
                    action=f"content.{payload.action}",
                    object_id=content.id,
                    details={
                        "from": previous,
                        "to": content.status,
                        "reason": payload.reason,
                        "content_revision": content.current_revision,
                        "moderation_revision": content.moderation_revision,
                    },
                )
            )
            result = {
                "id": content.id,
                "status": content.status,
                "moderation_revision": content.moderation_revision,
            }
        return Envelope(data=result)

    @router.get("/jobs", response_model=Envelope[dict])
    def list_jobs(
        admin: Admin,
        status: Literal["all", "queued", "running", "succeeded", "failed"] = "all",
        job_id: UUID | None = None,
        offset: int = Query(0, ge=0),
        limit: int = Query(20, ge=1, le=100),
    ):
        query = select(GenerationJob).where(GenerationJob.owner_user_id.is_(None))
        if status != "all":
            query = query.where(GenerationJob.status == status)
        if job_id is not None:
            query = query.where(GenerationJob.id == str(job_id))
        with db.session() as session:
            total = session.scalar(select(func.count()).select_from(query.subquery()))
            rows = session.scalars(
                query.order_by(GenerationJob.created_at.desc(), GenerationJob.id.desc())
                .offset(offset)
                .limit(limit)
            ).all()
        return Envelope(
            data={
                "total": total,
                "items": [
                    {
                        **job_view(j).model_dump(exclude={"result"}),
                        "progress": admin_job_progress(j),
                        "preset_key": j.input_json.get("preset_key"),
                        "prompt": j.input_json["prompt"],
                    }
                    for j in rows
                ],
            }
        )

    @router.get("/jobs/{job_id}", response_model=Envelope[dict])
    def job_detail(job_id: UUID, admin: Admin):
        with db.session() as session:
            job = session.get(GenerationJob, str(job_id))
            if not job or job.owner_user_id is not None:
                raise HTTPException(404, "平台任务不存在")
            return Envelope(data={
                **job_view(job).model_dump(), "input": job.input_json,
                "progress": admin_job_progress(job, include_events=True),
            })

    @router.post("/jobs/{job_id}/cancel", response_model=Envelope[dict])
    def cancel_job(job_id: UUID, admin: Admin):
        from .job_progress import close_progress

        with db.session.begin() as session:
            job = session.get(GenerationJob, str(job_id), with_for_update=True)
            if not job or job.owner_user_id is not None:
                raise HTTPException(404, "平台任务不存在")
            if job.status not in ("running", "queued"):
                raise HTTPException(409, "任务已经结束")
            job.status, job.error_code = "failed", "operator_cancelled"
            job.error_message = "管理员已停止任务"
            job.finished_at = now()
            job.lease_token = job.lease_until = None
            job.result_json = {**job.result_json, **close_progress(
                job.result_json, job.error_message, "cancelled", job.finished_at)}
            session.add(AdminAudit(actor=admin.username, action="job.cancel", object_id=job.id, details={}))
            return Envelope(data={"job_id": job.id, "status": job.status})

    @router.post("/jobs/{job_id}/retry", response_model=Envelope[dict], status_code=202)
    def retry(job_id: UUID, admin: Admin, request_key: Key, resume: bool = False):
        with configuration_snapshot(config, db) as (effective, session):
            old = session.get(GenerationJob, str(job_id), with_for_update=True)
            if not old or old.owner_user_id is not None:
                raise HTTPException(404, "平台任务不存在")
            if old.status != "failed":
                raise HTTPException(409, "只能重试已失败的任务")
            values = old.input_json
            if resume and (values["config"].get("connection_fingerprint") != effective.connection_fingerprint
                           or not effective.connection_fingerprint):
                raise HTTPException(409, "数据源已改变，需从头重试")
            skill_id = values["config"]["skill"]["id"]
            if skill_id not in effective.skills:
                raise HTTPException(409, "原任务 Skill 已移除，请从现有规则重新生成")
            job = jobs.submit(
                kind=old.kind,
                owner=None,
                prompt=values["prompt"],
                scope=values["scope"],
                key=request_key,
                as_of_date=values.get("as_of_date"),
                topic_id=old.topic_id,
                recipe=values.get("recipe"),
                skill_id=skill_id,
                preset_key=values.get("preset_key"),
                editorial_sources=values.get("editorial_sources"),
                window=values.get("window"),
                publication_mode="manual",
                _config=effective,
                retry_of=old.id, resume=resume,
                _session=session,
            )
            if not session.scalar(
                select(AdminAudit.id).where(AdminAudit.action == "job.retry", AdminAudit.object_id == job.id)
            ):
                if resume:
                    from .research_store import TaskStore
                    root = config.settings.research_store_dir
                    origin = TaskStore(root, old.id, old.input_json)
                    evidence = origin.read("evidence")
                    if not evidence or not evidence.get("cards"):
                        raise HTTPException(409, "没有已完成的证据阶段，请从头重试")
                    session.flush()
                    session.refresh(job)
                    target = TaskStore(root, job.id, job.input_json)
                    target.write("evidence", evidence)
                    if plan := origin.read("plan"):
                        target.write("plan", plan)
                    if values["config"]["skill"] == job.input_json["config"]["skill"]:
                        if draft := origin.read("draft"):
                            target.write("draft", draft)
                session.add(
                    AdminAudit(
                        actor=admin.username,
                        action="job.retry",
                        object_id=job.id,
                        details={"retry_of": old.id, "resume": resume},
                    )
                )
        return Envelope(data=job_view(job).model_dump())

    @router.get("/audit", response_model=Envelope[dict])
    def audit(admin: Admin, offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=100)):
        with db.session() as session:
            total = session.scalar(select(func.count()).select_from(AdminAudit))
            rows = session.scalars(
                select(AdminAudit)
                .order_by(AdminAudit.created_at.desc(), AdminAudit.id.desc())
                .offset(offset)
                .limit(limit)
            ).all()
        return Envelope(
            data={
                "total": total,
                "items": [
                    {
                        "id": r.id,
                        "actor": r.actor,
                        "action": r.action,
                        "object_id": r.object_id,
                        "details": r.details,
                        "created_at": r.created_at,
                    }
                    for r in rows
                ],
            }
        )

    return router
