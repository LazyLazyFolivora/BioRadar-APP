from contextlib import asynccontextmanager
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from radar_backend.mobile_v11 import mobile_router

URL = "/api/v1/mobile/calendar/originals"
REQUEST = {"month": "2026-12", "version_ids": ["v1"]}
ROW = {
    "version_id": "v1", "found": True, "parse_gate_blocked": False, "source_id": "clinicaltrials",
    "record_id": "test", "excerpt": "登记摘录", "source_url": "https://example.org/source",
    "published_at": {"value": "2026-10-23", "precision": "day"},
}


class CalendarOriginalTests(TestCase):
    def setUp(self):
        settings = SimpleNamespace(calendar_earliest_month="2026-01", environment="production")
        config = SimpleNamespace(settings=settings, effective=lambda db: SimpleNamespace(settings=settings))
        app = FastAPI()
        app.include_router(mobile_router(None, config, None, None))
        snapshot = {"trial": {"entries": [
            {"version_id": v, "date": "2026-12-01"} for v in ["v1", "v2", "v3"]
        ]}}
        self.inspect = AsyncMock()

        @asynccontextmanager
        async def connect(_settings):
            yield SimpleNamespace(call=self.inspect)

        self.enterContext(patch("radar_backend.mobile_v11.Auth.user", return_value="user"))
        self.enterContext(patch("radar_backend.calendar.read_month", return_value=snapshot))
        self.enterContext(patch("radar_backend.calendar.connect_mcp", connect))
        self.client = self.enterContext(TestClient(app))

    def test_calendar_inspects_only_versions_in_month_without_article_citation(self):
        client, inspect = self.client, self.inspect
        inspect.return_value = {
            "ontology_envelope": {"status": "incomplete_coverage"},
            "inspected": [
                {"version_id": "v2", "found": False}, {**ROW, "version_id": "other"},
                {**ROW, "version_id": "v3", "parse_gate_blocked": True}, ROW,
            ],
        }
        response = client.post(URL, json={**REQUEST, "version_ids": ["v1", "v2", "v3", "v1"]})
        inspect.assert_awaited_once_with("evidence_inspect", {"version_ids": ["v1", "v2", "v3"]})
        assert response.json()["data"] == {
            "items": [{"version_id": "v1", "source_name": "ClinicalTrials.gov",
                       "original_url": "https://example.org/source", "quoted_excerpt": "登记摘录",
                       "disclosed_date": "2026-10-23"}],
            "missing": ["v2", "v3"],
        }

    def test_calendar_rejects_unrelated_versions_and_oversized_batches(self):
        client, inspect = self.client, self.inspect
        for body, status in [
            ({"version_ids": ["other"]}, 404), ({"month": "2026-11"}, 404),
            ({"month": "2025-12"}, 404), ({"month": "2026-13"}, 422),
            ({"version_ids": ["v1"] * 6}, 422), ({"version_ids": []}, 422),
        ]:
            assert client.post(URL, json={**REQUEST, **body}).status_code == status
        inspect.assert_not_awaited()

    def test_calendar_url_only_and_empty_originals(self):
        client, inspect = self.client, self.inspect
        inspect.return_value = {"ontology_envelope": {"status": "ok"}, "inspected": [
            {**ROW, "excerpt": ""}, {**ROW, "version_id": "v2", "excerpt": "", "source_url": "javascript:bad()"},
        ]}
        data = client.post(URL, json={**REQUEST, "version_ids": ["v1", "v2"]}).json()["data"]
        assert data["items"][0]["original_url"] == ROW["source_url"]
        assert data["missing"] == ["v2"]

    def test_failed_or_incomplete_inspection_is_not_reported_as_missing(self):
        client, inspect = self.client, self.inspect
        inspect.side_effect = [
            TimeoutError(), {"ontology_envelope": {"status": "ok"}, "inspected": []},
            {"ontology_envelope": {"status": "ok", "is_preview": True}, "inspected": [ROW]},
            {"ontology_envelope": {"status": "ok"}, "inspected": [{**ROW, "version_id": "other"}]},
        ]
        for _ in range(4):
            assert client.post(URL, json=REQUEST).status_code == 502
