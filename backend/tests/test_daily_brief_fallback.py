from contextlib import asynccontextmanager
from dataclasses import asdict
from unittest import IsolatedAsyncioTestCase
from unittest.mock import AsyncMock, Mock, patch

from radar_backend.config import Configuration, Settings
from radar_backend.errors import PipelineError
from radar_backend.generation import Evidence, Pipeline
from radar_backend.llm import FixtureModel
from radar_backend.research_store import research_store
from radar_backend.upstream import CachedMCP


CARD = {"card_id": "live-card", "result_nature": "fact", "summary": "该项目于12月9日获得监管受理。"}
WINDOW = {"start": "2026-12-01T00:00:00+08:00", "end": "2026-12-11T00:00:00+08:00"}


class DailyBriefFallbackTests(IsolatedAsyncioTestCase):
    async def run_pipeline(self, cached, live=None, *, saved=None, minimum=1, failure=None):
        settings = Settings(_env_file=None, auth_secret="test-" + "x" * 40,
                            mcp_mode="http", mcp_url="http://example.test/mcp", llm_mode="fixture")
        config = Configuration(settings)
        snapshot = config.snapshot("brief", "监管每日快讯", "regulatory")
        snapshot["skill"]["min_cards"] = minimum
        self.transport_calls = 0
        model = FixtureModel(settings)
        fixture_json = model.json

        async def draft(system, data, schema):
            result = await fixture_json(system, data, schema)
            for section in result["sections"]:
                section["citation_ids"] = [card["card_id"] for card in data["cards"]]
            return result

        model.json = draft

        @asynccontextmanager
        async def transport(_):
            self.transport_calls += 1
            yield Mock()

        store = Mock()
        store.read.return_value = saved
        token = research_store.set(store)
        try:
            with (
                patch.object(Configuration, "effective", return_value=config),
                patch("radar_backend.generation.eligible_cards", return_value=cached) as local,
                patch("radar_backend.generation.CachedMCP") as mcp,
                patch("radar_backend.generation.query", new_callable=AsyncMock) as query,
            ):
                query.return_value = Evidence(cards=live or [], stop_reason="evidence_sufficient")
                query.side_effect = failure
                self.query, self.local, self.mcp, self.store = query, local, mcp, store
                return await Pipeline(settings, None, transport, lambda _: model).run({
                    "kind": "brief", "source": "platform", "preset_key": "regulatory-daily",
                    "prompt": "监管每日快讯", "window": WINDOW, "config": snapshot,
                }, "platform")
        finally:
            research_store.reset(token)

    async def test_empty_cache_fetches_live_and_preserves_requested_window(self):
        result = await self.run_pipeline([], [CARD])
        self.assertEqual(result["citations"][0]["card_id"], "live-card")
        self.assertEqual(self.transport_calls, 1)
        self.assertEqual(self.query.call_args.args[2]["window"], WINDOW)
        self.assertTrue(self.mcp.call_args.kwargs["refresh"])
        self.assertEqual(self.store.write.call_args.args[1]["cards"], [CARD])

    async def test_sufficient_cache_avoids_live_request(self):
        await self.run_pipeline([CARD])
        self.query.assert_not_awaited()
        self.assertEqual(self.transport_calls, 0)

    async def test_partial_cache_still_queries_live(self):
        failure = PipelineError("upstream_unavailable", "上游暂不可用", retryable=True)
        with self.assertRaises(PipelineError) as caught:
            await self.run_pipeline([CARD], minimum=2, failure=failure)
        self.assertIs(caught.exception, failure)
        self.query.assert_awaited_once()

    async def test_empty_checkpoint_is_replaced_with_live_evidence(self):
        await self.run_pipeline([], [CARD], saved=asdict(Evidence(stop_reason="coverage_gap")))
        self.local.assert_not_called()
        self.query.assert_awaited_once()
        self.assertEqual(self.store.write.call_args.args[1]["cards"], [CARD])

    async def test_partial_cache_or_checkpoint_combines_with_live_material(self):
        local_card = {**CARD, "card_id": "local-card"}
        for saved in (None, asdict(Evidence(cards=[local_card]))):
            with self.subTest(checkpoint=bool(saved)):
                result = await self.run_pipeline([local_card], [CARD], saved=saved, minimum=2)
                self.assertEqual({card["card_id"] for card in result["citations"]}, {"local-card", "live-card"})
                self.assertEqual(len(self.store.write.call_args.args[1]["cards"]), 2)

    async def test_new_revision_supersedes_cached_card_including_withdrawal(self):
        from radar_backend.evidence_adapter import publication_blocked

        withdrawn = {**CARD, "is_preview": True}
        self.assertTrue(publication_blocked(withdrawn))
        with self.assertRaises(PipelineError) as caught:
            await self.run_pipeline([CARD], [withdrawn], minimum=2)
        self.assertEqual(caught.exception.code, "evidence_insufficient")
        self.assertEqual(self.store.write.call_args.args[1]["cards"], [withdrawn])

    async def test_sufficient_checkpoint_is_resumed_without_query(self):
        await self.run_pipeline([], saved=asdict(Evidence(cards=[CARD])))
        self.local.assert_not_called()
        self.query.assert_not_awaited()
        self.store.write.assert_not_called()

    async def test_live_empty_result_reports_live_gap_not_sync_requirement(self):
        with self.assertRaises(PipelineError) as caught:
            await self.run_pipeline([])
        self.assertEqual(caught.exception.code, "evidence_insufficient")
        self.assertIn("已实时查询 MCP", str(caught.exception))
        self.assertNotIn("已同步监管事实卡不足", str(caught.exception))
        self.query.assert_awaited_once()

    async def test_connection_failure_is_not_reported_as_missing_evidence(self):
        with self.assertRaises(PipelineError) as caught:
            await self.run_pipeline([], failure=ConnectionError("unreachable"))
        self.assertEqual(caught.exception.code, "mcp_unavailable")
        self.store.write.assert_not_called()


class CacheRefreshTests(IsolatedAsyncioTestCase):
    async def test_refresh_bypasses_read_but_still_saves_new_result(self):
        for refresh in (False, True):
            with self.subTest(refresh=refresh):
                transport = Mock()
                transport.call = AsyncMock(return_value={"status": "normal", "cards": [CARD]})
                settings = Settings(_env_file=None, auth_secret="test-" + "x" * 40)
                mcp = CachedMCP(transport, None, settings, "platform", {"facts_fetch": 300}, refresh=refresh)
                mcp.tools = {"facts_fetch": {"function": {"parameters": {"type": "object"}}}}
                mcp.cached_result = Mock(return_value={"status": "normal", "cards": []})
                mcp.save_result = Mock()
                result, hit = await mcp.call("facts_fetch", {})
                self.assertEqual(hit, not refresh)
                if refresh:
                    mcp.cached_result.assert_not_called()
                    transport.call.assert_awaited_once()
                    self.assertEqual(mcp.save_result.call_args.args[0]["response_json"], result)
                    self.assertEqual(result["cards"], [CARD])
                else:
                    transport.call.assert_not_awaited()
                    mcp.save_result.assert_not_called()
