import json
from datetime import timedelta
from unittest.mock import patch
from uuid import uuid4

import httpx
from fastapi.testclient import TestClient
from sqlalchemy import func, select
from test_hosted_v134 import token
from test_production import jobs

from radar_backend.api import create_app
from radar_backend.storage import AskThread, AskTurn, Content, ContentRevision, ReadingEvent, now


def test_private_threads_and_follow_chain():
    sent = []

    def upstream(req):
        sent.append(json.loads(req.content))
        data = {
            "answer_blocks": [{"text": "正文"}],
            "citations": [{"version_id": "a" * 64}],
            "follow_token": "secret-" + str(len(sent)),
        }
        return httpx.Response(
            200,
            headers={"content-type": "text/event-stream"},
            text=(
                'event: session\ndata: {"session_id":"x"}\n\nevent: result\ndata: '
                + json.dumps(data)
                + '\n\nevent: done\ndata: {"status":"completed"}\n\n'
            ),
        )

    with jobs() as service:
        settings = service.config.settings
        with (
            TestClient(create_app(settings, service.db)) as c,
            patch(
                "radar_backend.hosted_upstream.upstream_client",
                lambda *_: httpx.AsyncClient(
                    base_url="https://upstream.test", transport=httpx.MockTransport(upstream)
                ),
            ),
        ):
            root = "/api/v1/mobile/ask"
            a = {"Authorization": token(settings, "user-a")}
            b = {"Authorization": token(settings, "user-b")}
            assert c.get(root + "/history").status_code == 401
            first = c.post(root, headers=a, json={"query": "首轮问题", "follow_token": "forged"})
            assert first.status_code == 200, first.text
            assert "follow_token" not in sent[0] and "secret-" not in first.text
            identity = first.json()["data"]["conversation_id"]
            path = root + "/history/" + identity
            body = {"query": "继续", "conversation_id": identity}
            assert c.post(root, headers=b, json=body).status_code == 404
            assert c.get(path, headers=b).status_code == 404
            for i in (1, 2):
                assert c.post(root, headers=a, json=body).status_code == 200
                assert sent[-1]["follow_token"] == "secret-" + str(i)
            data = c.get(path, headers=a).json()["data"]
            assert len(data["turns"]) == 3
            assert data["turns"][0]["answer"]["citations"][0]["provenance_proof"]
            assert "secret-" not in str(data)
            with service.db.session.begin() as session:
                row = session.get(AskThread, identity)
                assert b"secret" not in row.follow_secret
                assert "首轮问题".encode() not in session.get(AskTurn, (identity, 1)).payload
                row.updated_at = now() - timedelta(days=8)
            assert c.post(root, headers=a, json=body).status_code == 410
            assert len(sent) == 3
            assert c.post(path + "/delete", headers=b, json={}).status_code == 404
            assert c.post(path + "/delete", headers=a, json={}).status_code == 200
            assert not c.get(root + "/history", headers=a).json()["data"]["items"]


def test_personal_order_events_and_cursor_isolation():
    with jobs() as service:
        settings = service.config.settings
        ids = []
        with service.db.session.begin() as session:
            for n in range(24):
                cid = str(uuid4())
                ids.append(cid)
                session.add(
                    Content(
                        id=cid,
                        kind="brief",
                        source="platform",
                        requested_at=now(),
                        published_at=now(),
                        dedupe_key=cid,
                    )
                )
                session.flush()
                session.add(
                    ContentRevision(
                        content_id=cid,
                        revision=1,
                        title=str(n),
                        summary="摘要",
                        body="正文",
                        sections_json=[],
                        document_json={
                            "rank_score": 80 - n,
                            "column_code": "clinical" if n % 2 else "research",
                            "subtags": ["x" + str(n)],
                        },
                    )
                )
        with TestClient(create_app(settings, service.db)) as c:
            a = {"Authorization": token(settings, "user-a")}
            b = {"Authorization": token(settings, "user-b")}
            root = "/api/v1/mobile"
            first = c.get(root + "/feed?limit=8", headers=a)
            assert first.status_code == 200, first.text
            page = first.json()["data"]
            assert page["items"][0]["id"] == ids[0]
            assert page["items"][7]["recommendation_reasons"] == ["探索新方向"]
            cursor = page["next_cursor"]
            # Simulate withdrawn entries before the last slot on a continuation page.
            from sqlalchemy import event as sql_event
            from radar_backend.storage import FeedSnapshot
            with service.db.session.begin() as session:
                snapshot = session.scalar(select(FeedSnapshot).where(FeedSnapshot.user_id == "user-a"))
                ordered = snapshot.content_ids
                snapshot.content_ids = ordered[:15] + [[str(uuid4()), []] for _ in range(50)] + ordered[15:]
                engine = session.get_bind()
            queries = []
            def count_queries(conn, cursor, statement, *args):
                queries.append(statement)
            sql_event.listen(engine, "before_cursor_execute", count_queries)
            try:
                more = c.get(root + "/feed", headers=a, params={"limit":8,"cursor":cursor}).json()["data"]
            finally:
                sql_event.remove(engine, "before_cursor_execute", count_queries)
            assert len(queries) < 30
            assert [i["id"] for i in more["items"]] == [i[0] for i in ordered[8:16]]
            tail = c.get(root + "/feed", headers=a, params={"cursor":more["next_cursor"]}).json()["data"]
            assert [i["id"] for i in tail["items"]] == [i[0] for i in ordered[16:]]
            assert c.get(root + "/feed", headers=b, params={"cursor": cursor}).status_code == 400
            event = {"event_id": str(uuid4()), "doc_id": ids[1], "kind": "dwell", "dwell_ms": 55000}
            for n in (1, 0):
                assert (
                    c.post(root + "/me/events", headers=a, json={"events": [event]}).json()["data"][
                        "accepted"
                    ]
                    == n
                )
            assert (
                c.post(
                    root + "/me/events", headers=a, json={"events": [dict(event, doc_id=str(uuid4()))]}
                ).status_code
                == 404
            )
            assert c.get(root + "/articles/" + ids[0], headers=a).status_code == 200
            assert c.get(root + "/feed", headers=a).json()["data"]["items"][0]["id"] == ids[1]
            assert c.get(root + "/feed", headers=b).json()["data"]["items"][0]["id"] == ids[0]
            rest = c.get(root + "/feed", headers=a, params={"cursor": cursor}).json()["data"]
            assert len({i["id"] for i in page["items"] + rest["items"]}) == 24
            with service.db.session() as session:
                assert session.scalar(select(func.count()).select_from(ReadingEvent)) == 2
