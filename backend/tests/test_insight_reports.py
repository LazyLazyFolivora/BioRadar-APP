import json
import tempfile
import unittest
from pathlib import Path

from fastapi import FastAPI
from fastapi.testclient import TestClient

from radar_backend.auth import Auth, password_hash
from radar_backend.config import Settings
from radar_backend.insight_reports import insight_reports_router


class InsightReportTests(unittest.TestCase):
    prefix = "/api/v1/mobile/daily"

    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        self.root = Path(directory.name)
        settings = Settings(
            environment="development",
            auth_secret="insight-test-only-12345678901234567890",
            auth_users={"reader": {"user_id": "reader", "password_hash": password_hash("test-password")}},
            insight_reports_dir=self.root,
        )
        app = FastAPI()
        app.include_router(insight_reports_router(settings))
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.token = Auth(settings).login("reader", "test-password", "test")["token"]

    def get(self, path):
        return self.client.get(self.prefix + path, headers={"Authorization": "Bearer " + self.token})

    def publish(self):
        (self.root / "published.json").write_text(json.dumps({
            "issues": [{
                "date": "2026-12-01",
                "sections": [{"title": "Clinical", "cards": [{"id": "card-a", "facts": [
                    {"text": "Registry updated", "evidenceIds": ["snapshot-a"]},
                ]}]}],
            }],
            "evidence": [{"id": "snapshot-a", "label": "Registry"}],
            "journals": [{"id": "journal-a", "month": "2026-12", "title": "December"}],
        }), encoding="utf-8")

    def test_authentication_and_published_report(self):
        self.publish()
        for path in ("/issues", "/issues/2026-12-01", "/evidence/snapshot-a",
                     "/journals", "/journals/journal-a/pdf"):
            with self.subTest(path=path):
                self.assertEqual(self.client.get(self.prefix + path).status_code, 401)
        self.assertEqual(self.get("/issues").json()["data"]["issues"], [{"date": "2026-12-01"}])
        issue = self.get("/issues/2026-12-01").json()["data"]["issue"]
        self.assertEqual(issue["sections"][0]["cards"][0]["facts"][0]["evidenceIds"], ["snapshot-a"])
        self.assertEqual(self.get("/evidence/snapshot-a").json()["data"]["evidence"]["label"], "Registry")
        self.assertEqual(self.get("/issues/2026-12-02").status_code, 404)
        self.assertEqual(self.get("/evidence/unpublished").status_code, 404)

    def test_journal_is_only_available_after_publication(self):
        (self.root / "journal-a.pdf").write_bytes(b"%PDF-1.7\n%%EOF")
        self.assertEqual(self.get("/journals").json()["data"]["issues"], [])
        self.assertEqual(self.get("/journals/journal-a/pdf").status_code, 404)
        self.publish()
        response = self.get("/journals/journal-a/pdf")
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.headers["content-type"], "application/pdf")
        self.assertTrue(response.headers["content-disposition"].startswith("inline;"))
        self.assertEqual(response.content, b"%PDF-1.7\n%%EOF")

    def test_invalid_publication_returns_service_unavailable(self):
        (self.root / "published.json").write_bytes(b"{")
        self.assertEqual(self.get("/issues").status_code, 503)
        self.publish()
        self.assertEqual(self.get("/journals/journal-a/pdf").status_code, 503)
