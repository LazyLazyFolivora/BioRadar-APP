import logging
import time
from contextlib import asynccontextmanager
from typing import Annotated, Literal
from uuid import UUID

from fastapi import Depends, FastAPI, Header, HTTPException, Query, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse, RedirectResponse
from fastapi.staticfiles import StaticFiles
from sqlalchemy import func, select, text
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

from .auth import Auth
from .campus_auth import campus_router, capabilities
from .app_updates import AppReleaseStore, app_updates_router
from .config import ROOT, Configuration, Settings
from .documents import BEIJING, decorate_summaries, document_v11, receive, summary_v11
from .dashboard import DashboardStore, dashboard_router
from .home_holdings import home_holdings_router
from .jobs import Jobs
from .insight_reports import insight_reports_router
from . import featured
from .navigation import OFFICIAL_BY_ID, TOPIC_ALIASES, local_official_topic
from .schemas import (
    ArticlePage,
    BriefChannelRequest,
    ResearchStartRequest,
    CreateTopicRequest,
    Envelope,
    GenerateRequest,
    JobView,
    LoginRequest,
    TopicCreated,
    TopicDetail,
)
from .services import ContentService, TopicService, compile_view, job_history_views, job_view, topic_view
from .storage import Database, GenerationJob, Notification, ReadingEvent, TopicSubscription
from .user_content import WithdrawBriefRequest, owned_public_brief, withdraw_brief
from .workers import worker_status
from .topic_schedule import TopicScheduleRequest

PREFIX = "/api/v1/mobile"
logger = logging.getLogger(__name__)


def create_app(settings: Settings | None = None, database: Database | None = None) -> FastAPI:
    settings = settings or Settings()
    config, db = Configuration(settings), database or Database.from_settings(settings, role="api")
    jobs, auth = Jobs(db, config), Auth(settings, db)
    contents, topics = ContentService(db, config), TopicService(db, config, jobs)
    dashboards = DashboardStore(settings)
    releases = AppReleaseStore(settings)

    @asynccontextmanager
    async def lifespan(app):
        from starlette.concurrency import run_in_threadpool
        try:
            await run_in_threadpool(dashboards.warm)
        except Exception:
            logger.warning("dashboard_startup_warm_failed")
        yield
        dashboards.close()
        if database is None:
            db.close()

    app = FastAPI(
        title="BioRadar App Backend",
        version="0.1.0",
        lifespan=lifespan,
        description="一期快讯与专题。POST 生成接口返回任务，GET /jobs/{id} 查询结果。所有业务接口需要 Bearer 会话。",
    )
    app.state.db, app.state.config, app.state.jobs = db, config, jobs
    from .admin import make_admin_router

    app.include_router(make_admin_router(db, config, jobs, dashboards, releases))
    from .mobile_v11 import mobile_router

    app.include_router(mobile_router(db, config, contents, topics))
    app.include_router(campus_router(db, config, auth))
    from .hosted_upstream import hosted_router

    app.include_router(hosted_router(settings, db, config))
    app.include_router(insight_reports_router(settings, db))
    app.include_router(dashboard_router(settings, dashboards))
    app.include_router(home_holdings_router(settings.fabric_ledger_path))
    app.include_router(app_updates_router(releases))

    @app.middleware("http")
    async def admin_security(request, call_next):
        started = time.monotonic()
        response = await call_next(request)
        duration_ms = round((time.monotonic() - started) * 1000)
        if duration_ms >= 1000:
            route = getattr(request.scope.get("route"), "path", "unmatched")
            logger.warning(
                "slow_request method=%s route=%s status=%s duration_ms=%s",
                request.method, route, response.status_code, duration_ms,
            )
        if request.url.path.startswith(("/admin", "/api/v1/admin")):
            response.headers["Cache-Control"] = "no-store"
            response.headers["X-Content-Type-Options"] = "nosniff"
            response.headers["Referrer-Policy"] = "no-referrer"
            response.headers["X-Frame-Options"] = "DENY"
            response.headers["Content-Security-Policy"] = (
                "default-src 'self'; script-src 'self'; style-src 'self'; "
                "img-src 'self' data:; connect-src 'self'; frame-ancestors 'none'; "
                "base-uri 'none'; form-action 'self'"
            )
        return response

    app.add_middleware(
        CORSMiddleware,
        allow_origins=settings.cors_origins,
        allow_credentials=False,
        allow_methods=["GET", "POST", "PUT"],
        allow_headers=["Authorization", "Content-Type", "Idempotency-Key", "X-Client-Version"],
    )

    @app.exception_handler(PoolTimeoutError)
    async def database_busy(request: Request, _exc: PoolTimeoutError):
        route = getattr(request.scope.get("route"), "path", "unmatched")
        logger.warning("database_pool_timeout method=%s route=%s", request.method, route)
        return JSONResponse(
            status_code=503,
            headers={"Retry-After": "1"},
            content={"code": 503, "status": "partial_coverage", "message": "服务繁忙，请稍后重试", "data": {}},
        )

    @app.exception_handler(HTTPException)
    async def http_error(request, exc):
        return JSONResponse(
            status_code=exc.status_code,
            headers=exc.headers,
            content=Envelope(
                code=exc.status_code, status="unresolved", message=str(exc.detail), data={}
            ).model_dump(),
        )

    @app.exception_handler(RequestValidationError)
    async def validation_error(request, exc):
        return JSONResponse(
            status_code=422,
            content=Envelope(
                code=422,
                status="unresolved",
                message="请求参数不合法",
                data={"errors": [{"field": list(e["loc"]), "message": e["msg"]} for e in exc.errors()]},
            ).model_dump(),
        )

    def user(authorization: Annotated[str | None, Header()] = None) -> str:
        return auth.user(authorization)

    User = Annotated[str, Depends(user)]

    def idempotency(key: Annotated[str | None, Header(alias="Idempotency-Key")] = None) -> str:
        if key is None:
            from .storage import new_id

            return new_id()  # Legacy clients; new clients should persist and resend a key.
        if not 1 <= len(key) <= 128 or not key.isascii():
            raise HTTPException(400, "Idempotency-Key 必须是 1–128 位 ASCII 字符")
        return key

    Key = Annotated[str, Depends(idempotency)]

    from .library import LibraryService
    library = LibraryService(db, hide_demo=settings.environment == "production")

    @app.post(PREFIX + "/research/start", status_code=202, response_model=Envelope[dict])
    def start_research_request(payload: ResearchStartRequest, owner: User):
        from .research_start import start_research
        job = start_research(db, config, jobs, owner, payload)
        return Envelope(data={"job": job_view(job).model_dump(mode="json"), "topic_id": job.topic_id},
                        message="已开始生成，完成后会在应用内提醒")

    @app.get(PREFIX + "/topic-library/following", response_model=Envelope[dict])
    def followed_topics(owner: User, kind: Literal["brief", "topic_report"] = "brief",
                        offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=50)):
        rows = topics.list(owner, limit=limit+1, offset=offset, kind=kind, view="following")
        return Envelope(data={"items": rows[:limit], "next_offset":offset+limit if len(rows)>limit else None})

    @app.get(PREFIX + "/brief-channels", response_model=Envelope[dict])
    def brief_channels(owner: User, limit: int = Query(20, ge=1, le=50), offset: int = Query(0, ge=0)):
        return Envelope(data=library.briefs(owner, limit, offset))

    @app.post(PREFIX + "/brief-channels", response_model=Envelope[dict])
    def save_brief_channel(payload: BriefChannelRequest, owner: User):
        return Envelope(data=topic_view(library.save_brief(owner, payload)))

    @app.get(PREFIX + "/brief-channels/{channel_id}", response_model=Envelope[TopicDetail])
    def brief_channel(channel_id: UUID, owner: User, cursor: str | None = Query(None, max_length=2000)):
        topic = topics.get(str(channel_id), owner)
        if topic.kind != "brief" or topic.owner_user_id != owner:
            raise HTTPException(404, "个人定制快讯不存在")
        return topic_detail(channel_id, owner, cursor=cursor, limit=20)

    @app.post(PREFIX + "/brief-channels/{channel_id}", response_model=Envelope[dict])
    def update_brief_channel(channel_id: UUID, payload: BriefChannelRequest, owner: User):
        return Envelope(data=topic_view(library.save_brief(owner, payload, str(channel_id))))

    @app.post(PREFIX + "/brief-channels/{channel_id}/runs", status_code=202, response_model=Envelope[JobView])
    def run_brief_channel(channel_id: UUID, owner: User, key: Key):
        topic = topics.get(str(channel_id), owner)
        if topic.owner_user_id != owner or topic.kind != "brief":
            raise HTTPException(404, "个人定制快讯不存在")
        return Envelope(data=job_view(topics.run(str(channel_id), owner, key, expected_kind="brief")))

    @app.post(PREFIX + "/brief-channels/{channel_id}/schedule", response_model=Envelope[dict])
    def schedule_brief_channel(channel_id: UUID, payload: TopicScheduleRequest, owner: User):
        topic = topics.get(str(channel_id), owner)
        if topic.kind != "brief":
            raise HTTPException(404, "定制快讯不存在")
        return Envelope(data=topic_view(topics.configure_schedule(str(channel_id), owner, payload)))

    @app.get(PREFIX + "/topic-library", response_model=Envelope[dict])
    def topic_library(owner: User, kind: Literal["brief", "topic_report"] = "brief",
                      q: str = Query("", max_length=100), limit: int = Query(20, ge=1, le=50),
                      offset: int = Query(0, ge=0)):
        return Envelope(data=library.directory(kind=kind, q=q, limit=limit, offset=offset))

    @app.post(PREFIX + "/topic-library/{topic_id}/adopt", response_model=Envelope[dict])
    def adopt_topic(topic_id: UUID, owner: User):
        return Envelope(data=topic_view(library.adopt(str(topic_id), owner)))

    def scope_filter(space_code: str | None, park_name: str | None = None, pool_id: str | None = None):
        return {
            k: v
            for k, v in {"space_code": space_code, "park_name": park_name, "pool_id": pool_id}.items()
            if v and v != "all"
        }

    @app.get("/health/live")
    def live() -> dict:
        return {"status": "ok", "service": "bioradar-mobile"}

    @app.get("/health/ready")
    def ready(response: Response) -> dict:
        try:
            with db.session() as session:
                session.execute(text("SELECT 1 FROM generation_jobs LIMIT 1"))
            effective = config.effective(db).settings
            workers = worker_status(db)
            if workers["status"] != "ok":
                response.status_code = 503
            return {
                "status": "ok" if workers["status"] == "ok" else "unavailable",
                "database": "postgresql",
                "mcp_mode": effective.mcp_mode,
                "llm_mode": effective.llm_mode,
                "mcp_configured": bool(effective.mcp_url),
                "worker": workers,
            }
        except Exception:
            response.status_code = 503
            return {"status": "unavailable", "database": "not_ready"}

    @app.post(PREFIX + "/auth/login", response_model=Envelope[dict])
    def login(payload: LoginRequest, request: Request):
        result = auth.login(
            payload.username, payload.password, request.client.host if request.client else "local"
        )
        effective = config.effective(db).settings
        result["capabilities"] = capabilities(settings, effective)
        return Envelope(data=result)

    @app.get(PREFIX + "/feed", response_model=Envelope[dict])
    def feed(
        owner: User,
        limit: int = Query(20, ge=1, le=100),
        cursor: str | None = Query(None, max_length=2000),
        space_code: str | None = None,
        park_name: str | None = None,
        pool_id: str | None = None,
        interests: list[str] = Query(default=[]),
        page: int | None = Query(None, ge=1, le=10000),
        page_size: int | None = Query(None, ge=1, le=100),
        kind: str = "all",
        topic_id: str | None = Query(None, max_length=128),
        since: str | None = None,
        category: str = "all",
        track: str = "all",
        column: str | None = None,
        label: str | None = None,
    ):
        from datetime import datetime

        if cursor and page:
            raise HTTPException(422, "不能同时使用 page 和 cursor")
        try:
            since_date = datetime.fromisoformat(since).replace(tzinfo=BEIJING) if since else None
        except ValueError as exc:
            raise HTTPException(422, "since 应为北京时间日期或时间") from exc
        filters = scope_filter(space_code, park_name, pool_id)
        filters.update({k: v for k, v in {"category": category, "track": track}.items() if v != "all"})
        if topic_id == "news_home":
            topic_id = None
        entry = featured.resolve(db, topic_id)
        upstream_topic = entry.topic_id if entry and entry.source == "upstream" else TOPIC_ALIASES.get(topic_id)
        if topic_id and not upstream_topic:
            try:
                topic_id = str(UUID(topic_id))
            except ValueError as exc:
                raise HTTPException(404, "专题不存在") from exc
        selected = contents.page(
            owner,
            limit=page_size or limit,
            cursor=cursor,
            scope=filters,
            interests=interests,
            topic_id=None if upstream_topic else topic_id,
            upstream_topic=upstream_topic,
            include_withdrawn=entry is None,
            page_number=page or (None if cursor or page_size is None else 1),
            since=since_date,
            document_kind=kind,
            brief_only=not (upstream_topic or entry),
            personalized=not (page or page_size or topic_id or entry or column or label),
            column=column,
            label=label,
        )
        state, message = contents.empty_state() if not selected.items else ("ready", "ok")
        with db.session.begin() as session:
            for item in sorted(selected.items, key=lambda item: item.id):
                receive(session, owner, item.id)
            items = decorate_summaries(session, selected.items, owner)
            unread = session.scalar(
                select(func.count())
                .select_from(Notification)
                .where(Notification.user_id == owner, Notification.read.is_(False))
            )
        return Envelope(
            data={**selected.model_dump(mode="json"), "items": items, "unread_notices": unread},
            total=selected.total,
            mock=any(i["is_demo"] for i in items),
            status="normal" if state in {"ready", "empty"} else "partial_coverage",
            message=message,
            coverage_statement="仅展示已生成的平台内容，未生成不等于没有事件",
        )

    @app.post(PREFIX + "/articles/generate", status_code=202, response_model=Envelope[JobView])
    def generate(payload: GenerateRequest, owner: User, key: Key):
        job = jobs.submit(kind="brief", owner=owner, key=key, **payload.model_dump())
        return Envelope(data=job_view(job), message="生成任务已提交")

    @app.get(PREFIX + "/articles/mine", response_model=Envelope[ArticlePage])
    def mine(
        owner: User, limit: int = Query(20, ge=1, le=100), cursor: str | None = Query(None, max_length=2000)
    ):
        return Envelope(data=contents.page(owner, mine=True, limit=limit, cursor=cursor))

    def reader_document(content_id, owner, kind):
        article = contents.detail(str(content_id), owner, kind, include_withdrawn=True)
        with db.session.begin() as session:
            receive(session, owner, article.id, read=True)
            # Read again under the delivery lock in case a correction committed concurrently.
            article = contents.detail(str(content_id), owner, kind, include_withdrawn=True)
            doc = document_v11(session, article, owner)
            if not doc["withdrawn"]:
                from .hosted_upstream import sign_chart
                for block in doc["blocks"]:
                    if block.get("type") == "figure" and block.get("kind") == "data_chart":
                        sign_chart(settings, owner, block)
            if kind == "brief":
                public = owned_public_brief(session, owner, str(content_id))
                if public and public.status in ("published", "withdrawn"):
                    doc["own_publication"] = {
                        "id": public.id, "status": public.status,
                        "revision": public.moderation_revision,
                    }
            if not doc["withdrawn"]:
                session.add(ReadingEvent(user_id=owner, content_id=article.id, kind="click"))
        return Envelope(data=doc, mock=article.is_demo)

    @app.get(PREFIX + "/articles/{content_id}", response_model=Envelope[dict])
    def article(content_id: UUID, owner: User):
        return reader_document(content_id, owner, "brief")

    @app.post(PREFIX + "/articles/{content_id}/withdraw", response_model=Envelope[dict])
    def withdraw_article(content_id: UUID, payload: WithdrawBriefRequest, owner: User):
        withdraw_brief(db, owner, str(content_id), payload.expected_revision)
        return Envelope(data={"status": "withdrawn"})

    @app.get(PREFIX + "/reports/{content_id}", response_model=Envelope[dict])
    def report(content_id: UUID, owner: User):
        return reader_document(content_id, owner, "topic_report")

    @app.get(PREFIX + "/jobs", response_model=Envelope[list[JobView]])
    def job_history(owner: User, limit: int = Query(30, ge=1, le=100),
                    kind: Literal["brief", "topic_report", "compile"] | None = None,
                    include_result: bool = Query(False, description="按需返回完整结果；列表默认只返回摘要")):
        with db.session() as session:
            return Envelope(data=job_history_views(session, owner, limit, kind, include_result))

    @app.get(PREFIX + "/jobs/{job_id}", response_model=Envelope[JobView])
    def get_job(job_id: UUID, owner: User):
        with db.session() as session:
            job = session.get(GenerationJob, str(job_id))
            if not job or job.owner_user_id != owner:
                raise HTTPException(404, "任务不存在或无权访问")
            view = job_view(job)
            if job.kind == "compile" and job.status == "succeeded":
                view.result = compile_view(job)
            return Envelope(data=view)

    @app.get(PREFIX + "/jobs/{job_id}/status", response_model=Envelope[dict])
    def get_job_status(job_id: UUID, owner: User):
        from sqlalchemy.orm import defer

        from .response_cache import cache_for
        with db.session() as session:
            job = session.scalar(select(GenerationJob).options(defer(GenerationJob.result_json),
                                 defer(GenerationJob.input_json)).where(
                                     GenerationJob.id == str(job_id), GenerationJob.owner_user_id == owner))
            if not job:
                raise HTTPException(404, "任务不存在或无权访问")
            cache = cache_for(config.settings)
            progress = cache.get(cache.key(["progress", job.id, job.lease_token])) if cache and job.status == "running" else None
            if progress is None:
                progress = session.scalar(select(GenerationJob.result_json["progress"]).where(
                    GenerationJob.id == job.id)) or {}
            return Envelope(data={"job_id": job.id, "status": job.status, "progress": progress,
                                  "result_id": job.result_content_id, "error_code": job.error_code,
                                  "error_message": job.error_message})

    @app.post(PREFIX + "/topics/mcp-compile", status_code=202, response_model=Envelope[JobView])
    def compile_topic(payload: GenerateRequest, owner: User, key: Key):
        job = jobs.submit(kind="compile", owner=owner, key=key, **payload.model_dump())
        return Envelope(data=job_view(job), message="配方编译与试跑任务已提交")

    @app.post(PREFIX + "/topics/mcp-create", response_model=Envelope[TopicCreated])
    def create_topic(payload: CreateTopicRequest, owner: User):
        topic = topics.create(str(payload.recipe_id), owner, payload.topic_name, payload.pin_to_home)
        return Envelope(
            data={"topic": topic_view(topic), "saved": True, "upstream_saved": False, "push_enabled": False},
            message="专题已保存到 App 后端，上游保存及推送未启用",
        )

    @app.get(PREFIX + "/topics", response_model=Envelope[dict])
    def topic_list(
        owner: User,
        topic_id: str | None = None,
        space_code: str | None = None,
        directory: bool = False,
        limit: int = Query(8, ge=1, le=30),
        offset: int = Query(0, ge=0),
        pinned_only: bool = False,
        view: Literal["all", "recommended", "mine"] = "all",
    ):
        scope = scope_filter(space_code)
        selection, navigation = featured.navigation(db, production=settings.environment == "production")
        if directory:
            from .topic_directory import reader_directory
            if view == "recommended" and not selection.automatic:
                return Envelope(data={**navigation, "live_topics": [], "next_offset": None, "recommended_report": None})
            result = reader_directory(db, config, owner, view=view, scope=scope, limit=limit,
                                      offset=offset, pinned_only=pinned_only, excluded=selection.local_ids())
            return Envelope(data={**result, **navigation}, mock=any(
                (item["latest_report"] or {}).get("is_demo") for item in result["live_topics"]))

        available = topics.list(owner, scope)
        reports = []
        if topic_id and topic_id != "all":
            entry = featured.resolve(db, topic_id)
            canonical = entry.topic_id if entry and entry.source == "upstream" else TOPIC_ALIASES.get(topic_id)
            if canonical:
                reports = contents.page(owner, upstream_topic=canonical, include_withdrawn=True).items
            else:
                try:
                    topic_id = str(UUID(topic_id))
                except ValueError as exc:
                    raise HTTPException(422, "专题 ID 必须是 UUID 或官方编号") from exc
                topics.get(topic_id, owner)
                reports = contents.page(owner, topic_id=topic_id, include_withdrawn=True).items
        else:
            for t in available[:20]:
                reports.extend(
                    contents.page(owner, topic_id=t["topic_id"], limit=1, include_withdrawn=True).items
                )
        with db.session.begin() as session:
            for report in sorted(reports, key=lambda item: item.id):
                receive(session, owner, report.id)
            report_docs = decorate_summaries(session, reports)
        return Envelope(
            mock=any(r.is_demo for r in reports),
            data={
                "live_topics": available,
                **navigation,
                "reports": [
                    {
                        **r,
                        "report_id": r["doc_id"],
                        "badges": r["tags"],
                        "biocheck_status": "pending",
                        "content_available": True,
                    }
                    for r in report_docs
                ],
            },
        )

    @app.get(PREFIX + "/topics/{topic_id}", response_model=Envelope[TopicDetail] | Envelope[dict])
    def topic_detail(
        topic_id: str, owner: User, cursor: str | None = Query(None, max_length=2000),
        limit: int = Query(20, ge=1, le=100)
    ):
        entry = featured.resolve(db, topic_id)
        canonical = entry.topic_id if entry and entry.source == "upstream" else TOPIC_ALIASES.get(topic_id)
        if canonical:
            topic_info = {**OFFICIAL_BY_ID.get(canonical, {}),
                          **(entry.model_dump(exclude={"enabled", "pinned"}) if entry else {})}
            page = contents.page(owner, upstream_topic=canonical, limit=limit, cursor=cursor)
            with db.session() as session:
                local = local_official_topic(session, canonical)
                subscription = session.get(TopicSubscription, (owner, local.id)) if local else None
            return Envelope(data={**topic_info, "title": topic_info["label"], "source": "platform",
                                  "follow_supported": local is not None,
                                  "subscribed": bool(subscription and subscription.push),
                                  "reports": page.model_dump(mode="json")})
        try:
            topic = topics.get(str(UUID(str(topic_id))), owner)
        except ValueError as exc:
            raise HTTPException(404, "专题不存在") from exc
        page = contents.page(owner, topic_id=topic.id, limit=limit, cursor=cursor)
        latest = contents.page(owner, topic_id=topic.id, limit=1).items if cursor else page.items
        with db.session() as session:
            subscription = session.get(TopicSubscription, (owner, topic.id))
        return Envelope(
            data={
                **topic_view(topic),
                "subscribed": bool(subscription and subscription.push),
                "latest_report": latest[0].model_dump(mode="json") if latest else None,
                "reports": page.model_dump(mode="json"),
            }
        )

    @app.post(PREFIX + "/topics/{topic_id}/runs", status_code=202, response_model=Envelope[JobView])
    def run_topic(topic_id: UUID, owner: User, key: Key):
        return Envelope(data=job_view(topics.run(str(topic_id), owner, key, expected_kind="topic_report")), message="专题运行任务已提交")

    @app.post(PREFIX + "/topics/{topic_id}/schedule", response_model=Envelope[TopicDetail])
    def configure_topic_schedule(topic_id: UUID, payload: TopicScheduleRequest, owner: User):
        topics.configure_schedule(str(topic_id), owner, payload)
        return topic_detail(topic_id, owner, limit=1, cursor=None)

    @app.get(PREFIX + "/pulse", response_model=Envelope[dict])
    def pulse(
        owner: User,
        page: int = Query(1, ge=1, le=100),
        page_size: int = Query(20, ge=1, le=100),
        space_code: str | None = None,
        park_name: str | None = None,
        pool_id: str | None = None,
        category: str = "all",
        track: str = "all",
    ):
        scope = scope_filter(space_code, park_name, pool_id)
        selected = contents.page(owner, limit=page_size, scope=scope)
        # Old UI category semantics cannot be inferred from generated article tags.
        unsupported = page != 1 or category != "all" or track != "all"
        signals = (
            []
            if unsupported
            else [
                {
                    **r.model_dump(mode="json"),
                    "article_id": r.id,
                    "event_id": r.id,
                    "rank": None,
                    "rank_withheld_reason": "内容推荐顺序不代表行业排名",
                    "result_nature": "clue",
                    "biocheck_status": "pending",
                    "content_available": True,
                }
                for r in selected.items
            ]
        )
        state, message = contents.empty_state() if not signals else ("ready", "ok")
        if unsupported:
            state, message = "unsupported_filter", "此筛选尚未映射，请使用全部快讯或新版 feed 分页接口"
        return Envelope(
            status="partial_coverage",
            message=message,
            total=len(signals),
            coverage_statement="统计条尚未接入上游汇总，留空；快讯为后端生成内容。",
            data={
                "state": state,
                "telemetry_bar": {
                    "monthly_new_acceptances": None,
                    "overseas_moves": None,
                    "regulatory_alerts": None,
                },
                "important_signals": signals,
                "pinned_topics": [t for t in topics.list(owner, scope) if t["pin_to_home"]],
                "next_cursor": selected.next_cursor,
            },
        )

    @app.get(PREFIX + "/scope/options", response_model=Envelope[dict])
    def scope_options(owner: User):
        return Envelope(
            status="partial_coverage",
            coverage_statement="上游视域元数据尚未对接，暂不预设覆盖范围",
            data={"regions": [], "parks": [], "pools": []},
        )

    @app.get("/")
    def home():
        return RedirectResponse("/docs")

    assets = ROOT.parent / "app/src/main/assets"

    @app.get("/admin/app.js", include_in_schema=False)
    def admin_script():
        # Windows registry MIME mappings can incorrectly label .js as text/plain.
        return FileResponse(ROOT / "admin/app.js", media_type="application/javascript")

    @app.get("/admin/featured.js", include_in_schema=False)
    def featured_script():
        return FileResponse(ROOT / "admin/featured.js", media_type="application/javascript")

    @app.get("/admin/dashboard.js", include_in_schema=False)
    def admin_dashboard_script():
        return FileResponse(ROOT / "admin/dashboard.js", media_type="application/javascript")

    @app.get("/admin/app-updates.js", include_in_schema=False)
    def admin_updates_script():
        return FileResponse(ROOT / "admin/app-updates.js", media_type="application/javascript")

    app.mount("/admin", StaticFiles(directory=ROOT / "admin", html=True), name="admin-console")
    if settings.environment != "production" and assets.exists():
        app.mount("/app", StaticFiles(directory=assets, html=True), name="android-preview")
    return app
