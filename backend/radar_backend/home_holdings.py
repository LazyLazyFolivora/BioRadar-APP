"""Public aggregates from the operator-configured Fabric ledger snapshot."""

import json
from datetime import datetime
from pathlib import Path

from fastapi import APIRouter, HTTPException, Response

from .schemas import Envelope


def read_home_holdings(path: Path) -> dict:
    def count(value):
        if type(value) is not int or value < 0 or value > 2**53 - 1:
            raise ValueError("Invalid ledger count")
        return value

    with path.open("rb") as stream:
        raw = stream.read(2 * 1024 * 1024 + 1)
    if len(raw) > 2 * 1024 * 1024:
        raise ValueError("Ledger snapshot exceeds size limit")
    ledger = json.loads(raw)
    as_of = datetime.fromisoformat(ledger["generated_at"])
    if as_of.utcoffset() is None:
        raise ValueError("Missing ledger timezone")
    reconciliation = ledger["reconciliation"]
    done = count(reconciliation["must_ok"])
    total = count(reconciliation["must_total"])
    if not total or done > total:
        raise ValueError("Invalid reconciliation coverage")
    counts = ledger["atlas"]["counts"]
    refs = ledger["atlas"]["by_source"]
    if refs["ok"] is not True or refs.get("stale") is not False or counts.get("stale") is not False:
        raise ValueError("Incomplete Atlas snapshot")
    kinds = counts["kinds"]
    return {
        "as_of": as_of.isoformat(),
        "reconciled_sources": done,
        "required_sources": total,
        "net_originals": count(ledger["originals"]["net"]),
        "atlas_objects": count(sum(count(kinds[key]) for key in ("org", "drug", "trial", "condition", "application"))),
        "cited_originals": count(sum(count(value) for value in refs["records"].values())),
    }


def home_holdings_router(path: Path | None) -> APIRouter:
    router = APIRouter(prefix="/api/v1/mobile")

    @router.get("/public/data-holdings", response_model=Envelope[dict])
    def home_holdings(response: Response):
        if path is None:
            raise HTTPException(503, "数据底座快照暂不可用")
        try:
            snapshot = read_home_holdings(path)
        except (OSError, KeyError, TypeError, ValueError, AttributeError) as exc:
            raise HTTPException(503, "数据底座快照暂不可用") from exc
        response.headers["Cache-Control"] = "public, max-age=60"
        return Envelope(data=snapshot)

    return router
