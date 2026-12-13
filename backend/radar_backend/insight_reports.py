from datetime import date
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, ValidationError, model_validator

from .auth import Auth
from .config import Settings
from .schemas import Envelope


class Issue(BaseModel):
    date: date
    sections: list[dict]
    cutoff: str | None = None
    headlineId: str | None = None
    triggered: int | None = None
    highlights: list[str] = Field(default_factory=list)
    signals: list[dict] = Field(default_factory=list)


class Evidence(BaseModel):
    id: str
    label: str | None = None
    capturedAt: str | None = None
    disclosedAt: str | None = None
    locator: str | None = None
    sha256: str | None = None
    excerpt: str | None = None
    snapshotUrl: str | None = None
    url: str | None = None


class Journal(BaseModel):
    id: str = Field(pattern=r"^[A-Za-z0-9_-]{1,120}$")
    month: str = Field(pattern=r"^\d{4}-(0[1-9]|1[0-2])$")
    title: str = Field(min_length=1, max_length=200)


class Catalog(BaseModel):
    issues: list[Issue] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    journals: list[Journal] = Field(default_factory=list)

    @model_validator(mode="after")
    def unique_keys(self):
        for keys in ([item.date for item in self.issues], [item.id for item in self.evidence],
                     [item.id for item in self.journals]):
            if len(keys) != len(set(keys)):
                raise ValueError("Duplicate insight report catalog key")
        return self


def insight_reports_router(settings: Settings, db=None) -> APIRouter:
    router = APIRouter(prefix="/api/v1/mobile/daily", tags=["insight reports"])
    auth = Auth(settings, db)
    root = settings.insight_reports_dir

    def authorized(authorization: Annotated[str | None, Header()] = None):
        return auth.user(authorization)

    def catalog() -> Catalog:
        if root is None:
            return Catalog()
        try:
            return Catalog.model_validate_json((root / "published.json").read_bytes())
        except FileNotFoundError:
            return Catalog()
        except (OSError, ValidationError) as exc:
            raise HTTPException(503, "洞察报告目录暂不可用") from exc

    @router.get("/issues", dependencies=[Depends(authorized)])
    def issues():
        return Envelope(data={"issues": [{"date": item.date} for item in
                                         sorted(catalog().issues, key=lambda item: item.date)]})

    @router.get("/issues/{issue_date}", dependencies=[Depends(authorized)])
    def issue(issue_date: date):
        for item in catalog().issues:
            if item.date == issue_date:
                return Envelope(data={"issue": item})
        raise HTTPException(404, "报告尚未发布")

    @router.get("/evidence/{evidence_id}", dependencies=[Depends(authorized)])
    def evidence(evidence_id: str):
        for item in catalog().evidence:
            if item.id == evidence_id:
                return Envelope(data={"evidence": item})
        raise HTTPException(404, "证据未发布")

    @router.get("/journals", dependencies=[Depends(authorized)])
    def journals():
        return Envelope(data={"issues": sorted(catalog().journals, key=lambda item: item.month, reverse=True)})

    @router.get(
        "/journals/{journal_id}/pdf",
        dependencies=[Depends(authorized)],
        response_class=FileResponse,
        responses={200: {"content": {"application/pdf": {"schema": {"type": "string", "format": "binary"}}}}},
    )
    def journal_pdf(journal_id: str):
        item = next((entry for entry in catalog().journals if entry.id == journal_id), None)
        if item is None or root is None:
            raise HTTPException(404, "智库月报尚未发布")
        path = root / (item.id + ".pdf")
        try:
            if path.is_symlink():
                raise ValueError("PDF may not be a symlink")
            with path.open("rb") as file:
                if file.read(5) != b"%PDF-":
                    raise ValueError("Invalid PDF header")
        except (OSError, ValueError) as exc:
            raise HTTPException(503, "智库月报文件暂不可用") from exc
        return FileResponse(path, media_type="application/pdf", filename=item.id + ".pdf",
                            content_disposition_type="inline",
                            headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})

    return router
