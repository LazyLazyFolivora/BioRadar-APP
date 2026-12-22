"""Mobile calendar projection of read-only MCP schedules."""

import asyncio
import logging
import re
from calendar import monthrange
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

from fastapi import HTTPException
from sqlalchemy import func, select, update
from sqlalchemy.dialects.postgresql import insert

from .response_cache import cache_for
from .schemas import Envelope
from .storage import CalendarMonthSnapshot
from .upstream import CachedMCP, connect_mcp, digest

logger = logging.getLogger(__name__)
SOURCES = {"trial": "clinicaltrials", "patent": "orangebook", "tcm": "tcm_protection", "reg": "cde_xxgk"}
SOURCE_LABELS = {"trial": "临床试验", "patent": "美国专利及独占期", "tcm": "中药品种保护", "reg": "CDE 受理"}
PAGE_SIZE = 40
MAX_PAGES = 3
CDE_FIELDS = ["accept_date", "source_id", "ref_no", "record_id", "version_id", "drug_name", "companies"]
CDE_SOURCES = {"cde_xxgk", "atlas_claims:cde_accept"}
REFRESH_SECONDS = 2 * 60 * 60
REDIS_TTL_SECONDS = 2 * REFRESH_SECONDS
BEIJING = ZoneInfo("Asia/Shanghai")
HISTORY_LOCK = 48131623


@dataclass
class SourceResult:
    entries: dict
    warning: str = ""
    failed: bool = False


def month_dates(month: str) -> tuple[date, date]:
    first = date.fromisoformat(f"{month}-01")
    return first, first.replace(day=monthrange(first.year, first.month)[1])


def scheduled_months(today):
    current = today.replace(day=1)
    _, last = month_dates(current.isoformat()[:7])
    return tuple(day.isoformat()[:7] for day in (current, last + timedelta(days=1), current - timedelta(days=1)))


def previous_months(earliest, before):
    if earliest >= before:
        return
    cursor = month_dates(before)[0] - timedelta(days=1)
    while (month := cursor.isoformat()[:7]) >= earliest:
        yield month
        if month == earliest:
            break
        cursor = cursor.replace(day=1) - timedelta(days=1)


def event_rows(kind, payload):
    if kind == "trial":
        for row in payload.get("items") or []:
            for field, label in (("primary_completion_date", "临床主要完成"), ("completion_date", "临床试验完成")):
                if field == "completion_date" and row.get(field) == row.get("primary_completion_date"):
                    continue
                yield row, row.get(field), label, row.get("brief_title"), row.get("sponsor")
    elif kind == "patent":
        for row in payload.get("items") or []:
            label = "美国独占期到期" if row.get("event_kind") == "us_exclusivity_expiry" else "美国专利到期"
            yield row, row.get("expiry_date"), label, row.get("trade_name") or row.get("ingredient"), row.get("applicant")
    elif kind == "reg":
        for row in payload.get("items") or []:
            if row.get("source_id") not in CDE_SOURCES:
                continue
            companies = "、".join(name for name in (row.get("companies") or []) if isinstance(name, str))
            reference = row.get("accept_no") or row.get("ref_no") or row.get("record_id")
            record = {**row, "record_id": reference}
            yield record, row.get("accept_date"), "CDE 受理", row.get("drug_name") or reference, companies
    else:
        for row in payload.get("active_protections") or []:
            record = {**row, "record_id": row.get("protection_code") or row.get("record_id")}
            yield record, row.get("due_date"), "中药保护到期节点", row.get("drug_name"), row.get("company")
        for row in payload.get("pending_acceptance_notices") or []:
            yield row, row.get("accept_date"), "中药保护受理公示", row.get("drug_name"), row.get("company")
        for field in ("expiring_soon_signals", "expired_alert_signals"):
            for row in payload.get(field) or []:
                subject, metrics = row.get("subject_object") or {}, row.get("metrics") or {}
                if metrics.get("obligation_kind") != "tcm_protection_expiry":
                    continue
                ref = next((ref for ref in row.get("evidence_list") or []
                            if ref.get("source") == "nmpa" and ref.get("version_id")), None)
                if ref and subject.get("drug_name"):
                    identity = subject.get("id") or ref.get("record_id") or ref["version_id"]
                    record = {**ref, "record_id": identity.removeprefix("nmpa:zybh:")}
                    yield record, metrics.get("due_date"), "中药保护到期节点", subject["drug_name"], subject.get("company")


def milestones(kind, payload, first, last):
    for row, when, label, title, organization in event_rows(kind, payload):
        if not isinstance(when, str) or not title:
            continue
        estimated = bool(re.fullmatch(r"\d{4}-\d{2}", when))
        try:
            day = date.fromisoformat(f"{when}-01" if estimated else when)
        except ValueError:
            continue
        if not first <= day <= last:
            continue
        record = row.get("record_id") or row.get("nct_id") or row.get("identifier")
        version = row.get("version_id")
        yield {
            "milestone_id": "schedule:" + digest([kind, record or version or title, label, when]),
            "date": day.isoformat(), "date_precision": "estimated_month" if estimated else "exact",
            "type": kind, "badge_label": label, "title": title, "org_name": organization or "",
            "source": row.get("source_id") or row.get("source") or SOURCES[kind], "version_id": version,
            "is_reminded": False,
        }


async def fetch_source(client, kind, first, last, today):
    dates = {"date_from": first.isoformat(), "date_to": last.isoformat()}
    filters = {"limit": PAGE_SIZE}
    if kind in {"patent", "tcm"}:
        # Historical Orange Book rows can consume the entire upstream result before the requested month.
        filters["window_days"] = max(1, (last - today).days + 1)
    tool = "facts_fetch"
    args = {"mode": "schedule", "source": SOURCES[kind], **dates, "filters": filters}
    entries, cursors = {}, set()
    warning = ""
    if kind == "patent" and first < today:
        warning = "美国专利及独占期的已过日期未纳入本次查询。"
        if last < today:
            return SourceResult(entries, warning)
    if kind == "tcm":
        warning = "中药保护日期用于展示节点，不代表保护状态已失效。"
    if kind == "reg":
        tool = "scope_slice"
        args = {"entity_type": "application", **dates, "filters": dates, "limit": 80,
                "fields": CDE_FIELDS, "response_format": "detailed"}
        warning = "CDE 栏目提供受理日期，其余审评阶段暂未覆盖。"
    try:
        async with asyncio.timeout(24):
            for _ in range(12 if kind == "reg" else MAX_PAGES):
                result, _ = await client.call(tool, args)
                data = result.get("data")
                payload = {**result, **data} if isinstance(data, dict) else result
                expected = ("items",) if kind != "tcm" else ("active_protections", "pending_acceptance_notices",
                                                             "expiring_soon_signals", "expired_alert_signals")
                if not any(isinstance(payload.get(field), list) for field in expected):
                    return SourceResult(entries, f"{SOURCE_LABELS[kind]}上游未返回可用的日程数据。", failed=True)
                for row in milestones(kind, payload, first, last):
                    identity = row["milestone_id"]
                    if kind != "reg" or identity not in entries or row["source"] == "cde_xxgk":
                        entries[identity] = row
                cursor = payload.get("next_cursor")
                returned = payload.get("returned_count")
                totals = (payload.get("total_in_window"), payload.get("total_count"))
                capped = isinstance(returned, int) and any(isinstance(total, int) and total > returned for total in totals)
                if not cursor and not any((payload.get("truncated"), payload.get("has_more"),
                                           capped)):
                    return SourceResult(entries, warning)
                if not isinstance(cursor, str) or cursor in cursors:
                    break
                cursors.add(cursor)
                args = {**args, "cursor": cursor}
    except TimeoutError:
        if kind == "reg" and entries:
            return SourceResult(entries, "CDE 受理分页同步达到本次时间上限。" + warning)
        return SourceResult(entries, f"{SOURCE_LABELS[kind]}同步超时。", failed=True)
    except Exception:
        logger.warning("Calendar upstream request failed: source=%s", SOURCES[kind], exc_info=False)
        return SourceResult(entries, f"{SOURCE_LABELS[kind]}暂未取完。", failed=True)
    return SourceResult(entries, f"{SOURCE_LABELS[kind]}仅展示本次已取回的部分节点。" + warning)


def month_claim(month):
    statement = insert(CalendarMonthSnapshot).values(month=month, attempted_at=func.now(), sources={})
    statement = statement.on_conflict_do_update(
        index_elements=[CalendarMonthSnapshot.month],
        set_={"attempted_at": statement.excluded.attempted_at},
        where=CalendarMonthSnapshot.attempted_at <= func.now() - timedelta(seconds=REFRESH_SECONDS),
    ).returning(CalendarMonthSnapshot.attempted_at, CalendarMonthSnapshot.sources)
    return statement


def claim_month(db, month):
    with db.session.begin() as session:
        return session.execute(month_claim(month)).one_or_none()


def claim_history_month(db, earliest, before, now):
    if earliest >= before:
        return None
    with db.session.begin() as session:
        if not session.scalar(select(func.pg_try_advisory_xact_lock(HISTORY_LOCK))):
            return None
        rows = session.execute(select(
            CalendarMonthSnapshot.month, CalendarMonthSnapshot.attempted_at, CalendarMonthSnapshot.historical_complete,
        ).where(CalendarMonthSnapshot.month >= earliest, CalendarMonthSnapshot.month < before)).all()
        if any(row.attempted_at > now - timedelta(seconds=60) for row in rows):
            return None
        existing = {row.month: row for row in rows}
        month = next((item for item in previous_months(earliest, before) if item not in existing), None)
        if month is None:
            due = [row.month for row in rows if not row.historical_complete
                   and row.attempted_at <= now - timedelta(seconds=REFRESH_SECONDS)]
            month = max(due, default=None)
        if month is not None and (claimed := session.execute(month_claim(month)).one_or_none()):
            return month, claimed
    return None


def merge_sources(previous, results, timestamp):
    sources = dict(previous)
    for kind, result in zip(SOURCES, results, strict=True):
        old = previous.get(kind, {})
        if result.failed and (old.get("synced_at") or old.get("entries")):
            sources[kind] = {**old, "warning": result.warning, "stale": True}
        else:
            entries = result.entries
            if kind == "patent":
                # The current query can retrieve only future expirations. Keep previously verified past events.
                cutoff = timestamp.date().isoformat()
                past = {row["milestone_id"]: row for row in old.get("entries", []) if row["date"] < cutoff}
                entries = past | entries
            sources[kind] = {
                "entries": list(entries.values()), "warning": result.warning,
                "synced_at": timestamp.isoformat() if not result.failed or result.entries else None,
                "stale": result.failed,
            }
    return sources


def save_month(db, settings, month, claimed_at, sources):
    complete = all(kind in sources and not sources[kind].get("stale") for kind in SOURCES)
    with db.session.begin() as session:
        statement = update(CalendarMonthSnapshot).where(
            CalendarMonthSnapshot.month == month, CalendarMonthSnapshot.attempted_at == claimed_at,
        ).values(sources=sources, historical_complete=complete).returning(CalendarMonthSnapshot.month)
        if session.scalar(statement) is None:
            return
    cache = cache_for(settings)
    if cache is not None:
        cache.put(cache.key(["calendar-month-v1", month]), sources, REDIS_TTL_SECONDS)


async def sync_calendar(db, config):
    settings = config.settings
    effective = await asyncio.to_thread(config.effective, db)
    if effective.settings.mcp_mode != "http":
        return
    today = datetime.now(BEIJING).date()
    months = scheduled_months(today)
    earliest = settings.calendar_earliest_month

    async def refresh(month, claimed):
        claimed_at, previous = claimed
        first, last = month_dates(month)
        try:
            async with asyncio.timeout(32), connect_mcp(effective.settings) as transport:
                client = CachedMCP(transport, db, effective.settings, "calendar-sync", {}, refresh=True)
                await client.list_tools()
                results = await asyncio.gather(*(fetch_source(client, kind, first, last, today) for kind in SOURCES))
        except Exception:
            logger.warning("Calendar MCP connection or tool discovery failed: month=%s", month)
            results = [SourceResult({}, "上游日程服务暂不可用。", failed=True) for _ in SOURCES]
        sources = merge_sources(previous, results, datetime.now(BEIJING))
        await asyncio.to_thread(save_month, db, settings, month, claimed_at, sources)
        logger.info("calendar_sync month=%s counts=%s", month, {k: len(v["entries"]) for k, v in sources.items()})

    for month in months:
        if month >= earliest and (claimed := await asyncio.to_thread(claim_month, db, month)):
            await refresh(month, claimed)
    historical = await asyncio.to_thread(claim_history_month, db, earliest, months[-1], datetime.now(BEIJING))
    if historical:
        await refresh(*historical)


def read_month(db, settings, month):
    cache = cache_for(settings)
    if cache is not None:
        cached = cache.get(cache.key(["calendar-month-v1", month]))
        if cached is not None:
            return cached
    with db.session() as session:
        row = session.get(CalendarMonthSnapshot, month)
        snapshot = row.sources if row else {}
        historical_complete = row and row.historical_complete
    if cache is not None and historical_complete and month < scheduled_months(datetime.now(BEIJING).date())[-1]:
        cache.put(cache.key(["calendar-month-v1", month]), snapshot, REDIS_TTL_SECONDS)
    return snapshot


def month_entries(db, settings, month):
    """Scan the requested month's source rows without building a display calendar."""
    if month < settings.calendar_earliest_month:
        raise HTTPException(404, "日历记录已过期")
    snapshot = read_month(db, settings, month)
    for kind in SOURCES:
        for row in snapshot.get(kind, {}).get("entries", []):
            if row.get("date", "").startswith(month + "-"):
                yield row


def _calendar_versions(db, settings, month, versions):
    missing = set(versions)
    for row in month_entries(db, settings, month):
        missing.discard(row.get("version_id"))
        if not missing:
            return
    raise HTTPException(404, "日历记录已更新，请刷新日历")


def _calendar_originals(raw, versions, production):
    from .evidence_adapter import envelope
    from .reader_sources import SOURCE_NAMES, safe_url

    env = envelope(raw)
    if "ontology_envelope" not in raw or env.get("status") not in {"ok", "incomplete_coverage", "unresolved"}:
        raise ValueError("Invalid evidence response")
    if production and (raw.get("is_preview") or env.get("is_preview") or raw.get("is_demo")):
        raise ValueError("Unexpected preview")
    items, missing = [], []
    for row in raw.get("inspected") or []:
        if not isinstance(row, dict) or row.get("version_id") not in versions:
            continue
        version = row["version_id"]
        if row.get("found") is False or row.get("parse_gate_blocked") is True:
            missing.append(version)
            continue
        if (row.get("found") is not True or row.get("parse_gate_blocked") is not False
                or not row.get("source_id") or not row.get("record_id")):
            continue
        if production and (row.get("is_preview") or row.get("is_demo")):
            continue
        excerpt = row.get("excerpt")
        excerpt = excerpt.strip() if isinstance(excerpt, str) else ""
        url = safe_url(row.get("source_url")) or safe_url(row.get("url"))
        if not excerpt and not url:
            missing.append(version)
            continue
        published = row.get("published_at")
        if isinstance(published, dict):
            published = published.get("value")
        items.append({
            "version_id": version, "source_name": SOURCE_NAMES.get(row.get("source_id"), "原始资料"),
            "original_url": url, "quoted_excerpt": excerpt,
            "disclosed_date": published if isinstance(published, str) else None,
        })
    # An omitted version may be a partial response, not a confirmed absence.
    if not items and not missing:
        raise ValueError("No matching evidence result")
    return Envelope(data={"items": items, "missing": missing}, total=len(items))


async def calendar_originals(db, config, month, version_ids):
    versions = list(dict.fromkeys(version_ids))
    await asyncio.to_thread(_calendar_versions, db, config.settings, month, versions)
    try:
        effective = await asyncio.to_thread(config.effective, db)
        async with asyncio.timeout(12), connect_mcp(effective.settings) as transport:
            raw = await transport.call("evidence_inspect", {"version_ids": versions})
        return _calendar_originals(raw, versions, config.settings.environment == "production")
    except Exception:
        logger.warning("Calendar evidence lookup failed for month=%s", month)
        raise HTTPException(502, "原件服务暂时无法连接，请重试") from None


def admin_calendar_status(db, settings, month):
    current, upcoming, previous = scheduled_months(datetime.now(BEIJING).date())
    earliest = settings.calendar_earliest_month
    month = month or max(current, earliest)
    with db.session() as session:
        row = session.get(CalendarMonthSnapshot, month)
        archived_ready = session.scalar(select(func.count()).select_from(CalendarMonthSnapshot).where(
            CalendarMonthSnapshot.month >= earliest, CalendarMonthSnapshot.month < previous,
            CalendarMonthSnapshot.historical_complete.is_(True),
        ))
        snapshot = row.sources if row else {}
        attempted_at = row.attempted_at.isoformat() if row else None
    sources = []
    for kind, label in SOURCE_LABELS.items():
        source = snapshot.get(kind, {})
        sources.append({"type": kind, "label": label, "count": len(source.get("entries", [])),
                        "synced_at": source.get("synced_at"), "warning": source.get("warning"),
                        "stale": bool(source.get("stale"))})
    return {
        "month": month, "earliest_month": earliest, "latest_scheduled_month": max(upcoming, earliest),
        "history_ready": archived_ready, "history_total": sum(1 for _ in previous_months(earliest, previous)),
        "refresh_interval_minutes": REFRESH_SECONDS // 60, "last_attempt_at": attempted_at,
        "sources": sources,
    }


def mobile_calendar(db, settings, month, kind):
    earliest = settings.calendar_earliest_month
    kinds = list(SOURCES) if kind == "all" else [kind] if kind in SOURCES else []
    coverage = []
    if month < earliest:
        kinds = []
        coverage.append(f"日历从 {earliest} 起提供数据。")
    if kind == "js":
        coverage.append("江苏节点暂缺可验证的属地数据。")
    entries = {}
    timestamps = {}
    if kinds:
        snapshot = read_month(db, settings, month)
        clock = datetime.now(BEIJING)
        recent = month >= scheduled_months(clock.date())[-1]
        for item in kinds:
            source = snapshot.get(item)
            if not source:
                coverage.append(f"{SOURCE_LABELS[item]}尚无该月同步快照。")
                continue
            entries.update({row["milestone_id"]: row for row in source["entries"]})
            stamp = source.get("synced_at")
            if stamp:
                timestamps[SOURCES[item]] = stamp
            if source.get("warning"):
                coverage.append(source["warning"])
            if stamp and (source.get("stale") or (recent and clock - datetime.fromisoformat(stamp)
                                                     >= timedelta(seconds=REDIS_TTL_SECONDS))):
                coverage.append(f"{SOURCE_LABELS[item]}仍显示上次同步的节点。")
    rows = sorted(entries.values(), key=lambda row: (row["date"], row["type"], row["title"], row["milestone_id"]))
    return Envelope(
        status="partial_coverage" if coverage else "normal", coverage_statement=" ".join(coverage),
        total=len(rows), sources_fresh_to=timestamps,
        data={"event_dates": sorted({row["date"] for row in rows}), "milestones": rows,
              "synced_at": min(timestamps.values(), default=None), "earliest_month": earliest},
    )


def send_due_notices(db, settings, clock=None):
    """Send one account notice per confirmed event, even with multiple workers."""
    from .storage import CalendarFollow, Notification

    clock = clock or datetime.now(BEIJING)
    if clock.hour < 9:
        return 0
    today = clock.date().isoformat()
    month = today[:7]
    snapshot = read_month(db, settings, month)
    due = {item["milestone_id"]: item["title"] for source in snapshot.values()
           for item in source.get("entries", []) if item.get("date_precision") == "exact" and item["date"] == today}
    if not due:
        return 0
    with db.session.begin() as session:
        key = "calendar:" + CalendarFollow.milestone_id
        pending = select(CalendarFollow.user_id, CalendarFollow.milestone_id).where(
            CalendarFollow.month == month, CalendarFollow.milestone_id.in_(due),
            ~select(Notification.id).where(Notification.user_id == CalendarFollow.user_id,
                                           Notification.event_key == key).exists()
        ).limit(500)
        values = [dict(user_id=user, event_key="calendar:" + event, kind="calendar_due",
                       title="今日关注节点", summary=due[event], details={"date": today})
                  for user, event in session.execute(pending)]
        if values:
            session.execute(insert(Notification).values(values).on_conflict_do_nothing(
                constraint="uq_notice_event_user"))
        return len(values)
