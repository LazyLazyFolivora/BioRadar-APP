import httpx
import pytest

from radar_backend.config import Settings
from radar_backend.errors import PipelineError
from radar_backend.llm import Model


async def test_budget_reserves_output_before_request():
    class Oversize(Model):
        async def token_count(self, messages, tools=None):
            return 47000, "tokenizer"

    with pytest.raises(PipelineError) as exc:
        await Oversize(Settings(auth_secret="x" * 40)).complete([{"role": "user", "content": "test"}])
    assert exc.value.code == "context_budget"


async def test_tokenizer_failure_uses_conservative_estimate(monkeypatch):
    async def unavailable(*args, **kwargs):
        raise httpx.ConnectError("test")

    monkeypatch.setattr(httpx.AsyncClient, "post", unavailable)
    count, method = await Model(Settings(auth_secret="x" * 40)).token_count(
        [{"role": "user", "content": "中文检索测试"}],
        [{"type": "function", "function": {"name": "test", "description": "工具定义" * 100}}],
    )
    assert method == "utf8_upper_bound" and count > 1200


async def test_json_repair_is_bounded_and_includes_validation_error():
    class BrokenJSON(Model):
        calls = 0

        async def complete(self, messages, **kwargs):
            self.calls += 1
            if self.calls == 2:
                assert "错误" in messages[-1]["content"]
            return {"content": '{"wrong":true}'}

    model = BrokenJSON(Settings(auth_secret="x" * 40))
    with pytest.raises(PipelineError) as exc:
        await model.json(
            "测试", {}, {"type": "object", "required": ["ok"], "properties": {"ok": {"type": "boolean"}}}
        )
    assert model.calls == 2 and exc.value.code == "model_json_invalid"
