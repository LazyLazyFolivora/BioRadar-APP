"""Serve only image handles present in an authorized article's upstream citations."""
import hashlib
import re
from urllib.parse import urlsplit, urlunsplit

import httpx
from fastapi import HTTPException, Response
from sqlalchemy import or_, select

from .storage import Content, ContentCitation

HANDLE = re.compile(r"[0-9a-f]{64}|m-[0-9]{1,18}")
SHA256 = re.compile(r"[0-9a-f]{64}")
UPSTREAM_MEDIA = "/api/v1/upstream/media/"
MAX_IMAGE_BYTES = 6 * 1024 * 1024
MEDIA_FIELDS = ("sha256", "url", "caption", "kind", "license", "attribution")


def card_media(card):
    raw = card.get("cover_media") or {}
    if not isinstance(raw, dict):
        raw = {}
    value = {key: raw.get(key) or card.get("cover_media_" + key) for key in MEDIA_FIELDS}
    url = value["url"]
    if not isinstance(url, str) or not url.startswith(UPSTREAM_MEDIA):
        return None
    handle = url.removeprefix(UPSTREAM_MEDIA)
    sha = value["sha256"]
    media_id = raw.get("media_id") or card.get("cover_media_id")
    if not HANDLE.fullmatch(handle) or (sha is not None and (not isinstance(sha, str) or not SHA256.fullmatch(sha))):
        return None
    if (handle.startswith("m-") and media_id and media_id != handle) or (not handle.startswith("m-") and sha != handle):
        return None
    return {**value, "card_id": card.get("card_id"), "media_sha256": sha, "handle": handle,
            "url": "/api/v1/mobile/media/" + handle}


def cards_media(cards, media_sections=None):
    found = {}
    for card in cards:
        item = card_media(card)
        if item and display_media(item, media_sections):
            found.setdefault(item["handle"], item)
    return list(found.values())


def display_media(image, media_sections):
    # Existing hash-based articles keep their covers. Registered IDs require editorial selection.
    return image["handle"] in media_sections if isinstance(media_sections, dict) else bool(
        SHA256.fullmatch(image["handle"])
    )


def revision_media(session, content):
    from .storage import ContentRevision

    revision = session.get(ContentRevision, (content.id, content.current_revision))
    cards=session.scalars(select(ContentCitation.snapshot_json).where(
        ContentCitation.content_id==content.id, ContentCitation.revision==content.current_revision)).all()
    sections = (revision.document_json or {}).get("media_sections") if revision else None
    return cards_media(cards, sections)


def summary_covers(session, content_ids):
    from .storage import ContentRevision

    snapshot = ContentCitation.snapshot_json
    fields = ("card_id", "cover_media", "cover_media_id", *["cover_media_" + key for key in MEDIA_FIELDS])
    statement = (
        select(ContentCitation.content_id, *(snapshot[key].label(key) for key in fields),
               ContentRevision.document_json["media_sections"].label("media_sections"))
        .join(Content, Content.id == ContentCitation.content_id)
        .join(ContentRevision, (ContentRevision.content_id == Content.id)
              & (ContentRevision.revision == Content.current_revision))
        .where(
            ContentCitation.content_id.in_(content_ids),
            ContentCitation.revision == Content.current_revision,
            or_(snapshot["cover_media_url"].as_string().is_not(None),
                snapshot["cover_media"]["url"].as_string().is_not(None)),
        )
        .order_by(ContentCitation.content_id, ContentCitation.citation_no)
    )
    covers = {}
    for row in session.execute(statement).mappings():
        if (row["content_id"] not in covers and (cover := card_media(row))
                and display_media(cover, row["media_sections"])):
            covers[row["content_id"]] = cover
    return covers


def fetch_image(settings, handle, expected_sha=None):
    origin=urlsplit(settings.mcp_url)
    if origin.scheme not in {"http","https"} or not origin.netloc or origin.username or origin.password:
        raise HTTPException(503,"图片来源尚未配置")
    if not HANDLE.fullmatch(handle):
        raise HTTPException(404, "图片不存在")
    url=urlunsplit((origin.scheme,origin.netloc,UPSTREAM_MEDIA+handle,"",""))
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
    expected_sha = expected_sha or (handle if SHA256.fullmatch(handle) else None)
    if not mime or (expected_sha and hashlib.sha256(value).hexdigest() != expected_sha):
        raise HTTPException(502,"原图格式或校验值不匹配")
    return Response(value,media_type=mime,headers={"Cache-Control":"no-store","Vary":"Authorization","X-Content-Type-Options":"nosniff"})


def authorized_image(db, settings, handle, *, owner=None, admin=False):
    from .storage import ContentRevision

    if not HANDLE.fullmatch(handle): raise HTTPException(404,"图片不存在")
    url = UPSTREAM_MEDIA + handle
    query=(select(ContentCitation.snapshot_json, ContentRevision.document_json["media_sections"])
        .join(Content,Content.id==ContentCitation.content_id)
        .join(ContentRevision, (ContentRevision.content_id == Content.id)
              & (ContentRevision.revision == Content.current_revision))
        .where(ContentCitation.revision==Content.current_revision,
            or_(ContentCitation.snapshot_json["cover_media_url"].as_string()==url,
                ContentCitation.snapshot_json["cover_media"]["url"].as_string()==url)))
    if not admin:
        query=query.where(Content.status=="published",or_(Content.source=="platform",Content.owner_user_id==owner))
        if settings.environment=="production": query=query.where(Content.is_demo.is_(False))
    with db.session() as session:
        image = next((item for card, sections in session.execute(query)
                      if (item := card_media(card)) and item["handle"] == handle and display_media(item, sections)), None)
    if not image:
        raise HTTPException(404, "图片不存在或无权访问")
    return fetch_image(settings, handle, image["sha256"]) if handle.startswith("m-") else fetch_image(settings, handle)
