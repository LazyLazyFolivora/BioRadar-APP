from datetime import date
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from fastapi import FastAPI
from fastapi.testclient import TestClient

from radar_backend.calendar import fetch_source, milestones, month_dates
from radar_backend.mobile_v11 import mobile_router

FIRST, LAST = month_dates("2026-12")


def test_trial_keeps_completion_dates_distinct_from_registry_update():
    payload = {"items": [{
        "record_id": "NCT-test", "source_id": "clinicaltrials", "version_id": "v1",
        "brief_title": "测试试验", "primary_completion_date": "2026-12-03",
        "completion_date": "2026-12-08", "last_updated": "2026-12-09",
    }]}
    rows = list(milestones("trial", payload, FIRST, LAST))
    assert [(row["date"], row["badge_label"], row["version_id"]) for row in rows] == [
        ("2026-12-03", "临床主要完成", "v1"), ("2026-12-08", "临床试验完成", "v1"),
    ]


async def test_patent_filters_month_and_returns_successful_page_on_later_failure():
    page = {"next_cursor": "offset:2", "items": [
        {"record_id": "old", "expiry_date": "2025-12-04", "trade_name": "旧样本"},
        {"record_id": "new", "expiry_date": "2026-12-04", "trade_name": "当月样本",
         "event_kind": "us_exclusivity_expiry", "version_id": "patent-v1"},
    ]}
    client = SimpleNamespace(call=AsyncMock(side_effect=[(page, False), TimeoutError()]))
    rows, warning = await fetch_source(client, "patent", FIRST, LAST, date(2026, 11, 30))
    assert len(rows) == 1 and next(iter(rows.values()))["badge_label"] == "美国独占期到期"
    second = client.call.await_args_list[1].args[1]
    assert (second["date_from"], second["date_to"], second["cursor"]) == ("2026-12-01", "2026-12-31", "offset:2")
    assert warning


def test_calendar_route_auth_validates_month_and_reports_unavailable_region():
    config = SimpleNamespace(settings=SimpleNamespace())
    app = FastAPI()
    app.include_router(mobile_router(None, config, None, None))
    with patch("radar_backend.mobile_v11.Auth.user", return_value="user"):
        with TestClient(app) as client:
            assert client.get("/api/v1/mobile/calendar?month=2026-13").status_code == 422
            response = client.get("/api/v1/mobile/calendar?month=2026-12&type=js")
    assert response.status_code == 200
    assert response.json()["status"] == "partial_coverage"
    assert response.json()["data"] == {"event_dates": [], "milestones": []}
