import json
import os
import tempfile
import unittest
from datetime import datetime, timezone
from pathlib import Path

import test_library
from fastapi import FastAPI
from fastapi.testclient import TestClient
from test_hosted_v134 import token

from radar_backend.insight_reports import insight_reports_router
from radar_backend.storage import Content, ContentCitation, ContentRevision


@unittest.skipUnless(os.getenv("RADAR_TEST_DATABASE_URL"), "requires isolated PostgreSQL test URL")
class InsightBriefTests(unittest.TestCase):
    setUp = test_library.LibraryTests.setUp
    tearDown = test_library.LibraryTests.tearDown

    def client(self):
        app = FastAPI()
        app.include_router(insight_reports_router(self.settings, self.db))
        client = TestClient(app, base_url="https://testserver/api/v1/mobile/daily/")
        client.headers["Authorization"] = token(self.settings, "reader-a")
        return client

    def add(self, title, at, event="same", url="https://example.org/news", **overrides):
        values = dict(kind="brief", source="platform", requested_at=at, published_at=at, dedupe_key=title)
        with self.db.session.begin() as session:
            post = Content(**(values | overrides))
            session.add(post)
            session.flush()
            session.add(ContentRevision(content_id=post.id, revision=1, title=title, summary="摘要",
                                        body="全文", sections_json=[], document_json={"column_code": "pharmacy"}))
            session.flush()
            session.add(ContentCitation(content_id=post.id, revision=1, citation_no=1, upstream_card_id=title,
                                        result_nature="lead", snapshot_json={
                                            "event_key": event, "importance_score": 93, "private": "hidden",
                                            "citations": [{"source_id": "test", "version_id": "v1",
                                                           "source_url": url}],
                                        }))
            return post.id

    def test_current_public_only_beijing_dates_and_source_access(self):
        at = datetime(2024, 3, 31, 16, tzinfo=timezone.utc)
        self.add("周日", at.replace(hour=15, minute=59))
        self.add("周一", at)
        current = self.add("最新", at.replace(hour=17), url="https://example.org/update")
        self.add("无原件", at, event="other", url="javascript:alert(1)")
        hidden = [self.add(str(i), at.replace(day=20), **kwargs) for i, kwargs in enumerate([
            dict(is_demo=True), dict(source="user", owner_user_id="reader-a"),
            dict(status="withdrawn"), dict(status="pending"), dict(published_at=at.replace(year=2099)),
        ])]
        with self.client() as client:
            self.assertEqual(client.get("issues").json()["data"]["issues"],
                             [{"date": "2024-03-31"}, {"date": "2024-04-01"}])
            self.assertEqual(client.get("issues/2024-03-21").status_code, 404)
            def read(day):
                return client.get("issues/" + day).json()["data"]["issue"]["sections"][0]["cards"]

            card, other = read("2024-04-01")
            self.assertEqual(card["id"], read("2024-03-31")[0]["id"])
            self.assertEqual((card["title"], card["nature"], card["importance"]), ("最新", "线索", 93))
            self.assertEqual(len(card["references"]), 2)
            self.assertNotIn("currentEvidenceId", other)
            self.assertNotIn("hidden", str(card))
            path = "evidence/" + card["currentEvidenceId"]
            evidence = client.get(path).json()["data"]["evidence"]
            self.assertEqual(evidence["url"], "https://example.org/update")
            self.assertEqual(evidence["versionId"], "v1")
            for uid in hidden:
                self.assertEqual(client.get(f"evidence/brief-{uid.replace('-', '')}-1-1-0").status_code, 404)
            with self.db.session.begin() as session:
                session.get(Content, current).status = "withdrawn"
            self.assertEqual(client.get(path).status_code, 404)
            client.headers.pop("Authorization")
            self.assertEqual(client.get("issues").status_code, 401)

    def test_editorial_override_and_journal_are_independent(self):
        self.add("快讯", datetime(2024, 4, 1, tzinfo=timezone.utc))
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            self.settings.insight_reports_dir = root
            (root / "published.json").write_text(json.dumps({
                "issues": [{"date": "2024-04-01", "sections": [{"title": "编辑精选"}]}],
                "journals": [{"month": "2024-04", "title": "智库月报", "id": "journal"}],
            }))
            (root / "journal.pdf").write_bytes(b"%PDF-1.4\n%%EOF")
            with self.client() as client:
                self.assertEqual(len(client.get("issues").json()["data"]["issues"]), 1)
                issue = client.get("issues/2024-04-01").json()["data"]["issue"]
                self.assertEqual(issue["sections"][0]["title"], "编辑精选")
                self.assertEqual(client.get("journals/journal/pdf").content, b"%PDF-1.4\n%%EOF")
