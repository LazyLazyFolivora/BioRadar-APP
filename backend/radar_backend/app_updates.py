"""Operator-managed Android releases. APKs stream from disk, never through SQL or JSON."""

import hashlib
import io
import json
import os
import struct
import tempfile
import time
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path
from zipfile import BadZipFile, ZipFile

import segno
from fastapi import APIRouter, HTTPException, Query, Response
from fastapi.responses import FileResponse
from pydantic import BaseModel, ConfigDict, Field

from .config import ROOT, Settings
from .schemas import Envelope

PACKAGE = "cn.bioradar.mobile"
ANDROID_NS = "http://schemas.android.com/apk/res/android"


def apk_manifest(path: Path) -> dict:
    """Read only the root attributes of Android's compiled binary XML manifest.

    No code execution, archive extraction, resource resolution, or SDK dependency.
    Version names compiled as resource references are deliberately rejected.
    """
    try:
        with ZipFile(path) as archive:
            info = archive.getinfo("AndroidManifest.xml")
            if not 8 <= info.file_size <= 1024 * 1024:
                raise ValueError("Manifest size")
            data = archive.read(info)
        if struct.unpack_from("<H", data)[0] != 3 or struct.unpack_from("<I", data, 4)[0] != len(data):
            raise ValueError("Not compiled Android XML")
        strings, offset = [], struct.unpack_from("<H", data, 2)[0]
        while offset + 8 <= len(data):
            kind, header, size = struct.unpack_from("<HHI", data, offset)
            if header < 8 or size < header or offset + size > len(data):
                raise ValueError("Invalid XML chunk")
            chunk = data[offset:offset + size]
            if kind == 1:
                count, _, flags, start, _ = struct.unpack_from("<IIIII", chunk, 8)
                if header < 28 or count > 20000 or header + count * 4 > size or start < header + count * 4:
                    raise ValueError("Invalid string pool")
                def length(at, utf8):
                    if utf8:
                        n = chunk[at]
                        return (((n & 127) << 8) | chunk[at+1], at+2) if n & 128 else (n, at+1)
                    n = struct.unpack_from("<H", chunk, at)[0]
                    return (((n & 32767) << 16) | struct.unpack_from("<H", chunk, at+2)[0], at+4) if n & 32768 else (n, at+2)
                for i in range(count):
                    at = start + struct.unpack_from("<I", chunk, header + i*4)[0]
                    if flags & 256:
                        _, at = length(at, True)
                        n, at = length(at, True)
                        end, encoding = at+n, "utf-8"
                    else:
                        n, at = length(at, False)
                        end, encoding = at+n*2, "utf-16-le"
                    if end > size:
                        raise ValueError("Truncated string pool")
                    strings.append(chunk[at:end].decode(encoding))
            elif kind == 0x102:
                if header != 16 or strings[struct.unpack_from("<I", chunk, 20)[0]] != "manifest":
                    raise ValueError("Invalid manifest root")
                attr_start, attr_size, attr_count = struct.unpack_from("<HHH", chunk, 24)
                if attr_size < 20 or attr_start < 20 or 16 + attr_start + attr_count*attr_size > size:
                    raise ValueError("Invalid attributes")
                attrs = {}
                for i in range(attr_count):
                    at = 16 + attr_start + i*attr_size
                    ns, name, raw = struct.unpack_from("<III", chunk, at)
                    value_type = chunk[at+15]
                    value = struct.unpack_from("<I", chunk, at+16)[0]
                    namespace = "" if ns == 0xffffffff else strings[ns]
                    key = strings[name]
                    if (namespace, key) not in {("", "package"), (ANDROID_NS, "versionCode"),
                                               (ANDROID_NS, "versionCodeMajor"), (ANDROID_NS, "versionName")}:
                        continue
                    if raw != 0xffffffff:
                        attrs[key] = strings[raw]
                    elif value_type == 3:
                        attrs[key] = strings[value]
                    elif value_type in {16, 17}:
                        attrs[key] = value
                    else:
                        raise ValueError("Version must be a literal")
                code = int(attrs["versionCode"]) + (int(attrs.get("versionCodeMajor", 0)) << 32)
                name = str(attrs["versionName"])
                if attrs["package"] != PACKAGE or not 1 <= code <= 2_100_000_000 or not 1 <= len(name) <= 80:
                    raise ValueError("Wrong package or version")
                return {"package_name": PACKAGE, "version_code": code, "version_name": name}
            offset += size
    except (BadZipFile, KeyError, IndexError, struct.error, UnicodeError, OverflowError, ValueError) as exc:
        raise HTTPException(422, "APK 无效或不属于药研雷达；请使用含明确 versionCode/versionName 的完整安装包") from exc
    raise HTTPException(422, "APK 缺少 AndroidManifest.xml")


class ReleaseUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")
    expected_revision: str = Field(pattern=r"^[a-f0-9]{64}$")
    enabled: bool = True
    apk_sha256: str = Field(pattern=r"^[a-f0-9]{64}$")
    version_code: int = Field(ge=1, le=2_100_000_000)
    version_name: str = Field(min_length=1, max_length=80)
    notes: str = Field(default="", max_length=4000)


class AppReleaseStore:
    def __init__(self, settings: Settings):
        directory = settings.app_updates_dir
        self.root = directory if directory.is_absolute() else ROOT / directory
        self.max_bytes = settings.app_update_max_apk_mb * 1024 * 1024
        self.public_url = settings.public_url.rstrip("/")

    @staticmethod
    def encode(value):
        return json.dumps(value, ensure_ascii=False, sort_keys=True, separators=(",", ":")).encode()

    @staticmethod
    def atomic(path, value):
        path.parent.mkdir(parents=True, exist_ok=True)
        name = None
        try:
            with tempfile.NamedTemporaryFile(dir=path.parent, delete=False) as stream:
                name = Path(stream.name)
                stream.write(AppReleaseStore.encode(value))
                stream.flush()
                os.fsync(stream.fileno())
            name.replace(path)
        finally:
            if name:
                name.unlink(missing_ok=True)

    @contextmanager
    def locked(self):
        # Cross-process lock, independent of optional Redis and platform SQL.
        self.root.mkdir(parents=True, exist_ok=True)
        with (self.root / ".publish.lock").open("a+b") as stream:
            if stream.tell() == 0:
                stream.write(b"0")
                stream.flush()
            deadline = time.monotonic() + 5
            while True:
                try:
                    stream.seek(0)
                    if os.name == "nt":
                        import msvcrt
                        msvcrt.locking(stream.fileno(), msvcrt.LK_NBLCK, 1)
                    else:
                        import fcntl
                        fcntl.flock(stream.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                    break
                except OSError:
                    if time.monotonic() >= deadline:
                        raise HTTPException(409, "其他管理员正在发布版本，请稍后重试")
                    time.sleep(.05)
            try:
                yield
            finally:
                stream.seek(0)
                if os.name == "nt":
                    msvcrt.locking(stream.fileno(), msvcrt.LK_UNLCK, 1)
                else:
                    fcntl.flock(stream.fileno(), fcntl.LOCK_UN)

    def current(self):
        path = self.root / "current.json"
        value = json.loads(path.read_bytes()) if path.exists() else {"enabled": False, "release": None}
        return {**value, "revision": hashlib.sha256(self.encode(value)).hexdigest()}

    async def upload(self, request):
        from starlette.concurrency import run_in_threadpool
        length = request.headers.get("content-length")
        if length and (not length.isdigit() or int(length) > self.max_bytes):
            raise HTTPException(413, "安装包超过服务器大小限制")
        self.root.mkdir(parents=True, exist_ok=True)
        temp = None
        try:
            with tempfile.NamedTemporaryFile(dir=self.root, suffix=".upload", delete=False) as stream:
                temp = Path(stream.name)
                size, digest = 0, hashlib.sha256()
                async for chunk in request.stream():
                    size += len(chunk)
                    if size > self.max_bytes:
                        raise HTTPException(413, "安装包超过服务器大小限制")
                    digest.update(chunk)
                    await run_in_threadpool(stream.write, chunk)
                await run_in_threadpool(stream.flush)
            return await run_in_threadpool(self.finish_upload, temp, digest.hexdigest(), size)
        finally:
            if temp:
                temp.unlink(missing_ok=True)

    def finish_upload(self, temp, sha, size):
        manifest = apk_manifest(temp)
        metadata = {**manifest, "sha256": sha, "size_bytes": size}
        with self.locked():
            destination = self.root / "apks" / (sha + ".apk")
            destination.parent.mkdir(parents=True, exist_ok=True)
            intact = False
            if destination.is_file() and destination.stat().st_size == size:
                with destination.open("rb") as existing:
                    intact = hashlib.file_digest(existing, "sha256").hexdigest() == sha
            if not intact:
                temp.replace(destination)
            self.atomic(destination.with_suffix(".json"), metadata)
        return metadata

    def publish(self, update: ReleaseUpdate, actor):
        with self.locked():
            current = self.current()
            if current["revision"] != update.expected_revision:
                raise HTTPException(409, "版本配置已被修改，请刷新后重试")
            path = self.root / "apks" / (update.apk_sha256 + ".apk")
            if not path.is_file() or not path.with_suffix(".json").is_file():
                raise HTTPException(422, "请先上传 APK")
            metadata = json.loads(path.with_suffix(".json").read_bytes())
            if (metadata["version_code"], metadata["version_name"]) != (update.version_code, update.version_name):
                raise HTTPException(422, "填写的版本号与 APK 内部版本不一致")
            if path.stat().st_size != metadata["size_bytes"]:
                raise HTTPException(422, "APK 文件已损坏，请重新上传")
            with path.open("rb") as binary:
                if hashlib.file_digest(binary, "sha256").hexdigest() != update.apk_sha256:
                    raise HTTPException(422, "APK 校验失败，请重新上传")
            versions = dict(current.get("versions", {}))
            published = dict(current.get("published", {}))
            prior_sha = versions.get(str(update.version_code))
            if prior_sha is not None and prior_sha != update.apk_sha256:
                raise HTTPException(409, "该 versionCode 已发布过不同安装包，请提高 versionCode 后重新构建")
            release = {**metadata, "notes": update.notes, "download_path": f"/api/v1/mobile/app/releases/{update.apk_sha256}.apk"}
            versions[str(update.version_code)] = update.apk_sha256
            published[update.apk_sha256] = metadata
            # One atomic commit governs visibility, version ownership and current
            # selection. Failed publications never expose an uncommitted upload.
            self.atomic(self.root / "current.json", {"enabled": update.enabled, "release": release,
                "versions": versions, "published": published,
                "updated_at": datetime.now(UTC).isoformat(), "updated_by": actor})
            return self.current()

    def download(self, sha):
        import re
        if not re.fullmatch(r"[a-f0-9]{64}", sha):
            raise HTTPException(404, "安装包不存在")
        path = self.root / "apks" / (sha + ".apk")
        if sha not in self.current().get("published", {}) or not path.is_file():
            raise HTTPException(404, "安装包尚未发布或不存在")
        return FileResponse(path, media_type="application/vnd.android.package-archive", filename="BioRadar.apk",
            headers={"Cache-Control": "public, max-age=31536000, immutable", "X-Content-Type-Options": "nosniff"})

    def download_qr(self):
        current = self.current()
        release = current.get("release")
        sha = release.get("sha256") if isinstance(release, dict) else None
        path = self.root / "apks" / f"{sha}.apk" if isinstance(sha, str) else None
        if (
            not release
            or sha not in current.get("published", {})
            or not path
            or not path.is_file()
        ):
            raise HTTPException(404, "当前没有已发布的 APK")
        url = self.public_url + release["download_path"]
        buffer = io.BytesIO()
        segno.make(url, error="m", micro=False).save(
            buffer, kind="png", scale=8, border=4
        )
        return buffer.getvalue(), url, release


def app_updates_router(store: AppReleaseStore):
    router = APIRouter(prefix="/api/v1/mobile/app", tags=["app-updates"])

    @router.get("/update", response_model=Envelope[dict])
    def check(response: Response, version_code: int = Query(ge=0, le=2_100_000_000)):
        response.headers["Cache-Control"] = "no-store"
        current = store.current()
        latest = current["release"] if current["enabled"] else None
        return Envelope(data={"update_available": bool(latest and latest["version_code"] > version_code),
                              "latest": latest})

    @router.get("/releases/{sha}.apk")
    def download(sha: str):
        return store.download(sha)

    @router.get(
        "/download-qr",
        response_class=Response,
        responses={
            200: {"content": {"image/png": {}}, "description": "最新已发布 APK 的下载二维码"},
            404: {"description": "当前没有已发布的 APK"},
        },
    )
    def download_qr():
        image, _, release = store.download_qr()
        return Response(
            image,
            media_type="image/png",
            headers={
                "Cache-Control": "no-store",
                "Content-Disposition": 'inline; filename="bioradar-download-qr.png"',
                "X-Content-Type-Options": "nosniff",
                "X-APK-SHA256": release["sha256"],
                "X-APK-Version-Code": str(release["version_code"]),
            },
        )

    return router
