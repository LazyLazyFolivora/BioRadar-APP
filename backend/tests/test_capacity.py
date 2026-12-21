import asyncio
import importlib.util
import json
import os
import tempfile
import threading
import time
import unittest
from concurrent.futures import ThreadPoolExecutor
from unittest.mock import patch
from uuid import uuid4

import sqlalchemy as sa
from alembic.migration import MigrationContext
from alembic.operations import Operations
from fastapi import HTTPException

from radar_backend.config import ROOT, Configuration, Settings
from radar_backend.errors import PipelineError
from radar_backend.jobs import Jobs
from radar_backend.model_admission import ModelAdmission, initial_state, transition
from radar_backend.research_store import TaskStore
from radar_backend.response_cache import ResponseCache
from radar_backend.services import ContentService
from radar_backend.storage import Base, CacheEpoch, Content, ContentRevision, Database, now


def settings(**kwargs):
    return Settings(_env_file=None, auth_secret="capacity-test-" + "x"*40,
                    llm_tokenize_url="", **kwargs)


class SchedulingTests(unittest.TestCase):
    def test_deepseek_versions_share_admission(self):
        with patch("radar_backend.model_admission.Redis.from_url"):
            def key(path):
                return ModelAdmission(settings(llm_base_url=path)).key
            self.assertEqual(key("https://api.deepseek.com"), key("https://api.deepseek.com/v1/"))
            self.assertNotEqual(key("https://api.deepseek.com"), key("https://model.test/v1"))

    def test_sustained_backlog_expands_to_32_and_stops_there(self):
        s = settings()
        state = initial_state(s, 100)
        ticket = 0
        for window in range(10):
            stamp = 101 + window * 31
            for item in state["active"].values():
                item["touched"] = stamp
            while len(state["active"]) < state["limit"]:
                ticket += 1
                transition(state, "acquire", str(ticket), "A", "brief", stamp, s)
            state.update(completed=10, errors=0, duration=100)
            ticket += 1
            transition(state, "acquire", str(ticket), "A", "brief", stamp + 30, s)
            self.assertLessEqual(state["limit"], 32)
            self.assertLessEqual(len(state["active"]), 32)
        self.assertEqual(state["limit"], 32)

    def test_cancellation_after_acquire_commit_reclaims_unused_permit(self):
        s = settings()
        state = initial_state(s, 100)
        committed, allow_return = threading.Event(), threading.Event()
        gate = ModelAdmission.__new__(ModelAdmission)
        gate.settings = s
        def step(action, ticket, owner, kind, **kwargs):
            result = transition(state, action, ticket, owner, kind, 101, s, **kwargs)
            if action == "acquire":
                committed.set()
                allow_return.wait(3)
            return result
        gate.step = step
        async def exercise():
            async def request():
                async with gate.permit():
                    self.fail("Cancelled acquisition must not reach HTTP")
            task = asyncio.create_task(request())
            self.assertTrue(await asyncio.to_thread(committed.wait, 3))
            task.cancel()
            allow_return.set()
            with self.assertRaises(asyncio.CancelledError):
                await task
        asyncio.run(exercise())
        self.assertEqual(state["active"], {})
        self.assertEqual(state["waiting"], {})

    def test_capacity_command_uses_effective_admin_connection(self):
        from radar_backend.capacity import effective_settings
        with patch("radar_backend.capacity.Database") as database, patch("radar_backend.capacity.Configuration") as configuration:
            expected = settings(llm_base_url="http://admin-model/v1")
            configuration.return_value.effective.return_value.settings = expected
            self.assertIs(effective_settings(settings(llm_base_url="http://env-model/v1")), expected)
            configuration.return_value.effective.assert_called_once_with(database.from_settings.return_value)
            database.from_settings.return_value.close.assert_called_once()

    def test_new_user_gets_next_opportunity_and_classes_borrow(self):
        s = settings(model_concurrency_initial=2, model_concurrency_max=2)
        state = initial_state(s, 100)
        self.assertTrue(transition(state, "acquire", "a1", "A", "topic", 101, s))
        self.assertTrue(transition(state, "acquire", "a2", "A", "topic", 101, s))
        self.assertFalse(transition(state, "acquire", "a3", "A", "topic", 102, s))
        self.assertFalse(transition(state, "acquire", "b1", "B", "brief", 102, s))
        transition(state, "release", "a1", "A", "topic", 103, s)
        self.assertFalse(transition(state, "acquire", "a3", "A", "topic", 104, s))
        self.assertTrue(transition(state, "acquire", "b1", "B", "brief", 104, s))
        self.assertEqual(len(state["active"]), 2)

    def test_stale_remote_call_reserves_one_slot_without_blocking_other_capacity(self):
        s = settings(model_concurrency_initial=2, model_concurrency_max=2)
        state = initial_state(s, 100)
        transition(state, "acquire", "a", "A", "topic", 100, s)
        self.assertTrue(transition(state, "acquire", "b", "B", "brief", 300, s))
        self.assertFalse(transition(state, "acquire", "c", "C", "brief", 301, s))
        self.assertIn("a", state["active"])
        transition(state, "release", "b", "B", "brief", 302, s)
        self.assertTrue(transition(state, "acquire", "c", "C", "brief", 303, s))
        self.assertEqual(set(state["active"]), {"a", "c"})

    def test_transport_timeout_keeps_permit_while_next_call_can_complete(self):
        import httpx
        s = settings(model_concurrency_initial=2, model_concurrency_max=2)
        state = initial_state(s, 100)
        gate = ModelAdmission.__new__(ModelAdmission)
        gate.settings = s
        gate.step = lambda action, ticket, owner, kind, **kw: transition(
            state, action, ticket, owner, kind, 300, s, **kw)
        async def exercise():
            with self.assertRaises(httpx.ReadTimeout):
                async with gate.permit():
                    raise httpx.ReadTimeout('remote inference may still be running')
            self.assertEqual(len(state['active']), 1)
            for item in state['active'].values():
                item['touched'] = 100
            async with gate.permit():
                self.assertEqual(len(state['active']), 2)
            self.assertEqual(len(state['active']), 1)
        asyncio.run(exercise())

    def test_lowered_limit_cannot_deadlock_behind_a_reserved_stale_slot(self):
        s = settings(model_concurrency_initial=2, model_concurrency_max=3)
        for lower_during_adjustment in (False, True):
            with self.subTest(adjustment=lower_during_adjustment):
                state = initial_state(s, 100)
                transition(state, "acquire", "lost", "A", "topic", 100, s)
                if lower_during_adjustment:
                    state.update(completed=1, errors=1, duration=10)
                else:
                    state["limit"] = 1
                self.assertTrue(transition(state, "acquire", "live", "B", "brief", 300, s))
                self.assertEqual(state["limit"], 2)
                self.assertIn("lost", state["active"])
                self.assertFalse(transition(state, "acquire", "queued", "C", "brief", 301, s))
                transition(state, "release", "live", "B", "brief", 302, s)
                self.assertTrue(transition(state, "acquire", "queued", "C", "brief", 303, s))

    def test_fresh_call_still_obeys_lowered_limit(self):
        s = settings(model_concurrency_initial=2, model_concurrency_max=3)
        state = initial_state(s, 100)
        transition(state, "acquire", "live", "A", "topic", 100, s)
        state["limit"] = 1
        self.assertFalse(transition(state, "acquire", "next", "B", "brief", 101, s))
        self.assertEqual(state["limit"], 1)

    def test_all_stale_slots_remain_reserved_during_repeated_admission(self):
        s = settings(model_concurrency_initial=2, model_concurrency_max=2)
        state = initial_state(s, 100)
        for ticket in ('a', 'b'):
            self.assertTrue(transition(state, 'acquire', ticket, ticket, 'topic', 100, s))
        before = json.loads(json.dumps(state['active']))
        for stamp in (300, 600, 900):
            self.assertFalse(transition(state, 'acquire', 'new', 'C', 'brief', stamp, s))
            self.assertEqual(state['active'], before)

    def test_adaptive_capacity_never_exceeds_max_and_backs_off_on_errors(self):
        s = settings(model_concurrency_initial=20, model_concurrency_max=32)
        state = initial_state(s, 100)
        for i in range(20):
            transition(state, "acquire", str(i), "A", "topic", 101, s)
        state.update(completed=10, duration=100, errors=0)
        transition(state, "acquire", "extra", "B", "brief", 131, s)
        self.assertEqual(state["limit"], 22)
        for item in state["active"].values():
            item["touched"] = 161
        state.update(completed=10, duration=200, errors=3)
        transition(state, "acquire", "next", "C", "brief", 162, s)
        self.assertEqual(state["limit"], 20)

    def test_materials_and_checkpoints_survive_new_store_instances(self):
        with tempfile.TemporaryDirectory() as root:
            store = TaskStore(root, "job", {"owner": "A"})
            items = store.materials()
            items["evidence"] = ("source", "x"*100000+"tail")
            self.assertEqual(items["evidence"][1][-4:], "tail")
            self.assertEqual(items.catalog()[0]["total_chars"], 100004)
            self.assertEqual(items.index["evidence"], ("source", 100004))
            store.write("evidence", {"facts": ["complete"]})
            self.assertEqual(TaskStore(root, "job", {"owner": "A"}).read("evidence"), {"facts": ["complete"]})
            self.assertIsNone(TaskStore(root, "job", {"owner": "B"}).read("evidence"))


@unittest.skipUnless(os.environ.get("RADAR_TEST_REDIS_URL"), "requires isolated Redis test URL")
class RedisTests(unittest.TestCase):
    def setUp(self):
        self.settings = settings(redis_coordination_url=os.environ["RADAR_TEST_REDIS_URL"],
                                 redis_namespace="test"+uuid4().hex,
                                 model_concurrency_initial=3, model_concurrency_max=3)
        self.gate = ModelAdmission(self.settings)
        self.gate.initialize()

    def tearDown(self):
        self.gate.client.delete(self.gate.key)
        self.gate.client.close()

    def test_concurrent_workers_share_exact_capacity(self):
        def acquire(i):
            return self.gate.step("acquire", str(i), str(i), "brief")
        with ThreadPoolExecutor(max_workers=8) as pool:
            results = list(pool.map(acquire, range(8)))
        self.assertEqual(sum(results), 3)
        state = json.loads(self.gate.client.get(self.gate.key))
        self.assertEqual(len(state["active"]), 3)

    def test_64_calls_across_clients_fill_32_slots_then_drain(self):
        self.settings = self.settings.model_copy(update={"model_concurrency_initial": 32, "model_concurrency_max": 32})
        self.gate.settings = self.settings
        self.gate.initialize(reset=True)
        async def exercise():
            full, release = asyncio.Event(), asyncio.Event()
            active, peak, completed = 0, 0, 0
            async def request():
                nonlocal active, peak, completed
                gate = ModelAdmission(self.settings)
                try:
                    async with gate.permit():
                        active += 1
                        peak = max(peak, active)
                        if active == 32:
                            full.set()
                        await release.wait()
                        await asyncio.sleep(0.01)
                        active -= 1
                    completed += 1
                finally:
                    gate.client.close()
            tasks = [asyncio.create_task(request()) for _ in range(64)]
            try:
                await asyncio.wait_for(full.wait(), 30)
                self.assertEqual(peak, 32)
                release.set()
                await asyncio.wait_for(asyncio.gather(*tasks), 30)
                self.assertEqual(completed, 64)
                self.assertEqual(peak, 32)
            finally:
                for task in tasks:
                    task.cancel()
                await asyncio.gather(*tasks, return_exceptions=True)
        asyncio.run(exercise())
        state = json.loads(self.gate.client.get(self.gate.key))
        self.assertEqual(state["active"], {})
        self.assertEqual(state["waiting"], {})

    def test_diagnostic_is_read_only_and_reports_missing_state(self):
        from radar_backend.capacity import inspect_capacity
        before = self.gate.client.get(self.gate.key)
        result = inspect_capacity(self.settings)
        self.assertTrue(result["ready"])
        self.assertEqual(self.gate.client.get(self.gate.key), before)
        self.gate.client.delete(self.gate.key)
        result = inspect_capacity(self.settings)
        self.assertFalse(result["ready"])
        self.assertEqual(result["coordination"]["status"], "uninitialized")
        self.assertIsNone(self.gate.client.get(self.gate.key))

    def test_lost_coordination_never_reinitializes_during_acquire(self):
        self.gate.client.delete(self.gate.key)
        with self.assertRaisesRegex(PipelineError, "状态丢失"):
            self.gate.step("acquire", "id", "user", "topic")
        self.assertIsNone(self.gate.client.get(self.gate.key))

    def test_cache_reuses_responses_and_limits_payload_size(self):
        cache = ResponseCache(os.environ["RADAR_TEST_REDIS_URL"], self.settings.redis_namespace, 1024, 2)
        calls = []
        def load():
            calls.append(1)
            return {"body": "article"}
        self.assertEqual(cache.remember(["article", 1], 10, load), {"body": "article"})
        self.assertEqual(cache.remember(["article", 1], 10, load), {"body": "article"})
        self.assertEqual(len(calls), 1)
        cache.remember(["article", 2], 10, load)
        self.assertEqual(len(calls), 2)
        cache.put(cache.key(["large"]), {"body": "x"*2000}, 10)
        self.assertIsNone(cache.get(cache.key(["large"])))
        for key in cache.client.scan_iter(match=cache.prefix+"*"):
            cache.client.delete(key)
        cache.client.close()

    def test_simultaneous_cache_misses_share_one_loader(self):
        cache = ResponseCache(os.environ["RADAR_TEST_REDIS_URL"], self.settings.redis_namespace, 1024, 2)
        calls = []
        def load():
            calls.append(1)
            time.sleep(0.15)
            return {"body": "one load"}
        with ThreadPoolExecutor(max_workers=8) as pool:
            values = list(pool.map(lambda _: cache.remember(["shared"], 10, load), range(8)))
        self.assertEqual(len(calls), 1)
        self.assertTrue(all(value == {"body": "one load"} for value in values))
        for key in cache.client.scan_iter(match=cache.prefix+"*"):
            cache.client.delete(key)
        cache.client.close()


@unittest.skipUnless(os.environ.get("RADAR_TEST_DATABASE_URL"), "requires isolated PostgreSQL test URL")
class PostgresCapacityTests(unittest.TestCase):
    def setUp(self):
        self.admin = sa.create_engine(os.environ["RADAR_TEST_DATABASE_URL"])
        self.schema = "capacity_"+uuid4().hex
        with self.admin.begin() as connection:
            connection.execute(sa.schema.CreateSchema(self.schema))
        url = sa.engine.make_url(os.environ["RADAR_TEST_DATABASE_URL"])
        url = url.update_query_dict({"options": "-csearch_path="+self.schema})
        self.settings = settings(database_url=url.render_as_string(hide_password=False),
                                 redis_cache_url=os.environ.get("RADAR_TEST_REDIS_URL", ""),
                                 redis_namespace="test"+uuid4().hex)
        self.db = Database.from_settings(self.settings)
        tables = [t for t in Base.metadata.sorted_tables if t.name not in {"scheduler_users", "cache_epoch", "notification_outbox"}]
        Base.metadata.create_all(self.db.engine, tables=tables)
        spec = importlib.util.spec_from_file_location("capacity_migration", ROOT/"migrations/versions/e83f190ac252_fair_scheduler.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        with self.db.engine.begin() as connection:
            module.op = Operations(MigrationContext.configure(connection))
            module.upgrade()
        self.config = Configuration(self.settings)
        self.config.policy.max_pending_per_user = 100
        self.jobs = Jobs(self.db, self.config)

    def tearDown(self):
        self.db.close()
        with self.admin.begin() as connection:
            connection.execute(sa.schema.DropSchema(self.schema, cascade=True))
        self.admin.dispose()

    def test_later_user_gets_next_turn_before_first_users_backlog(self):
        for i in range(100):
            self.jobs.submit(kind="brief", owner="A", prompt="研究", scope={}, key=str(i))
        first = self.jobs.claim()
        self.assertEqual(first.owner_user_id, "A")
        self.jobs.submit(kind="brief", owner="B", prompt="研究", scope={}, key="B")
        self.assertEqual(self.jobs.claim().owner_user_id, "B")
        with ThreadPoolExecutor(max_workers=4) as pool:
            claimed = list(pool.map(lambda _: self.jobs.claim(), range(4)))
        self.assertEqual(len({j.id for j in claimed}), 4)

    def test_notification_outbox_batches_and_deduplicates(self):
        from radar_backend.documents import dispatch_notifications, notify_publication
        from radar_backend.storage import Notification, NotificationOutbox, Topic, TopicSubscription
        self.assertFalse(dispatch_notifications(self.db))
        with self.db.session.begin() as session:
            topic = Topic(source="platform", title="Research", prompt="Research")
            session.add(topic)
            session.flush()
            content = Content(kind="topic_report", source="platform", topic_id=topic.id,
                              requested_at=now(), published_at=now(), status="published", dedupe_key="outbox")
            session.add(content)
            session.flush()
            for owner in ("A", "B", "C"):
                session.add(TopicSubscription(user_id=owner, topic_id=topic.id))
            notify_publication(session, content)
            notify_publication(session, content)
        self.assertTrue(dispatch_notifications(self.db, 2))
        with self.db.session() as session:
            self.assertEqual(session.scalar(sa.select(sa.func.count()).select_from(Notification)), 2)
            self.assertFalse(session.scalar(sa.select(NotificationOutbox.done)))
        self.assertTrue(dispatch_notifications(self.db, 2))
        self.assertFalse(dispatch_notifications(self.db, 2))
        with self.db.session() as session:
            self.assertEqual(session.scalar(sa.select(sa.func.count()).select_from(Notification)), 3)

    def test_subscription_delivery_does_not_repeat_queries_per_recipient(self):
        from radar_backend.documents import dispatch_notifications, notify_publication
        from radar_backend.storage import DocumentChange, DocumentReceipt, Notification, Topic, TopicSubscription

        with self.db.session.begin() as session:
            topic = Topic(source="platform", title="Research", prompt="Research")
            session.add(topic)
            session.flush()
            content = Content(kind="topic_report", source="platform", topic_id=topic.id,
                              requested_at=now(), published_at=now(), dedupe_key="group-delivery")
            session.add(content)
            session.flush()
            session.add(DocumentChange(content_id=content.id, revision=1, kind="correction",
                                       summary="更正", reason="更新"))
            for i in range(101):
                session.add(TopicSubscription(user_id=f"user-{i:03}", topic_id=topic.id))
            session.add(DocumentReceipt(user_id="user-000", content_id=content.id, read_at=now()))
            notify_publication(session, content)

        def dispatch_cost(size):
            statements = []
            def record(conn, cursor, statement, *args):
                statements.append(statement)
            sa.event.listen(self.db.engine, "before_cursor_execute", record)
            try:
                self.assertTrue(dispatch_notifications(self.db, size))
            finally:
                sa.event.remove(self.db.engine, "before_cursor_execute", record)
            return len(statements)

        self.assertEqual(dispatch_cost(1), dispatch_cost(100))
        with self.db.session() as session:
            self.assertEqual(session.scalar(sa.select(sa.func.count()).select_from(DocumentReceipt)), 101)
            self.assertIsNotNone(session.get(DocumentReceipt, ("user-000", content.id)).read_at)
            counts = session.execute(sa.select(Notification.kind, sa.func.count()).group_by(Notification.kind))
            self.assertEqual(dict(counts.all()), {"topic_update": 101, "correction": 101})

    def test_personal_completion_notices_are_durable_private_and_deduplicated(self):
        from radar_backend.documents import dispatch_notifications, notify_publication
        from radar_backend.storage import Notification, Topic, TopicSubscription
        with self.db.session.begin() as session:
            topic = Topic(source="user", owner_user_id="A", title="Private", prompt="Research")
            session.add(topic)
            session.flush()
            for owner in ("A", "B"):
                session.add(TopicSubscription(user_id=owner, topic_id=topic.id))
            for kind, status in (("brief", "published"), ("topic_report", "published"), ("brief", "draft")):
                content = Content(kind=kind, source="user", owner_user_id="A", requested_at=now(),
                                  topic_id=topic.id if kind == "topic_report" else None,
                                  status=status, dedupe_key=kind + status)
                session.add(content)
                session.flush()
                notify_publication(session, content)
                notify_publication(session, content)
        # Even an existing topic subscription must not produce a duplicate completion notice.
        self.assertTrue(dispatch_notifications(self.db))
        with self.db.session() as session:
            notices = session.scalars(sa.select(Notification)).all()
            self.assertEqual(len(notices), 2)
            self.assertEqual({n.user_id for n in notices}, {"A"})
            self.assertTrue(all(n.kind == "generation_complete" and not n.read for n in notices))
            self.assertEqual(len({n.content_id for n in notices}), 2)

    def test_revision_trigger_and_authorization_guard_cached_content(self):
        with self.db.session.begin() as session:
            content = Content(kind="brief", source="user", owner_user_id="A", requested_at=now(),
                              published_at=now(), status="published", dedupe_key="test")
            session.add(content)
            session.flush()
            identity = content.id
            session.add(ContentRevision(content_id=identity, revision=1, title="Old", summary="Summary",
                                        body="Original article", sections_json=[], subject_tags=[], coverage_json={}))
        service = ContentService(self.db, self.config)
        self.assertEqual(service.detail(identity, "A").title, "Old")
        with self.assertRaises(HTTPException):
            service.detail(identity, "B")
        with self.db.session.begin() as session:
            before = session.scalar(sa.select(CacheEpoch.version))
            session.execute(sa.update(ContentRevision).values(title="New"))
            self.assertGreater(session.scalar(sa.select(CacheEpoch.version)), before)
        self.assertEqual(service.detail(identity, "A").title, "New")
        with self.db.session.begin() as session:
            session.execute(sa.update(Content).values(status="withdrawn"))
        with self.assertRaises(HTTPException):
            service.detail(identity, "A")
        self.assertEqual(service.detail(identity, "A", include_withdrawn=True).title, "New")

    def personal_topic(self, owner="A", source="user"):
        from radar_backend.storage import Topic
        with self.db.session.begin() as session:
            topic = Topic(source=source, owner_user_id=owner if source == "user" else None,
                          title="Research", prompt="研究临床进展",
                          recipe_json={"objective":"研究临床进展", "questions":["发生了什么变化？"]})
            session.add(topic)
            session.flush()
            return topic.id

    def test_personal_schedule_auth_deduplication_window_and_disable(self):
        from datetime import datetime, timedelta, timezone
        from radar_backend.services import TopicService
        from radar_backend.storage import GenerationJob
        from radar_backend.topic_schedule import TopicScheduleRequest
        service = TopicService(self.db, self.config, self.jobs)
        self.config.presets = []
        identity = self.personal_topic()
        settings = TopicScheduleRequest(enabled=True, frequency="daily", hour=9, lookback_days=7)
        stamp = datetime(2026, 12, 10, 0, tzinfo=timezone.utc)
        with patch("radar_backend.services.now", return_value=stamp):
            with self.assertRaises(HTTPException) as rejected:
                service.configure_schedule(identity, "B", settings)
            self.assertEqual(rejected.exception.status_code, 404)
            first = service.configure_schedule(identity, "A", settings)
            repeated = service.configure_schedule(identity, "A", settings)
            self.assertEqual(first.schedule_config, repeated.schedule_config)
            self.assertEqual(service.schedule(), [])
        stamp += timedelta(hours=1)
        with patch("radar_backend.services.now", return_value=stamp):
            with ThreadPoolExecutor(max_workers=2) as pool:
                ids = sum(list(pool.map(lambda _: service.schedule(), range(2))), [])
            self.assertEqual(len(ids), 1)
            # A manual click also reuses the active scheduled run.
            self.assertEqual(service.run(identity, "A", "manual-click").id, ids[0])
        with self.db.session() as session:
            job = session.get(GenerationJob, ids[0])
            self.assertEqual(job.owner_user_id, "A")
            self.assertEqual(job.input_json["window"], {
                "start":"2026-12-03T01:00:00+00:00", "end":"2026-12-10T01:00:00+00:00"})
        with patch("radar_backend.services.now", return_value=stamp + timedelta(days=1)):
            self.assertEqual(service.schedule(), [])
            self.assertEqual(service.get(identity, "A").schedule_config["last_status"], "waiting_previous")
            service.configure_schedule(identity, "A", settings.model_copy(update={"enabled":False}))
            self.assertEqual(service.schedule(), [])
        with self.db.session() as session:
            self.assertEqual(session.get(GenerationJob, ids[0]).status, "queued")

    def test_schedule_restart_submits_latest_only_and_full_queue_is_isolated(self):
        from datetime import datetime, timedelta, timezone
        from radar_backend.services import TopicService
        from radar_backend.storage import GenerationJob
        from radar_backend.topic_schedule import TopicScheduleRequest
        service = TopicService(self.db, self.config, self.jobs)
        self.config.presets = []
        self.config.policy.max_pending_per_user = 1
        topic_a, topic_b = self.personal_topic(), self.personal_topic("B")
        platform = self.personal_topic("A", "platform")
        settings = TopicScheduleRequest(enabled=True, frequency="daily", hour=9)
        stamp = datetime(2026, 12, 1, tzinfo=timezone.utc)
        with patch("radar_backend.services.now", return_value=stamp):
            with self.assertRaises(HTTPException):
                service.configure_schedule(platform, "A", settings)
            service.configure_schedule(topic_a, "A", settings)
            service.configure_schedule(topic_b, "B", settings)
        self.jobs.submit(kind="brief", owner="A", prompt="研究", scope={}, key="occupy")
        with patch("radar_backend.services.now", return_value=stamp + timedelta(days=9, hours=2)):
            ids = service.schedule()
            self.assertEqual(len(ids), 1)
            self.assertEqual(service.get(topic_a, "A").schedule_config["last_status"], "waiting_capacity")
            self.assertEqual(service.schedule(), [])
        with self.db.session() as session:
            job = session.get(GenerationJob, ids[0])
            self.assertEqual(job.owner_user_id, "B")
            self.assertEqual(job.input_json["window"]["end"], "2026-12-10T01:00:00+00:00")

    def test_personal_schedulers_do_not_take_opposite_user_locks_in_parallel(self):
        from radar_backend.services import TopicService
        service = TopicService(self.db, self.config, self.jobs)
        self.config.presets = []
        # A second scheduler must leave before locking any topic/user in its batch.
        with self.db.session.begin() as session:
            session.execute(sa.text("SELECT pg_advisory_xact_lock(48131622)"))
            with ThreadPoolExecutor(max_workers=1) as pool:
                self.assertEqual(pool.submit(service.schedule).result(timeout=5), [])
