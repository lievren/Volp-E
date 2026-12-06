"""Conservative local behavior settings; no model or hardware dependency."""

import math
from dataclasses import dataclass
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError


@dataclass(frozen=True)
class BehaviorSettings:
    enabled: bool = False
    hardware_intents_enabled: bool = False
    timezone: str = "Europe/Zurich"
    night_enabled: bool = True
    night_start_hour: int = 22
    night_end_hour: int = 8
    minimum_interval_seconds: float = 900.0
    after_user_seconds: float = 120.0
    startup_quiet_seconds: float = 120.0
    quiet_seconds: float = 4.0
    minimum_event_age_seconds: float = 10.0
    event_ttl_seconds: float = 300.0
    context_ttl_seconds: float = 2.5
    interaction_seconds: float = 20.0
    dedup_seconds: float = 3600.0
    phrase_repeat_seconds: float = 14400.0
    category_interval_seconds: float = 3600.0
    max_per_hour: int = 2
    max_per_day: int = 8
    queue_size: int = 32
    dedup_size: int = 128
    poll_seconds: float = 0.25

    def __post_init__(self):
        for name in ("enabled", "hardware_intents_enabled", "night_enabled"):
            if type(getattr(self, name)) is not bool:
                raise ValueError("invalid " + name)
        for name, low, high in (("night_start_hour", 0, 23), ("night_end_hour", 0, 23),
                                ("max_per_hour", 1, 4), ("max_per_day", 1, 24),
                                ("queue_size", 1, 64), ("dedup_size", 16, 512)):
            value = getattr(self, name)
            if type(value) is not int or not low <= value <= high:
                raise ValueError("invalid " + name)
        if self.night_start_hour == self.night_end_hour:
            raise ValueError("night hours must differ")
        bounds = {"minimum_interval_seconds": (60, 86400), "after_user_seconds": (1, 3600),
                  "startup_quiet_seconds": (0, 3600), "quiet_seconds": (1, 30),
                  "minimum_event_age_seconds": (0, 120), "event_ttl_seconds": (10, 3600),
                  "context_ttl_seconds": (0.1, 10), "interaction_seconds": (1, 120),
                  "dedup_seconds": (60, 86400), "phrase_repeat_seconds": (60, 86400),
                  "category_interval_seconds": (60, 86400), "poll_seconds": (0.05, 2)}
        for name, (low, high) in bounds.items():
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not low <= value <= high:
                raise ValueError("invalid " + name)
        if self.minimum_event_age_seconds >= self.event_ttl_seconds:
            raise ValueError("event must be usable before its expiry")
        if not isinstance(self.timezone, str):
            raise ValueError("invalid timezone")
        try:
            ZoneInfo(self.timezone)
        except (ZoneInfoNotFoundError, ValueError):
            raise ValueError("unknown timezone; install system tzdata if necessary") from None
