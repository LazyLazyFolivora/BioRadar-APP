import secrets
from dataclasses import dataclass

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text

from radar_backend.api import create_app
from radar_backend.auth import password_hash
from radar_backend.config import Configuration, Settings
from radar_backend.generation import Pipeline
from radar_backend.jobs import Jobs
from radar_backend.services import ContentService, TopicService
from radar_backend.storage import Base, Database
from radar_backend.workers import WorkerHealth


@dataclass
class Harness:
    settings: Settings
    db: Database
    jobs: Jobs
    pipeline: Pipeline
    topics: TopicService
    contents: ContentService
    client: TestClient
    a: dict
    b: dict


@pytest.fixture(scope="session")
def passwords():
    return password_hash("test-password")


@pytest.fixture
def h(passwords):
    schema = "test_" + secrets.token_hex(8)
    settings = Settings(
        environment="test",
        auth_secret="test-key-" + "x" * 40,
        llm_mode="fixture",
        mcp_mode="fixture",
        auth_users={
            "alice": {"user_id": "alice", "password_hash": passwords},
            "bob": {"user_id": "bob", "password_hash": passwords},
        },
    )
    admin = Database(settings.database_url)
    with admin.engine.begin() as conn:
        conn.execute(text(f'CREATE SCHEMA "{schema}"'))
    db = Database(settings.database_url)
    from sqlalchemy import event

    @event.listens_for(db.engine, "connect")
    def set_schema(connection, record):
        old = connection.autocommit
        connection.autocommit = True
        with connection.cursor() as cursor:
            cursor.execute(f'SET search_path TO "{schema}"')
        connection.autocommit = old

    Base.metadata.create_all(db.engine)
    WorkerHealth(db).touch()  # Model a live dependency for API unit tests; liveness has dedicated tests.
    config = Configuration(settings)
    jobs = Jobs(db, config)
    app = create_app(settings, database=db)
    with TestClient(app) as client:
        headers = []
        for name in ("alice", "bob"):
            response = client.post(
                "/api/v1/mobile/auth/login", json={"username": name, "password": "test-password"}
            )
            assert response.status_code == 200
            headers.append({"Authorization": "Bearer " + response.json()["data"]["token"]})
        yield Harness(
            settings,
            db,
            jobs,
            Pipeline(settings, db),
            TopicService(db, config, jobs),
            ContentService(db, config),
            client,
            *headers,
        )
    db.close()
    # Only the randomly named test schema created by this fixture is removed.
    assert schema.startswith("test_") and len(schema) == 21
    with admin.engine.begin() as conn:
        conn.execute(text(f'DROP SCHEMA "{schema}" CASCADE'))
    admin.close()
