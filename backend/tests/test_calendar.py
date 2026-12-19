import importlib.util
import os
import unittest
from datetime import date, datetime, timedelta, timezone
from types import SimpleNamespace
from unittest.mock import AsyncMock, MagicMock, patch
from uuid import uuid4

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi import FastAPI
from fastapi.testclient import TestClient
from sqlalchemy.orm import sessionmaker

from radar_backend.admin import make_admin_router
from radar_backend.calendar import (
    SOURCES,
    SourceResult,
    claim_history_month,
    claim_month,
    fetch_source,
    merge_sources,
    milestones,
    month_dates,
    previous_months,
    read_month,
    save_month,
    scheduled_months,
)
from radar_backend.config import ROOT
from radar_backend.mobile_v11 import mobile_router
from radar_backend.storage import CalendarMonthSnapshot

FIRST, LAST = month_dates("2026-12")


def test_admin_calendar_requires_admin_and_reports_snapshot_metadata():
    settings = SimpleNamespace(calendar_earliest_month="2026-01", insight_reports_dir=None)
    db = MagicMock()
    session = db.session.return_value.__enter__.return_value
    stamp = datetime.now(timezone.utc)
    session.get.return_value = SimpleNamespace(attempted_at=stamp, sources={
        "reg": {"entries": [{"milestone_id": "one"}], "synced_at": stamp.isoformat(),
                "stale": True, "warning": "保留上次快照"},
    })
    session.scalar.return_value = 4
    app = FastAPI()
    app.include_router(make_admin_router(db, SimpleNamespace(settings=settings), None,
                                        dashboards=object(), releases=object()))
    with TestClient(app) as client:
        assert client.get("/api/v1/admin/calendar").status_code == 401
        db.session.assert_not_called()
        with patch("radar_backend.admin.AdminAuth.authenticate", return_value=object()):
            assert client.get("/api/v1/admin/calendar?month=2026-13").status_code == 422
            payload = client.get("/api/v1/admin/calendar?month=2026-12").json()["data"]
    assert payload["history_ready"] == 4
    assert payload["refresh_interval_minutes"] == 120
    cde = next(source for source in payload["sources"] if source["type"] == "reg")
    assert cde["count"] == 1 and cde["stale"] and cde["warning"] == "保留上次快照"
    assert "entries" not in cde


def test_history_excludes_recent_months_and_walks_back_over_year_boundary():
    recent = scheduled_months(date(2027, 1, 10))
    assert recent == ("2027-01", "2027-02", "2026-12")
    assert list(previous_months("2026-10", recent[-1])) == ["2026-11", "2026-10"]


async def test_archived_patent_month_does_not_query_unreliable_expired_endpoint():
    client = SimpleNamespace(call=AsyncMock())
    result = await fetch_source(client, "patent", FIRST, LAST, date(2027, 1, 1))
    client.call.assert_not_awaited()
    assert result.warning and not result.failed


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
    result = await fetch_source(client, "patent", FIRST, LAST, date(2026, 11, 30))
    assert len(result.entries) == 1 and next(iter(result.entries.values()))["badge_label"] == "美国独占期到期"
    second = client.call.await_args_list[1].args[1]
    assert (second["date_from"], second["date_to"], second["cursor"]) == ("2026-12-01", "2026-12-31", "offset:2")
    assert result.failed and result.warning


def test_calendar_route_auth_validates_month_and_reports_unavailable_region():
    config = SimpleNamespace(settings=SimpleNamespace(calendar_earliest_month="2026-01"))
    app = FastAPI()
    app.include_router(mobile_router(None, config, None, None))
    with patch("radar_backend.mobile_v11.Auth.user", return_value="user"):
        with TestClient(app) as client:
            assert client.get("/api/v1/mobile/calendar?month=2026-13").status_code == 422
            response = client.get("/api/v1/mobile/calendar?month=2026-12&type=js")
            old = client.get("/api/v1/mobile/calendar?month=2025-12").json()
    assert response.status_code == 200
    assert response.json()["status"] == "partial_coverage"
    assert response.json()["data"] == {"event_dates": [], "milestones": [], "synced_at": None,
                                      "earliest_month": "2026-01"}
    assert old["status"] == "partial_coverage" and "2026-01" in old["coverage_statement"]


def test_failed_sync_keeps_existing_evidence_and_success_may_store_empty():
    timestamp = datetime(2026, 12, 1, tzinfo=timezone.utc)
    old = {"trial": {"entries": [{"milestone_id": "old"}], "synced_at": timestamp.isoformat()},
           "patent": {"entries": [{"milestone_id": "future", "date": "2026-12-10"}],
                      "synced_at": timestamp.isoformat()}}
    new = merge_sources(old, [SourceResult({}, "timeout", True), *[SourceResult({}) for _ in range(3)]], timestamp)
    assert new["trial"]["entries"] == old["trial"]["entries"] and new["trial"]["stale"]
    assert new["trial"]["synced_at"] == old["trial"]["synced_at"]
    assert new["patent"]["entries"] == [] and not new["patent"]["stale"]


def test_patent_history_previously_synced_is_retained():
    timestamp = datetime(2026, 12, 12, tzinfo=timezone.utc)
    old = {"patent": {"entries": [{"milestone_id": "past", "date": "2026-12-10"}],
                      "synced_at": timestamp.isoformat()}}
    new = merge_sources(old, [SourceResult({}) for _ in range(4)], timestamp)
    assert new["patent"]["entries"] == old["patent"]["entries"]


async def test_cde_acceptance_uses_scope_slice_filters_and_pagination():
    first = {"items": [{"accept_date": "2026-12-01", "source_id": "cde_xxgk", "record_id": "one",
                        "drug_name": "样本甲", "companies": ["甲公司"], "version_id": "v1"}], "next_cursor": "offset:1"}
    second = {"items": [
        {"accept_date": "2026-12-01", "source_id": "atlas_claims:cde_accept", "accept_no": "one",
         "record_id": "atlas-one", "drug_name": "样本甲", "version_id": "alternate-v1"},
        {"accept_date": "2026-12-02", "source_id": "atlas_claims:cde_accept", "accept_no": "two",
         "drug_name": "样本乙", "version_id": "v2"},
    ]}
    client = SimpleNamespace(call=AsyncMock(side_effect=[(first, False), (second, False)]))
    result = await fetch_source(client, "reg", FIRST, LAST, date(2026, 12, 3))
    assert not result.failed
    assert [row["version_id"] for row in result.entries.values()] == ["v1", "v2"]
    tool, args = client.call.await_args.args
    assert tool == "scope_slice" and args["entity_type"] == "application"
    assert args["filters"] == {"date_from": "2026-12-01", "date_to": "2026-12-31"}
    assert args["cursor"] == "offset:1"


def test_tcm_signal_uses_due_date_and_official_evidence_not_observation_date():
    records = {"expired_alert_signals": [{
        "subject_object": {"id": "nmpa:zybh:demo", "drug_name": "演示药品", "company": "演示企业"},
        "metrics": {"due_date": "2026-12-05", "obligation_kind": "tcm_protection_expiry"},
        "business_window": {"event_date": "2026-12-06"},
        "evidence_list": [{"source": "nmpa", "version_id": "official-ref"}],
    }]}
    row, = list(milestones("tcm", records, FIRST, LAST))
    assert row["date"] == "2026-12-05" and row["version_id"] == "official-ref"
    assert row["badge_label"] == "中药保护到期节点"


def test_calendar_route_reads_cached_snapshot_without_calling_mcp_or_database():
    config = SimpleNamespace(settings=SimpleNamespace(calendar_earliest_month="2026-01"))
    app = FastAPI()
    app.include_router(mobile_router(None, config, None, None))
    entries = [{"milestone_id": "test", "date": "2026-12-02", "type": "trial", "title": "试验日程"}]
    stamp = datetime.now(timezone.utc).isoformat()
    cache = SimpleNamespace(key=lambda parts: parts, get=lambda _: {
        "trial": {"entries": entries, "synced_at": stamp}, "patent": {"entries": []},
    })
    with (
        patch("radar_backend.mobile_v11.Auth.user", return_value="user"),
        patch("radar_backend.calendar.cache_for", return_value=cache),
        patch("radar_backend.calendar.connect_mcp", side_effect=AssertionError("request called MCP")),
        TestClient(app) as client,
    ):
        result = client.get("/api/v1/mobile/calendar?month=2026-12&type=trial").json()
    assert result["data"] == {"event_dates": ["2026-12-02"], "milestones": entries, "synced_at": stamp,
                              "earliest_month": "2026-01"}


def test_calendar_redis_miss_reads_postgres_snapshot():
    db = MagicMock()
    stored = {"trial": {"entries": []}}
    row = db.session.return_value.__enter__.return_value.get.return_value
    row.sources = stored
    row.historical_complete = False
    cache = SimpleNamespace(key=lambda parts: parts, get=lambda _: None)
    with patch("radar_backend.calendar.cache_for", return_value=cache):
        assert read_month(db, None, "2026-12") == stored


@unittest.skipUnless(os.environ.get("RADAR_TEST_DATABASE_URL"), "requires isolated PostgreSQL")
class CalendarSnapshotPostgresTests(unittest.TestCase):
    def test_migration_claim_persist_and_fence(self):
        engine = sa.create_engine(os.environ["RADAR_TEST_DATABASE_URL"])
        schema = "calendar_test_" + uuid4().hex
        self.addCleanup(engine.dispose)
        with engine.connect() as connection:
            connection.begin()
            connection.execute(sa.schema.CreateSchema(schema))
            connection.execute(sa.text(f'SET LOCAL search_path TO "{schema}"'))
            spec = importlib.util.spec_from_file_location(
                "calendar_migration", ROOT / "migrations/versions/3c4f79e2a810_calendar_month_snapshots.py"
            )
            migration = importlib.util.module_from_spec(spec)
            spec.loader.exec_module(migration)
            with Operations.context(MigrationContext.configure(connection)):
                migration.upgrade()
            db = SimpleNamespace(session=sessionmaker(bind=connection, join_transaction_mode="create_savepoint"))
            stamp, sources = claim_month(db, "2026-12")
            self.assertEqual(sources, {})
            self.assertIsNone(claim_month(db, "2026-12"))
            snapshot = {"trial": {"entries": []}}
            with patch("radar_backend.calendar.cache_for", return_value=None):
                save_month(db, None, "2026-12", stamp, snapshot)
                save_month(db, None, "2026-12", stamp - timedelta(seconds=1), {})
                self.assertEqual(read_month(db, None, "2026-12"), snapshot)
                latest, (history_stamp, _) = claim_history_month(db, "2026-10", "2026-12", stamp)
                self.assertEqual(latest, "2026-11")
                self.assertIsNone(claim_history_month(db, "2026-10", "2026-12", stamp))
                save_month(db, None, latest, history_stamp, {kind: {"entries": []} for kind in SOURCES})
                connection.execute(sa.update(CalendarMonthSnapshot).where(
                    CalendarMonthSnapshot.month == latest,
                ).values(attempted_at=stamp - timedelta(minutes=2)))
                next_month, _ = claim_history_month(db, "2026-10", "2026-12", stamp)
                self.assertEqual(next_month, "2026-10")
