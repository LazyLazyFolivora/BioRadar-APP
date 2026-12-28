import base64
import io
import unittest
import zipfile
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import HTTPException
from fastapi.testclient import TestClient
from test_hosted_v134 import token
from test_production import jobs

from radar_backend.api import create_app
from radar_backend.auth import password_hash
from radar_backend.editorial_import import extract
from radar_backend.editorial_word import import_word
from radar_backend.storage import Administrator

ADMIN = "/api/v1/admin"
MANUAL = ADMIN + "/manual-briefs"
MOBILE = "/api/v1/mobile"
SAMPLE = dict(
    title="标题",
    summary="摘要",
    body="第一段\n第二段",
    url="https://x.com/test/status/123",
    column="industry",
    author="作者 @test",
)


def word_sample(target="https://example.org/source", image="media/photo.jpg"):
    archive = io.BytesIO()
    with zipfile.ZipFile(archive, "w") as doc:
        doc.writestr(
            "word/document.xml",
            """
        <w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main"
          xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"
          xmlns:a="http://schemas.openxmlformats.org/drawingml/2006/main"><w:body>
        <w:p><w:r><w:rPr><w:b/></w:rPr><w:t>标题</w:t></w:r></w:p>
        <w:p><w:r><w:t>正文</w:t></w:r><w:r><w:rPr><w:b/></w:rPr><w:t>重点</w:t></w:r></w:p>
        <w:p><w:r><w:drawing><a:blip r:embed="photo"/></w:drawing></w:r></w:p>
        <w:p><w:hyperlink r:id="url"><w:r><w:t>资料</w:t></w:r></w:hyperlink></w:p>
        </w:body></w:document>""",
        )
        doc.writestr(
            "word/_rels/document.xml.rels",
            f"""
        <Relationships><Relationship Id="photo" Target="{image}"/>
        <Relationship Id="url" Target="{target}" TargetMode="External"/></Relationships>""",
        )
        doc.writestr(
            "word/media/photo.jpg", b"\xff\xd8\xff\xc0\x00\x11\x08\x00\x01\x00\x01" + bytes(12) + b"\xff\xd9"
        )
    return archive.getvalue()


class ManualBriefTests(unittest.IsolatedAsyncioTestCase):
    def test_invalid_documents(self):
        for data in (
            b"invalid",
            word_sample("javascript:bad"),
            word_sample(image="../bad"),
            word_sample(image="https://example.org/photo.jpg"),
        ):
            with self.assertRaises(HTTPException):
                import_word(data)

    def test_word_publish_and_edit(self):
        with jobs() as service, TestClient(create_app(service.config.settings, service.db)) as c:
            with service.db.session.begin() as session:
                session.add(
                    Administrator(username="editor", password_hash=password_hash("test-editor-password"))
                )
            login = c.post(
                ADMIN + "/auth/login", json={"username": "editor", "password": "test-editor-password"}
            )
            admin = {"Authorization": "Bearer " + login.json()["data"]["access_token"]}
            reader = {"Authorization": token(service.config.settings, "reader")}
            assert c.post(MANUAL + "/docx", content=word_sample()).status_code == 401
            draft = c.post(MANUAL + "/docx", headers=admin, content=word_sample()).json()["data"]
            assert draft["title"] == "标题" and draft["summary"] == "正文重点"
            assert draft["body"] == "正文**重点**\n\n[[图片1]]\n\n[资料](https://example.org/source)"
            data = draft["images"]["1"].split(",")[1]
            jpeg = base64.b64decode(data)
            other = base64.b64encode(jpeg[:-3] + b"1\xff\xd9").decode()
            payload = {
                **SAMPLE,
                **draft,
                "body": draft["body"] + "\n\n[[图片2]]",
                "images": {"1": data, "2": other},
            }
            cid = c.post(MANUAL, headers=admin, json=payload).json()["data"]["id"]
            route = ADMIN + "/contents/" + cid
            before = c.get(route, headers=admin).json()["data"]
            assert before["editor"]["body"] == payload["body"]
            assert before["editor"]["images"] == payload["images"]
            article = MOBILE + "/articles/" + cid
            detail = c.get(article, headers=reader).json()["data"]
            assert [b["type"] for b in detail["blocks"]] == ["paragraph", "figure", "markdown", "figure"]
            assert detail["blocks"][0]["text"] == "正文**重点**"
            assert len(detail["media"]) == 2 and "[[图片" not in detail["body"]
            edit = MANUAL + "/" + cid + "/edit"
            update = {
                **payload,
                "expected_revision": 1,
                "title": "修订版",
                "body": "修改后\n\n[[图片2]]",
                "images": {"2": other},
            }
            assert c.post(edit, headers=reader, json=update).status_code in (401, 403)
            for changes in ({"url": SAMPLE["url"] + "9"}, {"images": {}}, {"body": "[[图片2]][[图片2]]"}):
                assert c.post(edit, headers=admin, json={**update, **changes}).status_code == 400
            assert c.post(edit, headers=admin, json=update).json()["data"] == {"id": cid, "revision": 2}
            assert c.post(edit, headers=admin, json=update).status_code == 409
            after = c.get(route, headers=admin).json()["data"]
            assert after["published_at"] == before["published_at"]
            assert after["editor"]["images"] == {"1": other}
            revised = c.get(article, headers=reader).json()["data"]
            assert revised["title"] == "修订版" and len(revised["media"]) == 1
            assert revised["cover_media_sha256"] == detail["media"][1]["handle"]
            assert c.get(detail["media"][0]["url"], headers=reader).status_code == 404

    def test_manual_feed_lifecycle(self):
        with jobs() as service, TestClient(create_app(service.config.settings, service.db)) as c:
            with service.db.session.begin() as session:
                session.add(
                    Administrator(username="editor", password_hash=password_hash("test-editor-password"))
                )
            login = c.post(
                ADMIN + "/auth/login", json={"username": "editor", "password": "test-editor-password"}
            )
            admin = {"Authorization": "Bearer " + login.json()["data"]["access_token"]}
            reader = {"Authorization": token(service.config.settings, "reader")}
            assert c.post(MANUAL, json=SAMPLE).status_code == 401
            assert c.post(MANUAL, headers=reader, json=SAMPLE).status_code in (401, 403)
            for bad in (
                {"url": "javascript:alert(1)"},
                {"column": "fake"},
                {"author": " "},
                {"cover": "AAAA"},
            ):
                assert c.post(MANUAL, headers=admin, json={**SAMPLE, **bad}).status_code in (400, 422)
            jpeg = b"\xff\xd8\xff\xc0\x00\x11\x08\x00\x01\x00\x01" + bytes(12) + b"\xff\xd9"
            result = c.post(
                MANUAL,
                headers=admin,
                json={**SAMPLE, "pinned": True, "cover": base64.b64encode(jpeg).decode()},
            )
            assert result.status_code == 200, result.text
            cid = result.json()["data"]["id"]
            assert (
                c.post(MANUAL, headers=admin, json={**SAMPLE, "url": SAMPLE["url"] + "?s=20"}).status_code
                == 409
            )
            second = c.post(MANUAL, headers=admin, json={**SAMPLE, "url": SAMPLE["url"] + "4"}).json()[
                "data"
            ]["id"]

            def feed(query=""):
                return c.get(MOBILE + "/feed" + query, headers=reader).json()["data"]["items"]

            assert not feed("?column=clinical")
            page = c.get(MOBILE + "/feed?column=industry&limit=1", headers=reader).json()["data"]
            tail = c.get(
                MOBILE + "/feed",
                headers=reader,
                params={"column": "industry", "limit": 1, "cursor": page["next_cursor"]},
            ).json()["data"]
            assert [i["doc_id"] for i in tail["items"]] == [second]
            for query in ("", "?column=industry", "?page=1"):
                first = feed(query)[0]
                assert first["doc_id"] == cid and first["pinned"] and first["byline"] == SAMPLE["author"]
            detail = c.get(MOBILE + "/articles/" + cid, headers=reader).json()["data"]
            assert detail["original_url"] == SAMPLE["url"] and detail["verify_status"] != "supported"
            assert any(block["type"] == "figure" for block in detail["blocks"])
            image = first["cover_media"]["url"]
            assert c.get(image, headers=reader).content == jpeg
            assert c.get(image).status_code == 401
            pin = MANUAL + "/" + cid + "/pin"
            unpin = {"pinned": False, "expected_revision": 1}
            assert c.post(pin, headers=admin, json=unpin).status_code == 200
            assert c.post(pin, headers=admin, json=unpin).status_code == 409
            assert feed("?column=industry")[0]["doc_id"] == second
            moderate = ADMIN + "/contents/" + cid + "/moderation"
            assert (
                c.post(
                    moderate,
                    headers=admin,
                    json={"action": "withdraw", "expected_revision": 2, "reason": "撤回样稿"},
                ).status_code
                == 200
            )
            assert c.get(image, headers=reader).status_code == 404
            assert cid not in [i["doc_id"] for i in feed()]
            assert (
                c.post(
                    moderate, headers=admin, json={"action": "publish", "expected_revision": 3}
                ).status_code
                == 200
            )
            assert c.get(image, headers=reader).content == jpeg

    async def test_public_sources(self):
        def mock(request):
            if request.url.host == "mp.weixin.qq.com":
                return httpx.Response(
                    200,
                    text='<meta property="og:title" content="标题"><span id="js_name">原作者</span>'
                    '<div id="js_content"><p>第一段</p><script>bad()</script><p>第二段</p></div>',
                )
            assert request.url.host == "cdn.syndication.twimg.com"
            return httpx.Response(
                200,
                json={
                    "text": "Post",
                    "user": {"screen_name": "test"},
                    "photos": [{"url": "https://127.0.0.1/a"}],
                },
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(mock)) as client:
            with self.assertRaises(HTTPException):
                await extract(client, "https://mp.weixin.qq.com.evil.invalid/s/a")
            assert (await extract(client, SAMPLE["url"]))["author"] == "@test"
            result = await extract(client, "https://mp.weixin.qq.com/s/a")
            assert result == dict(title="标题", body="第一段\n第二段", author="原作者")

    async def test_x_embed_without_syndication(self):
        def mock(request):
            if request.url.host == "cdn.syndication.twimg.com":
                return httpx.Response(404)
            assert request.url.host == "publish.twitter.com"
            return httpx.Response(
                200, json={"author_name": "作者", "html": "<blockquote><p>A<br>B</p>date</blockquote>"}
            )

        async with httpx.AsyncClient(transport=httpx.MockTransport(mock)) as client:
            result = await extract(client, SAMPLE["url"])
            assert result == {"title": "A", "body": "A\nB", "author": "作者"}

    async def test_rewrite_only_returns_editable_copy(self):
        from types import SimpleNamespace

        from radar_backend.manual_briefs import Rewrite, rewrite

        copy = {k: SAMPLE[k] for k in ("title", "body", "summary")}
        with patch("radar_backend.manual_briefs.make_model") as model:
            model.return_value.json = AsyncMock(return_value=copy)
            for action in ("translate", "polish"):
                assert (
                    await rewrite(SimpleNamespace(llm_mode="http"), Rewrite(action=action, body="post"))
                    == copy
                )
