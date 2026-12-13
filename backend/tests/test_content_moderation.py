import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch
from zipfile import ZipFile

from radar_backend import content_moderation as moderation


class ContentModerationTests(unittest.TestCase):
    def create_local_lexicon(self):
        directory = self.enterContext(TemporaryDirectory())
        path = Path(directory) / "lexicon.zip"
        with ZipFile(path, "w") as archive:
            archive.writestr("fixture/Vocabulary/政治类型.txt", "测试红线\ntest\n")
            archive.writestr("fixture/Vocabulary/反动词库.txt", "测试阻断\n")
            archive.writestr("fixture/Vocabulary/其他词库.txt", "需复核\n测试红线\n药\n")
            archive.writestr("fixture/Vocabulary/零时-Tencent.txt", "监管\n需复核\n")
        self.enterContext(patch.object(moderation, "LEXICON_PATH", path))
        moderation.load_lexicon.cache_clear()
        self.addCleanup(moderation.load_lexicon.cache_clear)
        return path

    def test_political_hits_block_approval_and_use_ascii_token_boundaries(self):
        self.create_local_lexicon()
        moderation.check_content_moderation("Latest ADC 药物进展", "", "", automatic=True)
        for title, summary, body, field in (
            ("测试红线", "", "", "标题"),
            ("", "ＴＥＳＴ", "", "摘要"),
            ("", "", "测试阻断", "正文"),
        ):
            with self.subTest(field=field):
                with self.assertRaises(moderation.ModerationHold) as error:
                    moderation.check_content_moderation(title, summary, body)
                self.assertEqual(error.exception.status_code, 409)
                self.assertIn(field + "命中政治红线", error.exception.detail)
                self.assertIn(moderation.load_lexicon()[1], error.exception.detail)

    def test_other_matches_hold_auto_publication_but_allow_editor_review(self):
        self.create_local_lexicon()
        moderation.check_content_moderation("监管进展", "", "", automatic=True)
        moderation.check_content_moderation("需复核", "", "")
        with self.assertRaisesRegex(moderation.ModerationHold, "请人工审核"):
            moderation.check_content_moderation("需复核", "", "", automatic=True)

    def test_missing_lexicon_blocks_publication_and_retries_after_recovery(self):
        path = self.create_local_lexicon()
        data = path.read_bytes()
        path.unlink()
        with self.assertRaises(moderation.ModerationHold) as error:
            moderation.check_content_moderation("普通稿件", "", "")
        self.assertEqual(error.exception.status_code, 503)
        path.write_bytes(data)
        moderation.check_content_moderation("普通稿件", "", "")

    def test_bundled_snapshot_loads_with_native_matcher(self):
        automaton, version = moderation.load_lexicon()
        self.assertGreater(len(automaton), 50_000)
        self.assertEqual(len(version), 12)
        moderation.check_content_moderation("乳腺癌 ADC 治疗的进展与证据缺口", "", "", automatic=True)

    def test_high_confidence_requires_all_citations_and_draft_review(self):
        from radar_backend.publication import check_platform_brief_auto_approval

        card = {
            "card_type": "fact_card", "result_nature": "fact", "is_preview": False, "evidence_version_id": "version",
            "verify": {"mode": "biocheck_live", "biocheck_status": "supported", "allow_auto_publish": True,
                       "receipt": {"hard_fact_passed": True}},
            "confidence_parts": {"fact_verification": {"status": "present"}},
        }
        check_platform_brief_auto_approval([card], {"supported": True}, is_demo=False)
        veto = {**card, "verify": {**card["verify"], "allow_auto_publish": False}}
        missing_fact_check = {**card, "confidence_parts": {}}
        for citations, review, is_demo in (
            ([card, veto], {"supported": True}, False),
            ([missing_fact_check], {"supported": True}, False),
            ([card], {"supported": False}, False),
            ([card], {"supported": True}, True),
        ):
            with self.assertRaises(moderation.ModerationHold):
                check_platform_brief_auto_approval(citations, review, is_demo=is_demo)
