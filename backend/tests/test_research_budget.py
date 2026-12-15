import asyncio
import importlib.util
import json
import unittest
from contextlib import asynccontextmanager
from copy import deepcopy
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx

from radar_backend.config import ROOT, Budget, Configuration, Settings
from radar_backend.errors import PipelineError
from radar_backend.evidence_adapter import brief_writing_material
from radar_backend.generation import Evidence, Pipeline, insight_card, query
from radar_backend.jobs import run_one
from radar_backend.llm import FixtureModel, Model
from radar_backend.research_memory import READ_RESULT, ResearchMemory
from radar_backend.research_store import research_store
from radar_backend.schemas import Draft


def settings(**kwargs):
    return Settings(_env_file=None, auth_secret="test-signing-key-" + "x" * 40, llm_tokenize_url="", llm_base_url="https://model.test/v1", llm_model="test", **kwargs)


def call(name, arguments, identity="call"):
    return {
        "role": "assistant",
        "content": None,
        "tool_calls": [
            {
                "id": identity,
                "type": "function",
                "function": {"name": name, "arguments": json.dumps(arguments)},
            }
        ],
    }


class SequenceModel(Model):
    def __init__(self, rounds):
        super().__init__(settings())
        self.rounds = rounds
        self.executed = 0

    async def token_count(self, messages, tools=None):
        return 100, "test"

    async def complete(self, messages, *, tools=None, **kwargs):
        if not tools:
            return {"content": "研究笔记；原文可按编号回查。"}
        if self.executed < self.rounds:
            self.executed += 1
            return call("facts_fetch", {"query": str(self.executed)}, str(self.executed))
        return {"content": '{"stop_reason":"evidence_sufficient","gaps":[]}'}


class MCP:
    def __init__(self, pages=1, empty=False):
        self.settings = settings()
        self.pages, self.empty, self.calls = pages, empty, 0
        self.tools = {
            "facts_fetch": {"function": {"parameters": {"properties": {"cursor": {"type": "string"}}}}}
        }

    async def list_tools(self):
        return [
            {"type": "function", "function": {"name": name, **value["function"]}}
            for name, value in self.tools.items()
        ]

    async def call(self, name, args):
        self.calls += 1
        page = int(args.get("cursor", 0))
        return {
            "status": "normal",
            "cards": []
            if self.empty
            else [
                {
                    "card_id": f"card-{self.calls}-{n}",
                    "result_nature": "fact",
                    "summary": f"材料 {self.calls}-{n}",
                }
                for n in range(2)
            ],
            "next_cursor": str(page + 1) if page + 1 < self.pages else None,
        }, False


def migration():
    spec = importlib.util.spec_from_file_location(
        "budget_migration", ROOT / "migrations/versions/c34d890fa126_research_budget_v2.py"
    )
    value = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(value)
    return value


class BudgetConfigurationTests(unittest.TestCase):
    def test_zero_disables_limits_and_large_operator_limits_are_accepted(self):
        self.assertEqual(
            Budget().model_dump(),
            {"max_calls": 0, "max_seconds": 0, "max_cards": 0, "max_tool_chars": 0, "no_progress_limit": 0},
        )
        large = Budget(
            max_calls=5000, max_seconds=86400, max_cards=5000, max_tool_chars=1000000, no_progress_limit=100
        )
        self.assertEqual(large.max_calls, 5000)
        self.assertEqual(settings(llm_timeout_seconds=10000).llm_timeout_seconds, 10000)
        self.assertEqual(settings(llm_timeout_seconds=0).llm_timeout_seconds, 0)
        self.assertEqual(settings().llm_work_tokens, 0)

    def test_report_shape_does_not_impose_old_section_or_text_caps(self):
        draft = Draft(
            title="研究",
            summary="摘要",
            sections=[
                {
                    "heading": str(i),
                    "text": "详细论证。" * 1100,
                    "nature": "fact",
                    "citation_ids": [str(j) for j in range(35)],
                }
                for i in range(15)
            ],
        )
        self.assertEqual(len(draft.sections), 15)

    def test_defaults_and_legacy_budget_migration_preserve_custom_values(self):
        base = Configuration(settings())
        self.assertEqual(base.policy.topic.max_calls, 0)
        self.assertEqual(base.policy.task_timeout_seconds, 0)
        from radar_backend.runtime_config import default_document

        old = default_document(base)
        old["policy"]["topic"].update(
            max_calls=16, max_seconds=420, max_cards=40, max_tool_chars=24000, no_progress_limit=3
        )
        old["policy"]["brief"]["max_calls"] = 777
        old["policy"]["draft_attempts"] = 2
        old["connections"].update(llm_work_tokens=48000, llm_output_tokens=8192, llm_timeout_seconds=120)
        before = deepcopy(old)
        changed = migration().upgraded_document(old)
        self.assertEqual(changed["policy"]["topic"], Budget().model_dump())
        self.assertEqual(changed["policy"]["brief"]["max_calls"], 777)
        self.assertEqual(changed["policy"]["draft_attempts"], 6)
        self.assertEqual(changed["connections"]["llm_work_tokens"], 0)
        self.assertEqual(changed["connections"]["llm_output_tokens"], 16384)
        self.assertEqual(changed["connections"]["llm_timeout_seconds"], 900)
        self.assertEqual(old, before)
        self.assertEqual(migration().upgraded_document(changed), changed)


class ResearchExecutionTests(unittest.IsolatedAsyncioTestCase):
    async def test_routed_search_retries_empty_then_supplies_text_to_writer_and_review(self):
        from radar_backend.editorial import review_material

        model, mcp = SequenceModel(0), MCP()
        mcp.tools["evidence_search"] = mcp.tools.pop("facts_fetch")
        empty = {"ontology_envelope": {"status": "ok", "result_nature": "fact"},
                 "rollup_summary": {"total_count": 20, "items": [{"title": "统计示例"}]},
                 "route_result": {"hits": []}}
        raw = deepcopy(empty)
        raw["route_result"]["hits"] = [
            {"text": "未开放正文", "parse_gate_blocked": True},
            {"text": "试验甲的入组条件。" + "内容" * 5000, "source": "clinicaltrials",
             "record_id": "r1", "version_id": "v1"},
            {"text": "另一个研究", "source": "pubmed", "version_id": "v2"},
        ]
        mcp.call = AsyncMock(side_effect=[(empty, False), (raw, False)])
        model.complete = AsyncMock(side_effect=[
            call("evidence_search", {"query": "甲"}), call("evidence_search", {"query": "乙"}),
            {"content": '{"stop_reason":"evidence_sufficient"}'},
        ])
        result = await query(model, mcp, {"kind": "topic_report"},
                             Configuration(settings()).skills["basic"], Budget(max_calls=3))
        self.assertEqual(result.trace[0]["card_ids"], [])
        self.assertEqual(len(result.cards), 1)
        card = result.cards[0]
        self.assertEqual(card["raw_result"], raw)
        self.assertIn("试验甲", card["summary"])
        projected = insight_card(card)
        self.assertEqual(projected, review_material(card, insight_card))
        self.assertEqual([row["version_id"] for row in projected["records"]], ["v1", "v2"])
        self.assertIn("试验甲", projected["records"][0]["text"])
        self.assertNotIn("统计示例", str(projected))
        self.assertNotIn("未开放正文", str(projected))
        self.assertLess(len(str(projected)), 4000)

    async def test_scope_slice_first_page_uses_own_cursor_schema(self):
        model, mcp = SequenceModel(0), MCP(pages=2)
        mcp.tools["scope_slice"] = mcp.tools.pop("facts_fetch")
        model.complete = AsyncMock(side_effect=[
            call("scope_slice", {"query": "企业"}), call("scope_slice", {"query": "企业", "cursor": "1"}),
            {"content": '{"stop_reason":"evidence_sufficient","gaps":[]}'},
        ])
        result = await query(model, mcp, {}, Configuration(settings()).skills["basic"], Budget(max_calls=4))
        self.assertEqual(len(result.cards), 4)
        self.assertEqual(result.execution["unread_page_queries"], 0)
        self.assertEqual(result.gaps, [])

    async def test_insight_uses_compact_writing_input_and_separate_citation_and_coverage_reviews(self):
        base = Configuration(settings(llm_mode="openai"))
        model = SequenceModel(0)
        cards = [
            {"card_id": f"card-{index}", "title": f"材料 {index}", "result_nature": "fact",
             "summary": "模拟材料。" * 2200}
            for index in range(28)
        ]
        draft = {"title": "进展观察", "summary": "本期记录已核实的进展。", "sections": [
            {"heading": "进展", "text": "本期记录了一项进展。", "nature": "fact", "citation_ids": ["card-0", "card-2"]},
        ]}
        passed = {"supported": True, "issues": []}
        model.json = AsyncMock(side_effect=[draft, passed, passed])
        archive = SimpleNamespace(read=lambda _: {"cards": cards})
        transport = unittest.mock.Mock()
        token = research_store.set(archive)
        try:
            with patch.object(Configuration, "effective", return_value=base):
                result = await Pipeline(base.settings, None, transport, lambda _: model).run({
                    "kind": "topic_report", "source": "platform", "preset_key": "insight-report-daily-recheck",
                    "prompt": "哪些进展有证据？", "recipe": {"questions": ["发生了什么？"], "config_revision": 1},
                    "config": base.snapshot("topic_report", "哪些进展有证据？", "clinical"),
                }, "platform")
        finally:
            research_store.reset(token)

        transport.assert_not_called()
        writing, checking, coverage = [entry.args[1] for entry in model.json.await_args_list]
        self.assertEqual(len(writing["cards"]), 28)
        self.assertLess(len(json.dumps(writing, ensure_ascii=False)), 30000)
        self.assertEqual([card["card_id"] for card in checking["cards"]], ["card-0", "card-2"])
        self.assertEqual(checking["cards"][0]["summary"], cards[0]["summary"])
        self.assertEqual(len(coverage["material_catalog"]), 28)
        self.assertNotIn("cards", coverage)
        self.assertEqual(coverage["task"]["recipe"]["questions"], ["发生了什么？"])
        self.assertEqual(result["citations"][0]["summary"], cards[0]["summary"])
        self.assertTrue(result["review"]["supported"])

    async def test_paged_answer_stops_when_model_keeps_asking_for_same_page(self):
        model = SequenceModel(0)
        memory = ResearchMemory(model)

        async def read_again(messages, **_):
            identity = json.loads(messages[1]["content"])["input_result_id"]
            return call(READ_RESULT, {"result_id": identity, "offset": 0}, str(model.complete.await_count))

        model.complete = AsyncMock(side_effect=read_again)
        with self.assertRaises(PipelineError) as rejected:
            await memory.answer("复核", {"cards": ["材料"]}, {"type": "object"}, read_limit=3)
        self.assertEqual(rejected.exception.code, "material_read_limit")
        self.assertEqual(model.complete.await_count, 3)

    async def test_v13_brief_keeps_both_clinical_key_points_and_summary(self):
        from radar_backend.card_contract import CARD_V13

        material = brief_writing_material({
            "schema_version": CARD_V13, "key_point": "总生存期 HR 0.75",
            "fact": {"key_point": "客观缓解率 ORR 40%，P=0.02"},
            "summary_zh": "A randomized trial of…",
        })
        self.assertEqual(material["excerpt"], "总生存期 HR 0.75")
        self.assertEqual(material["fact_key_point"], "客观缓解率 ORR 40%，P=0.02")
        self.assertEqual(material["source_summary"], "A randomized trial of…")

    async def test_fixture_model_writes_from_projected_brief_material(self):
        card = brief_writing_material({
            "card_id": "demo-regulatory",
            "result_nature": "fact",
            "summary": "演示项目进入受理阶段。",
            "support_note": "合成监管记录。",
        })
        model = FixtureModel(settings())
        result = await model.json(
            "写一条演示快讯", {"cards": [card], "skill": {"sections": ["监管进展"]}}, Draft.model_json_schema()
        )
        self.assertEqual(result["summary"], "演示项目进入受理阶段。")
        self.assertEqual(result["sections"][0]["citation_ids"], ["demo-regulatory"])

    async def test_weekly_preset_leaves_research_with_evidence_from_old_unbounded_snapshot(self):
        base = Configuration(settings())
        model, mcp = SequenceModel(75), MCP()
        mcp.tools["scope_slice"] = {"function": {"parameters": {"type": "object"}}}
        complete = model.complete

        async def check_tools(messages, *, tools=None, **kwargs):
            if tools:
                self.assertNotIn("scope_slice", {tool["function"]["name"] for tool in tools})
            return await complete(messages, tools=tools, **kwargs)

        model.complete = check_tools
        model.json = AsyncMock(return_value={
            "title": "本周临床进展",
            "summary": "近期试验动态。",
            "sections": [{
                "heading": "临床进展",
                "text": "本期记录了一项临床进展。",
                "nature": "fact",
                "citation_ids": ["card-1-0"],
            }],
        })
        model.json.side_effect = [model.json.return_value, {"supported": True, "issues": []}]

        @asynccontextmanager
        async def transport(_):
            yield mcp

        with (
            patch.object(Configuration, "effective", return_value=base),
            patch("radar_backend.generation.CachedMCP", return_value=mcp),
        ):
            result = await Pipeline(base.settings, None, transport, lambda _: model).run(
                {
                    "kind": "topic_report",
                    "source": "platform",
                    "preset_key": "clinical-weekly",
                    "prompt": "跟踪临床进展",
                    "recipe": {"questions": ["试验阶段是什么？"], "config_revision": 1},
                    "config": base.snapshot("topic_report", "跟踪临床进展", "clinical"),
                },
                "platform",
            )

        self.assertEqual(mcp.calls, 8)
        self.assertEqual(result["query"]["stop_reason"], "call_budget")
        writing_input = model.json.await_args_list[0].args[1]
        self.assertIn("往前 7 天", writing_input["task"]["prompt"])
        self.assertTrue(writing_input["task"]["as_of_date"])
        self.assertEqual(len(writing_input["cards"]), 8)
        self.assertEqual(len(result["query"]["cards"]), 16)
        self.assertTrue(result["review"]["supported"])

    async def test_successful_page_can_be_read_after_later_page_fails(self):
        mcp = MCP()
        mcp.call = AsyncMock(
            side_effect=[
                ({"status": "normal", "notes": "成功页的完整信息", "next_cursor": "next"}, False),
                PipelineError("page_failed", "第二页失败"),
            ]
        )
        model = SequenceModel(0)
        rounds = 0

        async def complete(messages, **kwargs):
            nonlocal rounds
            rounds += 1
            if rounds == 1:
                return call("facts_fetch", {"query": "研究"})
            if rounds == 2:
                page = json.loads(messages[-1]["content"])
                self.assertEqual(page["pagination"]["next_cursor"], "next")
                return call("facts_fetch", {"query": "研究", "cursor": "next"}, "next-page")
            if rounds == 3:
                error = json.loads(messages[-1]["content"])["data"]
                identity = error["successful_page_result_ids"][0]
                return call(READ_RESULT, {"result_id": identity}, "read-page")
            page = json.loads(messages[-1]["content"])
            self.assertIn("成功页的完整信息", page["content"])
            return {"content": '{"stop_reason":"coverage_gap","gaps":[]}'}

        model.complete = complete
        await query(model, mcp, {}, Configuration(settings()).skills["basic"], Budget())
        self.assertEqual(rounds, 4)

    async def test_invalid_read_arguments_and_catalog_do_not_count_as_input_read(self):
        model = SequenceModel(0)
        memory = ResearchMemory(model)
        rounds = 0

        async def complete(messages, **kwargs):
            nonlocal rounds
            rounds += 1
            if rounds <= 2:
                return call(READ_RESULT, [] if rounds == 1 else None)
            if rounds == 3:
                self.assertIn("error", json.loads(messages[-1]["content"]))
                return call(READ_RESULT, {"result_id": "catalog"})
            if rounds == 4:
                return {"content": '{"answer":"premature"}'}
            if rounds == 5:
                self.assertEqual(messages[-1]["role"], "user")
                identity = json.loads(messages[1]["content"])["input_result_id"]
                return call(READ_RESULT, {"result_id": identity})
            return {"content": '{"answer":"read"}'}

        model.complete = complete
        result = await memory.answer("研究", {"facts": "完整材料"}, {"type": "object"})
        self.assertEqual(json.loads(result["content"])["answer"], "read")
        self.assertEqual(rounds, 6)

    async def test_long_pipeline_retains_all_evidence_and_projects_only_citations(self):
        base = Configuration(settings(llm_mode="openai"))
        model, mcp = SequenceModel(75), MCP()
        stages = []

        async def write_or_review(system, data, schema, **options):
            if "material_catalog" in data:
                stages.append("coverage")
                self.assertEqual(len(data["material_catalog"]), 28)
                return {"supported": True, "issues": []}
            self.assertEqual(len(data["cards"]), 15 if "draft" in data else 28)
            if "supported" in schema["properties"]:
                stages.append("review")
                return {"supported": True, "issues": []}
            stages.append("write")
            return {
                "title": "研究报告",
                "summary": "根据所取得的材料展开研究。",
                "sections": [
                    {
                        "heading": f"研究问题 {n}",
                        "text": "材料支持本节讨论的具体研究问题。",
                        "nature": "fact",
                        "citation_ids": [card["card_id"]],
                    }
                    for n, card in enumerate(data["cards"][:15])
                ],
            }

        model.json = write_or_review

        @asynccontextmanager
        async def transport(_):
            yield mcp

        with (
            patch.object(Configuration, "effective", return_value=base),
            patch("radar_backend.generation.CachedMCP", return_value=mcp),
        ):
            result = await Pipeline(base.settings, None, transport, lambda _: model).run(
                {
                    "kind": "topic_report",
                    "source": "custom",
                    "prompt": "复杂研究",
                    "config": {**base.snapshot("topic_report", "复杂研究"),
                               "budget": {"max_calls": 80, "max_cards": 160}},
                },
                "test-user",
            )
        self.assertEqual(stages, ["write", "review", "coverage"])
        self.assertEqual(len(result["query"]["cards"]), 150)
        self.assertEqual(len(result["draft"]["sections"]), 15)
        self.assertTrue(result["review"]["supported"])

    async def test_brief_writer_and_reviewer_get_bounded_material_with_full_citation_snapshot(self):
        base = Configuration(settings(llm_mode="openai"))
        raw = {"items": [{"stage": "accepted", "source_id": str(n)} for n in range(60)], "total_count": 60}
        cards = [
            {"card_id": f"snapshot-{n}", "result_nature": "fact", "record_kind": "mcp_result",
             "summary": "完整来源。" * 30_000, "raw_result": raw}
            for n in range(12)
        ]
        cards.append({"card_id": "direct-source", "result_nature": "fact", "record_kind": "evidence_fragment",
                      "summary": "公开受理记录。"})
        evidence = Evidence(cards=cards, coverage=[{"status": "normal", "coverage": {"raw": "x" * 200_000}}])
        observed = []

        async def write_or_review(system, data, schema):
            self.assertLess(len(json.dumps(data, ensure_ascii=False)), 10_000)
            self.assertEqual(len(data["cards"]), 8)
            self.assertEqual(data["cards"][0]["card_id"], "direct-source")
            self.assertEqual(data["cards"][1]["records_shown"], 4)
            self.assertEqual(data["cards"][1]["records_returned"], 60)
            self.assertEqual(data["coverage"], [{"status": "normal"}])
            observed.append(data["cards"])
            if "supported" in schema["properties"]:
                return {"supported": True, "issues": []}
            return {
                "title": "监管进展快讯", "summary": "受理记录提供了最新阶段信息。",
                "sections": [{"heading": "关键变化", "text": "来源显示申请处于受理阶段。",
                              "nature": "fact", "citation_ids": ["snapshot-0"]}],
            }

        model = SequenceModel(0)
        model.json = write_or_review

        @asynccontextmanager
        async def transport(_):
            yield MCP()

        with (
            patch.object(Configuration, "effective", return_value=base),
            patch("radar_backend.generation.query", AsyncMock(return_value=evidence)),
        ):
            result = await Pipeline(base.settings, None, transport, lambda _: model).run(
                {"kind": "brief", "source": "platform", "prompt": "监管进展",
                 "config": base.snapshot("brief", "监管进展", "regulatory")},
                "platform",
            )
        self.assertEqual(observed[0], observed[1])
        self.assertEqual(result["citations"][0]["raw_result"], raw)
        self.assertEqual(len(result["query"]["cards"]), 13)

    async def test_long_research_exceeds_old_call_and_material_caps(self):
        model, mcp = SequenceModel(75), MCP()
        result = await query(
            model,
            mcp,
            {"kind": "topic_report", "prompt": "复杂研报"},
            Configuration(settings()).skills["basic"],
            Budget(),
        )
        self.assertEqual(mcp.calls, 75)
        self.assertEqual(len(result.cards), 150)
        self.assertEqual(result.stop_reason, "evidence_sufficient")

    async def test_model_can_stop_after_first_page_of_a_large_query(self):
        model, mcp = SequenceModel(0), MCP(pages=1077)

        async def complete(messages, **kwargs):
            if mcp.calls == 0:
                return call("facts_fetch", {"query": "近期研究"})
            page = json.loads(messages[-1]["content"])
            self.assertFalse(page["complete"])
            self.assertEqual(page["pagination"]["next_cursor"], "1")
            return {"content": '{"stop_reason":"evidence_sufficient","gaps":[]}'}

        model.complete = complete
        result = await query(
            model, mcp, {"kind": "topic_report"}, Configuration(settings()).skills["basic"],
            Budget(max_tool_chars=64),
        )
        self.assertEqual(mcp.calls, 1)
        self.assertEqual(len(result.cards), 2)
        self.assertTrue(result.coverage[0]["has_more"])
        self.assertEqual(result.execution["unread_page_queries"], 1)
        self.assertEqual(result.stop_reason, "evidence_sufficient")

    async def test_explicit_continuation_can_reach_every_page_without_fixed_call_caps(self):
        model, mcp = SequenceModel(0), MCP(pages=85)

        async def complete(messages, **kwargs):
            if mcp.calls == 0:
                return call("facts_fetch", {"query": "全量核对"})
            page = json.loads(messages[-1]["content"])
            cursor = page["pagination"].get("next_cursor")
            if cursor:
                self.assertEqual(cursor, str(mcp.calls))
                return call("facts_fetch", {"query": "全量核对", "cursor": cursor}, cursor)
            return {"content": '{"stop_reason":"evidence_sufficient","gaps":[]}'}

        model.complete = complete
        result = await query(
            model, mcp, {"kind": "topic_report"}, Configuration(settings()).skills["basic"], Budget()
        )
        self.assertEqual(mcp.calls, 85)
        self.assertEqual(len(result.cards), 170)
        self.assertEqual(result.execution["tool_calls"], 85)
        self.assertEqual(result.execution["unread_page_queries"], 0)

    async def test_empty_results_do_not_stop_after_three_attempts_by_default(self):
        model, mcp = SequenceModel(8), MCP(empty=True)
        result = await query(model, mcp, {}, Configuration(settings()).skills["basic"], Budget())
        self.assertEqual(mcp.calls, 8)
        self.assertNotEqual(result.stop_reason, "no_progress")

    async def test_operator_call_and_progress_limits_remain_effective(self):
        for budget, reason in (
            (Budget(max_calls=4), "call_budget"),
            (Budget(no_progress_limit=4), "no_progress"),
        ):
            mcp = MCP(empty=True)
            result = await query(
                SequenceModel(20), mcp, {}, Configuration(settings()).skills["basic"], budget
            )
            self.assertEqual(mcp.calls, 4)
            self.assertEqual(result.stop_reason, reason)

    async def test_result_paging_and_search_preserve_every_character(self):
        model = Model(settings(llm_context_window=4096, llm_output_tokens=256))
        memory = ResearchMemory(model)
        original = {"text": "正文内容。" * 10000 + "关键尾部证据", "card_id": "tail-card"}
        presented = json.loads(memory.present(original))
        self.assertFalse(presented["complete"])
        identity, offset, parts = presented["result_id"], 0, []
        while offset is not None:
            page = memory.read({"result_id": identity, "offset": offset})
            parts.append(page["content"])
            offset = page["next_offset"]
        self.assertEqual(json.loads("".join(parts)), original)
        self.assertIn(
            "关键尾部证据", memory.read({"result_id": identity, "query": "关键尾部证据"})["content"]
        )

    async def test_compaction_retains_original_history_and_valid_protocol(self):
        model = Model(settings(llm_context_window=8192, llm_output_tokens=512))
        model.complete = AsyncMock(return_value={"content": "已查多项材料，待补充尾部问题。"})
        memory = ResearchMemory(model)
        messages = [
            {"role": "system", "content": "研究"},
            {"role": "user", "content": "需求"},
            call("facts_fetch", {"query": "研究"}),
            {"role": "tool", "tool_call_id": "call", "content": "资料" * 10000 + "尾部结论"},
        ]
        history = json.dumps(messages[2:], ensure_ascii=False)
        await memory.compact(messages, force=True)
        self.assertEqual(memory.compactions, 1)
        self.assertTrue(await memory.fits(messages))
        state = json.loads(messages[-1]["content"])
        self.assertEqual(memory.items[state["history_result_id"]][1], history)
        self.assertEqual(messages[-1]["role"], "user")
        self.assertGreater(model.complete.await_count, 1)

    async def test_large_writing_input_is_read_from_tail_instead_of_truncated(self):
        model = Model(settings(llm_context_window=8192, llm_output_tokens=512))
        original_count = model.token_count
        seen_tail = []

        async def complete(messages, *, tools=None, **kwargs):
            if not tools:
                return {"content": "记忆"}
            tool_messages = [message for message in messages if message["role"] == "tool"]
            if not tool_messages:
                identity = json.loads(messages[1]["content"])["input_result_id"]
                return call(READ_RESULT, {"result_id": identity, "query": "critical-tail"})
            seen_tail.append(tool_messages[-1]["content"])
            return {"content": '{"answer":"critical-tail"}'}

        model.complete = complete
        model.token_count = original_count
        result = await model.json(
            "回答研究问题",
            {"task": {"prompt": "找尾部"}, "cards": ["x" * 100000 + "critical-tail"]},
            {"type": "object", "properties": {"answer": {"type": "string"}}, "required": ["answer"]},
        )
        self.assertEqual(result["answer"], "critical-tail")
        self.assertIn("critical-tail", seen_tail[0])
        self.assertEqual(model.context_events[-1]["event"], "paged_model_input")

    async def test_output_length_expands_instead_of_failing_at_initial_allowance(self):
        requests = []

        def handler(request):
            requests.append(json.loads(request.content))
            return httpx.Response(
                200,
                json={
                    "choices": [
                        {
                            "finish_reason": "length" if len(requests) == 1 else "stop",
                            "message": {"content": "完成"},
                        }
                    ]
                },
            )

        original_client = httpx.AsyncClient
        with patch(
            "radar_backend.llm.httpx.AsyncClient",
            lambda **kwargs: original_client(transport=httpx.MockTransport(handler), **kwargs),
        ):
            model = Model(settings(llm_context_window=4096, llm_output_tokens=256))
            result = await model.complete([{"role": "user", "content": "test"}])
        self.assertEqual(result["content"], "完成")
        self.assertEqual([r["max_tokens"] for r in requests], [256, 512])
        self.assertEqual(len(model.usage), 2)

    async def test_request_read_timeout_can_be_disabled(self):
        timeouts = []
        original_client = httpx.AsyncClient

        def client(**kwargs):
            timeouts.append(kwargs["timeout"])
            return original_client(
                transport=httpx.MockTransport(
                    lambda request: httpx.Response(
                        200, json={"choices": [{"finish_reason": "stop", "message": {"content": "ok"}}]}
                    )
                ),
                **kwargs,
            )

        with patch("radar_backend.llm.httpx.AsyncClient", client):
            await Model(settings(llm_timeout_seconds=0)).complete([{"role": "user", "content": "test"}])
        self.assertIsNone(timeouts[0].read)
        self.assertEqual(timeouts[0].connect, 30)

    async def test_fallback_token_estimate_is_not_utf8_byte_count(self):
        count, method = await Model(settings()).token_count([{"role": "user", "content": "中" * 1000}])
        self.assertEqual(method, "estimated")
        self.assertLess(count, 2200)

    async def test_worker_total_deadline_defaults_to_profile(self):
        for limit in (0, 18000):
            job = SimpleNamespace(
                id="job",
                attempt_count=1,
                owner_user_id="user",
                input_json={
                    "config": {
                        "policy": {"lease_seconds": 60, "task_timeout_seconds": limit},
                        "budget": {"max_seconds": 1},
                        "model": {"llm_timeout_seconds": 1},
                    }
                },
            )
            jobs = SimpleNamespace(
                claim=lambda _: job, finish=lambda *args: None, renew=lambda _: True,
                record_progress=lambda *args: None,
            )
            pipeline = SimpleNamespace(run=AsyncMock(return_value={}))
            observed, original = [], asyncio.timeout

            def deadline(value):
                observed.append(value)
                return original(value)

            with patch("radar_backend.jobs.asyncio.timeout", deadline):
                self.assertTrue(await run_one(jobs, pipeline))
            self.assertEqual(observed, [limit or 900])


if __name__ == "__main__":
    unittest.main()
