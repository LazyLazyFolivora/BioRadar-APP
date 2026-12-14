import json
import unittest
from unittest.mock import AsyncMock

from radar_backend.config import Settings
from radar_backend.polish import CHECKS, evidence_sections, polish, polish_settings, reader_evidence

TITLE = "临床研究披露入组情况与研究终点的观察结果"
TEXT = "本次临床研究披露了入组情况与研究终点的观察结果，研究材料载明入组人数和随访范围。" * 3
CARD = dict(
    card_id="a",
    display_title=TITLE,
    summary=TEXT,
    column_code="clinical",
    internet_context={
        "points": [{"text": "冲突内容", "comparison": {"original": "原句"}}, {"text": "未核实背景"}]
    },
    web_suggested_title="建议而非事实",
    verify={"biocheck_status": "supported"},
)
DRAFT = dict(
    polished_title=TITLE,
    paragraphs=[TEXT, TEXT],
    paragraph_trace=[dict(paragraph=i, evidence_ids=["L1", "W1"], basis_summary="依据原卡") for i in [1, 2]],
)
PASS = {**dict.fromkeys(CHECKS, True), "issues": []}


def result(data):
    return {"content": json.dumps(data, ensure_ascii=False)}


class PolishTests(unittest.IsolatedAsyncioTestCase):
    async def test_two_checks_and_isolated_review(self):
        model = AsyncMock()
        model.complete.side_effect = [result(DRAFT), result(PASS)]
        draft, trace, review = await polish(model, CARD)
        assert review["supported"] and draft.title == TITLE
        calls = model.complete.call_args_list
        assert [x.kwargs["temperature"] for x in calls] == [0.25, 0]
        for call in calls:
            assert "冲突内容" not in str(call) and "建议而非事实" not in str(call)
            assert len(call.args[0]) == 2
        sections = evidence_sections(
            [{"evidence": reader_evidence(CARD), "verify_status": "supported"}], trace
        )
        assert "原句" in str(sections[0]) and "W1 [出处未核实]" in str(sections)
        cfg = polish_settings(Settings(_env_file=None, auth_secret="x" * 40, deepseek_api_key="fixture"))
        assert cfg.llm_model == "deepseek-chat" and cfg.llm_base_url == "https://api.deepseek.com/v1"

    async def test_false_semantic_check_falls_back(self):
        model = AsyncMock()
        model.complete.side_effect = [result(DRAFT), result(dict(PASS, epistemic_ok=False))] * 3
        _, trace, review = await polish(model, CARD)
        assert not review["supported"] and not trace
        assert [x.kwargs["temperature"] for x in model.complete.call_args_list] == [0.25, 0, 0.15, 0, 0.15, 0]

    async def test_invalid_numbers_do_not_reach_reviewer(self):
        model = AsyncMock()
        model.complete.return_value = result(dict(DRAFT, paragraphs=[TEXT + "新增98765人。", TEXT]))
        _, _, review = await polish(model, CARD)
        assert not review["supported"] and model.complete.await_count == 3
