import importlib.util
import json
import os
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from threading import RLock
from types import SimpleNamespace
from unittest.mock import patch
from uuid import uuid4
from zipfile import ZipFile

from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient
from pydantic import ValidationError
from redis.exceptions import ConnectionError

from radar_backend.admin import AdminAuth, make_admin_router
from radar_backend.config import ROOT, Settings
from radar_backend.dashboard import DashboardPublication, DashboardStore, DashboardUpdate, dashboard_router


class MemoryRedis:
    def __init__(self):
        self.values = {}
        self.mutex = RLock()
        self.fail_set = False

    def get(self, key):
        return self.values.get(key)

    def set(self, key, value):
        if self.fail_set:
            raise ConnectionError("test Redis outage")
        self.values[key] = value

    def lock(self, *args, **kwargs):
        return self.mutex

    def close(self):
        pass


def update(store, title="新的年度主题"):
    document = store.inspect()
    publication = deepcopy(document["publication"])
    publication["boards"][0]["title"] = title
    return DashboardUpdate(expected_revision=document["revision"], publication=publication)



class DashboardTests(unittest.TestCase):
    def setUp(self):
        temporary = tempfile.TemporaryDirectory()
        self.addCleanup(temporary.cleanup)
        self.directory = Path(temporary.name)
        settings = Settings(_env_file=None, auth_secret="dashboard-test-" + "x" * 40,
                            dashboard_store_dir=self.directory, redis_cache_url="")
        self.store = DashboardStore(settings)
        self.store.client = MemoryRedis()

    def test_public_reads_redis_without_reopening_configuration(self):
        store = self.store
        store.warm()
        with patch.object(store, "document", side_effect=AssertionError("Must not reread file")):
            data, etag = store.read()
            assert json.loads(data)["data"]["boards"][0]["total"] == 247
            assert store.read() == (data, etag)


    def test_publish_restart_eviction_and_conflicting_editor(self):
        store = self.store
        original = store.inspect()
        change = update(store)
        result = store.publish(change, "operator")
        assert result["cache"]["status"] == "ready"
        assert result["updated_by"] == "operator"
        assert json.loads(store.read()[0])["data"]["boards"][0]["title"] == "新的年度主题"
        assert (store.published.parent / "history" / (original["revision"] + ".json")).exists()
        with self.assertRaises(HTTPException) as error:
            store.publish(change, "other")
        assert error.exception.status_code == 409
        store.client.values.clear()
        store.content = None
        assert json.loads(store.read()[0])["data"]["boards"][0]["title"] == "新的年度主题"
        restored = DashboardStore(Settings(_env_file=None, auth_secret="x"*40, dashboard_store_dir=store.published.parent))
        assert restored.inspect()["revision"] == result["revision"]


    def test_redis_write_failure_is_visible_and_recoverable(self):
        store = self.store
        store.warm()
        change = update(store)
        store.client.fail_set = True
        result = store.publish(change, "operator")
        assert result["cache"]["status"] == "pending"
        assert store.dirty
        store.client.fail_set = False
        assert json.loads(store.read()[0])["data"]["boards"][0]["title"] == "新的年度主题"
        assert not store.dirty


    def test_concurrent_publish_allows_only_one_revision(self):
        store = self.store
        request = update(store)
        def publish(_):
            try:
                store.publish(request, "editor")
                return 200
            except HTTPException as error:
                return error.status_code
        with ThreadPoolExecutor(max_workers=2) as pool:
            assert sorted(pool.map(publish, range(2))) == [200, 409]


    def test_public_endpoint_etag_and_unavailable(self):
        store = self.store
        app = FastAPI()
        settings = Settings(_env_file=None, auth_secret="x"*40)
        app.include_router(dashboard_router(settings, store))
        with TestClient(app) as client:
            response = client.get("/api/v1/mobile/radar/dashboard")
            assert response.status_code == 200
            assert len(response.json()["data"]["boards"]) == 4
            assert client.get("/api/v1/mobile/radar/dashboard", headers={"If-None-Match": response.headers["etag"]}).status_code == 304
            with patch.object(store, "read", side_effect=ConnectionError("secret should never escape")):
                failure = client.get("/api/v1/mobile/radar/dashboard")
                assert failure.status_code == 503 and "secret" not in failure.text


    def test_validate_rejects_bad_references_nonfinite_and_incompatible_chart(self):
        store = self.store
        original = store.inspect()["publication"]
        for mutate in [
            lambda p: p["boards"][0]["panels"][0]["series"][0]["values"].append(1),
            lambda p: p["boards"][0]["panels"][0]["drill"][0].append("unknown-id"),
            lambda p: p["boards"][0]["panels"][0].update(kind="donut"),
            lambda p: p["presentation"].update(palette=["url(https://invalid.example)"]),
            lambda p: p["boards"][0]["panels"][0]["series"][0]["values"].__setitem__(0,float("nan")),
        ]:
            invalid = deepcopy(original)
            mutate(invalid)
            with self.assertRaises(ValidationError):
                DashboardPublication.model_validate(invalid)


    def test_admin_permissions_edit_and_validate_without_data_database(self):
        store = self.store
        settings = Settings(_env_file=None, auth_secret="x"*40)
        config = SimpleNamespace(settings=settings)
        def authenticate(_self, authorization):
            if authorization != "Bearer operator-test":
                raise HTTPException(401)
            return SimpleNamespace(username="editor")
        with patch.object(AdminAuth, "authenticate", authenticate):
            app = FastAPI()
            app.include_router(make_admin_router(SimpleNamespace(), config, SimpleNamespace(), store))
            with TestClient(app) as client:
                for method,path in [("GET","/dashboard"),("PUT","/dashboard"),("POST","/dashboard/sync")]:
                    assert client.request(method,"/api/v1/admin"+path).status_code == 401
                headers={"Authorization":"Bearer operator-test"}
                request=update(store).model_dump(mode="json")
                valid=client.post("/api/v1/admin/dashboard/validate",json=request,headers=headers)
                assert valid.status_code == 200
                assert store.inspect()["publication"]["boards"][0]["title"] != "新的年度主题"
                response=client.put("/api/v1/admin/dashboard",json=request,headers=headers)
                assert response.status_code == 200
                assert response.json()["data"]["updated_by"] == "editor"
                assert client.put("/api/v1/admin/dashboard",json=request,headers=headers).status_code == 409


    def test_native_package_includes_data_and_editor(self):
        tmp_path = self.directory
        spec=importlib.util.spec_from_file_location("dashboard_packager",ROOT / "scripts/package-native.py")
        module=importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        code,config=module.package(tmp_path)
        with ZipFile(code) as archive:
            assert "backend/config/dashboard.json" in archive.namelist()
            assert "backend/admin/dashboard.js" in archive.namelist()
            assert not any("var/dashboard" in n for n in archive.namelist())
        with ZipFile(config) as archive:
            assert "config/dashboard.json" in archive.namelist()


    @unittest.skipUnless(os.environ.get("RADAR_TEST_REDIS_URL"), "isolated Redis namespace test requires URL")
    def test_real_redis_shared_workers_and_restart(self):
        tmp_path = self.directory
        settings=Settings(_env_file=None,auth_secret="x"*40,dashboard_store_dir=tmp_path,
                          redis_cache_url=os.environ["RADAR_TEST_REDIS_URL"],redis_namespace="dashboard-test-"+uuid4().hex)
        first,second=DashboardStore(settings),DashboardStore(settings)
        try:
            first.warm()
            change=update(first,"Redis 联调主题")
            first.publish(change,"redis-test")
            with patch.object(second,"document",side_effect=AssertionError("Redis hit cannot load disk")):
                assert json.loads(second.read()[0])["data"]["boards"][0]["title"] == "Redis 联调主题"
            first.client.delete(first.key)
            assert json.loads(second.read()[0])["data"]["boards"][0]["title"] == "Redis 联调主题"
        finally:
            first.client.delete(first.key,first.key+":publish")
            first.close()
            second.close()
