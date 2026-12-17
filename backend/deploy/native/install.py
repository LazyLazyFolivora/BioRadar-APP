"""Native one-command deployment. Configuration is data, never shell code."""

from __future__ import annotations

import argparse
import hashlib
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import time
from pathlib import Path
from urllib.parse import quote, urlsplit
from urllib.request import ProxyHandler, build_opener

SOURCE = Path(__file__).resolve().parents[2]
MARKER = "# Managed by BioRadar native installer"
SERVICE_POOL_FIELDS = {
    f"{role}_{key}": bounds
    for role in ("api", "worker")
    for key, bounds in {
        "db_pool_size": (1, 50),
        "db_max_overflow": (0, 50),
        "db_pool_timeout_seconds": (1, 120),
    }.items()
}
REDIS_DEFAULTS = {
    "cache_url": "", "coordination_url": "", "namespace": "bioradar",
    "cache_username": "", "cache_password": "", "coordination_username": "", "coordination_password": "",
    "cache_ttl_seconds": 60, "cache_max_bytes": 1048576, "cache_origin_concurrency": 8,
}


def authenticated_redis_url(redis, role):
    url = redis[role + "_url"]
    username, password = redis[role + "_username"], redis[role + "_password"]
    if not username and not password:
        return url  # Keep existing, already encoded URL credentials unchanged.
    parsed = urlsplit(url)
    credentials = quote(username, safe="") + ":" + quote(password, safe="")
    return parsed._replace(netloc=credentials + "@" + parsed.netloc).geturl()
CAPACITY_DEFAULTS = {
    "worker_concurrency": 40, "running_jobs_limit": 64, "running_jobs_per_user": 32,
    "model_concurrency_initial": 20, "model_concurrency_max": 32, "model_brief_share": 0.3,
    "model_adjust_seconds": 30, "model_lease_seconds": 120,
}
CAPACITY_BOUNDS = {
    "worker_concurrency": (1, 256), "running_jobs_limit": (2, None), "running_jobs_per_user": (1, None),
    "model_concurrency_initial": (1, 32), "model_concurrency_max": (1, 32),
    "model_adjust_seconds": (5, None), "model_lease_seconds": (30, None),
}


def capacity_env_values(config):
    values = {}
    if "redis" in config:
        redis = REDIS_DEFAULTS | config["redis"]
        for key, value in redis.items():
            if key.endswith(("_username", "_password")):
                continue
            if key in {"cache_url", "coordination_url"}:
                value = authenticated_redis_url(redis, key.removesuffix("_url"))
            prefix = "RADAR_REDIS_" if key in {"cache_url", "coordination_url", "namespace"} else "RADAR_"
            values[prefix + key.upper()] = value
    if "capacity" in config:
        values.update({"RADAR_" + key.upper(): value for key, value in (CAPACITY_DEFAULTS | config["capacity"]).items()})
    return values


def validate_capacity(config):
    for section, defaults in (("redis", REDIS_DEFAULTS), ("capacity", CAPACITY_DEFAULTS)):
        require(isinstance(config.get(section, {}), dict), f"{section} 必须为配置分组")
        require(config.get(section, {}).keys() <= defaults.keys(), f"{section} 包含未知字段")
    redis = REDIS_DEFAULTS | config.get("redis", {})
    capacity = CAPACITY_DEFAULTS | config.get("capacity", {})
    for role in ("cache", "coordination"):
        for suffix in ("username", "password"):
            value = redis[role + "_" + suffix]
            require(isinstance(value, str) and not any(c in value for c in ("\n", "\r", "\x00")), f"redis.{role}_{suffix} 必须为单行字符串")
        if redis[role + "_username"] or redis[role + "_password"]:
            require(bool(redis[role + "_url"]), f"设置 redis.{role} 认证时必须填写对应 URL")
    endpoints = []
    for key in ("cache_url", "coordination_url"):
        value = redis[key]
        require(isinstance(value, str) and not any(c in value for c in ("\n", "\r", "\x00", "${")), f"redis.{key} 必须为单行地址")
        if not value:
            continue
        try:
            parsed = urlsplit(value)
            valid = (parsed.scheme in {"redis", "rediss"} and parsed.hostname and not parsed.fragment
                     and not parsed.query and re.fullmatch(r"/(?:[0-9]+)?", parsed.path or "/")
                     and (parsed.port is None or 1 <= parsed.port <= 65535))
            endpoint = (parsed.hostname.lower() if parsed.hostname else None, parsed.port or 6379)
        except ValueError:
            valid = False
        require(valid, f"redis.{key} 必须是 redis(s)://地址/数据库编号；凭据请 URL 编码，不支持查询参数")
        role = key.removesuffix("_url")
        require(not ((redis[role + "_username"] or redis[role + "_password"])
                     and (parsed.username is not None or parsed.password is not None)),
                f"redis.{role} 请在独立字段或 URL 中选择一种认证方式，不能混填")
        endpoints.append(endpoint)
    require(len(endpoints) < 2 or endpoints[0] != endpoints[1], "缓存与协调必须使用独立 Redis 实例，仅改变 DB 编号或认证不够")
    require(isinstance(redis["namespace"], str) and re.fullmatch(r"[A-Za-z0-9_-]{1,60}", redis["namespace"]), "redis.namespace 格式无效")
    for key, lower in (("cache_ttl_seconds", 1), ("cache_max_bytes", 1024), ("cache_origin_concurrency", 1)):
        require(type(redis[key]) is int and redis[key] >= lower, f"redis.{key} 不在允许范围")
    for key, (lower, upper) in CAPACITY_BOUNDS.items():
        value = capacity[key]
        require(type(value) is int and value >= lower and (upper is None or value <= upper), f"capacity.{key} 不在允许范围")
    share = capacity["model_brief_share"]
    require(type(share) in {float, int} and 0 < share < 1, "capacity.model_brief_share 必须在 0 与 1 之间")
    require(capacity["model_concurrency_initial"] <= capacity["model_concurrency_max"], "初始模型并发不能大于最大并发")
    require(capacity["running_jobs_per_user"] < capacity["running_jobs_limit"], "必须为其他用户保留运行任务容量")


class DeployError(Exception):
    pass


def require(ok, message):
    if not ok:
        raise DeployError(message)


def validate(config, *, prepare=False):
    schema = {
        "deployment": {"install_dir", "service_user", "install_packages", "check_upstreams"},
        "database": {"mode", "host", "port", "name", "user", "password", "sslmode"},
        "app": {"environment", "host", "port", "auth_secret", "cors_origins"},
        "login": {"username", "password"},
        "admin": {"username", "password"},
        "mcp": {"url", "token"},
        "llm": {
            "base_url",
            "model",
            "tokenize_url",
            "api_key",
            "context_window",
            "work_tokens",
            "output_tokens",
            "timeout_seconds",
            "json_mode",
        },
        "resources": {
            "api_limit_concurrency",
            "db_pool_size",
            "db_max_overflow",
            "db_pool_timeout_seconds",
            "api_memory_max",
            "worker_memory_max",
            "api_cpu_percent",
            "worker_cpu_percent",
        },
        "https": {"enabled", "domain", "certificate", "certificate_key"},
    }
    require(set(schema) <= set(config) <= set(schema) | {"redis", "capacity", "dashboard", "app_updates"}, "配置分组缺失或未知，请对照 deploy.toml.example")
    updates = config.get("app_updates", {})
    require(isinstance(updates, dict) and updates.keys() <= {"directory", "max_apk_mb"}, "app_updates 包含未知字段")
    updates_dir = updates.get("directory", "var/app-updates")
    require(isinstance(updates_dir, str) and bool(updates_dir.strip()) and not any(c in updates_dir for c in ("\n", "\r", "\x00", "${")),
            "app_updates.directory 必须为有效路径")
    apk_limit = updates.get("max_apk_mb", 256)
    require(type(apk_limit) is int and 1 <= apk_limit <= 256, "app_updates.max_apk_mb 必须在 1–256 之间")
    dashboard = config.get("dashboard", {})
    require(isinstance(dashboard, dict) and dashboard.keys() <= {"data_file", "store_dir"}, "dashboard 包含未知字段")
    for value in dashboard.values():
        require(isinstance(value, str) and bool(value.strip()) and not any(c in value for c in ("\n", "\r", "\x00", "${")),
                "dashboard 路径必须为非空字符串，不能包含换行或变量插值")
    validate_capacity(config)
    for section, keys in schema.items():
        optional = SERVICE_POOL_FIELDS.keys() if section == "resources" else set()
        require(
            isinstance(config[section], dict) and keys <= config[section].keys() <= keys | optional,
            f"{section} 字段缺失或未知，请对照模板",
        )
    for section, keys in schema.items():
        if prepare and section == "admin":
            continue
        for key in keys:
            value = config[section][key]
            if isinstance(value, str):
                require(
                    not any(c in value for c in ("\n", "\r", "\x00", "${")),
                    f"{section}.{key} 不允许换行、NUL 或变量插值",
                )
                require(not value.startswith(("CHANGE_", "replace-")), f"请填写 {section}.{key}")
    for section, key in (
        ("deployment", "install_packages"),
        ("deployment", "check_upstreams"),
        ("https", "enabled"),
    ):
        require(type(config[section][key]) is bool, f"{section}.{key} 必须为布尔值")
    deployment, db, app, llm, resources = (
        config[k] for k in ("deployment", "database", "app", "llm", "resources")
    )
    root = deployment["install_dir"]
    require(
        isinstance(root, str) and re.fullmatch(r"/(?:opt|srv)/[A-Za-z0-9_-]+", root),
        "install_dir 必须为 /opt/名称 或 /srv/名称",
    )
    require(
        re.fullmatch(r"[a-z_][a-z0-9_-]{0,30}", deployment["service_user"])
        and deployment["service_user"] not in {"root", "postgres", "www-data"},
        "service_user 请使用独立的普通服务账号",
    )
    require(db["mode"] in {"local", "existing"}, "database.mode 必须为 local 或 existing")
    if prepare:
        require(db["mode"] == "existing", '准备环境请设置 database.mode = "existing"')
    for key in ("name", "user"):
        require(
            isinstance(db[key], str)
            and re.fullmatch(r"[a-z_][a-z0-9_]{0,62}", db[key])
            and (db[key] not in {"postgres", "template0", "template1"} or (prepare and key == "user")),
            f"database.{key} 必须是独立业务库/用户标识",
        )
    require(
        isinstance(db["host"], str) and re.fullmatch(r"[A-Za-z0-9.:-]+", db["host"]), "database.host 无效"
    )
    require(
        db["mode"] != "local" or db["host"] in {"127.0.0.1", "localhost"}, "local 数据库仅支持本机回环地址"
    )
    require(
        db["sslmode"] in {"disable", "prefer", "require", "verify-ca", "verify-full"}, "database.sslmode 无效"
    )
    require(app["environment"] in {"development", "production"}, "app.environment 无效")
    require(app["host"] in {"127.0.0.1", "0.0.0.0"}, "app.host 仅支持 127.0.0.1 或 0.0.0.0")
    require(
        isinstance(app["auth_secret"], str) and len(app["auth_secret"]) >= 32, "app.auth_secret 至少 32 字符"
    )
    if db["mode"] == "existing":
        require(isinstance(db["password"], str), "database.password 必须为字符串")
    else:
        require(isinstance(db["password"], str) and len(db["password"]) >= 12, "database.password 至少 12 字符")
    accounts = ("login",) if prepare else ("login", "admin")
    for section in accounts:
        require(
            isinstance(config[section]["password"], str) and len(config[section]["password"]) >= 12,
            f"{section}.password 至少 12 字符",
        )
    for section in accounts:
        require(
            isinstance(config[section]["username"], str)
            and re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", config[section]["username"]),
            f"{section}.username 无效",
        )
    bounds = [
        ("database", "port", 1, 65535),
        ("app", "port", 1, 65535),
        ("resources", "api_limit_concurrency", 8, 10000),
        ("resources", "db_pool_size", 1, 50),
        ("resources", "db_max_overflow", 0, 50),
        ("resources", "db_pool_timeout_seconds", 1, 120),
        ("resources", "api_cpu_percent", 0, 6400),
        ("resources", "worker_cpu_percent", 0, 6400),
        ("llm", "context_window", 2048, None),
        ("llm", "work_tokens", 0, None),
        ("llm", "output_tokens", 256, None),
        ("llm", "timeout_seconds", 0, None),
    ]
    bounds.extend(
        ("resources", key, *limits) for key, limits in SERVICE_POOL_FIELDS.items() if key in resources
    )
    for section, key, lower, upper in bounds:
        require(
            type(config[section][key]) is int and lower <= config[section][key] and (upper is None or config[section][key] <= upper),
            f"{section}.{key} 不在允许范围",
        )
    require(llm["output_tokens"] < (llm["work_tokens"] or llm["context_window"]) <= llm["context_window"], "模型 token 预算顺序不正确；work_tokens=0 使用完整窗口")
    require(llm["json_mode"] in {"json_schema", "json_object"}, "llm.json_mode 无效")
    require(isinstance(llm["model"], str) and llm["model"].strip(), "llm.model 不能为空")
    require(isinstance(llm["api_key"], str), "llm.api_key 必须为字符串")
    require(isinstance(config["mcp"]["token"], str) and config["mcp"]["token"].strip(), "mcp.token 不能为空")
    for section, key in (("mcp", "url"), ("llm", "base_url"), ("llm", "tokenize_url")):
        parsed = urlsplit(config[section][key])
        require(
            parsed.scheme in {"http", "https"}
            and parsed.hostname
            and not parsed.username
            and not parsed.password
            and not parsed.query
            and not parsed.fragment,
            f"{section}.{key} 必须是无嵌入凭据的 HTTP(S) 地址",
        )
        try:
            parsed.port
        except ValueError:
            raise DeployError(f"{section}.{key} 端口无效") from None
    require(
        isinstance(app["cors_origins"], list)
        and all(
            isinstance(v, str) and re.fullmatch(r"https?://[A-Za-z0-9.:-]+", v) for v in app["cors_origins"]
        ),
        "cors_origins 必须为 HTTP(S) Origin 数组",
    )
    for key in ("api_memory_max", "worker_memory_max"):
        require(
            isinstance(resources[key], str)
            and (not resources[key] or re.fullmatch(r"[1-9][0-9]*[KMG]?", resources[key])),
            f"resources.{key} 格式示例 768M，留空表示不限制",
        )
    https = config["https"]
    if https["enabled"]:
        require(
            isinstance(https["domain"], str)
            and re.fullmatch(r"[A-Za-z0-9](?:[A-Za-z0-9.-]*[A-Za-z0-9])?", https["domain"]),
            "https.domain 仅填写域名",
        )
        for key in ("certificate", "certificate_key"):
            require(
                isinstance(https[key], str)
                and re.fullmatch(r"/[A-Za-z0-9_./-]+", https[key])
                and ".." not in Path(https[key]).parts,
                f"https.{key} 必须是绝对路径且无特殊字符",
            )
    return config


def load_config(path, *, prepare=False, capacity_only=False):
    import tomllib

    try:
        config = tomllib.loads(path.read_text("utf-8-sig"))
        if capacity_only:
            require({"redis", "capacity"} <= config.keys(), "更新容量配置需要显式填写 [redis] 和 [capacity]")
            validate_capacity(config)
            return config
        return validate(config, prepare=prepare)
    except (OSError, ValueError, TypeError) as exc:
        raise DeployError(
            f"无法解析配置文件，请检查路径、TOML 语法与字段类型（{type(exc).__name__}）"
        ) from None


def password_hash(password):
    salt = os.urandom(16).hex()
    value = hashlib.pbkdf2_hmac("sha256", password.encode(), bytes.fromhex(salt), 600000).hex()
    return f"pbkdf2_sha256${salt}${value}"


def env_values(c):
    db, app, llm, r = (c[k] for k in ("database", "app", "llm", "resources"))
    host = f"[{db['host']}]" if ":" in db["host"] else db["host"]
    values = {
        "RADAR_ENVIRONMENT": app["environment"],
        "RADAR_API_HOST": app["host"],
        "RADAR_API_PORT": app["port"],
        "RADAR_DATABASE_URL": f"postgresql+psycopg://{quote(db['user'], safe='')}:{quote(db['password'], safe='')}@{host}:{db['port']}/{db['name']}?sslmode={db['sslmode']}",
        "RADAR_AUTH_SECRET": app["auth_secret"],
        "RADAR_AUTH_USERS": {}
        if app["environment"] == "production"
        else {
            c["login"]["username"]: {
                "user_id": c["login"]["username"],
                "password_hash": password_hash(c["login"]["password"]),
            }
        },
        "RADAR_CORS_ORIGINS": app["cors_origins"],
        "RADAR_MCP_MODE": "http",
        "RADAR_MCP_URL": c["mcp"]["url"],
        "BIORADAR_MCP_STUDENT_TOKEN": c["mcp"]["token"],
        "RADAR_MCP_HEADERS": {},
        "RADAR_LLM_MODE": "openai",
        "RADAR_API_LIMIT_CONCURRENCY": r["api_limit_concurrency"],
        "RADAR_API_TIMEOUT_KEEP_ALIVE_SECONDS": 5,
        "RADAR_DB_POOL_SIZE": r["db_pool_size"],
        "RADAR_DB_MAX_OVERFLOW": r["db_max_overflow"],
        "RADAR_DB_POOL_TIMEOUT_SECONDS": r["db_pool_timeout_seconds"],
    }
    values.update({"RADAR_" + key.upper(): r[key] for key in SERVICE_POOL_FIELDS if key in r})
    values.update({"RADAR_LLM_" + key.upper(): value for key, value in llm.items()})
    values.update(capacity_env_values(c))
    values.update({"RADAR_DASHBOARD_" + key.upper(): value for key, value in c.get("dashboard", {}).items()})
    if "app_updates" in c:
        values["RADAR_APP_UPDATES_DIR"] = c["app_updates"].get("directory", "var/app-updates")
        values["RADAR_APP_UPDATE_MAX_APK_MB"] = c["app_updates"].get("max_apk_mb", 256)
    return values


def check_capacity_env_owner(env_file):
    require(env_file.is_file() and not env_file.is_symlink(), "需要现有普通 backend/.env 文件")
    if os.name != "nt":
        require(os.geteuid() == env_file.stat().st_uid, "请用 .env 所属账号更新容量配置，避免 sudo 改变文件所有者")


def update_capacity_env(values, env_file):
    """Run with the project's venv; replace only allowlisted settings atomically."""
    from dotenv import set_key

    allowed = capacity_env_values({"redis": {}, "capacity": {}}).keys()
    require(isinstance(values, dict) and values.keys() == allowed, "容量配置字段不完整或包含未知字段")
    check_capacity_env_owner(env_file)
    original = env_file.read_text("utf-8")
    fd, filename = tempfile.mkstemp(prefix=".capacity-", dir=env_file.parent)
    temporary = Path(filename)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as stream:
            stream.write(original)
        for key, value in values.items():
            require(type(value) in {str, int, float} and not any(c in str(value) for c in ("\n", "\r", "\x00", "${")), "容量配置值格式无效")
            set_key(temporary, key, str(value), quote_mode="always")
        backup = env_file.with_name(".env.capacity-backup-" + str(time.time_ns()))
        backup_fd = os.open(backup, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600)
        with os.fdopen(backup_fd, "w", encoding="utf-8") as stream:
            stream.write(original)
        temporary.chmod(0o600)
        temporary.replace(env_file)
    finally:
        temporary.unlink(missing_ok=True)
    print("已备份 .env 并仅更新 Redis/容量字段；重启后生效。请运行容量检查。")


def dotenv(values):
    lines = []
    for key, value in values.items():
        value = json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else str(value)
        lines.append(key + "='" + value.replace("\\", "\\\\").replace("'", "\\'") + "'")
    return "\n".join(lines) + "\n"


def prepare_environment(config, *, create_database=False):
    import venv

    environment = SOURCE / ".venv"
    python = environment / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
    if not environment.exists():
        venv.create(environment, with_pip=True)
    require(python.is_file(), "已有 .venv 不完整，请移走后重试")
    version_check = subprocess.run(
        [python, "-c", "import sys; sys.exit(sys.version_info < (3, 12))"], cwd=SOURCE
    )
    require(version_check.returncode == 0, "已有 .venv 需要 Python 3.12+，请移走旧环境后重试")
    for arguments in (("-r", "requirements.runtime.lock"), ("--no-deps", "-e", ".")):
        result = subprocess.run([python, "-m", "pip", "install", *arguments], cwd=SOURCE)
        require(result.returncode == 0, "安装 Python 依赖失败，请查看上方 pip 输出")

    if create_database:
        result = subprocess.run(
            [python, Path(__file__).resolve(), "--create-database-from-stdin"],
            input=json.dumps(config["database"]), text=True, cwd=SOURCE,
        )
        require(result.returncode == 0, "数据库未准备完成，请查看上方提示")

    env_file = SOURCE / ".env"
    try:
        with env_file.open("x", encoding="utf-8", newline="\n") as config_file:
            config_file.write(dotenv(env_values(config)))
    except FileExistsError:
        print("已保留现有 backend/.env；如需调整连接，请编辑该文件。")
    else:
        print("已生成 backend/.env。")
    print("Python 环境已准备完成：" + str(environment))


def create_postgres_database(name, connection_args):
    import psycopg
    from psycopg import errors, sql

    args = {**connection_args, "dbname": "postgres", "autocommit": True}
    args.setdefault("connect_timeout", 10)
    try:
        with psycopg.connect(**args) as connection:
            exists = connection.execute("SELECT 1 FROM pg_database WHERE datname = %s", (name,)).fetchone()
            if exists:
                print(f"数据库 {name} 已存在。")
                return
            try:
                connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
            except errors.DuplicateDatabase:
                print(f"数据库 {name} 已存在。")
            else:
                print(f"已创建数据库 {name}。")
    except errors.InsufficientPrivilege as exc:
        raise DeployError("当前账号没有建库权限，请让数据库管理员创建目标库并将所有者设为应用账号。") from exc
    except psycopg.OperationalError as exc:
        raise DeployError("无法连接 PostgreSQL 的 postgres 维护库，请检查地址、账号密码、SSL 和 CONNECT 权限。") from exc


def ensure_startup_database():
    import psycopg
    from sqlalchemy.engine import make_url

    from radar_backend.config import Settings

    url = make_url(Settings().database_url)
    name = url.database
    require(name and name not in {"postgres", "template0", "template1"}, "请在 RADAR_DATABASE_URL 中填写业务库名。")
    _, args = url.get_dialect()().create_connect_args(url)
    args.setdefault("connect_timeout", 10)
    try:
        with psycopg.connect(**args):
            return
    except psycopg.OperationalError:
        # SQLSTATE is not always available for failures during connection startup.
        # The maintenance connection checks pg_database before attempting DDL.
        create_postgres_database(name, args)


def service(c, worker=False):
    root, user, r = c["deployment"]["install_dir"], c["deployment"]["service_user"], c["resources"]
    role = "worker" if worker else "api"
    command = "worker --schedule" if worker else "serve"
    limits = []
    if r[role + "_memory_max"]:
        limits.append("MemoryMax=" + r[role + "_memory_max"])
    if r[role + "_cpu_percent"]:
        limits.append("CPUQuota=" + str(r[role + "_cpu_percent"]) + "%")
    return f"""{MARKER}
[Unit]
Description=BioRadar {role}
Wants=network-online.target
After=network-online.target
[Service]
Type=simple
User={user}
WorkingDirectory={root}/backend
Environment=PYTHONUNBUFFERED=1
Environment=PYTHONDONTWRITEBYTECODE=1
{f'ExecStartPre=-{root}/backend/.venv/bin/python -m radar_backend.capacity check' if worker else ''}
ExecStart={root}/backend/.venv/bin/python -m radar_backend.cli {command}
Restart=on-failure
RestartSec=5
TimeoutStopSec=30
UMask=0077
NoNewPrivileges=true
PrivateTmp=true
{chr(10).join(limits)}
[Install]
WantedBy=multi-user.target
"""


def nginx(c):
    https, port = c["https"], c["app"]["port"]
    return f"""{MARKER}
server {{
    listen 443 ssl;
    server_name {https["domain"]};
    ssl_certificate {https["certificate"]};
    ssl_certificate_key {https["certificate_key"]};
    location = /api/v1/admin/journals {{
        client_max_body_size 25m;
        proxy_request_buffering off;
        proxy_http_version 1.1;
        proxy_pass http://127.0.0.1:{port};
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_read_timeout 180s;
    }}
    location = /api/v1/admin/app-updates/apks {{
        client_max_body_size {c.get("app_updates", {}).get("max_apk_mb", 256)}m;
        client_body_timeout 600s;
        proxy_request_buffering off;
        proxy_http_version 1.1;
        proxy_pass http://127.0.0.1:{port};
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_read_timeout 600s;
        proxy_send_timeout 600s;
    }}
    location / {{
        proxy_pass http://127.0.0.1:{port};
        proxy_set_header Host $host;
        proxy_set_header X-Forwarded-Proto $scheme;
        proxy_set_header X-Forwarded-For $proxy_add_x_forwarded_for;
        proxy_read_timeout 180s;
    }}
}}
"""


class Installer:
    def __init__(self, config):
        self.c = config
        self.root = Path(config["deployment"]["install_dir"])
        self.target = self.root / "backend"
        self.user = config["deployment"]["service_user"]
        self.python = self.target / ".venv/bin/python"

    def run(self, args, label, *, data=None, sensitive=False):
        print(label, flush=True)
        environment = {k: v for k, v in os.environ.items() if not k.startswith("RADAR_")}
        environment["DEBIAN_FRONTEND"] = "noninteractive"
        result = subprocess.run(
            [str(a) for a in args], input=data, text=True, capture_output=True, env=environment, cwd="/"
        )
        if result.returncode:
            detail = "" if sensitive else (result.stderr or result.stdout)[-2000:]
            raise DeployError(f"步骤失败：{label}（退出码 {result.returncode}）\n{detail}")
        return result.stdout.strip()

    def app(self, args, label, **kwargs):
        return self.run(
            ["runuser", "-u", self.user, "--", self.python, "-m", "radar_backend.cli", *args],
            label,
            sensitive=True,
            **kwargs,
        )

    def write(self, path, content, *, private=False):
        require(not path.is_symlink(), f"拒绝覆盖符号链接：{path}")
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = path.with_name(path.name + ".bioradar-new")
        require(not temporary.is_symlink(), f"拒绝使用符号链接：{temporary}")
        temporary.write_text(content, "utf-8")
        temporary.chmod(0o600 if private else 0o644)
        temporary.replace(path)

    def check_existing_secret(self):
        old_env = self.target / ".env"
        if not old_env.exists():
            return
        require(self.python.is_file(), "已有 .env 但虚拟环境缺失，请先恢复旧环境以核对签名密钥")
        previous = self.run(
            [
                "runuser",
                "-u",
                self.user,
                "--",
                self.python,
                "-c",
                "import os; from dotenv import dotenv_values; print(dotenv_values(os.sys.argv[1]).get('RADAR_AUTH_SECRET',''))",
                old_env,
            ],
            "核对已有签名密钥",
            sensitive=True,
        )
        require(
            previous == self.c["app"]["auth_secret"],
            "auth_secret 与现有部署不同，不能直接覆盖（会影响会话及已加密凭据）",
        )
        if not {"redis", "capacity"} <= self.c.keys():
            enabled = self.run(
                ["runuser", "-u", self.user, "--", self.python, "-c",
                 "import sys; from dotenv import dotenv_values; v=dotenv_values(sys.argv[1]); print(int(bool(v.get('RADAR_REDIS_CACHE_URL') or v.get('RADAR_REDIS_COORDINATION_URL'))))",
                 old_env], "核对已有 Redis 配置", sensitive=True,
            )
            require(enabled == "0", "已有环境启用了 Redis；请在 deploy.toml 显式补齐 [redis] 与 [capacity]，避免完整部署清除现有配置")

    def preflight(self):
        require(
            sys.platform == "linux" and hasattr(os, "geteuid") and os.geteuid() == 0,
            "安装模式请在 Linux 上用 sudo 执行；--check 可不加 sudo",
        )
        require(sys.version_info >= (3, 12), "安装需要系统 Python 3.12+，请使用 Ubuntu 24.04 或预先准备环境")
        require(Path("/run/systemd/system").is_dir(), "当前环境未运行 systemd")
        os_release = dict(
            line.split("=", 1) for line in Path("/etc/os-release").read_text().splitlines() if "=" in line
        )
        if self.c["deployment"]["install_packages"]:
            require(
                os_release.get("ID", "").strip('"') == "ubuntu"
                and os_release.get("VERSION_ID", "").strip('"') == "24.04",
                "自动安装系统包仅支持 Ubuntu 24.04；其他环境请先准备依赖并设置 install_packages=false",
            )
        for parent in (self.root, self.target, self.target / ".venv"):
            require(not parent.is_symlink(), f"部署目录不能是符号链接：{parent}")
        require(self.root.resolve() == self.root, "安装目录的父路径不能包含符号链接")
        if self.target.exists():
            for current, dirs, files in os.walk(self.target):
                dirs[:] = [d for d in dirs if d not in {".venv", ".git", "artifacts", "__pycache__"}]
                for name in [*dirs, *files]:
                    require(not (Path(current) / name).is_symlink(), "部署代码目录中存在符号链接，请先检查")
        self.check_existing_secret()
        for path in Path("/etc/systemd/system").glob("bioradar-*.service"):
            if path.name in {"bioradar-api.service", "bioradar-worker.service"}:
                require(
                    MARKER in path.read_text() or "Description=BioRadar" in path.read_text(),
                    f"同名服务不属于本项目：{path}",
                )
        proxy = Path("/etc/nginx/conf.d/bioradar.conf")
        if proxy.exists():
            require(MARKER in proxy.read_text(), "已有 bioradar.conf 不是本脚本管理，拒绝覆盖")
            require(self.c["https"]["enabled"], "已存在本脚本的 HTTPS 配置，停用时请先手动处理原代理配置")
        if self.c["https"]["enabled"]:
            for key in ("certificate", "certificate_key"):
                require(Path(self.c["https"][key]).is_file(), f"请先准备 https.{key} 对应的证书文件")
        if self.c["deployment"]["check_upstreams"]:
            for address in (self.c["mcp"]["url"], self.c["llm"]["base_url"], self.c["llm"]["tokenize_url"]):
                parsed = urlsplit(address)
                try:
                    with socket.create_connection(
                        (parsed.hostname, parsed.port or (443 if parsed.scheme == "https" else 80)), timeout=5
                    ):
                        pass
                except OSError:
                    raise DeployError(
                        f"无法连接上游地址 {parsed.hostname}:{parsed.port or 80}，请先配置服务器网络"
                    ) from None

    def database(self):
        db = self.c["database"]
        if db["mode"] != "local":
            return
        self.run(["systemctl", "enable", "--now", "postgresql"], "启动原生 PostgreSQL")
        prefix = [
            "runuser",
            "-u",
            "postgres",
            "--",
            "psql",
            "-X",
            "-v",
            "ON_ERROR_STOP=1",
            "-p",
            str(db["port"]),
            "-d",
            "postgres",
            "-At",
        ]

        def sql(statement):
            return self.run(prefix, "检查/初始化业务数据库", data=statement, sensitive=True)

        if sql(f"SELECT 1 FROM pg_roles WHERE rolname='{db['user']}';") != "1":
            literal = db["password"].replace("'", "''")
            sql(
                f"SET standard_conforming_strings=on; CREATE ROLE \"{db['user']}\" LOGIN PASSWORD '{literal}';"
            )
        owner = sql(f"SELECT pg_get_userbyid(datdba) FROM pg_database WHERE datname='{db['name']}';")
        if not owner:
            sql(f'CREATE DATABASE "{db["name"]}" OWNER "{db["user"]}";')
        else:
            require(owner == db["user"], "已有数据库所有者与配置不一致；脚本不会接管或删除已有数据库")

    def install(self):
        import pwd

        self.preflight()
        if self.c["deployment"]["install_packages"]:
            packages = ["python3-venv", "python3-pip", "ca-certificates"]
            if self.c["database"]["mode"] == "local":
                packages += ["postgresql", "postgresql-client"]
            if self.c["https"]["enabled"]:
                packages.append("nginx")
            self.run(["apt-get", "update"], "更新系统包索引")
            self.run(["apt-get", "install", "-y", *packages], "安装原生运行依赖")
        try:
            account = pwd.getpwnam(self.user)
        except KeyError:
            self.run(
                [
                    "useradd",
                    "--system",
                    "--user-group",
                    "--home-dir",
                    self.root,
                    "--shell",
                    "/usr/sbin/nologin",
                    self.user,
                ],
                "创建服务账号",
            )
            account = pwd.getpwnam(self.user)
        require(account.pw_uid != 0, "服务账号不能拥有 root UID")
        # No recursive removal, password reset or database drop occurs on a repeated run.
        units = [
            p.stem
            for p in Path("/etc/systemd/system").glob("bioradar-*.service")
            if p.stem in {"bioradar-api", "bioradar-worker"}
        ]
        if units:
            self.run(["systemctl", "stop", *units], "停止本项目旧进程以更新代码和依赖")
        self.target.mkdir(parents=True, exist_ok=True)
        old_env = self.target / ".env"
        # Copy only source/runtime assets; never copy the developer's .env, venv or database artifacts.
        for directory in ("radar_backend", "migrations", "admin", "config", "deploy/native"):
            for path in (SOURCE / directory).rglob("*"):
                if not path.is_file() or path.is_symlink() or "__pycache__" in path.parts:
                    continue
                if path.suffix not in {
                    ".py",
                    ".html",
                    ".css",
                    ".js",
                    ".svg",
                    ".toml",
                    ".json",
                    ".md",
                    ".example",
                    ".service",
                    ".sh",
                }:
                    continue
                # User deployment config is only read from --config, never copied into installed code.
                if directory == "deploy/native" and path.name not in {
                    "install.py",
                    "install.sh",
                    "deploy.toml.example",
                    "server.env.example",
                    "resources.conf.example",
                    "bioradar-api.service",
                    "bioradar-worker.service",
                    "README.md",
                    "CAPACITY.md",
                    "capacity.env.example",
                }:
                    continue
                destination = self.target / path.relative_to(SOURCE)
                if directory == "config" and destination.exists() and path.name != "upstream-card-v1.3.json":
                    continue  # Preserve the operator's existing research policies and presets.
                destination.parent.mkdir(parents=True, exist_ok=True)
                if path.resolve() != destination.resolve():
                    require(not destination.is_symlink(), f"目标不能是符号链接：{destination}")
                    shutil.copyfile(path, destination)
        for name in (
            "requirements.runtime.lock",
            "pyproject.toml",
            "alembic.ini",
            "scripts/backfill-reader-metadata.py",
            "scripts/start-linux.sh",
        ):
            destination = self.target / name
            destination.parent.mkdir(parents=True, exist_ok=True)
            require(not destination.is_symlink(), f"目标不能是符号链接：{destination}")
            if (SOURCE / name).resolve() != destination.resolve():
                shutil.copyfile(SOURCE / name, destination)
        os.chown(self.root, account.pw_uid, account.pw_gid)
        for current, dirs, files in os.walk(self.target):
            dirs[:] = [d for d in dirs if d not in {".venv", ".git", "artifacts", "__pycache__"}]
            for path in [Path(current), *(Path(current) / name for name in files)]:
                require(not path.is_symlink(), f"部署路径中存在符号链接：{path}")
                os.chown(path, account.pw_uid, account.pw_gid)
        if not self.python.exists():
            self.run(
                ["runuser", "-u", self.user, "--", sys.executable, "-m", "venv", self.target / ".venv"],
                "创建 Python 虚拟环境",
            )
        self.run(
            [
                "runuser",
                "-u",
                self.user,
                "--",
                self.python,
                "-m",
                "pip",
                "install",
                "-r",
                self.target / "requirements.runtime.lock",
            ],
            "安装 Python 运行依赖",
        )
        self.run(
            [
                "runuser",
                "-u",
                self.user,
                "--",
                self.python,
                "-m",
                "pip",
                "install",
                "--no-deps",
                "-e",
                self.target,
            ],
            "安装后端应用",
        )
        self.database()
        if old_env.exists():
            self.write(
                self.target / (".env.backup-" + str(time.time_ns())), old_env.read_text(), private=True
            )
        self.write(old_env, dotenv(env_values(self.c)), private=True)
        os.chown(old_env, account.pw_uid, account.pw_gid)
        self.app(["migrate"], "迁移业务数据表")
        self.run(
            [
                "runuser",
                "-u",
                self.user,
                "--",
                self.python,
                self.target / "scripts/backfill-reader-metadata.py",
            ],
            "更新已有文章检索字段",
            sensitive=True,
        )
        self.run(
            [
                "runuser",
                "-u",
                self.user,
                "--",
                self.python,
                self.target / "deploy/native/install.py",
                "--bootstrap-admin",
            ],
            "初始化管理员（已有账号保留）",
            data=json.dumps(self.c["admin"]),
            sensitive=True,
        )
        self.app(["import-presets"], "导入平台研究配置")
        try:
            diagnostic = self.run(
                ["runuser", "-u", self.user, "--", self.python, "-m", "radar_backend.capacity", "check"],
                "检查 Redis 与模型并发协调状态",
            )
            print(diagnostic)
        except DeployError as exc:
            print(str(exc), file=sys.stderr)
            print("容量检查未通过，继续启动阅读服务；研究生成可能不可用。请按 CAPACITY.md 修复，脚本不会自动重置名额。", file=sys.stderr)
        for worker in (False, True):
            self.write(
                Path("/etc/systemd/system/bioradar-" + ("worker" if worker else "api") + ".service"),
                service(self.c, worker),
            )
        self.run(["systemctl", "daemon-reload"], "加载 systemd 服务")
        self.run(
            ["systemctl", "enable", "--now", "bioradar-api", "bioradar-worker"],
            "启动 API、管理员后台和任务进程",
        )
        if self.c["https"]["enabled"]:
            proxy = Path("/etc/nginx/conf.d/bioradar.conf")
            previous = proxy.read_text() if proxy.exists() else None
            self.write(proxy, nginx(self.c))
            try:
                self.run(["nginx", "-t"], "检查 HTTPS 代理配置")
            except DeployError:
                if previous is not None:
                    self.write(proxy, previous)
                else:
                    proxy.unlink()
                raise
            self.run(["systemctl", "enable", "--now", "nginx"], "启动 HTTPS 入口")
            self.run(["systemctl", "reload", "nginx"], "加载 HTTPS 入口")
        opener = build_opener(ProxyHandler({}))
        for _ in range(30):
            try:
                with opener.open(
                    f"http://127.0.0.1:{self.c['app']['port']}/health/ready", timeout=2
                ) as response:
                    if json.load(response).get("status") == "ok":
                        print("部署成功：API、数据库和 worker 就绪。")
                        address = (
                            "https://" + self.c["https"]["domain"]
                            if self.c["https"]["enabled"]
                            else f"http://127.0.0.1:{self.c['app']['port']}"
                        )
                        print("管理员后台：" + address + "/admin/")
                        print("账号使用你配置的初始值；已有管理员密码不会重置。")
                        if not self.c["https"]["enabled"]:
                            print("未配置 HTTPS：安卓远程访问需复用已有 HTTPS 代理，指向上述本地 API。")
                        if self.c["app"]["environment"] == "production":
                            print("production：App 登录需已有身份网关，开发账号登录未启用。")
                        return
            except (OSError, ValueError):
                pass
            time.sleep(2)
        raise DeployError(
            "服务未就绪；请运行 journalctl -u bioradar-api -u bioradar-worker -n 80。不会自动删除或回滚数据库。"
        )


def bootstrap_admin():
    from copy import deepcopy

    from sqlalchemy import select

    from radar_backend.auth import password_hash as hash_password
    from radar_backend.config import Configuration, Settings
    from radar_backend.runtime_config import ConfigUpdate, RuntimeConfigService, default_document
    from radar_backend.storage import AdminAudit, Administrator, Database

    payload = json.load(sys.stdin)
    settings = Settings()
    db = Database.from_settings(settings)
    try:
        with db.session.begin() as session:
            if not session.scalar(select(Administrator).where(Administrator.username == payload["username"])):
                account = Administrator(
                    username=payload["username"], password_hash=hash_password(payload["password"])
                )
                session.add(account)
                session.flush()
                session.add(AdminAudit(actor="native-installer", action="auth.create", object_id=account.id))
        # The operator's deployment file controls connections, even if the web console
        # previously saved overrides. Keep existing research policy/skills/presets.
        base = Configuration(settings)
        service_config = RuntimeConfigService(db, base)
        current = service_config.get()
        document = deepcopy(current["document"])
        document["connections"] = default_document(base)["connections"]
        service_config.save(
            ConfigUpdate(
                expected_revision=current["revision"],
                document=document,
                secrets={"mcp_headers": settings.mcp_headers, "llm_api_key": settings.llm_api_key},
            ),
            actor="native-installer",
        )
    finally:
        db.close()


def main():
    if sys.argv[1:] == ["--update-capacity-from-stdin"]:
        update_capacity_env(json.load(sys.stdin), SOURCE / ".env")
        return
    if sys.argv[1:] == ["--bootstrap-admin"]:
        bootstrap_admin()
        return
    if sys.argv[1:] == ["--create-database-from-stdin"]:
        db = json.load(sys.stdin)
        create_postgres_database(db["name"], {key: db[key] for key in ("host", "port", "user", "password", "sslmode")})
        return
    if sys.argv[1:] == ["--ensure-startup-database"]:
        ensure_startup_database()
        return
    require(sys.version_info >= (3, 12), "准备环境需要 Python 3.12+")
    parser = argparse.ArgumentParser(description="准备 BioRadar 后端 .env 和 Python 环境")
    parser.add_argument("--config", required=True, type=Path)
    parser.add_argument("--check", action="store_true", help="只验证配置，不安装、不连接上游、不写系统")
    mode = parser.add_mutually_exclusive_group()
    mode.add_argument("--deploy", action="store_true", help="显式执行完整的系统服务部署")
    mode.add_argument("--create-database", action="store_true", help="用现有 PostgreSQL 账号按需创建业务库")
    mode.add_argument("--update-capacity", action="store_true", help="仅更新现有 .env 的 Redis/容量配置，保留业务连接和凭据")
    args = parser.parse_args()
    config = load_config(args.config.resolve(), prepare=not args.deploy, capacity_only=args.update_capacity)
    if args.update_capacity:
        require({"redis", "capacity"} <= config.keys(), "更新容量配置需要显式填写 [redis] 和 [capacity]")
    if args.check:
        print("配置格式检查通过；未安装、未修改系统，也未验证网络、证书和数据库。")
        print("目标目录：" + (config["deployment"]["install_dir"] if args.deploy else str(SOURCE)))
        return
    os.umask(0o077)
    if args.update_capacity:
        check_capacity_env_owner(SOURCE / ".env")
        python = SOURCE / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
        require(python.is_file(), "请先准备项目虚拟环境")
        result = subprocess.run([python, Path(__file__).resolve(), "--update-capacity-from-stdin"],
                                input=json.dumps(capacity_env_values(config)), text=True, cwd=SOURCE)
        require(result.returncode == 0, "容量配置更新失败，请查看上方提示")
    elif args.deploy:
        Installer(config).install()
    else:
        prepare_environment(config, create_database=args.create_database)


if __name__ == "__main__":
    try:
        main()
    except DeployError as exc:
        print(str(exc), file=sys.stderr)
        sys.exit(1)
    except Exception as exc:
        print(
            f"操作中断（{type(exc).__name__}）。请检查配置和运行环境。",
            file=sys.stderr,
        )
        sys.exit(1)
