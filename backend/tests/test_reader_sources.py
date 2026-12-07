from radar_backend.reader_sources import reader_source_groups, reader_sources


def test_original_source_is_readable_and_deduplicated():
    source = {
        "source_id": "clinicaltrials",
        "url": "https://clinicaltrials.gov/study/NCT123",
        "title": "Study design",
        "published_at": {"value": "2026-11-16", "meaning": "registry_first_posted"},
    }
    card = {
        "source_name": "MCP · facts_fetch",
        "raw_result": {
            "items": [{"source": source}, {"source": source}],
        },
    }
    result = reader_sources(card)
    assert len(result) == 1
    assert result[0]["name"] == "ClinicalTrials.gov"
    assert result[0]["title"] == "Study design"
    assert result[0]["published_at"] == "2026-11-16"
    assert result[0]["url"] == source["url"]
    assert "MCP" not in str(result)


def test_unsafe_or_unknown_metadata_never_becomes_a_reader_source():
    card = {
        "source_name": "MCP · facts_fetch",
        "summary": '{"has_results": false}',
        "raw_result": {
            "source_id": "internal_test",
            "url": "javascript:alert(1)",
            "title": '{"internal": true}',
        },
    }
    result = reader_sources(card)
    assert result == [{"name": "研究资料", "title": "", "published_at": None, "url": None}]


def test_plain_card_source_survives_without_inventing_a_link_or_date():
    assert reader_sources({"source_name": "企业公告", "summary": "正文", "as_of_date": "2026-12-07"}) == [
        {"name": "企业公告", "title": "", "published_at": None, "url": None}
    ]


def test_only_same_original_version_can_supply_missing_source_details():
    compact = {"source_name": "MCP · facts_fetch", "evidence_version_id": "version-1"}
    full = {
        "source_name": "MCP · evidence_search",
        "evidence_version_id": "version-1",
        "raw_result": {
            "source_id": "clinicaltrials",
            "url": "https://clinicaltrials.gov/study/NCT123",
            "title": "Study",
        },
    }
    other = {**compact, "evidence_version_id": "version-2"}
    groups = reader_source_groups([compact, full, other])
    assert groups[0] == groups[1]
    assert groups[2][0]["name"] == "研究资料"


def test_multi_version_card_cannot_donate_unscoped_source_list():
    compact = {"source_name": "MCP · facts_fetch", "evidence_version_id": "v1"}
    mixed = {
        "evidence_version_id": "v1",
        "citations": [
            {"version_id": "v0", "source_id": "clinicaltrials", "url": "https://example.org/old"},
            {"version_id": "v1", "source_id": "clinicaltrials", "url": "https://example.org/current"},
        ],
    }
    groups = reader_source_groups([compact, mixed])
    assert groups[0][0]["url"] is None
    assert len(groups[1]) == 2
