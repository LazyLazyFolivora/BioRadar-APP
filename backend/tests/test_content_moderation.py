from zipfile import ZipFile

import pytest

from radar_backend import content_moderation as moderation


@pytest.fixture
def local_lexicon(tmp_path, monkeypatch):
    path = tmp_path / "lexicon.zip"
    with ZipFile(path, "w") as archive:
        archive.writestr("fixture/Vocabulary/政治类型.txt", "测试红线\ntest\n")
        archive.writestr("fixture/Vocabulary/反动词库.txt", "测试阻断\n")
        archive.writestr("fixture/Vocabulary/其他词库.txt", "需复核\n测试红线\n药\n")
        archive.writestr("fixture/Vocabulary/零时-Tencent.txt", "监管\n需复核\n")
    monkeypatch.setattr(moderation, "LEXICON_PATH", path)
    moderation.load_lexicon.cache_clear()
    yield path
    moderation.load_lexicon.cache_clear()


def test_political_hits_block_approval_and_use_ascii_token_boundaries(local_lexicon):
    moderation.check_content_moderation("Latest ADC 药物进展", "", "", automatic=True)
    for title, summary, body, field in (
        ("测试红线", "", "", "标题"),
        ("", "ＴＥＳＴ", "", "摘要"),
        ("", "", "测试阻断", "正文"),
    ):
        with pytest.raises(moderation.ModerationHold) as error:
            moderation.check_content_moderation(title, summary, body)
        assert error.value.status_code == 409
        assert field + "命中政治红线" in error.value.detail
        assert moderation.load_lexicon()[1] in error.value.detail


def test_other_matches_hold_auto_publication_but_allow_editor_review(local_lexicon):
    moderation.check_content_moderation("监管进展", "", "", automatic=True)
    moderation.check_content_moderation("需复核", "", "")
    with pytest.raises(moderation.ModerationHold, match="请人工审核"):
        moderation.check_content_moderation("需复核", "", "", automatic=True)


def test_missing_lexicon_blocks_publication_and_retries_after_recovery(local_lexicon):
    data = local_lexicon.read_bytes()
    local_lexicon.unlink()
    with pytest.raises(moderation.ModerationHold) as error:
        moderation.check_content_moderation("普通稿件", "", "")
    assert error.value.status_code == 503
    local_lexicon.write_bytes(data)
    moderation.check_content_moderation("普通稿件", "", "")


def test_bundled_snapshot_loads_with_native_matcher():
    automaton, version = moderation.load_lexicon()
    assert len(automaton) > 50_000
    assert len(version) == 12
    moderation.check_content_moderation("乳腺癌 ADC 治疗的进展与证据缺口", "", "", automatic=True)
