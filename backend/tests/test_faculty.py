import os
import unittest
from unittest.mock import patch

import test_library
from fastapi.testclient import TestClient

from radar_backend.api import create_app
from radar_backend.import_faculty import summaries
from radar_backend.storage import FacultySummary, Notification

PREFIX = "/api/v1/mobile"


class LedgerTests(unittest.TestCase):
    def test_fixed_hours_primary_department_and_shared_credit(self):
        data = {
            "people": [{"key": key, "name": key, "unresolved": key == "pending"}
                       for key in ("A", "B", "pending")],
            "major_roster": {"people": {}, "majors": {}}, "finance_view": {"vertical_basis": "project"},
            "primary_departments": {"people": {"A": {"department": "院系"}}}, "portraits": {},
            "records": [
                dict(k="A", m="graduate_hours", n=500, y=None),
                dict(k="A", m="undergrad", n=None, y=2025),
                dict(k="A", m="receipt", n=42, y=2025, kind="vertical"),
                dict(k="A", m="contract", n=30, y=2021), dict(k="A", m="project", n=20, y=2026),
                dict(k="pending", m="contract", n=100, y=2021),
            ],
            "collaborations": [dict(contributors=["A", "B"], y=2025, n=123)],
        }
        a, b = summaries(data)
        self.assertEqual(a.department, "院系")
        self.assertEqual(a.periods["all"]["total_contract"], 50)
        self.assertEqual(a.periods["2021-2025"], dict(h_contract=30, total_contract=30, graduate_hours=500,
                                                    v_receipt=42, total_receipt=42))
        self.assertEqual(a.periods["2026"], dict(v_contract=20, total_contract=20, graduate_hours=500))
        self.assertEqual(b.periods, {"all": {}, "2021-2025": {}})


@unittest.skipUnless(os.environ.get("RADAR_TEST_DATABASE_URL"), "requires isolated PostgreSQL")
class FacultyTests(unittest.TestCase):
    setUp = test_library.LibraryTests.setUp
    tearDown = test_library.LibraryTests.tearDown

    def login(self, client, name, user_id):
        identity = {"name": name, "user_id": user_id, "department": "测试"}
        with patch("radar_backend.campus_auth.school_identity", return_value=identity):
            response = client.post(PREFIX + "/auth/school", json={"portal_token": "fixture.school.signature"})
        data = response.json()["data"]
        client.headers["Authorization"] = "Bearer " + data["access_token"]
        return data["capabilities"]["faculty"]

    def test_display_name_changes_apply_without_relogin(self):
        settings = self.settings.model_copy(update={"campus_login_enabled": True, "faculty_viewers": ["示例甲"]})
        path = PREFIX + "/faculty/overview"
        with TestClient(create_app(settings, self.db), base_url="https://testserver") as client:
            self.assertFalse(self.login(client, "测试教师", "cpu:sample"))
            client.post(PREFIX + "/me/profile", json={"nickname": " 示例甲 "}).raise_for_status()
            self.assertEqual(client.post(path, json={}).status_code, 200)
            self.assertTrue(self.login(client, "测试教师", "cpu:sample"))
            client.post(PREFIX + "/me/profile", json={"nickname": "示例甲老师"}).raise_for_status()
            self.assertEqual(client.post(path, json={}).status_code, 403)
            self.assertTrue(self.login(client, "示例甲", "cpu:another"))
            client.post(PREFIX + "/me/profile", json={"nickname": "其他昵称"}).raise_for_status()
            self.assertEqual(client.post(path, json={}).status_code, 403)

    def test_radar_percentiles_use_other_recorded_teachers_in_scope(self):
        settings = self.settings.model_copy(update={"campus_login_enabled": True, "faculty_viewers": ["授权甲"]})
        with self.db.session.begin() as session:
            people = []
            for i, score in enumerate([0, 4, 4, 1000, None, 1, 2]):
                values = {} if score is None else {"achievement": score * 100_000_000}
                if i == 1:
                    values["undergrad"] = 300_000_000
                person = FacultySummary(name=f"教师{i}", department="其他" if i == 6 else "院部",
                                        majors=["乙" if i == 5 else "甲"],
                                        periods={"all": values, "2026": {"achievement": i * 100_000_000}})
                session.add(person)
                people.append(person)
            session.flush()
            ids = [person.id for person in people]
        with TestClient(create_app(settings, self.db), base_url="https://testserver") as client:
            self.assertTrue(self.login(client, "授权甲", "cpu:allowed"))
            query = dict(department="院部", major="甲", search="教师4", page=2, metric="undergrad")

            def selected(a, b):
                body = dict(query, selected=[ids[a], ids[b]])
                data = client.post(PREFIX + "/faculty/overview", json=body).json()["data"]
                self.assertEqual(data["items"], [])
                return data["selected"]

            first, tied = selected(1, 2)
            self.assertEqual(first["values"], {"achievement": 4, "undergrad": 3})
            self.assertEqual(first["percentiles"], {"achievement": 33.33})
            self.assertEqual(tied["percentiles"], first["percentiles"])
            self.assertEqual(first["radar_scores"], {"achievement": 50})
            self.assertEqual(tied["radar_scores"], first["radar_scores"])
            zero, top = selected(0, 3)
            self.assertEqual(zero["radar_scores"], {"achievement": 0})
            self.assertEqual(top["radar_scores"], {"achievement": 100})
            self.assertEqual(selected(4, 1)[0]["radar_scores"], {})
            self.assertEqual(zero["percentiles"], {"achievement": 0})
            self.assertEqual(top["percentiles"], {"achievement": 100})
            self.assertEqual(selected(4, 1)[0]["percentiles"], {})
            query["period"] = "2026"
            self.assertEqual(selected(1, 2)[0]["percentiles"], {"achievement": 25})

    def test_radar_interpolates_each_side_of_median(self):
        settings = self.settings.model_copy(update={"campus_login_enabled": True, "faculty_viewers": ["授权甲"]})
        with self.db.session.begin() as session:
            for i, score in enumerate([0, 2, 10, 19, 100]):
                values = dict(achievement=score, undergrad=10, other=0, total_contract=[0, 0, 0, 1, 10][i])
                session.add(FacultySummary(name=f"教师{i}", department="院部", majors=[],
                                           periods={"all": values}, portrait=f"photo{i}"))
        path = PREFIX + "/faculty/overview?portraits=true"
        with TestClient(create_app(settings, self.db), base_url="https://testserver") as client:
            self.assertEqual(client.post(path, json={}).status_code, 401)
            self.assertTrue(self.login(client, "授权甲", "cpu:allowed"))
            rows = client.post(path, json={}).json()["data"]["items"]
            self.assertEqual([r["portrait"] for r in rows], ["photo4", "photo3", "photo2", "photo1", "photo0"])
            query = dict(selected=[rows[3]["id"], rows[1]["id"]], search="教师2")
            data = client.post(path, json=query).json()["data"]
            self.assertEqual([r["portrait"] for r in data["items"]], ["photo2"])
            low, high = data["selected"]
            self.assertEqual(low["portrait"], "photo1")
            self.assertEqual(low["radar_scores"], dict(achievement=19, undergrad=50, other=0, total_contract=0))
            self.assertEqual(high["radar_scores"], dict(achievement=67, undergrad=50, other=0, total_contract=67))

    def test_ranking_reuses_period_but_detects_roster_replacement(self):
        from sqlalchemy import delete, event

        settings = self.settings.model_copy(update={"campus_login_enabled": True, "faculty_viewers": ["甲"]})
        path = PREFIX + "/faculty/overview"
        reads = []
        def count(conn, cursor, statement, *args):
            if "faculty_summaries.periods" in statement.lower():
                reads.append(statement)
        def replace(name):
            with self.db.session.begin() as session:
                session.execute(delete(FacultySummary))
                session.add(FacultySummary(name=name, department="院部", majors=[], periods={"all":{"achievement":1}}))
        replace("原教师")
        with TestClient(create_app(settings, self.db), base_url="https://testserver") as client:
            self.login(client, "甲", "cpu:faculty")
            event.listen(self.db.engine, "before_cursor_execute", count)
            try:
                for query in [{}, {"search":"原"}, {"page":2}]:
                    client.post(path, json=query).raise_for_status()
                self.assertEqual(len(reads), 1)
                replace("新教师")
                self.assertEqual(client.post(path, json={}).json()["data"]["items"][0]["name"], "新教师")
                self.assertEqual(len(reads), 2)
            finally:
                event.remove(self.db.engine, "before_cursor_execute", count)

    def test_campus_permission_pagination_and_minimal_response(self):
        viewers = ["授权甲", "授权乙", "授权丙"]
        settings = self.settings.model_copy(update={"campus_login_enabled": True, "faculty_viewers": viewers})
        with self.db.session.begin() as session:
            for i in range(22):
                session.add(FacultySummary(name=f"教师{i:02}", department="测试学院", majors=["药理学"],
                                           periods={"all": {"achievement": i * 100_000_000}}, portrait="photo"))
        path = PREFIX + "/faculty/overview"
        with TestClient(create_app(settings, self.db), base_url="https://testserver") as client:
            self.assertEqual(client.post(path, json={}).status_code, 401)
            self.assertFalse(self.login(client, "普通用户", "cpu:test"))
            self.assertEqual(client.post(path, json={}).status_code, 403)
            self.assertEqual(client.post(path, json={"name": viewers[0]}).status_code, 422)
            for name in viewers:
                self.assertTrue(self.login(client, name, "cpu:allowed"))
                response = client.post(path, json={})
                self.assertIn("no-store", response.headers["cache-control"])
                data = response.json()["data"]
                self.assertEqual(data["count"], 22)
                self.assertEqual(len(data["items"]), 20)
                self.assertNotIn("portrait", data["items"][0])
                self.assertEqual(data["totals"]["achievement"], 231)
                self.assertEqual(data["maxima"]["achievement"], 21)
            key = data["items"][0]["id"]
            overlap = client.post(path, json={"selected": [key]}).json()["data"]
            self.assertEqual(overlap["selected"][0]["rank"], 1)
            self.assertEqual(overlap["selected"][0]["values"], {"achievement": 21})
            self.assertEqual(overlap["items"], data["items"])
            self.assertEqual(overlap["selected"][0]["portrait"], "photo")
            result = client.post(path, json={"selected": [key], "search": "教师01"}).json()["data"]
            self.assertEqual(result["selected"][0]["portrait"], "photo")
            self.assertEqual(result["items"][0]["rank"], 21)
            self.assertEqual(result["matches"], 1)
            self.assertEqual(client.post(path, json={"period": "2026"}).json()["data"]["count"], 0)
            self.assertEqual(client.post(path, json={"department": "其他"}).json()["data"]["count"], 0)
            page = client.post(path, json={"page": 2, "selected": [key]}).json()["data"]
            self.assertEqual([item["rank"] for item in page["items"]], [21, 22])
            self.assertEqual(page["matches"], 22)
            self.assertEqual(page["totals"], data["totals"])
            self.assertEqual(page["selected"], overlap["selected"])

    def test_dismiss_one_notification_only_for_its_recipient(self):
        settings = self.settings.model_copy(update={"campus_login_enabled": True})
        with self.db.session.begin() as session:
            notices = [Notification(user_id="cpu:" + key, title="提醒", summary="", kind="calendar_due",
                                    event_key="one") for key in ["a", "b"]]
            session.add_all(notices)
            session.add(Notification(user_id="cpu:a", title="不可见", summary="", kind="correction",
                                     event_key="unlinked"))
        path = PREFIX + "/notifications"
        dismiss = path + "/" + notices[0].id + "/dismiss"
        with TestClient(create_app(settings, self.db), base_url="https://testserver") as client:
            self.login(client, "乙", "cpu:b")
            self.assertEqual(client.post(dismiss, json={}).status_code, 404)
            batch = path + "/dismiss"
            self.assertEqual(client.post(batch, json={"notice_ids": []}).status_code, 422)
            self.assertEqual(client.post(batch, json={"notice_ids": [notices[0].id]}).status_code, 200)
            self.login(client, "甲", "cpu:a")
            listed = client.get(path).json()
            self.assertEqual(listed["total"], 1)
            self.assertTrue(listed["data"]["can_dismiss"])
            self.assertEqual(client.get(PREFIX + "/feed").json()["data"]["unread_notices"], 1)
            self.assertEqual(client.post(dismiss, json={}).status_code, 200)
            self.assertEqual(client.post(dismiss, json={}).status_code, 200)
            self.login(client, "甲", "cpu:a")
            self.assertEqual(client.get(path).json()["total"], 0)
            self.assertEqual(client.get(path + "?unread_only=true").json()["total"], 0)
            self.assertEqual(client.get(PREFIX + "/feed").json()["data"]["unread_notices"], 0)
            self.login(client, "乙", "cpu:b")
            self.assertEqual(client.get(path).json()["total"], 1)
            self.assertEqual(client.post(batch, json={"notice_ids": [n.id for n in notices]}).status_code, 200)
            self.assertEqual(client.get(path).json()["total"], 0)
