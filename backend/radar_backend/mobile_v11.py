import base64
import binascii
from contextlib import asynccontextmanager
from html import escape

import jwt
from fastapi.responses import HTMLResponse
from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, Header, HTTPException, Query, Response
from pydantic import BaseModel, Field, field_validator, model_validator
from sqlalchemy import case, delete, func, or_, select, update
from sqlalchemy.dialects.postgresql import insert

from .auth import Auth
from .card_contract import key_facts, source_excerpt
from .documents import decorate_summaries, document_lines, export_docx, local_time, read_document, receive_many
from .navigation import COLUMN_CODES, HOME_COLUMNS, local_official_topic
from .profile_fields import normalize_affiliations
from .schemas import Envelope
from .services import article_summary, summary_columns, visible
from .storage import (
    CalendarFollow,
    Content,
    ContentCitation,
    ContentRevision,
    DocumentFeedback,
    ReaderAction,
    ReadingEvent,
    ReaderProfile,
    ReaderFeedback,
    now,
    Notification,
    TopicSubscription,
)


class Activity(BaseModel):
    event_id: UUID
    doc_id: UUID
    kind: Literal["impression", "dwell", "evidence", "share"]
    dwell_ms: int | None = Field(default=None, ge=1, le=3600000)


class ActivityBatch(BaseModel):
    events: list[Activity] = Field(min_length=1, max_length=50)


class FavoriteImport(BaseModel):
    ids: list[UUID] = Field(min_length=1, max_length=100)


class ActionRequest(BaseModel):
    enabled: bool


class CalendarOriginals(BaseModel):
    month: str = Field(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")
    version_ids: list[Annotated[str, Field(min_length=1, max_length=256)]] = Field(min_length=1, max_length=5)


class CalendarSelection(ActionRequest):
    month: str = Field(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")
    milestone_id: str = Field(pattern=r"^schedule:[a-f0-9]{64}$")


class AvatarUpdate(BaseModel):
    # The client sends only a 128 x 128 RGBA thumbnail, without file metadata.
    pixels: str = Field(max_length=87384)


class TextFeedback(BaseModel):
    message: str = Field(min_length=1, max_length=1500)
    doc_id: UUID | None = None


class ProfileUpdate(BaseModel):
    nickname: str | None = Field(None, max_length=30)
    search: str | None = Field(None, max_length=200)
    clear_searches: bool = False
    affiliations: list[str] | None = None

    @field_validator("affiliations")
    @classmethod
    def valid_affiliations(cls, value):
        if value is None:
            return None
        try:
            return normalize_affiliations(value)
        except ValueError as error:
            raise ValueError(str(error)) from error


class DismissNotices(BaseModel):
    notice_ids: list[UUID] = Field(min_length=1, max_length=100)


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
    mark: Literal["useful", "useless", "known", "wrong"] | None
    card_id: str | None = Field(None,max_length=160)


def notification_query(owner, settings):
    linked = visible(Content, owner)
    if settings.environment == "production":
        linked = linked & Content.is_demo.is_(False)
    return select(Notification, Content).outerjoin(Content).where(
        Notification.user_id == owner,
        ~Notification.dismissed,
        or_(linked, Notification.kind == "calendar_due"),
    )


def unread_count(session, owner, settings):
    query = notification_query(owner, settings).where(Notification.read.is_(False))
    return session.scalar(query.with_only_columns(func.count(Notification.id)))


def mobile_router(db, config, contents, topics):
    from .media import image_client
    pool = None

    @asynccontextmanager
    async def lifespan(app):
        nonlocal pool
        with image_client() as pool:
            yield

    router = APIRouter(prefix="/api/v1/mobile", lifespan=lifespan)
    auth = Auth(config.settings, db)

    def user(authorization: Annotated[str | None, Header()] = None):
        return auth.user(authorization)

    User = Annotated[str, Depends(user)]

    @router.get("/calendar", response_model=Envelope[dict])
    def calendar(
        owner: User,
        month: str = Query(pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$"),
        include_follows: bool = False,
        type: Literal["all", "js", "patent", "trial", "reg", "tcm"] = "all",
    ):
        from .calendar import mobile_calendar, month_dates

        try:
            month_dates(month)
        except ValueError as exc:
            raise HTTPException(422, "月份无效") from exc
        result = mobile_calendar(db, config.settings, month, type)
        if include_follows and result.data["milestones"]:
            with db.session() as session:
                followed = set(session.scalars(select(CalendarFollow.milestone_id).where(
                    CalendarFollow.user_id == owner, CalendarFollow.month == month)))
            result.data["milestones"] = [
                {**item, "is_reminded": item["milestone_id"] in followed}
                for item in result.data["milestones"]
            ]
        return result

    @router.post("/calendar/originals", response_model=Envelope[dict])
    async def originals(payload: CalendarOriginals, owner: User):
        from .calendar import calendar_originals

        return await calendar_originals(db, config, payload.month, payload.version_ids)

    @router.post("/calendar/follow", response_model=Envelope[dict])
    def follow_calendar(payload: CalendarSelection, owner: User):
        from .calendar import month_dates, month_entries

        try:
            month_dates(payload.month)
        except ValueError as exc:
            raise HTTPException(422, "月份无效") from exc
        key = dict(user_id=owner, month=payload.month, milestone_id=payload.milestone_id)
        if payload.enabled:
            entries = month_entries(db, config.settings, payload.month)
            if not any(item.get("milestone_id") == payload.milestone_id for item in entries):
                raise HTTPException(404, "该节点已变更，请刷新日历")
        with db.session.begin() as session:
            if payload.enabled:
                session.execute(insert(CalendarFollow).values(**key).on_conflict_do_nothing())
            else:
                session.execute(delete(CalendarFollow).filter_by(**key))
        return Envelope(data={"is_reminded": payload.enabled})

    @router.get("/objects/search", response_model=Envelope[dict])
    def search_objects(owner: User, q: str = Query(min_length=1, max_length=64), limit: int = Query(5, ge=1, le=20)):
        from .keyword_search import local_objects

        query = q.strip()
        if not query:
            raise HTTPException(400, "请输入对象名称")
        return Envelope(data={"items": local_objects(db, config.settings, owner, query, limit)})

    @router.get("/search", response_model=Envelope[dict])
    async def search(
        owner: User,
        q: str = Query(min_length=1, max_length=64),
        scope: Literal["local", "cards", "archive"] = "local",
        column_code: str | None = Query(None, max_length=32),
        topic_id: str | None = Query(None, max_length=128),
        limit: int = Query(20, ge=1, le=50),
        offset: int = Query(0, ge=0),
    ):
        from starlette.concurrency import run_in_threadpool

        from .keyword_search import local_search, upstream_search

        query = q.strip()
        if not query or (column_code and column_code not in COLUMN_CODES):
            raise HTTPException(400, "请输入关键词并选择有效栏目")
        settings = (await run_in_threadpool(config.effective, db)).settings
        if scope == "local":
            items = await run_in_threadpool(local_search, db, settings, owner, query, column_code, topic_id, limit)
            return Envelope(data={"items": items})
        maximum = 30 if scope == "archive" else 50
        return Envelope(data=await upstream_search(settings, query, scope, column_code, topic_id, min(limit, maximum), offset))

    @router.get("/media/{handle}")
    def media_image(handle: str, owner: User):
        from .media import authorized_image
        return authorized_image(db, config.effective(db).settings, handle, owner=owner, pool=pool)

    def tag_query(tag_id, owner):
        query = (
            select(ContentRevision.document_json["entity_tags"])
            .select_from(Content)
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

    def latest_tag(session, query, tag_id):
        tags = session.scalar(query.order_by(Content.published_at.desc(), Content.id).limit(1))
        return next((t for t in tags or [] if isinstance(t, dict) and t.get("tag_id") == tag_id), None)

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
            tag = latest_tag(session, tag_query(tag_id, owner), tag_id)
            receive_many(session, owner, [item.id for item in selected.items])
            items = decorate_summaries(session, selected.items, owner)
            unread = unread_count(session, owner, config.settings)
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
            tag = latest_tag(session, query, tag_id)
            column_counts = [
                func.count().filter(ContentRevision.document_json.contains({"columns": [column]}))
                for column in COLUMN_CODES
            ]
            total, demo, *values = session.execute(query.with_only_columns(
                func.count(), func.count().filter(Content.is_demo.is_(True)), *column_counts
            )).one()
            counts = dict(zip(COLUMN_CODES, values, strict=True))
        available = tag and tag.get("kind") in {"org", "drug", "target"} and tag.get("label")
        return Envelope(
            status="normal" if available else "summary_unavailable",
            mock=demo > 0,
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
        with db.session.begin() as session:
            _, doc = read_document(session, contents, content_id, owner, kind)
            return doc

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
        after_id: UUID | None = None,
        page: int = Query(1, ge=1, le=10000),
        page_size: int = Query(20, ge=1, le=100),
    ):
        from datetime import datetime

        from .documents import BEIJING

        query = notification_query(owner, config.settings)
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
            total = session.scalar(query.with_only_columns(func.count(Notification.id)))
            if after_id:
                # A dismissed row remains a valid boundary, even after the list shrinks.
                anchor = session.execute(select(priority, Notification.created_at).where(
                    Notification.user_id == owner, Notification.id == str(after_id)
                )).one_or_none()
                if anchor is None:
                    raise HTTPException(404, "通知不存在")
                rank, stamp = anchor
                query = query.where(or_(
                    priority > rank,
                    (priority == rank) & (Notification.created_at < stamp),
                    (priority == rank) & (Notification.created_at == stamp) & (Notification.id > str(after_id)),
                ))
            else:
                query = query.offset((page - 1) * page_size)
            rows = session.execute(query.order_by(
                priority, Notification.created_at.desc(), Notification.id
            ).limit(page_size + 1)).all()
            more = len(rows) > page_size
            items = [
                {
                    "notice_id": n.id,
                    "type": n.kind,
                    "title": n.title,
                    "summary": n.summary,
                    "doc_id": c.id if c else None,
                    "calendar_date": n.details.get("date"),
                    "doc_type": ("report" if c.kind == "topic_report" else "article") if c else None,
                    "judgment_id": None,
                    "topic_id": c.topic_id if c else None,
                    "created_at": local_time(n.created_at),
                    "read": n.read,
                    "event_key": n.event_key,
                    "field_diffs": n.details.get("field_diffs", []),
                }
                for n, c in rows[:page_size]
            ]
        return Envelope(
            total=total, data={"items": items, "can_dismiss": True,
                               "next_after_id": items[-1]["notice_id"] if more else None,
                               "next_page": page + 1 if more and not after_id else None}
        )

    @router.post("/notifications/dismiss", response_model=Envelope[dict])
    def dismiss_notices(payload: DismissNotices, owner: User):
        with db.session.begin() as session:
            session.execute(update(Notification).where(
                Notification.user_id == owner, Notification.id.in_([str(key) for key in payload.notice_ids])
            ).values(dismissed=True, read=True))
        return Envelope(data={"deleted": True})

    @router.post("/notifications/{notice_id}/dismiss", response_model=Envelope[dict])
    def dismiss_notification(notice_id: UUID, owner: User):
        # Retain the unique event key so dispatch and calendar jobs cannot recreate it.
        with db.session.begin() as session:
            result = session.execute(update(Notification).where(
                Notification.user_id == owner, Notification.id == str(notice_id)
            ).values(dismissed=True, read=True))
            if not result.rowcount:
                raise HTTPException(404, "通知不存在")
        return Envelope(data={"deleted": True})

    @router.post("/notifications/read", response_model=Envelope[dict])
    def read_notifications(payload: ReadNotices, owner: User):
        statement = update(Notification).where(Notification.user_id == owner, ~Notification.dismissed)
        if not payload.all:
            statement = statement.where(Notification.id.in_([str(i) for i in payload.notice_ids]))
        with db.session.begin() as session:
            result = session.execute(statement.values(read=True))
        return Envelope(data={"updated": result.rowcount})

    @router.post("/topics/{topic_id}/subscribe", response_model=Envelope[dict])
    def subscribe(topic_id: str, payload: SubscriptionRequest, owner: User):
        from .services import topic_view

        from .featured import resolve
        _, canonical = resolve(db, topic_id)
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

    def readable(owner):
        query = select(Content).where(
            visible(Content, owner), Content.status == "published", Content.published_at.is_not(None)
        )
        if config.settings.environment == "production":
            query = query.where(Content.is_demo.is_(False))
        return query

    def public_briefs(owner):
        return (readable(owner).add_columns(ContentRevision)
                .join(ContentRevision, (ContentRevision.content_id == Content.id)
                      & (ContentRevision.revision == Content.current_revision))
                .where(Content.source == "platform", Content.kind == "brief"))

    @router.get("/docs/{doc_id}/related", response_model=Envelope[dict])
    def related(doc_id: UUID, owner: User, page: int = Query(1, ge=1, le=100)):
        column = ContentRevision.document_json["column_code"].astext
        with db.session() as session:
            original = session.execute(
                public_briefs(owner).with_only_columns(column).select_from(Content)
                .where(Content.id == str(doc_id))
            ).first()
            if not original or not original[0]:
                return Envelope(data={"items": [], "has_more": False})
            query = (public_briefs(owner).where(Content.id != str(doc_id), column == original[0])
                     .order_by(Content.published_at.desc(), Content.id.desc()))
            rows = session.execute(query.options(summary_columns()).offset((page - 1) * 5).limit(6)).all()
            items = decorate_summaries(session, [article_summary(c, rev) for c, rev in rows[:5]], owner)
            return Envelope(data={"items": items, "has_more": len(rows) > 5, "reason": "同栏目"})

    @router.get("/discovery", response_model=Envelope[dict])
    def discovery(owner: User):
        end = datetime.now(timezone.utc)
        start = end - timedelta(days=7)
        column = ContentRevision.document_json["column_code"].astext
        # Only count public content. Never expose user search terms or private titles.
        week = public_briefs(owner).where(Content.published_at.between(start, end))
        with db.session() as session:
            counts = dict(session.execute(week.with_only_columns(column, func.count())
                                          .select_from(Content).group_by(column)).all())
            scores = (select(ReaderAction.content_id, func.count().label("likes"))
                      .where(ReaderAction.action == "likes", ReaderAction.updated_at >= start)
                      .group_by(ReaderAction.content_id).subquery())
            rows = session.execute(
                week.outerjoin(scores, scores.c.content_id == Content.id)
                .options(summary_columns())
                .order_by(scores.c.likes.desc().nullslast(), Content.published_at.desc(), Content.id.desc())
                .limit(10)
            ).all()
            items = decorate_summaries(session, [article_summary(c, rev) for c, rev in rows[:5]], owner)
            terms = list(dict.fromkeys(tag for _, rev in rows for tag in rev.subject_tags
                                       if isinstance(tag, str) and 1 < len(tag) <= 24))
        return Envelope(data={"items": items, "terms": terms[:12],
                              "weekly_counts": {k: v for k, v in counts.items() if k},
                              "updated_at": end.isoformat(), "ranking": "近七天公开快讯按点赞数、发布时间排序"})

    @router.post("/me/events", response_model=Envelope[dict])
    def events(payload: ActivityBatch, owner: User):
        ids = {str(event.doc_id) for event in payload.events}
        with db.session.begin() as session:
            valid = set(session.scalars(readable(owner).with_only_columns(Content.id).where(Content.id.in_(ids))))
            if ids != valid:
                raise HTTPException(404, "内容不存在或无权访问")
            rows = []
            for event in payload.events:
                if (event.kind=="dwell") != (event.dwell_ms is not None):
                    raise HTTPException(422, "停留时长与事件类型不匹配")
                rows.append(dict(id=str(event.event_id), user_id=owner, content_id=str(event.doc_id),
                                 kind=event.kind, dwell_ms=event.dwell_ms))
            count = session.execute(insert(ReadingEvent).values(rows).on_conflict_do_nothing().returning(ReadingEvent.id)).all()
        return Envelope(data={"accepted": len(count)})

    @router.post("/docs/{doc_id}/{action_type}/state", response_model=Envelope[dict])
    def change_action(doc_id: UUID, action_type: Literal["likes", "favorites"], payload: ActionRequest, owner: User):
        key = {"user_id": owner, "action": action_type, "content_id": str(doc_id)}
        with db.session.begin() as session:
            if payload.enabled:
                if not session.scalar(readable(owner).with_only_columns(Content.id)
                                      .where(Content.id == str(doc_id)).with_for_update(read=True)):
                    raise HTTPException(404, "内容不存在或无权访问")
                changed = session.scalar(insert(ReaderAction).values(**key).on_conflict_do_nothing().returning(ReaderAction.content_id))
            else:
                changed = session.scalar(delete(ReaderAction).filter_by(**key).returning(ReaderAction.content_id))
            if changed:
                action = ("like" if action_type=="likes" else "favorite")
                session.add(ReadingEvent(user_id=owner,content_id=str(doc_id),kind=action if payload.enabled else "un"+action))
        return Envelope(data={"enabled": payload.enabled})

    @router.get("/me/reading/{kind}", response_model=Envelope[dict])
    def reading(kind: Literal["favorites", "likes", "history"], owner: User,
                page: int = Query(1, ge=1, le=10000), limit: int = Query(20, ge=1, le=50)):
        query = (readable(owner).add_columns(ContentRevision, ReaderAction.updated_at)
                 .options(summary_columns())
                 .join(ReaderAction, ReaderAction.content_id == Content.id)
                 .join(ContentRevision, (ContentRevision.content_id == Content.id)
                       & (ContentRevision.revision == Content.current_revision))
                 .where(ReaderAction.user_id == owner, ReaderAction.action == kind)
                 .order_by(ReaderAction.updated_at.desc(), Content.id.desc()))
        with db.session() as session:
            rows = session.execute(query.offset((page - 1) * limit).limit(limit + 1)).all()
            items = decorate_summaries(session, [article_summary(c, rev) for c, rev, _ in rows[:limit]], owner)
            for item, row in zip(items, rows):
                item["saved_at"] = local_time(row.updated_at)
        return Envelope(data={"items": items, "has_more": len(rows) > limit})

    @router.post("/me/favorites/import", response_model=Envelope[dict])
    def import_favorites(payload: FavoriteImport, owner: User):
        ids = list(dict.fromkeys(map(str, payload.ids)))
        with db.session.begin() as session:
            available = set(session.scalars(readable(owner).with_only_columns(Content.id)
                                            .where(Content.id.in_(ids)).order_by(Content.id)
                                            .with_for_update(read=True)))
            if available:
                stamp = datetime.now(timezone.utc)
                session.execute(insert(ReaderAction).values([
                    {"user_id": owner, "content_id": key, "action": "favorites",
                     "updated_at": stamp - timedelta(microseconds=index)}
                    for index, key in enumerate(ids) if key in available
                ]).on_conflict_do_nothing())
        return Envelope(data={"ids": sorted(available)})

    @router.post("/me/history/clear", response_model=Envelope[dict])
    def clear_history(owner: User):
        with db.session.begin() as session:
            session.execute(delete(ReaderAction).filter_by(user_id=owner, action="history"))
        return Envelope(data={"cleared": True})

    @router.post("/me/avatar", response_model=Envelope[dict])
    def save_avatar(payload: AvatarUpdate, owner: User):
        try:
            pixels = base64.b64decode(payload.pixels, validate=True)
        except (ValueError, binascii.Error) as exc:
            raise HTTPException(422, "头像编码无效") from exc
        if pixels and len(pixels) != 128 * 128 * 4:
            raise HTTPException(422, "头像尺寸无效")
        with db.session.begin() as session:
            session.execute(insert(ReaderProfile).values(user_id=owner, avatar=pixels or None)
                            .on_conflict_do_update(index_elements=["user_id"], set_={"avatar": pixels or None}))
        return Envelope(data={"updated": True})

    @router.post("/me/feedback", response_model=Envelope[dict])
    def submit_feedback(payload: TextFeedback, owner: User):
        text = payload.message.strip()
        if not text or "\x00" in text:
            raise HTTPException(422, "请输入有效反馈")
        doc_id = str(payload.doc_id) if payload.doc_id else None
        with db.session.begin() as session:
            if doc_id and not session.scalar(readable(owner).where(Content.id == doc_id)):
                raise HTTPException(404, "内容不可用")
            count = session.scalar(select(func.count()).select_from(ReaderFeedback).where(
                ReaderFeedback.user_id == owner, ReaderFeedback.created_at > now() - timedelta(minutes=10)))
            if count >= 10:
                raise HTTPException(429, "提交过于频繁，请稍后再试")
            if doc_id:
                session.add(ReadingEvent(user_id=owner, content_id=doc_id, kind="report"))
            item = ReaderFeedback(user_id=owner, content_id=doc_id, message=text)
            session.add(item)
            session.flush()
            return Envelope(data={"id": item.id})

    def shareable(session, doc_id):
        return session.execute(select(Content, ContentRevision).join(
            ContentRevision, (ContentRevision.content_id == Content.id)
            & (ContentRevision.revision == Content.current_revision)
        ).where(Content.id == doc_id, Content.source == "platform", Content.status == "published",
                Content.published_at.is_not(None), Content.is_demo.is_(False))).first()

    @router.post("/docs/{doc_id}/share", response_model=Envelope[dict])
    def create_share(doc_id: UUID, owner: User):
        with db.session() as session:
            row = shareable(session, str(doc_id))
            if not row:
                raise HTTPException(404, "仅可分享已发布的平台文章")
            expires = now() + timedelta(days=7)
            token = jwt.encode({"aud": "reader-share", "doc": str(doc_id), "rev": row[0].current_revision,
                                "exp": expires}, config.settings.auth_secret, algorithm="HS256")
            return Envelope(data={"path": "/api/v1/mobile/share/" + token, "expires_at": expires})

    @router.get("/share/{token}", response_class=HTMLResponse)
    def shared_article(token: str):
        try:
            claims = jwt.decode(token, config.settings.auth_secret, algorithms=["HS256"],
                                audience="reader-share", options={"require": ["doc", "rev", "exp"]})
        except jwt.PyJWTError as exc:
            raise HTTPException(404, "分享链接无效或已过期") from exc
        with db.session() as session:
            row = shareable(session, claims["doc"])
            if not row or row[0].current_revision != claims["rev"]:
                raise HTTPException(410, "原文已更新或下架")
            revision = row[1]
            title = escape(revision.title)
            body = escape(revision.body or revision.summary)
            return HTMLResponse(
                '<!doctype html><html lang="zh-CN"><meta charset="utf-8">'
                '<meta name="viewport" content="width=device-width,initial-scale=1">'
                f'<title>{title}</title><style>body{{max-width:680px;margin:auto;padding:24px;'
                'color:#192b42;font:16px/1.85 system-ui;overflow-wrap:anywhere}h1{font-size:23px}'
                'article{white-space:pre-wrap}small{color:#1769ab}</style>'
                f'<small>药研雷达　{local_time(row[0].published_at)}</small><h1>{title}</h1>'
                f'<article>{body}</article></html>',
                headers={"Cache-Control": "no-store", "Referrer-Policy": "no-referrer",
                         "X-Robots-Tag": "noindex, nofollow", "Content-Security-Policy":
                         "default-src 'none'; style-src 'unsafe-inline'; frame-ancestors 'none'"})

    @router.get("/me/profile", response_model=Envelope[dict])
    def profile(owner: User):
        with db.session() as session:
            row = session.get(ReaderProfile, owner)
            return Envelope(data={"nickname": row.nickname if row else "", "searches": row.searches if row else [],
                                  "affiliations": list(row.affiliations or []) if row else [],
                                  **({"avatar": base64.b64encode(row.avatar).decode()} if row and row.avatar else {})})

    @router.post("/me/profile", response_model=Envelope[dict])
    def update_profile(payload: ProfileUpdate, owner: User):
        with db.session.begin() as session:
            session.execute(insert(ReaderProfile).values(user_id=owner).on_conflict_do_nothing())
            row = session.get(ReaderProfile, owner, with_for_update=True)
            if payload.nickname is not None:
                row.nickname = payload.nickname.strip()
            if payload.clear_searches:
                row.searches = []
            elif term := (payload.search or "").strip():
                row.searches = [term, *(q for q in row.searches if q != term)][:8]
            if payload.affiliations is not None:
                row.affiliations = payload.affiliations
            return Envelope(data={"nickname": row.nickname, "searches": row.searches,
                                  "affiliations": list(row.affiliations or [])})

    @router.post("/docs/{doc_id}/feedback", response_model=Envelope[dict])
    def feedback(doc_id: UUID, payload: FeedbackRequest, owner: User):
        with db.session.begin() as session:
            contents.readable_content(session, str(doc_id), owner, include_withdrawn=True)
            from .card_feedback import queue_feedback
            previous=session.get(DocumentFeedback,(owner,str(doc_id)))
            delivery = queue_feedback(session, owner, str(doc_id), payload.mark, payload.card_id)
            if payload.mark == "wrong" and not delivery:
                raise HTTPException(422, "请选择快讯中需要核查的原卡")
            if payload.mark == "wrong" and (not previous or previous.mark != "wrong"):
                session.add(ReadingEvent(user_id=owner,content_id=str(doc_id),kind="report"))
            if payload.mark in ("useful","useless") and (not previous or previous.mark!=payload.mark):
                session.add(ReadingEvent(user_id=owner, content_id=str(doc_id), kind="positive" if payload.mark=="useful" else "negative"))
            session.execute(
                insert(DocumentFeedback)
                .values(user_id=owner, content_id=str(doc_id), mark=payload.mark)
                .on_conflict_do_update(index_elements=["user_id", "content_id"], set_={"mark": payload.mark})
            )
        return Envelope(data={"doc_id": str(doc_id), "my_mark": payload.mark})

    judgment_data = ContentRevision.document_json["judgment"]

    def judgment_query(owner):
        query = (
            select(Content.id, Content.kind, judgment_data)
            .join(ContentRevision, (ContentRevision.content_id == Content.id)
                  & (ContentRevision.revision == Content.current_revision))
            .where(
                visible(Content, owner),
                Content.status.in_(["published", "withdrawn"]),
                Content.published_at.is_not(None),
                ContentRevision.document_json.has_key("judgment"),
                func.jsonb_typeof(judgment_data) == "object",
            )
        )
        if config.settings.environment == "production":
            query = query.where(Content.is_demo.is_(False))
        return query

    @router.get("/judgments", response_model=Envelope[dict])
    def judgments(
        owner: User,
        state: str | None = None,
        topic_id: UUID | None = None,
        page: int = Query(1, ge=1, le=10000),
        page_size: int = Query(20, ge=1, le=100),
    ):
        query = judgment_query(owner)
        if state:
            query = query.where(judgment_data["state"].astext.in_(state.split(",")))
        if topic_id:
            query = query.where(Content.topic_id == str(topic_id))
        offset = (page - 1) * page_size
        with db.session() as session:
            rows = session.execute(
                query.add_columns(func.count().over().label("total"))
                .order_by(Content.published_at.desc(), Content.id.desc()).offset(offset).limit(page_size)
            ).all()
            total = rows[0].total if rows else 0
            if not rows and offset:
                # An out-of-range page has no row carrying the window count.
                total = session.scalar(query.with_only_columns(func.count()))
        return Envelope(
            total=total,
            data={
                "items": [{**item, "doc_id": doc_id} for doc_id, _, item, _ in rows],
                "next_page": page + 1 if page * page_size < total else None,
            },
            coverage_statement="仅展示已有明确依据和跟踪条件的研判；暂无记录不代表没有风险。",
        )

    @router.get("/judgments/{judgment_id}", response_model=Envelope[dict])
    def judgment(judgment_id: str, owner: User):
        with db.session() as session:
            row = session.execute(
                judgment_query(owner).where(judgment_data["judgment_id"].astext == judgment_id)
                .order_by(Content.published_at.desc(), Content.id.desc()).limit(1)
            ).first()
        if not row:
            raise HTTPException(404, "研判不存在或无权访问")
        doc_id, kind, item = row
        return Envelope(data={
            **item,
            "doc_id": doc_id,
            "related_docs": [{"doc_id": doc_id, "doc_type": "report" if kind == "topic_report" else "article"}],
        })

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

    from .faculty import faculty_router
    router.include_router(faculty_router(db, auth))
    return router
