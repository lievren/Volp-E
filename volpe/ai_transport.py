"""Optional async transports, bounded replies, fixed OpenAI hosts, no redirects."""

import asyncio
import json
import time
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
        # The sync facade uses separate event loops. Only cache the verified
        # trust context, never a client, socket, header or event loop.
        self._idle_tls = deque(maxlen=1)

    @asynccontextmanager
    async def _client(self, httpx, timeout):
        # Exclusive checkout even when a service probe overlaps a voice turn.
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
                async with client.stream("GET" if model_probe else "POST", "https://api.openai.com/v1" + path,
                        headers={"Authorization": "Bearer " + key}, json=payload, files=files, data=data) as response:
                    if response.status_code != 200:
                        value = response.headers.get("retry-after", "0")
                        delay = float(value) if value.replace(".", "", 1).isdigit() else 0
                        raise ProviderHTTPError(response.status_code, min(delay, 5.0))
                    if on_delta is not None and "text/event-stream" in response.headers.get("content-type", ""):
                        from .voice_stream import read_events
                        async for event in read_events(response):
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
        except (httpx.TimeoutException, httpx.NetworkError):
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
