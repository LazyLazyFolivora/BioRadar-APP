from __future__ import annotations

import json
import tomllib
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator, model_validator
from pydantic_settings import BaseSettings, SettingsConfigDict

ROOT = Path(__file__).resolve().parents[1]

DEEPSEEK_BASE = "https://api.deepseek.com"
DEEPSEEK_MODELS = ("deepseek-flash", "deepseek-v4-pro")
DEEPSEEK_CONTEXT = 1_000_000
DEEPSEEK_OUTPUT = 384_000


def normalize_mcp_token(value: str) -> str:
    """Accept a token or a pasted assignment/header, without retaining its wrappers."""
    if "\n" in value or "\r" in value:
        raise ValueError("MCP token must not contain line breaks")
    # Unescape before parsing: Markdown can escape the assignment's variable name too.
    value = value.replace("\\_", "_").strip()
    while value:
        if value.startswith("BIORADAR_MCP_STUDENT_TOKEN="):
            value = value.split("=", 1)[1].strip()
        elif value.lower().startswith("bearer "):
            value = value[7:].strip()
        elif len(value) >= 2 and value[0] == value[-1] and value[0] in {"'", '"'}:
            value = value[1:-1].strip()
        else:
            break
    return value


class Settings(BaseSettings):
    model_config = SettingsConfigDict(
        env_prefix="RADAR_", env_file=ROOT / ".env", extra="ignore", populate_by_name=True
    )
    environment: Literal["development", "test", "production"] = "development"
    redis_cache_url: str = Field(default="", repr=False)
    redis_coordination_url: str = Field(default="", repr=False)
    redis_namespace: str = Field(default="bioradar", pattern=r"^[a-zA-Z0-9_-]{1,60}$")
    research_store_dir: Path = ROOT / "var/research"
    cache_ttl_seconds: int = Field(default=60, ge=1)
    cache_max_bytes: int = Field(default=1048576, ge=1024)
    cache_origin_concurrency: int = Field(default=8, ge=1)
    calendar_earliest_month: str = Field(default="2026-01", pattern=r"^[0-9]{4}-(0[1-9]|1[0-2])$")
    worker_concurrency: int = Field(default=40, ge=1, le=256)
    running_jobs_limit: int = Field(default=64, ge=1)
    running_jobs_per_user: int = Field(default=32, ge=1)
    model_concurrency_initial: int = Field(default=20, ge=1, le=32)
    model_concurrency_max: int = Field(default=32, ge=1, le=32)
    model_brief_share: float = Field(default=0.3, gt=0, lt=1)
    model_adjust_seconds: int = Field(default=30, ge=5)
    model_lease_seconds: int = Field(default=120, ge=30)
    database_url: str = "postgresql+psycopg://radar_app:radar_local_only@127.0.0.1:55438/radar_app"
    db_pool_size: int = Field(default=5, ge=1, le=50)
    db_max_overflow: int = Field(default=5, ge=0, le=50)
    db_pool_timeout_seconds: int = Field(default=30, ge=1, le=120)
    api_db_pool_size: int | None = Field(default=None, ge=1, le=50)
    api_db_max_overflow: int | None = Field(default=None, ge=0, le=50)
    api_db_pool_timeout_seconds: int | None = Field(default=None, ge=1, le=120)
    worker_db_pool_size: int | None = Field(default=None, ge=1, le=50)
    worker_db_max_overflow: int | None = Field(default=None, ge=0, le=50)
    worker_db_pool_timeout_seconds: int | None = Field(default=None, ge=1, le=120)
    api_host: str = "127.0.0.1"
    api_port: int = Field(default=18765, ge=1, le=65535)
    api_limit_concurrency: int | None = Field(default=None, ge=8, le=10000)
    api_timeout_keep_alive_seconds: int = Field(default=5, ge=1, le=120)
    auth_secret: str = Field(min_length=32)
    auth_users: dict[str, dict[str, str]] = Field(default_factory=dict)
    token_expire_seconds: int = Field(default=86400, ge=60, le=604800)
    campus_login_enabled: bool = False
    faculty_viewers: list[str] = Field(default_factory=list, repr=False)
    cors_origins: list[str] = Field(default_factory=list)
    insight_reports_dir: Path | None = None
    fabric_ledger_path: Path | None = None
    dashboard_data_file: Path = ROOT / "config/dashboard.json"
    dashboard_store_dir: Path = ROOT / "var/dashboard"
    app_updates_dir: Path = ROOT / "var/app-updates"
    app_update_max_apk_mb: int = Field(default=256, ge=1, le=256)
    public_url: str = Field(default="https://radar.jsbpia-ss.com", max_length=300)
    mcp_mode: Literal["fixture", "http"] = "fixture"
    mcp_url: str = ""
    upstream_consumer_id: str = Field(default="", max_length=128)
    upstream_updates_http: bool = False
    upstream_sync_interval_seconds: int = Field(default=60, ge=5, le=3600)
    editorial_consumer: str = Field(default="", max_length=128)
    editorial_ack: bool = False
    editorial_daily_briefs: int | None = Field(default=None, ge=0)  # Unset means no daily cap.
    editorial_daily_reports: int = Field(default=15, ge=0, le=15)
    editorial_publication: Literal["manual", "auto"] = "manual"
    mcp_headers: dict[str, str] = Field(default_factory=dict)
    mcp_student_token: SecretStr = Field(
        default=SecretStr(""), validation_alias="BIORADAR_MCP_STUDENT_TOKEN", exclude=True, repr=False
    )
    hosted_upstream_url: str = ""
    app_service_token: SecretStr = Field(
        default=SecretStr(""), validation_alias="BIORADAR_APP_SERVICE_TOKEN", exclude=True, repr=False
    )
    llm_mode: Literal["fixture", "openai", "deepseek"] = "openai"
    llm_base_url: str = ""
    llm_model: str = ""
    llm_tokenize_url: str = ""
    llm_api_key: str = ""
    deepseek_api_key: SecretStr = SecretStr("")
    llm_context_window: int = Field(default=131072, ge=2048)
    llm_work_tokens: int = Field(default=0, ge=0)  # 0 uses the model's full context window.
    llm_output_tokens: int = Field(default=16384, ge=256)
    llm_timeout_seconds: int = Field(default=900, ge=0)  # 0 disables the request read deadline.
    llm_json_mode: Literal["json_schema", "json_object"] = "json_schema"
    policy_file: Path = ROOT / "config/policy.toml"
    skills_file: Path = ROOT / "config/skills.json"
    presets_file: Path = ROOT / "config/presets.json"

    @field_validator("public_url")
    @classmethod
    def public_url_origin(cls, value: str) -> str:
        value = value.strip().rstrip("/")
        parsed = urlsplit(value)
        if (
            parsed.scheme not in {"http", "https"}
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.path not in {"", "/"}
            or parsed.query
            or parsed.fragment
        ):
            raise ValueError("公开站点地址必须是不含路径和查询参数的 HTTP(S) 地址")
        return f"{parsed.scheme}://{parsed.netloc}"

    @model_validator(mode="before")
    @classmethod
    def provider_defaults(cls, values):
        if isinstance(values, dict) and values.get("llm_mode") == "deepseek":
            return {
                "llm_model": DEEPSEEK_MODELS[0],
                "llm_base_url": DEEPSEEK_BASE,
                "llm_tokenize_url": "",
                "llm_context_window": DEEPSEEK_CONTEXT,
                "llm_work_tokens": 131072,
                "llm_json_mode": "json_object",
                **values,
            }
        return values

    @model_validator(mode="after")
    def validate_environment(self):
        if self.calendar_earliest_month.startswith("0000-"):
            raise ValueError("RADAR_CALENDAR_EARLIEST_MONTH requires a valid calendar year")
        if self.model_concurrency_initial > self.model_concurrency_max:
            raise ValueError("Initial model concurrency must not exceed maximum")
        if self.redis_cache_url and self.redis_cache_url == self.redis_coordination_url:
            raise ValueError("Cache and coordination require separate Redis instances")
        if self.running_jobs_per_user >= self.running_jobs_limit:
            raise ValueError("Reserve running task capacity for other users")
        self.mcp_student_token = SecretStr(normalize_mcp_token(self.mcp_student_token.get_secret_value()))
        service = self.app_service_token.get_secret_value().strip()
        if service and (service.lower().startswith("bearer ") or any(c.isspace() for c in service)
                        or service.startswith("BIORADAR_")):
            raise ValueError("Use only the raw hosted service credential")
        if service and any(k.lower()=="authorization" and v.strip()=="Bearer "+service
                           for k,v in self.effective_mcp_headers().items()):
            raise ValueError("Student and hosted service credentials must be distinct")
        if not self.database_url.startswith("postgresql+psycopg://"):
            raise ValueError("Only PostgreSQL via psycopg is supported")
        if self.llm_mode == "deepseek":
            if self.llm_base_url.rstrip("/") not in (DEEPSEEK_BASE, DEEPSEEK_BASE + "/v1"):
                raise ValueError("DeepSeek requires its official HTTPS endpoint")
            if self.llm_tokenize_url or self.llm_json_mode != "json_object":
                raise ValueError("DeepSeek requires local token estimation and JSON Object")
            if self.llm_model not in DEEPSEEK_MODELS or not self.deepseek_api_key.get_secret_value().strip():
                raise ValueError("DeepSeek requires a supported model and its own API key")
            if self.llm_context_window > DEEPSEEK_CONTEXT or self.llm_output_tokens > DEEPSEEK_OUTPUT:
                raise ValueError("DeepSeek context or output exceeds the supported maximum")
        work = self.llm_work_tokens or self.llm_context_window
        if not self.llm_output_tokens < work <= self.llm_context_window:
            raise ValueError(
                "Require output_tokens < effective work window <= context_window; work_tokens=0 uses the full window"
            )
        if self.mcp_mode == "http" and not self.mcp_url:
            raise ValueError("RADAR_MCP_URL is required in http mode")
        if self.environment == "production":
            if self.mcp_mode != "http" or self.llm_mode == "fixture":
                raise ValueError("Fixtures are forbidden in production")
            if self.auth_secret.startswith("replace-") or self.auth_users:
                raise ValueError(
                    "Production requires an actual signing key and disables local-password login"
                )
        return self

    def effective_mcp_headers(self, headers: dict[str, str] | None = None) -> dict[str, str]:
        """The deployment token overrides only Authorization, preserving other headers."""
        result = dict(self.mcp_headers if headers is None else headers)
        token = self.mcp_student_token.get_secret_value().strip()
        if token:
            result = {key: value for key, value in result.items() if key.lower() != "authorization"}
            result["Authorization"] = "Bearer " + token
        else:
            # Older admin configurations may already contain the pasted assignment.
            for key, value in result.items():
                if key.lower() == "authorization" and value.lower().startswith("bearer "):
                    result[key] = "Bearer " + normalize_mcp_token(value)
        return result

    def model_snapshot(self) -> dict:
        return {
            k: getattr(self, k)
            for k in (
                "llm_mode",
                "llm_base_url",
                "llm_model",
                "llm_tokenize_url",
                "llm_context_window",
                "llm_work_tokens",
                "llm_output_tokens",
                "llm_timeout_seconds",
                "llm_json_mode",
            )
        }


class Budget(BaseModel):
    model_config = ConfigDict(extra="forbid")
    # Zero selects the task profile in the production pipeline.
    max_calls: int = Field(default=0, ge=0)
    max_seconds: int = Field(default=0, ge=0)
    max_cards: int = Field(default=0, ge=0)
    max_tool_chars: int = Field(default=0, ge=0)  # Optional page size, never discards source data.
    no_progress_limit: int = Field(default=0, ge=0)


class Policy(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)
    version: str
    brief: Budget
    topic: Budget
    compile: Budget
    cache_ttl_seconds: dict[str, int]
    max_attempts: int = Field(default=3, ge=1, le=5)
    retry_delay_seconds: int = Field(default=15, ge=1, le=300)
    worker_poll_seconds: int = Field(default=2, ge=1, le=30)
    lease_seconds: int = Field(default=60, ge=15, le=300)
    max_pending_per_user: int = Field(default=5, ge=1, le=100)
    feed_days: int = Field(default=30, ge=1, le=365)
    interest_weight: float = Field(default=2, ge=0, le=100)
    freshness_weight: float = Field(default=1, ge=0, le=100)
    require_verified_platform: bool = Field(
        default=False, exclude=True
    )  # Legacy config input; no longer a gate.
    draft_attempts: int = Field(default=6, ge=0)  # 0 uses the profile fallback.
    review_medical_phrases: bool = False
    model_call_limit: int = Field(default=0, ge=0)
    input_price_per_million: float = Field(default=0, ge=0)
    output_price_per_million: float = Field(default=0, ge=0)
    task_timeout_seconds: int = Field(default=0, ge=0)


class Skill(BaseModel):
    model_config = ConfigDict(extra="forbid")
    id: str = Field(min_length=1, max_length=80)
    version: str = Field(min_length=1, max_length=40)
    keywords: list[str] = Field(max_length=100)
    questions: list[str] = Field(max_length=100)
    evidence_requirements: list[str] = Field(max_length=100)
    followups: list[str] = Field(max_length=100)
    sections: list[str] = Field(max_length=100)
    publication_rules: list[str] = Field(max_length=100)
    min_cards: int = Field(default=1, ge=1, le=20)


class Preset(BaseModel):
    model_config = ConfigDict(extra="forbid")
    key: str = Field(pattern=r"^[a-z0-9_-]{1,80}$")
    kind: Literal["brief", "topic"]
    title: str = Field(min_length=1, max_length=200)
    prompt: str = Field(min_length=2, max_length=4000)
    skill_id: str
    scope: dict[str, str] = Field(default_factory=dict, max_length=20)
    interval_minutes: int = Field(ge=5, le=525600)
    enabled: bool = False
    publication_mode: Literal["manual", "auto"] = "manual"


class Configuration:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.policy = Policy.model_validate(
            tomllib.loads(self._path(settings.policy_file).read_text("utf-8"))
        )
        skills = json.loads(self._path(settings.skills_file).read_text("utf-8"))
        self.skills = {s["id"]: Skill.model_validate(s) for s in skills}
        self.presets = [
            Preset.model_validate(p) for p in json.loads(self._path(settings.presets_file).read_text("utf-8"))
        ]
        if "basic" not in self.skills:
            raise ValueError("A basic fallback skill is required")
        if len({p.key for p in self.presets}) != len(self.presets):
            raise ValueError("Duplicate preset key")
        for preset in self.presets:
            if preset.skill_id not in self.skills:
                raise ValueError(f"Unknown skill in preset {preset.key}")

    @staticmethod
    def _path(path: Path) -> Path:
        return path if path.is_absolute() else ROOT / path

    def select_skill(self, prompt: str, skill_id: str | None = None) -> Skill:
        if skill_id:
            if skill_id not in self.skills:
                raise ValueError("Unknown skill")
            return self.skills[skill_id]
        matches = [
            (sum(word.casefold() in prompt.casefold() for word in s.keywords), s)
            for s in self.skills.values()
            if s.id != "basic"
        ]
        matches.sort(key=lambda pair: pair[0], reverse=True)
        return matches[0][1] if matches and matches[0][0] else self.skills["basic"]

    def snapshot(self, kind: str, prompt: str, skill_id: str | None = None) -> dict:
        budget = (
            self.policy.compile
            if kind == "compile"
            else (self.policy.topic if kind == "topic_report" else self.policy.brief)
        )
        return {
            "policy": self.policy.model_dump(),
            "budget": budget.model_dump(),
            "skill": self.select_skill(prompt, skill_id).model_dump(),
            "model": self.settings.model_snapshot(),
            "mcp_mode": self.settings.mcp_mode,
            **(
                {"connection_fingerprint": self.connection_fingerprint}
                if hasattr(self, "connection_fingerprint")
                else {}
            ),
        }

    def effective(self, db, *, session=None):
        from .runtime_config import effective_config

        return effective_config(self, db, session=session)
