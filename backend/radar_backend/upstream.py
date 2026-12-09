"""MCP transport, permission-scoped cache, and a deliberately conservative card boundary.

Real envelopes and cards are adapted without dropping their original fields.
Arbitrary tool text never becomes a fact card.
"""

from __future__ import annotations

import asyncio
import hashlib
import json
from contextlib import asynccontextmanager
from datetime import timedelta

import httpx
from jsonschema import ValidationError, validate
from sqlalchemy.dialects.postgresql import insert

from .config import Settings
from .errors import PipelineError
from .evidence_adapter import card_fields, envelope
from .job_progress import observe_call, report_progress
from .storage import Database, MCPCache, now

READ_TOOLS = frozenset(
    {
        "ontology_describe",
        "entity_resolve",
        "scope_slice",
        "facts_fetch",
        "facts_aggregate",
        "graph_hop",
        "evidence_search",
        "evidence_inspect",
    }
)
STATUS_MAP = {
    "ok": "normal",
    "incomplete_coverage": "partial_coverage",
    "unresolved_object": "unresolved",
    "ambiguous_candidates": "ambiguous",
    "pending_verify": "pending_review",
}
VERIFY_MAP = {
    "verified": "passed",
    "verified_biocheck": "passed",
    "contradicted": "flagged",
    "unverifiable": "insufficient",
    "rejected_missing_citations": "insufficient",
    "pending_verify": "pending",
    "pending_review_blocked": "pending",
    "blocked": "flagged",
}


def digest(value) -> str:
    return hashlib.sha256(
        json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()
    ).hexdigest()


def normalized_status(result: dict) -> str:
    raw = envelope(result).get("status", "unresolved")
    return STATUS_MAP.get(raw, raw)


def extract_cards(result: dict) -> list[dict]:
    found: dict[str, dict] = {}

    def visit(obj):
        if isinstance(obj, list):
            for item in obj:
                visit(item)
        elif isinstance(obj, dict):
            if isinstance(obj.get("card_id"), str):
                card = card_fields(obj, result)
                card["result_nature"] = {"lead": "clue"}.get(
                    card.get("result_nature"), card.get("result_nature", "clue")
                )
                card["verification_status"] = VERIFY_MAP.get(
                    card.get("verification_status"), card.get("verification_status", "pending")
                )
                card.setdefault("support_note", "")
                card.setdefault("source_name", "未提供来源名称")
                card.setdefault("as_of_date", result.get("as_of_date"))
                found[card["card_id"]] = card
            else:
                for key in ("data", "cards", "items", "results", "facts", "clues", "evidence"):
                    if key in obj:
                        visit(obj[key])

    visit(result)
    return list(found.values())


class FixtureMCP:
    """Explicit synthetic fixtures; never fall back here from an HTTP failure."""

    async def list_tools(self) -> list[dict]:
        descriptions = {
            "ontology_describe": "列出数据覆盖，演示库只有合成监管事件，不覆盖医保价格",
            "entity_resolve": "按 query 定位演示公司或项目",
            "facts_fetch": "按 query 查询带版本和出处的卡片，企业披露可能与监管记录冲突",
            "evidence_search": "按 query 搜索补充材料和官方记录",
            "evidence_inspect": "按 evidence_version_id 查看原件，解决递交与受理的差异",
        }
        return [
            {
                "type": "function",
                "function": {
                    "name": name,
                    "description": desc,
                    "parameters": {
                        "type": "object",
                        "properties": {
                            "query": {"type": "string"},
                            "evidence_version_id": {"type": "string"},
                        },
                        "additionalProperties": False,
                    },
                },
            }
            for name, desc in descriptions.items()
        ]

    async def call(self, name: str, arguments: dict) -> dict:
        query = arguments.get("query", "")
        base = {
            "status": "ok",
            "as_of_date": "2026-12-07",
            "is_demo": True,
            "coverage_statement": "合成测试数据，用于验证链路，不代表真实生物医药事件。",
        }
        if "医保" in query or "价格" in query:
            return {
                **base,
                "status": "channel_not_covered",
                "cards": [],
                "coverage_statement": "测试源不覆盖医保价格，不能推断价格或降幅。",
            }
        if name == "ontology_describe":
            return {
                **base,
                "data": {
                    "sources": ["synthetic_regulatory"],
                    "unavailable": ["医保价格", "中国专利"],
                    "note": "下一步按研究目标调用 facts_fetch",
                },
            }
        if name == "entity_resolve":
            return {**base, "data": {"entity_id": "demo:company", "name": "演示药企（虚构）"}}
        card = {
            "card_id": "demo-company-001",
            "card_revision": "1",
            "evidence_version_id": "demo-announcement-v1",
            "result_nature": "lead",
            "verification_status": "pending_verify",
            "source_name": "合成企业公告",
            "source_tier": "model_or_media_clue",
            "event_date": "2026-12-06",
            "summary": "演示药企公告称演示项目已递交申请，是否已受理仍需核对监管原件。",
            "support_note": "仅为虚构企业披露，不能推断批准。",
            "is_demo": True,
        }
        if name == "evidence_search" or (
            name == "evidence_inspect" and arguments.get("evidence_version_id") != "demo-announcement-v1"
        ):
            card = {
                **card,
                "card_id": "demo-regulator-001",
                "card_revision": "2",
                "evidence_version_id": "demo-regulatory-v2",
                "result_nature": "fact",
                "verification_status": "verified",
                "source_name": "合成监管原件",
                "source_tier": "official_structured",
                "event_date": "2026-12-07",
                "summary": "演示监管原件显示演示项目于2026年12月7日进入受理阶段，未批准。",
                "support_note": "虚构记录仅支持受理状态，不支持批准或疗效结论。",
            }
        return {**base, "cards": [card]}


class HTTPMCP:
    def __init__(self, session):
        self.session = session

    async def list_tools(self) -> list[dict]:
        result = []
        cursor = None
        for _ in range(20):
            page = await self.session.list_tools(cursor=cursor)
            for tool in page.tools:
                if tool.name in READ_TOOLS:
                    result.append(
                        {
                            "type": "function",
                            "function": {
                                "name": tool.name,
                                "description": tool.description or "",
                                "parameters": tool.inputSchema,
                            },
                        }
                    )
            cursor = page.nextCursor
            if not cursor:
                return result
        raise PipelineError("mcp_schema_error", "MCP 工具分页未结束")

    async def call(self, name: str, arguments: dict) -> dict:
        if name == "verify_run":
            raise PipelineError("tool_not_allowed", "本后端不调用外部核验服务")
        result = await self.session.call_tool(name, arguments)
        if result.isError:
            raise PipelineError("mcp_tool_error", f"上游工具 {name} 返回错误", retryable=True)
        structured = result.structuredContent
        if isinstance(structured, dict):
            return structured
        for item in result.content:
            if item.type == "text":
                try:
                    payload = json.loads(item.text)
                    if isinstance(payload, dict):
                        return payload
                except json.JSONDecodeError:
                    continue
        raise PipelineError("mcp_schema_error", "上游回包缺少结构化信封，请提供真实样例完善映射")


@asynccontextmanager
async def connect_mcp(settings: Settings):
    if settings.mcp_mode == "fixture":
        yield FixtureMCP()
        return
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client

    # SDK owns initialization/session protocol; tools are rediscovered each session.
    async with httpx.AsyncClient(
        headers=settings.effective_mcp_headers(), timeout=httpx.Timeout(None, connect=30), follow_redirects=False
    ) as client:
        async with streamable_http_client(settings.mcp_url, http_client=client) as (read, write, _):
            async with ClientSession(read, write) as session:
                async with observe_call("mcp", "initialize"):
                    await session.initialize()
                yield HTTPMCP(session)


class CachedMCP:
    def __init__(
        self, transport, db: Database, settings: Settings, principal: str, ttl: dict[str, int],
        *, refresh: bool = False,
    ):
        self.transport = transport
        self.settings = settings
        self.db = db
        self.ttl = ttl
        self.refresh = refresh
        # Auth scope is part of the key. Tokens themselves are never stored.
        self.namespace = digest(
            [settings.mcp_mode, settings.mcp_url, settings.effective_mcp_headers(), principal]
        )
        self.tools: dict[str, dict] = {}

    async def list_tools(self):
        async with observe_call("mcp", "list_tools"):
            tools = await self.transport.list_tools()
        self.tools = {t["function"]["name"]: t for t in tools if t["function"]["name"] in READ_TOOLS}
        if not self.tools:
            raise PipelineError("mcp_no_tools", "上游没有提供可用的只读查询工具")
        return list(self.tools.values())

    async def call(self, name: str, arguments: dict) -> tuple[dict, bool]:
        if name not in self.tools:
            raise PipelineError("tool_not_allowed", "查询 Agent 不允许调用该工具")
        try:
            validate(arguments, self.tools[name]["function"]["parameters"])
        except ValidationError as exc:
            raise PipelineError("tool_arguments_invalid", f"工具参数不符合定义：{exc.message[:300]}") from exc
        key = digest([self.namespace, name, self.tools[name]["function"]["parameters"], arguments])
        ttl = max(0, self.ttl.get(name, 0))
        if ttl and not self.refresh:
            result = await asyncio.to_thread(self.cached_result, key, ttl)
            if result is not None:
                await report_progress(f"已读取 MCP 缓存 · {name}")
                return result, True
        async with observe_call("mcp", name):
            result = await self.transport.call(name, arguments)
        if ttl and normalized_status(result) in {"normal", "partial_coverage"}:
            values = dict(
                cache_key=key,
                tool_name=name,
                input_hash=digest(arguments),
                response_json=result,
                fetched_at=now(),
                expires_at=now() + timedelta(seconds=ttl),
            )
            await asyncio.to_thread(self.save_result, values)
        return result, False

    def cached_result(self, key, ttl):
        with self.db.session() as session:
            cached = session.get(MCPCache, key)
            if cached and min(cached.expires_at, cached.fetched_at + timedelta(seconds=ttl)) > now():
                return cached.response_json
        return None

    def save_result(self, values):
        with self.db.session.begin() as session:
            stmt = insert(MCPCache).values(**values)
            session.execute(stmt.on_conflict_do_update(index_elements=[MCPCache.cache_key], set_=values))
