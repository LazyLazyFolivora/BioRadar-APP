"""Explicit operator initialization/reconciliation of shared model admission."""
import argparse
import json
import math
import sys

from redis.exceptions import AuthenticationError, NoPermissionError, RedisError

from .config import Configuration, Settings
from .model_admission import ModelAdmission
from .response_cache import cache_for
from .storage import Database


def coordination_summary(state, settings, stamp):
    """Read-only snapshot; never expose tickets, owners, endpoints or credentials."""
    limit, maximum = state["limit"], state["maximum"]
    if not (type(limit) is int and type(maximum) is int and 1 <= limit <= maximum <= 32):
        raise ValueError("Invalid capacity state")
    share = state["share"]
    if not isinstance(share, (int, float)) or not 0 < share < 1:
        raise ValueError("Invalid class share")
    if not isinstance(state["active"], dict) or not isinstance(state["waiting"], dict):
        raise ValueError("Invalid permit state")
    stale = 0
    for item in state["active"].values():
        touched = float(item["touched"])
        if not math.isfinite(touched):
            raise ValueError("Invalid heartbeat")
        stale += stamp - touched > settings.model_lease_seconds
    matched = maximum == settings.model_concurrency_max and share == settings.model_brief_share
    return {
        "status": "config_mismatch" if not matched else "reserved_stale" if stale else "ok",
        "limit": limit, "maximum": maximum, "active": len(state["active"]),
        "waiting": len(state["waiting"]), "stale": stale,
    }


def inspect_capacity(settings):
    """Diagnose Redis without initializing, resetting or issuing model requests."""
    result = {"ready": True, "mode": "concurrent" if settings.redis_coordination_url else "single_consumer",
              "cache": {"status": "disabled"}, "coordination": {"status": "disabled"}, "warnings": []}
    cache_id = None
    if settings.redis_cache_url:
        try:
            cache = cache_for(settings)
            cache_id = cache.client.info("server")["run_id"]
            result["cache"] = {"status": "ok"}
        except AuthenticationError:
            result["cache"] = {"status": "authentication_failed"}
            result["warnings"].append("缓存 Redis 认证失败：检查密码和 ACL 用户名，并确认 TOML 更新已写入 .env。")
        except NoPermissionError:
            result["cache"] = {"status": "permission_denied"}
            result["warnings"].append("缓存 Redis 用户缺少诊断所需权限；检查 ACL 命令授权。")
        except (RedisError, ValueError, KeyError):
            result["cache"] = {"status": "unavailable"}
            result["warnings"].append("缓存不可用，读取将受控回源；检查缓存 Redis 地址与认证。")
    if not settings.redis_coordination_url:
        return result
    gate = None
    try:
        gate = ModelAdmission(settings)
        if cache_id and cache_id == gate.client.info("server")["run_id"]:
            result["coordination"] = {"status": "shared_cache_instance"}
        elif gate.client.config_get("maxmemory-policy").get("maxmemory-policy") != "noeviction":
            result["coordination"] = {"status": "unsafe_eviction_policy"}
        else:
            persistence = gate.client.info("persistence")
            durable = bool(persistence.get("aof_enabled")) and persistence.get("aof_last_write_status") == "ok"
            if not durable:
                result["warnings"].append("协调 Redis 的 AOF 未启用或写入异常；生产环境必须先修复。")
            raw = gate.client.get(gate.key)
            if raw is None:
                result["coordination"] = {"status": "uninitialized"}
            else:
                stamp = gate.client.time()
                result["coordination"] = coordination_summary(json.loads(raw), settings, stamp[0] + stamp[1]/1e6)
            if not durable and settings.environment == "production":
                result["coordination"]["status"] = "persistence_unavailable"
    except AuthenticationError:
        result["coordination"] = {"status": "authentication_failed"}
        result["warnings"].append("协调 Redis 认证失败：检查密码和 ACL 用户名，并确认 TOML 更新已写入 .env。")
    except NoPermissionError:
        result["coordination"] = {"status": "permission_denied"}
        result["warnings"].append("协调 Redis 用户缺少诊断所需权限；检查 ACL 命令授权。")
    except RedisError:
        result["coordination"] = {"status": "unavailable"}
    except (ValueError, KeyError, TypeError, AttributeError):
        result["coordination"] = {"status": "invalid_config_or_state"}
    finally:
        if gate:
            gate.client.close()
    result["ready"] = result["coordination"]["status"] in {"ok", "reserved_stale"}
    if result["coordination"]["status"] == "reserved_stale":
        result["warnings"].append("失联调用仍占用并发名额，其余名额可继续使用；确认上游调用结束后再回收，不能直接清空协调状态。")
    if not result["ready"]:
        result["warnings"].append("模型并发协调未就绪；先修复连接或配置。初始化/重置前须停止消费者并确认上游调用已结束。")
    return result


def effective_settings(settings):
    db = Database.from_settings(settings)
    try:
        return Configuration(settings).effective(db).settings
    finally:
        db.close()


def run():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("action", choices=["init", "status", "check", "reset"])
    parser.add_argument("--upstream-idle", action="store_true",
                        help="Confirm all consumers are stopped and remote inference has ended")
    args = parser.parse_args()
    settings = effective_settings(Settings())
    if args.action in {"check", "status"}:
        result = inspect_capacity(settings)
        print(json.dumps(result, ensure_ascii=False, indent=2))
        if not result["ready"]:
            raise SystemExit(1)
        return
    if not settings.redis_coordination_url:
        parser.error("RADAR_REDIS_COORDINATION_URL is required")
    gate = ModelAdmission(settings)
    try:
        cache = cache_for(settings)
        if cache and cache.client.info("server")["run_id"] == gate.client.info("server")["run_id"]:
            parser.error("Cache and coordination must use separate Redis instances, not just different DBs")
        if not args.upstream_idle:
            parser.error("Stop consumers and confirm remote inference is idle; then pass --upstream-idle")
        created = gate.initialize(reset=args.action == "reset")
        print("Coordination initialized" if created else "Already initialized; unchanged")
    finally:
        gate.client.close()


def main():
    try:
        run()
    except AuthenticationError:
        print("Redis 认证失败：检查密码/ACL 用户名；TOML 独立密码字段填写原文，URL 内的密码需编码。", file=sys.stderr)
        raise SystemExit(1) from None
    except NoPermissionError:
        print("Redis 用户权限不足：请检查 ACL 的命令和 key 授权。", file=sys.stderr)
        raise SystemExit(1) from None
    except Exception as exc:
        print(f"容量检查失败（{type(exc).__name__}）；请检查 .env、数据库和 Redis 配置。连接凭据不回显。", file=sys.stderr)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
