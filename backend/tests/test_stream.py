"""Offline tests for the streaming chat route.

httpx is replaced with a fake that yields canned SSE lines, so no network or
real API key is involved.
"""
import os
import sys
import unittest
from pathlib import Path
from unittest import mock

os.environ.setdefault("NVIDIA_API_KEY", "test-key")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from fastapi.testclient import TestClient

import app.main as main

LINES = [
    'data: {"choices":[{"delta":{"content":"Hel"}}]}',
    "",
    ": keep-alive comment",
    'data: {"choices":[{"delta":{"content":"lo"}}]}',
    "data: [DONE]",
    "data: ignored after done",
]


class FakeStreamResponse:
    def __init__(self, lines=None):
        self._lines = lines if lines is not None else LINES

    def raise_for_status(self):
        pass

    async def aiter_lines(self):
        for line in self._lines:
            yield line


class FakeStreamContext:
    def __init__(self, response):
        self._response = response

    async def __aenter__(self):
        return self._response

    async def __aexit__(self, *exc):
        return False


class FakeStreamClient:
    last_payload = None

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def stream(self, method, url, headers=None, json=None):
        FakeStreamClient.last_payload = json
        return FakeStreamContext(FakeStreamResponse())


class TestStreamRoute(unittest.TestCase):
    def setUp(self):
        self.client = TestClient(main.app)

    def _post(self):
        with mock.patch.object(main.httpx, "AsyncClient", FakeStreamClient):
            return self.client.post(
                "/api/chat/stream",
                json={"messages": [{"role": "user", "content": "hi"}]},
            )

    def test_returns_an_event_stream(self):
        resp = self._post()
        self.assertEqual(resp.status_code, 200)
        self.assertTrue(resp.headers["content-type"].startswith("text/event-stream"))

    def test_only_data_lines_are_forwarded(self):
        body = self._post().text
        self.assertIn('data: {"choices":[{"delta":{"content":"Hel"}}]}', body)
        self.assertIn('data: {"choices":[{"delta":{"content":"lo"}}]}', body)
        self.assertNotIn("keep-alive", body)

    def test_stream_stops_at_done(self):
        body = self._post().text
        self.assertIn("data: [DONE]", body)
        self.assertNotIn("ignored after done", body)

    def test_request_asks_the_upstream_to_stream(self):
        self._post()
        self.assertTrue(FakeStreamClient.last_payload["stream"])
        self.assertEqual(
            FakeStreamClient.last_payload["messages"], [{"role": "user", "content": "hi"}]
        )


if __name__ == "__main__":
    unittest.main()
