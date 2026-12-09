from contextlib import contextmanager
from types import SimpleNamespace
from unittest import TestCase
from unittest.mock import Mock, patch

from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy.exc import TimeoutError as PoolTimeoutError

from radar_backend.admin import AdminAuth
from radar_backend.api import create_app
from radar_backend.config import Settings
from radar_backend.storage import Database


def settings(**overrides):
    return Settings(_env_file=None, auth_secret="capacity-test-" + "x" * 32, **overrides)


class ServiceCapacityTests(TestCase):
    def test_service_pools_preserve_shared_fallback_and_zero_overflow(self):
        config = settings(
            db_pool_size=2,
            db_max_overflow=1,
            db_pool_timeout_seconds=30,
            api_db_pool_size=8,
            api_db_max_overflow=4,
            api_db_pool_timeout_seconds=5,
            worker_db_max_overflow=0,
        )
        expectations = {"api": (8, 4, 5), "worker": (2, 0, 30), None: (2, 1, 30)}
        with patch("radar_backend.storage.create_engine") as create_engine:
            for role, (size, overflow, timeout) in expectations.items():
                Database.from_settings(config, role=role)
                self.assertEqual(
                    create_engine.call_args.kwargs,
                    dict(pool_pre_ping=True, pool_size=size, max_overflow=overflow, pool_timeout=timeout),
                )

    def test_admin_login_releases_connection_before_password_verification(self):
        account = SimpleNamespace(
            id="05f3511a-6317-434d-a163-5253888e626b", password_hash="test-hash", token_version=1
        )
        current = SimpleNamespace(**vars(account), username="editor", active=True)
        connection_held = False
        read_session, write_session = Mock(), Mock()
        read_session.execute.return_value.one_or_none.return_value = account
        write_session.get.return_value = current

        @contextmanager
        def connection(session):
            nonlocal connection_held
            self.assertFalse(connection_held)
            connection_held = True
            try:
                yield session
            finally:
                connection_held = False

        sessions = Mock(side_effect=lambda: connection(read_session))
        sessions.begin.side_effect = lambda: connection(write_session)
        login = AdminAuth(SimpleNamespace(session=sessions), settings()).login
        credentials = SimpleNamespace(username="editor", password="password")

        def verify(*_):
            self.assertFalse(connection_held)
            return True

        with patch("radar_backend.admin.password_valid", side_effect=verify):
            self.assertEqual(login(credentials, "local")["username"], "editor")
            current.token_version += 1
            with self.assertRaises(HTTPException) as refused:
                login(credentials, "local")
        self.assertEqual(refused.exception.status_code, 401)
        write_session.add.assert_called_once()

    def test_pool_timeout_returns_service_unavailable(self):
        db = SimpleNamespace(session=Mock(side_effect=PoolTimeoutError("pool exhausted")))
        with TestClient(create_app(settings(), db)) as client:
            response = client.post(
                "/api/v1/admin/auth/login", json={"username": "editor", "password": "password"}
            )
        self.assertEqual(response.status_code, 503)
        self.assertEqual(response.headers["Retry-After"], "1")
        self.assertEqual(response.json()["code"], 503)
