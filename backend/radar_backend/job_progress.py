"""Lease-scoped generation progress and payload-free upstream diagnostics."""

from __future__ import annotations

import asyncio
import logging
import time
from contextlib import asynccontextmanager, contextmanager
from contextvars import ContextVar
from datetime import datetime, timezone

logger = logging.getLogger(__name__)
MAX_EVENTS = 24
current_progress: ContextVar[JobProgress | None] = ContextVar("current_progress", default=None)
current_activity: ContextVar[str] = ContextVar("current_activity", default="")


def timestamp():
    return datetime.now(timezone.utc).isoformat()


class JobProgress:
    def __init__(self, job_id, attempt, save):
        self.job_id = job_id
        self.attempt = attempt
        self.save = save
        self.call_id = 0
        self.inflight = {}
        self.stage_clock = time.monotonic()
        self.state = {
            "stage": "starting", "stage_started_at": timestamp(), "active_call": None,
            "last_progress_at": None, "last_progress": "", "events": [],
            "calls": {"mcp": 0, "model": 0},
        }

    def resume_budget(self, previous, limit, current_time):
        from copy import deepcopy
        for field in ("calls", "duration_ms", "reading", "tokens"):
            if field in previous:
                self.state[field] = deepcopy(previous[field])
        started = previous.get("budget_started_at", current_time)
        self.state.update(budget_started_at=started, task_limit_seconds=limit)
        return max(0, limit - max(0, current_time - started))

    def log(self, event, **fields):
        logger.info(
            "job_id=%s attempt=%s stage=%s event=%s %s",
            self.job_id, self.attempt, self.state["stage"], event,
            " ".join(f"{key}={value}" for key, value in fields.items()),
        )

    async def event(self, message, *, channel="stage", duration_ms=None, outcome="ok"):
        at = timestamp()
        entry = {"at": at, "message": message, "channel": channel, "outcome": outcome, "duration_ms": duration_ms}
        self.state.update(
            last_progress=message, last_progress_at=at, events=[*self.state["events"], entry][-MAX_EVENTS:]
        )
        await self.save(self.state)

    async def stage(self, stage, message):
        self.log("stage_finished", duration_ms=round((time.monotonic() - self.stage_clock) * 1000))
        self.stage_clock = time.monotonic()
        self.state.update(stage=stage, stage_started_at=timestamp())
        self.log("stage_started")
        await self.event(message)


async def report_stage(stage, message):
    if progress := current_progress.get():
        await progress.stage(stage, message)


async def report_progress(message):
    if progress := current_progress.get():
        await progress.event(message)


@contextmanager
def progress_activity(activity):
    token = current_activity.set(activity)
    try:
        yield
    finally:
        current_activity.reset(token)


@asynccontextmanager
async def observe_call(channel, operation, *, track=True):
    progress = current_progress.get()
    if not progress:
        yield
        return
    progress.call_id += 1
    call_id = progress.call_id
    activity = current_activity.get()
    fields = dict(call_id=call_id, upstream=channel, operation=operation, activity=activity or "-")
    started = time.monotonic()
    progress.log("call_started", **fields)
    if track:
        progress.state["calls"][channel] += 1
        progress.state["active_call"] = {
            "channel": channel, "operation": operation, "activity": activity, "started_at": timestamp(),
        }
        progress.inflight[call_id] = progress.state["active_call"]
        await progress.save(progress.state)
    outcome = "ok"
    error_type = "-"
    try:
        yield
    except asyncio.CancelledError:
        outcome = "cancelled"
        raise
    except Exception as exc:
        outcome = "error"
        error_type = getattr(exc, "code", type(exc).__name__)
        raise
    finally:
        elapsed_ms = round((time.monotonic() - started) * 1000)
        if track:
            totals = progress.state.setdefault("duration_ms", {})
            totals[channel] = totals.get(channel, 0) + elapsed_ms
        progress.log("call_finished", **fields, outcome=outcome, duration_ms=elapsed_ms, error_type=error_type)
        if track:
            progress.inflight.pop(call_id, None)
            progress.state["active_call"] = next(iter(progress.inflight.values()), None)
            label = "MCP" if channel == "mcp" else "模型"
            name = {"initialize": "建立连接", "list_tools": "加载工具", "completion": "生成"}.get(operation, operation)
            context = {"research_decision": "研究决策", "reading_material": "回读材料", "context_compaction": "整理上下文"}
            if activity in context:
                name = context[activity]
            action = {"ok": "已返回", "error": "失败", "cancelled": "已中断"}[outcome]
            await progress.event(f"{label} · {name} {action}", channel=channel,
                                 duration_ms=elapsed_ms, outcome=outcome)


def close_progress(result, message, outcome, at):
    progress = result.get("progress")
    if not progress:
        return {}
    moment = at.isoformat()
    entry = {"at": moment, "message": message, "channel": "stage", "outcome": outcome, "duration_ms": None}
    return {"progress": {**progress, "active_call": None, "stage_finished_at": moment,
                         "last_progress_at": moment, "last_progress": message,
                         "events": [*progress.get("events", []), entry][-MAX_EVENTS:]}}
