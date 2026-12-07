import pytest

from radar_backend.config import Budget, Configuration, Settings
from radar_backend.errors import PipelineError
from radar_backend.generation import Evidence, query, validate_draft
from radar_backend.llm import FixtureModel
from radar_backend.schemas import Draft
from radar_backend.upstream import CachedMCP, FixtureMCP, extract_cards


async def test_cache_scoped_by_identity_and_no_error_caching(h):
    class Counted(FixtureMCP):
        calls = 0

        async def call(self, name, arguments):
            self.calls += 1
            return await super().call(name, arguments)

    transport = Counted()
    cache = CachedMCP(transport, h.db, h.settings, "alice", {"facts_fetch": 600})
    await cache.list_tools()
    assert not (await cache.call("facts_fetch", {"query": "测试"}))[1]
    assert (await cache.call("facts_fetch", {"query": "测试"}))[1]
    other = CachedMCP(transport, h.db, h.settings, "bob", {"facts_fetch": 600})
    await other.list_tools()
    assert not (await other.call("facts_fetch", {"query": "测试"}))[1]
    assert transport.calls == 2
    for _ in range(2):
        assert not (await cache.call("facts_fetch", {"query": "医保价格"}))[1]
    assert transport.calls == 4
    with pytest.raises(PipelineError, match="不允许"):
        await cache.call("action_execute", {})
    with pytest.raises(PipelineError):
        await cache.call("facts_fetch", {"unexpected": 1})


async def test_query_stops_and_preserves_trace(h):
    cache = CachedMCP(FixtureMCP(), h.db, h.settings, "alice", {})
    skill = Configuration(h.settings).select_skill("监管")
    evidence = await query(
        FixtureModel(h.settings), cache, {"prompt": "监管进展"}, skill, Budget(max_calls=8, max_seconds=10)
    )
    assert evidence.stop_reason == "evidence_sufficient"
    assert len(evidence.cards) == 2
    assert evidence.cards[0]["result_nature"] == "clue"
    assert evidence.cards[1]["verification_status"] == "passed"
    limited = await query(
        FixtureModel(h.settings), cache, {"prompt": "监管进展"}, skill, Budget(max_calls=1, max_seconds=10)
    )
    assert limited.stop_reason == "call_budget" and len(limited.trace) == 1


async def test_repeated_query_stops(h):
    class Repeated(FixtureModel):
        async def complete(self, *args, **kwargs):
            return {
                "role": "assistant",
                "content": None,
                "tool_calls": [
                    {
                        "id": "repeat",
                        "type": "function",
                        "function": {"name": "facts_fetch", "arguments": '{"query":"重复"}'},
                    }
                ],
            }

    cache = CachedMCP(FixtureMCP(), h.db, h.settings, "alice", {})
    skill = Configuration(h.settings).select_skill("监管")
    result = await query(
        Repeated(h.settings),
        cache,
        {"prompt": "测试"},
        skill,
        Budget(max_calls=10, max_seconds=10, no_progress_limit=2),
    )
    assert result.stop_reason == "no_progress"
    assert len(result.trace) == 3


async def test_citation_and_nature_publication_guards(h):
    cards = extract_cards(await FixtureMCP().call("facts_fetch", {}))
    evidence = Evidence(cards=cards)
    skill = Configuration(h.settings).skills["basic"]
    draft = Draft(
        title="测试",
        summary="测试",
        sections=[
            {"heading": "进展", "text": "企业披露", "nature": "clue", "citation_ids": [cards[0]["card_id"]]}
        ],
    )
    assert validate_draft(draft, evidence, skill, platform=False, require_verified=True)
    assert validate_draft(draft, evidence, skill, platform=True, require_verified=True)
    draft.sections[0].nature = "fact"
    with pytest.raises(PipelineError) as error:
        validate_draft(draft, evidence, skill, platform=False, require_verified=True)
    assert error.value.code == "nature_escalation"
    draft.sections[0].citation_ids = ["invented-card"]
    with pytest.raises(PipelineError) as error:
        validate_draft(draft, evidence, skill, platform=False, require_verified=True)
    assert error.value.code == "citation_invalid"


def test_unknown_payload_never_turns_into_card():
    assert extract_cards({"status": "ok", "data": {"text": "LLM编造的事实", "id": "some-id"}}) == []


def test_postgres_and_production_guards():
    with pytest.raises(ValueError):
        Settings(database_url="sqlite:///local.db", auth_secret="x" * 40)
    with pytest.raises(ValueError):
        Settings(environment="production", auth_secret="x" * 40, mcp_mode="fixture")
    with pytest.raises(ValueError):
        Settings(auth_secret="x" * 40, llm_work_tokens=1000, llm_output_tokens=8192)


async def test_deterministic_validation_repairs_without_weakening_evidence(h):
    from radar_backend.generation import Pipeline

    class BadFirstDraft(FixtureModel):
        writes = 0

        async def json(self, system, data, schema):
            value = await super().json(system, data, schema)
            self.writes += 1
            if self.writes == 1:
                value["sections"][0]["nature"] = "fact"
                value["sections"][0]["citation_ids"] = ["demo-company-001"]
            else:
                assert "revision_request" in data
            return value

    job = h.jobs.submit(kind="brief", owner="alice", prompt="监管进展", scope={}, key="repair")
    pipeline = Pipeline(h.settings, h.db, model_factory=BadFirstDraft)
    result = await pipeline.run(job.input_json, "alice")
    assert len(result["draft_revisions"]) == 1
    assert result["draft_revisions"][0]["review"]["validator"] == "nature_escalation"
    assert result["citations"][0]["result_nature"] == "fact"


async def test_repair_exhaustion_does_not_publish(h):
    from sqlalchemy import func, select

    from radar_backend.generation import Pipeline
    from radar_backend.jobs import run_one
    from radar_backend.storage import Content, GenerationJob

    class AlwaysBad(FixtureModel):
        async def json(self, system, data, schema):
            value = await super().json(system, data, schema)
            value["sections"][0]["citation_ids"] = ["not-a-real-card"]
            return value

    job = h.jobs.submit(kind="brief", owner="alice", prompt="监管进展", scope={}, key="bad")
    await run_one(h.jobs, Pipeline(h.settings, h.db, model_factory=AlwaysBad), job.id)
    with h.db.session() as session:
        stored = session.get(GenerationJob, job.id)
        assert stored.status == "failed" and stored.error_code == "draft_unsupported"
        assert len(stored.result_json["draft_revisions"]) == 2
        assert session.scalar(select(func.count()).select_from(Content)) == 0


async def test_incomplete_sentence_is_rewritten_even_when_model_review_would_pass(h):
    from radar_backend.generation import Pipeline

    class IncompleteFirst(FixtureModel):
        writes = 0

        async def json(self, system, data, schema):
            draft = await super().json(system, data, schema)
            self.writes += 1
            if self.writes == 1:
                draft["sections"][0]["text"] = "登记显示当前阶段为"
            return draft

    job = h.jobs.submit(kind="brief", owner=None, prompt="监管进展", scope={}, key="complete-sentences")
    result = await Pipeline(h.settings, h.db, model_factory=IncompleteFirst).run(job.input_json, "platform")
    assert result["draft_revisions"][0]["review"]["validator"] == "draft_incomplete"
    assert not result["draft"]["sections"][0]["text"].endswith("为")


def test_unfinished_tail_cleanup_preserves_complete_sentences():
    from radar_backend.generation import remove_unfinished_tail

    draft = Draft(
        title="研究计划",
        summary="登记摘要",
        sections=[
            {
                "heading": "研究方案",
                "text": "计划招募30人。当前状态为",
                "nature": "fact",
                "citation_ids": ["source"],
            }
        ],
    )
    changes = remove_unfinished_tail(draft)
    assert draft.sections[0].text == "计划招募30人。"
    assert changes == [{"heading": "研究方案", "removed_unfinished_tail": "当前状态为"}]
    assert draft.sections[0].citation_ids == ["source"]


@pytest.mark.parametrize("ending", ["主要终点为患者的社会行为", "研究关注该项目的作为"])
def test_cleanup_never_discards_ambiguous_complete_sentence(ending):
    from radar_backend.generation import remove_unfinished_tail

    text = "该试验仍在进行。" + ending
    draft = Draft(
        title="研究",
        summary="摘要",
        sections=[
            {
                "heading": "终点",
                "text": text,
                "nature": "fact",
                "citation_ids": ["source"],
            }
        ],
    )
    assert remove_unfinished_tail(draft) == []
    assert draft.sections[0].text == text


async def test_editorial_review_sees_uncited_material_and_can_request_completion(h):
    from radar_backend.generation import Pipeline

    class EditorialModel(FixtureModel):
        writes = 0

        async def json(self, system, data, schema):
            if "supported" in schema["properties"]:
                assert data["task"]["prompt"] == "介绍监管进展及企业披露"
                available = {c["card_id"] for c in data["cards"]}
                assert available == {"demo-company-001", "demo-regulator-001"}
                complete = available <= set(data["cited_card_ids"])
                return {"supported": complete, "issues": [] if complete else ["补充已取得的企业披露材料。"]}
            self.writes += 1
            draft = await super().json(system, data, schema)
            if self.writes > 1:
                card = next(c for c in data["cards"] if c["card_id"] == "demo-company-001")
                draft["sections"].append(
                    {
                        "heading": "企业披露",
                        "text": card["summary"],
                        "nature": "clue",
                        "citation_ids": [card["card_id"]],
                    }
                )
            return draft

    job = h.jobs.submit(
        kind="brief", owner="alice", prompt="介绍监管进展及企业披露", scope={}, key="editorial-completion"
    )
    job.input_json["config"]["model"]["llm_mode"] = "openai"
    result = await Pipeline(h.settings, h.db, model_factory=EditorialModel).run(job.input_json, "alice")
    assert result["review"]["supported"]
    assert result["draft_revisions"][0]["review"]["issues"] == ["补充已取得的企业披露材料。"]


async def test_reader_metadata_leak_is_rewritten(h):
    from radar_backend.generation import Pipeline

    class LeakyFirst(FixtureModel):
        writes = 0

        async def json(self, system, data, schema):
            draft = await super().json(system, data, schema)
            self.writes += 1
            if self.writes == 1:
                draft["sections"][0]["text"] = "has_results 为 false。"
            return draft

    job = h.jobs.submit(kind="brief", owner="alice", prompt="监管进展", scope={}, key="readable-language")
    result = await Pipeline(h.settings, h.db, model_factory=LeakyFirst).run(job.input_json, "alice")
    assert result["draft_revisions"][0]["review"]["validator"] == "draft_not_editorial"
    assert "has_results" not in str(result["draft"])


async def test_article_queries_request_available_detailed_format(h):
    called = []

    class DetailedTransport(FixtureMCP):
        async def list_tools(self):
            tools = await super().list_tools()
            for tool in tools:
                if tool["function"]["name"] == "facts_fetch":
                    tool["function"]["parameters"]["properties"]["response_format"] = {
                        "type": "string",
                        "enum": ["concise", "detailed"],
                    }
            return tools

        async def call(self, name, arguments):
            called.append((name, arguments))
            return await super().call(name, arguments)

    cache = CachedMCP(DetailedTransport(), h.db, h.settings, "alice", {})
    evidence = await query(
        FixtureModel(h.settings),
        cache,
        {"kind": "topic_report", "prompt": "监管进展"},
        Configuration(h.settings).skills["basic"],
        Budget(max_calls=6, max_seconds=10),
    )
    args = next(args for name, args in called if name == "facts_fetch")
    assert args["response_format"] == "detailed"
    assert next(t for t in evidence.trace if t["tool"] == "facts_fetch")["arguments"] == args
