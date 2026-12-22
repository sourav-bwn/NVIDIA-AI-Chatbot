"""Offline tests for the chat endpoint's request mapping, errors and helpers.

The NVIDIA API is replaced with fakes; no network or real API key is used.
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("NVIDIA_API_KEY", "test-key")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import httpx
from fastapi.testclient import TestClient

import app.main as main


class FakeResponse:
    def __init__(self, payload, status_code=200, text=""):
        self._payload = payload
        self.status_code = status_code
        self.text = text

    def raise_for_status(self):
        if self.status_code >= 400:
            request = httpx.Request("POST", main.NVIDIA_API_URL)
            raise httpx.HTTPStatusError(
                "error", request=request,
                response=httpx.Response(self.status_code, text=self.text),
            )

    def json(self):
        return self._payload


class RecordingClient:
    """Fake httpx.AsyncClient that records the payload and returns a canned reply."""

    last_payload = None
    last_timeout = None
    reply = {
        "choices": [{"message": {"content": "ok"}, "finish_reason": "stop"}],
        "model": "meta/llama-3.3-70b-instruct",
        "usage": {"total_tokens": 12},
    }
    status_code = 200

    def __init__(self, *args, **kwargs):
        RecordingClient.last_timeout = kwargs.get("timeout")

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def post(self, url, headers=None, json=None):
        RecordingClient.last_payload = json
        return FakeResponse(RecordingClient.reply, status_code=RecordingClient.status_code,
                            text="rate limited")


class RaisingClient(RecordingClient):
    async def post(self, url, headers=None, json=None):
        raise RuntimeError("boom")


class TestChatRequestMapping(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)
        RecordingClient.status_code = 200

    def _post(self, **overrides):
        body = {"messages": [{"role": "user", "content": "hi"}]}
        body.update(overrides)
        with mock.patch.object(main.httpx, "AsyncClient", RecordingClient):
            resp = self.client.post("/api/chat", json=body)
        return resp, RecordingClient.last_payload

    def test_messages_are_forwarded_as_is(self):
        messages = [
            {"role": "system", "content": "be brief"},
            {"role": "user", "content": "hello"},
        ]
        _, payload = self._post(messages=messages)
        self.assertEqual(payload["messages"], messages)

    def test_model_override_and_default(self):
        _, payload = self._post(model="mistralai/mixtral-8x7b-instruct-v0.1")
        self.assertEqual(payload["model"], "mistralai/mixtral-8x7b-instruct-v0.1")
        _, payload = self._post()
        self.assertEqual(payload["model"], main.MODEL_NAME)

    def test_max_tokens_override_and_default(self):
        _, payload = self._post(max_tokens=32)
        self.assertEqual(payload["max_tokens"], 32)
        _, payload = self._post()
        self.assertEqual(payload["max_tokens"], main.MAX_TOKENS)

    def test_outbound_call_uses_a_timeout(self):
        self._post()
        self.assertEqual(RecordingClient.last_timeout, 60.0)

    def test_missing_messages_is_rejected(self):
        with mock.patch.object(main.httpx, "AsyncClient", RecordingClient):
            resp = self.client.post("/api/chat", json={})
        self.assertEqual(resp.status_code, 422)


class TestChatResponseMapping(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)

    def test_reply_fields_are_passed_through(self):
        with mock.patch.object(main.httpx, "AsyncClient", RecordingClient):
            resp = self.client.post(
                "/api/chat", json={"messages": [{"role": "user", "content": "hi"}]}
            )
        self.assertEqual(resp.status_code, 200)
        body = resp.json()
        self.assertEqual(body["content"], "ok")
        self.assertEqual(body["model"], "meta/llama-3.3-70b-instruct")
        self.assertEqual(body["finish_reason"], "stop")
        self.assertEqual(body["usage"], {"total_tokens": 12})


class TestChatErrorHandling(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)
        RecordingClient.status_code = 200

    def tearDown(self):
        RecordingClient.status_code = 200

    def test_upstream_error_status_is_preserved(self):
        RecordingClient.status_code = 429
        with mock.patch.object(main.httpx, "AsyncClient", RecordingClient):
            resp = self.client.post(
                "/api/chat", json={"messages": [{"role": "user", "content": "hi"}]}
            )
        self.assertEqual(resp.status_code, 429)
        self.assertIn("NVIDIA API error", resp.json()["detail"])

    def test_unexpected_failure_returns_500(self):
        with mock.patch.object(main.httpx, "AsyncClient", RaisingClient):
            resp = self.client.post(
                "/api/chat", json={"messages": [{"role": "user", "content": "hi"}]}
            )
        self.assertEqual(resp.status_code, 500)
        self.assertIn("Internal server error", resp.json()["detail"])


class TestHelperEndpoints(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)

    def test_health_reports_the_configured_model(self):
        body = self.client.get("/health").json()
        self.assertEqual(body["status"], "healthy")
        self.assertEqual(body["model"], main.MODEL_NAME)

    def test_models_lists_entries_with_ids(self):
        body = self.client.get("/models").json()
        self.assertTrue(body["models"])
        for entry in body["models"]:
            self.assertIn("id", entry)


if __name__ == "__main__":
    unittest.main()
