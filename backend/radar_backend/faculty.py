"""Read-only school dashboard. Keep filters and names out of URL/access logs."""

from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Header, HTTPException, Response
from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select

from .schemas import Envelope
from .storage import CampusDeviceSession, FacultySummary, ReaderProfile

RADAR_METRICS = ("achievement", "undergrad", "graduate_hours", "other", "total_contract", "total_receipt")


def _percentiles(values, rows):
    """Percentage of other recorded scores strictly below this teacher's score."""
    result = {}
    for key in RADAR_METRICS:
        if key not in values:
            continue
        scores = [row["values"][key] for row in rows if key in row["values"]]
        if len(scores) > 1:
            lower = sum(score < values[key] for score in scores)
            result[key] = round(100 * lower / (len(scores) - 1), 2)
    return result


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


def dashboard(session, query):
    table = FacultySummary
    statement = select(table.id, table.name, table.department, table.majors,
                       table.periods[query.period].label("values"))
    departments, majors, rows = set(), set(), []
    for key, name, dept, subjects, values in session.execute(statement):
        departments.add(dept)
        majors.update(subjects)
        if values is None or (query.department and dept != query.department):
            continue
        if query.major and query.major not in subjects:
            continue
        rows.append(dict(id=key, name=name, department=dept, majors=subjects, values=values))
    # Compare unrounded ledger scores before searching names or paginating.
    selected = [str(i) for i in query.selected]
    percentiles = {r["id"]: _percentiles(r["values"], rows) for r in rows if r["id"] in selected}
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
        row["values"] = {k: v / 100_000_000 for k, v in values.items()}
    chosen = {r["id"]: dict(r, percentiles=percentiles[r["id"]]) for r in rows if r["id"] in selected}
    if chosen:
        for key, portrait in session.execute(select(table.id, table.portrait).where(table.id.in_(chosen.keys()))):
            chosen[key]["portrait"] = portrait
    matches = [row for row in rows if query.search in row["name"]]
    start = (query.page - 1) * 20
    return dict(departments=sorted(departments), majors=sorted(majors), count=len(rows),
                totals={k: v / 100_000_000 for k, v in totals.items()},
                maxima={k: v / 100_000_000 for k, v in maxima.items()},
                items=matches[start:start + 20], matches=len(matches),
                selected=[chosen[i] for i in selected if i in chosen])


def faculty_router(db, auth):
    router = APIRouter()

    @router.post("/faculty/overview", response_model=Envelope[dict])
    def overview(query: FacultyQuery, response: Response, authorization: Annotated[str | None, Header()] = None):
        claims = auth.claims(authorization)
        response.headers["Cache-Control"] = "private, no-store"
        with db.session() as session:
            if claims.get("session_kind") != "campus":
                raise HTTPException(403, "无权查看教师数据")
            device = session.get(CampusDeviceSession, claims["sid"])
            if not device or device.user_id != claims["sub"] or not can_view_faculty(session, auth.settings, device):
                raise HTTPException(403, "无权查看教师数据")
            return Envelope(data=dashboard(session, query))

    return router
