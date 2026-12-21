"""Editable recommendations, stored independently of the generation settings."""
from typing import Annotated, Literal
from uuid import UUID

from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, StringConstraints, model_validator
from sqlalchemy import func, select
from sqlalchemy.dialects.postgresql import insert

from .navigation import JUDGMENT_BANNER, OFFICIAL_TOPICS, TOPIC_ALIASES
from .storage import AdminAudit, AdminConfiguration, Content, Topic, now

# AdminConfiguration 1 is reserved for runtime_config.ConfigDocument.
FEATURED_ID = 2
Tag = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=32)]


class Entry(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    source: Literal["upstream", "local"]
    topic_id: str = Field(pattern=r"^[a-zA-Z0-9_][a-zA-Z0-9_.:-]{0,127}$")
    label: str = Field(min_length=1, max_length=80)
    description: str = Field(default="", max_length=200)
    labels: list[Tag] = Field(default_factory=list, max_length=12)
    cover: int = Field(default=0, ge=0, le=4)
    enabled: bool = True
    pinned: bool = False

    @model_validator(mode="after")
    def normalize(self):
        if self.source == "local":
            self.topic_id = str(UUID(self.topic_id))
        else:
            try:
                UUID(self.topic_id)
            except ValueError:
                pass
            else:
                raise ValueError("本地 UUID 请使用平台专题来源")
            if self.topic_id in {"all", "news_home"}:
                raise ValueError("不能将全站入口作为专题")
            self.topic_id = TOPIC_ALIASES.get(self.topic_id, self.topic_id)
        self.labels = list(dict.fromkeys(self.labels))
        return self


class Featured(BaseModel):
    model_config = ConfigDict(extra="forbid")
    revision: int = Field(ge=0)
    automatic: bool = True
    items: list[Entry] = Field(max_length=40)

    @model_validator(mode="after")
    def unique(self):
        if len({item.topic_id for item in self.items}) != len(self.items):
            raise ValueError("同一专题只能添加一次")
        return self

    def local_ids(self):
        return [item.topic_id for item in self.items if item.source == "local"]


def defaults():
    return Featured(revision=0, items=[
        Entry(source="upstream", topic_id=item["topic_id"], label=item["label"],
              description=item["description"], labels=item.get("labels", []), cover=i)
        for i, item in enumerate([JUDGMENT_BANNER, *OFFICIAL_TOPICS])
    ])


def seed(session):
    session.execute(insert(AdminConfiguration).values(
        id=FEATURED_ID, revision=0, data=defaults().model_dump(exclude={"revision"})
    ).on_conflict_do_nothing(index_elements=["id"]))


def read(session):
    row = session.get(AdminConfiguration, FEATURED_ID)
    return Featured(revision=row.revision, **row.data) if row else defaults()


def public_topics():
    return select(Topic.id, Topic.title).where(
        Topic.source == "platform", Topic.status == "active", Topic.kind == "topic_report"
    )


def publish(db, payload, actor):
    with db.session.begin() as session:
        seed(session)
        row = session.get(AdminConfiguration, FEATURED_ID, with_for_update=True)
        if row.revision != payload.revision:
            raise HTTPException(409, "其他管理员已更新精选，请刷新后再编辑")
        ids = [item.topic_id for item in payload.items if item.source == "local" and item.enabled]
        if ids and set(ids) != set(session.scalars(public_topics().where(Topic.id.in_(ids)))):
            raise HTTPException(422, "只能选择启用中的平台专题")
        row.revision += 1
        row.data = payload.model_dump(exclude={"revision"})
        row.updated_at = now()
        session.add(AdminAudit(actor=actor, action="featured.publish", object_id="official_topics",
                               details={"revision": row.revision, "count": len(payload.items)}))
        return {"revision": row.revision}


def navigation(db, *, production=True):
    from .services import readable_platform_content, upstream_membership

    with db.session() as session:
        config = read(session)
        entries = [entry for entry in config.items if entry.enabled]
        readable = readable_platform_content(production)
        checks = []
        for entry in entries:
            if entry.source == "local":
                match = (Content.topic_id == entry.topic_id) & (Content.kind == "topic_report") & (
                    Content.topic_id.in_(public_topics().with_only_columns(Topic.id)))
            else:
                match = upstream_membership(entry.topic_id)
            checks.append(readable.where(match).exists())
        # One bounded query for all configured entries, including the banner.
        flags = session.execute(select(*checks)).one() if checks else ()
        active = {entry.topic_id for entry, found in zip(entries, flags) if found}
    rows = []
    for entry in sorted(config.items, key=lambda item: not item.pinned):
        if entry.topic_id not in active:
            continue
        item = entry.model_dump(exclude={"enabled", "pinned"})
        if entry.topic_id == JUDGMENT_BANNER["topic_id"]:
            item["card_type"] = JUDGMENT_BANNER["card_type"]
        rows.append(item)
    # Legacy clients prepend this separate field before the ordered list.
    banner = rows.pop(0) if rows and rows[0].get("card_type") == "judgment_card" else None
    return config, {"official_topics": rows, "judgment_banner": banner, "personal_topics_label": "我的定制专题"}


def resolve(db, topic_id) -> tuple[Entry | None, str | None]:
    """Return the displayed entry and the upstream ID, including legacy aliases."""
    if not topic_id:
        return None, None
    alias = TOPIC_ALIASES.get(topic_id)
    name = alias or str(topic_id)
    with db.session() as session:
        entry = next((entry for entry in read(session).items
                      if entry.enabled and entry.topic_id == name), None)
        if entry and entry.source == "local" and not session.scalar(public_topics().where(Topic.id == name)):
            entry = None
        return entry, entry.topic_id if entry and entry.source == "upstream" else alias


def inspect(db, production):
    from .services import upstream_membership
    from .storage import ContentRevision

    with db.session() as session:
        config = read(session)
        choices = [{"topic_id": key, "label": title} for key, title in session.execute(
            public_topics().order_by(Topic.title, Topic.id))]
        stats = {}
        if config.items:
            fields = []
            for entry in config.items:
                match = (Content.topic_id == entry.topic_id if entry.source == "local"
                         else upstream_membership(entry.topic_id))
                fields.extend([func.count().filter(match), func.max(Content.published_at).filter(match)])
            query = select(*fields).select_from(Content).join(ContentRevision, (
                (Content.id == ContentRevision.content_id) &
                (Content.current_revision == ContentRevision.revision)
            )).where(Content.source == "platform", Content.status == "published", Content.published_at <= now())
            if production:
                query = query.where(Content.is_demo.is_(False))
            row = session.execute(query).one()
            stats = {item.topic_id: {"count": row[i*2], "latest": row[i*2+1]}
                     for i, item in enumerate(config.items)}
        return {**config.model_dump(), "choices": choices, "stats": stats}
