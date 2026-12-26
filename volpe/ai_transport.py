"""Optional async transports, bounded replies, fixed OpenAI hosts, no redirects."""

import asyncio
import json
import time
import threading
import logging
import re
from collections import deque
from contextlib import asynccontextmanager

from .ai_types import ProviderHTTPError, ProviderProtocolError, ProviderUnavailable, TurnCancelled


async def cancellable(awaitable, cancelled, timeout):
    task = asyncio.ensure_future(awaitable)
    deadline = time.monotonic() + timeout
    try:
        while True:
            if cancelled is not None and cancelled.is_set():
                raise TurnCancelled("turn_interrupted")
            remaining = deadline - time.monotonic()
            if remaining <= 0:
                raise ProviderUnavailable("provider_deadline")
            done, _ = await asyncio.wait({task}, timeout=min(0.05, remaining))
            if done:
                if cancelled is not None and cancelled.is_set():
                    raise TurnCancelled("turn_interrupted")
                return task.result()
    finally:
        if not task.done():
            task.cancel()
        await asyncio.gather(task, return_exceptions=True)


class HttpxTransport:
    def __init__(self):
        self._idle_tls = deque(maxlen=1)
        self._lock = threading.Lock()
        self._loop = self._worker = self._shared = None
        self._closed = False

    def run_sync(self, factory):
        """Keep the Pi's HTTP connections on one loop across caller threads."""
        try:
            asyncio.get_running_loop()
        except RuntimeError:
            pass
        else:
            raise ProviderUnavailable("use_async_provider_methods_inside_event_loop")
        with self._lock:
            if self._closed:
                raise ProviderUnavailable("transport_closed")
            if self._loop is None:
                self._loop = asyncio.new_event_loop()
                self._worker = threading.Thread(target=self._serve, name="volpe-https", daemon=True)
                self._worker.start()
            future = asyncio.run_coroutine_threadsafe(factory(), self._loop)
        return future.result()

    def _serve(self):
        loop = self._loop
        asyncio.set_event_loop(loop)
        try:
            loop.run_forever()
        finally:
            try:
                tasks = asyncio.all_tasks(loop)
                for task in tasks:
                    task.cancel()
                loop.run_until_complete(asyncio.gather(*tasks, return_exceptions=True))
                if self._shared is not None:
                    loop.run_until_complete(self._shared.aclose())
                loop.run_until_complete(loop.shutdown_asyncgens())
                loop.run_until_complete(loop.shutdown_default_executor())
            finally:
                loop.close()

    def close(self):
        with self._lock:
            if not self._closed and self._loop is not None:
                self._loop.call_soon_threadsafe(self._loop.stop)
            self._closed = True
        if self._worker is not None:
            self._worker.join(timeout=5)
            if self._worker.is_alive():
                raise RuntimeError("HTTPS worker still stopping")

    @staticmethod
    async def _no_cookies(request):
        request.headers.pop("cookie", None)

    @asynccontextmanager
    async def _client(self, httpx, timeout):
        if asyncio.get_running_loop() is self._loop:
            if self._shared is None:
                self._shared = httpx.AsyncClient(
                    verify=True, trust_env=False, follow_redirects=False,
                    event_hooks={"request": [self._no_cookies]},
                    limits=httpx.Limits(max_connections=2, max_keepalive_connections=1,
                                        keepalive_expiry=25))
            try:
                yield self._shared
            finally:
                self._shared.cookies.clear()
            return
        # Direct async callers own their loop; never transfer a socket across loops.
        try:
            context = self._idle_tls.pop()
        except IndexError:
            context = httpx.create_ssl_context(trust_env=False)
        try:
            async with httpx.AsyncClient(verify=context, timeout=timeout, follow_redirects=False,
                                         trust_env=False, limits=httpx.Limits(
                                             max_connections=2, max_keepalive_connections=0)) as client:
                yield client
        finally:
            self._idle_tls.append(context)

    async def request(self, path, *, key, timeout, payload=None, files=None, data=None, on_delta=None):
        model_probe = re.fullmatch(r"/models/[A-Za-z0-9_.-]{1,100}", path) is not None
        if path not in {"/responses", "/audio/transcriptions"} and not model_probe:
            raise ValueError("unsupported OpenAI route")
        try:
            import httpx
        except ImportError:
            raise ProviderUnavailable("install_requirements_ai") from None
        try:
            async with self._client(httpx, timeout) as client:
                connected = False
                async def trace(event, info):
                    nonlocal connected
                    if event == "connection.connect_tcp.started":
                        connected = True

                async with client.stream("GET" if model_probe else "POST", "https://api.openai.com/v1" + path,
                        headers={"Authorization": "Bearer " + key}, json=payload, files=files, data=data,
                        timeout=timeout, extensions={"trace": trace}) as response:
                    if not model_probe and "network_stream" in response.extensions:
                        logging.getLogger(__name__).info("cloud_https stage=%s connection=%s",
                            "response" if path == "/responses" else "stt", "new" if connected else "reused")
                    if response.status_code != 200:
                        value = response.headers.get("retry-after", "0")
                        delay = float(value) if value.replace(".", "", 1).isdigit() else 0
                        raise ProviderHTTPError(response.status_code, min(delay, 5.0))
                    if on_delta is not None and "text/event-stream" in response.headers.get("content-type", ""):
                        from .voice_stream import read_events
                        async for event in read_events(response, trailer_errors=(httpx.TransportError, OSError)):
                            kind = event.get("type")
                            if kind == "response.output_text.delta":
                                on_delta(event.get("delta"))
                            elif kind in ("response.completed", "response.incomplete"):
                                return event["response"]
                            elif kind in ("response.failed", "error", "response.refusal.delta"):
                                raise ProviderProtocolError("stream_failed")
                    body = bytearray()
                    async for chunk in response.aiter_bytes(chunk_size=4096):
                        body.extend(chunk)
                        if len(body) > 65536:
                            raise ProviderProtocolError("provider_response_too_large")
                    result = json.loads(body)
                    if not isinstance(result, dict):
                        raise ProviderProtocolError("provider_response_not_object")
                    return result
        except (httpx.TimeoutException, httpx.NetworkError, httpx.RemoteProtocolError):
            raise ProviderUnavailable("provider_network_error") from None
        except (ValueError, UnicodeError):
            raise ProviderProtocolError("provider_invalid_json") from None


def websocket_connection(model, key, timeout):
    # GHSA-6m5v-9gmr-5665: max_size/max_queue alone do not bound empty
    # fragmented messages. Patched websockets requires Python >=3.11.
    # On the Pi's Python 3.9 keep REST conversation/STT and local TTS available.
    from importlib.metadata import version, PackageNotFoundError
    try:
        installed = version('websockets')
        parts = tuple(int(part) for part in installed.split('.'))
    except (PackageNotFoundError, ValueError):
        raise ProviderUnavailable('patched_websockets_required') from None
    if parts < (17, 4):
        raise ProviderUnavailable('patched_websockets_required')
    try:
        from websockets.asyncio.client import connect
    except ImportError:
        raise ProviderUnavailable("install_requirements_ai") from None
    return connect("wss://api.openai.com/v1/realtime?model=" + model,
                   additional_headers={"Authorization": "Bearer " + key},
                   open_timeout=timeout, close_timeout=1, max_size=1048576,
                   max_queue=4, proxy=None)
