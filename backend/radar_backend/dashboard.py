"""Public editorial dashboards, configured on the server and cached per process.

Only the operator-selected publication is exposed. No user content, database,
MCP credentials or arbitrary file paths are reachable through this endpoint.
"""

import hashlib
import json
import logging
import os
from contextlib import nullcontext
from datetime import UTC, date, datetime
from pathlib import Path
from threading import RLock
from typing import Literal

from fastapi import APIRouter, HTTPException, Request, Response
from fastapi.responses import JSONResponse
from pydantic import BaseModel, ConfigDict, Field, model_validator
from redis import Redis
from redis.exceptions import RedisError

from .config import ROOT, Settings
from .schemas import Envelope

logger = logging.getLogger(__name__)
MAX_BYTES = 7 * 1024 * 1024  # Leave room for the envelope within the Android bridge's 8 MiB limit.


class DataModel(BaseModel):
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)


class Record(DataModel):
    id: str
    name: str
    fields: list[tuple[str, str | int | float | None]]
    year: str | None = None
    years: list[str] | None = None
    disease: str | None = None
    drug_type: str | None = None
    mechanism: str | None = None
    overseas: str | None = None
    region: str | None = None
    domestic: str | None = None


class Series(DataModel):
    name: str
    values: list[float]


class Node(DataModel):
    id: str
    count: int = Field(ge=0)
    ids: list[str]


class Edge(DataModel):
    source: str
    target: str
    count: int = Field(ge=0)
    ids: list[str]


class Table(DataModel):
    headers: list[str]
    rows: list[list[str | int | float | None]]


class Panel(DataModel):
    id: str
    title: str
    kind: Literal["bar", "stack", "group", "percent", "line", "rank", "donut", "map", "network", "records"]
    source: str
    unit: str = "个"
    note: str = ""
    categories: list[str] = Field(default_factory=list)
    series: list[Series] = Field(default_factory=list)
    drill: list[list[str]] | None = None
    ids: list[str] = Field(default_factory=list)
    nodes: list[Node] = Field(default_factory=list)
    edges: list[Edge] = Field(default_factory=list)
    table: Table | None = None
    percentLabels: list[float] | None = None
    desktop_span: Literal[1, 2, 3] = 1

    @model_validator(mode="after")
    def dimensions(self):
        if any(len(s.values) != len(self.categories) for s in self.series):
            raise ValueError("Series and categories have different lengths")
        if self.kind not in {"records", "network"} and (not self.series or not self.categories):
            raise ValueError("Chart requires categories and series")
        if self.kind in {"bar", "donut", "rank", "map"} and len(self.series) != 1:
            raise ValueError("Bar, donut, ranking and map require exactly one series")
        if self.drill is not None and len(self.drill) != len(self.categories):
            raise ValueError("Drilldown and categories have different lengths")
        if self.percentLabels is not None and len(self.percentLabels) != len(self.categories):
            raise ValueError("Percent labels and categories have different lengths")
        if self.table and any(len(row) != len(self.table.headers) for row in self.table.rows):
            raise ValueError("Table rows and headers have different lengths")
        if self.kind == "network" and not self.nodes:
            raise ValueError("Network requires nodes")
        if self.kind in {"donut", "percent", "map"} and any(v < 0 for s in self.series for v in s.values):
            raise ValueError("Composition and map values must not be negative")
        return self


class Board(DataModel):
    id: str
    title: str
    subtitle: str
    period: str
    total: int = Field(ge=0)
    unit: str
    workbook: str
    notes: list[str]
    coverage_note: str = ""
    metrics: list[tuple[str, str | int | float]]
    records: list[Record]
    panels: list[Panel] = Field(min_length=1)

    @model_validator(mode="after")
    def references(self):
        ids = {r.id for r in self.records}
        if len(ids) != len(self.records) or len({p.id for p in self.panels}) != len(self.panels):
            raise ValueError("Duplicate record or panel ID")
        for panel in self.panels:
            groups = [panel.ids, *(panel.drill or []), *(n.ids for n in panel.nodes), *(e.ids for e in panel.edges)]
            if any(not set(group) <= ids for group in groups):
                raise ValueError("Unknown record in drilldown")
            nodes = {n.id for n in panel.nodes}
            if len(nodes) != len(panel.nodes) or any(e.source not in nodes or e.target not in nodes for e in panel.edges):
                raise ValueError("Invalid graph node reference")
        return self


class Source(DataModel):
    file: str
    sha256: str = Field(pattern=r"^[a-f0-9]{64}$")


class Presentation(DataModel):
    desktop_columns: int = Field(default=2, ge=1, le=3)
    wide_columns: int = Field(default=3, ge=1, le=3)
    # Portrait always stays one column; this is a client accessibility invariant.
    motion: bool = True
    palette: list[str] = Field(default_factory=lambda: ["#38d3eb", "#ffbc59", "#a18bff", "#40d8ae"])

    @model_validator(mode="after")
    def safe_colors(self):
        import re
        if not 1 <= len(self.palette) <= 30 or any(not re.fullmatch(r"#[0-9a-fA-F]{6}", c) for c in self.palette):
            raise ValueError("Palette requires 1–30 hex colors")
        return self


class DashboardPublication(DataModel):
    schema_version: Literal[1]
    snapshot_date: date
    sources: list[Source]
    boards: list[Board] = Field(min_length=1)
    presentation: Presentation = Field(default_factory=Presentation)

    @model_validator(mode="after")
    def unique_boards(self):
        if len({b.id for b in self.boards}) != len(self.boards):
            raise ValueError("Duplicate dashboard ID")
        return self


class DashboardUpdate(DataModel):
    expected_revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    publication: DashboardPublication


class DashboardStore:
    def __init__(self, settings: Settings):
        self.path = self.resolve(settings.dashboard_data_file)
        self.published = self.resolve(settings.dashboard_store_dir) / "published.json"
        self.lock = RLock()
        self.content = None
        self.dirty = False
        self.client = Redis.from_url(settings.redis_cache_url, socket_timeout=2, socket_connect_timeout=2,
                                     protocol=2) if settings.redis_cache_url else None
        identity = hashlib.sha256(str(self.published.resolve()).encode()).hexdigest()[:16]
        self.key = settings.redis_namespace + ":dashboard:" + identity

    @staticmethod
    def resolve(path):
        return path if path.is_absolute() else ROOT / path

    @staticmethod
    def encode(data):
        return json.dumps(data, ensure_ascii=False, allow_nan=False, separators=(",", ":")).encode("utf-8")

    @staticmethod
    def load(path):
        with path.open("rb") as stream:
            raw = stream.read(MAX_BYTES + 1)
        if len(raw) > MAX_BYTES:
            raise ValueError("Dashboard file is too large")
        return json.loads(raw)

    def document(self):
        if self.published.exists():
            doc = self.load(self.published)
        else:
            doc = {"publication": self.load(self.path), "updated_at": None, "updated_by": "初始配置"}
        # Canonical normalized defaults are also sent to clients and editors.
        doc["publication"] = DashboardPublication.model_validate(doc["publication"]).model_dump(mode="json", exclude_none=True)
        doc["revision"] = hashlib.sha256(self.encode(doc["publication"])).hexdigest()
        return doc

    def encoded_response(self, doc):
        content = Envelope(data=doc["publication"]).model_dump_json().encode("utf-8")
        if len(content) > MAX_BYTES:
            raise ValueError("Dashboard response is too large")
        return content

    def coordinated(self):
        return self.client.lock(self.key + ":publish", timeout=30, blocking_timeout=5) if self.client else nullcontext()

    def warm(self):
        with self.lock, self.coordinated():
            content = self.encoded_response(self.document())
            if self.client:
                self.client.set(self.key, content)  # No TTL: rebuild only if evicted or explicitly published.
            self.content, self.dirty = content, False

    def read(self) -> tuple[bytes, str]:
        if self.dirty:
            self.warm()
        if self.client:
            content = self.client.get(self.key)
            if content is None:
                # Redis eviction/restart: reload the persisted publication, never SQL.
                self.warm()
                content = self.content
        else:
            if self.content is None:
                self.warm()
            content = self.content  # Explicit single-process development fallback.
        if not content or len(content) > MAX_BYTES:
            raise ValueError("Invalid dashboard cache")
        return content, '"' + hashlib.sha256(content).hexdigest() + '"'

    def inspect(self):
        with self.lock:
            doc = self.document()
            try:
                cached = self.client.get(self.key) if self.client else self.content
                status = "ready" if cached == self.encoded_response(doc) else "pending"
            except RedisError:
                status = "unavailable"
            return {**doc, "cache": {"backend": "redis" if self.client else "process_memory", "status": status}}

    def save_file(self, path, value):
        from tempfile import NamedTemporaryFile
        path.parent.mkdir(parents=True, exist_ok=True)
        temporary = None
        try:
            with NamedTemporaryFile(dir=path.parent, prefix=".dashboard-", delete=False) as stream:
                temporary = Path(stream.name)
                stream.write(self.encode(value))
                stream.flush()
                os.fsync(stream.fileno())
            temporary.replace(path)
        finally:
            if temporary:
                temporary.unlink(missing_ok=True)

    def publish(self, update: DashboardUpdate, actor: str):
        with self.lock, self.coordinated():
            current = self.document()
            if current["revision"] != update.expected_revision:
                raise HTTPException(409, "看板已被其他管理员修改，请重新加载后再编辑")
            doc = {"publication": update.publication.model_dump(mode="json", exclude_none=True),
                   "updated_at": datetime.now(UTC).isoformat(), "updated_by": actor}
            doc["revision"] = hashlib.sha256(self.encode(doc["publication"])).hexdigest()
            content = self.encoded_response(doc)
            # Keep a recoverable previous version before atomically replacing the
            # publication. The database is not used for dashboard data or history.
            self.save_file(self.published.parent / "history" / (current["revision"] + ".json"), current)
            self.save_file(self.published, doc)
            self.content, self.dirty = content, True
            status = "ready"
            if self.client:
                try:
                    self.client.set(self.key, content)
                except RedisError:
                    status = "pending"  # Persisted safely; next read or admin sync retries Redis.
                    logger.warning("dashboard_publication_persisted_cache_pending")
            self.dirty = status != "ready"
            return {**doc, "cache": {"backend": "redis" if self.client else "process_memory", "status": status}}

    def close(self):
        if self.client:
            self.client.close()


def dashboard_router(settings: Settings, store: DashboardStore | None = None) -> APIRouter:
    router = APIRouter(prefix="/api/v1/mobile/radar", tags=["dashboard"])
    store = store or DashboardStore(settings)

    @router.get("/dashboard", response_model=Envelope[DashboardPublication])
    def dashboard(request: Request):
        """Public curated statistics; intentionally independent of account login."""
        try:
            content, etag = store.read()
        except (OSError, ValueError, RedisError):
            logger.warning("dashboard_publication_unavailable")
            return JSONResponse(status_code=503, headers={"Cache-Control": "no-store"}, content={
                "code": 503, "status": "unresolved", "message": "态势数据暂不可用，请稍后重试", "data": {},
            })
        headers = {"ETag": etag, "Cache-Control": "public, no-cache", "X-Content-Type-Options": "nosniff"}
        candidates = [value.strip().removeprefix("W/") for value in request.headers.get("if-none-match", "").split(",")]
        if etag in candidates or "*" in candidates:
            return Response(status_code=304, headers=headers)
        return Response(content, media_type="application/json", headers=headers)

    return router
