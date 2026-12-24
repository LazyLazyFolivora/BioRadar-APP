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
    def test_job_preview_batch_caps_upstream_and_isolates_failures(self):
        settings = Settings(_env_file=None, auth_secret="s" * 42)
        app = FastAPI()
        app.include_router(hosted_upstream.hosted_router(settings, None, None))
        active = peak = 0
        calls = []

        async def read(config, owner, method, path, **options):
            nonlocal active, peak
            assert owner == "owner-a" and method == "GET"
            key = path.split("/")[-1]
            calls.append(key)
            active += 1
            peak = max(peak, active)
            await asyncio.sleep(0.01)
            active -= 1
            if key == "2":
                raise asyncio.TimeoutError()
            return {"job_id": key, "owner_user_id": "b" if key == "3" else owner,
                    "status": "succeeded", "result": {"summary": "ok", "body": "full report"}}

        url = "/api/v1/mobile/custom-topics/job-previews"
        with patch.object(hosted_upstream, "json_call", read), TestClient(app) as client:
            assert client.post(url, json={"job_ids": ["1"]}).status_code == 401
            client.headers["Authorization"] = token(settings, "owner-a")
            for ids in ([], ["../1"], ["1"] * 30):
                assert client.post(url, json={"job_ids": ids}).status_code == 422
            response = client.post(url, json={"job_ids": ["1", "2", "3", "4", "1"]})
            rows = response.json()["data"]["items"]
            assert peak == 2 and calls == ["1", "2", "3", "4"]
            assert rows[0]["result"]["summary"] == "ok" and "full report" not in response.text
            assert rows[1]["unavailable"]
            assert rows[2] == {"job_id": "3", "status": "cancelled"}
            assert rows[3]["status"] == "succeeded"

    async def test_overlapping_batches_share_limits_but_never_owner_data(self):
        settings = Settings(_env_file=None, auth_secret="s" * 42)
        app = FastAPI()
        app.include_router(hosted_upstream.hosted_router(settings, None, None))
        active = peak = 0
        calls = []

        async def handle(request):
            nonlocal active, peak
            assert "cookie" not in request.headers
            owner = request.url.params["user_id"]
            job = request.url.path.rsplit("/", 1)[-1]
            calls.append((owner, job))
            active += 1
            peak = max(peak, active)
            await asyncio.sleep(0.01)
            active -= 1
            return httpx.Response(200, headers={"set-cookie": "reader=private; Path=/"},
                                  json={"job_id": job, "owner_user_id": owner, "title": owner, "status": "running"})

        upstream = httpx.AsyncClient(base_url="https://test.invalid", transport=httpx.MockTransport(handle))
        url = "/api/v1/mobile/custom-topics/job-previews"
        ids = [str(i) for i in range(5)]
        async with app.router.lifespan_context(app), httpx.AsyncClient(
                base_url="https://app.invalid", transport=httpx.ASGITransport(app=app)) as client:
            def batch(owner):
                return client.post(url, json={"job_ids": ids}, headers={"Authorization": token(settings, owner)})

            with patch.object(hosted_upstream, "upstream_client", return_value=upstream) as factory:
                owners = [f"a{i}" for i in range(10)]
                replies = await asyncio.gather(*(batch(owner) for owner in owners), batch("a0"))
                assert peak == 2
                assert len(calls) == len(set(calls)) == 50
                for owner, reply in zip([*owners, "a0"], replies, strict=True):
                    assert [row["title"] for row in reply.json()["data"]["items"]] == [owner] * 5
                await batch("a0")
                assert len(calls) == 55
                factory.assert_called_once()
        assert upstream.is_closed

    def test_ordered_report_charts_use_scoped_png_proxy(self):
        settings = Settings(_env_file=None, auth_secret="s" * 42,
                            hosted_upstream_url="https://upstream.test", app_service_token="service-secret")
        name = "a" * 64 + ".png"
        path = hosted_upstream.CHARTS_PATH + name
        png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
        blocks = [
            {"type": "paragraph", "heading": "核心判断", "text": "第一段", "citation_ids": ["F1"],
             "cites": ["F1"], "unknown_keep": {"v": 1}},
            {"type": "figure", "title": "队列对比", "image_url": path, "chart_data": {"labels": ["A"]},
             "citation_ids": ["F1"], "unknown_keep": True},
            {"type": "table", "caption": "数据表", "columns": ["次数"], "rows": [[0]], "unknown_keep": "table"},
            {"type": "figure", "image_url": "https://other.test" + path, "image_proof": "invalid"},
        ]
        charts = [{"sha256": "a" * 64, "title": "队列对比"}]
        fetched = []
        def upstream(request):
            assert request.headers["authorization"] == "Bearer service-secret"
            assert request.method == "GET" and request.url.host == "upstream.test"
            if request.url.path.endswith("/jobs/39"):
                return httpx.Response(200, json={"job_id":"39", "status":"succeeded", "result":{
                    "answer_blocks":blocks, "charts":charts, "unknown_top_level":{"keep":"yes"}}})
            if request.url.path.endswith("/app-39"):
                return httpx.Response(200, json={"topic_id":"app-39", "visibility":"private",
                    "owner_user_id":"owner-a", "result":{
                        "answer_blocks":blocks, "charts":charts, "unknown_top_level":{"keep":"yes"}}})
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
                result = reply.json()["data"]["result"]
                data = result["answer_blocks"]
                assert [block["type"] for block in data] == ["paragraph","figure","table","figure"]
                assert data[1]["chart_data"] == blocks[1]["chart_data"] and data[1]["citation_ids"] == ["F1"]
                assert data[3] == {"type":"figure"}
                assert data[0]["heading"] == "核心判断" and data[0]["citation_ids"] == ["F1"]
                assert data[0]["cites"] == ["F1"] and data[0]["unknown_keep"] == {"v": 1}
                assert "text" not in data[1] and data[1]["unknown_keep"] is True and data[1]["title"] == "队列对比"
                assert "text" not in data[2] and data[2]["unknown_keep"] == "table" and data[2]["caption"] == "数据表"
                assert result["charts"] == charts and result["unknown_top_level"] == {"keep":"yes"}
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

    def test_topic_previews_skip_detail_and_keep_only_visible_card_content(self):
        settings = Settings(_env_file=None, auth_secret="s" * 42,
                            hosted_upstream_url="https://upstream.test", app_service_token="secret")
        report = {"brief_html": "<h1>专报标题</h1>", "as_of_date": "2026-12-19",
                  "answer_blocks": [{"type": "figure"}, {"text": "结论[F1]" + "文" * 500}],
                  "citations": [{"id": "F1"}]}

        def upstream(request):
            assert dict(request.url.params) == {"user_id": "owner-a"}
            if request.url.path.endswith("/custom-topics"):
                return httpx.Response(200, json={"items": [
                    {"topic_id": "app-1", "visibility": "private", "owner_user_id": owner, "result": report}
                    for owner in ("owner-a", "owner-b")
                ]})
            assert "/jobs/" in request.url.path  # No follow-up topic detail request on success.
            key = request.url.path.split("/")[-1]
            job = {"job_id": key, "status": "succeeded", "owner_user_id": "owner-b" if key == "3" else "owner-a"}
            if key == "1":
                job["topic_id"] = "app-1"
            else:
                job["result"] = report
            return httpx.Response(200, json=job)

        app = FastAPI()
        app.include_router(hosted_upstream.hosted_router(settings, None, None))
        prefix = "/api/v1/mobile/custom-topics"
        with patch.object(hosted_upstream, "upstream_client", lambda *_: httpx.AsyncClient(
            base_url="https://upstream.test", transport=httpx.MockTransport(upstream),
        )), patch.object(hosted_upstream, "sign_citations", side_effect=AssertionError), TestClient(app) as client:
            client.headers["Authorization"] = token(settings, "owner-a")
            linked = client.get(prefix + "/jobs/1?preview=true").json()["data"]
            assert linked["topic_id"] == "app-1" and "result" not in linked
            preview = client.get(prefix + "/jobs/2?preview=true").json()["data"]["result"]
            assert preview == {"title": "专报标题", "as_of_date": "2026-12-19", "summary": "结论" + "文" * 178}
            assert client.get(prefix + "/jobs/3?preview=true").status_code == 404
            items = client.get(prefix + "?preview=true").json()["data"]["items"]
            assert len(items) == 1 and items[0]["result"] == preview and items[0]["owner_user_id"] == "owner-a"

    def test_succeeded_job_hydrates_new_topic_detail_and_chart(self):
        settings = Settings(_env_file=None, auth_secret="s" * 42,
                            hosted_upstream_url="https://upstream.test", app_service_token="service-secret")
        name = "9" * 64 + ".png"
        path = hosted_upstream.CHARTS_PATH + name
        png = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
        calls = []

        def upstream(request):
            calls.append((request.method, request.url.path, dict(request.url.params)))
            assert request.headers["authorization"] == "Bearer service-secret"
            if request.url.path.endswith("/jobs/47"):
                return httpx.Response(200, json={"job_id":"47", "status":"succeeded", "topic_id":"app-47"})
            if request.url.path.endswith("/custom-topics/app-47"):
                return httpx.Response(200, json={
                    "topic_id":"app-47", "title":"新版专题", "visibility":"private", "owner_user_id":"owner-a",
                    "trigger":{"on_new_card":False,"period":None},
                    "result":{"answer_blocks":[
                        {"type":"paragraph","heading":"核心判断","text":"结论[F1]","citation_ids":["F1"]},
                        {"type":"figure","title":"图表","image_url":path,"caption":"图注","citation_ids":["F1"]},
                        {"type":"table","caption":"表格","columns":["指标"],"rows":[["值"]]},
                    ],"citations":[{"id":"F1","label":"资料"}],"charts":[{"sha256":"9"*64}]}})
            if request.url.path == path:
                assert request.headers["accept"] == "image/png"
                return httpx.Response(200, content=png, headers={"Content-Type":"image/png"})
            raise AssertionError("Unexpected upstream request: " + request.url.path)

        self.enterContext(patch.object(hosted_upstream, "upstream_client", lambda *_: httpx.AsyncClient(
            base_url="https://upstream.test", transport=httpx.MockTransport(upstream),
            headers={"Authorization": "Bearer service-secret"},
        )))
        app = FastAPI()
        app.include_router(hosted_upstream.hosted_router(settings, None, None))
        with TestClient(app) as client:
            owner = {"Authorization": token(settings, "owner-a")}
            reply = client.get("/api/v1/mobile/custom-topics/jobs/47", headers=owner)
            assert reply.status_code == 200
            data = reply.json()["data"]
            assert data["status"] == "succeeded" and data["topic_id"] == "app-47"
            assert data["title"] == "新版专题" and data["trigger"]["period"] is None
            result = data["result"]
            assert [b["type"] for b in result["answer_blocks"]] == ["paragraph","figure","table"]
            assert result["answer_blocks"][0]["citation_ids"] == ["F1"]
            assert "text" not in result["answer_blocks"][1] and "text" not in result["answer_blocks"][2]
            assert result["charts"] == [{"sha256":"9"*64}]
            figure = result["answer_blocks"][1]
            assert figure["image_url"] == "/custom-topics/charts/" + name
            chart = client.get("/api/v1/mobile" + figure["image_url"], headers=owner,
                               params={"proof":figure["image_proof"]})
            assert chart.status_code == 200 and chart.content == png
            assert calls[0][:2] == ("GET", "/api/v1/upstream/custom-topics/jobs/47")
            assert calls[1][:2] == ("GET", "/api/v1/upstream/custom-topics/app-47")
            assert calls[1][2]["user_id"] == "owner-a"
            assert calls[2][:2] == ("GET", path)

    def test_hosted_routes_use_authenticated_owner_for_all_requests(self):
        settings = Settings(_env_file=None, auth_secret="test-secret-" + "x" * 36,
                            hosted_upstream_url="http://upstream.test", app_service_token="service-secret")
        seen = []

        def upstream(request):
            seen.append(request)
            assert request.headers["authorization"] == "Bearer service-secret"
            if request.method == "POST":
                body = json.loads(request.content)
                assert body["user_id"] == "owner-a"
                assert body["user_profile"] == ("优先关注临床证据" if body.get("user_affiliations") else "")
                assert isinstance(body["user_affiliations"], list)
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
            if request.url.path.endswith("/custom-topics/topic-a"):
                return httpx.Response(200, json={"topic_id": "topic-a", "visibility": "private",
                    "owner_user_id": "owner-a", "title": "主题 A"})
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
            answer = client.post(prefix + "/ask", headers=owner, json={
                "query": "ADC", "user_id": "owner-b", "user_profile": "优先关注临床证据",
                "user_affiliations": ["中国药科大学", "XX医药有限公司", "中国药科大学"],
            })
            assert answer.status_code == 200
            assert json.loads(seen[-1].content)["user_affiliations"] == ["中国药科大学", "XX医药有限公司"]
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
            created = client.post(prefix + "/custom-topics", headers=owner, json={
                "query": "持续汇总 ADC", "user_profile": "优先关注临床证据", "user_affiliations": ["中国药科大学"],
            })
            assert created.status_code == 202
            assert json.loads(seen[-1].content)["user_affiliations"] == ["中国药科大学"]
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
                    "user_id": "owner-a", "query": "ADC", "user_profile": "",
                    "user_affiliations": [], "mode": "track", "period": period,
                }
        assert any(request.url.path.endswith("/custom-topics/topic-a") for request in seen)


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
    assert ResearchRequest(query="问题", period="once").upstream_body() == {
        "query":"问题", "user_profile":"", "user_affiliations":[], "mode":"once"}
    assert ResearchRequest(query="问题", period="monthly").upstream_body() == {
        "query":"问题", "user_profile":"", "user_affiliations":[], "mode":"track", "period":"monthly"}
    assert ResearchRequest(query="原问题").upstream_body() == {
        "query":"原问题", "user_profile":"", "user_affiliations":[]}
    assert ResearchRequest(query="原问题", user_affiliations=[
        " 中国药科大学 ", "XX医药有限公司", "中国药科大学",
    ]).upstream_body() == {
        "query":"原问题", "user_profile":"", "user_affiliations":["中国药科大学", "XX医药有限公司"]}
    with pytest.raises(ValidationError,match="distinct"):
        Settings(_env_file=None,auth_secret="test-secret-"+"x"*36,mcp_student_token="same",
                 app_service_token="same")
