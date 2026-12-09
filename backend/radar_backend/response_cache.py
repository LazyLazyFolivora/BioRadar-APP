"""Bounded cache-aside with per-key rebuild locks and controlled origin fallback."""
from __future__ import annotations

import hashlib
import json
import logging
import threading
import time
from functools import lru_cache
from uuid import uuid4

from fastapi import HTTPException
from redis import Redis
from redis.exceptions import RedisError

logger = logging.getLogger(__name__)
UNLOCK = "if redis.call('get',KEYS[1]) == ARGV[1] then return redis.call('del',KEYS[1]) else return 0 end"


class ResponseCache:
    def __init__(self, url, namespace, max_bytes, origin_concurrency):
        self.client = Redis.from_url(url, socket_timeout=0.3, socket_connect_timeout=0.3, protocol=2)
        self.prefix, self.max_bytes = namespace + ":cache:", max_bytes
        self.origin = threading.BoundedSemaphore(origin_concurrency)

    def key(self, parts):
        return self.prefix + hashlib.sha256(json.dumps(parts, sort_keys=True, default=str).encode()).hexdigest()

    def get(self, key):
        try:
            raw = self.client.get(key)
            if raw and len(raw) <= self.max_bytes:
                return json.loads(raw)
        except (RedisError, ValueError):
            logger.debug("response_cache_miss_or_unavailable")
        return None

    def put(self, key, value, ttl):
        raw = json.dumps(value, ensure_ascii=False).encode()
        if len(raw) > self.max_bytes:
            return
        try:
            self.client.set(key, raw, ex=ttl)
        except RedisError:
            logger.debug("response_cache_write_unavailable")

    def remember(self, parts, ttl, loader):
        key = self.key(parts)
        cached = self.get(key)
        if cached is not None:
            return cached
        token, locked, available = uuid4().hex, False, True
        try:
            locked = bool(self.client.set(key+":loading", token, nx=True, ex=30))
        except RedisError:
            available = False
        if available and not locked:
            deadline = time.monotonic() + 2
            while time.monotonic() < deadline:
                time.sleep(0.05)
                cached = self.get(key)
                if cached is not None:
                    return cached
            raise HTTPException(503, "内容缓存正在刷新，请稍后重试", headers={"Retry-After": "2"})
        acquired = False
        try:
            acquired = self.origin.acquire(timeout=1)
            if not acquired:
                raise HTTPException(503, "内容读取繁忙，请稍后重试", headers={"Retry-After": "2"})
            value = loader()
            self.put(key, value, ttl)
            return value
        finally:
            if acquired:
                self.origin.release()
            if locked:
                try:
                    self.client.eval(UNLOCK, 1, key+":loading", token)
                except RedisError:
                    pass  # Expiring rebuild lock; never used for model admission.


@lru_cache(maxsize=8)
def _cache(url, namespace, max_bytes, concurrency):
    return ResponseCache(url, namespace, max_bytes, concurrency)


def cache_for(settings):
    if not settings.redis_cache_url:
        return None
    # Include DB identity to prevent two deployments sharing content by accident.
    namespace = settings.redis_namespace + ":" + hashlib.sha256(settings.database_url.encode()).hexdigest()[:16]
    return _cache(settings.redis_cache_url, namespace, settings.cache_max_bytes,
                  settings.cache_origin_concurrency)
