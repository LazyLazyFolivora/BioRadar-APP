"""Read-only school dashboard. Keep filters and names out of URL/access logs."""

from bisect import bisect_left, bisect_right
from statistics import median
from threading import Lock
from time import monotonic
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from .schemas import Envelope
from .storage import CampusDeviceSession, FacultySummary, ReaderProfile

RADAR_METRICS = ("achievement", "undergrad", "graduate_hours", "other", "total_contract", "total_receipt")


def _radar_metrics(chosen, rows):
    """Preserve legacy percentiles and blend midrank with median-centred values for the chart."""
    if not chosen:
        return
    for key in RADAR_METRICS:
        scores = sorted(row["values"][key] for row in rows if key in row["values"])
        if len(scores) < 2:
            continue
        middle, maximum = median(scores), scores[-1]
        for person in chosen.values():
            value = person["values"].get(key)
            if value is None:
                continue
            left = bisect_left(scores, value)
            right = bisect_right(scores, value) - 1
            person["percentiles"][key] = round(100 * left / (len(scores) - 1), 2)
            rank = (left + right) / (2 * (len(scores) - 1))
            if value <= 0:
                score = 0
            elif value == maximum and maximum > scores[0]:
                score = 100
            else:
                if value <= middle:
                    position = 0.5 * value / middle
                else:
                    position = 0.5 + 0.5 * (value - middle) / (maximum - middle)
                score = 60 * rank + 40 * position
            person["radar_scores"][key] = round(score, 2)


def can_view_faculty(session, settings, device: CampusDeviceSession) -> bool:
    """Prototype filter matching the app's display name. Nicknames are self-editable."""
    nickname = session.scalar(select(ReaderProfile.nickname).where(ReaderProfile.user_id == device.user_id))
    return ((nickname or "").strip() or device.name) in settings.faculty_viewers


class FacultyQuery(BaseModel):
    model_config = ConfigDict(extra="forbid", str_strip_whitespace=True)
    period: Literal["all", "2021-2025", "2026"] = "all"
    department: str = Field(default="", max_length=128)
    major: str = Field(default="", max_length=64)
    search: str = Field(default="", max_length=60)
    metric: Literal["achievement", "undergrad", "graduate_hours", "other", "total_contract",
                    "total_receipt", "h_contract", "h_receipt", "v_contract", "v_receipt"] = "achievement"
    page: int = Field(default=1, ge=1, le=10000)
    selected: list[UUID] = Field(default_factory=list, max_length=2)


def _display_values(values):
    return {key: amount / 100_000_000 for key, amount in values.items()}


def dashboard(session, query, records, *, portraits=False):
    table = FacultySummary
    departments, majors, rows = set(), set(), []
    for key, name, dept, subjects, values in records:
        departments.add(dept)
        majors.update(subjects)
        if values is None or (query.department and dept != query.department):
            continue
        if query.major and query.major not in subjects:
            continue
        rows.append(dict(id=key, name=name, department=dept, majors=subjects, values=values))
    # Compare unrounded ledger scores before searching names or paginating.
    selected = [str(i) for i in query.selected]
    start = (query.page - 1) * 20
    matches, items, chosen = 0, [], {}
    metric = query.metric
    rows.sort(key=lambda r: (metric not in r["values"], -r["values"].get(metric, 0), r["name"], r["id"]))
    previous, rank = None, None
    totals, maxima = {}, {}
    for index, row in enumerate(rows, 1):
        values = row["values"]
        score = values.get(metric)
        if score != previous:
            previous, rank = score, index if score is not None else None
        row["rank"] = rank
        for key, amount in values.items():
            totals[key] = totals.get(key, 0) + amount
            maxima[key] = max(maxima.get(key, amount), amount)
        if row["id"] in selected:
            chosen[row["id"]] = dict(row, percentiles={}, radar_scores={})
        if query.search in row["name"]:
            if start <= matches < start + 20:
                items.append(row)
            matches += 1
    _radar_metrics(chosen, rows)
    for row in [*items, *chosen.values()]:
        row["values"] = _display_values(row["values"])
    targets = [*chosen.values(), *(items if portraits else [])]
    if targets:
        ids = {row["id"] for row in targets}
        photos = dict(session.execute(select(table.id, table.portrait).where(table.id.in_(ids))).all())
        for row in targets:
            row["portrait"] = photos.get(row["id"])
    return dict(departments=sorted(departments), majors=sorted(majors), count=len(rows),
                totals=_display_values(totals), maxima=_display_values(maxima),
                items=items, matches=matches,
                selected=[chosen[i] for i in selected if i in chosen])


def faculty_router(db, auth):
    router = APIRouter()
    snapshots = {}
    lock = Lock()

    def records(session, period):
        # Imports replace the roster with fresh UUIDs. Check one indexed ID
        # before reusing a period, never caching portraits or viewer decisions.
        table = FacultySummary
        with lock:
            first = session.scalar(select(table.id).order_by(table.id).limit(1))
            cached = snapshots.get(period)
            if cached and cached[0] == first and cached[1] > monotonic():
                return cached[2]
            rows = session.execute(select(table.id, table.name, table.department, table.majors,
                                          table.periods[period].label("values"))).all()
            snapshots[period] = (first, monotonic() + 60, rows)
            return rows

    @router.post("/faculty/overview", response_model=Envelope[dict])
    def overview(query: FacultyQuery, response: Response, authorization: Annotated[str | None, Header()] = None,
                 portraits: bool = False):
        claims = auth.claims(authorization)
        response.headers["Cache-Control"] = "private, no-store"
        with db.session() as session:
            if claims.get("session_kind") != "campus":
                raise HTTPException(403, "无权查看教师数据")
            device = session.get(CampusDeviceSession, claims["sid"])
            if not device or device.user_id != claims["sub"] or not can_view_faculty(session, auth.settings, device):
                raise HTTPException(403, "无权查看教师数据")
            return Envelope(data=dashboard(session, query, records(session, query.period), portraits=portraits))

    return router
