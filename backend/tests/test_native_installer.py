import importlib.util
import io
import json
import subprocess
import sys
import tomllib
from copy import deepcopy

import pytest
from dotenv import dotenv_values
from sqlalchemy import select

from radar_backend.auth import password_valid
from radar_backend.config import ROOT, Configuration, Settings
from radar_backend.runtime_config import ConfigUpdate, RuntimeConfigService
from radar_backend.storage import Administrator, Database

spec = importlib.util.spec_from_file_location("native_installer", ROOT / "deploy/native/install.py")
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


@pytest.fixture
def config():
    data = tomllib.loads((ROOT / "deploy/native/deploy.toml.example").read_text("utf-8"))
    data["database"]["password"] = "db-'quoted-\\密码-$()"
    data["login"]["password"] = "app-password-123"
    data["admin"]["password"] = "admin-password-123"
    data["app"]["auth_secret"] = "this-is-test-signing-secret-" + "x" * 32
    data["mcp"]["token"] = "test-mcp-secret-'quote-\\"
    return data


def test_config_env_roundtrip_preserves_credentials_and_resource_settings(config):
    installer.validate(config)
    values = dotenv_values(
        stream=io.StringIO(installer.dotenv(installer.env_values(config))), interpolate=False
    )
    settings = Settings(
        _env_file=None,
        **{
            key.removeprefix("RADAR_").lower(): json.loads(value)
            if key in {"RADAR_AUTH_USERS", "RADAR_MCP_HEADERS", "RADAR_CORS_ORIGINS"}
            else value
            for key, value in values.items()
        },
    )
    from sqlalchemy.engine import make_url

    assert make_url(settings.database_url).password == config["database"]["password"]
    assert settings.mcp_headers["Authorization"] == "Bearer " + config["mcp"]["token"]
    assert password_valid(config["login"]["password"], settings.auth_users["tester"]["password_hash"])
    assert settings.db_pool_size == 2 and settings.api_limit_concurrency == 32
    config["app"]["environment"] = "production"
    assert installer.env_values(config)["RADAR_AUTH_USERS"] == {}


@pytest.mark.parametrize(
    "section,key,value",
    [
        ("database", "password", "CHANGE_DATABASE_PASSWORD"),
        ("database", "user", "postgres; DROP TABLE things"),
        ("database", "host", "remote.example.org"),
        ("app", "auth_secret", "short"),
        ("deployment", "install_dir", "/"),
        ("deployment", "install_dir", "/opt/../etc"),
        ("deployment", "service_user", "root"),
        ("mcp", "url", "https://user:password@example.org/mcp"),
        ("resources", "api_memory_max", "1G\nExecStart=bad"),
        ("llm", "output_tokens", 48000),
    ],
)
def test_bad_configuration_fails_before_system_changes(config, section, key, value):
    config[section][key] = value
    with pytest.raises(installer.DeployError):
        installer.validate(config)


def test_check_mode_does_not_install_or_print_secrets(config, tmp_path, monkeypatch, capsys):
    path = tmp_path / "deploy.toml"
    path.write_text("unused", "utf-8")
    monkeypatch.setattr(installer, "load_config", lambda _: config)
    monkeypatch.setattr(installer.Installer, "install", lambda _: pytest.fail("check must not install"))
    monkeypatch.setattr(sys, "argv", ["install.py", "--config", str(path), "--check"])
    installer.main()
    output = capsys.readouterr().out
    assert "配置格式检查通过" in output
    assert config["admin"]["password"] not in output and config["mcp"]["token"] not in output


def test_database_creation_is_non_destructive_and_does_not_reset_password(config, monkeypatch):
    operation = installer.Installer(config)
    calls = []

    def existing(args, label, **kwargs):
        calls.append((args, kwargs))
        data = kwargs.get("data", "")
        return "1" if "pg_roles" in data else "radar_app" if "pg_database" in data else ""

    monkeypatch.setattr(operation, "run", existing)
    operation.database()
    assert all(
        not any(word in kwargs.get("data", "") for word in ("ALTER", "CREATE", "DROP")) for _, kwargs in calls
    )
    calls.clear()

    def fresh(args, label, **kwargs):
        calls.append((args, kwargs))
        return ""

    monkeypatch.setattr(operation, "run", fresh)
    operation.database()
    statement = next(kwargs["data"] for _, kwargs in calls if "CREATE ROLE" in kwargs.get("data", ""))
    assert "db-''quoted" in statement and "standard_conforming_strings=on" in statement
    assert all(kwargs.get("sensitive") for _, kwargs in calls if "data" in kwargs)
    assert all(config["database"]["password"] not in " ".join(map(str, args)) for args, _ in calls)


def test_render_units_and_proxy_from_config(config):
    config["resources"]["worker_memory_max"] = "768M"
    config["resources"]["api_cpu_percent"] = 100
    assert "MemoryMax=768M" in installer.service(config, worker=True)
    assert "CPUQuota=100%" in installer.service(config)
    assert "supervise-worker" not in installer.service(config, worker=True)
    config["https"].update(
        enabled=True,
        domain="radar.example.org",
        certificate="/etc/ssl/radar.crt",
        certificate_key="/etc/ssl/radar.key",
    )
    installer.validate(config)
    assert "proxy_pass http://127.0.0.1:18765;" in installer.nginx(config)
    assert "ssl_certificate /etc/ssl/radar.crt;" in installer.nginx(config)


def test_subprocess_sensitive_errors_do_not_print_sql_credentials(config, monkeypatch):
    def fail(*args, **kwargs):
        assert kwargs["capture_output"] and "shell" not in kwargs
        return subprocess.CompletedProcess(args[0], 1, "", "credential-secret-leak")

    monkeypatch.setattr(installer.subprocess, "run", fail)
    with pytest.raises(installer.DeployError) as error:
        installer.Installer(config).run(["psql"], "数据库初始化", data="secret", sensitive=True)
    assert "credential-secret-leak" not in str(error.value)


def test_existing_secret_checked_without_running_service_code_as_root(config, tmp_path, monkeypatch):
    operation = installer.Installer(config)
    operation.target = tmp_path
    operation.python = tmp_path / "python"
    operation.python.touch()
    (tmp_path / ".env").write_text("unused", "utf-8")

    def run(args, label, **kwargs):
        assert args[:5] == ["runuser", "-u", operation.user, "--", operation.python]
        assert kwargs["sensitive"] is True
        return config["app"]["auth_secret"]

    monkeypatch.setattr(operation, "run", run)
    operation.check_existing_secret()
    monkeypatch.setattr(operation, "run", lambda *args, **kwargs: "different-secret")
    with pytest.raises(installer.DeployError, match="auth_secret"):
        operation.check_existing_secret()


def test_bootstrap_preserves_admin_and_applies_file_connections(h, monkeypatch):
    import radar_backend.config as config_module

    monkeypatch.setattr(config_module, "Settings", lambda: h.settings)
    monkeypatch.setattr(Database, "from_settings", classmethod(lambda cls, _: h.db))
    account = {"username": "native-admin", "password": "initial-password-123"}
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(account)))
    installer.bootstrap_admin()
    with h.db.session() as session:
        first = session.scalar(select(Administrator).where(Administrator.username == account["username"]))
        first_hash = first.password_hash
        assert password_valid(account["password"], first_hash)
    service = RuntimeConfigService(h.db, Configuration(h.settings))
    current = service.get()
    changed = deepcopy(current["document"])
    changed["policy"]["max_attempts"] = 4
    changed["connections"]["llm_model"] = "old-console-model"
    service.save(
        ConfigUpdate(expected_revision=current["revision"], document=changed, secrets={}), actor="test"
    )
    account["password"] = "different-password-456"
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(account)))
    installer.bootstrap_admin()
    with h.db.session() as session:
        row = session.scalar(select(Administrator).where(Administrator.username == account["username"]))
        assert row.password_hash == first_hash
    result = service.get()["document"]
    assert result["policy"]["max_attempts"] == 4
    assert result["connections"]["llm_model"] == h.settings.llm_model
