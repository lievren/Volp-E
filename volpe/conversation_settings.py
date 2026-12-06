"""Attention expiry limits cloud eligibility, never the continuous mic lifetime."""
import math
from dataclasses import dataclass


@dataclass(frozen=True)
class ConversationSettings:
    attention_seconds: float = 60

    def __post_init__(self):
        if (type(self.attention_seconds) not in (int, float)
                or not math.isfinite(self.attention_seconds)
                or not 10 <= self.attention_seconds <= 300):
            raise ValueError('attention_seconds must be in 10..300')
