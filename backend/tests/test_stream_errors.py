"""Offline tests for what the stream route does when the upstream fails.

A failure inside the generator happens after the response has started, so it
cannot become an HTTP status. These check the client still gets a final event
with a reason instead of a stream that just stops.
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

GOOD_LINES = [
    'data: {"choices":[{"delta":{"content":"Hel"}}]}',
    "data: [DONE]",
]


class FakeResponse:
    def __init__(self, lines=None, status=200):
        self._lines = lines if lines is not None else GOOD_LINES
        self.status_code = status

    def raise_for_status(self):
        if self.status_code >= 400:
            request = httpx.Request("POST", main.NVIDIA_API_URL)
            response = httpx.Response(self.status_code, request=request, text="denied")
            raise httpx.HTTPStatusError("bad status", request=request, response=response)

    async def aiter_lines(self):
        for line in self._lines:
            yield line


class FakeContext:
    def __init__(self, response):
        self._response = response

    async def __aenter__(self):
        return self._response

    async def __aexit__(self, *exc):
        return False


class FakeClient:
    response = FakeResponse()

    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    def stream(self, method, url, headers=None, json=None):
        return FakeContext(FakeClient.response)


class StreamErrorTests(unittest.TestCase):
    def setUp(self):
        FakeClient.response = FakeResponse()
        self.client = TestClient(main.app)

    def post(self):
        with mock.patch.object(main.httpx, "AsyncClient", FakeClient):
            return self.client.post(
                "/api/chat/stream",
                json={"messages": [{"role": "user", "content": "hi"}]},
            )

    def test_an_upstream_error_status_is_reported_as_an_event(self):
        FakeClient.response = FakeResponse(status=429)
        body = self.post().text
        self.assertIn('"error"', body)
        self.assertIn("429", body)
        self.assertIn("data: [DONE]", body)

    def test_a_network_failure_is_reported_as_an_event(self):
        class Exploding(FakeResponse):
            async def aiter_lines(self):
                raise httpx.ConnectError("no route to host")
                yield  # pragma: no cover

        FakeClient.response = Exploding()
        body = self.post().text
        self.assertIn("Stream failed", body)
        self.assertIn("data: [DONE]", body)

    def test_a_good_stream_still_ends_with_a_single_done(self):
        body = self.post().text
        self.assertEqual(body.count("data: [DONE]"), 1)
        self.assertNotIn('"error"', body)

    def test_the_error_event_is_valid_json(self):
        import json

        FakeClient.response = FakeResponse(status=500)
        body = self.post().text
        line = [l for l in body.splitlines() if '"error"' in l][0]
        payload = json.loads(line[len("data: "):])
        self.assertIn("error", payload)


if __name__ == "__main__":
    unittest.main()
