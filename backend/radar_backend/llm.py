from __future__ import annotations

import json

import httpx
from jsonschema import ValidationError, validate

from .config import DEEPSEEK_OUTPUT, Settings
from .errors import PipelineError
from .job_progress import current_progress, observe_call
from .model_admission import model_permit


class Model:
    def __init__(self, settings: Settings):
        self.settings = settings
        self.usage: list[dict] = []
        self.context_events: list[dict] = []
        self.call_limit = 0
        self.calls_made = 0
        self.prices = (0, 0)
        self._estimate_scale = 1.0

    @property
    def context_limit(self):
        return min(
            self.settings.llm_work_tokens or self.settings.llm_context_window,
            self.settings.llm_context_window,
        )

    @property
    def input_limit(self):
        return max(256, self.context_limit - self.settings.llm_output_tokens - 512)

    def headers(self):
        key = self.settings.llm_api_key
        if self.settings.llm_mode == "deepseek":
            key = self.settings.deepseek_api_key.get_secret_value().strip()
        return {"Authorization": f"Bearer {key}"} if key else {}

    async def token_count(self, messages: list, tools: list | None = None) -> tuple[int, str]:
        payload = {"model": self.settings.llm_model, "messages": messages, "add_generation_prompt": True}
        if tools:
            payload["tools"] = tools
        if self.settings.llm_mode != "deepseek" and self.settings.llm_tokenize_url:
            try:
                async with httpx.AsyncClient(timeout=8, trust_env=False) as client:
                    async with observe_call("model", "tokenize", track=False):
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
        # A fallback is an estimate, not a byte-count hard veto. Server capacity errors
        # increase the estimate and cause recoverable context compaction.
        serialized = json.dumps(payload, ensure_ascii=False)
        ascii_chars = sum(ord(char) < 128 for char in serialized)
        estimate = ascii_chars / 3 + (len(serialized) - ascii_chars) * 1.4 + 64 * (len(messages) + 1)
        return int(estimate * self._estimate_scale), "estimated"

    async def complete(
        self,
        messages: list,
        *,
        tools: list | None = None,
        json_output: bool = False,
        schema: dict | None = None,
        output_tokens: int | None = None,
        temperature: float | None = None,
    ) -> dict:
        count, method = await self.token_count(messages, tools)
        remaining = self.context_limit - count - 256
        deepseek = self.settings.llm_mode == "deepseek"
        if deepseek:
            remaining = min(remaining, DEEPSEEK_OUTPUT)
        if remaining < 256:
            raise PipelineError("context_budget", "本轮上下文需要整理后继续")
        payload = {
            "model": self.settings.llm_model,
            "messages": messages,
            "max_tokens": min(output_tokens or self.settings.llm_output_tokens, remaining),
        }
        if deepseek:
            payload["thinking"] = {"type": "disabled"}
            if temperature is not None:
                payload["temperature"] = temperature
        else:
            payload.update(temperature=0.2, chat_template_kwargs={"enable_thinking": False})
        if tools:
            payload.update(tools=tools, tool_choice="auto")
        if json_output:
            payload["response_format"] = {"type": "json_object"}
            if not deepseek and schema and self.settings.llm_json_mode == "json_schema":
                payload["response_format"] = {
                    "type": "json_schema",
                    "json_schema": {"name": "radar_result", "strict": True, "schema": schema},
                }
        try:
            async with httpx.AsyncClient(
                timeout=httpx.Timeout(self.settings.llm_timeout_seconds or None, connect=30), trust_env=False
            ) as client:
                while True:
                    if self.call_limit and self.calls_made >= self.call_limit:
                        raise PipelineError("model_call_limit", "任务累计达到模型调用上限，保留已完成阶段")
                    self.calls_made += 1
                    async with model_permit(self.settings), observe_call("model", "completion"):
                        response = await client.post(
                            self.settings.llm_base_url.rstrip("/") + "/chat/completions",
                            json=payload,
                            headers=self.headers(),
                        )
                        response.raise_for_status()
                        result = response.json()
                        choice = result["choices"][0]
                    self.usage.append(
                        {
                            "input_count": count,
                            "count_method": method,
                            "output_allowance": payload["max_tokens"],
                            **result.get("usage", {}),
                        }
                    )
                    if progress := current_progress.get():
                        record = self.usage[-1]
                        stats = progress.state.setdefault("tokens", {"input": 0, "output": 0})
                        stats["input"] += record.get("prompt_tokens") or count
                        stats["output"] += record.get("completion_tokens") or 0
                        if not record.get("completion_tokens"):
                            stats["partial"] = True
                        a, b = self.prices
                        if a or b:
                            stats["cost"] = round((a * stats["input"] + b * stats["output"]) / 1e6, 6)
                    if choice.get("finish_reason") != "length":
                        return choice["message"]
                    if payload["max_tokens"] >= remaining:
                        raise PipelineError(
                            "model_output_capacity",
                            "本次输出达到模型上下文物理容量，需要拆分文章；未发布截断内容",
                        )
                    payload["max_tokens"] = min(remaining, payload["max_tokens"] * 2)
                    self.context_events.append({"event": "output_expanded", "tokens": payload["max_tokens"]})
        except httpx.HTTPStatusError as exc:
            code = exc.response.status_code
            if deepseek and code in (401, 402, 403):
                message = "DeepSeek 余额不足，请检查账户余额" if code == 402 else "请检查 DeepSeek 密钥和访问权限"
                raise PipelineError("model_http_error", message) from exc
            if code in (400, 422) and any(
                marker in exc.response.text.lower()
                for marker in (
                    "context length",
                    "context_length",
                    "context window",
                    "too many tokens",
                )
            ):
                if method == "estimated":
                    self._estimate_scale *= 1.5
                raise PipelineError("context_budget", "模型要求整理上下文后继续") from exc
            raise PipelineError(
                "model_http_error", f"模型服务返回 HTTP {code}", retryable=code == 429 or code >= 500
            ) from exc
        except httpx.HTTPError as exc:
            raise PipelineError("model_unavailable", "模型连接失败或超时", retryable=True) from exc
        except (KeyError, IndexError, ValueError, TypeError) as exc:
            raise PipelineError("model_schema_error", "模型回包不符合聊天接口契约") from exc

    async def json(self, system: str, data: dict, schema: dict, *, read_limit: int | None = None) -> dict:
        messages = [
            {
                "role": "system",
                "content": system
                + "\n只输出满足以下 JSON Schema 的 JSON 对象："
                + json.dumps(schema, ensure_ascii=False),
            },
            {"role": "user", "content": json.dumps(data, ensure_ascii=False)},
        ]
        from .research_memory import ResearchMemory

        for attempt in range(4):
            try:
                if (await self.token_count(messages))[0] > self.input_limit:
                    raise PipelineError("context_budget", "需要分批阅读材料")
                message = await self.complete(messages, json_output=True, schema=schema)
            except PipelineError as exc:
                if exc.code != "context_budget":
                    raise
                memory = ResearchMemory(self)
                message = await memory.answer(
                    system, {"task": data.get("task", {}), "input": data, "json_repair": messages[2:]}, schema,
                    read_limit=read_limit or 8,
                )
                self.context_events.append(
                    {"event": "paged_model_input", "reads": memory.reads, "compactions": memory.compactions}
                )
            try:
                validate(json.loads(message.get("content") or ""), schema)
                return json.loads(message["content"])
            except (ValueError, ValidationError) as exc:
                # Validation retries are bounded, and never publish a partially parsed answer.
                if attempt == 3:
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
    async def complete(
        self,
        messages: list,
        *,
        tools: list | None = None,
        json_output: bool = False,
        schema=None,
        output_tokens=None,
    ):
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

    async def json(self, system: str, data: dict, schema: dict, *, read_limit: int | None = None) -> dict:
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
        summary = card.get("excerpt") or card.get("summary") or card.get("title") or "本次演示仅展示引用资料。"
        return {
            "title": "演示项目监管进展（合成测试）",
            "summary": summary,
            "tags": ["监管", "演示"],
            "sections": [
                {
                    "heading": heading,
                    "text": summary + " " + card.get("support_note", ""),
                    "nature": card["result_nature"],
                    "citation_ids": [card["card_id"]],
                }
                for heading in data["skill"]["sections"]
            ],
        }


def make_model(settings: Settings) -> Model:
    return FixtureModel(settings) if settings.llm_mode == "fixture" else Model(settings)
