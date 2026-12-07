from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy

import pytest
from sqlalchemy import func, select

from radar_backend.jobs import run_one
from radar_backend.storage import AdminAudit, AdminConfiguration, Administrator, Content, GenerationJob, Topic

A = "/api/v1/admin"
M = "/api/v1/mobile"


@pytest.fixture
def admin(h, passwords):
    with h.db.session.begin() as session:
        session.add(Administrator(username="operator", password_hash=passwords))
    response = h.client.post(A + "/auth/login", json={"username": "operator", "password": "test-password"})
    assert response.status_code == 200, response.text
    return {"Authorization": "Bearer " + response.json()["data"]["access_token"]}


def get_config(h, admin):
    return h.client.get(A + "/configuration", headers=admin).json()["data"]


def save(h, admin, current, secrets=None):
    return h.client.put(
        A + "/configuration",
        headers=admin,
        json={
            "expected_revision": current["revision"],
            "document": current["document"],
            "secrets": secrets or {},
        },
    )


def run_preset(h, admin, key="manual-1", preset="regulatory-daily"):
    h.topics.import_presets()
    result = h.client.post(A + f"/presets/{preset}/runs", headers={**admin, "Idempotency-Key": key})
    assert result.status_code == 202, result.text
    return result.json()["data"]["job_id"]


def test_separate_admin_auth_logout_password_and_static_policy(h, admin):
    assert h.client.get(A + "/overview").status_code == 401
    assert h.client.get(A + "/overview", headers=h.a).status_code == 401
    assert h.client.get(M + "/feed", headers=admin).status_code == 401
    assert h.client.get(A + "/auth/me", headers=admin).json()["data"]["username"] == "operator"
    response = h.client.get("/admin/")
    assert response.status_code == 200
    assert "unsafe-inline" not in response.headers["Content-Security-Policy"]
    assert response.headers["Cache-Control"] == "no-store"
    assert "javascript" in h.client.get("/admin/app.js").headers["Content-Type"]
    changed = h.client.post(
        A + "/auth/password",
        headers=admin,
        json={"current_password": "test-password", "new_password": "new-test-password"},
    )
    assert changed.status_code == 200
    assert h.client.get(A + "/overview", headers=admin).status_code == 401
    login = h.client.post(A + "/auth/login", json={"username": "operator", "password": "new-test-password"})
    new = {"Authorization": "Bearer " + login.json()["data"]["access_token"]}
    assert h.client.post(A + "/auth/logout", headers=new).status_code == 200
    assert h.client.get(A + "/overview", headers=new).status_code == 401


async def test_draft_publish_withdraw_and_private_isolation(h, admin):
    job_id = run_preset(h, admin)
    assert job_id == run_preset(h, admin)
    await run_one(h.jobs, h.pipeline, job_id)
    job = h.client.get(A + "/jobs/" + job_id, headers=admin).json()["data"]
    assert job["status"] == "succeeded", job
    content_id = job["result_id"]
    detail = h.client.get(A + "/contents/" + content_id, headers=admin).json()["data"]
    assert detail["status"] == "draft" and detail["published_at"] is None
    assert detail["citations"] and detail["coverage"]["review"]["supported"]
    assert h.client.get(M + "/feed", headers=h.a).json()["data"]["items"] == []
    assert h.client.get(M + "/articles/" + content_id, headers=h.a).status_code == 404
    data = {"action": "publish", "expected_revision": 1}
    with ThreadPoolExecutor(max_workers=2) as executor:
        responses = list(
            executor.map(
                lambda _: h.client.post(A + f"/contents/{content_id}/moderation", headers=admin, json=data),
                range(2),
            )
        )
    assert sorted(r.status_code for r in responses) == [200, 409]
    assert h.client.get(M + "/feed", headers=h.a).json()["data"]["items"][0]["id"] == content_id
    assert (
        h.client.post(
            A + f"/contents/{content_id}/moderation",
            headers=admin,
            json={"action": "withdraw", "expected_revision": 2},
        ).status_code
        == 422
    )
    response = h.client.post(
        A + f"/contents/{content_id}/moderation",
        headers=admin,
        json={"action": "withdraw", "expected_revision": 2, "reason": "核实后重新生成"},
    )
    assert response.status_code == 200, response.text
    withdrawn = h.client.get(M + "/articles/" + content_id, headers=h.a)
    assert withdrawn.status_code == 200
    assert withdrawn.json()["data"]["withdrawn"]
    assert withdrawn.json()["data"]["corrections"][-1]["type"] == "withdrawal"
    private = h.jobs.submit(kind="brief", owner="alice", prompt="用户私人监管研究", scope={}, key="private")
    await run_one(h.jobs, h.pipeline, private.id)
    with h.db.session() as session:
        private_content = session.get(GenerationJob, private.id).result_content_id
        assert (
            session.scalar(
                select(func.count()).select_from(AdminAudit).where(AdminAudit.action == "preset.run")
            )
            == 1
        )
    assert h.client.get(A + f"/jobs/{private.id}", headers=admin).status_code == 404
    assert h.client.get(A + f"/contents/{private_content}", headers=admin).status_code == 404
    assert (
        h.client.post(A + f"/contents/{private_content}/moderation", headers=admin, json=data).status_code
        == 404
    )
    assert h.client.get(A + "/contents", headers=admin).json()["data"]["total"] == 1
    assert h.client.get(A + "/jobs", headers=admin).json()["data"]["total"] == 1
    actions = [x["action"] for x in h.client.get(A + "/audit", headers=admin).json()["data"]["items"]]
    assert {"content.publish", "content.withdraw", "preset.run"}.issubset(actions)


async def test_topic_draft_and_reject_republish(h, admin):
    job = run_preset(h, admin, preset="clinical-weekly")
    await run_one(h.jobs, h.pipeline, job)
    detail = h.client.get(A + "/jobs/" + job, headers=admin).json()["data"]
    assert detail["status"] == "succeeded", detail
    content = detail["result_id"]
    topic_id = detail["input"]["topic_id"]
    assert h.client.get(M + f"/topics/{topic_id}", headers=h.a).json()["data"]["reports"]["items"] == []
    response = h.client.post(
        A + f"/contents/{content}/moderation",
        headers=admin,
        json={"action": "reject", "expected_revision": 1, "reason": "待复核"},
    )
    assert response.status_code == 200
    assert (
        h.client.post(
            A + f"/contents/{content}/moderation",
            headers=admin,
            json={"action": "publish", "expected_revision": 2, "reason": "复核完成"},
        ).status_code
        == 200
    )
    assert (
        h.client.get(M + f"/topics/{topic_id}", headers=h.a).json()["data"]["latest_report"]["id"] == content
    )


async def test_runtime_configuration_snapshots_encryption_and_conflicts(h, admin):
    old_job = run_preset(h, admin, "before")
    current = get_config(h, admin)
    current["document"]["policy"]["brief"]["max_calls"] = 6
    current["document"]["connections"]["llm_work_tokens"] = 40000
    current["document"]["presets"][1]["title"] = "运营修改后的专题"
    assert save(h, admin, current).status_code == 200
    assert save(h, admin, current).status_code == 409
    h.topics.import_presets()  # Startup must not overwrite persisted admin edits.
    with h.db.session() as session:
        assert (
            session.scalar(select(Topic).where(Topic.preset_key == "clinical-weekly")).title
            == "运营修改后的专题"
        )
        assert session.get(GenerationJob, old_job).input_json["config"]["budget"]["max_calls"] == 8
    await run_one(h.jobs, h.pipeline, old_job)
    assert h.client.get(A + "/jobs/" + old_job, headers=admin).json()["data"]["status"] == "succeeded"
    current = get_config(h, admin)
    secrets = {
        "llm_api_key": "test-secret-should-never-be-returned",
        "mcp_headers": {"Authorization": "Bearer test-hidden"},
    }
    response = save(h, admin, current, secrets)
    assert response.status_code == 200, response.text
    assert response.json()["data"]["credentials"]["llm_api_key_set"]
    assert secrets["llm_api_key"] not in response.text
    with h.db.session() as session:
        stored = session.get(AdminConfiguration, 1)
        assert secrets["llm_api_key"] not in str(stored.data) + stored.encrypted_secrets
    effective = h.jobs.config.effective(h.db)
    assert effective.settings.llm_api_key == secrets["llm_api_key"]
    assert effective.policy.brief.max_calls == 6
    fresh = run_preset(h, admin, "after")
    job_response = h.client.get(A + "/jobs/" + fresh, headers=admin)
    assert secrets["llm_api_key"] not in job_response.text
    assert job_response.json()["data"]["input"]["config"]["budget"]["max_calls"] == 6
    assert "test-hidden" not in h.client.get(A + "/audit", headers=admin).text


async def test_connection_change_failed_job_retry_is_idempotent(h, admin):
    original = run_preset(h, admin)
    config = get_config(h, admin)
    config["document"]["connections"]["mcp_url"] = "http://127.0.0.1/new-mcp"
    assert save(h, admin, config).status_code == 200
    await run_one(h.jobs, h.pipeline, original)
    old = h.client.get(A + "/jobs/" + original, headers=admin).json()["data"]
    assert old["status"] == "failed" and old["error_code"] == "config_changed"
    headers = {**admin, "Idempotency-Key": "retry-once"}
    first = h.client.post(A + f"/jobs/{original}/retry", headers=headers)
    assert first.status_code == 202, first.text
    second = h.client.post(A + f"/jobs/{original}/retry", headers=headers)
    new_id = first.json()["data"]["job_id"]
    assert second.json()["data"]["job_id"] == new_id != original
    await run_one(h.jobs, h.pipeline, new_id)
    new = h.client.get(A + "/jobs/" + new_id, headers=admin).json()["data"]
    assert new["status"] == "succeeded" and new["input"]["retry_of"] == original
    assert (
        h.client.get(A + "/contents/" + new["result_id"], headers=admin).json()["data"]["status"] == "draft"
    )


def test_config_validation_skill_versions_and_archived_topic(h, admin):
    current = get_config(h, admin)
    for mutate in (
        lambda c: c["skills"][0]["questions"].append("新问题"),
        lambda c: c["connections"].update(mcp_url=123),
        lambda c: c["connections"].update(mcp_url="https://example.com/mcp?token=not-allowed"),
        lambda c: c["policy"]["cache_ttl_seconds"].update(facts_fetch=-1),
        lambda c: c["connections"].update(llm_output_tokens=999999),
        lambda c: c["presets"][0].update(kind="topic"),
    ):
        invalid = deepcopy(current)
        mutate(invalid["document"])
        assert save(h, admin, invalid).status_code == 422
    current["document"]["skills"][0]["version"] = "2"
    current["document"]["skills"][0]["questions"].append("新问题")
    assert save(h, admin, current).status_code == 200
    current = get_config(h, admin)
    current["document"]["presets"] = [p for p in current["document"]["presets"] if p["kind"] != "topic"]
    assert save(h, admin, current).status_code == 200
    h.topics.import_presets()
    with h.db.session() as session:
        assert session.scalar(select(Topic).where(Topic.preset_key == "clinical-weekly")).status == "archived"
    assert h.topics.list("alice") == []


async def test_cannot_publish_tampered_evidence_or_demo_in_production(h, admin):
    job_id = run_preset(h, admin)
    await run_one(h.jobs, h.pipeline, job_id)
    with h.db.session() as session:
        content_id = session.get(GenerationJob, job_id).result_content_id
    h.client.app.state.config.settings.environment = "production"
    response = h.client.post(
        A + f"/contents/{content_id}/moderation",
        headers=admin,
        json={"action": "publish", "expected_revision": 1},
    )
    assert response.status_code == 409
    h.client.app.state.config.settings.environment = "test"
    from radar_backend.storage import ContentCitation

    with h.db.session.begin() as session:
        citation = session.scalar(select(ContentCitation).where(ContentCitation.content_id == content_id))
        citation.snapshot_json = {**citation.snapshot_json, "verification_status": "blocked"}
    assert (
        h.client.post(
            A + f"/contents/{content_id}/moderation",
            headers=admin,
            json={"action": "publish", "expected_revision": 1},
        ).status_code
        == 409
    )
    with h.db.session() as session:
        assert session.get(Content, content_id).status == "draft"
