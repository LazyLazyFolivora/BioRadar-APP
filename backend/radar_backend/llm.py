from __future__ import annotations

import json

import httpx
from jsonschema import ValidationError, validate

from .config import Settings
from .errors import PipelineError


class Model:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.usage: list[dict] = []

    def headers(self):
        return {"Authorization": f"Bearer {self.settings.llm_api_key}"} if self.settings.llm_api_key else {}

    async def token_count(self, messages: list, tools: list | None = None) -> tuple[int, str]:
        payload = {"model": self.settings.llm_model, "messages": messages, "add_generation_prompt": True}
        if tools:
            payload["tools"] = tools
        if self.settings.llm_tokenize_url:
            try:
                async with httpx.AsyncClient(timeout=8, trust_env=False) as client:
                    response = await client.post(
                        self.settings.llm_tokenize_url, json=payload, headers=self.headers()
                    )
                    response.raise_for_status()
                    data = response.json()
                    count = data.get("count")
                    if count is None and isinstance(data.get("tokens"), list):
                        count = len(data["tokens"])
                    if isinstance(count, int) and count >= 0:
                        return count, "tokenizer"
            except (httpx.HTTPError, ValueError, TypeError):
                pass
        # Conservative UTF-8 byte upper bound, including tool definitions and chat overhead.
        # Never silently use the optimistic chars/4 estimate for Chinese or tool-heavy prompts.
        serialized = json.dumps(payload, ensure_ascii=False).encode("utf-8")
        return len(serialized) + 128 * (len(messages) + 1), "utf8_upper_bound"

    async def complete(
        self,
        messages: list,
        *,
        tools: list | None = None,
        json_output: bool = False,
        schema: dict | None = None,
    ) -> dict:
        count, method = await self.token_count(messages, tools)
        limit = min(self.settings.llm_work_tokens, self.settings.llm_context_window)
        if count + 64 + self.settings.llm_output_tokens > limit:
            raise PipelineError("context_budget", "工作上下文预算已用尽，请缩小范围或提高服务端预算")
        payload = {
            "model": self.settings.llm_model,
            "messages": messages,
            "max_tokens": self.settings.llm_output_tokens,
            "temperature": 0.2,
            "chat_template_kwargs": {"enable_thinking": False},
        }
        if tools:
            payload.update(tools=tools, tool_choice="auto")
        if json_output:
            payload["response_format"] = {"type": "json_object"}
            if schema and self.settings.llm_json_mode == "json_schema":
                payload["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {"name": "radar_result", "strict": True, "schema": schema},
                }
        try:
            async with httpx.AsyncClient(
                timeout=self.settings.llm_timeout_seconds, trust_env=False
            ) as client:
                response = await client.post(
                    self.settings.llm_base_url.rstrip("/") + "/chat/completions",
                    json=payload,
                    headers=self.headers(),
                )
                response.raise_for_status()
                result = response.json()
            choice = result["choices"][0]
            self.usage.append({"input_count": count, "count_method": method, **result.get("usage", {})})
            if choice.get("finish_reason") == "length":
                raise PipelineError("model_output_truncated", "模型输出触及上限，未发布截断内容")
            return choice["message"]
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            raise PipelineError(
                "model_http_error", f"模型服务返回 HTTP {code}", retryable=code == 429 or code >= 500
            ) from exc
        except httpx.HTTPError as exc:
            raise PipelineError("model_unavailable", "模型连接失败或超时", retryable=True) from exc
        except (KeyError, IndexError, ValueError, TypeError) as exc:
            raise PipelineError("model_schema_error", "模型回包不符合聊天接口契约") from exc

    async def json(self, system: str, data: dict, schema: dict) -> dict:
        messages = [
            {
                "role": "system",
                "content": system
                + "\n只输出满足以下 JSON Schema 的 JSON 对象："
                + json.dumps(schema, ensure_ascii=False),
            },
            {"role": "user", "content": json.dumps(data, ensure_ascii=False)},
        ]
        for attempt in range(2):
            message = await self.complete(messages, json_output=True, schema=schema)
            try:
                validate(json.loads(message.get("content") or ""), schema)
                return json.loads(message["content"])
            except (ValueError, ValidationError) as exc:
                # Validation retries are bounded, and never publish a partially parsed answer.
                if attempt:
                    raise PipelineError(
                        "model_json_invalid",
                        "模型未按要求返回结构化内容",
                        details={"validation_error": str(exc)[:2000]},
                    ) from exc
                messages += [
                    {"role": "assistant", "content": message.get("content") or ""},
                    {
                        "role": "user",
                        "content": "JSON 结构不符合给定 Schema，请修正，字段不可遗漏。错误："
                        + str(exc)[:2000],
                    },
                ]
        raise AssertionError("Unreachable")


class FixtureModel(Model):
    async def complete(self, messages: list, *, tools: list | None = None, json_output: bool = False):
        tool_results = [m for m in messages if m["role"] == "tool"]
        sequence = ["ontology_describe", "facts_fetch", "evidence_inspect"]
        if len(tool_results) < len(sequence):
            name = sequence[len(tool_results)]
            task = json.loads(messages[1]["content"])
            args = (
                {"evidence_version_id": "demo-regulatory-v2"}
                if name == "evidence_inspect"
                else {"query": task["prompt"]}
            )
            return {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": f"fixture-{len(tool_results)}",
                        "type": "function",
                        "function": {"name": name, "arguments": json.dumps(args, ensure_ascii=False)},
                    }
                ],
            }
        return {
            "role": "assistant",
            "content": json.dumps({"stop_reason": "evidence_sufficient", "gaps": []}),
        }

    async def json(self, system: str, data: dict, schema: dict) -> dict:
        if "objective" in schema.get("properties", {}):
            return {
                "title": "测试专题",
                "objective": data["prompt"],
                "questions": ["发生了什么变化？", "有什么依据？"],
                "scope": data.get("scope", {}),
                "preferred_tools": ["facts_fetch", "evidence_inspect"],
            }
        cards = data["cards"]
        card = next((c for c in reversed(cards) if c.get("result_nature") == "fact"), cards[0])
        return {
            "title": "演示项目监管进展（合成测试）",
            "summary": card["summary"],
            "tags": ["监管", "演示"],
            "sections": [
                {
                    "heading": heading,
                    "text": card["summary"] + " " + card.get("support_note", ""),
                    "nature": card["result_nature"],
                    "citation_ids": [card["card_id"]],
                }
                for heading in data["skill"]["sections"]
            ],
        }


def make_model(settings: Settings) -> Model:
    return FixtureModel(settings) if settings.llm_mode == "fixture" else Model(settings)
