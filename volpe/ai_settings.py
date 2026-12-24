"""Explicit model and conservative accounting settings; no credentials stored here."""

import math
import re
from dataclasses import dataclass


@dataclass(frozen=True)
class OpenAISettings:
    key_env: str = "OPENAI_API_KEY"
    text_model: str = "gpt-6-luna"
    transcription_model: str = "gpt-transcribe"
    speech_model: str = "gpt-realtime-2.1-mini"
    voice: str = "marin"
    request_timeout: float = 10.0
    audio_timeout: float = 15.0
    retry_attempts: int = 2
    max_input_bytes: int = 24000
    max_output_tokens: int = 256
    speech_output_tokens: int = 512
    stt_enabled: bool = False
    tts_enabled: bool = False
    expressions_enabled: bool = False
    daily_usd: float = 0.50
    monthly_usd: float = 5.0
    per_request_usd: float = 0.05
    requests_per_minute: int = 10
    requests_per_day: int = 200
    input_tokens_per_day: int = 1000000
    output_tokens_per_day: int = 50000
    audio_seconds_per_day: int = 300
    # Deliberately conservative estimates, not live billing tariffs.
    text_input_usd_per_million: float = 0.20
    text_output_usd_per_million: float = 1.0
    transcription_usd_per_minute: float = 0.01
    speech_input_usd_per_million: float = 1.20
    speech_output_usd_per_million: float = 40.0
    progressive_voice: bool = True

    def __post_init__(self):
        for name in ("key_env", "text_model", "transcription_model", "speech_model", "voice"):
            value = getattr(self, name)
            if not isinstance(value, str) or not re.fullmatch(r"[A-Za-z0-9_.-]{1,100}", value):
                raise ValueError("invalid " + name)
        for name in ("stt_enabled", "tts_enabled", "expressions_enabled", "progressive_voice"):
            if type(getattr(self, name)) is not bool:
                raise ValueError("invalid " + name)
        bounds = {"retry_attempts": (1, 3), "max_input_bytes": (2000, 64000),
                  "max_output_tokens": (64, 1024), "speech_output_tokens": (64, 1024),
                  "requests_per_minute": (1, 60), "requests_per_day": (1, 10000),
                  "input_tokens_per_day": (1000, 100000000), "output_tokens_per_day": (1000, 10000000),
                  "audio_seconds_per_day": (1, 3600)}
        for name, (low, high) in bounds.items():
            value = getattr(self, name)
            if type(value) is not int or not low <= value <= high:
                raise ValueError("invalid " + name)
        for name in ("request_timeout", "audio_timeout", "daily_usd", "monthly_usd", "per_request_usd",
                     "text_input_usd_per_million", "text_output_usd_per_million",
                     "transcription_usd_per_minute", "speech_input_usd_per_million", "speech_output_usd_per_million"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 < value <= 1000:
                raise ValueError("invalid " + name)
        if self.request_timeout > 30 or self.audio_timeout > 30:
            raise ValueError("provider timeout must not exceed 30 seconds")
        if not self.per_request_usd <= self.daily_usd <= self.monthly_usd:
            raise ValueError("per-request <= daily <= monthly budget required")
