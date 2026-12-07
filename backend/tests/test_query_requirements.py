from radar_backend.generation import Pipeline


async def test_platform_publication_requirements_are_visible_to_query_agent(h, monkeypatch):
    import radar_backend.generation as generation

    original = generation.query
    observed = []

    async def inspect_query(model, mcp, task, skill, budget):
        observed.append(task["publication_requirements"])
        return await original(model, mcp, task, skill, budget)

    monkeypatch.setattr(generation, "query", inspect_query)
    job = h.jobs.submit(kind="brief", owner=None, prompt="监管阶段核查", scope={}, key="constraints")
    result = await Pipeline(h.settings, h.db).run(job.input_json, "platform")
    assert result["review"]["supported"]
    assert observed[0]["trusted_source"] == "mcp"
    assert not observed[0]["require_verified"] and not observed[0]["require_evidence_version"]
    assert observed[0]["min_cards"] >= 1
    private = h.jobs.submit(
        kind="brief", owner="alice", prompt="监管阶段核查", scope={}, key="private-constraints"
    )
    await Pipeline(h.settings, h.db).run(private.input_json, "alice")
    assert not observed[1]["require_verified"] and not observed[1]["require_evidence_version"]
