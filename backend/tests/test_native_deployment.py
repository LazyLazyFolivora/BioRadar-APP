import runpy
import sys
from pathlib import Path
from zipfile import ZipFile

import pytest
from pydantic import ValidationError

from radar_backend import cli
from radar_backend.config import ROOT, Configuration, Settings
from radar_backend.storage import Database


def test_server_template_and_connection_limits():
    template = ROOT / "deploy/native/server.env.example"
    with pytest.raises(ValidationError, match="actual signing key"):
        Settings(_env_file=template)
    settings = Settings(_env_file=template, auth_secret="test-signing-key-" + "x" * 40)
    assert settings.environment == "production" and settings.mcp_mode == "http"
    assert settings.llm_mode == "openai" and settings.api_limit_concurrency == 32
    assert Configuration(settings).policy.topic.max_cards == 40
    db = Database.from_settings(settings)
    try:
        assert db.engine.pool.size() == 2
        assert db.engine.pool._max_overflow == 1
        assert db.engine.pool.timeout() == 30
    finally:
        db.close()
    with pytest.raises(ValidationError):
        Settings(_env_file=template, db_pool_size=0, auth_secret="x" * 40)


def test_serve_uses_resource_config_and_cli_overrides(monkeypatch):
    import uvicorn

    monkeypatch.setenv("RADAR_ENVIRONMENT", "test")
    monkeypatch.setenv("RADAR_API_HOST", "0.0.0.0")
    monkeypatch.setenv("RADAR_API_PORT", "18999")
    monkeypatch.setenv("RADAR_API_LIMIT_CONCURRENCY", "16")
    monkeypatch.setenv("RADAR_API_TIMEOUT_KEEP_ALIVE_SECONDS", "3")
    calls = []
    monkeypatch.setattr(uvicorn, "run", lambda *args, **kwargs: calls.append(kwargs))
    monkeypatch.setattr(sys, "argv", ["radar-backend", "serve"])
    cli.main()
    assert calls[-1] == {
        "factory": True,
        "workers": 1,
        "host": "0.0.0.0",
        "port": 18999,
        "limit_concurrency": 16,
        "timeout_keep_alive": 3,
    }
    monkeypatch.setattr(sys, "argv", ["radar-backend", "serve", "--host", "127.0.0.1", "--port", "18888"])
    cli.main()
    assert calls[-1]["host"] == "127.0.0.1" and calls[-1]["port"] == 18888


def test_archives_only_include_deployment_files(tmp_path):
    package = runpy.run_path(str(ROOT / "scripts/package-native.py"))["package"]
    code, config = package(tmp_path)
    with ZipFile(code) as archive:
        names = archive.namelist()
        assert "backend/radar_backend/api.py" in names
        assert "backend/admin/index.html" in names
        assert "backend/admin/icon.svg" in names
        assert "backend/deploy/native/install.sh" in names
        assert "backend/deploy/native/install.py" in names
        assert "backend/migrations/env.py" in names
        assert "backend/requirements.runtime.lock" in names
        assert not any(
            any(
                part
                in {
                    ".venv",
                    "tests",
                    "artifacts",
                    "__pycache__",
                    ".env",
                    ".local-access.txt",
                    ".local-admin-access.txt",
                }
                for part in Path(name).parts
            )
            for name in names
        )
        requirements = archive.read("backend/requirements.runtime.lock").decode("utf-8-sig").lower()
        assert "playwright==" not in requirements and "pytest==" not in requirements
    with ZipFile(config) as archive:
        assert set(archive.namelist()) == {
            "deploy.toml.example",
            "server.env.example",
            "resources.conf.example",
            "bioradar-api.service",
            "bioradar-worker.service",
            "README.md",
            "config/policy.toml",
            "config/skills.json",
            "config/presets.json",
        }
        assert b"CHANGE_MCP_TOKEN" in archive.read("server.env.example")
