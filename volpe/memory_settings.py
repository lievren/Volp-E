"""Retention by kind; zero days disables time expiry, not the capacity limit."""
import math
from dataclasses import dataclass

KINDS = ("explicit", "preference", "project", "event", "conversation")


@dataclass(frozen=True)
class MemorySettings:
    explicit_days: float = 0
    preference_days: float = 0
    project_days: float = 365
    event_days: float = 90
    conversation_days: float = 30
    shutdown_history_seconds: int = 86400
    context_items: int = 20
    context_characters: int = 6000

    def __post_init__(self):
        if type(self.shutdown_history_seconds) is not int or not (self.shutdown_history_seconds==0 or 60<=self.shutdown_history_seconds<=604800):
            raise ValueError("invalid shutdown history lifetime")
        for kind in KINDS:
            value = getattr(self, kind + "_days")
            if type(value) not in {int, float} or not math.isfinite(value) or not 0 <= value <= 36500:
                raise ValueError("invalid retention days")
        for name, low, high in (("context_items", 1, 100), ("context_characters", 256, 12000)):
            value = getattr(self, name)
            if type(value) is not int or not low <= value <= high:
                raise ValueError("invalid " + name)
