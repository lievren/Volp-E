"""In-process fixtures only. No real key, cloud, sound, serial port or microphone."""
import asyncio
import importlib.util
import json
import tempfile
import threading
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from volpe.ai_types import ProviderProtocolError, TurnCancelled
from volpe.config import load_config
from volpe.core import BrainCore
from volpe.voice_stream import read_events, VoiceDeltas


class Bytes:
    def __init__(self, chunks):
        self.chunks = chunks

    async def aiter_bytes(self):
        for chunk in self.chunks:
            yield chunk


class Parsing(unittest.IsolatedAsyncioTestCase):
    async def test_fragmented_utf8_crlf_and_keepalive(self):
        raw = ': ping\r\n\r\ndata: {"delta":\r\ndata: "été"}\r\n\r\n'.encode()
        events = read_events(Bytes([bytes([b]) for b in raw]))
        self.assertEqual(await events.__anext__(), {"delta": "été"})
        with self.assertRaises(ProviderProtocolError):
            await events.__anext__()

    async def test_bound_and_missing_completion(self):
        for data in (b"x" * 524289, b"data: [DONE]\n\n", b""):
            with self.assertRaises(ProviderProtocolError):
                await read_events(Bytes([data])).__anext__()

    async def test_split_escapes_and_mismatched_end(self):
        output = Mock(first="")
        output.start.side_effect = lambda text: setattr(output, "first", text)
        parser = VoiceDeltas(output)
        first = 'Il dit "été" à Volp-E ! 🦊'
        raw = json.dumps(dict(first=first, rest="Et toi ?", expression="HAPPY"))
        for c in raw:
            parser.feed(c)
        output.start.assert_called_once_with(first)
        self.assertEqual(parser.validate(raw)["text"], first + " Et toi ?")
        with self.assertRaises(ProviderProtocolError):
            parser.validate(raw + " ")


@unittest.skipUnless(importlib.util.find_spec("httpx"), "optional httpx")
class Dialogue(unittest.TestCase):
    def setUp(self):
        import httpx
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        cfg = replace(load_config(Path(__file__).resolve().parents[1] / "config/pi-core.json"),
                      memory_path=Path(tmp.name)/"memory.db", ai_budget_path=Path(tmp.name)/"usage.db",
                      ai_provider="openai", eyes_simulation=True, audio_enabled=True, audio_silent=False,
                      audio_output_device="plughw:CARD=Headphones,DEV=0")
        self.core = BrainCore.from_config(cfg)
        self.addCleanup(self.core.close)
        self.core.provider.cloud._key = lambda: "fixture"
        self.played = []
        self.started = threading.Event()
        self.calls = []
        self.rest = "La suite arrive."
        self.failure = None
        self.first = "Je commence !"
        self.core.audio.speak = self.speak
        owner = self

        class Stream(httpx.AsyncByteStream):
            async def __aiter__(self):
                record = dict(first=owner.first, rest=owner.rest, expression="HAPPY")
                raw = json.dumps(record)
                def event(kind, **data):
                    return ("data: " + json.dumps(dict(type=kind, **data)) + "\n\n").encode()

                if owner.failure == "early":
                    return
                cut = raw.index('"rest"')
                yield event("response.output_text.delta", delta=raw[:cut])
                # A buffered implementation would deadlock here until timeout.
                if not await asyncio.to_thread(owner.started.wait, 2):
                    return
                await asyncio.sleep(0.04)  # Simulate generation beyond a Windows clock tick.
                if owner.failure == "disconnect":
                    return
                if owner.failure == "interrupt":
                    owner.core.interrupt()
                    await asyncio.sleep(5)
                yield event("response.output_text.delta", delta=raw[cut:])
                if owner.failure == "mismatch":
                    raw = raw.replace("HAPPY", "TIRED")
                yield event("response.completed", response=owner.final(raw))

        def handler(request):
            body = json.loads(request.content)
            self.calls.append(body["stream"])
            if not body["stream"]:
                return httpx.Response(200, json=self.final(json.dumps(dict(text="En entier.", expression="NONE"))))
            return httpx.Response(200, headers={"content-type": "text/event-stream; charset=utf-8"}, stream=Stream())

        original = httpx.AsyncClient
        client = patch("httpx.AsyncClient", side_effect=lambda **kw: original(
            transport=httpx.MockTransport(handler), **kw))
        client.start()
        self.addCleanup(client.stop)

    @staticmethod
    def final(raw):
        return dict(status="completed", usage=dict(input_tokens=10, output_tokens=20),
                    output=[dict(type="message", content=[dict(type="output_text", text=raw)])])

    def speak(self, text, cancelled, **kw):
        self.played.append(text)
        self.core.performance.mark("playback_launch")
        self.started.set()
        if self.failure:
            return "interrupted" if cancelled.wait(2) else "spoken"
        return "spoken"

    def ask(self):
        return self.core.chat("Explique les saisons.", speak=True)

    def test_audio_precedes_completion_single_call_and_commit(self):
        answer = self.ask()
        self.assertEqual(self.calls, [True])
        self.assertEqual(self.played, [self.first, self.rest])
        self.assertEqual(answer["text"], " ".join(self.played))
        self.assertEqual(len(self.core.memory.messages()), 2)
        stats = self.core.performance.snapshot()["stats"]
        self.assertEqual(stats["first_token"]["count"], 1)
        self.assertGreater(stats["playback_before_completion"]["median_ms"], 0)

    def test_no_repeat_short_turn(self):
        self.rest = ""
        self.assertEqual(self.ask()["audio"], "spoken")
        self.assertEqual(self.played, [self.first])

    def test_total_duration_limit(self):
        from volpe.voice_stream import EarlySpeech
        speech = EarlySpeech(self.core, threading.Event())
        self.assertTrue(speech.reserve_clip(1))
        self.assertFalse(speech.reserve_clip(self.core.audio.local_tts_max_seconds))
        self.assertTrue(speech.reserve_clip(self.core.audio.local_tts_max_seconds-1))

    def test_failure_before_start_local_fallback(self):
        self.failure = "early"
        self.core.audio.speak = Mock(return_value="spoken")
        self.assertEqual(self.ask()["source"], "offline")
        self.core.audio.speak.assert_called_once()

    def check_abort(self, reason):
        self.failure = reason
        with self.assertRaises(TurnCancelled):
            self.ask()
        self.assertEqual(self.played, [self.first])
        self.assertEqual(self.calls, [True])
        self.assertEqual(self.core.memory.messages(), [])
        self.assertEqual(self.core.state, "idle")
        self.assertFalse(any(t.name == "volpe-first" for t in threading.enumerate()))

    def test_interruption(self):
        self.check_abort("interrupt")
        self.failure = None
        self.assertEqual(self.ask()["source"], "cloud")

    def test_late_disconnect(self):
        self.check_abort("disconnect")

    def test_reject_changed_final(self):
        self.check_abort("mismatch")

    def test_text_and_switch_use_original_path(self):
        self.core.chat("Pourquoi ?")
        self.core._progressive_voice = False
        self.ask()
        self.assertEqual(self.calls, [False, False])
        self.assertEqual(self.played, ["En entier."])
