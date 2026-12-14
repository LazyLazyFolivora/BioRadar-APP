from __future__ import annotations

from datetime import date, datetime, timedelta
from typing import Generic, Literal, TypeVar
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from .topic_schedule import TopicScheduleRequest

T = TypeVar("T")


class Envelope(BaseModel, Generic[T]):
    code: int = 0
    status: str = "normal"
    message: str = "ok"
    contract_version: str = "v1.1"
    coverage_statement: str = ""
    coverage: dict | None = None
    sources_fresh_to: dict = Field(default_factory=dict)
    guardrail_notice: str | None = None
    mock: bool = False
    total: int | None = None
    data: T


class DateRange(BaseModel):
    model_config = ConfigDict(extra="forbid")
    start: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")
    end: str = Field(pattern=r"^\d{4}-\d{2}-\d{2}$")

    @model_validator(mode="after")
    def valid_dates(self):
        if date.fromisoformat(self.start) > date.fromisoformat(self.end):
            raise ValueError("开始日期不能晚于结束日期")
        # Ensure the exclusive upper boundary can be represented.
        try:
            date.fromisoformat(self.end) + timedelta(days=1)
        except OverflowError as exc:
            raise ValueError("结束日期超出支持范围") from exc
        return self

    def window(self):
        return {"start": self.start + "T00:00:00+08:00",
                "end": (date.fromisoformat(self.end) + timedelta(days=1)).isoformat() + "T00:00:00+08:00"}


class TimeRangeRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    date_range: DateRange | None = None


class GenerateRequest(TimeRangeRequest):
    model_config = ConfigDict(extra="forbid")
    prompt: str = Field(min_length=2, max_length=4000)
    scope: dict[str, str] = Field(default_factory=dict, max_length=20)
    as_of_date: str | None = Field(default=None, pattern=r"^\d{4}-\d{2}-\d{2}$")

    @field_validator("prompt")
    @classmethod
    def nonblank_prompt(cls, value: str) -> str:
        if len(value.strip()) < 2:
            raise ValueError("研究问题不能是空白")
        return value.strip()

    @field_validator("scope")
    @classmethod
    def bounded_scope(cls, value: dict[str, str]) -> dict[str, str]:
        if any(len(key) > 64 or len(item) > 500 for key, item in value.items()):
            raise ValueError("范围参数过长")
        return value

    @field_validator("as_of_date")
    @classmethod
    def real_date(cls, value: str | None) -> str | None:
        if value is not None:
            date.fromisoformat(value)
        return value


class CreateTopicRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")
    recipe_id: UUID
    topic_name: str = Field(min_length=1, max_length=200)
    pin_to_home: bool = True


class ResearchStartRequest(GenerateRequest):
    request_id: UUID
    kind: Literal["brief", "topic_report"]
    title: str = Field(default="", max_length=200)
    additional_requirements: str = Field(default="", max_length=2000)
    lookback_days: int = Field(default=7, ge=1, le=365)
    schedule: TopicScheduleRequest | None = None
    template_id: UUID | None = None
    retry_job_id: UUID | None = None

    @model_validator(mode="after")
    def one_window(self):
        if self.retry_job_id and (self.kind != "brief" or self.schedule or self.template_id):
            raise ValueError("快讯重试会沿用原计划和主题")
        if self.as_of_date is not None:
            raise ValueError("请选择资料时间范围")
        if self.schedule and self.schedule.enabled:
            days = ((date.fromisoformat(self.date_range.end) - date.fromisoformat(self.date_range.start)).days + 1
                    if self.date_range else self.lookback_days)
            if days > 365:
                raise ValueError("自动更新的资料范围最多为 365 天")
            self.lookback_days = days
            self.schedule = self.schedule.model_copy(update={"lookback_days": days})
        return self


class BriefChannelRequest(GenerateRequest):
    title: str = Field(min_length=1, max_length=200)
    lookback_days: int = Field(default=7, ge=1, le=365)
    expected_revision: int | None = Field(default=None, ge=1)

    @field_validator("title")
    @classmethod
    def nonblank_title(cls, value):
        if not value.strip():
            raise ValueError("请填写快讯名称")
        return value.strip()

    @model_validator(mode="after")
    def rolling_window_only(self):
        if self.date_range is not None or self.as_of_date is not None:
            raise ValueError("定制快讯使用最近天数，具体日期请在单次生成时选择")
        return self


class LoginRequest(BaseModel):
    username: str = Field(max_length=128)
    password: str = Field(max_length=256)


class JobView(BaseModel):
    window: dict | None = None
    brief_request: dict | None = None
    job_id: str
    kind: str
    status: Literal["queued", "running", "succeeded", "failed"]
    attempt_count: int
    result_id: str | None
    result: dict
    error_code: str | None
    error_message: str | None
    created_at: datetime
    finished_at: datetime | None


class ReaderSource(BaseModel):
    name: str
    title: str = ""
    published_at: str | None = None
    url: str | None = None
    version_id: str | None = None


class Citation(BaseModel):
    citation_no: int
    card_id: str
    card_revision: str | None = None
    evidence_version_id: str | None = None
    source_name: str
    result_nature: str
    support_note: str
    snapshot: dict
    reader_sources: list[ReaderSource] = Field(default_factory=list)


class ArticleSummary(BaseModel):
    id: str
    kind: str
    source: str
    topic_id: str | None
    revision: int
    title: str
    summary: str
    published_at: datetime
    as_of_date: str | None
    tags: list[str]
    is_demo: bool
    recommendation_reasons: list[str] = Field(default_factory=list)


class ArticleDetail(ArticleSummary):
    body: str
    sections: list[dict]
    coverage: dict
    citations: list[Citation]


class ArticlePage(BaseModel):
    available_labels: list[str] | None = None
    items: list[ArticleSummary]
    next_cursor: str | None
    total: int | None = None
    next_page: int | None = None


class TopicView(BaseModel):
    topic_id: str
    kind: Literal["brief", "topic_report"] = "topic_report"
    lookback_days: int = 7
    origin_topic_id: str | None = None
    label: str
    title: str
    source: Literal["platform", "user"]
    prompt: str
    scope: dict[str, str]
    recipe: dict
    config_revision: int
    pin_to_home: bool
    status: str
    local_save_status: Literal["saved"]
    upstream_save_status: str
    push_enabled: bool
    execution_mode: Literal["local_agent"]
    created_at: datetime
    schedule: dict = Field(default_factory=dict)


class ReportSummary(ArticleSummary):
    report_id: str
    badges: list[str]
    biocheck_status: str
    content_available: bool


class TopicList(BaseModel):
    live_topics: list[TopicView]
    reports: list[ReportSummary]


class TopicDetail(TopicView):
    subscribed: bool = False
    latest_report: ArticleSummary | None
    reports: ArticlePage


class TopicCreated(BaseModel):
    topic: TopicView
    saved: bool
    upstream_saved: bool
    push_enabled: bool
    first_report_id: str | None = None
    effective_status_after_action: str = "专题定义已保存；请运行专题生成首篇研报，系统推送未启用。"


class Recipe(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=200)
    objective: str = Field(min_length=2, max_length=4000)
    questions: list[str] = Field(min_length=1, max_length=12)
    scope: dict[str, str] = Field(default_factory=dict)
    preferred_tools: list[str] = Field(default_factory=list, max_length=10)


class DraftSection(BaseModel):
    model_config = ConfigDict(extra="forbid")
    heading: str = Field(min_length=1, max_length=100)
    text: str = Field(min_length=1)
    nature: Literal["fact", "clue", "judgment"]
    citation_ids: list[str] = Field(min_length=1)


class Draft(BaseModel):
    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=300)
    summary: str = Field(min_length=1, max_length=1000)
    tags: list[str] = Field(default_factory=list, max_length=20)
    sections: list[DraftSection] = Field(min_length=1)
