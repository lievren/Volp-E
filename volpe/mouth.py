"""Thread-safe Python control plus a pure, time-based MouthEngine. No SDL import."""
import math
import threading
import time

from .mouth_patterns import build_patterns
from .mouth_settings import MouthSettings

BASE_STATES = ("idle", "listening", "thinking", "speaking")
EMOTIONS = ("happy", "surprised", "tired", "curious")
STATES = BASE_STATES + EMOTIONS


def unit(value):
    if type(value) not in (float, int) or not math.isfinite(value) or not 0 <= value <= 1:
        raise ValueError("value must be finite and in 0..1")
    return float(value)


class MouthControl:
    def __init__(self, settings=None, *, clock=time.monotonic):
        self.settings = settings or MouthSettings()
        self.clock, self._lock = clock, threading.RLock()
        self._state = "idle"
        self._state_since = clock()
        self._emotion, self._emotion_until, self._emotion_since = None, 0.0, 0.0
        self._level, self._level_at = 0.0, None
        self._brightness = self.settings.brightness
        self._revision = 0

    def set_state(self, state, *, duration=None):
        if not isinstance(state, str) or state.lower() not in STATES:
            raise ValueError("unknown mouth state")
        state = state.lower()
        if duration is not None and (type(duration) not in (int, float) or not math.isfinite(duration) or not .1 <= duration <= 10):
            raise ValueError("emotion duration must be in .1..10 seconds")
        if duration is not None and state not in EMOTIONS:
            raise ValueError("duration applies only to emotions")
        with self._lock:
            now = self.clock()
            if state in EMOTIONS:
                self._emotion, self._emotion_since = state, now
                self._emotion_until = now + (self.settings.emotion_seconds if duration is None else duration)
            elif state != self._state:
                self._state, self._state_since = state, now
                self._level, self._level_at = 0.0, None
                self._emotion, self._emotion_until = None, 0.0
            else:
                return
            self._revision += 1

    def set_level(self, value):
        value = unit(value)
        with self._lock:
            self._level, self._level_at = value, self.clock()
            self._revision += 1

    def set_brightness(self, value):
        with self._lock:
            self._brightness = unit(value)
            self._revision += 1

    def snapshot(self):
        with self._lock:
            return {"version": 1, "seq": self._revision, "sent_at": self.clock(),
                    "state": self._state, "state_since": self._state_since,
                    "emotion": self._emotion, "emotion_until": self._emotion_until,
                    "emotion_since": self._emotion_since,
                    "level": self._level, "level_at": self._level_at, "brightness": self._brightness}

    def reset(self):
        with self._lock:
            self._state, self._state_since = "idle", self.clock()
            self._emotion, self._emotion_until = None, 0.0
            self._level, self._level_at = 0.0, None
            self._revision += 1


class MouthEngine(MouthControl):
    """step() returns one immutable row-major LED intensity frame, bounded by grid.

    set_level(0) closes the mouth. Once real levels arrive in a speaking session,
    missing samples also close it and NEVER re-enable the synthetic fallback.
    """
    def __init__(self, settings=None, *, clock=time.monotonic):
        super().__init__(settings, clock=clock)
        self.patterns, self.speaking = build_patterns(self.settings.columns, self.settings.rows)
        self._pixels = list(self.patterns["idle"])
        self._last_frame = clock()
        self._opening = 0.0
        self._render_brightness = self._brightness
        self.effective_state = "idle"

    @property
    def opening(self):
        return self._opening

    def apply_snapshot(self, data):
        # Called only after protocol validation; heartbeat does not renew emotion
        # durations, audio samples, or activation animations.
        with self._lock:
            self._state, self._state_since = data["state"], data["state_since"]
            self._emotion = data["emotion"]
            self._emotion_since, self._emotion_until = data["emotion_since"], data["emotion_until"]
            self._level, self._level_at = data["level"], data["level_at"]
            self._brightness = data["brightness"]

    def step(self, now=None):
        now = self.clock() if now is None else now
        data = self.snapshot()
        dt = max(0, min(.25, now - self._last_frame))
        self._last_frame = now
        state = data["state"]
        since = data["state_since"]
        if state != "speaking" and data["emotion"] and now < data["emotion_until"]:
            state, since = data["emotion"], data["emotion_since"]
        self.effective_state = state
        target_level = 0.0
        if state == "speaking":
            at = data["level_at"]
            if at is not None:
                target_level = data["level"] if 0 <= now - at <= self.settings.level_timeout_seconds else 0.0
            elif self.settings.speaking_fallback:
                t = max(0, now - since)
                # Approximate local espeak without PCM access. No random jitter;
                # real audio, including a zero value, completely overrides this.
                target_level = max(0, math.sin(t * math.tau * 2.5)) * (.45 + .25 * math.sin(t * 3.1) ** 2)
        tau = self.settings.open_seconds if target_level > self._opening else self.settings.close_seconds
        self._opening += (target_level - self._opening) * (-math.expm1(-dt / tau))
        if state == "speaking":
            index = self._opening * (len(self.speaking) - 1)
            low = min(len(self.speaking) - 2, int(index))
            fraction = index - low
            left, right = self.speaking[low], self.speaking[low + 1]
            mask = tuple(a + (b - a) * fraction for a, b in zip(left, right))
        else:
            mask = self.patterns[state]
        age = max(0, now - since)
        variation = {"idle": .018 * math.sin(age * 1.2),
                     "thinking": .065 * math.sin(age * 2.1),
                     "tired": .025 * math.sin(age * .75),
                     "listening": .08 * math.exp(-age / .25),
                     "happy": .1 * math.sin(min(1, age / .5) * math.pi)}.get(state, 0)
        transition = -math.expm1(-dt / self.settings.transition_seconds)
        # Level motion is already smoothed; use a faster LED transition for speech.
        if state == "speaking":
            transition = -math.expm1(-dt / .04)
        self._render_brightness += (data["brightness"] - self._render_brightness) * (-math.expm1(-dt / .08))
        for i, target in enumerate(mask):
            self._pixels[i] += (target - self._pixels[i]) * transition
        return tuple(max(0, min(1, value * self._render_brightness * (1 + variation))) for value in self._pixels)


def brain_mouth_state(brain_state, audio_phase=None, listening=False):
    """Actual playback outranks RESPONDING; synthesis preparation keeps lips shut."""
    if audio_phase == "speaking":
        return "speaking"
    if audio_phase == "preparing":
        return "thinking"
    if isinstance(brain_state, str) and brain_state.upper() in {"PROCESSING", "THINKING"}:
        return "thinking"
    if listening or (isinstance(brain_state, str) and brain_state.upper() == "LISTENING"):
        return "listening"
    if audio_phase is None and isinstance(brain_state, str) and brain_state.upper() == "RESPONDING":
        return "speaking"
    # RESPONDING with no playback can be a text-only answer: never fake speech.
    return "idle"
