import asyncio
import logging
from datetime import timedelta
from urllib.parse import urlsplit

import httpx
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert

from .storage import CardFeedbackDelivery as Delivery
from .storage import Content, ContentCitation, now
from .upstream import digest

log = logging.getLogger(__name__)


def queue_feedback(session, owner, doc_id, mark, card_id=None):
    verdict = {"useful": "useful", "useless": "noise", "wrong": "wrong"}.get(mark)
    if not verdict:
        return
    article = session.get(Content, doc_id)
    if article.source != "platform" or article.status != "published" or article.kind != "brief":
        return
    ids = set(
        session.scalars(
            select(ContentCitation.upstream_card_id).where(
                ContentCitation.content_id == doc_id,
                ContentCitation.revision == article.current_revision,
                ContentCitation.upstream_card_id.startswith("crd_", autoescape=True),
            )
        )
    )
    if card_id and card_id not in ids:
        return
    target = card_id or (next(iter(ids)) if len(ids) == 1 else None)
    if not target:
        return
    key = digest([owner, doc_id, article.current_revision, target, verdict])
    session.execute(insert(Delivery).values(id=key, card_id=target, verdict=verdict).on_conflict_do_nothing())
    return key


def reserve(db):
    with db.session.begin() as session:
        item = session.scalar(
            select(Delivery)
            .where(Delivery.due <= now())
            .order_by(Delivery.due)
            .limit(1)
            .with_for_update(skip_locked=True)
        )
        if not item:
            return
        item.attempts += 1
        item.due = now() + timedelta(minutes=min(720, 2 ** min(item.attempts, 10)))
        return dict(idempotency_key=item.id, card_id=item.card_id, verdict=item.verdict)


def done(db, key):
    with db.session.begin() as session:
        item = session.get(Delivery, key)
        item.due = None
        item.delivered = True


async def deliver(client, cfg, payload):
    origin = urlsplit(cfg.mcp_url)
    headers = cfg.effective_mcp_headers()
    if (
        origin.scheme not in ("http", "https")
        or not origin.hostname
        or origin.username
        or not any(
            k.lower() == "authorization" and v.lower().startswith("bearer ") for k, v in headers.items()
        )
    ):
        raise ValueError("Missing student credential")
    response = await client.post(
        f"{origin.scheme}://{origin.netloc}/api/v1/upstream/cards/feedback",
        headers=headers,
        json={
            **payload,
            "consumer_id": cfg.upstream_consumer_id or cfg.editorial_consumer,
            "note": "用户反馈：" + payload["verdict"],
        },
    )
    response.raise_for_status()
    body = response.json()
    if (
        not isinstance(body, dict)
        or body.get("ok") is False
        or body.get("accepted") is False
        or body.get("status") in ("error", "failed", "rejected")
        or body.get("error")
    ):
        raise ValueError("Unconfirmed feedback")


async def feedback_loop(jobs):
    async with httpx.AsyncClient(timeout=15, trust_env=False, follow_redirects=False) as client:
        while True:
            try:
                payload = await asyncio.to_thread(reserve, jobs.db)
                if not payload:
                    await asyncio.sleep(15)
                    continue
                cfg = await asyncio.to_thread(jobs.config.effective, jobs.db)
                await deliver(client, cfg.settings, payload)
                await asyncio.to_thread(done, jobs.db, payload["idempotency_key"])
            except Exception as exc:
                log.warning("card_feedback_retry error=%s", type(exc).__name__)
                await asyncio.sleep(5)
