import unittest
from copy import deepcopy
from datetime import datetime, timedelta, timezone
from types import SimpleNamespace

from radar_backend.admin import admin_job_progress
from radar_backend.job_progress import (
    JobProgress,
    close_progress,
    current_progress,
    observe_call,
    progress_activity,
)


class JobProgressTests(unittest.IsolatedAsyncioTestCase):
    async def test_current_call_does_not_advance_last_progress_and_logs_use_job_id(self):
        saved = []

        async def save(value):
            saved.append(deepcopy(value))

        progress = JobProgress("job-test-123", 2, save)
        token = current_progress.set(progress)
        try:
            with self.assertLogs("radar_backend.job_progress", level="INFO") as log:
                await progress.stage("research", "正在检索")
                with self.assertRaisesRegex(ValueError, "private payload"):
                    async with observe_call("mcp", "scope_slice"):
                        self.assertEqual(saved[-1]["last_progress"], "正在检索")
                        self.assertEqual(saved[-1]["active_call"]["operation"], "scope_slice")
                        raise ValueError("private payload")
                await progress.stage("draft", "正在撰写")
                with progress_activity("context_compaction"):
                    async with observe_call("model", "completion"):
                        self.assertEqual(saved[-1]["active_call"]["activity"], "context_compaction")
            logs = "\n".join(log.output)
            self.assertIn("job_id=job-test-123 attempt=2 stage=research event=call_finished", logs)
            self.assertIn("upstream=mcp operation=scope_slice", logs)
            self.assertIn("upstream=model operation=completion activity=context_compaction", logs)
            self.assertIn("duration_ms=", logs)
            self.assertNotIn("private payload", logs)
            self.assertEqual(saved[-1]["calls"], {"mcp": 1, "model": 1})
            self.assertIsNone(saved[-1]["active_call"])
            self.assertEqual(saved[-1]["last_progress"], "模型 · 整理上下文 已返回")
            finished = close_progress({"progress": saved[-1]}, "已保存", "ok", datetime.now(timezone.utc))
            self.assertEqual(finished["progress"]["last_progress"], "已保存")
            self.assertIn("stage_finished_at", finished["progress"])
        finally:
            current_progress.reset(token)

    async def test_admin_list_does_not_include_events_and_marks_expired_lease(self):
        until = datetime.now(timezone.utc) - timedelta(minutes=1)
        job = SimpleNamespace(status="running", lease_until=until, result_json={"progress": {
            "stage": "research", "events": ["one"], "active_call": {"operation": "scope_slice"},
        }})
        listed = admin_job_progress(job)
        self.assertNotIn("events", listed)
        self.assertEqual(listed["stage_finished_at"], until.isoformat())
        self.assertTrue(listed["lease_expired"])
        self.assertIsNone(listed["active_call"])
        self.assertEqual(admin_job_progress(job, include_events=True)["events"], ["one"])
