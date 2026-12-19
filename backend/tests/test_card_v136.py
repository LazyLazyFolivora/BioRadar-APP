import json
import os
import unittest
from pathlib import Path
from unittest.mock import patch

import test_library
from fastapi import HTTPException
from fastapi.testclient import TestClient
from sqlalchemy import select

from radar_backend.api import create_app
from radar_backend.ask_runs import Runs
from radar_backend.card_contract import CARD_V13
from radar_backend.direct_cards import project
from radar_backend.documents import decorate_summaries, document_v11
from radar_backend.media import authorized_image, insert_figures
from radar_backend.storage import ContentCitation
from radar_backend.sync import ingest_page
from test_direct_cards import complete_card
from test_hosted_v134 import token


SAMPLES = (Path(__file__).resolve().parents[2] / "BioRadar-APP生产联调包-v1.3.6" / "v1.3.6"
           / "图块与研判验收样本-v1.3.6.json")


class BlockTests(unittest.TestCase):
    def test_visual_paths_dedup_and_scope(self):
        sha = "a" * 64
        original = dict(block_type="visual", kind="original_media", media_sha256=sha,
                        media_id="m-12", image_url="/api/v1/upstream/media/m-12", caption="图注",
                        attribution="来源", insert_after="core_fact", source_ref="private")
        chart = dict(block_type="visual", kind="data_chart", media_sha256=sha, caption="图表",
                     image_url="/api/v1/upstream/custom-topics/charts/" + sha + ".png", insert_after="grilling")
        card = dict(card_id="a", cover_media_url=original["image_url"], app_blocks={"blocks": [
            original, original, chart, dict(chart, image_url="https://invalid.test/a.png"),
            dict(original, media_id="m-20"), dict(chart, media_sha256="b" * 64)]})
        blocks = [dict(type="paragraph"), dict(type="paragraph")]
        insert_figures(blocks, [card], {"a": "c1"}, None, True)
        self.assertEqual([b["type"] for b in blocks], ["paragraph", "figure", "paragraph", "figure"])
        self.assertEqual(blocks[1]["media_handle"], "m-12")
        self.assertNotIn("source_ref", blocks[1])
        self.assertEqual(blocks[3]["image_url"], "/custom-topics/charts/" + sha + ".png")
        self.assertNotIn("media_handle", blocks[3])

    def test_judgment_requires_support(self):
        card = dict(complete_card(), card_type="judgment_card", topic_id="fixed_risk_signals",
                    app_blocks={"blocks": [dict(block_type="judgment", claim="需要核实", alternatives=["其他可能"],
                                               falsifiers=["不成立的条件"])]})
        self.assertIsNone(project(card))
        card["verify"] = dict(biocheck_status="supported", status="supported", mode="biocheck_live")
        self.assertEqual(project(card)["document"]["judgment"]["falsifiers"], ["不成立的条件"])


@unittest.skipUnless(os.getenv("RADAR_TEST_DATABASE_URL") and SAMPLES.exists(), "requires local handoff and test DB")
class SampleTests(unittest.TestCase):
    setUp = test_library.LibraryTests.setUp
    tearDown = test_library.LibraryTests.tearDown

    def test_research_hint_is_private_and_idempotent(self):
        from uuid import uuid4

        runs = Runs(self.db, self.settings)
        identity = str(uuid4())
        runs.submit("A", identity, "问题", None, "关注进展")
        runs.submit("A", identity, "问题", None, "关注进展")
        result = runs.read_run("A", identity)
        self.assertEqual(result["question"], "问题")
        self.assertNotIn("关注进展", str(result))
        with self.assertRaises(HTTPException) as conflict:
            runs.submit("A", identity, "问题", None, "其他角度")
        self.assertEqual(conflict.exception.status_code, 409)

    def test_handoff_to_reader(self):
        samples = json.loads(SAMPLES.read_text("utf-8-sig"))["samples"]
        cards = sorted([s["card"] for s in samples], key=lambda card: card["seq"])
        ingest_page(self.db, "sample", "test", 0, dict(consumer_id="test", mode="pull", schema_version=CARD_V13,
                    since_seq=0, next_since_seq=cards[-1]["seq"], cards=cards))
        with self.db.session() as session:
            ids = {row.snapshot_json["seq"]: row.content_id for row in session.scalars(select(ContentCitation))}
            self.assertEqual(set(ids), {9359, 9522, 9484, 9176, 9179})
            for seq, key in ids.items():
                article = self.contents.detail(key, "A")
                doc = document_v11(session, article, "A")
                summary = decorate_summaries(session, [article], "A")[0]
                figures = [b for b in doc["blocks"] if b["type"] == "figure"]
                if seq in (9176, 9179):
                    self.assertEqual(summary["card_kind"], "judgment")
                    self.assertIn("judgment_box", [b["type"] for b in doc["blocks"]])
                    self.assertTrue(doc["judgment"]["alternatives"] and doc["judgment"]["falsifiers"])
                elif seq == 9359:
                    self.assertEqual(summary["cover_media"]["handle"], "m-4654")
                    self.assertEqual([f["media_handle"] for f in figures], ["m-4654","m-4655","m-4657","m-4659"])
                else:
                    self.assertEqual(len(figures), 2 if seq == 9484 else 1)
                    self.assertTrue(all(f["kind"] == "data_chart" for f in figures))
        self.assertEqual(len(self.contents.page("A", upstream_topic="fixed_risk_signals").items), 2)
        for topic in ("adc_global", "glp1_metabolic", "jiangsu_pharma", "multi_target"):
            self.assertFalse(self.contents.page("A", upstream_topic=topic).items)
        with patch("radar_backend.media.fetch_image", return_value="ok") as fetch:
            self.assertEqual(authorized_image(self.db, self.settings, "m-4655", owner="A"), "ok")
            self.assertEqual(len(fetch.call_args.args[2]), 64)
            with self.assertRaises(HTTPException):
                authorized_image(self.db, self.settings, "m-999999", owner="A")
        with TestClient(create_app(self.settings, self.db), base_url="https://testserver") as client:
            prefix = "/api/v1/mobile"
            client.headers["Authorization"] = token(self.settings, "reader-a")
            response = client.get(prefix + "/feed", params={"kind": "judgment", "page": 1})
            response.raise_for_status()
            self.assertEqual({i["doc_id"] for i in response.json()["data"]["items"]}, {ids[9176], ids[9179]})
            response = client.get(prefix + "/articles/" + ids[9484])
            response.raise_for_status()
            figures = [b for b in response.json()["data"]["blocks"] if b["type"] == "figure"]
            self.assertEqual(len(figures), 2)
            for figure in figures:
                self.assertTrue(figure["image_url"].startswith("/custom-topics/charts/"))
                self.assertTrue(figure["image_proof"])
                self.assertNotIn("source_ref", figure)
            client.headers["Authorization"] = token(self.settings, "reader-b")
            self.assertEqual(client.get(prefix + figures[0]["image_url"],
                                        params={"proof": figures[0]["image_proof"]}).status_code, 404)
