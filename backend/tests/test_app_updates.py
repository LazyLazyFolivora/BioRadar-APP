import hashlib
import io
import struct
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch
from zipfile import ZIP_DEFLATED, ZipFile

import segno
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from radar_backend.admin import AdminAuth, make_admin_router
from radar_backend.app_updates import (
    ANDROID_NS,
    AppReleaseStore,
    ReleaseUpdate,
    apk_manifest,
    app_updates_router,
)
from radar_backend.config import Settings


def apk_bytes(code=23, name="1.8.0", package="cn.bioradar.mobile", marker="test", utf8=True):
    """Minimal compiled AXML, packaged like an APK; not a signed installable app."""
    strings = ["manifest", "package", "versionCode", "versionName", ANDROID_NS, package, name]
    encoded, offsets = b"", []
    for value in strings:
        offsets.append(len(encoded))
        if utf8:
            raw = value.encode("utf-8")
            encoded += bytes([len(value), len(raw)]) + raw + b"\0"
        else:
            encoded += struct.pack("<H", len(value)) + value.encode("utf-16-le") + b"\0\0"
    encoded += b"\0" * (-len(encoded) % 4)
    start = 28 + 4*len(strings)
    pool = struct.pack("<HHIIIIII", 1, 28, start+len(encoded), len(strings), 0, 256 if utf8 else 0, start, 0)
    pool += b"".join(struct.pack("<I", n) for n in offsets) + encoded
    def attr(ns, key, raw, kind, value):
        return struct.pack("<IIIHBBI", ns, key, raw, 8, 0, kind, value)
    attrs = attr(0xffffffff, 1, 5, 3, 5) + attr(4, 2, 0xffffffff, 16, code) + attr(4, 3, 6, 3, 6)
    element = struct.pack("<HHIII", 0x102, 16, 36+len(attrs), 1, 0xffffffff)
    element += struct.pack("<IIHHHHHH", 0xffffffff, 0, 20, 20, 3, 0, 0, 0) + attrs
    xml = struct.pack("<HHI", 3, 8, 8+len(pool)+len(element)) + pool + element
    output = io.BytesIO()
    with ZipFile(output, "w", ZIP_DEFLATED) as archive:
        archive.writestr("AndroidManifest.xml", xml)
        archive.writestr("classes.dex", marker)
    return output.getvalue()


class AppUpdateTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.root = Path(temporary.name)
        self.settings = Settings(_env_file=None, auth_secret="test-updates-"+"x"*40,
                                 app_updates_dir=self.root, app_update_max_apk_mb=1,
                                 public_url="https://radar.example.test")
        self.store = AppReleaseStore(self.settings)
        def authenticate(_self, value):
            if value != "Bearer test-admin":
                raise HTTPException(401)
            return SimpleNamespace(username="editor")
        auth = patch.object(AdminAuth, "authenticate", authenticate)
        auth.start()
        self.addCleanup(auth.stop)
        app = FastAPI()
        app.include_router(app_updates_router(self.store))
        app.include_router(make_admin_router(SimpleNamespace(), SimpleNamespace(settings=self.settings),
                                            SimpleNamespace(), releases=self.store))
        self.client = TestClient(app)
        self.addCleanup(self.client.close)
        self.headers = {"Authorization": "Bearer test-admin"}

    def upload(self, binary=None):
        response = self.client.post("/api/v1/admin/app-updates/apks", content=binary or apk_bytes(), headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()["data"]

    def update(self, metadata, **kwargs):
        return ReleaseUpdate(expected_revision=self.store.current()["revision"], apk_sha256=metadata["sha256"],
            version_code=metadata["version_code"], version_name=metadata["version_name"], **kwargs)

    def test_binary_manifest_utf8_and_utf16(self):
        for utf8 in (True, False):
            path = self.root / "manifest-test.apk"
            path.write_bytes(apk_bytes(utf8=utf8))
            self.assertEqual(apk_manifest(path), {"package_name":"cn.bioradar.mobile", "version_code":23, "version_name":"1.8.0"})

    def test_upload_is_private_until_publish_and_download_supports_range(self):
        binary = apk_bytes()
        metadata = self.upload(binary)
        self.assertEqual(metadata["sha256"], hashlib.sha256(binary).hexdigest())
        url = f"/api/v1/mobile/app/releases/{metadata['sha256']}.apk"
        self.assertEqual(self.client.get(url).status_code, 404)
        response = self.client.put("/api/v1/admin/app-updates", json=self.update(metadata).model_dump(), headers=self.headers)
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(self.client.get(url).content, binary)
        partial = self.client.get(url, headers={"Range":"bytes=0-9"})
        self.assertEqual(partial.status_code, 206)
        self.assertEqual(partial.content, binary[:10])
        for code, available in ((22, True), (23, False), (24, False)):
            response = self.client.get(f"/api/v1/mobile/app/update?version_code={code}")
            self.assertEqual(response.json()["data"]["update_available"], available)
            self.assertEqual(response.headers["cache-control"], "no-store")

    def test_disable_and_restart(self):
        metadata = self.upload()
        self.store.publish(self.update(metadata), "editor")
        self.store.publish(self.update(metadata, enabled=False), "editor")
        self.assertFalse(self.client.get("/api/v1/mobile/app/update?version_code=1").json()["data"]["update_available"])
        restored = AppReleaseStore(self.settings)
        self.assertEqual(restored.current(), self.store.current())

    def test_download_qr_is_public_png_for_the_latest_published_apk(self):
        self.assertEqual(self.client.get("/api/v1/mobile/app/download-qr").status_code, 404)
        old = self.upload()
        self.store.publish(self.update(old), "editor")
        latest = self.upload(apk_bytes(code=24, name="1.8.1"))
        self.store.publish(self.update(latest), "editor")

        with patch("radar_backend.app_updates.segno.make", wraps=segno.make) as make:
            response = self.client.get("/api/v1/mobile/app/download-qr")

        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["content-type"], "image/png")
        self.assertEqual(response.headers["cache-control"], "no-store")
        self.assertEqual(response.headers["x-apk-sha256"], latest["sha256"])
        self.assertEqual(response.headers["x-apk-version-code"], "24")
        self.assertTrue(response.content.startswith(b"\x89PNG\r\n\x1a\n"))
        self.assertEqual(
            make.call_args.args[0],
            f"https://radar.example.test/api/v1/mobile/app/releases/{latest['sha256']}.apk",
        )
        self.assertEqual(make.call_args.kwargs, {"error": "m", "micro": False})

    def test_metadata_mismatch_version_collision_and_stale_revision(self):
        metadata = self.upload()
        request = self.update(metadata)
        bad = request.model_copy(update={"version_code":24})
        with self.assertRaises(HTTPException) as error:
            self.store.publish(bad, "editor")
        self.assertEqual(error.exception.status_code, 422)
        self.store.publish(request, "editor")
        with self.assertRaises(HTTPException) as error:
            self.store.publish(request, "other")
        self.assertEqual(error.exception.status_code, 409)
        different = self.upload(apk_bytes(marker="different-binary"))
        with self.assertRaises(HTTPException) as error:
            self.store.publish(self.update(different), "editor")
        self.assertEqual(error.exception.status_code, 409)

    def test_failed_commit_neither_publishes_nor_reserves_version(self):
        metadata = self.upload()
        with patch.object(self.store, "atomic", side_effect=OSError("test full disk")):
            with self.assertRaises(OSError):
                self.store.publish(self.update(metadata), "editor")
        self.assertIsNone(self.store.current()["release"])
        self.assertFalse(self.store.current().get("versions"))
        with self.assertRaises(HTTPException) as error:
            self.store.download(metadata["sha256"])
        self.assertEqual(error.exception.status_code, 404)
        self.store.publish(self.update(metadata), "editor")

    def test_authenticated_bounded_upload_and_wrong_application(self):
        self.assertEqual(self.client.post("/api/v1/admin/app-updates/apks", content=apk_bytes()).status_code, 401)
        self.assertEqual(self.client.get("/api/v1/admin/app-updates").status_code, 401)
        self.assertEqual(self.client.put("/api/v1/admin/app-updates", json={}).status_code, 401)
        for content in (b"not-an-apk", apk_bytes(package="other.application")):
            self.assertEqual(self.client.post("/api/v1/admin/app-updates/apks", content=content, headers=self.headers).status_code, 422)
        self.assertEqual(self.client.post("/api/v1/admin/app-updates/apks", content=b"x"*(1024*1024+1), headers=self.headers).status_code, 413)
        self.assertFalse(list(self.root.glob("*.upload")))

    def test_reupload_repairs_damaged_immutable_blob(self):
        binary = apk_bytes()
        metadata = self.upload(binary)
        path = self.root / "apks" / (metadata["sha256"] + ".apk")
        path.write_bytes(b"bad")
        self.upload(binary)
        self.assertEqual(path.read_bytes(), binary)
        self.store.publish(self.update(metadata), "editor")

    def test_concurrent_publish_only_one_succeeds_and_retains_old_downloads(self):
        old = self.upload()
        new = self.upload(apk_bytes(code=24, name="1.8.1"))
        first, second = self.update(old), self.update(new)
        def publish(request):
            try:
                AppReleaseStore(self.settings).publish(request, "editor")
                return 200
            except HTTPException as error:
                return error.status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertEqual(sorted(pool.map(publish, [first, second])), [200, 409])
        self.store.publish(self.update(old), "editor")
        self.store.publish(self.update(new), "editor")
        self.assertTrue(self.store.download(old["sha256"]).path.is_file())


if __name__ == "__main__":
    unittest.main()
