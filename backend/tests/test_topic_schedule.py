from datetime import datetime, timezone
from unittest import TestCase

from pydantic import ValidationError

from radar_backend.topic_schedule import TopicScheduleRequest, latest_slot, next_slot


class CalendarScheduleTests(TestCase):
    def test_daily_uses_beijing_time_and_exact_boundary(self):
        schedule = TopicScheduleRequest(enabled=True, frequency="daily", hour=9)
        stamp = datetime(2026, 12, 10, 1, tzinfo=timezone.utc)
        self.assertEqual(latest_slot(schedule, stamp), stamp)
        self.assertEqual(next_slot(schedule, stamp), datetime(2026, 12, 11, 1, tzinfo=timezone.utc))
        before = datetime(2026, 12, 10, 0, 59, tzinfo=timezone.utc)
        self.assertEqual(next_slot(schedule, before), stamp)

    def test_weekly_monday_and_year_rollover(self):
        schedule = TopicScheduleRequest(enabled=True, frequency="weekly", weekday=0, hour=9)
        thursday = datetime(2026, 12, 31, 20, tzinfo=timezone.utc)
        self.assertEqual(latest_slot(schedule, thursday), datetime(2026, 12, 28, 1, tzinfo=timezone.utc))
        self.assertEqual(next_slot(schedule, thursday), datetime(2027, 1, 4, 1, tzinfo=timezone.utc))

    def test_rejects_invalid_frequency_time_and_window(self):
        for invalid in ({"frequency":"hourly"}, {"hour":24}, {"minute":60}, {"weekday":7},
                        {"lookback_days":0}, {"lookback_days":366}, {"timezone":"UTC"}):
            with self.subTest(invalid=invalid), self.assertRaises(ValidationError):
                TopicScheduleRequest(**invalid)
