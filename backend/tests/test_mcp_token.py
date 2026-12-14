import importlib.util
import json
import os
import tempfile
import unittest
from contextlib import asynccontextmanager, nullcontext
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

from radar_backend.config import ROOT, Configuration, Settings, normalize_mcp_token
from radar_backend.runtime_config import (
    ConfigUpdate,
    RuntimeConfigService,
    cipher,
    default_document,
    effective_config,
    secret_values,
)
from radar_backend.sync import upstream_namespace
from radar_backend.upstream import CachedMCP, connect_mcp


def settings(**kwargs):
    return Settings(_env_file=None, auth_secret="unit-test-signing-secret-" + "x" * 32, **kwargs)


class SessionFactory:
    def __init__(self, row):
        self.row = row
        self.added = []

    def __call__(self):
        return nullcontext(self)

    def begin(self):
        return nullcontext(self)

    def get(self, *args):
        return self.row

    def execute(self, *args):
        pass

    def add(self, row):
        self.added.append(row)


class MCPTokenTests(unittest.TestCase):
    def setUp(self):
        self.env = patch.dict(os.environ, {}, clear=True)
        self.env.start()
        self.addCleanup(self.env.stop)

    def row(self, base, headers):
        return SimpleNamespace(
            revision=1,
            updated_at=None,
            data=default_document(base),
            encrypted_secrets=cipher(base.settings)
            .encrypt(json.dumps({"mcp_headers": headers}).encode())
            .decode(),
        )

    def test_process_variable_overrides_dotenv_and_case_insensitive_authorization(self):
        with tempfile.TemporaryDirectory() as directory:
            env_file = Path(directory) / ".env"
            env_file.write_text("BIORADAR_MCP_STUDENT_TOKEN=file-token\n", "utf-8")
            os.environ["BIORADAR_MCP_STUDENT_TOKEN"] = "process-token"
            value = Settings(
                _env_file=env_file,
                auth_secret="x" * 40,
                mcp_headers={
                    "authorization": "Bearer old",
                    "AUTHORIZATION": "Bearer old2",
                    "X-Space": "space",
                },
            )
        self.assertEqual(
            value.effective_mcp_headers(), {"Authorization": "Bearer process-token", "X-Space": "space"}
        )
        self.assertNotIn("mcp_student_token", value.model_dump())
        self.assertNotIn("process-token", repr(value))

    def test_dotenv_token_loads_without_export(self):
        with tempfile.TemporaryDirectory() as directory:
            env_file = Path(directory) / ".env"
            env_file.write_text("BIORADAR_MCP_STUDENT_TOKEN=from-file\n", "utf-8")
            value = Settings(_env_file=env_file, auth_secret="x" * 40)
        self.assertEqual(value.effective_mcp_headers(), {"Authorization": "Bearer from-file"})

    def test_blank_or_absent_token_keeps_legacy_headers(self):
        for value in ("", "   "):
            config = settings(mcp_student_token=value, mcp_headers={"authorization": "Bearer old"})
            self.assertEqual(config.effective_mcp_headers(), {"authorization": "Bearer old"})

    def test_line_break_token_is_rejected(self):
        with self.assertRaises(ValueError):
            settings(mcp_student_token="bad\r\ninjection")

    def test_pasted_assignment_or_bearer_becomes_token_value_only(self):
        for value in (
            "BIORADAR_MCP_STUDENT_TOKEN=test-token_123==",
            "Bearer BIORADAR_MCP_STUDENT_TOKEN=test-token_123==",
            'BIORADAR_MCP_STUDENT_TOKEN="test-token_123=="',
            "Bearer test-token_123==",
            r"BIORADAR_MCP_STUDENT_TOKEN=test-token\_123==",
            r"Bearer BIORADAR\_MCP\_STUDENT\_TOKEN=test-token\_123==",
            '"Bearer BIORADAR_MCP_STUDENT_TOKEN=test-token_123=="',
        ):
            with self.subTest(value=value):
                normalized = normalize_mcp_token(value)
                self.assertEqual(normalize_mcp_token(normalized), normalized)
                value = settings(mcp_student_token=value)
                self.assertEqual(value.mcp_student_token.get_secret_value(), "test-token_123==")
                self.assertEqual(value.effective_mcp_headers(), {"Authorization": "Bearer test-token_123=="})

    def test_existing_admin_header_with_assignment_is_fixed_at_read_and_transport(self):
        base = Configuration(settings())
        row = self.row(
            base, {"authorization": r"Bearer BIORADAR_MCP_STUDENT_TOKEN=test\_value", "X-Space": "space"}
        )
        db = SimpleNamespace(session=SessionFactory(row))
        current = RuntimeConfigService(db, base).get()
        expected = {"authorization": "Bearer test_value", "X-Space": "space"}
        self.assertEqual(current["credentials"]["mcp_headers"], expected)
        self.assertEqual(effective_config(base, db).settings.effective_mcp_headers(), expected)

    def test_non_bearer_auth_and_plain_tokens_are_not_changed(self):
        self.assertEqual(
            settings(mcp_student_token="plain.token-_/+=").effective_mcp_headers(),
            {"Authorization": "Bearer plain.token-_/+="},
        )
        self.assertEqual(
            settings(mcp_headers={"Authorization": "Basic dGVzdA=="}).effective_mcp_headers(),
            {"Authorization": "Basic dGVzdA=="},
        )

    def test_database_override_cannot_replace_deployment_token(self):
        base = Configuration(settings(mcp_student_token="deploy-token"))
        row = self.row(base, {"authorization": "Bearer stored", "X-Space": "stored-space"})
        db = SimpleNamespace(session=SessionFactory(row))
        effective = effective_config(base, db)
        self.assertEqual(
            effective.settings.effective_mcp_headers(),
            {"Authorization": "Bearer deploy-token", "X-Space": "stored-space"},
        )
        self.assertEqual(effective.settings.mcp_student_token.get_secret_value(), "deploy-token")
        self.assertNotIn("deploy-token", json.dumps(effective.snapshot("brief", "query")))
        self.assertNotIn("deploy-token", json.dumps(default_document(base)))

    def test_empty_database_credentials_do_not_clear_deployment_token(self):
        base = Configuration(settings(mcp_student_token="deploy-token"))
        row = self.row(base, {})
        self.assertEqual(
            secret_values(base.settings, row)["mcp_headers"], {"Authorization": "Bearer deploy-token"}
        )
        self.assertEqual(secret_values(base.settings, row, resolve_token=False)["mcp_headers"], {})

    def test_effective_settings_keep_the_loaded_token_until_restart(self):
        base = Configuration(settings(mcp_student_token="loaded-token"))
        row = self.row(base, {})
        os.environ["BIORADAR_MCP_STUDENT_TOKEN"] = "changed-after-startup"
        effective = effective_config(base, SimpleNamespace(session=SessionFactory(row)))
        self.assertEqual(effective.settings.effective_mcp_headers()["Authorization"], "Bearer loaded-token")

    def test_admin_readback_requires_authentication_and_is_not_cached(self):
        from fastapi.testclient import TestClient

        from radar_backend.api import create_app

        value = settings(mcp_student_token="private-admin-token")
        db = SimpleNamespace(session=SessionFactory(None))
        with TestClient(create_app(settings=value, database=db)) as client:
            response = client.get("/api/v1/admin/configuration")
        self.assertEqual(response.status_code, 401)
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertNotIn("private-admin-token", response.text)

    def test_admin_readback_and_save_preserve_fallback_without_persisting_token(self):
        base = Configuration(settings(mcp_student_token="deploy-token"))
        row = self.row(base, {"Authorization": "Bearer fallback"})
        db = SimpleNamespace(session=SessionFactory(row))
        service = RuntimeConfigService(db, base)
        readback = service.get()
        self.assertTrue(readback["credentials"]["mcp_student_token_set"])
        self.assertEqual(readback["credentials"]["mcp_headers"]["Authorization"], "Bearer deploy-token")
        with patch("radar_backend.runtime_config.sync_topics"):
            result = service.save(ConfigUpdate(expected_revision=1, document=row.data, secrets={}), "test")
        stored = json.loads(cipher(base.settings).decrypt(row.encrypted_secrets.encode()))
        self.assertEqual(stored["mcp_headers"], {"Authorization": "Bearer fallback"})
        self.assertEqual(result["credentials"]["mcp_headers"]["Authorization"], "Bearer deploy-token")
        self.assertNotIn("deploy-token", repr(db.session.added[0].details))
        without_token = Configuration(settings())
        self.assertEqual(
            secret_values(without_token.settings, row)["mcp_headers"]["Authorization"], "Bearer fallback"
        )

    def test_model_keys_are_independent_and_not_in_snapshots(self):
        from copy import deepcopy

        from fastapi import HTTPException

        from radar_backend.llm import Model

        base = Configuration(settings(llm_api_key="original-key"))
        row = self.row(base, {})
        db = SimpleNamespace(session=SessionFactory(row))
        service = RuntimeConfigService(db, base)
        initial = deepcopy(row.data)
        updated = deepcopy(row.data)
        updated["connections"].update(
            settings(llm_mode="deepseek", deepseek_api_key="placeholder").model_snapshot()
        )
        with patch("radar_backend.runtime_config.sync_topics"):
            with self.assertRaises(HTTPException):
                service.save(ConfigUpdate(expected_revision=1, document=updated), "test")
            saved = service.save(ConfigUpdate(expected_revision=1, document=updated,
                                 secrets={"deepseek_api_key": "dedicated-key"}), "test")
            assert saved["credentials"]["deepseek_api_key_set"]
            effective = effective_config(base, db)
            assert Model(effective.settings).headers()["Authorization"] == "Bearer dedicated-key"
            for secret in ("original-key", "dedicated-key"):
                assert secret not in repr([saved, effective.snapshot("brief", "test"), db.session.added[0].details])
            service.save(ConfigUpdate(expected_revision=2, document=initial), "test")
            assert Model(effective_config(base, db).settings).headers()["Authorization"] == "Bearer original-key"

    def test_token_rotation_changes_cache_namespace_and_task_fingerprint(self):
        first, second = (settings(mcp_student_token=value) for value in ("first", "second"))
        self.assertNotEqual(upstream_namespace(first), upstream_namespace(second))
        self.assertNotEqual(
            CachedMCP(None, None, first, "user", {}).namespace,
            CachedMCP(None, None, second, "user", {}).namespace,
        )
        db = SimpleNamespace(session=SessionFactory(None))
        self.assertNotEqual(
            effective_config(Configuration(first), db).connection_fingerprint,
            effective_config(Configuration(second), db).connection_fingerprint,
        )

    def test_installer_writes_the_named_variable(self):
        spec = importlib.util.spec_from_file_location("installer", ROOT / "deploy/native/install.py")
        installer = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(installer)
        import tomllib

        config = tomllib.loads((ROOT / "deploy/native/deploy.toml.example").read_text("utf-8"))
        config["mcp"]["token"] = "test-token"
        output = installer.env_values(config)
        self.assertEqual(output["BIORADAR_MCP_STUDENT_TOKEN"], "test-token")
        self.assertEqual(output["RADAR_MCP_HEADERS"], {})


class MCPTransportTests(unittest.IsolatedAsyncioTestCase):
    async def test_transport_sends_effective_authorization_without_calling_tools(self):
        captured = {}

        @asynccontextmanager
        async def client(**kwargs):
            captured.update(kwargs)
            yield object()

        @asynccontextmanager
        async def stream(*args, **kwargs):
            yield None, None, None

        session = SimpleNamespace(initialize=AsyncMock())

        @asynccontextmanager
        async def client_session(*args):
            yield session

        config = settings(
            mcp_mode="http", mcp_url="http://example.invalid/mcp", mcp_student_token="test-token"
        )
        with (
            patch("mcp.client.streamable_http.streamable_http_client", stream),
            patch("mcp.ClientSession", client_session),
            patch("radar_backend.upstream.httpx.AsyncClient", client),
        ):
            async with connect_mcp(config):
                pass
        self.assertEqual(captured["headers"], {"Authorization": "Bearer test-token"})
        session.initialize.assert_awaited_once()


if __name__ == "__main__":
    unittest.main()
