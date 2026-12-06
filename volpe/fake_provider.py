"""Deterministic free provider for integration tests and diagnostics only."""

import asyncio

from .ai_types import AIReply, SpeechAudio, TurnCancelled
from .openai_provider import run_sync


class FakeProvider:
    cancellable = True
    source_name = "fake"

    def __init__(self, reply=None):
        self.result = reply or AIReply("Tiens, une nouvelle idée ! Raconte-moi ce qui t'intrigue.", "CURIOUS")
        self.calls = 0

    async def respond(self, messages, cancelled=None):
        await asyncio.sleep(0)
        if cancelled is not None and cancelled.is_set():
            raise TurnCancelled("turn_interrupted")
        self.calls += 1
        return self.result

    def reply(self, messages, cancelled=None):
        return run_sync(lambda: self.respond(messages, cancelled))

    async def transcribe(self, segment, cancelled=None):
        if cancelled is not None and cancelled.is_set():
            raise TurnCancelled("turn_interrupted")
        return "Bonjour"

    def transcribe_segment(self, segment, cancelled):
        return run_sync(lambda: self.transcribe(segment, cancelled))

    async def synthesize(self, text, cancelled=None):
        if cancelled is not None and cancelled.is_set():
            raise TurnCancelled("turn_interrupted")
        # Silence, never a pretend generated voice.
        return SpeechAudio(b"\0\0" * 2400)

    def synthesize_sync(self, text, cancelled=None):
        return run_sync(lambda: self.synthesize(text, cancelled))
