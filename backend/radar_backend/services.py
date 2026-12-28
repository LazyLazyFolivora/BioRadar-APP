from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID

import jwt
from fastapi import HTTPException
from sqlalchemy import and_, case, func, or_, select, text
from sqlalchemy.orm import load_only

from .config import Configuration
from .jobs import Jobs
from .navigation import topic_aliases
from .reader_sources import reader_source_groups
from .schemas import ArticleDetail, ArticlePage, ArticleSummary, Citation, JobView
from .storage import Content, ContentCitation, ContentRevision, Database, GenerationJob, Topic, now
from .upstream import digest


def visible(model, owner: str):
    return or_(model.source == "platform", model.owner_user_id == owner)


def brief_job_request(kind, job_id, prompt, title, group_id):
    if kind == "brief":
        return {"prompt": prompt or "", "title": title or "", "group_id": group_id or job_id}
    return None


def job_view(job: GenerationJob) -> JobView:
    inputs = job.input_json or {}
    brief_request = None
    if job.kind == "brief" and job.owner_user_id:
        brief_request = brief_job_request(job.kind, job.id, inputs.get("prompt"),
                                          inputs.get("brief_title"), inputs.get("brief_group_id"))
    return JobView(
        window=inputs.get("window"),
        brief_request=brief_request,
        job_id=job.id,
        kind=job.kind,
        status=job.status,
        attempt_count=job.attempt_count,
        result_id=job.result_content_id,
        result={key: value for key, value in job.result_json.items() if key != "progress"},
        error_code=job.error_code,
        error_message=job.error_message,
        created_at=job.created_at,
        finished_at=job.finished_at,
    )


def job_history_views(session, owner, limit, kind=None, include_result=False):
    job = GenerationJob
    query = select(job).where(job.owner_user_id == owner).order_by(job.created_at.desc(), job.id).limit(limit)
    if kind:
        query = query.where(job.kind == kind)
    if include_result:
        return [job_view(row) for row in session.scalars(query)]

    # Keep the result and configuration JSON out of the list query itself.
    inputs = job.input_json
    summary = query.with_only_columns(
        job.id.label("job_id"), job.kind, job.status, job.attempt_count, job.result_content_id.label("result_id"),
        job.error_code, job.error_message, job.created_at, job.finished_at, inputs["window"].label("window"),
        inputs["prompt"].as_string().label("prompt"), inputs["brief_title"].as_string().label("title"),
        inputs["brief_group_id"].as_string().label("group_id"),
    )
    return [JobView(**row, result={}, brief_request=brief_job_request(
        row["kind"], row["job_id"], row["prompt"], row["title"], row["group_id"]))
        for row in session.execute(summary).mappings()]


def summary_columns():
    return load_only(
        ContentRevision.content_id, ContentRevision.revision, ContentRevision.title,
        ContentRevision.summary, ContentRevision.subject_tags, ContentRevision.as_of_date,
        raiseload=True,
    )


def article_summary(content: Content, revision: ContentRevision) -> ArticleSummary:
    return ArticleSummary(
        id=content.id,
        kind=content.kind,
        source=content.source,
        topic_id=content.topic_id,
        revision=revision.revision,
        title=revision.title,
        summary=revision.summary,
        published_at=content.published_at,
        as_of_date=revision.as_of_date,
        tags=revision.subject_tags,
        is_demo=content.is_demo,
    )


def topic_view(topic: Topic) -> dict:
    return {
        "topic_id": topic.id,
        "kind": topic.kind,
        "lookback_days": topic.lookback_days,
        "origin_topic_id": topic.origin_topic_id,
        "label": topic.title,
        "title": topic.title,
        "source": topic.source,
        "prompt": topic.prompt,
        "scope": topic.scope_json,
        "recipe": topic.recipe_json,
        "config_revision": topic.config_revision,
        "pin_to_home": topic.pin_to_home,
        "status": topic.status,
        "local_save_status": "saved",
        "upstream_save_status": topic.upstream_save_status,
        "push_enabled": False,
        "execution_mode": "local_agent",
        "created_at": topic.created_at,
        "schedule": topic.schedule_config if topic.source == "user" else {},
    }


def compile_view(job: GenerationJob) -> dict:
    result = job.result_json
    if job.status != "succeeded":
        return job_view(job).model_dump(mode="json")
    return {
        "recipe_id": job.id,
        "suggested_topic_name": result["recipe"]["title"],
        "recipe": result["recipe"],
        "mcp_tools": [
            {
                "slot": str(i + 1),
                "tool": step["tool"],
                "readable": step["tool"],
                "arguments": step["arguments"],
            }
            for i, step in enumerate(result["query"]["trace"])
        ],
        "dry_run_preview": {
            "status": "partial_coverage" if result["preview"]["gaps"] else "normal",
            "matched_cards": result["preview"]["hits"],
            "coverage_statement": "；".join(result["preview"]["gaps"]) or "试跑完成，命中数为本次查询卡片数",
        },
        "upstream_save_status": "not_requested",
        "is_demo": result["is_demo"],
        "query": result["query"],
    }


def readable_platform_content(production):
    """Only expose public headings backed by a readable current revision."""
    query = select(Content.id).join(ContentRevision, and_(
        ContentRevision.content_id == Content.id, ContentRevision.revision == Content.current_revision
    )).where(Content.source == "platform", Content.status == "published",
             Content.published_at <= now(), func.btrim(ContentRevision.body, " \t\r\n") != "")
    if production:
        query = query.where(Content.is_demo.is_(False))
    return query


def upstream_membership(key):
    aliases = topic_aliases(key)
    membership = or_(
        ContentRevision.document_json.contains({"upstream_topics": [key]}),
        select(ContentCitation.content_id).where(
            ContentCitation.content_id == Content.id,
            ContentCitation.revision == Content.current_revision,
            or_(ContentCitation.snapshot_json["topic_id"].as_string().in_(aliases),
                ContentCitation.snapshot_json["watchlist_ids"].contains([key])),
        ).correlate(Content).exists(),
    )
    if key in {"multi_target", "glp1_metabolic", "jiangsu_pharma", "adc_global"}:
        return and_(membership, ContentRevision.document_json["card_kind"].as_string().is_distinct_from("judgment"))
    return membership


class ContentService:
    def __init__(self, db: Database, config: Configuration):
        self.db, self.config = db, config

    def readable_content(self, session, content_id, owner, kind=None, *, include_withdrawn=False, lock=False):
        query = select(Content).where(
            Content.id == content_id,
            visible(Content, owner),
            Content.status.in_(["published", "withdrawn"] if include_withdrawn else ["published"]),
            Content.published_at.is_not(None),
        )
        if kind:
            query = query.where(Content.kind == kind)
        if self.config.settings.environment == "production":
            query = query.where(Content.is_demo.is_(False))
        content = session.scalar(query.with_for_update() if lock else query)
        if not content:
            raise HTTPException(404, "内容不存在或无权访问")
        return content

    def detail(
        self, content_id: str, owner: str, kind: str | None = None, *, include_withdrawn=False
    ) -> ArticleDetail:
        with self.db.session() as session:
            content = self.readable_content(session, content_id, owner, kind, include_withdrawn=include_withdrawn)
            article, _ = self.load_detail(session, content)
            return article

    def load_detail(self, session, content) -> tuple[ArticleDetail, ContentRevision]:
        from .response_cache import cache_for
        from .storage import CacheEpoch

        cache = cache_for(self.config.settings)
        epoch = session.scalar(select(CacheEpoch.version).where(CacheEpoch.id == 1)) if cache else None
        revision = session.get(ContentRevision, (content.id, content.current_revision))
        if not cache:
            return self._detail(session, content, revision), revision
        parts = ["detail-v2", self.config.settings.environment, epoch, content.id, revision.revision, content.status]
        value = cache.remember(parts, self.config.settings.cache_ttl_seconds,
            lambda: self._detail(session, content, revision).model_dump(mode="json"))
        return ArticleDetail.model_validate(value), revision

    @staticmethod
    def _detail(session, content, revision) -> ArticleDetail:
        rows = session.scalars(
            select(ContentCitation)
            .where(
                ContentCitation.content_id == content.id,
                ContentCitation.revision == content.current_revision,
            )
            .order_by(ContentCitation.citation_no)
        ).all()
        source_groups = reader_source_groups([r.snapshot_json for r in rows])
        citations = [
            Citation(
                citation_no=r.citation_no,
                card_id=r.upstream_card_id,
                card_revision=r.upstream_card_revision,
                evidence_version_id=r.evidence_version_id,
                source_name=r.snapshot_json.get("source_name") or "",
                result_nature=r.result_nature,
                support_note=r.snapshot_json.get("support_note") or "",
                snapshot=r.snapshot_json,
                reader_sources=sources,
            )
            for r, sources in zip(rows, source_groups, strict=True)
        ]
        return ArticleDetail(
            **article_summary(content, revision).model_dump(),
            body=revision.body,
            sections=revision.sections_json,
            coverage=revision.coverage_json,
            citations=citations,
        )

    def page(self, owner: str, **kwargs) -> ArticlePage:
        from .response_cache import cache_for
        from .storage import CacheEpoch
        if kwargs.get("personalized"):
            return self._page(owner, **kwargs)
        cache = cache_for(self.config.settings)
        if not cache:
            return self._page(owner, **kwargs)
        public = not (kwargs.get("mine") or kwargs.get("topic_id") or kwargs.get("entity_tag"))
        principal = "public" if public else owner
        with self.db.session() as session:
            epoch = session.scalar(select(CacheEpoch.version).where(CacheEpoch.id == 1))
        parts = ["page-v1", self.config.settings.environment, epoch, principal, kwargs]
        return ArticlePage.model_validate(cache.remember(parts, self.config.settings.cache_ttl_seconds,
            lambda: self._page(principal, **kwargs).model_dump(mode="json")))

    def _page(
        self,
        owner: str,
        *,
        mine: bool = False,
        limit: int = 20,
        cursor: str | None = None,
        scope: dict | None = None,
        interests: list[str] | None = None,
        topic_id: str | None = None,
        include_withdrawn: bool = False,
        page_number: int | None = None,
        since: datetime | None = None,
        document_kind: str = "all",
        brief_only: bool = False,
        personalized: bool = False,
        column: str | None = None,
        label: str | None = None,
        entity_tag: str | None = None,
        upstream_topic: str | None = None,
    ) -> ArticlePage:
        scope, interests = scope or {}, sorted(set(interests or []))[:20]
        policy = self.config.effective(self.db).policy
        fingerprint = digest(
            [
                owner,
                mine,
                scope,
                interests,
                topic_id,
                include_withdrawn,
                since.isoformat() if since else None,
                document_kind,
                brief_only,
                column,
                label,
                entity_tag,
                *([upstream_topic] if upstream_topic else []),
                policy.feed_days,
                policy.freshness_weight,
                policy.interest_weight,
            ]
        )
        anchor, after_score, after_id = now(), None, None
        if cursor and not personalized:
            try:
                data = jwt.decode(
                    cursor,
                    self.config.settings.auth_secret,
                    algorithms=["HS256"],
                    audience="feed-cursor",
                    options={"require": ["exp", "filter", "anchor", "score", "id"]},
                )
                if data["filter"] != fingerprint:
                    raise ValueError("Filters changed")
                anchor = datetime.fromisoformat(data["anchor"])
                after_score, after_id = float(data["score"]), str(UUID(data["id"]))
            except (jwt.PyJWTError, ValueError, TypeError, KeyError) as exc:
                raise HTTPException(400, "分页游标失效或筛选条件已改变，请刷新列表") from exc
        base = select(Content, ContentRevision).join(
            ContentRevision,
            and_(
                ContentRevision.content_id == Content.id, ContentRevision.revision == Content.current_revision
            ),
        )
        base = base.where(
            Content.status.in_(["published", "withdrawn"] if include_withdrawn else ["published"]),
            Content.published_at <= anchor,
        )
        if since:
            base = base.where(Content.published_at > since)
        if brief_only:
            base = base.where(Content.kind == "brief")
        if document_kind == "judgment":
            base = base.where(ContentRevision.document_json["card_kind"].as_string() == "judgment")
        elif document_kind == "news":
            base = base.where(ContentRevision.document_json["card_kind"].as_string().is_distinct_from("judgment"))
        elif document_kind != "all":
            base = base.where(False)
        if self.config.settings.environment == "production":
            base = base.where(Content.is_demo.is_(False))
        if column is not None:
            base = base.where(ContentRevision.document_json.contains({"columns": [column]}))
        if entity_tag is not None:
            base = base.where(
                ContentRevision.document_json.contains({"entity_tags": [{"tag_id": entity_tag}]})
            )
        if upstream_topic:
            base = base.where(Content.source == "platform", upstream_membership(upstream_topic))
        elif entity_tag is not None:
            base = base.where(visible(Content, owner))
        elif topic_id:
            base = base.where(Content.topic_id == topic_id, visible(Content, owner))
        else:
            base = base.where(
                Content.kind == "brief",
                Content.owner_user_id == owner if mine else Content.source == "platform",
            )
        if scope:
            base = base.where(Content.input_scope.contains(scope))
        days = policy.feed_days
        pinned = and_(Content.status == "published", ContentRevision.document_json.contains({"editorial_pin": True}))
        if not mine and not topic_id and not upstream_topic and entity_tag is None:
            base = base.where(or_(Content.published_at >= anchor - timedelta(days=days), pinned))
        if personalized:
            from .recommendations import personalized_page
            return personalized_page(self.db, self.config.settings, base.where(Content.status=="published"),
                                     owner,limit,cursor,fingerprint,anchor,interests)
        available_labels = None
        subtag = ContentCitation.snapshot_json["topic_fields"]["subtag"].as_string()
        match = [ContentCitation.content_id == Content.id, ContentCitation.revision == Content.current_revision]
        if column:
            match.append(ContentCitation.snapshot_json["column_code"].as_string() == column)
            if brief_only:
                available_labels = base.join(ContentCitation, and_(*match)).where(
                    Content.status == "published", subtag.is_not(None)
                ).with_only_columns(subtag).distinct()
        if label is not None:
            base = base.where(select(ContentCitation.content_id).where(*match, subtag == label).exists())
        moment = Content.requested_at if topic_id else Content.published_at
        # Fixed anchor makes scores stable while a client paginates. Sort and dedupe happen in PostgreSQL.
        score = (
            func.extract("epoch", moment)
            if mine or topic_id or entity_tag is not None or brief_only
            else (
                policy.freshness_weight
                * func.greatest(0, 1 - (anchor.timestamp() - func.extract("epoch", moment)) / (days * 86400))
            )
        )
        for tag in interests:
            score = score + case(
                (ContentRevision.subject_tags.contains([tag]), policy.interest_weight), else_=0
            )
        if brief_only and not (mine or topic_id or upstream_topic or entity_tag):
            # Preserve the existing score/id cursor, with a separate range for pinned timestamps.
            score = case((pinned, func.floor(func.extract("epoch", moment) * 1_000_000)), else_=score)
        ranked = base.with_only_columns(
            Content.id.label("cid"),
            score.label("score"),
            func.row_number()
            .over(
                partition_by=Content.id if mine or topic_id or include_withdrawn else Content.dedupe_key,
                order_by=(moment.desc(), Content.id.desc()),
            )
            .label("duplicate_no"),
        ).subquery()
        query = (
            select(Content, ContentRevision, ranked.c.score)
            .options(summary_columns())
            .join(
                ContentRevision,
                and_(
                    ContentRevision.content_id == Content.id,
                    ContentRevision.revision == Content.current_revision,
                ),
            )
            .join(ranked, ranked.c.cid == Content.id)
            .where(ranked.c.duplicate_no == 1)
        )
        if after_score is not None:
            query = query.where(
                or_(ranked.c.score < after_score, and_(ranked.c.score == after_score, Content.id < after_id))
            )
        with self.db.session() as session:
            labels = None
            if available_labels is not None:
                from .navigation import HOME_COLUMNS
                existing = set(session.scalars(available_labels))
                labels = [tag for c in HOME_COLUMNS if c["column_code"] == column for tag in c["labels"] if tag in existing]
            total = (
                session.scalar(select(func.count()).select_from(query.subquery())) if page_number else None
            )
            if page_number:
                query = query.offset((page_number - 1) * limit)
            rows = session.execute(
                query.order_by(ranked.c.score.desc(), Content.id.desc()).limit(limit + 1)
            ).all()
            items = []
            for content, revision, _ in rows[:limit]:
                summary = article_summary(content, revision)
                summary.recommendation_reasons = [
                    f"关注主题：{t}" for t in interests if t in revision.subject_tags
                ]
                if not mine:
                    summary.recommendation_reasons.append("近期平台内容")
                items.append(summary)
        next_cursor = None
        if len(rows) > limit:
            last = rows[limit - 1]
            next_cursor = jwt.encode(
                {
                    "filter": fingerprint,
                    "anchor": anchor.isoformat(),
                    "score": float(last[2]),
                    "id": last[0].id,
                    "aud": "feed-cursor",
                    "exp": int(now().timestamp()) + 86400,
                },
                self.config.settings.auth_secret,
                algorithm="HS256",
            )
        return ArticlePage(
            available_labels=labels,
            items=items,
            next_cursor=next_cursor,
            total=total,
            next_page=page_number + 1 if page_number and len(rows) > limit else None,
        )

    def empty_state(self) -> tuple[str, str]:
        with self.db.session() as session:
            job = session.scalar(
                select(GenerationJob)
                .where(GenerationJob.owner_user_id.is_(None), GenerationJob.kind == "brief")
                .order_by(GenerationJob.created_at.desc())
                .limit(1)
            )
            if not job:
                return "not_initialized", "平台尚未发布快讯。管理员可以从预置规则生成首篇。"
            if job.status in {"running", "queued"}:
                return "preparing", "平台内容正在准备"
            if job.status == "failed":
                return "unavailable", "最新一轮平台快讯未生成成功，管理员可在生成任务里查看原因。"
            return "empty", "当前筛选下暂无已发布的平台快讯。生成的草稿须审核发布后才会显示。"

    def recommended_report(self, scope: dict | None = None) -> ArticleSummary | None:
        with self.db.session() as session:
            query = (
                select(Content, ContentRevision)
                .select_from(Content)
                .join(Topic, Topic.id == Content.topic_id)
                .join(ContentRevision, and_(
                    ContentRevision.content_id == Content.id,
                    ContentRevision.revision == Content.current_revision,
                ))
                .where(
                    Topic.source == "platform",
                    Topic.status == "active",
                    Content.source == "platform",
                    Content.kind == "topic_report",
                    Content.status == "published",
                    Content.published_at.is_not(None),
                )
            )
            if scope:
                query = query.where(Topic.scope_json.contains(scope))
            if self.config.settings.environment == "production":
                query = query.where(Content.is_demo.is_(False))
            row = session.execute(query.order_by(Content.published_at.desc(), Content.id).limit(1)).first()
            return article_summary(*row) if row else None


class TopicService:
    def __init__(self, db: Database, config: Configuration, jobs: Jobs):
        self.db, self.config, self.jobs = db, config, jobs

    def get(self, topic_id: str, owner: str) -> Topic:
        with self.db.session() as session:
            row = session.scalar(select(Topic).where(Topic.id == topic_id, visible(Topic, owner)))
            if not row:
                raise HTTPException(404, "专题不存在或无权访问")
            return row

    def list(
        self, owner: str, scope: dict | None = None, *, limit: int = 200, offset: int = 0,
        pinned_only: bool = False, kind: str = "topic_report", view: str = "all",
    ) -> list[dict]:
        with self.db.session() as session:
            from .storage import TopicSubscription
            query = select(Topic).where(visible(Topic, owner), Topic.status == "active", Topic.kind == kind)
            if kind == "topic_report":
                readable = readable_platform_content(self.config.settings.environment == "production")
                query = query.where(or_(Topic.source == "user", readable.where(
                    Content.topic_id == Topic.id, Content.kind == kind).exists()))
            follows = select(TopicSubscription.topic_id).where(TopicSubscription.user_id == owner, TopicSubscription.push.is_(True))
            if view == "recommended":
                query = query.where(Topic.source == "platform")
            elif view == "mine":
                query = query.where(or_(Topic.owner_user_id == owner, Topic.id.in_(follows)))
            elif view == "following":
                query = query.where(Topic.source == "platform", Topic.id.in_(follows))
            if scope:
                query = query.where(Topic.scope_json.contains(scope))
            if pinned_only:
                query = query.where(Topic.pin_to_home.is_(True))
            rows = session.scalars(query.order_by(Topic.created_at.desc(), Topic.id).offset(offset).limit(limit)).all()
            subscribed = set(
                session.scalars(
                    select(TopicSubscription.topic_id).where(
                        TopicSubscription.user_id == owner,
                        TopicSubscription.push.is_(True),
                        TopicSubscription.topic_id.in_([topic.id for topic in rows]),
                    )
                )
            )
            return [
                {**topic_view(t), "subscribed": t.id in subscribed}
                for t in rows
            ]

    def create(self, recipe_id: str, owner: str, title: str, pin: bool) -> Topic:
        with self.db.session.begin() as session:
            job = session.scalar(
                select(GenerationJob)
                .where(
                    GenerationJob.id == recipe_id,
                    GenerationJob.owner_user_id == owner,
                    GenerationJob.kind == "compile",
                )
                .with_for_update()
            )
            if not job:
                raise HTTPException(404, "配方不存在或无权访问")
            if job.status != "succeeded":
                raise HTTPException(409, "配方尚未编译完成")
            existing = session.scalar(select(Topic).where(Topic.compile_job_id == job.id))
            if existing:
                return existing
            recipe = job.result_json["recipe"]
            topic = Topic(
                source="user",
                owner_user_id=owner,
                title=title,
                prompt=job.input_json["prompt"],
                scope_json=recipe["scope"],
                recipe_json=recipe,
                compile_job_id=job.id,
                pin_to_home=pin,
            )
            session.add(topic)
            session.flush()
            return topic

    def run(self, topic_id: str, owner: str, key: str, *, expected_kind=None) -> GenerationJob:
        from .runtime_config import configuration_snapshot

        with configuration_snapshot(self.config, self.db) as (config, session):
            topic = session.scalar(select(Topic).where(Topic.id == topic_id, visible(Topic, owner)).with_for_update())
            if not topic:
                raise HTTPException(404, "专题不存在或无权访问")
            if expected_kind and topic.kind != expected_kind:
                raise HTTPException(404, "该类型的定制配置不存在")
            if topic.status != "active":
                raise HTTPException(409, "专题已停用")
            previous = session.scalar(select(GenerationJob).where(
                GenerationJob.idempotency_scope == f"user:{owner}:{topic.kind}",
                GenerationJob.idempotency_key == key))
            if previous:
                if (previous.topic_id != topic.id or
                        (previous.input_json.get("recipe") or {}).get("config_revision") != topic.config_revision):
                    raise HTTPException(409, "该幂等键已经用于不同的配置")
                return previous
            active = session.scalar(select(GenerationJob).where(
                GenerationJob.topic_id == topic.id, GenerationJob.owner_user_id == owner,
                GenerationJob.status.in_(["queued", "running"])).order_by(GenerationJob.created_at).limit(1))
            if active:
                return active
            skill_id = topic.recipe_json.get("skill_id")
            if skill_id and skill_id not in config.skills:
                raise HTTPException(409, "专题指定的 Skill 已移除，请更新专题研究配置")
            # A public topic's user-triggered run stays private, with its explicit method.
            stamp = now()
            return self.jobs.submit(
                kind=topic.kind,
                owner=owner,
                prompt=topic.recipe_json.get("objective") or topic.prompt,
                scope=topic.scope_json,
                key=key,
                topic_id=topic.id,
                skill_id=skill_id,
                recipe={**topic.recipe_json, "config_revision": topic.config_revision},
                window={"start": (stamp - timedelta(days=topic.lookback_days)).isoformat(),
                        "end": stamp.isoformat()} if topic.kind == "brief" else topic.recipe_json.get("research_window"),
                _config=config,
                _session=session,
            )

    def import_presets(self):
        from .runtime_config import ConfigDocument, sync_topics
        from .storage import AdminConfiguration
        from .featured import seed

        with self.db.session.begin() as session:
            session.execute(text("SELECT pg_advisory_xact_lock(48131620)"))
            stored = session.get(AdminConfiguration, 1)
            presets = ConfigDocument.model_validate(stored.data).presets if stored else self.config.presets
            sync_topics(session, presets)
            seed(session)
        return len(presets)

    def schedule(self, *, force: bool = False) -> list[str]:
        from .runtime_config import configuration_snapshot

        with configuration_snapshot(self.config, self.db) as (config, session):
            ids = self._schedule(config, session, force=force)
        # Personal schedules commit independently of platform preset submission.
        with configuration_snapshot(self.config, self.db) as (config, session):
            ids.extend(self._schedule_personal(config, session))
        return ids

    def configure_schedule(self, topic_id, owner, payload):
        from .topic_schedule import next_slot

        with self.db.session.begin() as session:
            topic = session.scalar(select(Topic).where(
                Topic.id == topic_id, Topic.owner_user_id == owner, Topic.source == "user",
                Topic.status == "active").with_for_update())
            if not topic:
                raise HTTPException(404, "个人专题不存在或无权修改")
            previous = topic.schedule_config or {}
            values = payload.model_dump()
            # A retry of the same save must not postpone the next run.
            if all(previous.get(k) == v for k, v in values.items()):
                return topic
            topic.schedule_config = {
                **values, "timezone": "Asia/Shanghai",
                "revision": previous.get("revision", 0) + 1,
                "next_run_at": next_slot(payload, now()).isoformat() if payload.enabled else None,
                "last_job_id": previous.get("last_job_id"),
                "last_submitted_at": previous.get("last_submitted_at"),
                "last_status": "scheduled" if payload.enabled else "disabled",
            }
            session.flush()
            return topic

    def _schedule_personal(self, config, session):
        from .topic_schedule import latest_slot, next_slot, settings_from_state

        # Different batches may contain the same users in opposite order. Only one
        # scheduler can acquire per-user submission locks across a batch at a time.
        if not session.scalar(text("SELECT pg_try_advisory_xact_lock(48131622)")):
            return []
        stamp = now()
        due = session.scalars(select(Topic).where(
            Topic.source == "user", Topic.owner_user_id.is_not(None), Topic.status == "active",
            Topic.schedule_config["enabled"].as_boolean().is_(True),
            Topic.schedule_config["next_run_at"].as_string() <= stamp.isoformat(),
            or_(Topic.schedule_config["retry_after"].as_string().is_(None),
                Topic.schedule_config["retry_after"].as_string() <= stamp.isoformat()),
        ).order_by(Topic.schedule_config["next_run_at"].as_string(), Topic.id)
          .limit(100).with_for_update(skip_locked=True)).all()
        ids = []
        for topic in due:
            state = dict(topic.schedule_config)
            schedule = settings_from_state(state)
            # Manual runs and scheduled runs share the same topic; never stack recurring work.
            active = session.scalar(select(GenerationJob.id).where(
                GenerationJob.topic_id == topic.id, GenerationJob.owner_user_id == topic.owner_user_id,
                GenerationJob.status.in_(["queued", "running"])).limit(1))
            if active:
                topic.schedule_config = {**state, "last_status": "waiting_previous",
                                         "retry_after": (stamp + timedelta(seconds=60)).isoformat()}
                continue
            slot = latest_slot(schedule, stamp)
            skill_id = topic.recipe_json.get("skill_id")
            if skill_id and skill_id not in config.skills:
                topic.schedule_config = {**state, "enabled": False, "next_run_at": None,
                                         "last_status": "invalid_skill"}
                continue
            try:
                with session.begin_nested():
                    job = self.jobs.submit(
                        kind=topic.kind, owner=topic.owner_user_id, topic_id=topic.id,
                        prompt=topic.prompt, scope=topic.scope_json, skill_id=skill_id,
                        recipe={**topic.recipe_json, "config_revision": topic.config_revision},
                        key=f"schedule:{topic.id}:{state['revision']}:{slot.isoformat()}",
                        window={"start": (slot - timedelta(days=schedule.lookback_days)).isoformat(),
                                "end": slot.isoformat()}, _config=config, _session=session,
                    )
            except HTTPException as exc:
                if exc.status_code != 429:
                    raise
                topic.schedule_config = {**state, "last_status": "waiting_capacity",
                                         "retry_after": (stamp + timedelta(seconds=60)).isoformat()}
                continue
            ids.append(job.id)
            topic.schedule_config = {**state, "next_run_at": next_slot(schedule, stamp).isoformat(),
                                     "retry_after": None, "last_job_id": job.id,
                                     "last_submitted_at": stamp.isoformat(), "last_status": "submitted"}
        return ids

    def _schedule(self, config, session, *, force: bool) -> list[str]:
        ids = []
        for preset in config.presets:
            if not preset.enabled and not force:
                continue
            interval = preset.interval_minutes * 60
            end = int(now().timestamp()) // interval * interval
            window = {
                "start": datetime.fromtimestamp(end - interval, timezone.utc).isoformat(),
                "end": datetime.fromtimestamp(end, timezone.utc).isoformat(),
            }
            topic = session.scalar(select(Topic).where(Topic.preset_key == preset.key))
            if not topic:
                raise RuntimeError("Run import-presets before starting scheduler")
            version = digest([preset.model_dump(), topic.config_revision, topic.id])[:12]
            job = self.jobs.submit(
                kind="topic_report" if preset.kind == "topic" else "brief",
                owner=None,
                prompt=preset.prompt,
                scope=preset.scope,
                key=f"{end}:{version}",
                skill_id=preset.skill_id,
                topic_id=topic.id if topic else None,
                preset_key=preset.key,
                window=window,
                publication_mode=preset.publication_mode,
                _config=config,
                _session=session,
                recipe={**topic.recipe_json, "config_revision": topic.config_revision} if topic else None,
            )
            ids.append(job.id)
        return ids
