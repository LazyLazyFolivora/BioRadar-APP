"""Shared, fail-closed model admission. Active permits never expire automatically."""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import json
import random
import time
from contextvars import ContextVar
from uuid import uuid4

from redis import Redis, WatchError
from redis.exceptions import RedisError

from .config import DEEPSEEK_BASE
from .errors import PipelineError

research_identity = ContextVar("research_identity", default=("interactive", "topic"))


def initial_state(settings, now):
    return dict(active={}, waiting={}, users={}, sequence=0, limit=settings.model_concurrency_initial,
                window=now, completed=0, errors=0, duration=0, previous_latency=0,
                maximum=settings.model_concurrency_max, share=settings.model_brief_share)


def transition(state, action, ticket, owner, kind, now, settings, *, failed=False, duration=0):
    """Pure transition under Redis WATCH/MULTI; counts user occupancy across classes."""
    if state["maximum"] != settings.model_concurrency_max or state["share"] != settings.model_brief_share:
        raise PipelineError("coordination_config_changed", "并发配置改变，请停止消费者后重新初始化协调器")
    if action == "release":
        if ticket in state["active"]:
            del state["active"][ticket]
            state["completed"] += 1
            state["errors"] += int(failed)
            state["duration"] += duration
        state["waiting"].pop(ticket, None)
        return True
    if action == "cancel":
        state["waiting"].pop(ticket, None)
        return True
    if action == "abort_acquire":
        # Only used before yielding to HTTP, after the acquisition thread finished.
        state["active"].pop(ticket, None)
        state["waiting"].pop(ticket, None)
        return True
    if action == "touch":
        if ticket not in state["active"]:
            raise PipelineError("coordination_lost", "模型并发凭证丢失，暂停新增调用")
        state["active"][ticket]["touched"] = now
        return True
    if ticket in state["active"]:
        return True  # Idempotent after an ambiguous Redis response.
    # A lost heartbeat is not proof that remote inference ended. Keep that slot
    # occupied, while allowing other requests to use the remaining capacity.
    state["waiting"] = {k: v for k, v in state["waiting"].items() if now - v["touched"] < 30}
    state["waiting"].setdefault(ticket, dict(owner=owner, kind=kind, entered=now, touched=now))
    state["waiting"][ticket]["touched"] = now
    if now - state["window"] >= settings.model_adjust_seconds:
        n = state["completed"]
        latency = state["duration"] / n if n else 0
        previous = state["previous_latency"]
        if n and (state["errors"] / n > 0.05 or (previous and latency > previous * 1.5)):
            state["limit"] = max(1, state["limit"] - 2)
        elif n >= 4 and len(state["active"]) >= state["limit"] and (not previous or latency <= previous * 1.25):
            state["limit"] = min(state["maximum"], state["limit"] + 2)
        if n:
            state["previous_latency"] = latency
        state.update(window=now, completed=0, errors=0, duration=0)
    # Retained uncertain calls cannot release themselves. A lowered limit must
    # leave room for a live request, or there will be no completions to recover
    # admission. Retained calls still count toward the configured hard maximum.
    reserved = sum(now - item["touched"] > settings.model_lease_seconds
                   for item in state["active"].values())
    state["limit"] = min(state["maximum"], max(state["limit"], reserved + 1))
    if len(state["active"]) >= state["limit"]:
        return False
    counts, kinds = {}, {"brief": 0, "topic": 0}
    for item in state["active"].values():
        counts[item["owner"]] = counts.get(item["owner"], 0) + 1
        kinds[item["kind"]] += 1
    waiting_kinds = {v["kind"] for v in state["waiting"].values()}
    chosen_kind = next(iter(waiting_kinds))
    if len(waiting_kinds) == 2:
        chosen_kind = "brief" if kinds["brief"] / state["share"] <= kinds["topic"] / (1-state["share"]) else "topic"
    candidates = [(k, v) for k, v in state["waiting"].items() if v["kind"] == chosen_kind]
    chosen, item = min(candidates, key=lambda kv: (
        counts.get(kv[1]["owner"], 0), state["users"].get(kv[1]["owner"], 0), kv[1]["entered"], kv[0]
    ))
    if chosen != ticket:
        return False
    state["sequence"] += 1
    state["users"][owner] = state["sequence"]
    state["active"][ticket] = item
    del state["waiting"][ticket]
    live = {v["owner"] for v in [*state["active"].values(), *state["waiting"].values()]}
    state["users"] = {k: v for k, v in state["users"].items() if k in live}
    return True


class ModelAdmission:
    def __init__(self, settings):
        self.settings = settings
        self.client = Redis.from_url(settings.redis_coordination_url, socket_timeout=2,
                                     socket_connect_timeout=2, decode_responses=True, protocol=2)
        # Both official URL forms use the same provider quota.
        origin = settings.llm_base_url.rstrip("/")
        if origin == DEEPSEEK_BASE + "/v1":
            origin = DEEPSEEK_BASE
        endpoint = hashlib.sha256(origin.encode()).hexdigest()[:24]
        self.key = f"{settings.redis_namespace}:coord:{endpoint}"

    def initialize(self, *, reset=False):
        if self.client.config_get("maxmemory-policy").get("maxmemory-policy") != "noeviction":
            raise ValueError("Coordination Redis requires maxmemory-policy noeviction")
        stamp = self.client.time()[0]
        value = json.dumps(initial_state(self.settings, stamp))
        return self.client.set(self.key, value, nx=not reset)

    def step(self, action, ticket, owner, kind, **kwargs):
        try:
            for attempt in range(40):
                with self.client.pipeline() as pipe:
                    try:
                        pipe.watch(self.key)
                        raw = pipe.get(self.key)
                        if raw is None:
                            raise PipelineError("coordination_uninitialized", "模型协调器未初始化或状态丢失，暂停模型调用")
                        now = self.client.time()
                        state = json.loads(raw)
                        result = transition(state, action, ticket, owner, kind,
                                            now[0] + now[1]/1e6, self.settings, **kwargs)
                        pipe.multi()
                        pipe.set(self.key, json.dumps(state))
                        pipe.execute()
                        return result
                    except WatchError:
                        # Desynchronize simultaneous acquire/release transactions.
                        # Immediate retries can exhaust the whole budget at 32 slots.
                        time.sleep(random.uniform(0.001, min(0.05, 0.002 * (attempt + 1))))
                        continue
            raise PipelineError("coordination_busy", "并发协调繁忙，请稍后重试", retryable=True)
        except RedisError:
            raise PipelineError("coordination_unavailable", "Redis 并发协调不可用，未放行新增模型请求", retryable=True) from None

    @contextlib.asynccontextmanager
    async def permit(self):
        ticket = uuid4().hex
        owner, kind = research_identity.get()
        pending = None
        try:
            while True:
                pending = asyncio.create_task(asyncio.to_thread(self.step, "acquire", ticket, owner, kind))
                if await asyncio.shield(pending):
                    break
                await asyncio.sleep(0.2)
        except BaseException:
            # Cancellation cannot stop a Redis transaction already running in a thread.
            # Join it before cleanup so it cannot commit a permit after we remove it.
            if pending is not None:
                with contextlib.suppress(Exception):
                    await pending
            with contextlib.suppress(Exception):
                await asyncio.to_thread(self.step, "abort_acquire", ticket, owner, kind)
            raise
        async def heartbeat():
            while True:
                await asyncio.sleep(self.settings.model_lease_seconds / 3)
                await asyncio.to_thread(self.step, "touch", ticket, owner, kind)
        pulse = asyncio.create_task(heartbeat())
        started = time.monotonic()
        failed, uncertain = False, False
        try:
            yield
        except BaseException as exc:
            import httpx
            failed = True
            uncertain = isinstance(exc, (asyncio.CancelledError, httpx.TransportError))
            raise
        finally:
            pulse.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await pulse
            # A transport timeout/cancellation may leave remote inference running.
            # Keep its permit for explicit reconciliation rather than overbook.
            if not uncertain:
                await asyncio.to_thread(self.step, "release", ticket, owner, kind,
                                        failed=failed, duration=time.monotonic()-started)


@contextlib.asynccontextmanager
async def model_permit(settings):
    if not settings.redis_coordination_url:
        yield  # Legacy single-worker deployment, explicitly disabled in configuration.
        return
    gate = ModelAdmission(settings)
    try:
        async with gate.permit():
            yield
    finally:
        await asyncio.to_thread(gate.client.close)
