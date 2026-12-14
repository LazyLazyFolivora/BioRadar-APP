import json
import unittest
from unittest.mock import patch

import httpx
from pydantic import ValidationError

from radar_backend.config import DEEPSEEK_OUTPUT, Settings
from radar_backend.errors import PipelineError
from radar_backend.llm import Model
from radar_backend.visual_review import choose_media


def settings(**options):
    return Settings(
        _env_file=None,
        auth_secret="test" * 12,
        llm_mode="deepseek",
        llm_api_key="old-provider",
        deepseek_api_key="dedicated",
        **options,
    )


class DeepSeekTests(unittest.IsolatedAsyncioTestCase):
    def test_profile_and_constraints(self):
        config = settings()
        assert config.llm_model == "deepseek-flash"
        assert config.llm_context_window == 1_000_000
        assert Model(config).context_limit == 131072
        assert "dedicated" not in repr(config.model_snapshot())
        for invalid in [
            dict(llm_base_url="https://example.org"),
            dict(llm_tokenize_url="https://example.org/tokenize"),
            dict(llm_model="other"),
            dict(llm_json_mode="json_schema"),
            dict(llm_work_tokens=0, llm_output_tokens=DEEPSEEK_OUTPUT + 1),
            dict(llm_context_window=1_000_001),
        ]:
            with self.assertRaises(ValidationError):
                settings(**invalid)

    async def test_deepseek_can_call_tools_and_validate_json(self):
        calls = []

        async def reply(request):
            body = json.loads(request.content)
            calls.append(body)
            assert str(request.url) == "https://api.deepseek.com/chat/completions"
            assert request.headers["Authorization"] == "Bearer dedicated"
            assert body["thinking"] == {"type": "disabled"}
            assert "chat_template_kwargs" not in body and "temperature" not in body
            if "tools" in body:
                message = {"content": None, "tool_calls": [{"id": "one"}]}
            else:
                assert body["response_format"] == {"type": "json_object"}
                message = {"content": "{}" if len(calls) == 2 else '{"ok":true}'}
            return httpx.Response(200, json={"choices": [{"message": message, "finish_reason": "stop"}]})

        model = Model(settings(llm_model="deepseek-v4-pro", llm_work_tokens=0))
        original = httpx.AsyncClient
        with patch(
            "radar_backend.llm.httpx.AsyncClient",
            side_effect=lambda **kw: original(transport=httpx.MockTransport(reply)),
        ):
            msg = await model.complete(
                [{"role": "user", "content": "查找"}], tools=[{"type": "function"}], output_tokens=999999
            )
            assert msg["tool_calls"][0]["id"] == "one"
            assert calls[0]["max_tokens"] == DEEPSEEK_OUTPUT
            result = await model.json("test", {}, {"type": "object", "required": ["ok"]})
            assert result == {"ok": True}
            assert len(calls) == 3
            assert await choose_media(model, None, []) == {}

    async def test_auth_errors_do_not_include_secrets(self):
        def reply(request):
            return httpx.Response(401, text="dedicated")

        original = httpx.AsyncClient
        with patch(
            "radar_backend.llm.httpx.AsyncClient",
            side_effect=lambda **kw: original(transport=httpx.MockTransport(reply)),
        ):
            with self.assertRaises(PipelineError) as caught:
                await Model(settings()).complete([])
        assert "dedicated" not in caught.exception.message
        assert "DeepSeek" in caught.exception.message
