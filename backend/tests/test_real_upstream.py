from copy import deepcopy

import pytest
from sqlalchemy import func, select

from radar_backend.config import Configuration
from radar_backend.errors import PipelineError
from radar_backend.evidence_adapter import coverage, inspected_evidence, structured_evidence
from radar_backend.generation import Evidence, validate_draft
from radar_backend.schemas import Draft
from radar_backend.storage import Content, ContentCitation, UpstreamEvent
from radar_backend.sync import (
    assert_current_materials,
    cursor_state,
    ingest_page,
    sync_once,
    upstream_namespace,
)
from radar_backend.upstream import extract_cards, normalized_status


def inspected(**changes):
    item = {
        "found": True,
        "parse_gate_blocked": False,
        "version_id": "v1",
        "source_id": "clinicaltrials",
        "record_id": "NCT1",
        "excerpt": "Study purpose only.",
    }
    item.update(changes)
    return {
        "ontology_envelope": {
            "status": "ok",
            "result_nature": "fact",
            "as_of": "2026-12-07",
            "guardrail_notice": "不得将试验目的写成疗效结论",
            "coverage_ledger": {"partial_coverage": True},
        },
        "inspected": [item],
    }


def raw_card(seq=1, **changes):
    value = {
        "seq": seq,
        "card_id": "card-1",
        "revision": 1,
        "card_type": "fact_card",
        "schema_version": "bioradar.upstream_card.v1",
        "result_nature": "fact",
        "verify": {"biocheck_status": "verified", "allow_auto_publish": True},
        "citations": [
            {"version_id": "v0", "support_note": "previous_version"},
            {"version_id": "v1", "support_note": "current_version", "proposer": "registry"},
        ],
        "headline_template": "日期变更",
        "confidence_parts": {"fact_verification": {"status": "present"}},
    }
    value.update(changes)
    return value


def page(cards, preview=False, since=0):
    return {
        "ontology_envelope": {"status": "ok"},
        "consumer_id": "test-consumer",
        "mode": "pull",
        "since_seq": since,
        "next_since_seq": cards[-1]["seq"] if cards else since,
        "cards": cards,
        "is_preview": preview,
        "has_more": False,
    }


def test_real_envelope_and_card_mapping_preserve_citations_and_veto():
    payload = inspected()
    assert normalized_status(payload) == "normal"
    assert coverage(payload)["as_of_date"] == "2026-12-07"
    assert coverage(payload)["guardrail_note"]
    raw = raw_card()
    card = extract_cards(page([raw]))[0]
    assert card["evidence_version_id"] == "v1"
    assert card["card_revision"] == "1"
    assert card["citations"] == raw["citations"]
    assert card["confidence_parts"] == raw["confidence_parts"]
    assert card["verification_status"] == "passed"
    raw["verify"]["allow_auto_publish"] = False
    assert extract_cards(page([raw]))[0]["verification_status"] == "pending"
    assert extract_cards(page([raw_card()], preview=True))[0]["is_preview"] is True
    legacy = {"card_id": "legacy", "result_nature": "fact", "verification_status": "verified"}
    assert extract_cards({"is_preview": True, "cards": [legacy]})[0]["is_preview"] is True


def test_structured_mcp_result_is_citable_without_verification_or_single_version(h):
    payload = {
        "ontology_envelope": {"status": "ok", "result_nature": "fact", "as_of": "2026-12-07"},
        "items": [{"found": True, "profile": {"phase": "PHASE2", "status": "RECRUITING"}}],
    }
    cards = structured_evidence("facts_fetch", {"subject_ids": ["trial:1"]}, payload)
    assert len(cards) == 1 and cards[0]["record_kind"] == "mcp_result"
    assert cards[0]["raw_result"] == payload and cards[0]["upstream_card_id"] is None
    assert cards[0]["verification_status"] == "provided_by_upstream"
    assert cards[0]["evidence_version_id"] is None
    draft = Draft(
        title="登记状态",
        summary="MCP 返回登记状态为招募中",
        sections=[
            {
                "heading": "研究状态",
                "text": "MCP 返回登记状态为招募中。",
                "nature": "fact",
                "citation_ids": [cards[0]["card_id"]],
            }
        ],
    )
    assert validate_draft(
        draft,
        Evidence(cards=cards),
        Configuration(h.settings).skills["basic"],
        platform=True,
        require_verified=True,
    )  # Old config cannot restore the removed gate.
    payload["items"] = [{"found": False}]
    assert structured_evidence("facts_fetch", {}, payload) == []
    assert structured_evidence("entity_resolve", {}, payload) == []


@pytest.mark.parametrize("nature,expected", [("judgment", "judgment"), ("lead", "clue"), ("unknown", "clue")])
def test_original_nature_never_promotes_judgment_or_unknown(nature, expected):
    payload = inspected()
    payload["ontology_envelope"]["result_nature"] = nature
    assert inspected_evidence(payload)[0]["result_nature"] == expected


@pytest.mark.parametrize(
    "change",
    [
        {"parse_gate_blocked": True},
        {"found": False},
        {"version_id": ""},
        {"excerpt": ""},
        {"record_id": None},
    ],
)
def test_only_readable_versioned_originals_become_pending_evidence(change):
    assert inspected_evidence(inspected(**change)) == []
    card = inspected_evidence(inspected())[0]
    assert card["record_kind"] == "evidence_fragment"
    assert card["upstream_card_id"] is None
    assert card["verification_status"] == "pending"
    assert inspected_evidence(inspected())[0]["card_id"] == card["card_id"]
    assert inspected_evidence({"status": "ok", "text": "anything", "version_id": "v1"}) == []


@pytest.mark.parametrize("preview,veto", [(True, False), (False, True)])
def test_preview_and_explicit_veto_cannot_publish_even_when_verification_disabled(h, preview, veto):
    card = extract_cards(page([raw_card()], preview=preview))[0]
    if veto:
        card["verify"]["allow_auto_publish"] = False
    draft = Draft(
        title="测试",
        summary="测试",
        sections=[{"heading": "变化", "text": "测试", "nature": "fact", "citation_ids": [card["card_id"]]}],
    )
    for platform in (True, False):
        with pytest.raises(PipelineError, match="不能发布"):
            validate_draft(
                draft,
                Evidence(cards=[card]),
                Configuration(h.settings).skills["basic"],
                platform=platform,
                require_verified=False,
            )


@pytest.mark.parametrize("engine", ["biocheck", "mechevidence"])
async def test_query_model_cannot_call_verification_services(h, engine):
    import json

    from radar_backend.config import Budget
    from radar_backend.generation import query
    from radar_backend.upstream import CachedMCP, FixtureMCP

    class Transport(FixtureMCP):
        async def list_tools(self):
            return await super().list_tools() + [
                {
                    "type": "function",
                    "function": {
                        "name": "verify_run",
                        "description": "核验",
                        "parameters": {
                            "type": "object",
                            "properties": {
                                "engine": {"type": "string", "enum": ["biocheck", "mechevidence"]}
                            },
                        },
                    },
                }
            ]

        async def call(self, name, arguments):
            raise AssertionError("Model-authored BioCheck must never reach upstream")

    class Model:
        async def complete(self, messages, tools):
            assert all(t["function"]["name"] != "verify_run" for t in tools)
            return {
                "tool_calls": [
                    {
                        "id": "x",
                        "function": {
                            "name": "verify_run",
                            "arguments": json.dumps({"engine": engine, "materials": [{"text": "invented"}]}),
                        },
                    }
                ]
            }

    result = await query(
        Model(),
        CachedMCP(Transport(), h.db, h.settings, "alice", {}),
        {"prompt": "test"},
        Configuration(h.settings).skills["basic"],
        Budget(max_calls=2, max_seconds=10, no_progress_limit=1),
    )
    assert result.cards == [] and result.trace[0]["status"] == "tool_error"


async def test_preview_replay_is_idempotent_and_never_acked(h):
    class Preview:
        async def call(self, name, args):
            assert args["mode"] == "pull"
            assert args["since_seq"] == 0
            return page([raw_card()], preview=True)

    for expected in (1, 0):
        result = await sync_once(h.db, h.settings, Preview(), "test-consumer")
        assert result["inserted"] == expected
        assert result["acked_seq"] == result["committed_seq"] == 0
    with h.db.session() as session:
        assert session.scalar(select(func.count()).select_from(UpstreamEvent)) == 1


async def test_transport_refuses_verification_even_without_agent():
    from radar_backend.upstream import HTTPMCP

    class Session:
        async def call_tool(self, *args):
            raise AssertionError("No verification request may leave the backend")

    with pytest.raises(PipelineError, match="不调用外部核验"):
        await HTTPMCP(Session()).call("verify_run", {"engine": "biocheck"})


async def test_platform_does_not_verify_pending_originals_automatically(h):
    from contextlib import asynccontextmanager

    from radar_backend.generation import Pipeline
    from radar_backend.upstream import FixtureMCP

    called = []

    class Transport(FixtureMCP):
        async def call(self, name, arguments):
            called.append(name)
            assert name != "verify_run"
            if name == "evidence_inspect":
                return inspected()
            return await super().call(name, arguments)

    @asynccontextmanager
    async def transport(settings):
        yield Transport()

    job = h.jobs.submit(kind="brief", owner=None, prompt="监管进展", scope={}, key="no-external-verifier")
    result = await Pipeline(h.settings, h.db, transport_factory=transport).run(job.input_json, "platform")
    assert result["draft"] and result["citations"][0]["verification_status"] == "pending"
    assert "evidence_inspect" in called and "verify_run" not in called


async def test_live_ack_happens_after_commit_and_recovers_after_disconnect(h):
    namespace = upstream_namespace(h.settings)

    class Live:
        calls = []
        fail = True

        async def call(self, name, args):
            self.calls.append(args["mode"])
            if args["mode"] == "ack":
                assert cursor_state(h.db, namespace, "test-consumer")[0] == 1
                if self.fail:
                    self.fail = False
                    raise PipelineError("connection_lost", "断线")
                return {"status": "ok", "consumer_id": "test-consumer", "mode": "ack", "acked_seq": 1}
            return page([raw_card()]) if args["since_seq"] == 0 else page([], since=1)

    live = Live()
    with pytest.raises(PipelineError):
        await sync_once(h.db, h.settings, live, "test-consumer")
    assert cursor_state(h.db, namespace, "test-consumer") == (1, 0)
    await sync_once(h.db, h.settings, live, "test-consumer")
    assert cursor_state(h.db, namespace, "test-consumer") == (1, 1)
    assert live.calls == ["pull", "ack", "ack", "pull"]


@pytest.mark.parametrize("mutation", ["cursor", "order", "notice", "schema"])
def test_bad_page_never_advances_cursor(h, mutation):
    namespace = upstream_namespace(h.settings)
    payload = page([raw_card()])
    if mutation == "cursor":
        payload["next_since_seq"] = 9
    if mutation == "order":
        payload["cards"].append(deepcopy(payload["cards"][0]))
    if mutation == "notice":
        payload["cards"][0]["card_type"] = "update_notice_card"
    if mutation == "schema":
        payload["cards"][0]["schema_version"] = "future.v2"
    with pytest.raises(PipelineError):
        ingest_page(h.db, namespace, "test-consumer", 0, payload)
    assert cursor_state(h.db, namespace, "test-consumer") == (0, 0)


@pytest.mark.parametrize("first_is_revision", [False, True])
async def test_notice_withdraws_referenced_content_and_blocks_stale_finish(h, first_is_revision):
    from radar_backend.jobs import run_one

    namespace = upstream_namespace(h.settings)
    job = h.jobs.submit(kind="brief", owner="alice", prompt="监管进展", scope={}, key="sync-withdraw")
    await run_one(h.jobs, h.pipeline, job.id)
    with h.db.session.begin() as session:
        row = session.scalar(select(ContentCitation))
        content_id = row.content_id
        row.upstream_card_id = "card-1"
        card = {
            **row.snapshot_json,
            "card_id": "card-1",
            "card_revision": "1",
            "upstream_namespace": namespace,
        }
        row.snapshot_json = card
    if first_is_revision:
        result = ingest_page(h.db, namespace, "test-consumer", 0, page([raw_card(revision=2)]))
    else:
        ingest_page(h.db, namespace, "test-consumer", 0, page([raw_card()]))
        notice = raw_card(2, card_type="update_notice_card", card_id="notice-2", original_card_id="card-1")
        result = ingest_page(h.db, namespace, "test-consumer", 1, page([notice], since=1))
    assert result["invalidated"] == 1
    with h.db.session() as session:
        assert session.get(Content, content_id).status == "withdrawn"
    with h.db.session.begin() as session:
        with pytest.raises(PipelineError, match="已更正或撤回"):
            assert_current_materials(session, [card])
    withdrawn = h.client.get(f"/api/v1/mobile/articles/{content_id}", headers=h.a)
    assert withdrawn.status_code == 200
    assert withdrawn.json()["data"]["withdrawn"]
    assert withdrawn.json()["data"]["revision"] == 2
