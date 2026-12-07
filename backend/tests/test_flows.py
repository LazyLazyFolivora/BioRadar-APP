from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta

import pytest
from fastapi import HTTPException
from sqlalchemy import func, select

from radar_backend.errors import PipelineError
from radar_backend.jobs import run_one
from radar_backend.storage import Content, GenerationJob, Topic, now

P = "/api/v1/mobile"


def submit(h, prompt="请跟踪演示项目监管进展", key="brief-1", headers=None):
    response = h.client.post(
        P + "/articles/generate",
        headers={**(headers or h.a), "Idempotency-Key": key},
        json={"prompt": prompt},
    )
    assert response.status_code == 202, response.text
    return response.json()["data"]["job_id"]


def test_empty_auth_and_validation(h):
    assert h.client.get("/health/ready").status_code == 200
    assert h.client.get(P + "/feed").status_code == 401
    response = h.client.get(P + "/pulse", headers=h.a).json()
    assert response["data"]["state"] == "not_initialized"
    assert response["data"]["telemetry_bar"]["monthly_new_acceptances"] is None
    assert h.client.get(P + "/articles/not-a-uuid", headers=h.a).status_code == 422
    assert h.client.post(P + "/articles/generate", headers=h.a, json={"prompt": "a"}).status_code == 422
    assert (
        h.client.post(
            P + "/articles/generate", headers=h.a, json={"prompt": "test", "owner": "bob"}
        ).status_code
        == 422
    )
    assert h.client.get(P + "/feed?cursor=forged", headers=h.a).status_code == 400
    assert h.client.post(P + "/articles/generate", headers=h.a, json={"prompt": "   "}).status_code == 422
    assert (
        h.client.post(
            P + "/articles/generate", headers=h.a, json={"prompt": "test", "as_of_date": "2026-99-99"}
        ).status_code
        == 422
    )


async def test_user_article_full_flow_private_history_and_citations(h):
    job_id = submit(h)
    assert await run_one(h.jobs, h.pipeline, job_id)
    job = h.client.get(P + f"/jobs/{job_id}", headers=h.a).json()["data"]
    assert job["status"] == "succeeded", job
    assert [t["tool"] for t in job["result"]["query"]["trace"]] == [
        "ontology_describe",
        "facts_fetch",
        "evidence_inspect",
    ]
    article_id = job["result_id"]
    article = h.client.get(P + f"/articles/{article_id}", headers=h.a).json()["data"]
    assert article["is_demo"]
    assert "[1]" in article["body"]
    assert article["citations"][0]["card_id"] == "demo-regulator-001"
    assert article["citations"][0]["evidence_version_id"] == "demo-regulatory-v2"
    assert h.client.get(P + f"/articles/{article_id}", headers=h.b).status_code == 404
    assert h.client.get(P + f"/jobs/{job_id}", headers=h.b).status_code == 404
    assert len(h.client.get(P + "/articles/mine", headers=h.a).json()["data"]["items"]) == 1
    assert h.client.get(P + "/articles/mine", headers=h.b).json()["data"]["items"] == []
    assert h.client.get(P + "/feed", headers=h.a).json()["data"]["items"] == []


async def test_idempotency_and_payload_conflict(h):
    first = submit(h)
    assert submit(h) == first
    await run_one(h.jobs, h.pipeline, first)
    assert submit(h) == first
    response = h.client.post(
        P + "/articles/generate",
        headers={**h.a, "Idempotency-Key": "brief-1"},
        json={"prompt": "完全不同的请求"},
    )
    assert response.status_code == 409
    assert submit(h, headers=h.b) != first
    with h.db.session() as session:
        assert session.scalar(select(func.count()).select_from(Content)) == 1


async def test_platform_presets_feed_and_deduplication(h):
    # Explicit auto-publication policy; manual moderation is covered separately.
    for preset in h.topics.config.presets:
        preset.publication_mode = "auto"
    h.topics.import_presets()
    h.topics.import_presets()
    with h.db.session() as session:
        assert session.scalar(select(func.count()).select_from(Topic)) == 1
    assert h.topics.schedule() == []
    jobs = h.topics.schedule(force=True)
    assert jobs == h.topics.schedule(force=True)
    for job in jobs:
        await run_one(h.jobs, h.pipeline, job)
    feed = h.client.get(P + "/feed", headers=h.b).json()["data"]["items"]
    assert len(feed) == 1
    assert feed[0]["source"] == "platform"
    assert h.client.get(P + f"/articles/{feed[0]['id']}", headers=h.b).status_code == 200
    duplicate = h.jobs.submit(
        kind="brief",
        owner=None,
        prompt="重复素材",
        scope={},
        key="different-window",
        preset_key="test",
        publication_mode="auto",
    )
    await run_one(h.jobs, h.pipeline, duplicate.id)
    assert len(h.contents.page("alice").items) == 1


async def test_topic_compile_save_two_runs_and_latest_order(h):
    response = h.client.post(P + "/topics/mcp-compile", headers=h.a, json={"prompt": "跟踪演示项目监管进展"})
    job_id = response.json()["data"]["job_id"]
    assert (
        h.client.post(
            P + "/topics/mcp-create", headers=h.a, json={"recipe_id": job_id, "topic_name": "专题"}
        ).status_code
        == 409
    )
    await run_one(h.jobs, h.pipeline, job_id)
    compiled = h.client.get(P + f"/jobs/{job_id}", headers=h.a).json()["data"]
    assert compiled["result"]["recipe_id"] == job_id
    create = {"recipe_id": job_id, "topic_name": "监管专题"}
    assert h.client.post(P + "/topics/mcp-create", headers=h.b, json=create).status_code == 404
    saved = h.client.post(P + "/topics/mcp-create", headers=h.a, json=create).json()["data"]
    topic_id = saved["topic"]["topic_id"]
    assert not saved["upstream_saved"] and not saved["push_enabled"]
    again = h.client.post(P + "/topics/mcp-create", headers=h.a, json=create).json()["data"]
    assert again["topic"]["topic_id"] == topic_id
    first = h.client.post(P + f"/topics/{topic_id}/runs", headers={**h.a, "Idempotency-Key": "run-1"}).json()[
        "data"
    ]["job_id"]
    second = h.client.post(
        P + f"/topics/{topic_id}/runs", headers={**h.a, "Idempotency-Key": "run-2"}
    ).json()["data"]["job_id"]
    # Newer request completes first. The later finishing older job must not replace latest.
    await run_one(h.jobs, h.pipeline, second)
    await run_one(h.jobs, h.pipeline, first)
    detail = h.client.get(P + f"/topics/{topic_id}", headers=h.a).json()["data"]
    expected = h.client.get(P + f"/jobs/{second}", headers=h.a).json()["data"]["result_id"]
    assert detail["latest_report"]["id"] == expected
    assert len(detail["reports"]["items"]) == 2
    assert h.client.get(P + f"/topics/{topic_id}", headers=h.b).status_code == 404
    assert h.client.get(P + f"/reports/{expected}", headers=h.b).status_code == 404
    assert h.client.get(P + f"/reports/{expected}", headers=h.a).status_code == 200


def test_concurrent_claim_and_expired_lease_fencing(h):
    job_id = submit(h)
    with ThreadPoolExecutor(max_workers=2) as executor:
        claimed = list(executor.map(lambda _: h.jobs.claim(job_id), range(2)))
    assert sum(j is not None for j in claimed) == 1
    old = next(j for j in claimed if j)
    with h.db.session.begin() as session:
        session.get(GenerationJob, job_id).lease_until = now() - timedelta(seconds=1)
    current = h.jobs.claim(job_id)
    assert current.attempt_count == 2 and current.lease_token != old.lease_token
    assert not h.jobs.finish(old, {})
    h.jobs.fail(current, PipelineError("mcp_unavailable", "连接超时", retryable=True))
    with h.db.session() as session:
        job = session.get(GenerationJob, job_id)
        assert job.status == "queued" and job.available_at > now()
    assert h.jobs.claim(job_id) is None


async def test_no_coverage_fails_without_article(h):
    job_id = submit(h, "医保价格降幅多少")
    from contextlib import asynccontextmanager

    from radar_backend.generation import Pipeline
    from radar_backend.upstream import FixtureMCP

    class EmptyMCP(FixtureMCP):
        async def call(self, name, arguments):
            return {"status": "channel_not_covered", "coverage_statement": "医保价格未接入", "cards": []}

    @asynccontextmanager
    async def connection(settings):
        yield EmptyMCP()

    await run_one(h.jobs, Pipeline(h.settings, h.db, transport_factory=connection), job_id)
    job = h.client.get(P + f"/jobs/{job_id}", headers=h.a).json()["data"]
    assert job["status"] == "failed" and job["error_code"] == "evidence_insufficient"
    assert job["result"]["query"]["gaps"]
    with h.db.session() as session:
        assert session.scalar(select(func.count()).select_from(Content)) == 0


async def test_cursor_pages_private_articles_without_duplication(h):
    for i in range(3):
        job_id = submit(h, key=f"article-{i}")
        await run_one(h.jobs, h.pipeline, job_id)
    first = h.contents.page("alice", mine=True, limit=2)
    second = h.contents.page("alice", mine=True, limit=2, cursor=first.next_cursor)
    assert len(first.items) == 2 and len(second.items) == 1
    assert len({i.id for i in first.items + second.items}) == 3
    with pytest.raises(HTTPException):
        h.contents.page("bob", mine=True, cursor=first.next_cursor)


def test_pending_cap_and_retry_exhaustion(h):
    for i in range(5):
        submit(h, key=f"pending-{i}")
    assert (
        h.client.post(P + "/articles/generate", headers=h.a, json={"prompt": "另一个任务"}).status_code == 429
    )
    job = h.jobs.claim()
    with h.db.session.begin() as session:
        row = session.get(GenerationJob, job.id)
        row.attempt_count = 3
        row.lease_until = now() - timedelta(seconds=1)
    assert h.jobs.claim(job.id) is None
    with h.db.session() as session:
        assert session.get(GenerationJob, job.id).error_code == "attempts_exhausted"
