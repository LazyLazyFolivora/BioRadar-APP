import asyncio
import os
import unittest
from unittest.mock import patch

import httpx
from fastapi.testclient import TestClient

from radar_backend.api import create_app
from radar_backend.campus_auth import school_identity
import test_library


class SchoolIdentityTests(unittest.TestCase):
    def test_provider_identity_is_taken_only_from_verified_cookie_response(self):
        def provider(request):
            self.assertEqual(request.url.host, "i.cpu.edu.cn")
            self.assertEqual(request.headers["Cookie"], "_sop_session_=header.payload.signature")
            self.assertEqual(request.url.params["callback"], "cpubrain")
            return httpx.Response(200, text=(
                'cpubrain({"result":1,"data":{"loginName":"123456",'
                '"userName":"校园用户","userDept":"实验室"}});'
            ))

        client = httpx.AsyncClient(transport=httpx.MockTransport(provider))
        with patch("radar_backend.campus_auth.httpx.AsyncClient", return_value=client):
            identity = asyncio.run(school_identity("header.payload.signature"))
        self.assertEqual(identity, {"user_id": "cpu:123456", "name": "校园用户", "department": "实验室"})


@unittest.skipUnless(os.environ.get("RADAR_TEST_DATABASE_URL"), "requires isolated PostgreSQL")
class CampusSessionTests(unittest.TestCase):
    setUp = test_library.LibraryTests.setUp
    tearDown = test_library.LibraryTests.tearDown

    def test_disabled_campus_does_not_contact_school(self):
        settings = self.settings.model_copy(update={"campus_login_enabled": False})
        with TestClient(create_app(settings, self.db), base_url="https://testserver") as client:
            with patch("radar_backend.campus_auth.school_identity") as school:
                response = client.post("/api/v1/mobile/auth/school",
                                       json={"portal_token": "fixture.school.signature"})
                self.assertEqual(response.status_code, 503)
                school.assert_not_called()

    def test_exchange_refresh_logout_and_tls_boundary(self):
        settings = self.settings.model_copy(update={"campus_login_enabled": True})
        app = create_app(settings, self.db)
        prefix = "/api/v1/mobile"
        identity = {"user_id": "cpu:123456", "name": "校园用户", "department": "实验室"}
        request = {"portal_token": "fixture.school.signature"}
        client = TestClient(app, base_url="https://testserver")
        with patch("radar_backend.campus_auth.school_identity", return_value=identity) as school:
            self.assertEqual(TestClient(app).post(prefix + "/auth/school", json=request).status_code, 400)
            self.assertEqual(client.post(prefix + "/auth/school", json={**request, "user_id": "admin"}).status_code, 422)
            response = client.post(prefix + "/auth/school", json=request)
            school.assert_awaited_once_with(request["portal_token"])
        self.assertEqual(response.status_code, 200, response.text)
        self.assertEqual(response.headers["cache-control"], "no-store")
        first = response.json()["data"]
        def bearer(data):
            return {"Authorization": "Bearer " + data["access_token"]}
        self.assertEqual(client.get(prefix + "/me", headers=bearer(first)).json()["data"], identity)
        self.assertEqual(client.get(prefix + "/search?q=ADC", headers=bearer(first)).status_code, 200)
        with patch("radar_backend.campus_auth.school_identity", return_value=identity):
            other = client.post(prefix + "/auth/school", json=request).json()["data"]
        devices = client.get(prefix + "/me/devices", headers=bearer(first)).json()["data"]["items"]
        self.assertEqual(len(devices), 2)
        for device in devices:
            code = client.post(prefix + "/me/devices/" + device["id"] + "/revoke", headers=bearer(first)).status_code
            self.assertEqual(code, 403 if device["current"] else 200)
        self.assertEqual(client.get(prefix + "/me", headers=bearer(other)).status_code, 401)
        refresh = {"refresh_token": first["refresh_token"]}
        response = client.post(prefix + "/auth/refresh", json=refresh)
        self.assertEqual(response.status_code, 200)
        second = response.json()["data"]
        self.assertNotEqual(second["refresh_token"], first["refresh_token"])
        self.assertEqual(client.post(prefix + "/auth/refresh", json=refresh).status_code, 401)
        self.assertEqual(client.get(prefix + "/me", headers=bearer(first)).status_code, 401)
        self.assertEqual(client.get(prefix + "/me", headers=bearer(second)).status_code, 200)
        self.assertEqual(client.post(prefix + "/auth/logout",
            json={"refresh_token": second["refresh_token"]}).status_code, 200)
        self.assertEqual(client.get(prefix + "/me", headers=bearer(second)).status_code, 401)
