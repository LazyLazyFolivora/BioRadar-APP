import asyncio
import base64
import json
import time
import unittest
from types import SimpleNamespace
from unittest.mock import AsyncMock, patch

import httpx
import jwt
from fastapi import FastAPI, Response
from fastapi.testclient import TestClient

from radar_backend import hosted_upstream, visual_review
from radar_backend.config import Settings
from radar_backend.media import card_media, cards_media
from radar_backend.navigation import HOME_COLUMNS, OFFICIAL_TOPICS
from radar_backend.reader_metadata import project_cards
from radar_backend.schemas import Draft
from radar_backend.sync import http_updates


def token(settings, owner):
    now = int(time.time())
    return "Bearer " + jwt.encode(
        {"sub": owner, "iat": now, "exp": now + 180, "iss": "bioradar-mobile", "aud": "bioradar-app"},
        settings.auth_secret, algorithm="HS256",
    )


class HostedV134Tests(unittest.IsolatedAsyncioTestCase):
    def test_ordered_report_charts_use_scoped_png_proxy(self):
        settings = Settings(_env_file=None, auth_secret="s" * 42,
                            hosted_upstream_url="https://upstream.test", app_service_token="service-secret")
        name = "a" * 64 + ".png"
        path = hosted_upstream.CHARTS_PATH + name
        png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
        blocks = [
            {"type": "paragraph", "text": "第一段"},
            {"type": "figure", "image_url": path, "chart_data": {"labels": ["A"]}, "citation_ids": ["F1"]},
            {"type": "table", "columns": ["次数"], "rows": [[0]]},
            {"type": "figure", "image_url": "https://other.test" + path, "image_proof": "invalid"},
        ]
        fetched = []
        def upstream(request):
            assert request.headers["authorization"] == "Bearer service-secret"
            assert request.method == "GET" and request.url.host == "upstream.test"
            if request.url.path.endswith("/jobs/39"):
                return httpx.Response(200, json={"job_id":"39", "status":"succeeded", "result":{"answer_blocks":blocks}})
            if request.url.path.endswith("/app-39"):
                return httpx.Response(200, json={"topic_id":"app-39", "visibility":"private",
                    "owner_user_id":"owner-a", "result":{"answer_blocks":blocks}})
            assert request.url.path == path and not request.url.query
            fetched.append(request.url.path)
            return httpx.Response(200, content=png if len(fetched)==1 else b"not png",
                                  headers={"Content-Type":"image/png"})

        real_client = httpx.AsyncClient
        def mock_client(**kwargs):
            return real_client(transport=httpx.MockTransport(upstream), **kwargs)

        app = FastAPI()
        app.include_router(hosted_upstream.hosted_router(settings, None, None))
        owner = {"Authorization": token(settings, "owner-a")}
        other = {"Authorization": token(settings, "owner-b")}
        prefix = "/api/v1/mobile"
        with patch.object(httpx, "AsyncClient", mock_client), TestClient(app) as client:
            for suffix in ("/jobs/39", "/app-39"):
                reply = client.get(prefix + "/custom-topics" + suffix, headers=owner)
                data = reply.json()["data"]["result"]["answer_blocks"]
                assert [block["type"] for block in data] == ["paragraph","figure","table","figure"]
                assert data[1]["chart_data"] == blocks[1]["chart_data"] and data[1]["citation_ids"] == ["F1"]
                assert data[3] == {"type":"figure"}
                assert "service-secret" not in reply.text and "/upstream/" not in reply.text
                url = prefix + data[1]["image_url"]
                params = {"proof":data[1]["image_proof"]}
            assert client.get(url, params=params).status_code == 401
            assert client.get(url, headers=other, params=params).status_code == 404
            assert client.get(url, headers=owner).status_code == 404
            assert client.get(url.replace(name, "b"*64+".png"), headers=owner, params=params).status_code == 404
            assert not fetched
            image = client.get(url, headers=owner, params=params)
            assert image.content == png and image.headers["content-type"] == "image/png"
            assert "no-store" in image.headers["cache-control"]
            assert client.get(url, headers=owner, params=params).status_code == 502
            with patch.object(hosted_upstream, "MAX_IMAGE_BYTES", 4):
                assert client.get(url, headers=owner, params=params).status_code == 413

    def test_hosted_routes_use_authenticated_owner_for_all_requests(self):
        settings = Settings(_env_file=None, auth_secret="test-secret-" + "x" * 36,
                            hosted_upstream_url="http://upstream.test", app_service_token="service-secret")
        seen = []

        def upstream(request):
            seen.append(request)
            assert request.headers["authorization"] == "Bearer service-secret"
            if request.method == "POST":
                assert json.loads(request.content)["user_id"] == "owner-a"
                assert json.loads(request.content)["user_profile"] == ""
            else:
                assert request.url.params["user_id"] == "owner-a"
            if request.url.path.endswith("/ask"):
                return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, text=(
                    'event: session\ndata: {"session_id":"ask-1"}\n\n'
                    'event: delta\ndata: {"text":"hello"}\n\n'
                    'event: result\ndata: ' + json.dumps({"answer_blocks": [],
                        "citations": [{"id": "c1", "version_id": "a" * 64}], "coverage_statement": "Mock only"}) + '\n\n'
                    'event: done\ndata: {"status":"completed"}\n\n'
                ))
            if request.method == "POST":
                return httpx.Response(202, json={"job_id": "job-1", "status": "queued"})
            if request.url.path.endswith("/jobs/31"):
                return httpx.Response(200, json={"job_id": "31", "status": "succeeded", "result": {
                    "brief_html": "<h1>专报 &amp; 比较</h1><script>bad()</script>",
                    "answer_blocks": [{"heading": "核心提要", "text": "摘要", "cites": ["F1.1"]}],
                    "citations": [{"id": "F1.1", "version_id": "b" * 64}]}})
            if request.url.path.endswith("/jobs/job-1"):
                return httpx.Response(200, json={"job_id": "job-1", "status": "succeeded", "topic_id": "topic-a"})
            if request.url.path.endswith("/custom-topics"):
                return httpx.Response(200, json={"items": [
                    {"topic_id": "public", "visibility": "public", "owner_user_id": None},
                    {"topic_id": "topic-a", "visibility": "private", "owner_user_id": "owner-a"},
                    {"topic_id": "topic-b", "visibility": "private", "owner_user_id": "owner-b"},
                ]})
            return httpx.Response(200, json={"topic_id": "topic-b", "visibility": "private", "owner_user_id": "owner-b"})

        self.enterContext(patch.object(hosted_upstream, "upstream_client", lambda *_: httpx.AsyncClient(
            base_url="http://upstream.test", transport=httpx.MockTransport(upstream),
            headers={"Authorization": "Bearer service-secret"},
        )))
        app = FastAPI()
        app.include_router(hosted_upstream.hosted_router(settings, None, None))
        with TestClient(app) as client:
            owner = {"Authorization": token(settings, "owner-a")}
            prefix = "/api/v1/mobile"
            assert client.post(prefix + "/ask", json={"query": "未登录"}).status_code == 401
            answer = client.post(prefix + "/ask", headers=owner, json={"query": "ADC", "user_id": "owner-b", "user_profile": "ignored"})
            assert answer.status_code == 200
            stream = client.post(prefix + "/ask", headers={**owner,"Accept":"text/event-stream"},
                                 json={"query":"ADC"})
            assert stream.headers["content-type"].startswith("text/event-stream")
            frames = [json.loads(line[5:]) for line in stream.text.splitlines() if line.startswith("data:")]
            assert frames[0]["kind"] == "progress" and "session_id" not in frames[0]
            assert frames[1] == {"kind":"delta","text":"hello"}
            assert frames[-1]["kind"] == "result" and "follow_token" not in stream.text
            citation = answer.json()["data"]["citations"][0]
            denied = client.post(prefix + "/provenance/hosted", headers={"Authorization": token(settings, "owner-b")},
                                 json={"version_id": citation["version_id"], "proof": citation["provenance_proof"]})
            assert denied.status_code == 404
            created = client.post(prefix + "/custom-topics", headers=owner, json={"query": "持续汇总 ADC", "user_profile": "ignored"})
            assert created.status_code == 202
            assert client.get(prefix + "/custom-topics/jobs/job-1", headers=owner).json()["data"]["topic_id"] == "topic-a"
            listed = client.get(prefix + "/custom-topics?user_id=owner-b", headers=owner).json()["data"]["items"]
            assert [item["topic_id"] for item in listed] == ["public", "topic-a"]
            assert client.get(prefix + "/custom-topics/topic-b", headers=owner).status_code == 404
            report = client.get(prefix + "/custom-topics/jobs/31", headers=owner).json()["data"]["result"]
            assert report["title"] == "专报 & 比较" and "brief_html" not in report
            assert report["citations"][0]["provenance_proof"]
            for period in ("weekly", "monthly"):
                response = client.post(prefix + "/custom-topics", headers=owner, json={"query": "ADC", "period": period})
                assert response.status_code == 202
                assert json.loads(seen[-1].content) == {
                    "user_id": "owner-a", "query": "ADC", "user_profile": "", "mode": "track", "period": period
                }
        assert len(seen) == 9


    async def test_ask_rejects_incomplete_stream_and_unavailable_service_credentials(self):
        for status in (200, 401, 403):
            def handler(request):
                return httpx.Response(status, headers={"Content-Type": "text/event-stream"},
                    text='event: result\ndata: {}\n\nevent: done\ndata: {"status":"completed"}\n\n')

            async with httpx.AsyncClient(base_url="https://test", transport=httpx.MockTransport(handler)) as client:
                with self.assertRaises(hosted_upstream.HTTPException) as error:
                    await hosted_upstream.ask(client, "owner", "问题")
                self.assertEqual(error.exception.status_code, 502 if status == 200 else 503)

    async def test_cancelling_answer_stops_same_session_and_retries_pending(self):
        started = asyncio.Event()
        stops = []

        class Stream(httpx.AsyncByteStream):
            async def __aiter__(self):
                yield b'event: session\ndata: {"session_id":"ask-1"}\n\n'
                started.set()
                await asyncio.Future()

        def upstream(request):
            if request.url.path.endswith("/ask"):
                return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, stream=Stream())
            stops.append(request.url.path)
            assert json.loads(request.content) == {"user_id": "owner-a"}
            return httpx.Response(503 if len(stops) == 1 else 200, json={"status": "stopped"})

        async with httpx.AsyncClient(base_url="http://upstream.test", transport=httpx.MockTransport(upstream)) as client:
            task = asyncio.create_task(hosted_upstream.ask(client, "owner-a", "ADC"))
            await asyncio.wait_for(started.wait(), 2)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
        assert stops == ["/api/v1/upstream/ask/sessions/ask-1/stop"] * 2


    def test_navigation_and_registered_media_preserve_contract_fields(self):
        assert [c["column_code"] for c in HOME_COLUMNS] == [
            "frontline", "regulatory", "clinical", "research", "pharmacy", "industry",
        ]
        assert sum(len(c["labels"]) for c in HOME_COLUMNS) == 22
        assert len(OFFICIAL_TOPICS) == 4
        card = {"card_id": "card-1", "topic_id": "adc_global_biweekly", "column_code": "pharmacy",
                "tags": ["制剂递送"], "is_preprint": True, "cover_media_id": "m-2656",
                "cover_media_url": "/api/v1/upstream/media/m-2656"}
        reader = project_cards([card])
        assert reader["upstream_topics"] == ["adc_global"]
        assert reader["columns"] == ["pharmacy"]
        assert reader["preprint_notice"] == "预印本，未经同行评议"
        assert card_media(card)["handle"] == "m-2656"
        assert cards_media([card], {}) == []
        assert cards_media([card], {"m-2656": 0})[0]["handle"] == "m-2656"
        assert card_media({**card, "cover_media_url": "https://example.com/m-2656"}) is None


    async def test_http_pull_and_ack_reuse_the_card_credential_and_consumer(self):
        settings = Settings(_env_file=None, auth_secret="test-secret-" + "x" * 36,
                            mcp_url="http://cards.test:9996/mcp", mcp_student_token="card-secret")
        requests = []
        client_type = httpx.AsyncClient

        def upstream(request):
            requests.append(request)
            assert request.url.host == "cards.test"
            assert request.headers["authorization"] == "Bearer card-secret"
            if request.method == "GET":
                assert dict(request.url.params) == {"consumer_id": "existing-app", "since_seq": "5729", "limit": "20"}
                return httpx.Response(200, json={"mode": "pull", "next_since_seq": 5730})
            assert json.loads(request.content) == {"consumer_id": "existing-app", "ack_seq": 5730}
            return httpx.Response(200, json={"mode": "ack", "acked_seq": 5730})

        self.enterContext(patch.object(httpx, "AsyncClient", lambda **options: client_type(
            transport=httpx.MockTransport(upstream), **options
        )))
        assert (await http_updates(settings, consumer_id="existing-app", since_seq=5729, limit=20))["next_since_seq"] == 5730
        assert (await http_updates(settings, consumer_id="existing-app", ack_seq=5730))["acked_seq"] == 5730
        assert [request.url.path for request in requests] == ["/api/v1/upstream/updates", "/api/v1/upstream/updates/ack"]


    async def test_feedback_uses_student_token_only(self):
        from radar_backend.card_feedback import deliver
        settings = Settings(_env_file=None,auth_secret="test-secret-"+"x"*36,
                            mcp_url="http://cards.test/mcp",mcp_student_token="student",
                            app_service_token="hosted",editorial_consumer="app")
        def upstream(request):
            assert request.headers["authorization"]=="Bearer student"
            assert request.url.path=="/api/v1/upstream/cards/feedback"
            body=json.loads(request.content)
            assert body["consumer_id"]=="app" and body["verdict"]=="wrong"
            assert "user_id" not in body
            return httpx.Response(200,json={"ok":True})
        async with httpx.AsyncClient(transport=httpx.MockTransport(upstream)) as client:
            await deliver(client,settings,dict(card_id="crd_a",verdict="wrong",idempotency_key="test"))

    async def test_visual_review_only_attaches_requested_cited_section(self):
        settings = Settings(_env_file=None, auth_secret="test-secret-" + "x" * 36, llm_mode="openai",
                            llm_base_url="https://model.test/v1", llm_model="test")
        draft = Draft.model_validate({"title": "ADC 数据", "summary": "临床研究进展",
            "sections": [{"heading": "患者报告结局", "text": "这里是带引用的患者报告结局。",
                          "nature": "fact", "citation_ids": ["card-1"]}]})
        card = {"card_id": "card-1", "cover_media_url": "/api/v1/upstream/media/m-2656"}
        client_type = httpx.AsyncClient
        self.enterContext(patch.object(visual_review, "fetch_image", return_value=Response(b"fixture", media_type="image/png")))
        self.enterContext(patch.object(visual_review, "model_permit", lambda *_: AsyncMock()))

        for decision, expected in ((None, {}), ("0", {"m-2656": 0}), ("5", {})):
            with self.subTest(decision=decision):
                def upstream(request):
                    messages = json.loads(request.content)["messages"]
                    self.assertEqual(messages[1]["content"][1]["type"], "image_url")
                    return httpx.Response(200, json={"choices": [{"message": {"content": json.dumps({"section": decision})}}]})

                with patch.object(visual_review.httpx, "AsyncClient", lambda **_: client_type(
                    transport=httpx.MockTransport(upstream)
                )):
                    self.assertEqual(
                        await visual_review.choose_media(SimpleNamespace(settings=settings, headers=dict), draft, [card]),
                        expected,
                    )


def test_topic_request_period_and_token_separation():
    from pydantic import ValidationError
    import pytest
    from radar_backend.hosted_upstream import ResearchRequest
    assert ResearchRequest(query="问题", period="once").upstream_body() == {"query":"问题", "user_profile":"", "mode":"once"}
    assert ResearchRequest(query="问题", period="monthly").upstream_body() == {
        "query":"问题", "user_profile":"", "mode":"track", "period":"monthly"}
    assert ResearchRequest(query="原问题").upstream_body() == {"query":"原问题", "user_profile":""}
    with pytest.raises(ValidationError,match="distinct"):
        Settings(_env_file=None,auth_secret="test-secret-"+"x"*36,mcp_student_token="same",
                 app_service_token="same")
