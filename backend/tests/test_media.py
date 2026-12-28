import base64
import hashlib
import os
import unittest
from unittest.mock import patch

import httpx
from fastapi import HTTPException
import test_library
from radar_backend.documents import document_v11, decorate_summaries
from radar_backend.media import authorized_image, card_media, fetch_image
from radar_backend.storage import Content, ContentCitation, ContentRevision

PNG=base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+j4MsAAAAASUVORK5CYII=")
SHA=hashlib.sha256(PNG).hexdigest()
MEDIA={"sha256":SHA,"url":"/api/v1/upstream/media/"+SHA,"caption":"试验流程图","attribution":"原始来源署名","kind":"pdf_figure","license":"可嵌图须署名"}


class MediaValidationTests(unittest.TestCase):
    def test_editorial_inline_images_preserve_placement_and_require_matching_digest(self):
        from radar_backend.media import insert_figures, visual_images

        visual = {"kind":"original_media", "block_type":"visual", "media_id":SHA,
                  "media_sha256":SHA, "image_url":MEDIA["url"], "caption":"原图", "attribution":"作者"}
        card = {"card_id":"manual:article", "app_blocks":{"blocks":[visual]}}
        blocks = [{"type":"paragraph"}, {"type":"figure", "media_handle":SHA}, {"type":"paragraph"}]
        media = insert_figures(blocks, [card], {}, None, False)
        self.assertEqual([item["handle"] for item in media], [SHA])
        self.assertEqual([item["type"] for item in blocks], ["paragraph","figure","paragraph"])
        self.assertFalse(list(visual_images({**card, "card_id":"upstream"})))
        visual["media_sha256"] = "1"*64
        self.assertFalse(list(visual_images(card)))

    def test_image_only_update_does_not_withdraw_supported_text(self):
        from radar_backend.sync import metadata_only
        previous={"card_id":"card","summary":"受理阶段","cover_media":None}
        self.assertTrue(metadata_only(previous,{**previous,"cover_media":MEDIA,"revision":2}))
        self.assertFalse(metadata_only(previous,{**previous,"summary":"已获批","cover_media":MEDIA}))

    def test_only_controlled_image_links(self):
        self.assertIsNotNone(card_media({"cover_media":MEDIA,"card_id":"card"}))
        self.assertIsNone(card_media({"cover_media":{**MEDIA,"url":"http://127.0.0.1/secret"}}))
        self.assertIsNone(card_media({"cover_media":{**MEDIA,"sha256":"../x"}}))

    def test_shared_image_client_never_forwards_reader_cookies(self):
        from radar_backend.config import Settings
        from radar_backend.media import image_client
        settings = Settings(_env_file=None, auth_secret="x"*40, mcp_url="http://upstream.test/mcp")
        calls = []
        def reply(request):
            calls.append(request)
            return httpx.Response(200, content=PNG, headers={"Set-Cookie":"reader=private; Path=/"})
        factory = httpx.Client
        with patch("radar_backend.media.httpx.Client",
                   side_effect=lambda **kw: factory(transport=httpx.MockTransport(reply), **kw)) as create:
            with image_client() as pool:
                for _ in range(2):
                    self.assertEqual(fetch_image(settings, SHA, pool=pool).body, PNG)
                    self.assertFalse(pool.is_closed)
            create.assert_called_once()
        self.assertTrue(pool.is_closed)
        self.assertEqual(len(calls), 2)
        self.assertNotIn("cookie", calls[1].headers)

    def test_fetch_authenticated_origin_without_redirect_or_html(self):
        from radar_backend.config import Settings
        settings=Settings(_env_file=None,auth_secret="media-test-"+"x"*40,mcp_url="http://upstream.test:9996/mcp",mcp_headers={"Authorization":"Bearer test"})
        requests=[]
        def reply(request):
            requests.append(request)
            return httpx.Response(200,content=PNG,headers={"content-type":"image/png"})
        client=httpx.Client(transport=httpx.MockTransport(reply))
        with patch("radar_backend.media.httpx.Client",return_value=client):
            response=fetch_image(settings,SHA)
        self.assertEqual(response.body,PNG)
        self.assertEqual(response.headers["cache-control"],"no-store")
        self.assertEqual(response.headers["vary"],"Authorization")
        self.assertEqual(str(requests[0].url),"http://upstream.test:9996/api/v1/upstream/media/"+SHA)
        self.assertEqual(requests[0].headers["Authorization"],"Bearer test")
        for status,body in [(302,b""),(200,b"<script>bad</script>"),(200,PNG+b"changed")]:
            client=httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(status,content=body)))
            with patch("radar_backend.media.httpx.Client",return_value=client),self.assertRaises(HTTPException):
                fetch_image(settings,SHA)


@unittest.skipUnless(os.environ.get("RADAR_TEST_DATABASE_URL"), "requires isolated PostgreSQL")
class MediaAccessTests(unittest.TestCase):
    setUp=test_library.LibraryTests.setUp
    tearDown=test_library.LibraryTests.tearDown
    source=test_library.LibraryTests.source

    def test_summary_combines_corrections_and_account_specific_read_times(self):
        from datetime import timedelta
        from sqlalchemy import event
        from radar_backend.storage import DocumentChange, DocumentReceipt, now

        source = self.source()
        stamp = now()
        with self.db.session.begin() as session:
            revision = session.get(ContentRevision, (source.id, 1))
            revision.document_json = {"commentary": [{"posted_at": stamp.isoformat()}]}
            for owner, delta in [("A", -1), ("B", 1)]:
                session.add(DocumentReceipt(content_id=source.id, user_id=owner,
                                            read_at=stamp + timedelta(days=delta)))
                session.add(DocumentChange(content_id=source.id, revision=1, kind="correction",
                                           summary="更正", reason="补充"))
        article = self.contents.detail(source.id, "A")
        with self.db.session() as session:
            calls = []
            event.listen(session.connection(), "before_cursor_execute", lambda *args: calls.append(args[2]))
            summary, = decorate_summaries(session, [article], "A")
            self.assertTrue(summary["has_correction"])
            self.assertEqual(summary["new_commentary_count"], 1)
            self.assertEqual(len(calls), 3)
            for owner in ("B", None):
                summary, = decorate_summaries(session, [article], owner)
                self.assertFalse(summary["has_new_commentary"])
                self.assertTrue(summary["has_correction"])

    def test_registered_media_requires_editorial_selection_and_the_current_owner(self):
        source = self.source()
        with self.db.session.begin() as session:
            citation = session.get(ContentCitation, (source.id, 1, 1))
            citation.snapshot_json = {**citation.snapshot_json, "cover_media_id": "m-2656",
                                      "cover_media_url": "/api/v1/upstream/media/m-2656"}
            revision = session.get(ContentRevision, (source.id, 1))
            revision.document_json = {"media_sections": {}}
        with patch("radar_backend.media.fetch_image", return_value="image") as fetch:
            with self.assertRaises(HTTPException):
                authorized_image(self.db, self.settings, "m-2656", owner="A")
            fetch.assert_not_called()
            with self.db.session.begin() as session:
                session.get(ContentRevision, (source.id, 1)).document_json = {"media_sections": {"m-2656": 0}}
            with self.assertRaises(HTTPException):
                authorized_image(self.db, self.settings, "m-2656", owner="B")
            self.assertEqual(authorized_image(self.db, self.settings, "m-2656", owner="A"), "image")
            fetch.assert_called_once_with(self.settings, "m-2656", None, pool=None)
        article = self.contents.detail(source.id, "A")
        with self.db.session() as session:
            summary = decorate_summaries(session, [article], "A")[0]
        self.assertEqual(summary["cover_media"]["handle"], "m-2656")
        self.assertIsNone(summary["cover_media_sha256"])

    def test_summary_projects_legacy_cover_from_current_revision(self):
        source = self.source()
        with self.db.session.begin() as session:
            content = session.get(Content, source.id)
            first = session.get(ContentCitation, (source.id, 1, 1))
            first.snapshot_json = {**first.snapshot_json, "cover_media": {**MEDIA, "caption": "旧封面"}}
            session.add(ContentRevision(content_id=source.id, revision=2, title="当前标题", summary="摘要",
                                        body="正文", sections_json=[]))
            session.flush()
            session.add(ContentCitation(content_id=source.id, revision=2, citation_no=1, upstream_card_id="current",
                                        result_nature="fact", snapshot_json={"card_id": "current",
                                            **{f"cover_media_{key}": value for key, value in MEDIA.items()}}))
            content.current_revision = 2
        article = self.contents.detail(source.id, "A")
        with self.db.session() as session:
            summary = decorate_summaries(session, [article], "A")[0]
        self.assertEqual(summary["title"], "当前标题")
        self.assertEqual(summary["cover_media"]["caption"], MEDIA["caption"])
        self.assertEqual(summary["cover_media"]["card_id"], "current")
        self.assertEqual(summary["cover_media"]["url"], "/api/v1/mobile/media/" + SHA)

    def test_image_permissions_old_article_projection_and_deduplication(self):
        source=self.source()
        with self.db.session.begin() as session:
            c=session.get(ContentCitation,(source.id,1,1))
            c.snapshot_json={**c.snapshot_json,"cover_media":MEDIA}
        with patch("radar_backend.media.fetch_image",return_value="image") as fetch:
            self.assertEqual(authorized_image(self.db,self.settings,SHA,owner="A"),"image")
            with self.assertRaises(HTTPException): authorized_image(self.db,self.settings,SHA,owner="B")
            self.assertEqual(fetch.call_count,1)
            self.assertEqual(authorized_image(self.db,self.settings,SHA,admin=True),"image")
        article=self.contents.detail(source.id,"A")
        with self.db.session() as session:
            doc=document_v11(session,article,"A")
            figures=[b for b in doc["blocks"] if b["type"]=="figure"]
            self.assertEqual(len(figures),1)
            self.assertEqual(figures[0]["attribution"],MEDIA["attribution"])
            self.assertEqual(figures[0]["citation_id"],"c1")
            self.assertEqual(decorate_summaries(session,[article],"A")[0]["cover_media_sha256"],SHA)
        with self.db.session.begin() as session: session.get(Content,source.id).status="withdrawn"
        with patch("radar_backend.media.fetch_image") as fetch,self.assertRaises(HTTPException):
            authorized_image(self.db,self.settings,SHA,owner="A")
        fetch.assert_not_called()
