import hashlib
import json
import logging
import os
import tempfile
from datetime import date
from pathlib import Path
from typing import Annotated

from fastapi import APIRouter, Depends, Header, HTTPException, Request
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field, model_validator
from starlette.concurrency import run_in_threadpool

from .auth import Auth
from .config import Settings
from .insight_briefs import brief_dates, brief_evidence, brief_issue
from .publication_files import atomic_write, publication_lock
from .schemas import Envelope

logger = logging.getLogger(__name__)
MAX_JOURNAL_BYTES = 25 * 1024 * 1024
JOURNAL_MONTH = r"^\d{4}-(0[1-9]|1[0-2])$"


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
    month: str = Field(pattern=JOURNAL_MONTH)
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


def read_manifest(root: Path | None) -> tuple[dict, Catalog]:
    if root is None:
        return {}, Catalog()
    try:
        raw = json.loads((root / "published.json").read_bytes())
        return raw, Catalog.model_validate(raw)
    except FileNotFoundError:
        return {}, Catalog()
    except (OSError, ValueError) as exc:
        raise HTTPException(503, "洞察报告目录暂不可用") from exc


class JournalPublisher:
    def __init__(self, root: Path | None):
        self.root = root

    def inspect(self) -> dict:
        _, catalog = read_manifest(self.root)
        return {
            "configured": self.root is not None,
            "max_pdf_bytes": MAX_JOURNAL_BYTES,
            "issues": sorted(catalog.journals, key=lambda item: (item.month, item.id), reverse=True),
        }

    async def receive(self, request: Request, month: str, title: str, actor: str) -> Journal:
        if self.root is None:
            raise HTTPException(503, "请先配置智库月报发布目录")
        title = title.strip()
        if not title:
            raise HTTPException(422, "请填写月报标题")
        if request.headers.get("content-type", "").split(";", 1)[0].strip().lower() != "application/pdf":
            raise HTTPException(415, "请选择 PDF 文件")
        declared = request.headers.get("content-length")
        if declared:
            try:
                content_length = int(declared)
            except ValueError as exc:
                raise HTTPException(400, "PDF 文件大小无效") from exc
            if not 0 <= content_length <= MAX_JOURNAL_BYTES:
                raise HTTPException(413, "PDF 最大支持 25 MiB")
        temporary = None
        digest = hashlib.sha256()
        size = 0
        try:
            await run_in_threadpool(self.root.mkdir, parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(dir=self.root, prefix=".journal-", delete=False) as stream:
                temporary = Path(stream.name)
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > MAX_JOURNAL_BYTES:
                        raise HTTPException(413, "PDF 最大支持 25 MiB")
                    digest.update(chunk)
                    await run_in_threadpool(stream.write, chunk)
                await run_in_threadpool(stream.flush)
                await run_in_threadpool(os.fsync, stream.fileno())
            journal = Journal(id=f"{month}-{digest.hexdigest()}", month=month, title=title)
            return await run_in_threadpool(self.publish, journal, temporary, size, actor)
        except OSError as exc:
            raise HTTPException(503, "智库月报发布目录暂不可写") from exc
        finally:
            if temporary is not None:
                temporary.unlink(missing_ok=True)

    def publish(self, journal: Journal, temporary: Path, size: int, actor: str) -> Journal:
        with temporary.open("rb") as stream:
            header = stream.read(5)
            stream.seek(max(0, size - 1024))
            if header != b"%PDF-" or not stream.read().rstrip().endswith(b"%%EOF"):
                raise HTTPException(422, "PDF 格式不正确或文件未上传完整")
        root = temporary.parent
        with publication_lock(root / ".journal-publish.lock", "其他管理员正在发布月报，请稍后重试"):
            manifest, catalog = read_manifest(root)
            destination = root / (journal.id + ".pdf")
            existing = [entry for entry in catalog.journals if entry.month == journal.month]
            if existing:
                if existing == [journal] and destination.is_file() and not destination.is_symlink():
                    return journal
                raise HTTPException(409, "该月份已有已发布月报")
            temporary.replace(destination)
            try:
                manifest["journals"] = [*manifest.get("journals", []), journal.model_dump(mode="json")]
                atomic_write(root / "published.json", json.dumps(manifest, ensure_ascii=False, indent=2).encode("utf-8"))
            except OSError:
                destination.unlink(missing_ok=True)
                raise
        logger.info("journal_published id=%s month=%s actor=%s bytes=%d", journal.id, journal.month, actor, size)
        return journal


def insight_reports_router(settings: Settings, db=None) -> APIRouter:
    router = APIRouter(prefix="/api/v1/mobile/daily", tags=["insight reports"])
    auth = Auth(settings, db)
    root = settings.insight_reports_dir

    def authorized(authorization: Annotated[str | None, Header()] = None):
        return auth.user(authorization)

    def catalog() -> Catalog:
        return read_manifest(root)[1]

    @router.get("/issues", dependencies=[Depends(authorized)])
    def issues():
        dates = {item.date for item in catalog().issues}
        if db is not None:
            dates.update(brief_dates(db))
        return Envelope(data={"issues": [{"date": day} for day in sorted(dates)]})

    @router.get("/issues/{issue_date}", dependencies=[Depends(authorized)])
    def issue(issue_date: date):
        for item in catalog().issues:
            if item.date == issue_date:
                return Envelope(data={"issue": item})
        if db is not None and (generated := brief_issue(db, issue_date)):
            return Envelope(data={"issue": Issue.model_validate(generated)})
        raise HTTPException(404, "报告尚未发布")

    @router.get("/evidence/{evidence_id}", dependencies=[Depends(authorized)])
    def evidence(evidence_id: str):
        for item in catalog().evidence:
            if item.id == evidence_id:
                return Envelope(data={"evidence": item})
        if db is not None and (reference := brief_evidence(db, evidence_id)):
            return Envelope(data={"evidence": reference})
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
