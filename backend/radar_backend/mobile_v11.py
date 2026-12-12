from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from pydantic import BaseModel, Field, model_validator
from sqlalchemy import case, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert

from .auth import Auth
from .card_contract import key_facts, source_excerpt
from .documents import document_lines, document_v11, export_docx, local_time, receive
from .navigation import COLUMN_CODES, HOME_COLUMNS, TOPIC_ALIASES, local_official_topic
from .schemas import Envelope
from .services import visible
from .storage import (
    Content,
    ContentCitation,
    ContentRevision,
    DocumentFeedback,
    Notification,
    TopicSubscription,
)


class ReadNotices(BaseModel):
    notice_ids: list[UUID] = Field(default_factory=list, max_length=200)
    all: bool = False

    @model_validator(mode="after")
    def selection(self):
        if self.all == bool(self.notice_ids):
            raise ValueError("请选择通知编号或全部已读")
        return self


class SubscriptionRequest(BaseModel):
    push: bool


class FeedbackRequest(BaseModel):
    mark: Literal["useful", "useless", "known"] | None


def mobile_router(db, config, contents, topics):
    router = APIRouter(prefix="/api/v1/mobile")
    auth = Auth(config.settings)

    def user(authorization: Annotated[str | None, Header()] = None):
        return auth.user(authorization)

    User = Annotated[str, Depends(user)]

    @router.get("/calendar", response_model=Envelope[dict])
    async def calendar(
        owner: User,
        month: str = Query(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$"),
        type: Literal["all", "js", "patent", "trial", "reg", "tcm"] = "all",
    ):
        from .calendar import mobile_calendar, month_dates

        try:
            first, last = month_dates(month)
        except ValueError as exc:
            raise HTTPException(422, "月份无效") from exc
        return await mobile_calendar(db, config, owner, first, last, type)

    @router.get("/media/{handle}")
    def media_image(handle: str, owner: User):
        from .media import authorized_image
        return authorized_image(db, config.effective(db).settings, handle, owner=owner)

    def tag_query(tag_id, owner):
        query = (
            select(Content, ContentRevision)
            .join(
                ContentRevision,
                (ContentRevision.content_id == Content.id)
                & (ContentRevision.revision == Content.current_revision),
            )
            .where(
                visible(Content, owner),
                Content.kind == "brief",
                Content.status.in_(["published", "withdrawn"]),
                Content.published_at.is_not(None),
                ContentRevision.document_json.contains({"entity_tags": [{"tag_id": tag_id}]}),
            )
        )
        if config.settings.environment == "production":
            query = query.where(Content.is_demo.is_(False))
        return query

    @router.get("/tags/{tag_id:path}/feed", response_model=Envelope[dict])
    def tag_feed(
        tag_id: str,
        owner: User,
        page: int = Query(1, ge=1, le=10000),
        page_size: int = Query(20, ge=1, le=100),
        column: str | None = None,
    ):
        from .documents import decorate_summaries

        selected = contents.page(
            owner,
            entity_tag=tag_id,
            column=column,
            page_number=page,
            limit=page_size,
            include_withdrawn=True,
            brief_only=True,
        )
        with db.session.begin() as session:
            row = session.execute(
                tag_query(tag_id, owner).order_by(Content.published_at.desc(), Content.id).limit(1)
            ).first()
            tag = (
                next((t for t in row[1].document_json.get("entity_tags", []) if t["tag_id"] == tag_id), None)
                if row
                else None
            )
            for item in sorted(selected.items, key=lambda item: item.id):
                receive(session, owner, item.id)
            items = decorate_summaries(session, selected.items, owner)
            unread = session.scalar(
                select(func.count())
                .select_from(Notification)
                .where(Notification.user_id == owner, Notification.read.is_(False))
            )
        return Envelope(
            total=selected.total,
            mock=any(i["is_demo"] for i in items),
            data={
                "tag": tag or {"tag_id": tag_id, "kind": "unknown", "label": None},
                "items": items,
                "total": selected.total,
                "next_page": selected.next_page,
                "unread_notices": unread,
            },
        )

    @router.get("/tags/{tag_id:path}/summary", response_model=Envelope[dict])
    def tag_summary(tag_id: str, owner: User):
        from .storage import now

        with db.session() as session:
            query = tag_query(tag_id, owner)
            row = session.execute(query.order_by(Content.published_at.desc(), Content.id).limit(1)).first()
            tag = (
                next((t for t in row[1].document_json.get("entity_tags", []) if t["tag_id"] == tag_id), None)
                if row
                else None
            )
            total = session.scalar(select(func.count()).select_from(query.subquery()))
            counts = {
                column: session.scalar(
                    select(func.count()).select_from(
                        query.where(ContentRevision.document_json.contains({"columns": [column]})).subquery()
                    )
                )
                for column in COLUMN_CODES
            }
            demo = (
                session.scalar(
                    select(func.count()).select_from(query.where(Content.is_demo.is_(True)).subquery())
                )
                > 0
            )
        available = tag and tag["kind"] in {"org", "drug", "target"}
        return Envelope(
            status="normal" if available else "summary_unavailable",
            mock=demo,
            coverage_statement="仅统计你可访问的本地已生成文章，包含撤回记录；不代表行业总量。"
            if available
            else "该标签暂无概况，可继续查看下方同类内容。",
            data={
                "tag": tag or {"tag_id": tag_id, "kind": "unknown", "label": None},
                "blocks": [
                    {
                        "block_id": "tag-overview",
                        "type": "paragraph",
                        "text": f"本地共有 {total} 篇涉及{tag['label']}的文章，包含撤回记录。",
                    }
                ]
                if available
                else [],
                "counts_by_column": counts,
                "computed_at": local_time(now()),
                "source": "deterministic",
            },
        )

    def document(content_id, owner, kind=None):
        article = contents.detail(str(content_id), owner, kind, include_withdrawn=True)
        with db.session.begin() as session:
            receive(session, owner, article.id, read=True)
            article = contents.detail(str(content_id), owner, kind, include_withdrawn=True)
            return document_v11(session, article, owner)

    @router.get("/reports/{report_id}/export")
    def export_report(report_id: UUID, owner: User, format: Literal["docx", "md"] = "docx"):
        doc = document(report_id, owner, "topic_report")
        body = export_docx(doc) if format == "docx" else "\n\n".join(document_lines(doc)).encode("utf-8")
        return Response(
            body,
            media_type=(
                "application/vnd.openxmlformats-officedocument.wordprocessingml.document"
                if format == "docx"
                else "text/markdown; charset=utf-8"
            ),
            headers={
                "Content-Disposition": f'attachment; filename="report-{report_id}.{format}"',
                "Cache-Control": "private, no-store",
            },
        )

    @router.get("/notifications", response_model=Envelope[dict])
    def notifications(
        owner: User,
        since: str | None = None,
        unread_only: bool = False,
        page: int = Query(1, ge=1, le=10000),
        page_size: int = Query(20, ge=1, le=100),
    ):
        from datetime import datetime

        from .documents import BEIJING

        query = (
            select(Notification, Content)
            .join(Content)
            .where(Notification.user_id == owner, visible(Content, owner))
        )
        if config.settings.environment == "production":
            query = query.where(Content.is_demo.is_(False))
        if unread_only:
            query = query.where(Notification.read.is_(False))
        if since:
            try:
                query = query.where(
                    Notification.created_at > datetime.fromisoformat(since).replace(tzinfo=BEIJING)
                )
            except ValueError as exc:
                raise HTTPException(422, "since 应为北京时间日期或时间") from exc
        priority = case((Notification.kind.in_(["correction", "withdrawal", "terminal_closure"]), 0), else_=1)
        with db.session() as session:
            total = session.scalar(select(func.count()).select_from(query.subquery()))
            rows = session.execute(
                query.order_by(priority, Notification.created_at.desc(), Notification.id)
                .offset((page - 1) * page_size)
                .limit(page_size)
            ).all()
            items = [
                {
                    "notice_id": n.id,
                    "type": n.kind,
                    "title": n.title,
                    "summary": n.summary,
                    "doc_id": c.id,
                    "doc_type": "report" if c.kind == "topic_report" else "article",
                    "judgment_id": None,
                    "topic_id": c.topic_id,
                    "created_at": local_time(n.created_at),
                    "read": n.read,
                    "event_key": n.event_key,
                    "field_diffs": n.details.get("field_diffs", []),
                }
                for n, c in rows
            ]
        return Envelope(
            total=total, data={"items": items, "next_page": page + 1 if page * page_size < total else None}
        )

    @router.post("/notifications/read", response_model=Envelope[dict])
    def read_notifications(payload: ReadNotices, owner: User):
        statement = update(Notification).where(Notification.user_id == owner)
        if not payload.all:
            statement = statement.where(Notification.id.in_([str(i) for i in payload.notice_ids]))
        with db.session.begin() as session:
            result = session.execute(statement.values(read=True))
        return Envelope(data={"updated": result.rowcount})

    @router.post("/topics/{topic_id}/subscribe", response_model=Envelope[dict])
    def subscribe(topic_id: str, payload: SubscriptionRequest, owner: User):
        from .services import topic_view

        canonical = TOPIC_ALIASES.get(topic_id)
        with db.session.begin() as session:
            if canonical:
                topic = local_official_topic(session, canonical)
                if topic is None:
                    raise HTTPException(404, "官方专题尚无可关注的本地内容")
            else:
                try:
                    topic = topics.get(str(UUID(topic_id)), owner)
                except ValueError as exc:
                    raise HTTPException(404, "专题不存在") from exc
            if topic.status != "active":
                raise HTTPException(409, "专题已停用")
            session.execute(
                insert(TopicSubscription)
                .values(user_id=owner, topic_id=topic.id, push=payload.push)
                .on_conflict_do_update(index_elements=["user_id", "topic_id"], set_={"push": payload.push})
            )
        return Envelope(
            data={
                **topic_view(topic),
                **({"topic_id": canonical} if canonical else {}),
                "subscribed": payload.push,
                "effective_status_after_action": "已关注，将在站内通知中显示新内容；系统推送未启用。"
                if payload.push
                else "已取消关注，后续不再发送专题新内容通知。",
            }
        )

    @router.post("/docs/{doc_id}/feedback", response_model=Envelope[dict])
    def feedback(doc_id: UUID, payload: FeedbackRequest, owner: User):
        contents.detail(str(doc_id), owner, include_withdrawn=True)
        with db.session.begin() as session:
            session.execute(
                insert(DocumentFeedback)
                .values(user_id=owner, content_id=str(doc_id), mark=payload.mark)
                .on_conflict_do_update(index_elements=["user_id", "content_id"], set_={"mark": payload.mark})
            )
        return Envelope(data={"doc_id": str(doc_id), "my_mark": payload.mark})

    def judgment_rows(owner):
        with db.session() as session:
            query = (
                select(Content, ContentRevision)
                .join(
                    ContentRevision,
                    (ContentRevision.content_id == Content.id)
                    & (ContentRevision.revision == Content.current_revision),
                )
                .where(
                    visible(Content, owner),
                    Content.status.in_(["published", "withdrawn"]),
                    Content.published_at.is_not(None),
                    ContentRevision.document_json.has_key("judgment"),
                )
            )  # noqa: E711
            if config.settings.environment == "production":
                query = query.where(Content.is_demo.is_(False))
            return [
                (c, r.document_json["judgment"])
                for c, r in session.execute(query)
                if isinstance(r.document_json.get("judgment"), dict)
            ]

    @router.get("/judgments", response_model=Envelope[dict])
    def judgments(
        owner: User,
        state: str | None = None,
        topic_id: UUID | None = None,
        page: int = Query(1, ge=1, le=10000),
        page_size: int = Query(20, ge=1, le=100),
    ):
        rows = [
            {**j, "doc_id": c.id}
            for c, j in judgment_rows(owner)
            if (not state or j.get("state") in state.split(","))
            and (not topic_id or c.topic_id == str(topic_id))
        ]
        total = len(rows)
        return Envelope(
            total=total,
            data={
                "items": rows[(page - 1) * page_size : page * page_size],
                "next_page": page + 1 if page * page_size < total else None,
            },
            coverage_statement="仅展示已有明确依据和跟踪条件的研判；暂无记录不代表没有风险。",
        )

    @router.get("/judgments/{judgment_id}", response_model=Envelope[dict])
    def judgment(judgment_id: str, owner: User):
        for content, item in judgment_rows(owner):
            if item.get("judgment_id") == judgment_id:
                return Envelope(
                    data={
                        **item,
                        "doc_id": content.id,
                        "related_docs": [
                            {
                                "doc_id": content.id,
                                "doc_type": "report" if content.kind == "topic_report" else "article",
                            }
                        ],
                    }
                )
        raise HTTPException(404, "研判不存在或无权访问")

    @router.get("/meta", response_model=Envelope[dict])
    async def meta(owner: User):
        import asyncio
        import logging

        from .reader_sources import source_metadata
        from .upstream import CachedMCP, connect_mcp

        sources, missing, fresh = [], [], {}
        try:
            effective = config.effective(db)
            async with asyncio.timeout(15), connect_mcp(effective.settings) as transport:
                client = CachedMCP(
                    transport, db, effective.settings, owner, effective.policy.cache_ttl_seconds
                )
                await client.list_tools()
                payload, _ = await client.call("ontology_describe", {})
            sources, missing, fresh = source_metadata(payload)
        except Exception:
            # Capability explanation still works when MCP is unavailable; don't fabricate freshness.
            logging.getLogger(__name__).warning("Upstream source metadata currently unavailable")
        return Envelope(
            status="partial_coverage",
            coverage_statement="各来源覆盖范围以本次查询返回的说明为准。",
            sources_fresh_to=fresh,
            data={
                "contract_version": "v1.1",
                "addenda": ["v1.2"],
                "home_columns": HOME_COLUMNS,
                "sources": sources,
                "not_connected": missing,
                "capabilities": {
                    "documents": True,
                    "notifications": True,
                    "system_push": False,
                    "external_verification": False,
                    "judgment_generation": False,
                },
                "enums": {
                    "tag_kind": ["org", "drug", "target", "indication", "modality", "event_type"],
                    "column_code": COLUMN_CODES,
                    "card_kind": ["fact", "judgment", "lead"],
                    "status": [
                        "normal",
                        "partial_coverage",
                        "unresolved",
                        "ambiguous",
                        "slot_empty",
                        "not_built",
                        "unreplayable",
                        "pending_review",
                        "summary_unavailable",
                    ],
                },
            },
        )

    @router.get("/provenance/{version_id}", response_model=Envelope[dict])
    def provenance(version_id: str, owner: User):
        with db.session() as session:
            query = (
                select(ContentCitation)
                .join(Content, Content.id == ContentCitation.content_id)
                .where(
                    or_(
                        ContentCitation.evidence_version_id == version_id,
                        ContentCitation.snapshot_json.contains({"citations": [{"version_id": version_id}]}),
                        ContentCitation.snapshot_json.contains({"key_facts": [{"version_id": version_id}]}),
                    ),
                    visible(Content, owner),
                    Content.status.in_(["published", "withdrawn"]),
                    Content.published_at.is_not(None),
                )
            )
            if config.settings.environment == "production":
                query = query.where(Content.is_demo.is_(False))
            citation = session.scalar(query.limit(1))
            if not citation:
                raise HTTPException(404, "未找到可访问的原件")
            from .reader_sources import reader_source_groups

            snapshot = citation.snapshot_json
            all_sources = reader_source_groups([snapshot])[0]
            sources = [source for source in all_sources if source.get("version_id") == version_id]
            if not sources and citation.evidence_version_id == version_id:
                sources = [source for source in all_sources if not source.get("version_id")]
            original = snapshot.get("original") or {}
            archive_excerpt = source_excerpt(snapshot, version_id=version_id)
            excerpt = original.get("excerpt", "") if original.get("version_id") == version_id else ""
            if archive_excerpt:
                excerpt = archive_excerpt["text"]
            return Envelope(
                status="partial_coverage",
                coverage_statement="仅展示保存的来源和摘录，未提供的原图不作补造。",
                data={
                    "version_id": version_id,
                    "source_name": sources[0]["name"] if sources else "参考资料",
                    "original_url": sources[0].get("url") if sources else None,
                    "title": sources[0].get("title") if sources else "参考资料",
                    "excerpt": excerpt,
                    "key_facts": key_facts(snapshot, version_id=version_id),
                    "reader_sources": sources,
                    "related_media": [],
                    "confidence_parts": [],
                },
            )

    return router
