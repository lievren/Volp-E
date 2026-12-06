"""Bounded local event arbitration; observation inputs never come from the LLM.

Submission/selection contain no I/O. One optional worker executes decisions.
Control changes are immediate, cancelling an in-flight autonomous utterance.
"""

import hashlib
import logging
import math
import random
import threading
import time
from collections import Counter, OrderedDict, deque
from dataclasses import dataclass, field
from datetime import datetime, timezone
from typing import Optional
from zoneinfo import ZoneInfo

from .behavior_settings import BehaviorSettings


LOGGER = logging.getLogger(__name__)
PRIORITIES = {"unfinished_interaction": 10, "unusual_event": 20,
              "activity_finished": 30, "contextual_followup": 40, "recent_question": 50}
PRODUCERS = {"unfinished_interaction": {"conversation", "user"},
             "unusual_event": {"local_sensor", "user"},
             "activity_finished": {"activity_tracker", "user"},
             "contextual_followup": {"conversation", "user"},
             "recent_question": {"conversation", "user"}}


@dataclass(frozen=True)
class BehaviorEvent:
    kind: str
    evidence_id: str
    topic: str
    interlocutor_id: str
    observed_at: float
    source: str
    requested: bool = False

    def __post_init__(self):
        if self.kind not in PRIORITIES:
            raise ValueError("unsupported behavior event")
        for name, maximum in (("evidence_id", 100), ("topic", 80), ("interlocutor_id", 100)):
            value = getattr(self, name)
            if not isinstance(value, str) or not value.strip() or len(value) > maximum or any(ord(c) < 32 for c in value):
                raise ValueError("invalid " + name)
        if type(self.observed_at) not in {int, float} or not math.isfinite(self.observed_at):
            raise ValueError("invalid observation timestamp")
        if type(self.requested) is not bool:
            raise ValueError("requested must be boolean")
        if self.source not in PRODUCERS[self.kind] and self.source not in {"robot_voice", "tts", "ai"}:
            raise ValueError("untrusted producer for event kind")
        if self.requested and self.source != "user":
            raise ValueError("only an explicit user request may override silence rules")

    @property
    def priority(self):
        return 0 if self.requested else PRIORITIES[self.kind]

    @property
    def key(self):
        # A producer cannot evade repetition control by changing only its record ID.
        value = "|".join((self.kind, self.interlocutor_id, self.topic.casefold().strip()))
        if self.requested:
            value += "|" + self.evidence_id
        return hashlib.sha256(value.encode("utf-8")).hexdigest()


@dataclass(frozen=True)
class BehaviorContext:
    observed_at: float = float("-inf")
    interlocutor_id: str = ""
    person_count: int = 0
    attentive: bool = False
    nearby: bool = False
    person_speaking: Optional[bool] = None
    quiet_since: Optional[float] = None
    other_conversation: Optional[bool] = None
    acoustic_suppressed: bool = False
    manual_busy: bool = False
    output_busy: bool = False
    output_allowed: bool = False


@dataclass(frozen=True)
class BehaviorAction:
    kind: str
    mode: str
    version: int
    event: Optional[BehaviorEvent] = None
    text: str = ""
    expression: Optional[str] = None
    cancelled: threading.Event = field(default_factory=threading.Event, compare=False)


class BehaviorRuntime:
    def __init__(self, *, settings=None, initiative_phrases=None, clock=time.monotonic,
                 wall_clock=lambda: datetime.now(timezone.utc), rng=None):
        self.settings = settings or BehaviorSettings()
        self.clock, self.wall_clock = clock, wall_clock
        self.rng = rng or random.Random()
        self._timezone = ZoneInfo(self.settings.timezone)
        self._initiative_phrases = initiative_phrases or {}
        self._lock = threading.RLock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread = None
        self._queue = []
        self._seen = OrderedDict()
        self._recent_phrases = deque(maxlen=32)
        self._hour = deque(maxlen=self.settings.max_per_hour)
        self._category_last = {}
        self._day = None
        self._day_count = 0
        self._last_initiative = float("-inf")
        self._quiet_until = self.clock() + self.settings.startup_quiet_seconds
        self._interaction_until = float("-inf")
        self._manual_depth = 0
        self._mode = "IDLE"
        self._pending_mode = True
        self._version = 0
        self._active = None
        self._enabled = self.settings.enabled
        self._night_override = "auto"
        self._audio_phase = "idle"
        self._expression = None
        self._metrics = Counter()

    def _night(self):
        if self._night_override != "auto":
            return self._night_override == "on"
        if not self.settings.night_enabled:
            return False
        hour = self.wall_clock().astimezone(self._timezone).hour
        start, end = self.settings.night_start_hour, self.settings.night_end_hour
        return (hour >= start or hour < end) if start > end else start <= hour < end

    def _set_mode(self, mode):
        if self._mode != mode:
            self._mode = mode
            self._pending_mode = True
            self._version += 1
            if mode == "IDLE":
                self._expression = None

    def _update_mode(self, now):
        self._set_mode("INTERACTION" if self._manual_depth or now < self._interaction_until
                       or self._audio_phase != "idle" or self._active is not None else "IDLE")

    def _cancel_active(self):
        if self._active is not None:
            self._active.cancelled.set()

    def set_enabled(self, enabled):
        if type(enabled) is not bool:
            raise ValueError("enabled must be boolean")
        with self._lock:
            self._enabled = enabled
            LOGGER.info("behavior_initiatives enabled=%s", enabled)
            if not enabled:
                if self._active is not None and not self._active.event.requested:
                    self._cancel_active()
                self._queue = [event for event in self._queue if event.requested]
            self._wake.set()

    def set_night_mode(self, mode):
        if not isinstance(mode, str) or mode not in {"auto", "on", "off"}:
            raise ValueError("night mode must be auto, on or off")
        with self._lock:
            self._night_override = mode
            if self._night() and self._active is not None and not self._active.event.requested:
                self._cancel_active()
            self._wake.set()

    def begin_interaction(self):
        """Explicit conversation always preempts autonomous work without waiting for I/O."""
        with self._lock:
            self._manual_depth += 1
            self._cancel_active()
            self._set_mode("INTERACTION")
            self._expression = "LISTENING"
            self._wake.set()

    def suspend_for_user(self):
        with self._lock:
            self._cancel_active()
            self._queue.clear()
            self._quiet_until = self.clock() + self.settings.after_user_seconds
            self._wake.set()

    def end_interaction(self):
        with self._lock:
            self._manual_depth = max(0, self._manual_depth - 1)
            now = self.clock()
            self._interaction_until = now + self.settings.interaction_seconds
            self._quiet_until = now + self.settings.after_user_seconds
            self._wake.set()

    def note_expression(self, expression):
        with self._lock:
            self._expression = expression

    def set_audio_phase(self, phase):
        if phase not in {"idle", "preparing", "speaking"}:
            raise ValueError("invalid audio phase")
        with self._lock:
            self._audio_phase = phase
            self._update_mode(self.clock())

    def post_event(self, event):
        """Trusted local producer only. No public JSON/LLM event ingestion route."""
        if not isinstance(event, BehaviorEvent):
            raise ValueError("BehaviorEvent required")
        with self._lock:
            now = self.clock()
            if event.source in {"robot_voice", "tts", "ai"}:
                self._metrics["self_or_ai_ignored"] += 1
                return False
            if not event.requested and not self._enabled:
                self._metrics["disabled_rejected"] += 1
                return False
            if not 0 <= now - event.observed_at <= self.settings.event_ttl_seconds:
                self._metrics["expired_rejected"] += 1
                return False
            self._prune(now)
            if event.key in self._seen or any(item.key == event.key for item in self._queue):
                self._metrics["duplicate_rejected"] += 1
                return False
            if event.requested:
                self._cancel_active()
            if len(self._queue) >= self.settings.queue_size:
                worst = max(self._queue, key=lambda item: (item.priority, item.observed_at))
                if event.priority >= worst.priority:
                    self._metrics["queue_rejected"] += 1
                    return False
                self._queue.remove(worst)
                self._metrics["queue_evicted"] += 1
            self._queue.append(event)
            self._metrics["posted"] += 1
            self._wake.set()
            return True

    def _prune(self, now):
        self._queue = [event for event in self._queue if 0 <= now - event.observed_at <= self.settings.event_ttl_seconds]
        self._seen = OrderedDict((key, at) for key, at in self._seen.items() if 0 <= now - at < self.settings.dedup_seconds)
        while self._hour and now - self._hour[0] >= 3600:
            self._hour.popleft()
        day = self.wall_clock().astimezone(self._timezone).date()
        if day != self._day:
            self._day, self._day_count = day, 0

    def _context_ok(self, event, context, now, ignore_acoustic=False):
        if not isinstance(context, BehaviorContext) or context.manual_busy or context.output_busy or not context.output_allowed:
            return False
        if (type(context.observed_at) not in {int, float} or not math.isfinite(context.observed_at)
                or not 0 <= now - context.observed_at <= self.settings.context_ttl_seconds
                or context.person_count != 1 or type(context.person_count) is not int
                or context.interlocutor_id != event.interlocutor_id):
            return False
        if event.requested:
            return True  # Explicit request may override foreign speech/night/cooldowns only.
        acoustic_ok = (ignore_acoustic or (context.person_speaking is False
                       and type(context.quiet_since) in {int, float} and math.isfinite(context.quiet_since)
                       and self.settings.quiet_seconds <= now - context.quiet_since))
        return (context.attentive is True and context.nearby is True
                and context.other_conversation is False and acoustic_ok)

    def ready_to_speak(self, action, context):
        """Recheck immediately before playback, and during supervised playback."""
        with self._lock:
            if action.cancelled.is_set() or action is not self._active:
                return False
            if not action.event.requested and (not self._enabled or self._night() or self._manual_depth):
                return False
            # Our own output_busy is expected once playback has begun; it is
            # checked at reservation time, not mistaken for somebody else's voice.
            from dataclasses import replace
            suppressed = context.acoustic_suppressed and self._audio_phase != "idle"
            return self._context_ok(action.event, replace(context, output_busy=False), self.clock(), suppressed)

    def next_action(self, context):
        """Pure local selection, no serial, network, audio or sleeping."""
        with self._lock:
            now = self.clock()
            self._prune(now)
            self._update_mode(now)
            if self._pending_mode:
                self._pending_mode = False
                return BehaviorAction("mode", self._mode, self._version)
            if self._active is not None or self._manual_depth:
                return None
            for event in sorted(self._queue, key=lambda item: (item.priority, item.observed_at)):
                if not self._context_ok(event, context, now):
                    continue
                if not event.requested:
                    if (not self._enabled or self._night() or self._mode != "IDLE"
                            or now < self._quiet_until
                            or now - event.observed_at < self.settings.minimum_event_age_seconds
                            or now - self._last_initiative < self.settings.minimum_interval_seconds
                            or len(self._hour) >= self.settings.max_per_hour
                            or self._day_count >= self.settings.max_per_day
                            or now - self._category_last.get(event.kind, float("-inf")) < self.settings.category_interval_seconds):
                        continue
                candidates = []
                recent = {text for text, at in self._recent_phrases if now - at < self.settings.phrase_repeat_seconds}
                for template in self._initiative_phrases.get(event.kind, []):
                    text = template.format(topic=event.topic)
                    if event.requested or text not in recent:
                        candidates.append(text)
                if not candidates:
                    self._queue.remove(event)
                    self._metrics["no_fresh_phrase"] += 1
                    continue
                text = self.rng.choice(candidates)
                action = BehaviorAction("speech", "INTERACTION", self._version, event, text,
                                        "SURPRISED" if event.kind == "unusual_event" else "CURIOUS")
                self._queue.remove(event)
                self._seen[event.key] = now
                while len(self._seen) > self.settings.dedup_size:
                    self._seen.popitem(last=False)
                self._recent_phrases.append((text, now))
                if not event.requested:
                    self._hour.append(now)
                    self._day_count += 1
                    self._last_initiative = now
                    self._category_last[event.kind] = now
                self._active = action
                self._set_mode("INTERACTION")
                self._metrics["selected_requested" if event.requested else "selected_initiative"] += 1
                LOGGER.info("behavior_selected kind=%s requested=%s", event.kind, event.requested)
                return action
            return None

    def complete(self, action, delivered=False):
        with self._lock:
            if action is self._active:
                if delivered and not action.cancelled.is_set():
                    self._metrics["delivered"] += 1
                    self._interaction_until = self.clock() + self.settings.interaction_seconds
                else:
                    self._metrics["cancelled_or_failed"] += 1
                LOGGER.info("behavior_completed delivered=%s", bool(delivered and not action.cancelled.is_set()))
                self._active = None
                if not self._manual_depth:
                    self._expression = None
                self._update_mode(self.clock())

    def snapshot(self):
        with self._lock:
            self._prune(self.clock())
            self._update_mode(self.clock())
            return {"mode": self._mode, "initiatives_enabled": self._enabled,
                    "night": self._night(), "night_override": self._night_override,
                    "queued_events": len(self._queue), "dedup_entries": len(self._seen),
                    "attempts_today": self._day_count, "attempts_last_hour": len(self._hour),
                    "mouth": "speaking" if self._audio_phase == "speaking" else "closed",
                    "audio_phase": self._audio_phase, "expression": self._expression,
                    "active_initiative": self._active is not None,
                    "metrics": dict(self._metrics)}

    def presentation(self):
        state = self.snapshot()
        mood = {"HAPPY": "happy", "CURIOUS": "curious", "SURPRISED": "attentive",
                "TIRED": "sleepy", "LISTENING": "attentive"}.get(state["expression"], "calm")
        return {"mode": "alert" if state["mode"] == "INTERACTION" else "normal",
                "voice": {"status": "speaking" if state["mouth"] == "speaking" else "idle",
                          "last_at": 0, "last_audio_bytes": 0},
                "memory": {"active_mood": mood},
                "vision": {"face": False, "x": 0.0, "y": 0.0}}

    def mode_is_current(self, action):
        with self._lock:
            self._update_mode(self.clock())
            return action.kind == "mode" and action.version == self._version and action.mode == self._mode

    def start(self, executor, context_provider):
        with self._lock:
            if self._thread is not None and self._thread.is_alive():
                return
            self._stop.clear()
            self._thread = threading.Thread(target=self._run, args=(executor, context_provider),
                                            name="volpe-behavior", daemon=True)
            self._thread.start()

    def _run(self, executor, context_provider):
        while not self._stop.is_set():
            action = None
            try:
                action = self.next_action(context_provider())
                if action is not None:
                    delivered = executor(action)
                    if action.kind == "speech":
                        self.complete(action, delivered is True)
            except Exception as exc:
                LOGGER.warning("behavior_action_failed reason=%s", type(exc).__name__)
                if action is not None and action.kind == "speech":
                    self.complete(action, False)
            self._wake.wait(self.settings.poll_seconds)
            self._wake.clear()

    def close(self):
        with self._lock:
            self._stop.set()
            self._cancel_active()
            self._queue.clear()
            self._wake.set()
        self.wait_stopped(1.5)

    def wait_stopped(self, timeout):
        thread = self._thread
        if thread is not None and thread is not threading.current_thread():
            thread.join(timeout)
        return thread is None or not thread.is_alive()
