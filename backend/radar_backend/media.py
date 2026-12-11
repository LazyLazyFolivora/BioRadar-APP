"""Serve only image handles present in an authorized article's upstream citations."""
import hashlib
import re
from urllib.parse import urlsplit, urlunsplit

import httpx
from fastapi import HTTPException, Response
from sqlalchemy import or_, select

from .storage import Content, ContentCitation

HANDLE = re.compile(r"[0-9a-f]{64}")
MAX_IMAGE_BYTES = 6 * 1024 * 1024
MEDIA_FIELDS = ("sha256", "url", "caption", "kind", "license", "attribution")


def card_media(card):
    raw = card.get("cover_media") or {}
    if not isinstance(raw, dict):
        raw = {}
    value = {key: raw.get(key) or card.get("cover_media_" + key) for key in MEDIA_FIELDS}
    sha = value["sha256"]
    if not isinstance(sha, str) or not HANDLE.fullmatch(sha):
        return None
    # The upstream contract uses a controlled path, never an arbitrary URL to fetch.
    if value["url"] != "/api/v1/upstream/media/" + sha:
        return None
    return {**value,"card_id":card.get("card_id"),"media_sha256":sha,
            "url":"/api/v1/mobile/media/"+sha}


def cards_media(cards):
    found = {}
    for card in cards:
        item = card_media(card)
        if item: found.setdefault(item["sha256"], item)
    return list(found.values())


def revision_media(session, content):
    cards=session.scalars(select(ContentCitation.snapshot_json).where(
        ContentCitation.content_id==content.id, ContentCitation.revision==content.current_revision)).all()
    return cards_media(cards)


def summary_covers(session, content_ids):
    snapshot = ContentCitation.snapshot_json
    fields = ("card_id", "cover_media", *["cover_media_" + key for key in MEDIA_FIELDS])
    statement = (
        select(ContentCitation.content_id, *(snapshot[key].label(key) for key in fields))
        .join(Content, Content.id == ContentCitation.content_id)
        .where(
            ContentCitation.content_id.in_(content_ids),
            ContentCitation.revision == Content.current_revision,
            or_(snapshot["cover_media_sha256"].as_string().is_not(None),
                snapshot["cover_media"]["sha256"].as_string().is_not(None)),
        )
        .order_by(ContentCitation.content_id, ContentCitation.citation_no)
    )
    covers = {}
    for row in session.execute(statement).mappings():
        if row["content_id"] not in covers and (cover := card_media(row)):
            covers[row["content_id"]] = cover
    return covers


def fetch_image(settings, handle):
    origin=urlsplit(settings.mcp_url)
    if origin.scheme not in {"http","https"} or not origin.netloc or origin.username or origin.password:
        raise HTTPException(503,"图片来源尚未配置")
    url=urlunsplit((origin.scheme,origin.netloc,"/api/v1/upstream/media/"+handle,"",""))
    try:
        with httpx.Client(timeout=httpx.Timeout(30,connect=10),follow_redirects=False,trust_env=False) as client:
            with client.stream("GET",url,headers=settings.effective_mcp_headers()) as upstream:
                if upstream.status_code!=200: raise HTTPException(502,"上游原图暂不可用")
                data=bytearray()
                for chunk in upstream.iter_bytes():
                    data.extend(chunk)
                    if len(data)>MAX_IMAGE_BYTES: raise HTTPException(413,"原图过大，暂无法预览")
        value=bytes(data)
    except httpx.HTTPError as exc:
        raise HTTPException(502,"原图加载失败，请稍后重试") from exc
    mime = ("image/png" if value.startswith(b"\x89PNG\r\n\x1a\n") else
            "image/jpeg" if value.startswith(b"\xff\xd8\xff") else
            "image/gif" if value[:6] in (b"GIF87a",b"GIF89a") else
            "image/webp" if value.startswith(b"RIFF") and value[8:12]==b"WEBP" else None)
    if not mime or hashlib.sha256(value).hexdigest()!=handle:
        raise HTTPException(502,"原图格式或校验值不匹配")
    return Response(value,media_type=mime,headers={"Cache-Control":"no-store","Vary":"Authorization","X-Content-Type-Options":"nosniff"})


def authorized_image(db, settings, handle, *, owner=None, admin=False):
    if not HANDLE.fullmatch(handle): raise HTTPException(404,"图片不存在")
    query=(select(ContentCitation.snapshot_json).join(Content,Content.id==ContentCitation.content_id)
        .where(ContentCitation.revision==Content.current_revision,
            or_(ContentCitation.snapshot_json["cover_media_sha256"].as_string()==handle,
                ContentCitation.snapshot_json["cover_media"]["sha256"].as_string()==handle)))
    if not admin:
        query=query.where(Content.status=="published",or_(Content.source=="platform",Content.owner_user_id==owner))
        if settings.environment=="production": query=query.where(Content.is_demo.is_(False))
    with db.session() as session:
        if not any((image := card_media(card)) and image["sha256"] == handle for card in session.scalars(query)):
            raise HTTPException(404,"图片不存在或无权访问")
    return fetch_image(settings,handle)
