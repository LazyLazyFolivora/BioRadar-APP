import io
import json
import unittest
from contextlib import redirect_stderr, redirect_stdout
from unittest.mock import Mock, patch

from redis.exceptions import AuthenticationError, ConnectionError, NoPermissionError

from radar_backend.capacity import coordination_summary, inspect_capacity, main
from radar_backend.config import Settings
from radar_backend.model_admission import initial_state


def settings(**kwargs):
    return Settings(_env_file=None, auth_secret="diagnostics-" + "x" * 40, **kwargs)


class CapacityDiagnosticTests(unittest.TestCase):
    def test_authentication_and_acl_errors_are_distinguished_without_leaking_secrets(self):
        s = settings(redis_cache_url="redis://example/0")
        for exception, status in ((AuthenticationError, "authentication_failed"), (NoPermissionError, "permission_denied")):
            with patch("radar_backend.capacity.cache_for", side_effect=exception("private credential")):
                result = inspect_capacity(s)
            self.assertEqual(result["cache"]["status"], status)
            self.assertNotIn("private credential", json.dumps(result))
            with patch("radar_backend.capacity.run", side_effect=exception("private credential")), redirect_stderr(io.StringIO()) as error:
                with self.assertRaises(SystemExit):
                    main()
            self.assertNotIn("private credential", error.getvalue())

    def test_disabled_mode_does_not_connect_to_redis(self):
        with patch("radar_backend.capacity.ModelAdmission") as gate:
            self.assertEqual(inspect_capacity(settings())["mode"], "single_consumer")
            gate.assert_not_called()

    def test_stale_and_mismatched_state_do_not_expose_principals(self):
        s = settings()
        state = initial_state(s, 100)
        state["active"]["private-ticket"] = {"owner": "private-user", "touched": 100}
        result = coordination_summary(state, s, 300)
        self.assertEqual(result["status"], "reserved_stale")
        self.assertEqual(result["stale"], 1)
        self.assertNotIn("private", json.dumps(result))
        state["maximum"] = 30
        self.assertEqual(coordination_summary(state, s, 100)["status"], "config_mismatch")

    def test_cache_outage_allows_controlled_fallback(self):
        with patch("radar_backend.capacity.cache_for", side_effect=ConnectionError("private-url")):
            result = inspect_capacity(settings(redis_cache_url="redis://example/0"))
        self.assertTrue(result["ready"])
        self.assertEqual(result["cache"]["status"], "unavailable")
        self.assertNotIn("private-url", json.dumps(result))

    def test_shared_instance_and_eviction_policy_are_rejected(self):
        s = settings(redis_cache_url="redis://example/0", redis_coordination_url="redis://example/1")
        cache, gate = Mock(), Mock()
        cache.client.info.return_value = {"run_id": "same-instance"}
        gate.client.info.return_value = {"run_id": "same-instance"}
        with patch("radar_backend.capacity.cache_for", return_value=cache), patch("radar_backend.capacity.ModelAdmission", return_value=gate):
            result = inspect_capacity(s)
            self.assertEqual(result["coordination"]["status"], "shared_cache_instance")
            self.assertFalse(result["ready"])
            gate.client.info.return_value = {"run_id": "separate"}
            gate.client.config_get.return_value = {"maxmemory-policy": "allkeys-lru"}
            self.assertEqual(inspect_capacity(s)["coordination"]["status"], "unsafe_eviction_policy")

    def test_production_requires_healthy_aof(self):
        s = settings(environment="production", mcp_mode="http", mcp_url="http://example/mcp",
                     redis_coordination_url="redis://example/0")
        gate = Mock()
        gate.client.config_get.return_value = {"maxmemory-policy": "noeviction"}
        gate.client.info.return_value = {"aof_enabled": 0}
        gate.client.get.return_value = json.dumps(initial_state(s, 100))
        gate.client.time.return_value = (100, 0)
        with patch("radar_backend.capacity.ModelAdmission", return_value=gate):
            self.assertEqual(inspect_capacity(s)["coordination"]["status"], "persistence_unavailable")
            gate.client.info.return_value = {"aof_enabled": 1, "aof_last_write_status": "ok"}
            self.assertTrue(inspect_capacity(s)["ready"])
            state = initial_state(s, 0)
            state['active']['uncertain'] = {'touched': -100}
            gate.client.get.return_value = json.dumps(state)
            result = inspect_capacity(s)
            self.assertTrue(result['ready'])
            self.assertEqual(result['coordination']['status'], 'reserved_stale')
            self.assertTrue(result['warnings'])
            gate.client.get.return_value = '{"invalid": true}'
            self.assertEqual(inspect_capacity(s)["coordination"]["status"], "invalid_config_or_state")

    def test_cli_failure_is_nonzero_without_credentials(self):
        errors = io.StringIO()
        with patch("radar_backend.capacity.run", side_effect=ValueError("redis://secret@example/0")), redirect_stderr(errors):
            with self.assertRaises(SystemExit) as failure:
                main()
        self.assertEqual(failure.exception.code, 1)
        self.assertNotIn("secret", errors.getvalue())

    def test_unready_check_returns_nonzero(self):
        result = {"ready": False, "coordination": {"status": "uninitialized"}}
        with patch("sys.argv", ["capacity", "check"]), patch("radar_backend.capacity.effective_settings", return_value=settings()), patch("radar_backend.capacity.Settings"), patch("radar_backend.capacity.inspect_capacity", return_value=result), redirect_stdout(io.StringIO()):
            with self.assertRaises(SystemExit) as failure:
                main()
        self.assertEqual(failure.exception.code, 1)
