import asyncio
import json
import unittest
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi import HTTPException
from fastapi.testclient import TestClient
from test_hosted_v134 import token
from test_production import jobs

from radar_backend import hosted_upstream as hosted
from radar_backend.api import create_app
from radar_backend.ask_runs import Runs, execute, run_queue
from radar_backend.storage import AskRun, HostedResearch, now


def client_for(handler):
    return lambda *_: httpx.AsyncClient(
        base_url="https://test.invalid", transport=httpx.MockTransport(handler)
    )


class AskRunTests(unittest.TestCase):
    def test_idle_stream_reuses_preview_and_stop_fences_late_writes(self):
        from pydantic import SecretStr

        with jobs() as service:
            settings = service.config.settings
            settings.app_service_token = SecretStr("test-service")
            runs = Runs(service.db, settings)
            identity = str(uuid4())
            waits = []

            async def advance(seconds):
                waits.append(seconds)
                if len(waits) == 1:
                    runs.claim(1)
                    assert runs.checkpoint(identity, "甲")
                elif len(waits) == 3:
                    assert runs.checkpoint(identity, "甲乙")
                elif len(waits) == 4:
                    runs.stop("owner", identity)
                elif len(waits) > 4:
                    self.fail("cancelled stream kept polling")

            async def listen():
                router = hosted.hosted_router(settings, service.db, service.config)
                endpoint = next(r.endpoint for r in router.routes if r.path == "/api/v1/mobile/ask")
                request = httpx.Request("POST", "https://local/ask", headers={"accept": "text/event-stream"})
                stream = await endpoint(hosted.AskRequest(query="问题", request_id=identity), "owner", request)
                return [json.loads(frame.removeprefix("data: ")) async for frame in stream.body_iterator]

            with patch.object(hosted, "Runs", return_value=runs), \
                    patch.object(hosted.asyncio, "sleep", advance), \
                    patch.object(runs, "box", wraps=runs.box) as box:
                frames = asyncio.run(listen())
                self.assertEqual(box.decrypt.call_count, 2)
            self.assertEqual([f["text"] for f in frames if f["kind"] == "delta"], ["甲", "乙"])
            self.assertEqual(frames[-1]["status"], 409)
            self.assertGreater(waits[2], waits[1])
            self.assertEqual(waits[3], waits[1])
            self.assertFalse(runs.checkpoint(identity, "late"))
            self.assertFalse(runs.checkpoint(identity, error=502))
            self.assertEqual(runs.read_run("owner", identity)["status"], "cancelled")

    def test_detach_reconnect_and_private_results(self):
        sent = []

        def handler(request):
            assert request.url.path.endswith("/ask")
            sent.append(json.loads(request.content))
            return httpx.Response(
                200,
                headers={"content-type": "text/event-stream"},
                text=(
                    'event: session\ndata: {"session_id":"q"}\n\n'
                    'event: delta\ndata: {"text":"test"}\n\n'
                    'event: result\ndata: {"follow_token":"secret","answer_blocks":[{"text":"answer"}],'
                    '"citations":[{"version_id":"' + "a" * 64 + '"}]}\n\n'
                    'event: done\ndata: {"status":"completed"}\n\n'
                ),
            )

        with jobs() as service, patch.object(hosted, "upstream_client", client_for(handler)):
            s, db = service.config.settings, service.db
            from pydantic import SecretStr

            s.app_service_token = SecretStr("test-service")
            app = create_app(s, db)
            owner = "ask-a"
            runs = Runs(db, s)
            root = "/api/v1/mobile/ask"
            identity = str(uuid4())

            async def disconnect():
                router = hosted.hosted_router(s, db, service.config)
                endpoint = next(r.endpoint for r in router.routes if r.path == root)
                request = httpx.Request("POST", "http://local/ask", headers={"accept": "text/event-stream"})
                stream = await endpoint(hosted.AskRequest(query="首轮", request_id=identity), owner, request)
                assert "progress" in await anext(stream.body_iterator)
                await stream.body_iterator.aclose()
                runs.submit(owner, identity, "首轮", None)
                assert runs.read_run(owner, identity)["status"] == "queued"
                (row,) = runs.claim(10)
                assert "首轮".encode() not in row.question and not runs.claim(10)
                await execute(runs, s, row)

            asyncio.run(disconnect())
            with TestClient(app) as client:
                a = {"Authorization": token(s, owner)}
                other = {"Authorization": token(s, "ask-b")}
                path = root + "/runs/" + identity
                assert client.get(path, headers=other).status_code == 404
                assert client.post(path + "/stop", headers=other, json={}).status_code == 404
                assert client.get(root + "/runs/latest", headers=other).json()["data"]["run"] is None
                result = client.get(path, headers=a)
                assert "secret" not in result.text
                answer = result.json()["data"]["answer"]
                assert answer["citations"][0]["provenance_proof"]
                thread = answer["conversation_id"]
                duplicate = client.post(
                    root,
                    headers={**a, "Accept": "text/event-stream"},
                    json={"query": "首轮", "request_id": identity},
                )
                assert '"kind": "result"' in duplicate.text and len(sent) == 1
                assert (
                    client.post(root, headers=a, json={"query": "different", "request_id": identity}).status_code
                    == 409
                )
                profile = client.post("/api/v1/mobile/me/profile", headers=a, json={
                    "affiliations": ["中国药科大学", "XX医药有限公司", "中国药科大学"],
                })
                assert profile.status_code == 200
                assert profile.json()["data"]["affiliations"] == ["中国药科大学", "XX医药有限公司"]

                async def follow():
                    worker = asyncio.create_task(run_queue(db, s))
                    try:
                        async with httpx.AsyncClient(
                            transport=httpx.ASGITransport(app=app), base_url="http://local"
                        ) as api:
                            response = await asyncio.wait_for(
                                api.post(
                                    root,
                                    headers=a,
                                    json={"query": "继续", "request_id": str(uuid4()), "conversation_id": thread},
                                ),
                                timeout=8,
                            )
                            assert response.json()["data"]["conversation_id"] == thread
                    finally:
                        worker.cancel()
                        await asyncio.gather(worker, return_exceptions=True)

                asyncio.run(follow())
                assert sent[1]["follow_token"] == "secret"
                assert all(payload["user_profile"] == "" for payload in sent)
                assert sent[0]["user_affiliations"] == []
                assert sent[1]["user_affiliations"] == ["中国药科大学", "XX医药有限公司"]
                assert len(client.get(root + "/history/" + thread, headers=a).json()["data"]["turns"]) == 2
                assert client.post(root + "/history/" + thread + "/delete", headers=a).status_code == 200
                assert client.get(path, headers=a).status_code == 404

    def test_explicit_stop_and_expiration(self):
        stopped = []
        session = asyncio.Event()

        class Stream(httpx.AsyncByteStream):
            async def __aiter__(self):
                yield b'event: session\ndata: {"session_id":"q1"}\n\nevent: delta\ndata: {"text":"partial"}\n\n'
                session.set()
                await asyncio.sleep(10)

        def handler(request):
            if request.url.path.endswith("/stop"):
                stopped.append(request.url.path)
                return httpx.Response(200)
            return httpx.Response(200, headers={"content-type": "text/event-stream"}, stream=Stream())

        with jobs() as service, patch.object(hosted, "upstream_client", client_for(handler)):
            db, s = service.db, service.config.settings
            runs = Runs(db, s)
            identity = str(uuid4())
            runs.submit("user", identity, "question", None)
            with self.assertRaises(HTTPException):
                runs.submit("user", str(uuid4()), "second", None)

            async def stop():
                task = asyncio.create_task(execute(runs, s, runs.claim(1)[0]))
                await asyncio.wait_for(session.wait(), 2)
                await asyncio.sleep(0.85)
                progress = runs.read_run("user", identity, include_question=False)
                self.assertNotIn("question", progress)
                self.assertEqual(progress["preview"], "partial")
                self.assertEqual(runs.read_run("user", identity), {**progress, "question": "question"})
                assert runs.stop("user", identity) == "cancelled"
                await asyncio.wait_for(task, 3)

            asyncio.run(stop())
            assert stopped == ["/api/v1/upstream/ask/sessions/q1/stop"]
            assert runs.read_run("user", identity)["status"] == "cancelled"
            assert not runs.recent("user", 0, 10)["items"]
            new = str(uuid4())
            runs.submit("user", new, "next", None)
            with db.session.begin() as a:
                a.get(AskRun, new).created_at = now() - timedelta(minutes=5)
            runs.maintain()
            assert runs.read_run("user", new)["error"] == 504 and not runs.claim(1)

    def test_research_working_title(self):
        assert hosted.research_title("深入调研，江苏省 ADC 药物") == "江苏省 ADC 药物"
        assert hosted.research_title("请帮我跟踪一下\n创新药进展。") == "创新药进展"
        assert hosted.research_title("药物" * 50) == "药物" * 17 + "药…"
        assert hosted.research_title("中国药科大学新药进展，重点关注" + "细节" * 30) == "中国药科大学新药进展"

    def test_research_handles_scoped_to_owner(self):
        def handler(req):
            if req.url.path.endswith("/jobs/31"):
                return httpx.Response(200, json={"job_id": "31", "status": "running"})
            return (
                httpx.Response(202, json={"job_id": "31"})
                if req.method == "POST"
                else httpx.Response(200, json={"items": []})
            )

        with jobs() as service, patch.object(hosted, "upstream_client", client_for(handler)):
            s = service.config.settings
            with TestClient(create_app(s, service.db)) as client:
                a = {"Authorization": token(s, "a")}
                b = {"Authorization": token(s, "b")}
                path = "/api/v1/mobile/custom-topics"
                query = "中国药科大学参与的临床试验和新药现在走到哪一步了？"
                title = "中国药科大学参与的临床试验和新药进展"
                created = client.post(path, headers=a, json={"query": query, "period": "once"})
                assert created.status_code == 202 and created.json()["data"]["title"] == title
                assert client.post(path, headers=a, json={"query": "重试"}).json()["data"]["title"] == title
                assert client.get(path, headers=a).json()["data"]["job_ids"] == ["31"]
                assert client.get(path, headers=b).json()["data"]["job_ids"] == []
                assert client.get(path + "/jobs/31", headers=a).json()["data"]["title"] == title
                assert not client.get(path + "/jobs/31", headers=b).json()["data"].get("title")

    def test_topic_mode_idempotency_and_owner_scoped_cancellation(self):
        calls = []
        request_key = str(uuid4())

        def upstream(req):
            payload = json.loads(req.content) if req.content else {}
            calls.append((req.url.path, payload))
            if req.url.path.endswith("/cancel"):
                assert req.url.path.endswith("/jobs/16/cancel")
                if payload != {"user_id": "a"}:
                    return httpx.Response(404, json={})
                return httpx.Response(200, json={"job_id": "16", "status": "cancelled"})
            if req.method == "POST":
                assert req.headers["Idempotency-Key"] == request_key
                assert payload == {"user_id": "a", "user_profile": "", "user_affiliations": [],
                                   "mode": "track", "query": "江苏省ADC进展", "period": "daily"}
                return httpx.Response(202, json={"job_id": "16"})
            return httpx.Response(200, json={"items": []})

        with jobs() as service, patch.object(hosted, "upstream_client", client_for(upstream)):
            settings = service.config.settings
            with TestClient(create_app(settings, service.db)) as client:
                root = "/api/v1/mobile/custom-topics"
                cancel = root + "/jobs/app-16/cancel"
                a = {"Authorization": token(settings, "a")}
                b = {"Authorization": token(settings, "b")}
                assert client.post(cancel).status_code == 401
                assert client.post(root + "/jobs/adc_global/cancel", headers=a).status_code == 404
                assert client.post(root, headers=a, json={"query":"x","mode":"once","period":"weekly"}).status_code == 422
                assert not calls
                request = {"user_id":"b","query":"江苏省ADC进展","period":"daily","mode":"track","request_id":request_key}
                for _ in range(2):
                    assert client.post(root, headers=a, json=request).status_code == 202
                assert client.get(root, headers=a).json()["data"]["job_ids"] == ["16"]
                assert client.post(cancel, headers=b, json={"user_id":"a"}).status_code == 404
                assert calls[-1][1] == {"user_id":"b"}
                assert client.get(root, headers=a).json()["data"]["job_ids"] == ["16"]
                assert client.post(cancel, headers=a).json()["data"]["status"] == "cancelled"
                assert client.get(root, headers=a).json()["data"]["job_ids"] == []
                assert client.post(root + "/jobs/16/cancel", headers=a).status_code == 200

    def test_dismiss_failed_job_removes_only_owner_record(self):
        calls = []
        def upstream(req):
            calls.append((req.method, req.url.path))
            return httpx.Response(200, json={"items": []})

        with jobs() as service, patch.object(hosted, "upstream_client", client_for(upstream)):
            settings, db = service.config.settings, service.db
            with db.session.begin() as session:
                session.add(HostedResearch(user_id="a", job_id="53", title="失败任务"))
                session.add(HostedResearch(user_id="b", job_id="53", title="另一账号"))
            with TestClient(create_app(settings, db)) as client:
                root = "/api/v1/mobile/custom-topics"
                a = {"Authorization": token(settings, "a")}
                b = {"Authorization": token(settings, "b")}
                dismissed = client.post(root + "/jobs/app-53/dismiss", headers=a, json={})
                assert dismissed.json()["data"] == {"job_id": "53", "status": "dismissed"}
                assert calls == []
                assert client.get(root, headers=a).json()["data"]["job_ids"] == []
                assert client.get(root, headers=b).json()["data"]["job_ids"] == ["53"]
