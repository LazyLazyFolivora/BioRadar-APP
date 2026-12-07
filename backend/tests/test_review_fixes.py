import asyncio
import contextlib
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import timedelta
from types import SimpleNamespace

import pytest
from sqlalchemy import delete, func, select, text
from sqlalchemy.exc import OperationalError

from radar_backend.cli import supervise_worker, worker
from radar_backend.jobs import run_one
from radar_backend.runtime_config import ConfigUpdate, RuntimeConfigService
from radar_backend.storage import Administrator, Content, GenerationJob, MCPCache, Topic, WorkerHeartbeat, now
from radar_backend.upstream import CachedMCP, FixtureMCP
from radar_backend.workers import HEARTBEAT_STALE_SECONDS, WorkerHealth


class CountingMCP(FixtureMCP):
    def __init__(self):
        self.calls = 0

    async def call(self, name, arguments):
        self.calls += 1
        return {**await super().call(name, arguments), "probe_version": self.calls}


@pytest.mark.parametrize("new_ttl,age", [(0, 0), (1, 60), (3600, 0)])
async def test_cache_uses_current_ttl(h, new_ttl, age):
    transport = CountingMCP()
    old = CachedMCP(transport, h.db, h.settings, "review", {"facts_fetch": 3600})
    await old.list_tools()
    await old.call("facts_fetch", {"query": "review"})
    with h.db.session.begin() as session:
        row = session.scalar(select(MCPCache))
        row.fetched_at = now() - timedelta(seconds=age)
    current = CachedMCP(transport, h.db, h.settings, "review", {"facts_fetch": new_ttl})
    await current.list_tools()
    payload, cached = await current.call("facts_fetch", {"query": "review"})
    expected_hit = new_ttl > 0 and age < new_ttl
    assert cached == expected_hit
    assert transport.calls == (1 if expected_hit else 2)
    assert payload["probe_version"] == transport.calls
    if new_ttl == 0:
        await current.call("facts_fetch", {"query": "review"})
        assert transport.calls == 3


def custom_topic(h):
    configs = RuntimeConfigService(h.db, h.jobs.config)
    state = configs.get()
    state["document"]["skills"].append(
        {**state["document"]["skills"][0], "id": "special_method", "sections": ["SPECIAL"]}
    )
    state["document"]["presets"][1]["skill_id"] = "special_method"
    configs.save(ConfigUpdate(expected_revision=state["revision"], document=state["document"]), "test")
    with h.db.session() as session:
        return session.scalar(select(Topic).where(Topic.preset_key == "clinical-weekly"))


def test_app_run_preserves_explicit_topic_skill(h):
    topic = custom_topic(h)
    job = h.topics.run(topic.id, "alice", "explicit-skill")
    assert job.input_json["recipe"]["skill_id"] == "special_method"
    assert job.input_json["config"]["skill"]["id"] == "special_method"


def test_removed_explicit_skill_fails_without_fallback(h):
    with h.db.session.begin() as session:
        topic = Topic(
            source="user",
            owner_user_id="alice",
            title="历史专题",
            prompt="监管变化",
            recipe_json={"skill_id": "removed"},
        )
        session.add(topic)
        session.flush()
        topic_id = topic.id
    response = h.client.post(f"/api/v1/mobile/topics/{topic_id}/runs", headers=h.a)
    assert response.status_code == 409
    assert "Skill" in response.json()["message"]
    with h.db.session() as session:
        assert session.scalar(select(func.count()).select_from(GenerationJob)) == 0


@pytest.mark.parametrize("entry", ["scheduler", "admin", "app"])
def test_configuration_update_cannot_split_task_snapshot(h, passwords, monkeypatch, entry):
    topic = custom_topic(h)
    config_service = RuntimeConfigService(h.db, h.jobs.config)
    state = config_service.get()
    state["document"]["presets"][1]["prompt"] = "分析企业授权条款及付款条件"
    state["document"]["presets"][1]["skill_id"] = "disclosure"
    update = ConfigUpdate(expected_revision=state["revision"], document=state["document"])
    headers = None
    if entry == "admin":
        with h.db.session.begin() as session:
            session.add(Administrator(username="review", password_hash=passwords))
        response = h.client.post(
            "/api/v1/admin/auth/login", json={"username": "review", "password": "test-password"}
        )
        headers = {
            "Authorization": "Bearer " + response.json()["data"]["access_token"],
            "Idempotency-Key": "concurrent-admin",
        }
    config = h.client.app.state.config if entry == "admin" else h.jobs.config
    original = config.effective
    read = threading.Event()
    release = threading.Event()
    paused = False

    def pause_after_config(db, *, session=None):
        nonlocal paused
        snapshot = original(db, session=session)
        if not paused:
            paused = True
            read.set()
            assert release.wait(8), "test did not release the reader"
        return snapshot

    monkeypatch.setattr(config, "effective", pause_after_config)

    def submit():
        if entry == "scheduler":
            ids = h.topics.schedule(force=True)
            with h.db.session() as session:
                return next(
                    j for j in (session.get(GenerationJob, i) for i in ids) if j.kind == "topic_report"
                )
        if entry == "app":
            return h.topics.run(topic.id, "alice", "concurrent-app")
        response = h.client.post("/api/v1/admin/presets/clinical-weekly/runs", headers=headers)
        assert response.status_code == 202, response.text
        with h.db.session() as session:
            return session.get(GenerationJob, response.json()["data"]["job_id"])

    with ThreadPoolExecutor(max_workers=2) as pool:
        task = pool.submit(submit)
        try:
            assert read.wait(5)
            saved = pool.submit(config_service.save, update, "concurrent-writer")
            # Observe actual PostgreSQL lock contention, not a timing-only assumption.
            deadline = time.monotonic() + 5
            blocked = False
            while time.monotonic() < deadline:
                with h.db.session() as session:
                    blocked = session.scalar(
                        text(
                            "SELECT EXISTS (SELECT 1 FROM pg_locks WHERE locktype='advisory' "
                            "AND objid=48131620 AND mode='ExclusiveLock' AND NOT granted)"
                        )
                    )
                if blocked or saved.done():
                    break
                time.sleep(0.01)
            assert blocked and not saved.done(), "writer must wait for task snapshot submission"
        finally:
            release.set()
        job = task.result(timeout=5)
        saved.result(timeout=5)
    assert job.input_json["config"]["skill"]["id"] == "special_method"
    assert job.input_json["recipe"]["skill_id"] == "special_method"
    assert job.input_json["prompt"] == job.input_json["recipe"]["objective"]
    next_job = h.topics.run(topic.id, "alice", "after-save")
    assert next_job.input_json["config"]["skill"]["id"] == "disclosure"
    assert next_job.input_json["prompt"] == next_job.input_json["recipe"]["objective"]
    if entry == "scheduler":
        ids = h.topics.schedule(force=True)
        assert ids == h.topics.schedule(force=True)
        with h.db.session() as session:
            reports = session.scalars(
                select(GenerationJob).where(
                    GenerationJob.kind == "topic_report", GenerationJob.owner_user_id.is_(None)
                )
            ).all()
        assert len(reports) == 2  # Exactly one coherent task per actual rule version.


def database_outage():
    return OperationalError("review transient failure", {}, RuntimeError("temporary outage"))


async def wait_until(predicate, timeout=8):
    async with asyncio.timeout(timeout):
        while not predicate():
            await asyncio.sleep(0.02)


@pytest.mark.parametrize("phase", ["schedule", "claim", "idle_config"])
async def test_worker_recovers_and_consumes_after_transient_database_error(h, monkeypatch, phase):
    target, name = {
        "schedule": (h.topics, "schedule"),
        "claim": (h.jobs, "claim"),
        "idle_config": (h.jobs.config, "effective"),
    }[phase]
    original = getattr(target, name)
    failed = threading.Event()

    def fail_once(*args, **kwargs):
        if not failed.is_set():
            failed.set()
            raise database_outage()
        return original(*args, **kwargs)

    monkeypatch.setattr(target, name, fail_once)
    consumer = asyncio.create_task(
        worker(h.jobs, h.pipeline, h.topics, once=False, schedule=phase == "schedule")
    )
    try:
        await wait_until(failed.is_set)
        job = h.jobs.submit(kind="brief", owner="alice", prompt="监管变化", scope={}, key="recovery")

        def succeeded():
            with h.db.session() as session:
                return session.get(GenerationJob, job.id).status == "succeeded"

        await wait_until(succeeded)
        assert not consumer.done()
    finally:
        consumer.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await consumer


async def test_database_failure_during_commit_keeps_lease_recoverable(h, monkeypatch):
    job = h.jobs.submit(kind="brief", owner="alice", prompt="监管变化", scope={}, key="commit-outage")
    original = h.jobs.finish

    def unavailable(*args):
        raise database_outage()

    monkeypatch.setattr(h.jobs, "finish", unavailable)
    with pytest.raises(OperationalError):
        await run_one(h.jobs, h.pipeline, job.id)
    with h.db.session.begin() as session:
        row = session.get(GenerationJob, job.id)
        assert row.status == "running" and row.error_code is None
        row.lease_until = now() - timedelta(seconds=1)
    monkeypatch.setattr(h.jobs, "finish", original)
    assert await run_one(h.jobs, h.pipeline, job.id)
    with h.db.session() as session:
        row = session.get(GenerationJob, job.id)
        assert row.status == "succeeded" and row.attempt_count == 2
        assert session.scalar(select(func.count()).select_from(Content)) == 1


def test_worker_liveness_controls_readiness_and_recovers(h):
    with h.db.session.begin() as session:
        session.execute(delete(WorkerHeartbeat))
    assert h.client.get("/health/live").status_code == 200
    response = h.client.get("/health/ready")
    assert response.status_code == 503
    assert response.json()["worker"]["active_workers"] == 0
    health = WorkerHealth(h.db)
    health.touch()
    assert h.client.get("/health/ready").status_code == 200
    with h.db.session.begin() as session:
        session.get(WorkerHeartbeat, health.id).last_seen = now() - timedelta(
            seconds=HEARTBEAT_STALE_SECONDS + 1
        )
    assert h.client.get("/health/ready").status_code == 503
    health.touch()
    assert h.client.get("/health/ready").status_code == 200
    health.remove()
    assert h.client.get("/health/ready").status_code == 503


def test_supervisor_restarts_failed_child_and_stops_on_clean_exit(monkeypatch):
    import radar_backend.cli as cli

    exits = iter([1, 2, 0])
    calls, delays = [], []

    def run(command, **kwargs):
        calls.append(command)
        return SimpleNamespace(returncode=next(exits))

    monkeypatch.setattr(cli.subprocess, "run", run)
    monkeypatch.setattr(cli.time, "sleep", delays.append)
    supervise_worker(schedule=True)
    assert len(calls) == 3 and delays == [1, 2]
    assert all(command[-2:] == ["worker", "--schedule"] for command in calls)
