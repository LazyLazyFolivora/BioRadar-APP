"""Authenticated proxy for the v1.3.4 hosted ask and topic endpoints."""

import asyncio
import hmac
import json
import logging
import re
import time
from contextlib import asynccontextmanager, nullcontext, suppress
from functools import lru_cache
from html import unescape
from typing import Annotated, Literal
from urllib.parse import urlsplit
from uuid import UUID, uuid4

import httpx
import jwt
from fastapi import APIRouter, Depends, Header, HTTPException, Query, Request, Response
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy import delete, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.exc import SQLAlchemyError

from .ask_history import EXPIRED, History
from .ask_runs import ACTIVE, Runs
from .auth import Auth
from .media import CHARTS_PATH, MAX_IMAGE_BYTES
from .profile_fields import normalize_affiliations
from .schemas import Envelope
from .storage import HostedResearch, ReaderProfile

logger = logging.getLogger(__name__)
IDENTITY = re.compile(r"[A-Za-z0-9_:@-][A-Za-z0-9_.:@-]{0,79}")
RESOURCE_ID = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9_.:-]{0,199}")
VERSION_ID = re.compile(r"[0-9a-f]{64}")
ASK_TIMEOUT = 150
MAX_SSE_BYTES = 4 * 1024 * 1024
CHART_FILE = re.compile(r"[0-9a-f]{64}\.png")


def upstream_query(query: str, affiliations=(), user_profile="") -> dict:
    return {
        "query": query,
        "user_profile": user_profile,
        "user_affiliations": normalize_affiliations(affiliations),
    }


class HostedQuery(BaseModel):
    model_config = ConfigDict(str_strip_whitespace=True, extra="ignore")
    query: str = Field(min_length=1, max_length=6000)
    user_profile: str = Field(default="", max_length=200)
    user_affiliations: list[str] = Field(default_factory=list)

    @field_validator("user_affiliations")
    @classmethod
    def valid_affiliations(cls, value):
        try:
            return normalize_affiliations(value)
        except ValueError as error:
            raise ValueError(str(error)) from error


class JobPreviews(BaseModel):
    job_ids: list[str] = Field(min_length=1, max_length=5)


class ResearchRequest(HostedQuery):
    mode: Literal["once", "track"] | None = None
    period: Literal["once", "daily", "weekly", "monthly"] | None = None
    request_id: UUID | None = None

    def upstream_body(self, affiliations=None):
        # Older Android versions used period="once" and omitted mode.
        if self.mode == "track" and self.period == "once" or (
            self.mode == "once" and self.period not in (None, "once")
        ):
            raise HTTPException(422, "单次调研与周期追踪参数冲突")
        body = upstream_query(
            self.query,
            self.user_affiliations if affiliations is None else affiliations,
            self.user_profile,
        )
        if self.mode == "once" or self.period == "once":
            body["mode"] = "once"
        elif self.mode or self.period:
            body["mode"] = "track"
            if self.period:
                body["period"] = self.period
        return body


class AskRequest(HostedQuery):
    request_id: UUID | None = None
    conversation_id: UUID | None = None


class HostedCitation(BaseModel):
    version_id: str = Field(pattern=r"^[0-9a-f]{64}$")
    proof: str = Field(max_length=1024)


def research_title(query: str) -> str:
    """Extract a working title without a second model call or storing the full prompt."""
    text = " ".join(query.split()).replace("\x00", "").strip(" ，,。！？!?；;")
    subject = re.sub(
        r"^(?:请|麻烦)?(?:帮我|给我)?(?:深度|深入|持续)?(?:调研|分析|跟踪|追踪|查询|查一下)"
        r"(?:一下)?[，,:：\s]*", "", text,
    ) or text
    subject = re.sub(r"(?:现在|目前)?(?:走到哪一步了?|进展如何|进展怎么样了?)$", "进展", subject)
    if len(subject) > 36:
        first = re.split(r"[。！？；;]|[，,]\s*(?:请|重点|要求|包括)", subject, maxsplit=1)[0]
        subject = first if 6 <= len(first) <= 36 else subject[:35].rstrip() + "…"
    return subject or "深度调研专报"


def chart_signature(settings, owner, filename, expires):
    # Bind the chart to the authenticated reader without including account data in URLs.
    message = f"hosted-chart\n{owner}\n{filename}\n{expires}"
    return hmac.digest(settings.auth_secret.encode(), message.encode(), "sha256").hex()


def chart_filename(url):
    if not isinstance(url, str):
        return None
    for prefix in (CHARTS_PATH, "/custom-topics/charts/"):
        if url.startswith(prefix):
            filename = url[len(prefix):]
            return filename if CHART_FILE.fullmatch(filename) else None
    return None


def stored_affiliations(db, owner):
    if db is None:
        return []
    try:
        with db.session() as session:
            row = session.get(ReaderProfile, owner)
            return normalize_affiliations(row.affiliations if row else [])
    except ValueError:
        logger.warning("reader_profile_affiliations_invalid")
        return []
    except Exception:
        logger.warning("reader_profile_affiliations_unavailable")
        return []


def resolve_affiliations(db, owner, provided=()):
    stored = stored_affiliations(db, owner)
    if stored:
        return stored
    values = normalize_affiliations(provided)
    if values:
        if db is not None:
            try:
                with db.session.begin() as session:
                    session.execute(insert(ReaderProfile).values(user_id=owner, affiliations=values)
                                    .on_conflict_do_update(index_elements=["user_id"], set_={"affiliations": values}))
            except Exception:
                # A profile write must not block a report; direct requests can still forward the values.
                logger.warning("reader_profile_affiliations_save_failed")
        return values
    return []


def sign_chart(settings, owner, figure):
    filename = chart_filename(figure.pop("image_url", None))
    figure.pop("image_proof", None)
    if filename:
        expires = int(time.time()) + 3600
        figure["image_url"] = "/custom-topics/charts/" + filename
        figure["image_proof"] = f"{expires}." + chart_signature(settings, owner, filename, expires)


def report_content(result):
    # Upstream results stay as forward-compatible dicts: unknown fields, top-level charts,
    # paragraph citation_ids and figure/table blocks without text must pass unchanged.
    result = dict(result)
    markup = result.pop("brief_html", None)
    if isinstance(markup, str) and not result.get("title"):
        heading = re.search(r"<h1\b[^>]*>([^<>]{1,220})</h1>", markup, re.I)
        if heading:
            result["title"] = unescape(heading[1]).strip()
    return result


def topic_preview(data):
    card = {key: data[key] for key in ("topic_id", "job_id", "owner_user_id", "visibility",
            "title", "trigger", "status", "error", "message") if key in data}
    if not isinstance(data.get("result"), dict):
        return card
    result = report_content(data["result"])
    text = result.get("summary") or result.get("lead")
    blocks = result.get("answer_blocks")
    if not text and isinstance(blocks, list):
        text = next((b["text"] for b in blocks if isinstance(b, dict)
                     and isinstance(b.get("text"), str) and b["text"].strip()), None)
    text = re.sub(r"\[[A-Z0-9]+(?:\.[0-9]+)*\]", "", str(text or result.get("coverage_statement") or ""))
    card["result"] = {"title": result.get("title"), "summary": " ".join(text.split())[:180],
                      "as_of_date": result.get("as_of_date") or result.get("as_of")}
    return card


def prepare_report(settings, owner, result):
    result = report_content(result)
    blocks = result.get("answer_blocks")
    if isinstance(blocks, list):
        result["answer_blocks"] = list(blocks)
        for index, block in enumerate(blocks):
            if not isinstance(block, dict) or block.get("type") != "figure":
                continue
            figure = dict(block)
            result["answer_blocks"][index] = figure
            sign_chart(settings, owner, figure)
    return sign_citations(settings, owner, result)


async def load_chart(settings, owner, filename):
    try:
        async with asyncio.timeout(30), upstream_client(settings, owner) as client:
            async with client.stream("GET", CHARTS_PATH + filename, headers={"Accept": "image/png"}) as response:
                if response.status_code == 404:
                    raise HTTPException(404, "图表不存在")
                mime = response.headers.get("content-type", "").split(";")[0].strip().lower()
                if response.status_code != 200 or mime != "image/png":
                    raise HTTPException(502, "上游图表暂不可用")
                image = bytearray()
                async for chunk in response.aiter_bytes(65536):
                    if len(image) + len(chunk) > MAX_IMAGE_BYTES:
                        raise HTTPException(413, "图表过大")
                    image.extend(chunk)
    except (httpx.HTTPError, TimeoutError) as exc:
        raise HTTPException(502, "图表加载失败，请稍后重试") from exc
    if not image.startswith(b"\x89PNG\r\n\x1a\n\x00\x00\x00\rIHDR") or not image.endswith(b"IEND\xaeB\x60\x82"):
        raise HTTPException(502, "图表格式有误")
    return Response(bytes(image), media_type="image/png", headers={
        "Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff", "Vary": "Authorization",
    })


def sign_citations(settings, owner, data):
    citations = data.get("citations")
    if not isinstance(citations, list):
        return data
    signed = []
    for citation in citations:
        if not isinstance(citation, dict):
            continue
        version = citation.get("version_id") or citation.get("evidence_version_id")
        if isinstance(version, str) and VERSION_ID.fullmatch(version):
            proof = jwt.encode({
                "sub": owner, "version_id": version, "aud": "bioradar-hosted-citation",
                "exp": int(time.time()) + 3600,
            }, settings.auth_secret, algorithm="HS256")
            citation = {**citation, "version_id": version, "provenance_proof": proof}
        signed.append(citation)
    return {**data, "citations": signed}


def upstream_client(settings, owner):
    token = settings.app_service_token.get_secret_value().strip()
    if token and any(k.lower() == "authorization" and v.strip() == "Bearer " + token
                     for k, v in settings.effective_mcp_headers().items()):
        raise HTTPException(503, "托管服务与拉卡凭据不能相同")
    if not token:
        raise HTTPException(503, "托管问答和专题服务尚未配置")
    if not IDENTITY.fullmatch(owner):
        raise HTTPException(400, "当前账号标识不支持托管服务")
    origin = urlsplit(settings.hosted_upstream_url)
    if (origin.scheme not in {"http", "https"} or not origin.hostname or origin.username
            or origin.password or origin.path not in {"", "/"} or origin.query or origin.fragment):
        raise HTTPException(503, "托管服务地址配置无效")
    return httpx.AsyncClient(base_url=origin.geturl(), headers={"Authorization": "Bearer " + token},
                             timeout=15, follow_redirects=False, trust_env=False)


def upstream_error(status):
    return {
        400: HTTPException(400, "托管服务未接受请求参数"),
        404: HTTPException(404, "专题或任务不存在"),
        429: HTTPException(429, "托管服务繁忙，请稍后重试"),
    }.get(status, HTTPException(502, "托管服务暂不可用"))


async def json_call(settings, owner, method, path, *, body=None, expected=200, request_id=None, client_for=None):
    if not IDENTITY.fullmatch(owner):
        raise HTTPException(400, "当前账号标识不支持托管服务")
    try:
        async with (nullcontext(client_for(owner)) if client_for else upstream_client(settings, owner)) as client:
            options = {"params": {"user_id": owner}} if method == "GET" else {
                "json": {**(body or {}), "user_id": owner}
            }
            if request_id:
                options["headers"] = {"Idempotency-Key": str(request_id)}
            request = client.build_request(method, path, **options)
            # The service token is shared. An upstream cookie must never identify another reader.
            request.headers.pop("cookie", None)
            response = await client.send(request)
            if response.status_code != expected:
                raise upstream_error(response.status_code)
            result = response.json()
            if not isinstance(result, dict):
                raise ValueError("Expected an object")
            return result
    except (httpx.HTTPError, ValueError) as exc:
        raise HTTPException(502, "托管服务响应暂不可用") from exc


async def sse_frames(response):
    event, lines, size = "", [], 0
    async for line in response.aiter_lines():
        size += len(line.encode("utf-8")) + 1
        if size > MAX_SSE_BYTES:
            raise ValueError("Hosted SSE response is too large")
        if not line:
            if lines:
                yield event, json.loads("\n".join(lines))
            event, lines = "", []
        elif line.startswith("event:"):
            event = line[6:].lstrip()
        elif line.startswith("data:"):
            lines.append(line[5:].lstrip(" "))
    if lines:
        yield event, json.loads("\n".join(lines))


async def stop_session(client, owner, session_id):
    for delay in (0, 0.4, 1.0):
        await asyncio.sleep(delay)
        try:
            response = await client.post(f"/api/v1/upstream/ask/sessions/{session_id}/stop",
                                         json={"user_id": owner}, timeout=3)
            if response.status_code in (200, 404):
                return
            if response.status_code != 503:
                break
        except httpx.TransportError:
            continue
    logger.warning("hosted_ask_stop_unconfirmed session_id=%s", session_id)


async def ask(client, owner, query, follow_token=None, emit=None, affiliations=(), user_profile=""):
    session_id, result, completed = None, None, False
    try:
        body = {"user_id": owner, **upstream_query(query, affiliations, user_profile)}
        if follow_token:
            body["follow_token"] = follow_token
        async with client.stream("POST", "/api/v1/upstream/ask", json=body,
                                 headers={"Accept": "text/event-stream"},
                                 timeout=httpx.Timeout(ASK_TIMEOUT, connect=10)) as response:
            if response.status_code in (401, 403):
                logger.warning("hosted_ask_service_auth_failed status=%d", response.status_code)
                raise HTTPException(503, "问雷达服务授权不可用，请联系管理员")
            if response.status_code == 410:
                raise HTTPException(410, EXPIRED)
            if response.status_code != 200:
                raise upstream_error(response.status_code)
            if not response.headers.get("content-type", "").lower().startswith("text/event-stream"):
                raise ValueError("Expected an SSE response")
            async for event, data in sse_frames(response):
                if not isinstance(data, dict):
                    continue
                if emit and event in ("delta", "token", "message", "progress"):
                    chunk = data.get("delta") or data.get("text") or data.get("content")
                    if isinstance(chunk, str):
                        await emit({"kind": "progress" if event == "progress" else "delta", "text": chunk})
                if event == "session" and session_id is None:
                    candidate = data.get("session_id")
                    if not isinstance(candidate, str) or not RESOURCE_ID.fullmatch(candidate):
                        raise ValueError("Invalid upstream session ID")
                    session_id = candidate
                    if emit:
                        await emit({"kind":"progress","text":"会话已建立，正在查询证据…"})
                elif event == "result":
                    result = data
                elif event == "done":
                    completed = data.get("status") == "completed"
                    if completed and session_id and result is not None:
                        return result
                    break
                elif event == "error":
                    if data.get("code") in (410, "410", "follow_token_expired"):
                        raise HTTPException(410, EXPIRED)
                    break
            raise HTTPException(502, "问雷达未返回完整结果，请稍后重试")
    finally:
        if session_id and not completed:
            await stop_session(client, owner, session_id)


async def wait_for_disconnect(request):
    while not await request.is_disconnected():
        await asyncio.sleep(0.25)


def visible_topic(topic, owner):
    return isinstance(topic, dict) and (
        (topic.get("visibility") == "public" and topic.get("owner_user_id") is None)
        or (topic.get("visibility") == "private" and topic.get("owner_user_id") == owner)
    )


def public_topic_articles(db, config, owner, seqs, offset):
    """Resolve the public topic's reading order against current platform articles."""
    from .documents import decorate_summaries, receive_many
    from .media import visual_images
    from .services import article_summary, summary_columns
    from .storage import Content, ContentCitation, ContentRevision, now
    from .sync import upstream_namespace

    ordered = list(dict.fromkeys(n for n in seqs if type(n) is int and n > 0))
    if not ordered:
        return {"items": [], "next_offset": None, "total": 0}
    settings = config.effective(db).settings
    snapshot = ContentCitation.snapshot_json
    seq = snapshot["seq"].as_string()
    query = (
        select(seq, Content.id)
        .join_from(ContentCitation, Content, Content.id == ContentCitation.content_id)
        .where(
            Content.source == "platform", Content.kind == "brief", Content.status == "published",
            Content.published_at <= now(), ContentCitation.revision == Content.current_revision,
            snapshot["upstream_namespace"].as_string() == upstream_namespace(settings),
            seq.in_([str(n) for n in ordered]),
        )
        .order_by(Content.published_at.desc(), Content.id)
    )
    if settings.environment == "production":
        query = query.where(Content.is_demo.is_(False))
    with db.session.begin() as session:
        by_seq = {}
        for number, doc_id in session.execute(query):
            by_seq.setdefault(int(number), doc_id)
        selected = {}
        for n in ordered:
            if n in by_seq:
                selected.setdefault(by_seq[n], n)
        ids = list(selected)[offset:offset + 100]
        receive_many(session, owner, ids)
        rows = session.execute(
            query.add_columns(Content, ContentRevision, snapshot["app_blocks"], ContentRevision.document_json["direct_card"])
            .options(summary_columns())
            .join_from(Content, ContentRevision, (ContentRevision.content_id == Content.id)
                       & (ContentRevision.revision == Content.current_revision))
            .where(Content.id.in_(ids))
        )
        summaries, covers = {}, {}
        for number, doc_id, content, revision, blocks, direct_card in rows:
            if int(number) != selected[doc_id]:
                continue
            summaries[doc_id] = article_summary(content, revision)
            if direct_card:
                image = next(visual_images({"app_blocks": blocks}), None)
                if image:
                    covers[doc_id] = image
        items = decorate_summaries(session, [summaries[i] for i in ids if i in summaries], owner)
        for item in items:
            doc_id = item["doc_id"]
            item["upstream_seq"] = selected[doc_id]
            image = covers.get(doc_id)
            if not item.get("cover_media") and image:
                if image["kind"] == "data_chart":
                    sign_chart(settings, owner, image)
                item["cover_media"] = image
        end = offset + len(ids)
        return {"items": items, "next_offset": end if end < len(selected) else None, "total": len(selected)}


def hosted_router(settings, db, config):
    topic_client = None
    preview_slots = asyncio.Semaphore(2)
    previews = {}

    def client_for(owner):
        nonlocal topic_client
        if topic_client is None:
            topic_client = upstream_client(settings, owner)
        return topic_client

    @asynccontextmanager
    async def lifespan(app):
        nonlocal topic_client
        try:
            yield
        finally:
            tasks = list(previews.values())
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            if topic_client is not None:
                await topic_client.aclose()
                topic_client = None

    router = APIRouter(prefix="/api/v1/mobile", lifespan=lifespan)
    auth = Auth(settings, db)

    def authenticate(authorization: Annotated[str | None, Header()] = None):
        return auth.user(authorization)

    User = Annotated[str, Depends(authenticate)]
    topics_path = "/api/v1/upstream/custom-topics"

    history = History(db, settings)
    runs = Runs(db, settings)

    def result_for(owner, run_id=None, **options):
        result = runs.read_run(owner, run_id, **options)
        if result and result.get("answer"):
            result["answer"] = sign_citations(settings, owner, result["answer"])
        return result

    @router.get("/ask/runs/latest")
    def latest_run(owner: User):
        return Envelope(data={"run": result_for(owner)})

    @router.get("/ask/runs/{run_id}")
    def get_run(run_id: UUID, owner: User):
        return Envelope(data=result_for(owner, str(run_id)))

    @router.post("/ask/runs/{run_id}/stop")
    def stop_run(run_id: UUID, owner: User):
        return Envelope(data={"status": runs.stop(owner, str(run_id))})

    async def watch_run(owner, run_id):
        previous = None
        # Cache only the last preview for this connection. Every poll still checks ownership and status.
        decrypt_preview = lru_cache(maxsize=1)(runs.box.decrypt)
        while True:
            try:
                item = await asyncio.to_thread(result_for, owner, run_id, include_question=False,
                                               decrypt_preview=decrypt_preview)
            except HTTPException as exc:
                yield {"kind": "error", "status": exc.status_code, "message": exc.detail}
                return
            if item["status"] == "succeeded":
                answer = item["answer"]
                result = Envelope(data=answer, coverage_statement=answer.get("coverage_statement") or "",
                                  mock=bool(answer.get("mock")))
                yield {"kind": "result", "body": result.model_dump(mode="json")}
                return
            if item["status"] not in ACTIVE:
                yield {"kind": "error", "status": item.get("error", 409),
                       "message": item.get("message", "问答已停止")}
                return
            preview = item.get("preview") or ""
            changed = preview != previous
            if changed:
                if not preview:
                    yield {"kind": "progress", "text": "服务端已接收，离开页面后仍会继续处理。"}
                else:
                    yield {"kind": "delta", "text": preview[len(previous or ""):]}
                previous = preview
            await asyncio.sleep(0.6 if changed else 1.2)

    @router.get("/ask/history", response_model=Envelope[dict])
    def questions(owner: User, offset: int = Query(0, ge=0), limit: int = Query(20, ge=1, le=50)):
        return Envelope(data=history.recent(owner, offset, limit))

    @router.get("/ask/history/{identity}", response_model=Envelope[dict])
    def question_detail(identity: UUID, owner: User, before: int | None = Query(None, gt=0)):
        data = history.read(owner, str(identity), before, 10)
        for turn in data["turns"]:
            turn["answer"] = sign_citations(settings, owner, turn["answer"])
        return Envelope(data=data)

    @router.post("/ask/history/{identity}/delete", response_model=Envelope[dict])
    def delete_question(identity: UUID, owner: User):
        history.remove(owner, str(identity))
        return Envelope(data={"deleted": True})

    @router.post("/ask", response_model=Envelope[dict])
    async def hosted_ask(payload: AskRequest, owner: User, request: Request):
        affiliations = await asyncio.to_thread(resolve_affiliations, db, owner, payload.user_affiliations)
        if payload.request_id and db is not None:
            from fastapi.responses import StreamingResponse

            if not settings.app_service_token.get_secret_value():
                raise HTTPException(503, "问答服务尚未配置")

            run_id = str(payload.request_id)
            identity = str(payload.conversation_id) if payload.conversation_id else None
            await asyncio.to_thread(runs.submit, owner, run_id, payload.query, identity, payload.user_profile)
            # Closing the response unsubscribes only. The stop endpoint cancels the worker.
            if "text/event-stream" in request.headers.get("accept", ""):
                async def watch():
                    async for item in watch_run(owner, run_id):
                        yield "data: " + json.dumps(item, ensure_ascii=False) + "\n\n"
                return StreamingResponse(watch(), media_type="text/event-stream",
                                         headers={"Cache-Control":"no-store", "X-Accel-Buffering":"no"})
            async for item in watch_run(owner, run_id):
                if item["kind"] == "result":
                    return item["body"]
                if item["kind"] == "error":
                    raise HTTPException(item["status"], item["message"])
                if await request.is_disconnected():
                    raise HTTPException(499, "问答已转入后台")

        if "text/event-stream" in request.headers.get("accept", ""):
            from fastapi.responses import StreamingResponse

            async def events():
                queue = asyncio.Queue(maxsize=64)
                task = asyncio.create_task(run_ask(payload, owner, request, queue.put, affiliations))
                try:
                    while not task.done() or not queue.empty():
                        try:
                            item = await asyncio.wait_for(queue.get(), timeout=0.25)
                        except asyncio.TimeoutError:
                            continue
                        yield "data: " + json.dumps(item) + "\n\n"
                    try:
                        result = await task
                        frame = {"kind": "result", "body": result.model_dump(mode="json")}
                    except HTTPException as error:
                        frame = {"kind": "error", "status": error.status_code, "message": error.detail}
                    yield "data: " + json.dumps(frame, ensure_ascii=False) + "\n\n"
                finally:
                    task.cancel()
                    await asyncio.gather(task, return_exceptions=True)

            return StreamingResponse(events(), media_type="text/event-stream",
                                     headers={"Cache-Control":"no-store", "X-Accel-Buffering":"no"})
        return await run_ask(payload, owner, request, affiliations=affiliations)

    async def run_ask(payload, owner, request, emit=None, affiliations=()):
        identity = str(payload.conversation_id) if payload.conversation_id else None
        follow, version, expired = None, None, False
        if identity:
            follow, version = await asyncio.to_thread(history.reserve, owner, identity, ASK_TIMEOUT + 30)
        try:
            async with upstream_client(settings, owner) as client:
                answer = asyncio.create_task(ask(client, owner, payload.query, follow, emit, affiliations,
                                                 payload.user_profile))
                disconnect = asyncio.create_task(asyncio.sleep(ASK_TIMEOUT + 1) if emit else wait_for_disconnect(request))
                try:
                    done, _ = await asyncio.wait({answer, disconnect}, timeout=ASK_TIMEOUT,
                                                 return_when=asyncio.FIRST_COMPLETED)
                    if answer in done:
                        raw = dict(await answer)
                        token = raw.pop("follow_token", None)
                        if token is not None and not isinstance(token, str):
                            raise ValueError("Invalid follow token")
                        data = sign_citations(settings, owner, raw)
                        if db is not None:
                            thread = await asyncio.to_thread(history.save, owner, identity, version, payload.query, raw, token)
                            version = None
                            data.update(conversation_id=thread, can_follow=bool(token))
                        return Envelope(data=data, coverage_statement=data.get("coverage_statement") or "",
                                        mock=bool(data.get("mock")))
                    if disconnect in done:
                        raise HTTPException(499, "问答已取消")
                    raise HTTPException(504, "问雷达超时，已请求停止")
                finally:
                    for task in (disconnect, answer):
                        if not task.done():
                            task.cancel()
                        with suppress(asyncio.CancelledError):
                            await task
        except httpx.TimeoutException as exc:
            raise HTTPException(504, "问雷达超时，已请求停止") from exc
        except (httpx.HTTPError, ValueError) as exc:
            raise HTTPException(502, "问雷达服务暂不可用") from exc

        except HTTPException as exc:
            expired = exc.status_code == 410
            raise
        finally:
            if version is not None:
                await asyncio.shield(asyncio.to_thread(history.release, owner, identity, version, expired))

    def research_ids(owner):
        with db.session() as session:
            return list(session.scalars(select(HostedResearch.job_id).where(HostedResearch.user_id == owner)
                                        .order_by(HostedResearch.created_at.desc()).limit(30)))

    def research_titles(owner, ids):
        with db.session() as session:
            return dict(session.execute(select(HostedResearch.job_id, HostedResearch.title).where(
                HostedResearch.user_id == owner, HostedResearch.job_id.in_(ids))).all())

    def remember_research(owner, job_id, title):
        with db.session.begin() as session:
            saved = session.scalar(insert(HostedResearch).values(
                user_id=owner, job_id=job_id, title=title,
            ).on_conflict_do_nothing().returning(HostedResearch.title))
            if saved:
                return saved
            return session.scalar(select(HostedResearch.title).where(
                HostedResearch.user_id == owner, HostedResearch.job_id == job_id)) or title

    async def public_titles(owner):
        try:
            data = await asyncio.wait_for(json_call(settings, owner, "GET", topics_path, client_for=client_for), timeout=3)
        except (HTTPException, asyncio.TimeoutError) as exc:
            if isinstance(exc, HTTPException) and exc.status_code in (401, 403):
                raise
            return None
        if not isinstance(data.get("items"), list):
            return None
        titles = []
        for item in data["items"]:
            if not isinstance(item, dict) or item.get("visibility") != "public" or item.get("owner_user_id") is not None:
                continue
            key, title = item.get("topic_id"), item.get("title")
            if not isinstance(key, str) or not RESOURCE_ID.fullmatch(key) or not isinstance(title, str) or not title.strip():
                continue
            row = {"topic_id": key, "title": title, "hosted": True}
            trigger = item.get("trigger")
            if isinstance(trigger, dict) and isinstance(trigger.get("period"), str):
                row["trigger"] = {"period": trigger["period"]}
            titles.append(row)
        return titles

    @router.get("/topic-directory", response_model=Envelope[dict])
    async def recommended_topics(owner: User, limit: int = Query(8, ge=1, le=30), offset: int = Query(0, ge=0)):
        from .topic_directory import local_directory, recommended_page

        def local_page():
            try:
                return local_directory(db, config, owner, view="recommended", limit=limit, offset=offset,
                                       include_navigation=not offset)
            except SQLAlchemyError:
                if offset:
                    raise
                logger.exception("Unable to read local topic directory")
                return None

        if offset:
            return Envelope(data=recommended_page(await asyncio.to_thread(local_page), [], offset))
        local, public = await asyncio.gather(asyncio.to_thread(local_page), public_titles(owner))
        page = recommended_page(local or {"live_topics": [], "next_offset": None}, public or [], offset)
        return Envelope(data={**page, "directory_unavailable": local is None, "tracking_unavailable": public is None})

    @router.get("/custom-topics", response_model=Envelope[dict])
    async def list_topics(owner: User, preview: bool = False):
        data = await json_call(settings, owner, "GET", topics_path, client_for=client_for)
        items = data.get("items")
        if not isinstance(items, list):
            raise HTTPException(502, "托管专题列表格式有误")
        handles = await asyncio.to_thread(research_ids, owner) if db is not None else []
        visible = [topic_preview(t) if preview else t for t in items if visible_topic(t, owner)]
        return Envelope(data={"items": visible, "job_ids": handles}, mock=bool(data.get("mock")))

    @router.post("/custom-topics", status_code=202, response_model=Envelope[dict])
    async def create_topic(payload: ResearchRequest, owner: User,
                           idempotency_key: UUID | None = Header(None, alias="Idempotency-Key")):
        affiliations = await asyncio.to_thread(resolve_affiliations, db, owner, payload.user_affiliations)
        data = await json_call(settings, owner, "POST", topics_path, client_for=client_for, body=payload.upstream_body(affiliations),
                               request_id=idempotency_key or payload.request_id or uuid4(), expected=202)
        if not isinstance(data.get("job_id"), str) or not RESOURCE_ID.fullmatch(data["job_id"]):
            raise HTTPException(502, "托管专题未返回任务编号")
        upstream_title = data.get("title")
        title = research_title(upstream_title if isinstance(upstream_title, str) and upstream_title.strip() else payload.query)
        if db is not None:
            title = await asyncio.to_thread(remember_research, owner, data["job_id"], title)
        data["title"] = title
        return Envelope(data=data, mock=bool(data.get("mock")))

    def forget_research(owner, key):
        with db.session.begin() as session:
            session.execute(delete(HostedResearch).where(
                HostedResearch.user_id == owner, HostedResearch.job_id == key))

    @router.post("/custom-topics/jobs/{job_id}/cancel", response_model=Envelope[dict])
    async def cancel_topic(job_id: str, owner: User):
        match = re.fullmatch(r"(?:app-)?([1-9][0-9]{0,18})", job_id)
        if not match:
            raise HTTPException(404, "专题或任务不存在")
        key = match[1]
        # The upstream mutation itself atomically checks the authenticated owner's workspace.
        data = await json_call(settings, owner, "POST", f"{topics_path}/jobs/{key}/cancel", client_for=client_for)
        if str(data.get("job_id")) != key or data.get("owner_user_id") not in (None, owner):
            raise HTTPException(502, "取消任务回执异常")
        if data.get("status") != "cancelled":
            raise HTTPException(409, "任务已结束或未取消，请刷新列表")
        if db is not None:
            await asyncio.to_thread(forget_research, owner, key)
        return Envelope(data={"job_id": key, "status": "cancelled"})

    @router.post("/custom-topics/jobs/{job_id}/dismiss", response_model=Envelope[dict])
    async def dismiss_topic(job_id: str, owner: User):
        # A failed terminal job cannot always be cancelled upstream. Remove only this
        # account's local tracking record so it stops occupying "我的定制专题".
        match = re.fullmatch(r"(?:app-)?([1-9][0-9]{0,18})", job_id)
        if not match:
            raise HTTPException(404, "专题或任务不存在")
        key = match[1]
        if db is not None:
            await asyncio.to_thread(forget_research, owner, key)
        return Envelope(data={"job_id": key, "status": "dismissed"})

    async def read_job(job_id, owner, preview):
        if not RESOURCE_ID.fullmatch(job_id):
            raise HTTPException(404, "专题或任务不存在")
        data = await json_call(settings, owner, "GET", f"{topics_path}/jobs/{job_id}", client_for=client_for)
        if data.get("owner_user_id") not in (None, owner) or str(data.get("job_id")) != job_id:
            raise HTTPException(404, "专题或任务不存在")
        if preview:
            # The list opens a topic or a one-off report separately, with fresh proofs.
            data = topic_preview(data)
            if data.get("result", {}).get("title"):
                data["title"] = data["result"]["title"]
        elif data.get("status") == "succeeded":
            topic_id = data.get("topic_id")
            if not isinstance(data.get("result"), dict) and isinstance(topic_id, str) and RESOURCE_ID.fullmatch(topic_id):
                # Newer upstream jobs may expose only topic_id on success. Hydrate the report once
                # from the owner-scoped topic detail so the handset never stalls on a terminal job.
                try:
                    detail = await json_call(settings, owner, "GET", f"{topics_path}/{topic_id}", client_for=client_for)
                    if detail.get("topic_id") == topic_id and visible_topic(detail, owner):
                        for key in ("title", "trigger", "next_run_at", "last_update_error", "main_card_seqs"):
                            if data.get(key) is None and detail.get(key) is not None:
                                data[key] = detail[key]
                        if isinstance(detail.get("result"), dict):
                            data["result"] = detail["result"]
                except HTTPException as exc:
                    logger.warning("hosted_topic_detail_unavailable job_id=%s topic_id=%s status=%s",
                                   job_id, topic_id, exc.status_code)
            if isinstance(data.get("result"), dict):
                data["result"] = prepare_report(settings, owner, data["result"])
                data["title"] = data["result"].get("title") or data.get("title")
        return data

    async def fetch_preview(owner, job_id):
        try:
            # Include time waiting for capacity in the deadline.
            async with asyncio.timeout(3), preview_slots:
                return await read_job(job_id, owner, True)
        finally:
            previews.pop((owner, job_id), None)

    async def shared_preview(owner, job_id):
        key = (owner, job_id)
        if key not in previews:
            previews[key] = asyncio.create_task(fetch_preview(owner, job_id))
        # One disconnected caller must not cancel another reader of the same task.
        return dict(await asyncio.shield(previews[key]))

    @router.post("/custom-topics/job-previews", response_model=Envelope[dict])
    async def job_previews(payload: JobPreviews, owner: User):
        ids = list(dict.fromkeys(payload.job_ids))
        if not all(RESOURCE_ID.fullmatch(key) for key in ids):
            raise HTTPException(422, "任务编号格式有误")

        async def preview(key):
            try:
                item = await shared_preview(owner, key)
                return {**item, "job_id": key}
            except HTTPException as exc:
                if exc.status_code == 404:
                    return {"job_id": key, "status": "cancelled"}
                if exc.status_code < 500 and exc.status_code != 429:
                    raise
            except asyncio.TimeoutError:
                pass
            return {"job_id": key, "unavailable": True}

        # Upstream has only a single-job endpoint. Never fan out the whole history.
        items = []
        for start in range(0, len(ids), 2):
            items.extend(await asyncio.gather(*(preview(key) for key in ids[start:start + 2])))
        missing = [item for item in items if not item.get("title") and not item.get("unavailable")
                   and item.get("status") != "cancelled"]
        if missing and db is not None:
            titles = await asyncio.to_thread(research_titles, owner, [item["job_id"] for item in missing])
            for item in missing:
                item["title"] = titles.get(item["job_id"])
        return Envelope(data={"items": items})

    @router.get("/custom-topics/jobs/{job_id}", response_model=Envelope[dict])
    async def topic_job(job_id: str, owner: User, preview: bool = False):
        if preview:
            try:
                data = await shared_preview(owner, job_id)
            except asyncio.TimeoutError as exc:
                raise HTTPException(503, "任务进度暂不可用") from exc
        else:
            data = await read_job(job_id, owner, False)
        if not data.get("title") and db is not None:
            data["title"] = (await asyncio.to_thread(research_titles, owner, [job_id])).get(job_id)
        return Envelope(data=data, mock=bool(data.get("mock")))

    @router.get("/custom-topics/charts/{filename}", response_class=Response)
    async def topic_chart(filename: str, owner: User, proof: str = Query("", max_length=80)):
        match = re.fullmatch(r"([0-9]{10})\.([0-9a-f]{64})", proof)
        if (not CHART_FILE.fullmatch(filename) or not match or int(match[1]) <= time.time()
                or not hmac.compare_digest(match[2], chart_signature(settings, owner, filename, match[1]))):
            raise HTTPException(404, "图表不存在或访问已过期")
        return await load_chart(settings, owner, filename)

    @router.get("/custom-topics/{topic_id}", response_model=Envelope[dict])
    async def topic_detail(topic_id: str, owner: User, article_offset: int | None = Query(None, ge=0)):
        if not RESOURCE_ID.fullmatch(topic_id):
            raise HTTPException(404, "专题或任务不存在")
        data = await json_call(settings, owner, "GET", f"{topics_path}/{topic_id}", client_for=client_for)
        if not visible_topic(data, owner) or data.get("topic_id") != topic_id:
            raise HTTPException(404, "专题或任务不存在")
        data.pop("related_articles", None)
        if (article_offset is not None and data.get("visibility") == "public"
                and isinstance(data.get("main_card_seqs"), list)):
            data["related_articles"] = await asyncio.to_thread(
                public_topic_articles, db, config, owner, data["main_card_seqs"], article_offset
            )
        if isinstance(data.get("result"), dict):
            data["result"] = prepare_report(settings, owner, data["result"])
        return Envelope(data=data, mock=bool(data.get("mock")))

    @router.post("/provenance/hosted", response_model=Envelope[dict])
    async def hosted_provenance(payload: HostedCitation, owner: User):
        from .evidence_adapter import inspected_evidence
        from .reader_sources import safe_url
        from .upstream import connect_mcp

        try:
            claims = jwt.decode(payload.proof, settings.auth_secret, algorithms=["HS256"],
                                audience="bioradar-hosted-citation", options={"require": ["exp", "sub"]})
            if claims["sub"] != owner or claims.get("version_id") != payload.version_id:
                raise jwt.InvalidTokenError()
        except jwt.InvalidTokenError:
            raise HTTPException(404, "引用不存在或访问已过期") from None
        try:
            effective = config.effective(db).settings
            async with asyncio.timeout(15), connect_mcp(effective) as transport:
                raw = await transport.call("evidence_inspect", {"version_id": payload.version_id})
            evidence = next((item for item in inspected_evidence(raw)
                             if item["evidence_version_id"] == payload.version_id), None)
        except Exception:
            logger.warning("hosted_evidence_unavailable")
            raise HTTPException(502, "原件服务暂不可用") from None
        if not evidence or (settings.environment == "production" and evidence["is_preview"]):
            raise HTTPException(404, "暂未取得对应版本的原件")
        original = evidence["original"]
        return Envelope(data={
            "version_id": payload.version_id, "source_name": evidence["source_name"],
            "original_url": safe_url(original.get("source_url") or original.get("url")),
            "quoted_excerpt": evidence["summary"], "support_note": evidence["support_note"],
        })

    return router
