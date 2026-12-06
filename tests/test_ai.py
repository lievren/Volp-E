"""Provider-independent tests: no key, paid API, hardware or live Internet required."""

import asyncio
import base64
import contextlib
import importlib.util
import io
import json
import os
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from dataclasses import replace
from datetime import datetime, timezone
from pathlib import Path
from unittest.mock import Mock, patch

from volpe.ai import ProviderRouter
from volpe.ai_budget import UsageBudget
from volpe.ai_diagnostic import main as diagnostic
from volpe.ai_personality import VOLPE_PERSONALITY
from volpe.ai_settings import OpenAISettings
from volpe.ai_transport import HttpxTransport
from volpe.ai_types import (AIReply, BudgetExceeded, ProviderHTTPError,
                            ProviderProtocolError, ProviderUnavailable, SpeechAudio, TurnCancelled)
from volpe.audio import AudioManager
from volpe.audio_segments import SpeechSegment
from volpe.config import load_config
from volpe.core import BrainCore
from volpe.fake_provider import FakeProvider
from volpe.openai_provider import OpenAIProvider


ROOT = Path(__file__).resolve().parents[1]
MESSAGES = [{"role": "system", "content": VOLPE_PERSONALITY},
            {"role": "system", "content": "État capteur actuel: inconnu"},
            {"role": "user", "content": "Bonjour"}]


def response(text="Salut ! Tu prépares quoi ?", expression="CURIOUS", **changes):
    data = {"status": "completed", "output": [{"type": "message", "content": [
        {"type": "output_text", "text": json.dumps({"text": text, "expression": expression})}]}],
        "usage": {"input_tokens": 100, "output_tokens": 20}}
    data.update(changes)
    return data


class FakeTransport:
    def __init__(self, *results):
        self.results = list(results or [response()])
        self.calls = []

    async def request(self, path, **kwargs):
        self.calls.append((path, kwargs))
        result = self.results.pop(0)
        if isinstance(result, Exception):
            raise result
        return result


class FakeSocket:
    def __init__(self, text="Bonjour", pcm=b"\0\0" * 240):
        self.events = [{"type": "session.created"}, {"type": "session.updated"},
            {"type": "response.output_audio.delta", "delta": base64.b64encode(pcm).decode()},
            {"type": "response.output_audio_transcript.done", "transcript": text},
            {"type": "response.done", "response": {"status": "completed", "usage": {"input_tokens": 20, "output_tokens": 30}}}]
        self.sent = []
        self.closed = False

    async def __aenter__(self):
        return self

    async def __aexit__(self, *args):
        self.closed = True

    async def send(self, value):
        self.sent.append(json.loads(value))

    async def recv(self):
        if not self.events:
            await asyncio.sleep(60)
        return json.dumps(self.events.pop(0))


class BudgetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "usage.db"

    def budget(self, **changes):
        budget = UsageBudget(self.path, replace(OpenAISettings(), **changes))
        self.addCleanup(budget.close)
        return budget

    def test_budget_persists_and_denied_call_does_not_increment(self):
        settings = replace(OpenAISettings(), daily_usd=0.05, monthly_usd=0.1)
        first = UsageBudget(self.path, settings)
        first.reserve(0.03)
        first.close()
        second = UsageBudget(self.path, settings)
        self.addCleanup(second.close)
        with self.assertRaises(BudgetExceeded):
            second.reserve(0.03)
        self.assertEqual(second.snapshot()["requests_today"], 1)
        self.assertEqual(second.snapshot()["reserved_usd_today"], 0.03)

    def test_atomic_budget_across_two_connections(self):
        settings = replace(OpenAISettings(), daily_usd=0.05)
        budgets = [UsageBudget(self.path, settings) for _ in range(2)]
        def spend(index):
            try:
                budgets[index % 2].reserve(0.01)
                return True
            except BudgetExceeded:
                return False
        try:
            with ThreadPoolExecutor(max_workers=8) as pool:
                accepted = list(pool.map(spend, range(20)))
            self.assertEqual(sum(accepted), 5)
        finally:
            for budget in budgets:
                budget.close()

    def test_rate_tokens_audio_and_request_caps(self):
        for change, reservation in (({"requests_per_minute": 1}, {}),
                ({"requests_per_day": 1}, {}), ({"input_tokens_per_day": 1000}, {"input_tokens": 600}),
                ({"output_tokens_per_day": 1000}, {"output_tokens": 600}),
                ({"audio_seconds_per_day": 1}, {"audio_ms": 600})):
            with tempfile.TemporaryDirectory() as tmp:
                budget = UsageBudget(Path(tmp) / "u.db", replace(OpenAISettings(), **change))
                try:
                    budget.reserve(0.001, **reservation)
                    with self.assertRaises(BudgetExceeded):
                        budget.reserve(0.001, **reservation)
                finally:
                    budget.close()

    def test_month_budget_survives_day_boundary(self):
        now = [datetime(2026, 11, 15, tzinfo=timezone.utc).timestamp()]
        settings = replace(OpenAISettings(), daily_usd=0.05, monthly_usd=0.05)
        budget = UsageBudget(self.path, settings, clock=lambda: now[0])
        self.addCleanup(budget.close)
        budget.reserve(0.03)
        now[0] += 86400
        with self.assertRaises(BudgetExceeded):
            budget.reserve(0.03)
        now[0] = datetime(2026, 12, 1, tzinfo=timezone.utc).timestamp()
        budget.reserve(0.03)

    def test_review_block_survives_restart(self):
        budget = self.budget()
        budget.block()
        self.assertTrue(budget.snapshot()["blocked"])
        with self.assertRaises(BudgetExceeded):
            budget.reserve(0.001)


class OpenAIProviderTests(unittest.IsolatedAsyncioTestCase):
    async def test_incomplete_token_cap_is_reported_without_retry_or_partial_json(self):
        transport = FakeTransport(response(status='incomplete',incomplete_details={'reason':'max_output_tokens'}))
        with self.assertRaises(ProviderProtocolError) as caught:
            await self.provider(transport).respond(MESSAGES)
        self.assertEqual(str(caught.exception),'response_length_limit')
        self.assertEqual(len(transport.calls),1)
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.env = patch.dict(os.environ, {"OPENAI_API_KEY": "test-only-placeholder"})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.settings = OpenAISettings()
        self.budget = UsageBudget(Path(self.tmp.name) / "usage.db", self.settings)
        self.addCleanup(self.budget.close)

    def provider(self, transport=None, settings=None, socket=None):
        return OpenAIProvider(settings or self.settings, self.budget,
                              transport or FakeTransport(), ws_connect=Mock(return_value=socket))

    async def test_responses_schema_store_and_usage(self):
        transport = FakeTransport()
        reply = await self.provider(transport).respond(MESSAGES)
        self.assertEqual(reply.expression, "CURIOUS")
        self.assertEqual(reply.input_tokens, 100)
        path, request = transport.calls[0]
        self.assertEqual(path, "/responses")
        body = request["payload"]
        self.assertFalse(body["store"])
        self.assertFalse(body["stream"])
        self.assertEqual(body["service_tier"], "default")
        self.assertEqual(body["reasoning"], {"effort": "none"})
        self.assertEqual(body["text"]["format"]["type"], "json_schema")
        self.assertNotIn("tools", body)
        self.assertEqual(self.budget.snapshot()["requests_today"], 1)

    async def test_missing_key_never_reserves_or_sends(self):
        transport = FakeTransport()
        with patch.dict(os.environ, {}, clear=True), self.assertRaises(ProviderUnavailable):
            await self.provider(transport).respond(MESSAGES)
        self.assertEqual(transport.calls, [])
        self.assertEqual(self.budget.snapshot()["requests_today"], 0)

    async def test_dangerous_or_malformed_reply_never_becomes_an_intent(self):
        for data in (response(expression="START"), response(expression="PWM:0:1500"),
                     response(expression=None),
                     response(status="incomplete"), response(output=[{"type": "message", "content": [{"type": "refusal"}]}]),
                     response(text="x" * 2001), response(output=[])):
            with self.subTest(data=str(data)[:70]), self.assertRaises(ProviderProtocolError):
                await self.provider(FakeTransport(data)).respond(MESSAGES)

    async def test_usage_exceeding_reservation_blocks_future_calls(self):
        with self.assertRaises(ProviderProtocolError):
            await self.provider(FakeTransport(response(usage={"input_tokens": 999999, "output_tokens": 20}))).respond(MESSAGES)
        self.assertTrue(self.budget.snapshot()["blocked"])

    async def test_429_retry_reserves_each_attempt(self):
        transport = FakeTransport(ProviderHTTPError(429), response())
        await self.provider(transport).respond(MESSAGES)
        self.assertEqual(len(transport.calls), 2)
        self.assertEqual(self.budget.snapshot()["requests_today"], 2)

    async def test_authentication_failure_not_retried(self):
        transport = FakeTransport(ProviderHTTPError(401))
        with self.assertRaises(ProviderHTTPError):
            await self.provider(transport).respond(MESSAGES)
        self.assertEqual(len(transport.calls), 1)

    async def test_pre_cancel_does_not_send_or_reserve(self):
        cancel = threading.Event()
        cancel.set()
        transport = FakeTransport()
        with self.assertRaises(TurnCancelled):
            await self.provider(transport).respond(MESSAGES, cancel)
        self.assertEqual(self.budget.snapshot()["requests_today"], 0)

    async def test_cancellation_closes_pending_exchange_without_refund(self):
        entered, closed = asyncio.Event(), asyncio.Event()
        class SlowTransport:
            async def request(self, *args, **kwargs):
                entered.set()
                try:
                    await asyncio.sleep(60)
                finally:
                    closed.set()
        cancel = threading.Event()
        task = asyncio.create_task(self.provider(SlowTransport()).respond(MESSAGES, cancel))
        await asyncio.wait_for(entered.wait(), 1)
        cancel.set()
        with self.assertRaises(TurnCancelled):
            await task
        self.assertTrue(closed.is_set())
        self.assertEqual(self.budget.snapshot()["requests_today"], 1)

    async def test_total_deadline_and_concurrency_bound(self):
        class SlowTransport:
            async def request(self, *args, **kwargs):
                await asyncio.sleep(60)
        provider = self.provider(SlowTransport(), settings=replace(self.settings, request_timeout=0.1))
        first = asyncio.create_task(provider.respond(MESSAGES))
        second = asyncio.create_task(provider.respond(MESSAGES))
        await asyncio.sleep(0.01)
        with self.assertRaises(ProviderUnavailable):
            await provider.respond(MESSAGES)
        results = await asyncio.gather(first, second, return_exceptions=True)
        self.assertTrue(all(isinstance(item, ProviderUnavailable) for item in results))

    async def test_cancellation_waits_for_bounded_budget_handoff(self):
        entered, release = threading.Event(), threading.Event()
        def reserve(*args):
            entered.set()
            release.wait(2)
        transport = FakeTransport()
        provider = self.provider(transport)
        cancel = threading.Event()
        with patch.object(self.budget, "reserve", side_effect=reserve):
            task = asyncio.create_task(provider.respond(MESSAGES, cancel))
            self.assertTrue(await asyncio.to_thread(entered.wait, 1))
            cancel.set()
            await asyncio.sleep(0.1)
            self.assertFalse(task.done())
            release.set()
            with self.assertRaises(TurnCancelled):
                await task
        self.assertEqual(transport.calls, [])

    async def test_context_trim_preserves_personality_current_state_and_user(self):
        transport = FakeTransport()
        settings = replace(self.settings, max_input_bytes=2000)
        messages = [{"role": "system", "content": "personality"},
                    {"role": "system", "content": "old facts" * 1000},
                    {"role": "assistant", "content": "old response"}, *MESSAGES[-2:]]
        await self.provider(transport, settings).respond(messages)
        actual = transport.calls[0][1]["payload"]["input"]
        self.assertEqual(actual[0]["content"], "personality")
        self.assertEqual(actual[-2:], MESSAGES[-2:])

    async def test_transcription_is_segment_only_and_disabled_by_default(self):
        segment = SpeechSegment(b"\0\0" * 16000, 16000, 1000, 0, "silence")
        with self.assertRaises(ProviderUnavailable):
            await self.provider().transcribe(segment)
        transport = FakeTransport({"text": "Bonjour", "languages": [{"code": "fr"}]})
        provider = self.provider(transport, replace(self.settings, stt_enabled=True))
        self.assertEqual(await provider.transcribe(segment), "Bonjour")
        path, data = transport.calls[0]
        self.assertEqual(path, "/audio/transcriptions")
        self.assertEqual(data["data"]["languages[]"], "fr")
        self.assertNotIn("language", data["data"])
        self.assertTrue(data["files"]["file"][1].startswith(b"RIFF"))

    async def test_realtime_synthesis_has_no_microphone_stream_and_closes(self):
        socket = FakeSocket()
        provider = self.provider(settings=replace(self.settings, tts_enabled=True), socket=socket)
        audio = await provider.synthesize("Bonjour")
        self.assertEqual(audio.sample_rate, 24000)
        self.assertTrue(socket.closed)
        self.assertEqual([e["type"] for e in socket.sent], ["session.update", "response.create"])
        self.assertFalse(any("input_audio_buffer" in e["type"] for e in socket.sent))
        self.assertEqual(socket.sent[1]["response"]["conversation"], "none")

    async def test_speech_reformulation_or_truncation_is_not_played(self):
        socket = FakeSocket(text="Bonjour, j'ai ajouté une opinion")
        with self.assertRaises(ProviderProtocolError):
            await self.provider(settings=replace(self.settings, tts_enabled=True), socket=socket).synthesize("Bonjour")
        self.assertTrue(socket.closed)
        with self.assertRaises(ProviderUnavailable):
            await self.provider().synthesize("Bonjour")

    async def test_speech_cancel_sends_cancel_and_closes_websocket(self):
        entered = asyncio.Event()
        class SlowSocket(FakeSocket):
            async def recv(self):
                if self.events and self.events[0].get("type") == "response.output_audio.delta":
                    entered.set()
                    await asyncio.sleep(60)
                return await super().recv()
        socket = SlowSocket()
        cancel = threading.Event()
        provider = self.provider(settings=replace(self.settings, tts_enabled=True), socket=socket)
        task = asyncio.create_task(provider.synthesize("Bonjour", cancel))
        await asyncio.wait_for(entered.wait(), 1)
        cancel.set()
        with self.assertRaises(TurnCancelled):
            await task
        self.assertTrue(socket.closed)
        self.assertIn({"type": "response.cancel"}, socket.sent)

    async def test_speech_output_is_bounded_before_playback(self):
        socket = FakeSocket(pcm=b"\0\0" * 480001)
        with self.assertRaises(ProviderProtocolError):
            await self.provider(settings=replace(self.settings, tts_enabled=True), socket=socket).synthesize("Bonjour")
        self.assertTrue(socket.closed)


class CoreAndFakeTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.config = replace(load_config(ROOT / "config/pi-core.json"),
                              memory_path=Path(self.tmp.name) / "memory.db", ai_provider="fake", eyes_simulation=True)
        self.core = BrainCore.from_config(self.config)
        self.addCleanup(self.core.close)

    async def test_fake_text_is_functional_and_history_survives_next_turn(self):
        first = await self.core.chat_async("Bonjour")
        self.assertEqual(first["source"], "fake")
        await self.core.chat_async("Et pourquoi ?")
        self.assertEqual(len(self.core.memory.messages()), 4)
        self.assertEqual(self.core.provider.cloud.calls, 2)

    async def test_interrupted_turn_is_not_committed_and_next_turn_resumes(self):
        await self.core.chat_async("Premier échange")
        before = self.core.memory.messages()
        entered = threading.Event()
        original = self.core.provider.cloud.respond
        async def slow(messages, cancelled=None):
            entered.set()
            await asyncio.sleep(0.2)
            return await original(messages, cancelled)
        self.core.provider.cloud.respond = slow
        task = asyncio.create_task(self.core.chat_async("Tour à interrompre"))
        await asyncio.to_thread(entered.wait, 1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertEqual(self.core.memory.messages(), before)
        self.core.provider.cloud.respond = original
        self.assertEqual((await self.core.chat_async("On reprend"))["source"], "fake")

    async def test_intents_need_explicit_enable_and_active_eyes(self):
        self.core.eyes.expression = Mock(return_value="OK:EXPR")
        await self.core.chat_async("Bonjour")
        self.core.eyes.expression.assert_not_called()
        self.core._expressions_enabled = True
        await self.core.chat_async("Encore")
        self.core.eyes.expression.assert_not_called()
        self.core.eyes.start()
        await self.core.chat_async("Que préfères-tu ?")
        self.core.eyes.expression.assert_called_once_with("CURIOUS")
        with self.assertRaises(ValueError):
            self.core.behavior.apply_expression_intent("START", self.core.eyes)

    async def test_capabilities_attach_from_config_without_live_api(self):
        self.assertIsNone(self.core.audio.segment_transcriber)
        self.assertIsNone(self.core.audio._synthesizer)
        config = replace(self.config, memory_path=Path(self.tmp.name) / "other.db",
                         openai=replace(self.config.openai, stt_enabled=True, tts_enabled=True))
        other = BrainCore.from_config(config)
        try:
            self.assertIs(other.audio.segment_transcriber.provider, other.provider.cloud)
            self.assertIs(other.audio._synthesizer.provider, other.provider.cloud)
            self.assertIs(other.audio.segment_transcriber.controller, other.offline)
        finally:
            other.close()

    async def test_pre_cancelled_voice_never_synthesizes(self):
        synth = Mock()
        audio = AudioManager(enabled=True, runner=Mock())
        audio.attach_synthesizer(synth)
        cancel = threading.Event()
        cancel.set()
        self.assertEqual(audio.speak("Salut", cancelled=cancel), "interrupted")
        synth.synthesize_sync.assert_not_called()


class ConfigurationAndTransportTests(unittest.TestCase):
    @unittest.skipUnless(importlib.util.find_spec("httpx"), "optional httpx dependency not installed")
    def test_service_probe_uses_authenticated_get_without_conversation_body(self):
        import httpx
        original = httpx.AsyncClient
        requests = []
        def handler(request):
            requests.append(request)
            return httpx.Response(200, json={"id": "test-model", "object": "model"})
        def client(**kwargs):
            return original(transport=httpx.MockTransport(handler), **kwargs)
        async def run():
            with patch("httpx.AsyncClient", side_effect=client):
                result = await HttpxTransport().request("/models/test-model", key="test-only", timeout=1)
                self.assertEqual(result["object"], "model")
        asyncio.run(run())
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0].method, "GET")
        self.assertEqual(requests[0].content, b"")
        self.assertEqual(requests[0].url.host, "api.openai.com")
        self.assertEqual(requests[0].headers["authorization"], "Bearer test-only")

    def test_settings_validation(self):
        for changes in ({"daily_usd": 0}, {"monthly_usd": float("nan")},
                        {"per_request_usd": 1}, {"retry_attempts": 0},
                        {"max_output_tokens": 999999}, {"stt_enabled": "true"},
                        {"key_env": "secret\nheader"}, {"request_timeout": 100}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(OpenAISettings(), **changes)

    def test_fake_diagnostic_needs_no_credentials_or_hardware(self):
        output = io.StringIO()
        with patch.dict(os.environ, {}, clear=True), contextlib.redirect_stdout(output):
            self.assertEqual(diagnostic(["--fake", "--text", "Bonjour"]), 0)
        self.assertEqual(json.loads(output.getvalue())["source"], "fake")

    @unittest.skipUnless(importlib.util.find_spec("httpx"), "optional httpx dependency not installed")
    def test_real_http_transport_with_fake_server_never_follows_redirects(self):
        import httpx
        original = httpx.AsyncClient
        requests = []
        def handler(request):
            requests.append(request)
            return httpx.Response(307, headers={"Location": "https://untrusted.example/"})
        def client(**kwargs):
            return original(transport=httpx.MockTransport(handler), **kwargs)
        async def run():
            with patch("httpx.AsyncClient", side_effect=client):
                with self.assertRaises(ProviderHTTPError):
                    await HttpxTransport().request("/responses", key="test-only", timeout=1, payload={})
        asyncio.run(run())
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0].url.host, "api.openai.com")

    @unittest.skipUnless(importlib.util.find_spec("httpx"), "optional httpx dependency not installed")
    def test_transport_limits_body_and_does_not_expose_error_body(self):
        import httpx
        original = httpx.AsyncClient
        async def run(status, body, error):
            def client(**kwargs):
                return original(transport=httpx.MockTransport(lambda request: httpx.Response(status, content=body)), **kwargs)
            with patch("httpx.AsyncClient", side_effect=client), self.assertRaises(error) as failure:
                await HttpxTransport().request("/responses", key="test-key", timeout=1, payload={})
            self.assertNotIn("PRIVATE", str(failure.exception))
        asyncio.run(run(500, b"PRIVATE", ProviderHTTPError))
        asyncio.run(run(200, b"x" * 65537, ProviderProtocolError))


if __name__ == "__main__":
    unittest.main()
