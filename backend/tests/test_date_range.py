from unittest import TestCase
from unittest.mock import Mock, MagicMock
from datetime import datetime, timezone

from pydantic import ValidationError

from radar_backend.schemas import DateRange, GenerateRequest, TimeRangeRequest
from radar_backend.daily_brief import event_window
from radar_backend.jobs import Jobs


class DateRangeTests(TestCase):
    def test_inclusive_dates_become_beijing_half_open_window(self):
        value = DateRange(start='2026-12-01', end='2026-12-09')
        start, end = event_window(None, value.window())
        self.assertEqual(start.astimezone(timezone.utc), datetime(2026, 11, 30, 16, tzinfo=timezone.utc))
        self.assertEqual(end.astimezone(timezone.utc), datetime(2026, 12, 9, 16, tzinfo=timezone.utc))
        self.assertEqual((end - start).days, 9)

    def test_same_day_and_leap_day_and_invalid_ranges(self):
        self.assertEqual(DateRange(start='2024-02-29', end='2024-02-29').window()['end'], '2024-03-01T00:00:00+08:00')
        for start, end in [('2026-12-10', '2026-12-09'), ('2026-02-29', '2026-03-01'), ('2026-12-01', '9999-12-31')]:
            with self.assertRaises(ValidationError):
                DateRange(start=start, end=end)

    def test_request_is_optional_and_submission_fingerprints_selected_range(self):
        self.assertIsNone(GenerateRequest(prompt='研究监管').date_range)
        payload = GenerateRequest(prompt='研究监管', date_range={'start':'2026-12-01','end':'2026-12-09'})
        self.assertEqual(TimeRangeRequest(date_range=payload.date_range).date_range.window(), payload.date_range.window())
        db, config = MagicMock(), Mock()
        config.effective.return_value = config
        session = db.session.begin.return_value.__enter__.return_value
        session.scalar.return_value = Mock(request_hash='different')
        from unittest.mock import patch
        with patch('radar_backend.jobs.digest', return_value='different') as digest:
            Jobs(db, config).submit(kind='brief', owner='tester', key='key', **payload.model_dump())
        self.assertEqual(digest.call_args.args[0]['window'], payload.date_range.window())
