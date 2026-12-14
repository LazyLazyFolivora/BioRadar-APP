import json
import unittest
from unittest.mock import MagicMock, patch

import httpx
from fastapi import HTTPException
from pydantic import SecretStr, ValidationError

from radar_backend.config import Settings
from radar_backend.deepseek_probe import DeepSeekProbe, probe_deepseek


class ProbeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.configs = MagicMock()
        self.configs.base.settings = Settings(
            _env_file=None, auth_secret="x" * 40, llm_api_key="other", deepseek_api_key="saved"
        )
        self.configs.db.session.return_value.__enter__.return_value.get.return_value = None
        self.payload = DeepSeekProbe(model="deepseek-v4-pro", expected_revision=0)
        self.requests = []
        self.status = 200
        self.content = '{"ok":true}'

        def handle(request):
            self.requests.append(request)
            return httpx.Response(
                self.status,
                json={"choices": [{"message": {"content": self.content}, "finish_reason": "stop"}]},
            )

        original = httpx.AsyncClient
        client = patch(
            "httpx.AsyncClient",
            side_effect=lambda **kw: original(transport=httpx.MockTransport(handle), **kw),
        )
        client.start()
        self.addCleanup(client.stop)

    async def test_saved_and_unsaved_keys(self):
        for key in ["entered", None]:
            request = DeepSeekProbe(model=self.payload.model, expected_revision=0, api_key=key)
            result = await probe_deepseek(self.configs, request)
            if key:
                self.configs.db.session.assert_not_called()
            self.assertEqual(set(result), {"model", "elapsed_ms"})
            sent = self.requests[-1]
            self.assertEqual(str(sent.url), "https://api.deepseek.com/chat/completions")
            self.assertEqual(sent.headers["Authorization"], "Bearer " + (key or "saved"))
            body = json.loads(sent.content)
            self.assertEqual(body["model"], request.model)
            self.assertEqual(body["max_tokens"], 64)
            self.assertEqual(body["thinking"], {"type": "disabled"})
        self.configs.save.assert_not_called()
        self.assertEqual(len(self.requests), 2)

    async def test_reject_missing_key_stale_config_and_custom_target(self):
        with self.assertRaises(ValidationError):
            DeepSeekProbe(**self.payload.model_dump(), url="https://example.org")
        self.configs.base.settings.deepseek_api_key = SecretStr("")
        for revision, status in [(1, 409), (0, 422)]:
            with self.assertRaises(HTTPException) as error:
                await probe_deepseek(
                    self.configs, self.payload.model_copy(update={"expected_revision": revision})
                )
            self.assertEqual(error.exception.status_code, status)
        self.assertFalse(self.requests)

    async def test_upstream_errors_are_sanitized(self):
        self.content = "sensitive upstream data"
        for status in [401, 402, 429, 200]:
            self.status = status
            with self.assertRaises(HTTPException) as error:
                await probe_deepseek(self.configs, self.payload)
            self.assertEqual(error.exception.status_code, 502)
            self.assertNotIn(self.content, error.exception.detail)
