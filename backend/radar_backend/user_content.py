"""Private originals, explicit public copies, and per-user publication policy."""
from typing import Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import and_, func, select, text
from sqlalchemy.orm import aliased

from .library import CurateRequest, LibraryService
from .publication import check_publication
from .storage import (AdminAudit, Content, ContentReuse, ContentRevision, GenerationJob,
                      PublicationRule, UserContentReview, Topic, now)


class RuleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    user_id: str = Field(min_length=1, max_length=128, pattern=r"^\S(?:.*\S)?$")
    kind: Literal["brief", "topic_report"]
    enabled: bool
    expected_revision: int = Field(ge=0)


class ReviewRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    action: Literal["approve", "reject"]
    expected_revision: int = Field(ge=1)
    expected_moderation_revision: int = Field(ge=1)
    expected_review_revision: int = Field(ge=0)
    reason: str = Field(default="", max_length=2000)
    title: str = Field(default="", max_length=200)
    prompt: str = Field(default="", max_length=4000)
    target_topic_id: UUID | None = None


class WithdrawBriefRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(ge=1)


def owned_public_brief(session, owner, identity, *, lock=False):
    """Read from either detail page, but only mutate the explicit public copy."""
    public = aliased(Content)
    query = (
        select(public)
        .join(ContentReuse, ContentReuse.content_id == public.id)
        .join(Content, Content.id == ContentReuse.source_content_id)
        .where(Content.source == "user", Content.owner_user_id == owner,
               Content.kind == "brief", public.source == "platform", public.kind == "brief")
    )
    if lock:
        query = query.where(public.id == identity).with_for_update(of=public)
    else:
        query = query.where(
            (public.id == identity) |
            ((Content.id == identity) & (Content.current_revision == ContentReuse.source_revision))
        )
    return session.scalar(query)


def withdraw_brief(db, owner, identity, expected_revision):
    from .documents import record_change

    with db.session.begin() as session:
        public = owned_public_brief(session, owner, identity, lock=True)
        if public is None:
            raise HTTPException(404, "未找到可撤回的快讯")
        if public.status == "withdrawn":
            return
        if public.status != "published" or public.moderation_revision != expected_revision:
            raise HTTPException(409, "公开状态已变化，请重新打开快讯")
        public.status = "withdrawn"
        public.moderation_revision += 1
        record_change(session, public, "withdrawal", "作者已撤回这篇快讯")
        session.add(AdminAudit(actor=owner, action="user.brief.withdraw", object_id=public.id,
                               details={"moderation_revision": public.moderation_revision}))


def policy_lock(session, owner):
    session.execute(text("SELECT pg_advisory_xact_lock(hashtextextended(:key,0))"), {"key":"publication-rule:"+owner})


def rule_view(rule):
    return {key:getattr(rule,key) for key in ("user_id","kind","enabled","enabled_since","revision","updated_by","updated_at")}


def save_rule(db, payload, actor):
    with db.session.begin() as session:
        policy_lock(session, payload.user_id)
        row = session.get(PublicationRule, (payload.user_id, payload.kind))
        if (row.revision if row else 0) != payload.expected_revision:
            raise HTTPException(409, "白名单已改变，请刷新后修改")
        previous = rule_view(row) if row else None
        if not row:
            row = PublicationRule(user_id=payload.user_id, kind=payload.kind, enabled=False, revision=0, updated_by=actor)
            session.add(row)
        if payload.enabled and not row.enabled:
            row.enabled_since = now()
        row.enabled, row.updated_by, row.updated_at = payload.enabled, actor, now()
        row.revision += 1
        session.add(AdminAudit(actor=actor, action="publication.rule", object_id=payload.user_id,
            details={"kind":payload.kind,"enabled":payload.enabled,"previous_enabled":bool(previous and previous["enabled"]),"revision":row.revision}))
        session.flush()
        return rule_view(row)


def list_rules(db, settings, q="", offset=0, limit=20):
    names = {str(v["user_id"]):k for k,v in settings.auth_users.items() if "user_id" in v}
    with db.session() as session:
        query = select(PublicationRule)
        if q:
            query = query.where(PublicationRule.user_id.icontains(q, autoescape=True))
        total = session.scalar(select(func.count()).select_from(query.subquery()))
        rows = session.scalars(query.order_by(PublicationRule.user_id,PublicationRule.kind).offset(offset).limit(limit))
        return {"items":[{**rule_view(r),"user_name":names.get(r.user_id,r.user_id)} for r in rows],"total":total}


def review_query():
    public = Content.__table__.alias("public_copy")
    state = func.coalesce(public.c.status, UserContentReview.status, "pending")
    query = (select(Content, ContentRevision, UserContentReview, ContentReuse.content_id.label("public_id"), state.label("review_status"))
        .join(ContentRevision, and_(ContentRevision.content_id==Content.id, ContentRevision.revision==Content.current_revision))
        .outerjoin(UserContentReview, and_(UserContentReview.content_id==Content.id, UserContentReview.content_revision==Content.current_revision))
        .outerjoin(ContentReuse, and_(ContentReuse.source_content_id==Content.id, ContentReuse.source_revision==Content.current_revision))
        .outerjoin(public, public.c.id==ContentReuse.content_id).where(Content.source=="user"))
    return query, state


def user_row(c, r, review, public_id, status):
    return {"id":c.id,"user_id":c.owner_user_id,"kind":c.kind,"title":r.title,"summary":r.summary,
        "source_status":c.status,"status":status,"public_id":public_id,"published_at":c.published_at,
        "revision":c.current_revision,"moderation_revision":c.moderation_revision,
        "review_revision":review.revision if review else 0,"review_reason":review.reason if review else "",
        "is_demo":c.is_demo}


def list_user_content(db, settings, *, status="all", kind="all", owner="", q="", offset=0, limit=20):
    query, state = review_query()
    if status != "all":
        query = query.where(state.in_(["pending","draft"]) if status=="pending" else state==status)
    if kind != "all": query=query.where(Content.kind==kind)
    if owner: query=query.where(Content.owner_user_id==owner)
    if q: query=query.where(ContentRevision.title.icontains(q,autoescape=True))
    names={str(v["user_id"]):k for k,v in settings.auth_users.items() if "user_id" in v}
    with db.session() as session:
        total=session.scalar(select(func.count()).select_from(query.subquery()))
        rows=session.execute(query.order_by(Content.requested_at.desc(),Content.id).offset(offset).limit(limit)).all()
        return {"items":[{**user_row(*row),"user_name":names.get(row[0].owner_user_id,row[0].owner_user_id)} for row in rows],"total":total}


def user_detail(db, identity):
    from .media import revision_media
    with db.session() as session:
        query,_=review_query()
        row=session.execute(query.where(Content.id==identity)).one_or_none()
        if not row: raise HTTPException(404,"用户内容不存在")
        return {**user_row(*row),"body":row[1].body,"media":revision_media(session, row[0])}


def publish_copy(db, session, source, payload, actor, settings):
    from .documents import notify_publication, record_change
    result=LibraryService(db).curate(source.id,payload,actor,_session=session)
    session.flush()
    public=session.get(Content,result["content_id"],with_for_update=True)
    if public.status == "published": return public
    check_publication(session,public,settings,automatic=actor=="system:allowlist")
    previous = public.status
    public.status,public.published_at="published",now()
    public.moderation_revision+=1
    if previous == "withdrawn":
        record_change(session,public,"correction","本文经管理员审核后重新发布。")
    notify_publication(session,public)
    session.add(AdminAudit(actor=actor,action="content.publish",object_id=public.id,
        details={"source_content_id":source.id,"mode":"allowlist" if actor=="system:allowlist" else "manual"}))
    return public


def review_content(db, settings, identity, payload, actor):
    from .sync import assert_current_materials
    with db.session.begin() as session:
        assert_current_materials(session,[])
        source=session.get(Content,identity,with_for_update=True)
        if not source or source.source!="user" or source.status!="published":
            raise HTTPException(409,"原稿已撤回或不可审核")
        review=session.get(UserContentReview,(identity,source.current_revision))
        if (source.current_revision!=payload.expected_revision or source.moderation_revision!=payload.expected_moderation_revision
            or (review.revision if review else 0)!=payload.expected_review_revision):
            raise HTTPException(409,"内容或审核状态已改变，请重新打开")
        reuse=session.scalar(select(ContentReuse).where(ContentReuse.source_content_id==identity,ContentReuse.source_revision==source.current_revision))
        public=session.get(Content,reuse.content_id,with_for_update=True) if reuse else None
        if public and public.status=="published":
            raise HTTPException(409,"已公开，请到公开稿中执行下架")
        if public and public.status=="withdrawn" and payload.action=="reject":
            raise HTTPException(409,"公开稿已下架，无需退回；下架记录将保留")
        if not review:
            review=UserContentReview(content_id=identity,content_revision=source.current_revision,actor=actor,revision=0)
            session.add(review)
        if payload.action=="approve":
            if not payload.title.strip() or len(payload.prompt.strip())<2:
                raise HTTPException(422,"请填写面向读者的公共主题名称和研究范围")
            public=publish_copy(db,session,source,CurateRequest(title=payload.title,prompt=payload.prompt,
                expected_revision=payload.expected_revision,expected_moderation_revision=payload.expected_moderation_revision,
                target_topic_id=payload.target_topic_id),actor,settings)
            review.status="approved"
        else:
            if not payload.reason.strip(): raise HTTPException(422,"请填写退回原因")
            review.status="rejected"
            if reuse:
                public.status="rejected";public.moderation_revision+=1
        review.reason,review.actor,review.updated_at=payload.reason,actor,now()
        review.revision+=1
        session.add(AdminAudit(actor=actor,action="user_content."+payload.action,object_id=identity,
            details={"reason":payload.reason,"revision":source.current_revision,"review_revision":review.revision}))
        return {"status":review.status,"public_id":public.id if public else None}


def on_user_generated(db, session, job, source, settings):
    """Called inside job completion. Existing/queued-before-opt-in work never auto-publishes."""
    policy_lock(session,source.owner_user_id)
    rule=session.get(PublicationRule,(source.owner_user_id,source.kind))
    review=UserContentReview(content_id=source.id,content_revision=1,status="pending",actor="system",reason="")
    session.add(review);session.flush()
    if not rule or not rule.enabled or not rule.enabled_since or job.created_at < rule.enabled_since:
        return
    revision=session.get(ContentRevision,(source.id,1))
    try:
        with session.begin_nested():
            target = None
            if source.topic_id:
                original, public = aliased(Content), aliased(Content)
                target = session.scalar(select(Topic).join(public, public.topic_id==Topic.id)
                    .join(ContentReuse, ContentReuse.content_id==public.id)
                    .join(original, original.id==ContentReuse.source_content_id)
                    .where(original.topic_id==source.topic_id, original.owner_user_id==source.owner_user_id,
                           public.source=="platform", public.kind==source.kind)
                    .order_by(ContentReuse.created_at.desc()).limit(1))
                if target and target.status!="active":
                    raise HTTPException(409,"之前收录的公共主题已停止推荐，请人工选择主题")
            publish_copy(db,session,source,CurateRequest(title=revision.title[:200],
                prompt="持续关注“"+revision.title[:200]+"”相关进展。",expected_revision=1,expected_moderation_revision=1,
                target_topic_id=target.id if target else None),
                "system:allowlist",settings)
    except HTTPException as exc:
        # A failed public gate leaves the original readable and a reviewable pending item.
        review.reason="自动发布未通过，需人工处理："+str(exc.detail)
        session.add(AdminAudit(actor="system:allowlist",action="publication.held",object_id=source.id,details={"reason":review.reason}))
    else:
        review.status,review.actor="approved","system:allowlist"
