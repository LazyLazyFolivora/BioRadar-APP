import asyncio
import json
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

import httpx
import pytest
from fastapi import HTTPException
from fastapi.testclient import TestClient
from test_hosted_v134 import token
from test_production import jobs

from radar_backend import hosted_upstream as hosted
from radar_backend.api import create_app
from radar_backend.ask_runs import Runs, execute, run_queue
from radar_backend.storage import AskRun, now


def client_for(handler):
    return lambda *_: httpx.AsyncClient(
        base_url="https://test.invalid", transport=httpx.MockTransport(handler)
    )


def test_detach_reconnect_and_private_results():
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
            assert len(client.get(root + "/history/" + thread, headers=a).json()["data"]["turns"]) == 2
            assert client.post(root + "/history/" + thread + "/delete", headers=a).status_code == 200
            assert client.get(path, headers=a).status_code == 404


def test_explicit_stop_and_expiration():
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
        with pytest.raises(HTTPException):
            runs.submit("user", str(uuid4()), "second", None)

        async def stop():
            task = asyncio.create_task(execute(runs, s, runs.claim(1)[0]))
            await asyncio.wait_for(session.wait(), 2)
            await asyncio.sleep(0.85)
            assert runs.read_run("user", identity)["preview"] == "partial"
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


def test_research_handles_scoped_to_owner():
    def handler(req):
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
            assert client.post(path, headers=a, json={"query": "专报", "period": "once"}).status_code == 202
            assert client.get(path, headers=a).json()["data"]["job_ids"] == ["31"]
            assert client.get(path, headers=b).json()["data"]["job_ids"] == []
