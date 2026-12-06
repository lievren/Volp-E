"""Provider-neutral results, capabilities, and cancellation errors."""

from dataclasses import dataclass
from typing import Optional, Protocol


FACIAL_INTENTS = ("HAPPY", "CURIOUS", "SURPRISED", "TIRED", "LISTENING")


class ProviderError(RuntimeError):
    """Messages contain categories only, never keys, prompts or HTTP bodies."""


class TurnCancelled(ProviderError):
    pass


class BudgetExceeded(ProviderError):
    pass


class ProviderUnavailable(ProviderError):
    pass


class ProviderProtocolError(ProviderError):
    pass


class ProviderHTTPError(ProviderUnavailable):
    def __init__(self, status, retry_after=0):
        self.status = status
        self.retry_after = retry_after
        super().__init__("provider_http_%d" % status)


@dataclass(frozen=True)
class AIReply:
    text: str
    expression: Optional[str] = None
    input_tokens: int = 0
    output_tokens: int = 0

    def __post_init__(self):
        if not isinstance(self.text, str) or not self.text.strip() or len(self.text) > 2000:
            raise ProviderProtocolError("invalid_reply_text")
        if self.expression is not None and self.expression not in FACIAL_INTENTS:
            raise ProviderProtocolError("invalid_expression_intent")


@dataclass(frozen=True)
class SpeechAudio:
    pcm: bytes
    sample_rate: int = 24000

    def __post_init__(self):
        if (not isinstance(self.pcm, bytes) or not self.pcm or len(self.pcm) > 960000
                or len(self.pcm) % 2 or self.sample_rate != 24000):
            raise ProviderProtocolError("invalid_speech_audio")


class AsyncAIProvider(Protocol):
    async def respond(self, messages, cancelled=None) -> AIReply:
        ...

    async def transcribe(self, segment, cancelled=None) -> str:
        ...

    async def synthesize(self, text, cancelled=None) -> SpeechAudio:
        ...
