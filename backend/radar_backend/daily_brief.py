"""Select date-bounded, versioned source cards for the regulatory preset."""

from datetime import date, datetime, time, timedelta

from sqlalchemy import select

from .card_contract import BEIJING, CARD_V13, event_timestamp
from .errors import PipelineError
from .evidence_adapter import publication_blocked
from .storage import UpstreamCardState
from .sync import upstream_namespace
from .upstream import extract_cards


def event_window(as_of_date, window):
    if window:
        start, end = (event_timestamp(window.get(key)) for key in ("start", "end"))
        if start is None or end is None or start >= end:
            raise PipelineError("brief_window_invalid", "快讯时间范围无效")
        return start, end
    try:
        day = date.fromisoformat(as_of_date) if as_of_date else datetime.now(BEIJING).date()
    except (ValueError, TypeError) as exc:
        raise PipelineError("brief_window_invalid", "快讯基准日期无效") from exc
    start = datetime.combine(day, time.min, BEIJING)
    return start, start + timedelta(days=1)


def eligible_cards(db, settings, start, end, *, limit):
    namespace = upstream_namespace(settings)
    with db.session() as session:
        pending = session.scalars(
            select(UpstreamCardState.payload).where(
                UpstreamCardState.namespace == namespace,
                UpstreamCardState.column_code == "regulatory",
                UpstreamCardState.event_time >= start,
                UpstreamCardState.event_time < end,
                UpstreamCardState.blocked.is_(False),
                UpstreamCardState.payload["schema_version"].astext == CARD_V13,
                UpstreamCardState.payload["card_type"].astext == "fact_card",
                UpstreamCardState.payload["verify"]["allow_auto_publish"].astext == "true",
            ).order_by(UpstreamCardState.event_time.desc(), UpstreamCardState.card_id).limit(limit)
        ).all()
    cards = []
    for raw in pending:
        card = extract_cards({"cards": [raw]})[0]
        if (
            card["result_nature"] == "fact" and card.get("evidence_version_id")
            and not publication_blocked(card)
        ):
            cards.append({**card, "upstream_namespace": namespace})
    return cards
