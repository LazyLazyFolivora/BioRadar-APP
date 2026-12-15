from datetime import datetime, timezone
from unittest import TestCase

from radar_backend.card_contract import CARD_V13, card_validator, key_facts, source_excerpt
from radar_backend.daily_brief import event_window
from radar_backend.errors import PipelineError
from radar_backend.sync import ingest_page


class UpstreamContractTests(TestCase):
    def test_regulatory_window_uses_beijing_event_time_and_keeps_scheduled_window(self):
        start, end = event_window("2026-12-09", None)
        self.assertEqual(start.astimezone(timezone.utc), datetime(2026, 12, 8, 16, tzinfo=timezone.utc))
        self.assertEqual(end.astimezone(timezone.utc), datetime(2026, 12, 9, 16, tzinfo=timezone.utc))
        window = {"start": "2026-12-08T08:00:00Z", "end": "2026-12-09T08:00:00Z"}
        self.assertEqual(event_window("2026-12-09", window)[0], datetime(2026, 12, 8, 8, tzinfo=timezone.utc))
        with self.assertRaises(PipelineError):
            event_window("2026-12-09", {"start": "2026-12-09T00:00:00Z"})

    def test_writing_anchors_keep_batch_exception_and_gate_source_excerpt(self):
        card = {
            "citations": [{"source_id": "cde_gs", "version_id": "a" * 64}],
            "key_facts": [
                {"text": "有锚点的事实", "fact_type": "event", "version_id": "a" * 64, "char_offset": 0},
                {"text": "没有锚点的普通事实", "fact_type": "event", "version_id": None, "char_offset": None},
                {"text": "批次汇总", "fact_type": "batch_summary", "version_id": None, "char_offset": None},
            ],
            "source_excerpt": {"text": "公示摘录", "source_name": "cde_gs", "is_statutory_official": True},
        }
        self.assertEqual([f["text"] for f in key_facts(card)], ["有锚点的事实", "批次汇总"])
        self.assertEqual(len(key_facts(card, version_id="a" * 64)), 1)
        self.assertEqual(source_excerpt(card, version_id="a" * 64)["text"], "公示摘录")
        self.assertIsNone(source_excerpt(card, version_id="b" * 64))
        card["source_excerpt"]["version_id"] = "b" * 64
        self.assertIsNone(source_excerpt(card))
        card["source_excerpt"].pop("version_id")
        card["source_excerpt"]["source_name"] = "pubmed"
        self.assertIsNone(source_excerpt(card))

    def test_invalid_v13_card_is_rejected_before_database_transaction(self):
        self.assertEqual(len(card_validator().schema["required"]), 72)
        payload = {
            "consumer_id": "test", "mode": "pull", "schema_version": CARD_V13, "since_seq": 0,
            "next_since_seq": 1, "cards": [
                {"seq": 1, "schema_version": CARD_V13, "card_id": "crd_test", "card_type": "fact_card", "revision": 1}
            ],
        }
        with self.assertRaises(PipelineError) as refused:
            ingest_page(None, "test", "test", 0, payload)
        self.assertEqual(refused.exception.code, "sync_schema_error")


def test_refresh_extensions_do_not_relax_required_or_nested_contract():
    extension = dict(rec_features={"column_code":"research"}, names=[], display_title="标题",
                     internet_context={}, mining_context={}, rank_score=0.7, _backfill=False)
    validator = card_validator()
    errors = list(validator.iter_errors(extension))
    assert any(e.validator == "required" for e in errors)
    assert not any(e.validator == "additionalProperties" for e in errors)
    for key in ("rec_features", "internet_context", "mining_context"):
        assert any(list(e.path) == [key] for e in validator.iter_errors({key: 1}))
    assert any(e.validator == "additionalProperties" for e in validator.iter_errors({"bad_key": 1}))
