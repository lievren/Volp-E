"""Loopback only. No microphone, API credentials or paid requests."""
import asyncio
import contextvars
import importlib.util
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from unittest.mock import patch

from volpe.ai_transport import HttpxTransport, cancellable
from volpe.voice_stream import read_events
from volpe.ai_types import ProviderUnavailable, TurnCancelled


@unittest.skipUnless(importlib.util.find_spec("httpx"), "optional httpx")
class PoolTests(unittest.TestCase):
    def setUp(self):
        self.pool = HttpxTransport()
        self.addCleanup(self.pool.close)

    def test_one_socket_across_stt_stream_and_next_turn(self):
        import httpx
        requests = []
        trace = contextvars.ContextVar("test_turn")
        observed = []

        class Handler(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *args):
                pass

            def do_POST(self):
                self.rfile.read(int(self.headers.get("Content-Length", 0)))
                requests.append((self.client_address, self.headers.get("Cookie"),
                                 self.headers.get("Authorization")))
                stream = self.path.endswith("responses")
                body = (b'data: {"type":"response.output_text.delta","delta":"hello"}\n\n'
                        b'data: {"type":"response.completed","response":{"ok":true}}\n\n'
                        b'data: [DONE]\n\n' if stream else b'{"ok":true}')
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream" if stream else "application/json")
                self.send_header("Set-Cookie", "session=test")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.addCleanup(server.server_close)
        threading.Thread(target=server.serve_forever, daemon=True).start()
        self.addCleanup(server.shutdown)
        self.addCleanup(self.pool.close)

        class LocalClient(httpx.AsyncClient):
            def stream(self, method, url, **kwargs):
                local = url.replace("https://api.openai.com", "http://127.0.0.1:%d" % server.server_port)
                return super().stream(method, local, **kwargs)

        def delta(value):
            observed.append((trace.get(), value))

        with patch.object(httpx, "AsyncClient", LocalClient):
            for i, path in enumerate(("/audio/transcriptions", "/responses", "/audio/transcriptions")):
                trace.set(i)
                result = self.pool.run_sync(lambda: self.pool.request(
                    path, key=str(i), timeout=3, payload={}, on_delta=delta))
                self.assertEqual(result, {"ok": True})
        self.assertEqual(observed, [(1, "hello")])
        self.assertEqual(len(set(address for address, _, _ in requests)), 1)
        self.assertEqual([(c, a) for _, c, a in requests],
                         [(None, "Bearer %d" % i) for i in range(3)])
        self.pool.close()
        self.assertTrue(self.pool._shared.is_closed)
        self.assertFalse(self.pool._worker.is_alive())
        with self.assertRaises(ProviderUnavailable):
            self.pool.run_sync(lambda: asyncio.sleep(0))

    def test_interruption_cleans_up_before_next_call(self):
        cancelled = threading.Event()
        finished = threading.Event()

        async def wait():
            try:
                cancelled.set()
                await asyncio.sleep(4)
            finally:
                finished.set()

        with self.assertRaises(TurnCancelled):
            self.pool.run_sync(lambda: cancellable(wait(), cancelled, 2))
        self.assertTrue(finished.is_set())
        self.assertEqual(self.pool.run_sync(lambda: asyncio.sleep(0, result=7)), 7)

    def test_stale_connection_no_post_replay(self):
        import httpx
        calls = []

        def fail(request):
            calls.append(request.url.path)
            raise httpx.RemoteProtocolError("closed")

        client = httpx.AsyncClient(transport=httpx.MockTransport(fail))
        with patch.object(httpx, "AsyncClient", return_value=client):
            with self.assertRaises(ProviderUnavailable):
                self.pool.run_sync(lambda: self.pool.request("/responses", key="dummy", timeout=1))
        self.assertEqual(calls, ["/v1/responses"])


class TrailerTests(unittest.IsolatedAsyncioTestCase):
    async def test_completed_reply_survives_stalled_or_broken_trailer(self):
        for stall in (False, True):
            class Response:
                async def aiter_bytes(self):
                    yield b'data: {"type":"response.completed","response":{"ok":true}}\n\n'
                    if stall:
                        await asyncio.sleep(5)
                    raise OSError("truncated trailer")

            events = read_events(Response())
            event = await asyncio.wait_for(events.__anext__(), 1)
            self.assertTrue(event["response"]["ok"])
            await events.aclose()
