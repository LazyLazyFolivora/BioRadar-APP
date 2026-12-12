"""Mobile calendar projection of read-only MCP schedules."""

import asyncio
import logging
import re
from calendar import monthrange
from datetime import date, datetime
from zoneinfo import ZoneInfo

from .schemas import Envelope
from .upstream import CachedMCP, connect_mcp, digest

logger = logging.getLogger(__name__)
SOURCES = {"trial": "clinicaltrials", "patent": "orangebook", "tcm": "tcm_protection"}
SOURCE_LABELS = {"trial": "临床试验", "patent": "美国专利及独占期", "tcm": "中药品种保护"}
PAGE_SIZE = 40
MAX_PAGES = 3


def month_dates(month: str) -> tuple[date, date]:
    first = date.fromisoformat(f"{month}-01")
    return first, first.replace(day=monthrange(first.year, first.month)[1])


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
    else:
        for row in payload.get("active_protections") or []:
            yield row, row.get("due_date"), "中药保护到期", row.get("drug_name"), row.get("company")
        for row in payload.get("pending_acceptance_notices") or []:
            yield row, row.get("accept_date"), "中药保护受理公示", row.get("drug_name"), row.get("company")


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
    filters = {"limit": PAGE_SIZE}
    if kind in {"patent", "tcm"}:
        # Historical Orange Book rows can consume the entire upstream result before the requested month.
        filters["window_days"] = max(1, (last - today).days + 1)
    args = {"mode": "schedule", "source": SOURCES[kind], "date_from": first.isoformat(),
            "date_to": last.isoformat(), "filters": filters}
    entries, cursors = {}, set()
    warning = ""
    if kind == "patent" and first < today:
        warning = "美国专利及独占期的已过日期未纳入本次查询。"
    if kind == "tcm":
        warning = "中药品种保护提供有明确日期的保护与受理公示记录，覆盖可能不完整。"
    try:
        async with asyncio.timeout(24):
            for _ in range(MAX_PAGES):
                result, _ = await client.call("facts_fetch", args)
                data = result.get("data")
                payload = {**result, **data} if isinstance(data, dict) else result
                expected = ("items",) if kind != "tcm" else ("active_protections", "pending_acceptance_notices",
                                                             "expiring_soon_signals", "expired_alert_signals")
                if not any(isinstance(payload.get(field), list) for field in expected):
                    return entries, f"{SOURCE_LABELS[kind]}上游未返回可用的日程数据。"
                for row in milestones(kind, payload, first, last):
                    entries[row["milestone_id"]] = row
                cursor = payload.get("next_cursor")
                total, returned = payload.get("total_in_window"), payload.get("returned_count")
                capped = isinstance(total, int) and isinstance(returned, int) and total > returned
                if not cursor and not any((payload.get("truncated"), payload.get("has_more"),
                                           capped)):
                    return entries, warning
                if not isinstance(cursor, str) or cursor in cursors:
                    break
                cursors.add(cursor)
                args = {**args, "cursor": cursor}
    except Exception:
        logger.warning("Calendar upstream request failed: source=%s", SOURCES[kind], exc_info=False)
        return entries, f"{SOURCE_LABELS[kind]}暂未取完，已返回成功取得的节点。"
    return entries, f"{SOURCE_LABELS[kind]}仅展示本次已取回的部分节点。" + warning


async def mobile_calendar(db, config, owner, first, last, kind):
    kinds = list(SOURCES) if kind == "all" else [kind] if kind in SOURCES else []
    coverage = []
    if kind in {"all", "reg"}:
        coverage.append("CDE 审评节点暂未接入全量月历。")
    if kind == "js":
        coverage.append("江苏节点暂缺可验证的属地数据。")
    entries = {}
    if kinds:
        effective = await asyncio.to_thread(config.effective, db)
        try:
            async with asyncio.timeout(32), connect_mcp(effective.settings) as transport:
                client = CachedMCP(transport, db, effective.settings, owner, effective.policy.cache_ttl_seconds)
                await client.list_tools()
                today = datetime.now(ZoneInfo("Asia/Shanghai")).date()
                for rows, warning in await asyncio.gather(*(fetch_source(client, item, first, last, today) for item in kinds)):
                    entries.update(rows)
                    if warning:
                        coverage.append(warning)
        except Exception:
            logger.warning("Calendar MCP connection or tool discovery failed")
            coverage.append("上游日程服务暂不可用，请稍后重试。")
    rows = sorted(entries.values(), key=lambda row: (row["date"], row["type"], row["title"], row["milestone_id"]))
    return Envelope(
        status="partial_coverage" if coverage else "normal", coverage_statement=" ".join(coverage),
        total=len(rows), data={"event_dates": sorted({row["date"] for row in rows}), "milestones": rows},
    )
