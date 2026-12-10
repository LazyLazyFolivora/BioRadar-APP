import importlib.util
import io
import os
import shutil
import subprocess
import tempfile
import tomllib
import unittest
from contextlib import redirect_stdout
from copy import deepcopy
from pathlib import Path
from unittest.mock import Mock, patch
from urllib.parse import unquote, urlsplit

from dotenv import dotenv_values
from redis import Redis
from redis.exceptions import AuthenticationError

from radar_backend.config import ROOT, Settings

spec = importlib.util.spec_from_file_location("capacity_installer", ROOT / "deploy/native/install.py")
installer = importlib.util.module_from_spec(spec)
spec.loader.exec_module(installer)


def config():
    value = tomllib.loads((ROOT / "deploy/native/deploy.toml.example").read_text("utf-8"))
    value["database"]["password"] = "test-database-password"
    value["app"]["auth_secret"] = "test-secret-" + "x" * 40
    value["login"]["password"] = "test-login-password"
    value["admin"]["password"] = "test-admin-password"
    value["mcp"]["token"] = "test-mcp-token"
    return value


class CapacityDeploymentTests(unittest.TestCase):
    def test_app_update_configuration_and_proxy_upload_limit(self):
        value = config()
        installer.validate(value, prepare=True)
        exported = installer.env_values(value)
        self.assertEqual(exported["RADAR_APP_UPDATES_DIR"], "var/app-updates")
        self.assertEqual(exported["RADAR_APP_UPDATE_MAX_APK_MB"], 256)
        proxy = installer.nginx(value)
        self.assertIn("location = /api/v1/admin/app-updates/apks", proxy)
        self.assertIn("client_max_body_size 256m", proxy)
        self.assertIn("proxy_request_buffering off", proxy)
        value["app_updates"]["max_apk_mb"] = 0
        with self.assertRaises(installer.DeployError):
            installer.validate(value, prepare=True)
        value.pop("app_updates")
        installer.validate(value, prepare=True)

    def test_dashboard_paths_are_optional_and_exported(self):
        value = config()
        installer.validate(value, prepare=True)
        exported = installer.env_values(value)
        self.assertEqual(exported["RADAR_DASHBOARD_DATA_FILE"], "config/dashboard.json")
        self.assertEqual(exported["RADAR_DASHBOARD_STORE_DIR"], "var/dashboard")
        value.pop("dashboard")
        installer.validate(value, prepare=True)
        self.assertNotIn("RADAR_DASHBOARD_STORE_DIR", installer.env_values(value))
        value["dashboard"] = {"store_dir": "bad\npath"}
        with self.assertRaises(installer.DeployError):
            installer.validate(value, prepare=True)

    def test_raw_redis_credentials_are_encoded_once_and_round_trip(self):
        value = config()
        password = "fixture@:/%#?'${literal}"
        value["redis"].update(cache_url="redis://127.0.0.1:6379/0", cache_password=password,
                              coordination_url="rediss://[::1]:6380/0", coordination_username="acl@test",
                              coordination_password="other@password")
        installer.validate(value, prepare=True)
        values = installer.capacity_env_values(value)
        self.assertNotIn("RADAR_CACHE_PASSWORD", values)
        self.assertNotIn(password, values["RADAR_REDIS_CACHE_URL"])
        client = Redis.from_url(values["RADAR_REDIS_CACHE_URL"], protocol=2)
        try:
            self.assertEqual(client.connection_pool.connection_kwargs["password"], password)
        finally:
            client.close()
        parsed = urlsplit(values["RADAR_REDIS_COORDINATION_URL"])
        self.assertEqual(unquote(parsed.username), "acl@test")
        self.assertEqual(unquote(parsed.password), "other@password")
        self.assertEqual(parsed.hostname, "::1")

    def test_redis_credentials_require_address_and_reject_ambiguous_sources(self):
        value = config()
        value["redis"]["cache_password"] = "private@value"
        with self.assertRaises(installer.DeployError):
            installer.validate_capacity(value)
        value["redis"]["cache_url"] = "redis://:old@127.0.0.1:6379/0"
        with self.assertRaises(installer.DeployError) as error:
            installer.validate_capacity(value)
        self.assertNotIn("private@value", str(error.exception))
        value["redis"]["cache_password"] = ""
        installer.validate_capacity(value)
        self.assertEqual(installer.capacity_env_values(value)["RADAR_REDIS_CACHE_URL"], value["redis"]["cache_url"])

    def test_capacity_only_update_does_not_revalidate_unrelated_credentials(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / "capacity.toml"
            path.write_text('[redis]\ncache_url=""\ncoordination_url=""\n[capacity]\nmodel_concurrency_initial=20\n', "utf-8")
            actual = installer.load_config(path, capacity_only=True)
            self.assertEqual(installer.capacity_env_values(actual)["RADAR_MODEL_CONCURRENCY_MAX"], 32)
            path.write_text('[redis]\ncache_url=""\n', "utf-8")
            with self.assertRaises(installer.DeployError):
                installer.load_config(path, capacity_only=True)

    def test_update_refuses_wrong_file_owner_before_writing(self):
        path = Mock()
        path.is_file.return_value = True
        path.is_symlink.return_value = False
        path.stat.return_value.st_uid = 1001
        with patch.object(installer.os, "name", "posix"), patch.object(installer.os, "geteuid", return_value=0, create=True):
            with self.assertRaisesRegex(installer.DeployError, "所属账号"):
                installer.check_capacity_env_owner(path)
        path.read_text.assert_not_called()

    def test_full_deployment_does_not_silently_clear_redis_from_old_toml(self):
        value = config()
        del value["redis"], value["capacity"]
        deployment = installer.Installer(value)
        with tempfile.TemporaryDirectory() as root:
            deployment.target = Path(root)
            (deployment.target / ".env").touch()
            deployment.python = deployment.target / "python"
            deployment.python.touch()
            with patch.object(deployment, "run", side_effect=[value["app"]["auth_secret"], "1"]):
                with self.assertRaisesRegex(installer.DeployError, "显式补齐"):
                    deployment.check_existing_secret()

    def test_linux_launcher_reports_check_failure_but_starts_api_and_worker(self):
        git = shutil.which("git")
        bash = (Path(git).parent.parent / "bin/bash.exe") if os.name == "nt" and git else None
        bash = str(bash) if bash and bash.exists() else shutil.which("bash") if os.name != "nt" else None
        if not bash:
            self.skipTest("requires Bash")
        with tempfile.TemporaryDirectory() as root:
            backend = Path(root) / "backend"
            script = backend / "scripts/start-linux.sh"
            script.parent.mkdir(parents=True)
            script.write_text((ROOT / "scripts/start-linux.sh").read_text("utf-8"), encoding="utf-8", newline="\n")
            python = backend / ".venv/bin/python"
            python.parent.mkdir(parents=True)
            python.write_text('''#!/usr/bin/env bash
printf '%s\\n' "$*" >> calls.log
case "$*" in
  *"capacity check"*) exit 1 ;;
  *"cli serve"*) sleep 0.3; exit 0 ;;
  *"cli worker"*) exec sleep 5 ;;
esac
''', encoding="utf-8", newline="\n")
            python.chmod(0o700)
            (backend / ".env").touch()
            result = subprocess.run([bash, script.as_posix()], cwd=root, capture_output=True, encoding="utf-8", timeout=10)
            self.assertIn("容量检查未通过", result.stderr)
            calls = (backend / "calls.log").read_text("utf-8")
            self.assertIn("cli serve", calls)
            self.assertIn("cli worker --schedule", calls)
            self.assertLess(calls.index("cli migrate"), calls.index("capacity check"))
            self.assertLess(calls.index("capacity check"), calls.index("cli serve"))

    def test_template_maps_all_capacity_fields_to_runtime_settings(self):
        value = config()
        value["redis"].update(cache_url="redis://reader:encoded%40secret@127.0.0.1:6379/0",
                              coordination_url="redis://127.0.0.1:6380/0")
        value["capacity"].update(model_concurrency_initial=24, model_brief_share=0.4)
        installer.validate(value, prepare=True)
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / ".env"
            path.write_text(installer.dotenv(installer.env_values(value)), "utf-8")
            with patch.dict(os.environ, {}, clear=True):
                actual = Settings(_env_file=path)
            self.assertEqual(actual.redis_cache_url, value["redis"]["cache_url"])
            self.assertEqual(actual.redis_coordination_url, value["redis"]["coordination_url"])
            self.assertEqual(actual.model_concurrency_initial, 24)
            self.assertEqual(actual.model_brief_share, 0.4)
            self.assertEqual(actual.worker_concurrency, 40)
            self.assertEqual(actual.cache_max_bytes, 1048576)

    def test_old_toml_remains_valid_without_new_groups(self):
        value = config()
        del value["redis"], value["capacity"]
        installer.validate(value, prepare=True)
        self.assertEqual(installer.capacity_env_values(value), {})

    def test_invalid_redis_and_capacity_values_are_rejected_without_credentials(self):
        base = config()
        changes = [
            ("redis", "cache_url", "http://secret@host/0"),
            ("redis", "coordination_url", "redis://secret@host:bad/0"),
            ("redis", "cache_url", "redis://secret@host/0?socket_timeout=0"),
            ("redis", "cache_url", "redis://secret@host/0\nRADAR_OTHER=value"),
            ("redis", "cache_max_bytes", True),
            ("redis", "namespace", "bad:namespace"),
            ("capacity", "model_concurrency_initial", 33),
            ("capacity", "model_concurrency_max", 10),
            ("capacity", "running_jobs_per_user", 64),
            ("capacity", "model_brief_share", float("nan")),
            ("capacity", "model_brief_share", True),
            ("capacity", "unknown_field", 5),
        ]
        for section, key, data in changes:
            with self.subTest(section=section, key=key):
                value = deepcopy(base)
                value[section][key] = data
                with self.assertRaises(installer.DeployError) as error:
                    installer.validate(value, prepare=True)
                self.assertNotIn("secret@", str(error.exception))
        base["redis"].update(cache_url="redis://a:first@host:6379/0", coordination_url="redis://b:second@host:6379/1")
        with self.assertRaisesRegex(installer.DeployError, "独立"):
            installer.validate(base, prepare=True)

    def test_update_preserves_credentials_multiline_and_unknown_fields_with_backup(self):
        original = "# operator note\nRADAR_AUTH_SECRET='unchanged'\nRADAR_MCP_URL='http://existing/mcp'\nCUSTOM='first\nRADAR_MODEL_CONCURRENCY_MAX=not-a-setting\nlast'\nRADAR_REDIS_CACHE_URL='redis://old/0'\n"
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / ".env"
            path.write_text(original, "utf-8")
            values = installer.capacity_env_values(config())
            values["RADAR_REDIS_CACHE_URL"] = "redis://user:p%40ss@localhost:6379/0"
            with redirect_stdout(io.StringIO()) as output:
                installer.update_capacity_env(values, path)
            result = dotenv_values(path, interpolate=False)
            self.assertEqual(result["RADAR_AUTH_SECRET"], "unchanged")
            self.assertEqual(result["RADAR_MCP_URL"], "http://existing/mcp")
            self.assertEqual(result["CUSTOM"], "first\nRADAR_MODEL_CONCURRENCY_MAX=not-a-setting\nlast")
            self.assertEqual(result["RADAR_REDIS_CACHE_URL"], values["RADAR_REDIS_CACHE_URL"])
            self.assertEqual(result["RADAR_MODEL_CONCURRENCY_MAX"], "32")
            self.assertEqual(next(Path(root).glob(".env.capacity-backup-*")).read_text("utf-8"), original)
            self.assertNotIn("p%40ss", output.getvalue())
            self.assertEqual(list(Path(root).glob(".capacity-*")), [])

    def test_invalid_update_does_not_replace_existing_env(self):
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / ".env"
            path.write_text("KEEP=original\n", "utf-8")
            values = installer.capacity_env_values(config())
            values["RADAR_REDIS_CACHE_URL"] = "malformed\nvalue"
            with self.assertRaises(installer.DeployError):
                installer.update_capacity_env(values, path)
            self.assertEqual(path.read_text("utf-8"), "KEEP=original\n")
            self.assertEqual(list(Path(root).glob(".capacity-*")), [])

    def test_prepare_existing_env_stays_unchanged_without_update_option(self):
        with tempfile.TemporaryDirectory() as root:
            source = Path(root)
            python = source / ".venv" / ("Scripts/python.exe" if os.name == "nt" else "bin/python")
            python.parent.mkdir(parents=True)
            python.touch()
            env = source / ".env"
            env.write_text("KEEP=operator-value\n", "utf-8")
            with patch.object(installer, "SOURCE", source), patch.object(installer.subprocess, "run") as run, redirect_stdout(io.StringIO()):
                run.return_value.returncode = 0
                installer.prepare_environment(config())
            self.assertEqual(env.read_text("utf-8"), "KEEP=operator-value\n")

    def test_generated_service_checks_capacity_with_its_own_venv(self):
        worker = installer.service(config(), worker=True)
        self.assertIn("ExecStartPre=-/opt/bioradar/backend/.venv/bin/python -m radar_backend.capacity check", worker)
        self.assertNotIn("ExecStartPre", installer.service(config(), worker=False))

    def test_check_option_stays_offline_for_update(self):
        with patch("sys.argv", ["install.py", "--config", "unused.toml", "--update-capacity", "--check"]), patch.object(installer, "load_config", return_value=config()), patch.object(installer.subprocess, "run") as run, redirect_stdout(io.StringIO()):
            installer.main()
            run.assert_not_called()


@unittest.skipUnless(os.environ.get("RADAR_TEST_REDIS_URL"), "requires isolated Redis test URL")
class RedisPasswordIntegrationTests(unittest.TestCase):
    def test_toml_password_authenticates_cache_and_coordination_and_reports_bad_password(self):
        from uuid import uuid4

        from radar_backend.capacity import inspect_capacity
        from radar_backend.model_admission import ModelAdmission
        from radar_backend.response_cache import cache_for

        parsed = urlsplit(os.environ["RADAR_TEST_REDIS_URL"])
        if not parsed.password:
            self.skipTest("requires password-protected test Redis")
        plain_url = parsed._replace(netloc=parsed.netloc.rsplit("@", 1)[-1]).geturl()
        value = {"redis": {"cache_url": plain_url, "cache_password": unquote(parsed.password),
                            "cache_username": unquote(parsed.username or "")}, "capacity": {}}
        installer.validate_capacity(value)
        with tempfile.TemporaryDirectory() as root:
            path = Path(root) / ".env"
            path.write_text(installer.dotenv({**installer.capacity_env_values(value),
                                             "RADAR_AUTH_SECRET": "test-only-" + "x"*40,
                                             "RADAR_REDIS_NAMESPACE": "test" + uuid4().hex}), "utf-8")
            with patch.dict(os.environ, {}, clear=True):
                settings = Settings(_env_file=path)
            cache = cache_for(settings)
            key = cache.key(["authentication"])
            try:
                cache.put(key, {"connected": True}, 30)
                self.assertEqual(cache.get(key), {"connected": True})
            finally:
                cache.client.delete(key)
                cache.client.close()
            coordination = settings.model_copy(update={"redis_cache_url": "", "redis_coordination_url": settings.redis_cache_url})
            gate = ModelAdmission(coordination)
            try:
                gate.initialize()
                self.assertTrue(inspect_capacity(coordination)["ready"])
                self.assertTrue(gate.step("acquire", "ticket", "user", "brief"))
                gate.step("release", "ticket", "user", "brief")
            finally:
                gate.client.delete(gate.key)
                gate.client.close()
            value["redis"]["cache_password"] = "wrong-" + uuid4().hex
            bad_url = installer.capacity_env_values(value)["RADAR_REDIS_CACHE_URL"]
            failure = inspect_capacity(coordination.model_copy(update={"redis_coordination_url": bad_url}))
            self.assertFalse(failure["ready"])
            self.assertEqual(failure["coordination"]["status"], "authentication_failed")
            no_auth = Redis.from_url(plain_url, protocol=2)
            try:
                with self.assertRaises(AuthenticationError):
                    no_auth.ping()
            finally:
                no_auth.close()
