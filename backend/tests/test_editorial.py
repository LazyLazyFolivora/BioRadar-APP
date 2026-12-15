import asyncio
import json
from types import SimpleNamespace
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock

from radar_backend import editorial
from radar_backend.config import Budget
from radar_backend.content_moderation import moderation_report, classify, BLOCK_CATEGORIES
from radar_backend.evidence_adapter import result_excerpt, structured_evidence
from radar_backend.generation import insight_card
from radar_backend.research_memory import ResearchMemory
from radar_backend.schemas import Draft


class EditorialTests(IsolatedAsyncioTestCase):
    def test_search_statistics_alone_are_not_writing_evidence(self):
        raw = {"ontology_envelope": {"status": "ok"}, "rollup_summary": {"total_count": 20}}
        self.assertEqual(structured_evidence("evidence_search", {}, raw), [])
        self.assertTrue(structured_evidence("facts_aggregate", {}, raw))
        raw["rollup_summary"]["total_count"] = 0
        self.assertEqual(structured_evidence("scope_slice", {}, raw), [])

    def test_short_search_summary_excludes_blocked_hits_and_routing_metadata(self):
        raw = {"route_result": {"hits": [{"text": "原文"}, {"text": "受限", "parse_gate_blocked": True}],
                                "summary": {"text": "路由信息"}}}
        self.assertEqual(json.loads(result_excerpt(raw)), {"items": [{"text": "原文"}]})

    def test_retry_cannot_reset_time_or_token_budget(self):
        from radar_backend.job_progress import JobProgress
        progress = JobProgress("id", 2, None)
        previous = {"budget_started_at": 100, "calls": {"model": 23, "mcp": 4},
                    "tokens": {"input": 4500, "output": 500}}
        self.assertEqual(progress.resume_budget(previous, 900, 999), 1)
        self.assertEqual(progress.state["calls"]["model"], 23)
        self.assertEqual(progress.state["tokens"]["input"], 4500)
        self.assertEqual(progress.resume_budget(previous, 900, 1050), 0)
        self.assertEqual(JobProgress("new", 1, None).resume_budget({}, 900, 100), 900)

    def test_default_profiles_and_explicit_limit(self):
        for kind in ("brief", "topic_report", "compile"):
            budget = editorial.limits(Budget(max_seconds=999), editorial.profile(kind))
            self.assertEqual(budget.max_seconds, 999)
            self.assertGreater(budget.max_calls, 0)
            self.assertGreater(budget.no_progress_limit, 0)

    def test_medical_context_does_not_clear_other_hits(self):
        hits = moderation_report("药品登记信息", "", "其他信息")["hits"]
        self.assertEqual({h["level"] for h in hits if h["word"] == "信息"}, {"medical", "review"})
        strict = moderation_report("药品登记信息", "", "", review_medical=True)
        self.assertIn("review", [h["level"] for h in strict["hits"]])
        self.assertEqual(classify("信息", next(iter(BLOCK_CATEGORIES)), "药品信息", 2, 4), "block")

    def test_report_projection_does_not_embed_raw_json(self):
        body = {"items": [{"text": "x"*600000, "phase": "III"}]}
        snippet = result_excerpt(body)
        self.assertLessEqual(len(snippet), 2400)
        self.assertIn("III", snippet)
        card = {"card_id": "x", "summary": "x"*600000, "raw_result": body}
        self.assertLess(editorial.size(editorial.review_material(card, insight_card)), 2000)
        self.assertEqual(len(card["summary"]), 600000)

    def test_nested_search_uses_records_before_rollup(self):
        raw = {"rollup_summary": {"text": "x"*50000, "items": [{"title": "汇总示例"}]},
               "corporate_announcements": {"items": [{"title": "公告", "company": "企业甲",
                                                        "action_date": "2026-12-10", "version_id": "v1"}]}}
        card = {"card_id": "source", "raw_result": raw, "summary": result_excerpt(raw)}
        self.assertIn("企业甲", card["summary"])
        records = insight_card(card)["records"]
        self.assertEqual(records, raw["corporate_announcements"]["items"])

    def test_overlapping_pages(self):
        memory = ResearchMemory(SimpleNamespace(input_limit=4096))
        key = memory.add("例"*1000)
        for offset, expected in [(0, 100), (50, 50), (20, 0)]:
            page = memory.read({"result_id": key, "offset": offset, "length": 100})
            self.assertEqual(memory.track_read(page), expected)
        self.assertNotIn("content", page)
        self.assertEqual(memory.repeated_chars, 150)

    async def test_parallelism_and_deduplication(self):
        active = peak = 0
        async def call(name, args):
            nonlocal active, peak
            active += 1
            peak = max(active, peak)
            await asyncio.sleep(0)
            active -= 1
            return args, False
        batch = [{"function": {"name": "facts_fetch", "arguments": json.dumps({"query": q})}}
                 for q in ("a", "a", "b", "c")]
        result = await editorial.independent_calls(SimpleNamespace(call=call), batch, set(), 4)
        self.assertEqual((peak, len(result)), (2, 3))

    async def test_repair_only_named_section(self):
        section = {"heading":"描述", "nature":"fact", "citation_ids":["x"], "text":"原文。"}
        draft = Draft(title="标题", summary="摘要", sections=[section, section])
        model = SimpleNamespace(json=AsyncMock(return_value={**section, "text":"修订。"}))
        result = await editorial.repair_sections(model, draft, ["第2段修正日期"], [{"card_id":"x"}])
        self.assertEqual([s.text for s in result.sections], ["原文。", "修订。"])
        self.assertIsNone(await editorial.repair_sections(model, draft, ["标题错误"], []))
