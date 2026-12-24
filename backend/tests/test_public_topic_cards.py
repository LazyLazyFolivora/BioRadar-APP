import os
import unittest
from unittest.mock import AsyncMock, patch

import test_library
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import select
from test_direct_cards import complete_card
from test_hosted_v134 import token

from radar_backend.api import create_app
from radar_backend.card_contract import card_validator
from radar_backend.direct_cards import sync_card
from radar_backend.storage import Content
from radar_backend.sync import metadata_only, upstream_namespace


class WatchlistTests(unittest.TestCase):
    def test_topic_membership_is_validated_metadata(self):
        validator = card_validator()

        def errors(value):
            return [e for e in validator.iter_errors({"watchlist_ids": value})
                    if e.validator != "required"]

        self.assertFalse(errors(["adc_global", "multi_target"]))
        self.assertFalse(errors([]))
        for value in ("adc_global", [None], [1], [""], ["x" * 129]):
            self.assertTrue(errors(value))
        self.assertTrue(metadata_only({"seq": 1}, {"seq": 2, "watchlist_ids": ["adc_global"]}))


@unittest.skipUnless(os.getenv("RADAR_TEST_DATABASE_URL"), "requires isolated PostgreSQL test URL")
class PublicTopicTests(unittest.TestCase):
    setUp = test_library.LibraryTests.setUp
    tearDown = test_library.LibraryTests.tearDown

    def test_recommended_directory_groups_public_titles_and_survives_upstream_failure(self):
        from radar_backend.featured import Featured

        path = "/api/v1/mobile/topic-directory"
        local = {"official_topics": [{"topic_id": "rare", "label": "罕见病监管动态"},
                                     {"topic_id": "news_home", "label": "首页推送流"}],
                 "judgment_banner": None, "personal_topics_label": "我的定制专题"}
        public = [{"topic_id": key, "visibility": "public", "title": key, "result": {"body": "全文"}}
                  for key in ("jiangsu_pharma", "multi_target", "rare", "adc_global", "glp1_metabolic")]
        public.extend([None, {"topic_id": "../abc", "visibility": "public", "title": "bad"},
                       {"topic_id": "alias", "visibility": "public", "title": "多靶标 前沿追踪"},
                       {"topic_id": "secret", "visibility": "private", "owner_user_id": "reader-a", "title": "private"},
                       {"topic_id": "foreign", "visibility": "public", "owner_user_id": "reader-b", "title": "foreign"}])
        upstream = AsyncMock(return_value={"items": public})
        with patch("radar_backend.hosted_upstream.json_call", upstream), \
                patch("radar_backend.featured.navigation", return_value=(Featured(revision=1, items=[]), local)), \
                TestClient(create_app(self.settings, self.db), base_url="https://testserver") as client:
            self.assertEqual(client.get(path).status_code, 401)
            client.headers["Authorization"] = token(self.settings, "reader-a")
            data = client.get(path).json()["data"]
            self.assertEqual([t["topic_id"] for t in data["official_topics"]], ["multi_target", "rare"])
            self.assertEqual([t["topic_id"] for t in data["tracking_topics"]],
                             ["adc_global", "jiangsu_pharma", "glp1_metabolic"])
            self.assertTrue(data["official_topics"][0]["hosted"])
            self.assertNotIn("全文", str(data))
            self.assertNotIn("job_ids", data)
            upstream.assert_awaited_once()
            self.assertEqual(upstream.await_args.args[1], "reader-a")
            with patch("radar_backend.featured.navigation", side_effect=AssertionError):
                self.assertNotIn("tracking_topics", client.get(path, params={"offset": 8}).json()["data"])
            upstream.assert_awaited_once()
            for failure in (HTTPException(503, "offline"), TimeoutError()):
                upstream.side_effect = failure
                degraded = client.get(path).json()["data"]
                self.assertTrue(degraded["tracking_unavailable"])
                self.assertEqual([t["topic_id"] for t in degraded["official_topics"]], ["multi_target", "rare"])

    def test_related_cards_use_sequence_order_and_published_scope(self):
        namespace = upstream_namespace(self.config.effective(self.db).settings)
        sha = "b" * 64
        chart = dict(block_type="visual", kind="data_chart", media_sha256=sha, caption="图表",
                     image_url="/api/v1/upstream/custom-topics/charts/" + sha + ".png")
        photo = dict(block_type="visual", kind="original_media", media_sha256=sha, caption="原图",
                     media_id="m-27", image_url="/api/v1/upstream/media/m-27", attribution="原文")
        with self.db.session.begin() as session:
            for seq, blocks in [(1, [photo]), (2, [chart]), (3, []), (4, [])]:
                card = dict(complete_card(seq), app_blocks={"blocks": blocks})
                self.assertEqual(sync_card(session, card, namespace if seq != 4 else "other"), "created")
            session.flush()
            session.scalar(select(Content).where(Content.input_scope["upstream_seq"].as_integer() == 3)).status = "withdrawn"

        data = dict(topic_id="multi_target", visibility="public", main_card_seqs=[2, 1, 3, 4, 1, 9])
        path = "/api/v1/mobile/custom-topics/multi_target"
        with patch("radar_backend.hosted_upstream.json_call", new=AsyncMock(side_effect=lambda *a, **kw: dict(data))), \
                TestClient(create_app(self.settings, self.db), base_url="https://testserver") as client:
            client.headers["Authorization"] = token(self.settings, "reader-a")
            self.assertNotIn("related_articles", client.get(path).json()["data"])
            page = client.get(path, params={"article_offset": 0}).json()["data"]["related_articles"]
            self.assertEqual(page["total"], 2)
            self.assertEqual([i["upstream_seq"] for i in page["items"]], [2, 1])
            self.assertTrue(page["items"][0]["cover_media"]["image_proof"])
            self.assertEqual(page["items"][1]["cover_media"]["handle"], "m-27")
            self.assertIsNone(page["next_offset"])
            data.update(visibility="private", owner_user_id="reader-a")
            self.assertNotIn("related_articles", client.get(path, params={"article_offset": 0}).json()["data"])
