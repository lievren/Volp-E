"""No remote requests, voice capture or playback."""
import asyncio
import importlib.util
import math
import ssl
import struct
import unittest
from unittest.mock import patch

from volpe import mouth_audio
from volpe.ai_transport import HttpxTransport
from volpe.performance import ConversationPerformance


class PiLatencyTests(unittest.TestCase):
    def test_native_levels_match_reference_including_partial_window(self):
        samples = [0, 159, 160, -160, -32768, 32767, 6999, 7000]
        data = b"".join(struct.pack("<h", x) * 320 for x in samples)
        data += struct.pack("<hhh", 303, -502, 450)
        with patch.object(mouth_audio, "_rms", None):
            reference = mouth_audio.pcm_levels(data, 16000)

        def integer_rms(block, width):
            self.assertEqual(width, 2)
            return int(math.sqrt(sum(x*x for x in block) / len(block)))

        with patch.object(mouth_audio, "_rms", mouth_audio._rms or integer_rms):
            actual = mouth_audio.pcm_levels(data, 16000)
        self.assertEqual(len(actual), len(reference))
        self.assertEqual(actual[:3], (0, 0, 160 / 7000))
        for a, b in zip(reference, actual):
            self.assertLess(abs(a-b), 1 / 7000)

    @unittest.skipUnless(importlib.util.find_spec("httpx"), "optional httpx")
    def test_tls_verification_exclusive_and_reused_across_loops(self):
        import httpx
        transport = HttpxTransport()
        contexts = []
        original = httpx.AsyncClient

        def client(**kwargs):
            contexts.append(kwargs["verify"])
            self.assertFalse(kwargs["trust_env"])
            return original(**kwargs)

        async def use(overlap=False):
            async with transport._client(httpx, 2):
                if overlap:
                    async with transport._client(httpx, 2):
                        raise asyncio.CancelledError()

        with patch.object(httpx, "AsyncClient", side_effect=client):
            asyncio.run(use())
            with self.assertRaises(asyncio.CancelledError):
                asyncio.run(use(True))
            asyncio.run(use())
        self.assertIs(contexts[0], contexts[1])
        self.assertIsNot(contexts[1], contexts[2])
        self.assertIs(contexts[0], contexts[3])
        self.assertEqual(len(transport._idle_tls), 1)
        for context in contexts:
            self.assertTrue(context.check_hostname)
            self.assertEqual(context.verify_mode, ssl.CERT_REQUIRED)

    def test_playback_setup_requires_both_events(self):
        p = ConversationPerformance()
        token = p.begin("audio")
        p.mark("tts_ready", 1)
        p.mark("playback_launch", 1.125)
        p.finish(token)
        p.finish(p.begin("audio"), "cancelled")
        stats = p.snapshot()["stats"]["playback_setup"]
        self.assertEqual((stats["count"], stats["median_ms"]), (1, 125))
