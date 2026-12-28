from __future__ import annotations

from datetime import datetime, timezone
from uuid import uuid4

from sqlalchemy import (
    BigInteger,
    LargeBinary,
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
    Uuid,
    create_engine,
    false,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, sessionmaker


def now() -> datetime:
    return datetime.now(timezone.utc)


def new_id() -> str:
    return str(uuid4())


class Base(DeclarativeBase):
    pass


class LocalDeviceSession(Base):
    __tablename__ = "local_device_sessions"
    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(String(128), index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    refresh_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class CampusDeviceSession(Base):
    __tablename__ = "campus_device_sessions"
    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(String(80))
    name: Mapped[str] = mapped_column(String(80))
    department: Mapped[str] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    access_id: Mapped[str] = mapped_column(String(64))
    refresh_hash: Mapped[str] = mapped_column(String(64), unique=True)
    refresh_until: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class Topic(Base):
    __tablename__ = "topics"
    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_id)
    source: Mapped[str] = mapped_column(String(16))
    owner_user_id: Mapped[str | None] = mapped_column(String(128), index=True)
    preset_key: Mapped[str | None] = mapped_column(String(80), unique=True)
    compile_job_id: Mapped[str | None] = mapped_column(Uuid(as_uuid=False), unique=True)
    title: Mapped[str] = mapped_column(String(200))
    kind: Mapped[str] = mapped_column(String(24), default="topic_report", server_default="topic_report")
    lookback_days: Mapped[int] = mapped_column(Integer, default=7, server_default="7")
    origin_topic_id: Mapped[str | None] = mapped_column(ForeignKey("topics.id"), index=True)
    prompt: Mapped[str] = mapped_column(Text)
    scope_json: Mapped[dict] = mapped_column(JSONB, default=dict)
    recipe_json: Mapped[dict] = mapped_column(JSONB, default=dict)
    config_revision: Mapped[int] = mapped_column(Integer, default=1)
    upstream_recipe_id: Mapped[str | None] = mapped_column(Text)
    upstream_save_status: Mapped[str] = mapped_column(String(32), default="not_requested")
    schedule_config: Mapped[dict] = mapped_column(JSONB, default=dict)
    status: Mapped[str] = mapped_column(String(16), default="active")
    pin_to_home: Mapped[bool] = mapped_column(default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (
        CheckConstraint("kind IN ('brief', 'topic_report')", name="topic_kind"),
        CheckConstraint("lookback_days BETWEEN 1 AND 365", name="topic_lookback"),
        UniqueConstraint("owner_user_id", "origin_topic_id", name="uq_topic_adoption"),
        Index("ix_topics_directory", "kind", "source", "status", "created_at"),
        CheckConstraint(
            "(source = 'platform' AND owner_user_id IS NULL) OR "
            "(source = 'user' AND owner_user_id IS NOT NULL)",
            name="topic_owner",
        ),
    )


class Content(Base):
    __tablename__ = "contents"
    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_id)
    kind: Mapped[str] = mapped_column(String(24))
    source: Mapped[str] = mapped_column(String(16))
    owner_user_id: Mapped[str | None] = mapped_column(String(128), index=True)
    topic_id: Mapped[str | None] = mapped_column(ForeignKey("topics.id"), index=True)
    current_revision: Mapped[int] = mapped_column(Integer, default=1)
    status: Mapped[str] = mapped_column(String(16), default="published")
    # Used for semantic ordering; completion time must not move older runs ahead of newer runs.
    requested_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    published_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    moderation_revision: Mapped[int] = mapped_column(Integer, default=1, server_default="1")
    input_scope: Mapped[dict] = mapped_column(JSONB, default=dict)
    dedupe_key: Mapped[str] = mapped_column(String(64))
    is_demo: Mapped[bool] = mapped_column(default=False)
    __table_args__ = (
        CheckConstraint(
            "(source = 'platform' AND owner_user_id IS NULL) OR "
            "(source = 'user' AND owner_user_id IS NOT NULL)",
            name="content_owner",
        ),
        CheckConstraint("kind IN ('brief', 'topic_report')", name="content_kind"),
        CheckConstraint("kind != 'topic_report' OR topic_id IS NOT NULL", name="report_topic"),
        Index("ix_contents_feed", "source", "status", "published_at", "id"),
    )


class EditorialCover(Base):
    """Keep image bytes out of feed queries, article JSON and evidence snapshots."""
    __tablename__ = "editorial_covers"
    sha256: Mapped[str] = mapped_column(String(64), primary_key=True)
    jpeg: Mapped[bytes] = mapped_column(LargeBinary)


class ContentReuse(Base):
    """Editorially approved public snapshot; never changes ownership of the source."""
    __tablename__ = "content_reuses"
    content_id: Mapped[str] = mapped_column(ForeignKey("contents.id"), primary_key=True)
    source_content_id: Mapped[str] = mapped_column(ForeignKey("contents.id"), nullable=False)
    source_revision: Mapped[int] = mapped_column(Integer, nullable=False)
    approved_by: Mapped[str] = mapped_column(String(128))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (
        ForeignKeyConstraint(["source_content_id", "source_revision"],
                             ["content_revisions.content_id", "content_revisions.revision"]),
        UniqueConstraint("source_content_id", "source_revision", name="uq_content_reuse_source"),
        CheckConstraint("content_id <> source_content_id", name="content_reuse_distinct"),
    )


class PublicationRule(Base):
    __tablename__ = "publication_rules"
    user_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    kind: Mapped[str] = mapped_column(String(24), primary_key=True)
    enabled: Mapped[bool] = mapped_column(default=False)
    enabled_since: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    revision: Mapped[int] = mapped_column(Integer, default=1)
    updated_by: Mapped[str] = mapped_column(String(128))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (CheckConstraint("kind IN ('brief','topic_report')", name="publication_rule_kind"),)


class UserContentReview(Base):
    __tablename__ = "user_content_reviews"
    content_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)
    content_revision: Mapped[int] = mapped_column(Integer, primary_key=True)
    status: Mapped[str] = mapped_column(String(24), default="pending")
    revision: Mapped[int] = mapped_column(Integer, default=1)
    reason: Mapped[str] = mapped_column(Text, default="")
    actor: Mapped[str] = mapped_column(String(128))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (
        ForeignKeyConstraint(["content_id", "content_revision"], ["content_revisions.content_id", "content_revisions.revision"]),
        CheckConstraint("status IN ('pending','rejected','approved')", name="user_review_status"),
    )


class ContentRevision(Base):
    __tablename__ = "content_revisions"
    content_id: Mapped[str] = mapped_column(ForeignKey("contents.id"), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, primary_key=True)
    title: Mapped[str] = mapped_column(String(300))
    summary: Mapped[str] = mapped_column(Text)
    body: Mapped[str] = mapped_column(Text)
    sections_json: Mapped[list] = mapped_column(JSONB)
    subject_tags: Mapped[list] = mapped_column(JSONB, default=list)
    as_of_date: Mapped[str | None] = mapped_column(String(32))
    coverage_json: Mapped[dict] = mapped_column(JSONB, default=dict)
    document_json: Mapped[dict] = mapped_column(JSONB, default=dict, server_default="{}")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (Index("ix_content_revision_document", "document_json", postgresql_using="gin"),)


class ContentCitation(Base):
    __tablename__ = "content_citations"
    content_id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, primary_key=True)
    citation_no: Mapped[int] = mapped_column(Integer, primary_key=True)
    upstream_card_id: Mapped[str] = mapped_column(Text, index=True)
    upstream_card_revision: Mapped[str | None] = mapped_column(Text)
    evidence_version_id: Mapped[str | None] = mapped_column(Text)
    result_nature: Mapped[str] = mapped_column(String(24))
    snapshot_json: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (
        ForeignKeyConstraint(
            ["content_id", "revision"], ["content_revisions.content_id", "content_revisions.revision"]
        ),
    )


class SchedulerUser(Base):
    __tablename__ = "scheduler_users"
    principal: Mapped[str] = mapped_column(String(180), primary_key=True)
    last_served: Mapped[datetime] = mapped_column(DateTime(timezone=True))


class CacheEpoch(Base):
    __tablename__ = "cache_epoch"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    version: Mapped[int] = mapped_column(BigInteger)


class GenerationJob(Base):
    __tablename__ = "generation_jobs"
    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_id)
    kind: Mapped[str] = mapped_column(String(24))
    owner_user_id: Mapped[str | None] = mapped_column(String(128), index=True)
    topic_id: Mapped[str | None] = mapped_column(ForeignKey("topics.id"))
    idempotency_scope: Mapped[str] = mapped_column(String(180))
    idempotency_key: Mapped[str] = mapped_column(String(128))
    request_hash: Mapped[str] = mapped_column(String(64))
    input_json: Mapped[dict] = mapped_column(JSONB)
    status: Mapped[str] = mapped_column(String(16), default="queued")
    attempt_count: Mapped[int] = mapped_column(Integer, default=0)
    lease_token: Mapped[str | None] = mapped_column(Uuid(as_uuid=False))
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    result_content_id: Mapped[str | None] = mapped_column(ForeignKey("contents.id"))
    result_json: Mapped[dict] = mapped_column(JSONB, default=dict)
    error_code: Mapped[str | None] = mapped_column(String(64))
    error_message: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    __table_args__ = (
        UniqueConstraint("idempotency_scope", "idempotency_key", name="uq_job_idempotency"),
        CheckConstraint("status IN ('queued','running','succeeded','failed')", name="job_status"),
        Index("ix_jobs_claim", "status", "available_at", "lease_until"),
    )


class MCPCache(Base):
    __tablename__ = "mcp_cache"
    cache_key: Mapped[str] = mapped_column(String(64), primary_key=True)
    tool_name: Mapped[str] = mapped_column(String(100))
    input_hash: Mapped[str] = mapped_column(String(64))
    response_json: Mapped[dict] = mapped_column(JSONB)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class CalendarFollow(Base):
    __tablename__ = "calendar_follows"
    __table_args__ = (Index("ix_calendar_due", "month", "milestone_id"),)
    user_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    month: Mapped[str] = mapped_column(String(7), primary_key=True)
    milestone_id: Mapped[str] = mapped_column(String(73), primary_key=True)


class CalendarMonthSnapshot(Base):
    __tablename__ = "calendar_month_snapshots"
    month: Mapped[str] = mapped_column(String(7), primary_key=True)
    attempted_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    sources: Mapped[dict] = mapped_column(JSONB)
    historical_complete: Mapped[bool] = mapped_column(Boolean, server_default=false())


class Administrator(Base):
    __tablename__ = "administrators"
    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_id)
    username: Mapped[str] = mapped_column(String(80), unique=True)
    password_hash: Mapped[str] = mapped_column(Text)
    active: Mapped[bool] = mapped_column(default=True)
    token_version: Mapped[int] = mapped_column(Integer, default=1)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class AdminConfiguration(Base):
    __tablename__ = "admin_configuration"
    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    revision: Mapped[int] = mapped_column(Integer, default=1)
    data: Mapped[dict] = mapped_column(JSONB)
    encrypted_secrets: Mapped[str | None] = mapped_column(Text)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class AdminAudit(Base):
    __tablename__ = "admin_audit"
    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_id)
    actor: Mapped[str] = mapped_column(String(128))
    action: Mapped[str] = mapped_column(String(60))
    object_id: Mapped[str] = mapped_column(String(128))
    details: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)


class WorkerHeartbeat(Base):
    __tablename__ = "worker_heartbeats"
    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)
    last_seen: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)


class UpstreamCursor(Base):
    __tablename__ = "upstream_cursors"
    namespace: Mapped[str] = mapped_column(String(64), primary_key=True)
    consumer_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    committed_seq: Mapped[int] = mapped_column(default=0)
    acked_seq: Mapped[int] = mapped_column(default=0)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class UpstreamEvent(Base):
    __tablename__ = "upstream_events"
    namespace: Mapped[str] = mapped_column(String(64), primary_key=True)
    consumer_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    is_preview: Mapped[bool] = mapped_column(primary_key=True)
    seq: Mapped[int] = mapped_column(primary_key=True)
    card_id: Mapped[str] = mapped_column(Text, index=True)
    payload: Mapped[dict] = mapped_column(JSONB)
    received_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class UpstreamCardState(Base):
    __tablename__ = "upstream_card_states"
    namespace: Mapped[str] = mapped_column(String(64), primary_key=True)
    card_id: Mapped[str] = mapped_column(Text, primary_key=True)
    last_seq: Mapped[int] = mapped_column()
    revision: Mapped[str | None] = mapped_column(Text)
    blocked: Mapped[bool] = mapped_column(default=False)
    payload: Mapped[dict] = mapped_column(JSONB)
    event_time: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    column_code: Mapped[str | None] = mapped_column(String(32))
    __table_args__ = (Index("ix_upstream_cards_by_event", "namespace", "column_code", "event_time"),)


class DocumentReceipt(Base):
    __tablename__ = "document_receipts"
    user_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    content_id: Mapped[str] = mapped_column(ForeignKey("contents.id"), primary_key=True)
    delivered_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    read_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DocumentChange(Base):
    __tablename__ = "document_changes"
    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_id)
    content_id: Mapped[str] = mapped_column(ForeignKey("contents.id"), index=True)
    revision: Mapped[int] = mapped_column(Integer)
    kind: Mapped[str] = mapped_column(String(32))
    summary: Mapped[str] = mapped_column(Text)
    reason: Mapped[str] = mapped_column(Text)
    details: Mapped[dict] = mapped_column(JSONB, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class FacultySummary(Base):
    __tablename__ = "faculty_summaries"
    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_id)
    name: Mapped[str] = mapped_column(Text)
    department: Mapped[str] = mapped_column(Text)
    majors: Mapped[list] = mapped_column(JSONB)
    periods: Mapped[dict] = mapped_column(JSONB)
    portrait: Mapped[str | None] = mapped_column(Text)


class Notification(Base):
    __tablename__ = "notifications"
    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(String(128), index=True)
    content_id: Mapped[str | None] = mapped_column(ForeignKey("contents.id"), index=True)
    event_key: Mapped[str] = mapped_column(String(160))
    kind: Mapped[str] = mapped_column(String(32))
    title: Mapped[str] = mapped_column(Text)
    summary: Mapped[str] = mapped_column(Text)
    details: Mapped[dict] = mapped_column(JSONB, default=dict)
    read: Mapped[bool] = mapped_column(default=False)
    dismissed: Mapped[bool] = mapped_column(default=False, server_default=false())
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (UniqueConstraint("user_id", "event_key", name="uq_notice_event_user"),)


class NotificationOutbox(Base):
    __tablename__ = "notification_outbox"
    event_key: Mapped[str] = mapped_column(String(160), primary_key=True)
    content_id: Mapped[str] = mapped_column(ForeignKey("contents.id"))
    after_user: Mapped[str] = mapped_column(String(128), default="")
    done: Mapped[bool] = mapped_column(default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)


class TopicSubscription(Base):
    __tablename__ = "topic_subscriptions"
    user_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    topic_id: Mapped[str] = mapped_column(ForeignKey("topics.id"), primary_key=True)
    push: Mapped[bool] = mapped_column(default=True)



class ReaderAction(Base):
    __tablename__ = "reader_actions"
    user_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    action: Mapped[str] = mapped_column(String(16), primary_key=True)
    content_id: Mapped[str] = mapped_column(ForeignKey("contents.id", ondelete="CASCADE"), primary_key=True)
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (
        Index("ix_reader_recent", "user_id", "action", "updated_at", "content_id"),
        Index("ix_reader_counts", "content_id", "action"),
    )


class ReaderProfile(Base):
    __tablename__ = "reader_profiles"
    user_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    nickname: Mapped[str] = mapped_column(String(30), default="")
    searches: Mapped[list] = mapped_column(JSONB, default=list)
    affiliations: Mapped[list] = mapped_column(JSONB, default=list)
    avatar: Mapped[bytes | None] = mapped_column(LargeBinary)


class ReaderFeedback(Base):
    __tablename__ = "reader_feedback"
    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(String(128), index=True)
    content_id: Mapped[str | None] = mapped_column(ForeignKey("contents.id", ondelete="SET NULL"))
    message: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now, index=True)
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


class DocumentFeedback(Base):
    __tablename__ = "document_feedback"
    user_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    content_id: Mapped[str] = mapped_column(ForeignKey("contents.id"), primary_key=True)
    mark: Mapped[str | None] = mapped_column(String(16))


class AskThread(Base):
    __tablename__ = "ask_threads"
    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(String(128))
    updated_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    follow_secret: Mapped[bytes | None] = mapped_column(LargeBinary)
    busy_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    version: Mapped[int] = mapped_column(Integer, default=0)
    __table_args__ = (Index("ix_ask_owner_recent", "user_id", "updated_at", "id"),)


class AskTurn(Base):
    __tablename__ = "ask_turns"
    thread_id: Mapped[str] = mapped_column(ForeignKey("ask_threads.id", ondelete="CASCADE"), primary_key=True)
    number: Mapped[int] = mapped_column(Integer, primary_key=True)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    payload: Mapped[bytes] = mapped_column(LargeBinary)


class AskRun(Base):
    __tablename__ = "ask_runs"
    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True)
    user_id: Mapped[str] = mapped_column(String(128))
    thread_id: Mapped[str | None] = mapped_column(ForeignKey("ask_threads.id", ondelete="CASCADE"))
    turn_number: Mapped[int | None] = mapped_column(Integer)
    question: Mapped[bytes] = mapped_column(LargeBinary)
    preview: Mapped[bytes | None] = mapped_column(LargeBinary)
    status: Mapped[str] = mapped_column(String(12), default="queued")
    error: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (
        Index("ix_ask_runs_queue", "status", "created_at"),
        Index("ix_ask_runs_owner", "user_id", "created_at"),
    )


class HostedResearch(Base):
    __tablename__ = "hosted_research"
    user_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    job_id: Mapped[str] = mapped_column(String(200), primary_key=True)
    title: Mapped[str | None] = mapped_column(String(36))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (Index("ix_hosted_research_owner", "user_id", "created_at"),)


class ReadingEvent(Base):
    __tablename__ = "reading_events"
    user_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_id)
    content_id: Mapped[str] = mapped_column(ForeignKey("contents.id", ondelete="CASCADE"))
    kind: Mapped[str] = mapped_column(String(20))
    dwell_ms: Mapped[int | None] = mapped_column(Integer)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=now)
    __table_args__ = (Index("ix_reading_recent", "user_id", "created_at"),)


class ReaderSegment(Base):
    __tablename__ = "reader_segments"
    user_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    segment: Mapped[str] = mapped_column(String(20))


class FeedSnapshot(Base):
    __tablename__ = "feed_snapshots"
    id: Mapped[str] = mapped_column(Uuid(as_uuid=False), primary_key=True, default=new_id)
    user_id: Mapped[str] = mapped_column(String(128))
    expires_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), index=True)
    content_ids: Mapped[list] = mapped_column(JSONB)


class Database:
    def __init__(self, url: str, *, pool_size=5, max_overflow=5, pool_timeout=30):
        self.engine = create_engine(
            url, pool_pre_ping=True, pool_size=pool_size, max_overflow=max_overflow, pool_timeout=pool_timeout
        )
        self.session = sessionmaker(self.engine, expire_on_commit=False)

    @classmethod
    def from_settings(cls, settings, *, role=None):
        def pool_value(key):
            override = getattr(settings, f"{role}_{key}") if role else None
            return override if override is not None else getattr(settings, key)

        return cls(
            settings.database_url,
            pool_size=pool_value("db_pool_size"),
            max_overflow=pool_value("db_max_overflow"),
            pool_timeout=pool_value("db_pool_timeout_seconds"),
        )

    def close(self):
        self.engine.dispose()


class CardFeedbackDelivery(Base):
    __tablename__ = "card_feedback_deliveries"
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    card_id: Mapped[str] = mapped_column(String(160))
    verdict: Mapped[str] = mapped_column(String(10))
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    due: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), default=now, index=True)
    delivered: Mapped[bool] = mapped_column(default=False)
