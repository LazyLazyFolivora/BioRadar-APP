"""Admin-only smoke test with no task data or configuration changes."""

import asyncio
import json
from time import monotonic

import httpx
from fastapi import HTTPException
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from .config import DEEPSEEK_BASE, DEEPSEEK_MODELS
from .runtime_config import RuntimeConfigService, secret_values
from .storage import AdminConfiguration


class DeepSeekProbe(BaseModel):
    model_config = ConfigDict(extra="forbid")
    model: str = Field(max_length=100)
    api_key: SecretStr | None = Field(default=None, max_length=1024)
    expected_revision: int = Field(ge=0)


def _stored_key(configs: RuntimeConfigService, revision: int) -> str:
    with configs.db.session() as session:
        row = session.get(AdminConfiguration, 1)
        if (row.revision if row else 0) != revision:
            raise HTTPException(409, "系统配置已更新，请刷新后重新测试")
        return secret_values(configs.base.settings, row, resolve_token=False).get("deepseek_api_key", "")


async def probe_deepseek(configs: RuntimeConfigService, probe: DeepSeekProbe) -> dict:
    if probe.model not in DEEPSEEK_MODELS:
        raise HTTPException(422, "请选择支持的 DeepSeek 模型")
    key = (
        probe.api_key.get_secret_value()
        if probe.api_key is not None
        else await asyncio.to_thread(_stored_key, configs, probe.expected_revision)
    ).strip()
    if not key or not key.isascii() or not key.isprintable() or " " in key:
        raise HTTPException(422, "请填写有效的 DeepSeek 专用 API Key")
    start = monotonic()
    try:
        async with asyncio.timeout(20), httpx.AsyncClient(timeout=15, trust_env=False) as client:
            response = await client.post(
                DEEPSEEK_BASE + "/chat/completions",
                headers={"Authorization": f"Bearer {key}"},
                json={
                    "model": probe.model,
                    "messages": [{"role": "user", "content": 'Return only this JSON object: {"ok":true}'}],
                    "max_tokens": 64,
                    "thinking": {"type": "disabled"},
                    "response_format": {"type": "json_object"},
                },
            )
            response.raise_for_status()
    except httpx.HTTPStatusError as exc:
        code = exc.response.status_code
        reason = {
            401: "请检查 DeepSeek API Key",
            402: "账户余额不足",
            403: "请检查访问权限",
            404: "请检查模型是否可用",
            422: "模型不支持当前请求参数",
            429: "请求受限，请稍后再试",
        }.get(code, "服务暂时不可用，请稍后再试")
        raise HTTPException(502, f"DeepSeek 返回 HTTP {code}，{reason}") from None
    except (TimeoutError, httpx.TimeoutException):
        raise HTTPException(504, "DeepSeek 响应超时，请稍后重试") from None
    except httpx.HTTPError:
        raise HTTPException(502, "无法连接 DeepSeek，请检查服务器网络") from None
    try:
        choice = response.json()["choices"][0]
        if (
            choice.get("finish_reason") != "stop"
            or json.loads(choice["message"]["content"]).get("ok") is not True
        ):
            raise ValueError
    except (ValueError, TypeError, KeyError, IndexError, AttributeError):
        raise HTTPException(502, "已连接 DeepSeek，但未收到预期的 JSON 回复") from None
    return {"model": probe.model, "elapsed_ms": round((monotonic() - start) * 1000)}
