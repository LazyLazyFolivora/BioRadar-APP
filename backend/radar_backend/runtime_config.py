"""Versioned operator configuration. Credentials are encrypted and never included in job snapshots."""

from __future__ import annotations

import base64
import hashlib
import json
from contextlib import contextmanager, nullcontext
from copy import copy, deepcopy
from urllib.parse import urlsplit
from uuid import UUID, uuid5

from cryptography.fernet import Fernet
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, model_validator
from sqlalchemy import select, text, update

from .config import Configuration, Policy, Preset, Settings, Skill
from .storage import AdminAudit, AdminConfiguration, Content, GenerationJob, Topic, now
from .upstream import digest

CONNECTION_KEYS = (
    "mcp_mode",
    "mcp_url",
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
SECRET_KEYS = {"llm_api_key", "deepseek_api_key", "mcp_headers"}


def connection_fingerprint(connections, secrets):
    # Budgets and model names are part of the immutable task snapshot. Only changes
    # to destinations/authentication make it unsafe to execute an already queued job.
    endpoints = {
        k: connections[k] for k in ("mcp_mode", "mcp_url", "llm_mode", "llm_base_url", "llm_tokenize_url")
    }
    return digest([endpoints, secrets])


class ConfigDocument(BaseModel):
    model_config = ConfigDict(extra="forbid")
    policy: Policy
    skills: list[Skill] = Field(min_length=1, max_length=100)
    presets: list[Preset] = Field(max_length=200)
    connections: dict

    @model_validator(mode="after")
    def check_references(self):
        ids = [s.id for s in self.skills]
        if "basic" not in ids or len(set(ids)) != len(ids):
            raise ValueError("Skill ID 必须唯一并保留 basic 默认规则")
        if len({p.key for p in self.presets}) != len(self.presets):
            raise ValueError("预置规则编号重复")
        if any(p.skill_id not in ids for p in self.presets):
            raise ValueError("预置规则引用了不存在的 Skill")
        if set(self.connections) != set(CONNECTION_KEYS):
            raise ValueError("连接配置字段不完整或含未允许的字段")
        for key in ("mcp_url", "llm_base_url", "llm_tokenize_url"):
            value = self.connections[key]
            if not isinstance(value, str):
                raise ValueError("服务地址必须是字符串")
            if value:
                parsed = urlsplit(value)
                if (
                    parsed.scheme not in {"http", "https"}
                    or not parsed.hostname
                    or parsed.username
                    or parsed.password
                    or parsed.query
                    or parsed.fragment
                ):
                    raise ValueError("服务地址须为不含凭据、查询参数和片段的 HTTP(S) URL")
        for skill in self.skills:
            if (
                not skill.id
                or len(skill.id) > 80
                or not skill.version
                or not skill.sections
                or not skill.questions
            ):
                raise ValueError("Skill 必须有编号、版本、必答问题和正文结构")
            for name in (
                "keywords",
                "questions",
                "evidence_requirements",
                "followups",
                "sections",
                "publication_rules",
            ):
                if any(not item.strip() or len(item) > 4000 for item in getattr(skill, name)):
                    raise ValueError("Skill 条目不能为空或超过 4000 字")
        for preset in self.presets:
            if not preset.title.strip() or not 2 <= len(preset.prompt.strip()) <= 4000:
                raise ValueError("预置规则需要标题和 2–4000 字研究问题")
            if any(len(k) > 64 or len(v) > 500 for k, v in preset.scope.items()):
                raise ValueError("研究范围字段过长")
        if any(not 0 <= ttl <= 604800 for ttl in self.policy.cache_ttl_seconds.values()):
            raise ValueError("缓存有效期须为 0–604800 秒")
        return self


class ConfigUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: int = Field(ge=0)
    document: ConfigDocument
    # Missing means keep, empty values clear the stored fallback. LLM keys stay write-only;
    # authenticated administrators can inspect effective MCP headers in get().
    secrets: dict = Field(default_factory=dict)

    @model_validator(mode="after")
    def valid_secrets(self):
        if set(self.secrets) - SECRET_KEYS:
            raise ValueError("未知凭据字段")
        for key in ("llm_api_key", "deepseek_api_key"):
            value = self.secrets.get(key, "")
            if not isinstance(value, str) or len(value) > 8192 or "\n" in value or "\r" in value:
                raise ValueError("模型密钥格式不正确")
        headers = self.secrets.get("mcp_headers", {})
        if (
            not isinstance(headers, dict)
            or len(headers) > 20
            or any(
                not isinstance(k, str)
                or not isinstance(v, str)
                or len(k) > 100
                or len(v) > 8192
                or "\n" in k + v
                or "\r" in k + v
                for k, v in headers.items()
            )
        ):
            raise ValueError("MCP 认证头格式不正确")
        return self


def cipher(settings: Settings) -> Fernet:
    key = hashlib.sha256(("radar-config-v1:" + settings.auth_secret).encode()).digest()
    return Fernet(base64.urlsafe_b64encode(key))


def secret_values(settings, row, *, resolve_token=True):
    values = {"llm_api_key": settings.llm_api_key, "mcp_headers": settings.mcp_headers}
    if settings.deepseek_api_key.get_secret_value():
        values["deepseek_api_key"] = settings.deepseek_api_key.get_secret_value()
    if row and row.encrypted_secrets:
        values.update(json.loads(cipher(settings).decrypt(row.encrypted_secrets.encode())))
    if resolve_token:
        values["mcp_headers"] = settings.effective_mcp_headers(values["mcp_headers"])
    return values


def default_document(config: Configuration) -> dict:
    return {
        "policy": config.policy.model_dump(),
        "skills": [s.model_dump() for s in config.skills.values()],
        "presets": [p.model_dump() for p in config.presets],
        "connections": {k: getattr(config.settings, k) for k in CONNECTION_KEYS},
    }


def effective_config(base: Configuration, db, *, session=None) -> Configuration:
    with nullcontext(session) if session is not None else db.session() as session:
        row = session.get(AdminConfiguration, 1)
        if not row:
            result = copy(base)
            result.connection_fingerprint = connection_fingerprint(
                default_document(base)["connections"], secret_values(base.settings, None)
            )
            return result
        doc = ConfigDocument.model_validate(row.data)
        secrets = secret_values(base.settings, row)
    settings = Settings.model_validate(
        {
            **base.settings.model_dump(),
            **doc.connections,
            **secrets,
            "mcp_student_token": base.settings.mcp_student_token,
        }
    )
    result = object.__new__(Configuration)
    result.settings, result.policy = settings, doc.policy
    result.skills = {s.id: s for s in doc.skills}
    result.presets = doc.presets
    result.connection_fingerprint = connection_fingerprint(doc.connections, secrets)
    return result


@contextmanager
def configuration_snapshot(base: Configuration, db):
    """Keep config, synchronized Topic rows and task submission on one version.

    Config saves/imports take the exclusive form of the same transaction lock.
    No model/network calls may run inside this short transaction.
    """
    with db.session.begin() as session:
        session.execute(text("SELECT pg_advisory_xact_lock_shared(48131620)"))
        yield base.effective(db, session=session), session


def sync_topics(session, presets: list[Preset]):
    keys = {p.key for p in presets}
    for old in session.scalars(
        select(Topic).where(Topic.source == "platform", Topic.preset_key.is_not(None))
    ):
        if old.preset_key not in keys:
            old.status = "archived"
            old.schedule_config = {"enabled": False}
    for preset in presets:
        topic = session.scalar(select(Topic).where(Topic.preset_key == preset.key))
        recipe = {"objective": preset.prompt, "skill_id": preset.skill_id}
        schedule = {
            "enabled": preset.enabled,
            "interval_minutes": preset.interval_minutes,
            "publication_mode": preset.publication_mode,
        }
        if not topic:
            topic = Topic(
                id=str(uuid5(UUID("65af0244-7dc6-48ad-8a01-29148d4e092e"), preset.key)),
                source="platform",
                preset_key=preset.key,
                title=preset.title,
                prompt=preset.prompt,
            )
            session.add(topic)
        elif (topic.title, topic.prompt, topic.scope_json, topic.recipe_json, topic.schedule_config) != (
            preset.title,
            preset.prompt,
            preset.scope,
            recipe,
            schedule,
        ):
            topic.config_revision += 1
        topic.title, topic.prompt = preset.title, preset.prompt
        topic.kind = "topic_report" if preset.kind == "topic" else "brief"
        topic.scope_json, topic.recipe_json, topic.schedule_config = preset.scope, recipe, schedule
        topic.status = "active"
        session.flush()
        # Link historical preset briefs to their reusable definition without changing the articles.
        if preset.kind == "brief":
            session.execute(update(Content).where(Content.source == "platform", Content.kind == "brief",
                Content.topic_id.is_(None), Content.id.in_(select(GenerationJob.result_content_id).where(
                    GenerationJob.owner_user_id.is_(None), GenerationJob.input_json["preset_key"].as_string() == preset.key
                ))).values(topic_id=topic.id))


class RuntimeConfigService:
    def __init__(self, db, base):
        self.db, self.base = db, base

    def get(self):
        with self.db.session() as session:
            row = session.get(AdminConfiguration, 1)
            secrets = secret_values(self.base.settings, row)
            return {
                "revision": row.revision if row else 0,
                "document": row.data if row else default_document(self.base),
                "credentials": {
                    "llm_api_key_set": bool(secrets["llm_api_key"]),
                    "deepseek_api_key_set": bool(secrets.get("deepseek_api_key")),
                    "mcp_headers_set": bool(secrets["mcp_headers"]),
                    "mcp_headers": secrets["mcp_headers"],
                    "app_service_token_set": bool(self.base.settings.app_service_token.get_secret_value().strip()),
                    "mcp_student_token_set": bool(
                        self.base.settings.mcp_student_token.get_secret_value().strip()
                    ),
                },
                "updated_at": row.updated_at if row else None,
            }

    def save(self, payload: ConfigUpdate, actor: str):
        from sqlalchemy import text

        with self.db.session.begin() as session:
            session.execute(text("SELECT pg_advisory_xact_lock(48131620)"))
            row = session.get(AdminConfiguration, 1)
            if (row.revision if row else 0) != payload.expected_revision:
                raise HTTPException(409, "配置已被其他管理员修改，请刷新后再保存")
            doc = payload.document.model_dump()
            previous = row.data if row else default_document(self.base)
            old_skills = {s["id"]: s for s in previous["skills"]}
            for skill in doc["skills"]:
                old = old_skills.get(skill["id"])
                if old and old != skill and old["version"] == skill["version"]:
                    raise HTTPException(422, "修改 Skill 内容时必须同时更新版本号")
            old_presets = {p["key"]: p["kind"] for p in previous["presets"]}
            if any(old_presets.get(p["key"], p["kind"]) != p["kind"] for p in doc["presets"]):
                raise HTTPException(422, "已有预置规则不能改变类型，请使用新编号")
            # Save the fallback headers only; do not persist the deployment token into the DB.
            secrets = secret_values(self.base.settings, row, resolve_token=False)
            secrets.update(payload.secrets)
            if doc["connections"]["llm_mode"] == "deepseek" and not secrets.get("deepseek_api_key", "").strip():
                raise HTTPException(422, "请先填写 DeepSeek 专用 API Key")
            # Validate budgets, production restrictions and the full effective Settings.
            try:
                Settings.model_validate(
                    {
                        **self.base.settings.model_dump(),
                        **doc["connections"],
                        **secrets,
                        "mcp_student_token": self.base.settings.mcp_student_token,
                    }
                )
            except ValueError as exc:
                raise HTTPException(422, "连接模式或模型预算不合法，请检查模式、地址和 token 上限") from exc
            if not row:
                row = AdminConfiguration(id=1, revision=0, data={})
                session.add(row)
            row.data, row.revision, row.updated_at = doc, row.revision + 1, now()
            row.encrypted_secrets = cipher(self.base.settings).encrypt(json.dumps(secrets).encode()).decode()
            sync_topics(session, payload.document.presets)
            session.add(
                AdminAudit(
                    actor=actor,
                    action="configuration.save",
                    object_id=str(row.revision),
                    details={
                        "before": deepcopy(previous),
                        "after": doc,
                        "credentials_changed": list(payload.secrets),
                    },
                )
            )
        return self.get()
