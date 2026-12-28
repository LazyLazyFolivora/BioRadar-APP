"""Serve only image handles present in an authorized article's upstream citations."""
import hashlib
import re
from contextlib import nullcontext
from urllib.parse import urlsplit, urlunsplit

import httpx
from fastapi import HTTPException, Response
from sqlalchemy import or_, select

from .card_contract import app_blocks
from .storage import Content, ContentCitation

HANDLE = re.compile(r"[0-9a-f]{64}|m-[0-9]{1,18}")
SHA256 = re.compile(r"[0-9a-f]{64}")
UPSTREAM_MEDIA = "/api/v1/upstream/media/"
CHARTS_PATH = "/api/v1/upstream/custom-topics/charts/"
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


def visual_images(card):
    """Project only validated, relative image references from the delivered card."""
    for block in app_blocks(card, "visual"):
        kind, url, sha = (block.get(k) for k in ("kind", "image_url", "media_sha256"))
        caption = block.get("caption")
        if not (isinstance(url, str) and isinstance(sha, str) and SHA256.fullmatch(sha)
                and isinstance(caption, str) and caption.strip()):
            continue
        image = dict(kind=kind, media_sha256=sha, caption=caption.strip(), card_id=card.get("card_id"),
                     insert_after=block.get("insert_after") if isinstance(block.get("insert_after"), str) else "")
        if kind == "original_media":
            handle = block.get("media_id")
            local = str(card.get("card_id")).startswith("manual:")
            if not (isinstance(handle, str) and HANDLE.fullmatch(handle)
                    and (handle == sha if local else handle.startswith("m-"))
                    and url == UPSTREAM_MEDIA + handle):
                continue
            credit = block.get("attribution")
            if not isinstance(credit, str) or not credit.strip():
                continue
            yield dict(image, handle=handle, sha256=sha, attribution=credit, url="/api/v1/mobile/media/" + handle)
        elif kind == "data_chart" and url == CHARTS_PATH + sha + ".png":
            yield dict(image, image_url="/custom-topics/charts/" + sha + ".png",
                       **{k: block[k] for k in ("chart_type", "unit") if isinstance(block.get(k), str)})


def card_images(card):
    cover = card_media(card)
    visuals = list(visual_images(card))
    if cover and not any(x["handle"] == cover["handle"] or x["sha256"] == cover["sha256"]
                         for x in visuals if "handle" in x):
        yield cover
    yield from visuals


def original_images(card):
    return (image for image in card_images(card) if "handle" in image)


def cards_media(cards, media_sections=None):
    found = {}
    for card in cards:
        for item in original_images(card):
            if display_media(item, media_sections):
                found.setdefault(item["handle"], item)
    return list(found.values())


def display_media(image, media_sections):
    # Editorial decisions take precedence over upstream placement on generated articles.
    if isinstance(media_sections, dict):
        return image["handle"] in media_sections
    return "insert_after" in image or bool(SHA256.fullmatch(image["handle"]))


def insert_figures(blocks, cards, reference_ids, sections, direct):
    """Insert in source order without changing offsets or mutating the saved revision."""
    media = []
    seen = {value for b in blocks if b.get("type") == "figure"
            for value in (b.get("media_sha256"), b.get("media_handle")) if value}
    # Editorial revisions can already contain figures in the original paragraph order.
    placed = seen.copy()
    positions = {}
    for card in cards:
        key = card.get("card_id")
        cid = reference_ids.get(key)
        for image in card_images(card):
            handle, sha = image.get("handle"), image.get("media_sha256")
            chart = "image_url" in image
            if not chart and not display_media(image, sections):
                continue
            identity = ("chart-" + sha) if chart else handle
            if identity in seen or (not chart and sha and sha in seen):
                if not chart and str(key).startswith("manual:") and handle in placed:
                    media.append(image)
                    placed.remove(handle)
                continue
            cited = [i for i,b in enumerate(blocks)
                     if cid and (cid in (b.get("citation_ids") or []) or key in (b.get("citation_ids") or []))]
            if not chart and isinstance(sections, dict):
                cited = [i for i in cited if blocks[i].get("block_id", "").startswith(f"p{sections[handle]}-")]
                if not cited:
                    continue
            elif direct:
                anchor = image.get("insert_after")
                if anchor == "core_fact":
                    cited = [next((i for i,b in enumerate(blocks)
                                   if b.get("type") in ("paragraph", "judgment_box")), len(blocks)-1)]
                elif anchor == "judgment":
                    cited = [i for i,b in enumerate(blocks) if b.get("type") == "judgment_box"]
                elif anchor in ("grilling", "mining"):
                    cited = []
            elif chart and not cited:
                continue
            figure = dict(block_id="image-"+identity, type="figure", media_sha256=sha,
                          caption=image.get("caption") or "来源资料配图", citation_id=cid)
            if chart:
                figure.update(kind="data_chart", image_url=image["image_url"],
                              chart_type=image.get("chart_type"), unit=image.get("unit"))
            else:
                media.append(image)
                figure.update(media_handle=handle, attribution=image.get("attribution"), license=image.get("license"))
                if sha:
                    seen.add(sha)
            seen.add(identity)
            positions.setdefault(cited[-1]+1 if cited else len(blocks), []).append(figure)
    for index in sorted(positions, reverse=True):
        blocks[index:index] = positions[index]
    return media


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
               snapshot["app_blocks"].label("app_blocks"),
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
        if row["content_id"] not in covers and (cover := card_media(row)):
            match = next((x for x in original_images(row) if x["handle"] == cover["handle"]
                          or x["sha256"] and x["sha256"] == cover["sha256"]), None)
            if match and display_media(match, row["media_sections"]):
                covers[row["content_id"]] = match
    return covers


def image_client():
    def strip_cookies(request):
        request.headers.pop("cookie", None)

    return httpx.Client(timeout=httpx.Timeout(30, connect=10), follow_redirects=False, trust_env=False,
                        limits=httpx.Limits(max_connections=12, max_keepalive_connections=6),
                        event_hooks={"request": [strip_cookies]})


def fetch_image(settings, handle, expected_sha=None, *, pool=None):
    origin=urlsplit(settings.mcp_url)
    if origin.scheme not in {"http","https"} or not origin.netloc or origin.username or origin.password:
        raise HTTPException(503,"图片来源尚未配置")
    if not HANDLE.fullmatch(handle):
        raise HTTPException(404, "图片不存在")
    url=urlunsplit((origin.scheme,origin.netloc,UPSTREAM_MEDIA+handle,"",""))
    try:
        with (nullcontext(pool) if pool is not None else image_client()) as client:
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


def authorized_image(db, settings, handle, *, owner=None, admin=False, pool=None):
    from .storage import ContentRevision

    if not HANDLE.fullmatch(handle): raise HTTPException(404,"图片不存在")
    url = UPSTREAM_MEDIA + handle
    query=(select(ContentCitation.snapshot_json, ContentRevision.document_json["media_sections"])
        .join(Content,Content.id==ContentCitation.content_id)
        .join(ContentRevision, (ContentRevision.content_id == Content.id)
              & (ContentRevision.revision == Content.current_revision))
        .where(ContentCitation.revision==Content.current_revision,
            or_(ContentCitation.snapshot_json["cover_media_url"].as_string()==url,
                ContentCitation.snapshot_json["cover_media"]["url"].as_string()==url,
                ContentCitation.snapshot_json.contains({"app_blocks": {"blocks": [
                    {"block_type": "visual", "kind": "original_media", "image_url": url}]}}))))
    if not admin:
        query=query.where(Content.status=="published",or_(Content.source=="platform",Content.owner_user_id==owner))
        if settings.environment=="production": query=query.where(Content.is_demo.is_(False))
    with db.session() as session:
        image = next((item for card, sections in session.execute(query)
                      for item in original_images(card)
                      if item["handle"] == handle and display_media(item, sections)), None)
        if image and str(image.get("card_id")).startswith("manual:"):
            from .storage import EditorialCover

            cover = session.get(EditorialCover, handle)
            if not cover:
                raise HTTPException(404, "配图不存在")
            return Response(cover.jpeg, media_type="image/jpeg", headers={
                "Cache-Control": "no-store", "Vary": "Authorization", "X-Content-Type-Options": "nosniff"
            })
    if not image:
        raise HTTPException(404, "图片不存在或无权访问")
    expected = image["sha256"] if handle.startswith("m-") else None
    return fetch_image(settings, handle, expected, pool=pool)
