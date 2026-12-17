import json
import tempfile
import unittest
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from radar_backend.auth import Auth, password_hash
from radar_backend.admin import AdminAuth, make_admin_router
from radar_backend.config import Settings
from radar_backend.insight_reports import MAX_JOURNAL_BYTES, insight_reports_router


class InsightReportTests(unittest.TestCase):
    prefix = "/api/v1/mobile/daily"
    admin_path = "/api/v1/admin/journals"
    admin_headers = {"Authorization": "Bearer test-admin", "Content-Type": "application/pdf"}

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
        admin = patch.object(AdminAuth, "authenticate", staticmethod(self.authenticate_admin))
        admin.start()
        self.addCleanup(admin.stop)
        app.include_router(make_admin_router(SimpleNamespace(), SimpleNamespace(settings=settings), SimpleNamespace()))
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.token = Auth(settings).login("reader", "test-password", "test")["token"]

    def get(self, path):
        return self.client.get(self.prefix + path, headers={"Authorization": "Bearer " + self.token})

    @staticmethod
    def authenticate_admin(value):
        if value != "Bearer test-admin":
            raise HTTPException(401)
        return SimpleNamespace(username="editor")

    def upload(self, content=b"%PDF-1.7\n%%EOF", *, month="2026-11", title="November", headers=None):
        return self.client.post(self.admin_path, params={"month": month, "title": title},
                                content=content, headers=self.admin_headers if headers is None else headers)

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

    def test_admin_upload_is_visible_and_preserves_existing_catalog(self):
        self.publish()
        before = json.loads((self.root / "published.json").read_bytes())
        self.assertEqual(self.client.get(self.admin_path).status_code, 401)
        self.assertEqual(self.upload(headers={"Authorization": "Bearer " + self.token,
                                              "Content-Type": "application/pdf"}).status_code, 401)
        response = self.upload()
        self.assertEqual(response.status_code, 201, response.text)
        published = response.json()["data"]["issue"]
        self.assertIn(published, self.get("/journals").json()["data"]["issues"])
        self.assertEqual(self.get(f"/journals/{published['id']}/pdf").content, b"%PDF-1.7\n%%EOF")
        updated = json.loads((self.root / "published.json").read_bytes())
        self.assertEqual(updated["issues"], before["issues"])
        self.assertEqual(updated["evidence"], before["evidence"])
        self.assertEqual(self.upload().json()["data"]["issue"], published)
        self.assertEqual(self.upload(title="Replacement").status_code, 409)
        self.assertEqual(json.loads((self.root / "published.json").read_bytes()), updated)

    def test_failed_uploads_leave_no_visible_issue_or_pdf(self):
        self.assertEqual(self.upload(b"%PDF-1.7 truncated").status_code, 422)
        self.assertEqual(self.upload(headers={**self.admin_headers, "Content-Length": str(MAX_JOURNAL_BYTES + 1)}).status_code, 413)
        with patch("radar_backend.insight_reports.atomic_write", side_effect=OSError):
            self.assertEqual(self.upload().status_code, 503)
        self.assertEqual(self.get("/journals").json()["data"]["issues"], [])
        self.assertEqual(list(self.root.glob("*.pdf")), [])
        self.assertEqual(list(self.root.glob(".journal-*")), [self.root / ".journal-publish.lock"])
