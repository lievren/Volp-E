"""Service-aware circuit breakers, bounded cancellation and demand-driven recovery.

No Wi-Fi/DNS/ping inference, command queue, replay, or hardware dependency.
An optional single monitor performs a provider-specific, content-free probe.
"""

import logging
import math
import threading
import time
from collections import Counter
from dataclasses import dataclass, field

from .ai_types import (BudgetExceeded, ProviderHTTPError, ProviderProtocolError,
                       ProviderUnavailable, TurnCancelled)

LOGGER = logging.getLogger(__name__)
CHANNELS = ("text", "stt", "tts")
REASONS = ("network", "service", "authentication", "budget", "protocol", "configuration")
SAFE_DETAILS = {'budget_review_required','per_request_budget','daily_budget','monthly_budget',
    'request_rate_limit','daily_requests','daily_input_tokens','daily_output_tokens','daily_audio',
    'incomplete_model_response','invalid_structured_reply','model_refusal','usage_exceeded_reservation_review_required',
    'invalid_reply_text','invalid_expression_intent','invalid_usage','invalid_model_probe','provider_invalid_data'}


@dataclass(frozen=True)
class OfflineSettings:
    monitor_enabled: bool = True
    probe_interval_seconds: float = 60
    probe_timeout_seconds: float = 3
    max_retry_seconds: float = 300
    notice_interval_seconds: float = 300

    def __post_init__(self):
        if type(self.monitor_enabled) is not bool:
            raise ValueError("monitor_enabled must be boolean")
        for name, low, high in (("probe_interval_seconds", 10, 3600),
                                ("probe_timeout_seconds", 0.1, 10),
                                ("max_retry_seconds", 1, 3600),
                                ("notice_interval_seconds", 1, 86400)):
            value = getattr(self, name)
            if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
                raise ValueError("invalid " + name)


class ServiceOffline(ProviderUnavailable):
    """Only this request is abandoned; not an explicit user cancellation."""

    def __init__(self, message, reason=""):
        super().__init__(message)
        self.reason = reason


class _Cancellation:
    def __init__(self, external, epoch):
        self.external, self.epoch = external, epoch

    def is_set(self):
        return self.epoch.is_set() or bool(self.external is not None and self.external.is_set())


@dataclass
class _Circuit:
    state: str = "unknown"
    reason: str = ""
    detail: str = ""
    retry_at: float = 0
    failures: int = 0
    generation: int = 0
    cancellation: threading.Event = field(default_factory=threading.Event)
    active: int = 0
    trial: bool = False


# Bounded metadata checks after a network failure, in seconds.
_RECOVERY_DELAYS = (3, 5, 8) + (10,) * 10 + (15, 30, 60)


class OfflineController:
    def __init__(self, configured=False, *, retry_seconds=30, settings=None, clock=time.monotonic,
                 enabled_channels=CHANNELS):
        if type(configured) is not bool:
            raise ValueError("configured must be boolean")
        if type(retry_seconds) not in (int, float) or not math.isfinite(retry_seconds) or not 0 < retry_seconds <= 120:
            raise ValueError("invalid retry seconds")
        self.settings = settings or OfflineSettings()
        if not isinstance(self.settings, OfflineSettings) or any(name not in CHANNELS for name in enabled_channels):
            raise ValueError("invalid offline configuration")
        self.configured, self.retry_seconds, self.clock = configured, retry_seconds, clock
        self._circuits = {name: _Circuit(state="unknown" if configured and name in enabled_channels else "disabled") for name in CHANNELS}
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread = None
        self._metrics = Counter()
        self._notice_at = float("-inf")
        self._offline_notified = False
        self._probe_at = 0
        self._wake_monitor = threading.Event()

    def _channel(self, channel):
        if channel not in CHANNELS:
            raise ValueError("unsupported service channel")
        return self._circuits[channel]

    @staticmethod
    def _reason(exc):
        if isinstance(exc, BudgetExceeded):
            return "budget"
        if isinstance(exc, ProviderHTTPError):
            if exc.status in (401, 403):
                return "authentication"
            return "service" if exc.status in (408, 409, 429) or exc.status >= 500 else "configuration"
        if isinstance(exc, ProviderProtocolError):
            return "protocol"
        if isinstance(exc, (OSError, TimeoutError, ProviderUnavailable)):
            if str(exc) in ("openai_key_missing_or_invalid", "cloud_stt_disabled", "cloud_tts_disabled", "install_requirements_ai"):
                return "configuration"
            return "network"
        return "configuration"

    def _unavailable(self, channel, reason):
        circuit = self._channel(channel)
        if circuit.state == "disabled":
            return
        changed = circuit.state != "offline" or circuit.reason != reason
        circuit.cancellation.set()
        circuit.cancellation = threading.Event()
        circuit.generation += 1
        circuit.trial = False
        circuit.state, circuit.reason, circuit.detail = "offline", reason, ''
        circuit.failures = min(circuit.failures + 1, 16)
        delay = min(self.settings.max_retry_seconds, self.retry_seconds * 2 ** (circuit.failures - 1))
        circuit.retry_at = self.clock() + delay
        if changed:
            LOGGER.info("service_unavailable channel=%s reason=%s", channel, reason)
        self._metrics["failures"] += 1

    def report_unavailable(self, channel="text", *, reason="network"):
        """Trusted service observation; never pass a mere Wi-Fi association here."""
        if reason not in REASONS:
            raise ValueError("invalid unavailability reason")
        with self._lock:
            self._channel(channel)
            if not self.configured:
                return
            for name in CHANNELS if reason == "network" else (channel,):
                previous = self._circuits[name]
                # A network outage cannot supersede a quota or access denial.
                if reason == "network" and previous.state == "offline" and previous.reason != "network":
                    continue
                self._unavailable(name, reason)
            text = self._circuits["text"]
            if reason == "network" and text.reason == "network":
                # Probe metadata independently of paid requests. Slow down on long outages.
                delay = _RECOVERY_DELAYS[min(text.failures, len(_RECOVERY_DELAYS)) - 1]
                self._probe_at = self.clock() + min(delay, self.settings.probe_interval_seconds)
                self._wake_monitor.set()

    def _success(self, channel):
        circuit = self._channel(channel)
        if circuit.state != "online":
            LOGGER.info("service_available channel=%s", channel)
        circuit.state, circuit.reason, circuit.detail = "online", "", ''
        circuit.failures, circuit.retry_at = 0, 0
        if channel == "text":
            # A real text response proves transport recovery, not audio capability.
            for name, other in self._circuits.items():
                if name != "text" and other.reason == "network":
                    other.state, other.reason = "unknown", ""
                    other.failures, other.retry_at = 0, 0

    def call(self, channel, function, cancelled=None):
        """function(token) executes once. Cooperative adapters must bound their I/O."""
        with self._lock:
            circuit = self._channel(channel)
            if cancelled is not None and cancelled.is_set():
                raise TurnCancelled("turn_interrupted")
            if (not self.configured or self._stop.is_set()
                    or circuit.state == "disabled"
                    or (circuit.state == "offline" and self.clock() < circuit.retry_at)
                    or circuit.trial or sum(item.active for item in self._circuits.values()) >= 2):
                self._metrics["skipped"] += 1
                raise ServiceOffline("service_suspended", circuit.reason)
            trial = circuit.state == "offline"
            if trial:
                circuit.trial = True
            circuit.active += 1
            generation = circuit.generation
            token = _Cancellation(cancelled, circuit.cancellation)
            self._metrics["attempts"] += 1
        try:
            answer = function(token)
            with self._lock:
                if cancelled is not None and cancelled.is_set():
                    raise TurnCancelled("turn_interrupted")
                if generation != circuit.generation or token.is_set():
                    raise ServiceOffline("stale_service_result")
                self._success(channel)
            return answer
        except TurnCancelled:
            if cancelled is not None and cancelled.is_set():
                raise
            raise ServiceOffline("service_interrupted") from None
        except ServiceOffline:
            raise
        except Exception as exc:
            with self._lock:
                if cancelled is not None and cancelled.is_set():
                    raise TurnCancelled("turn_interrupted") from None
                if generation == circuit.generation:
                    # Local slot saturation is not evidence of an Internet outage.
                    if isinstance(exc, ProviderUnavailable) and str(exc) == "provider_busy":
                        raise ServiceOffline("provider_busy") from None
                    if isinstance(exc, ProviderProtocolError) and str(exc) == 'response_length_limit':
                        # This one response reached its token cap. Do not label
                        # the network offline or automatically buy a second try.
                        self._metrics['length_limited_responses'] += 1
                        raise ServiceOffline('response_length_limit') from None
                    self.report_unavailable(channel, reason=self._reason(exc))
                    detail = str(exc) if str(exc) in SAFE_DETAILS else ''
                    circuit.detail = detail
                    if detail:
                        LOGGER.warning('service_request_limited channel=%s detail=%s',channel,detail)
                    if detail == 'request_rate_limit':
                        circuit.retry_at = self.clock()+min(60,max(1,getattr(exc,'retry_after',30)))
            raise ServiceOffline("service_request_failed", self._reason(exc)) from None
        finally:
            with self._lock:
                circuit.active -= 1
                if trial and generation == circuit.generation:
                    circuit.trial = False

    def check_service(self, probe):
        """Metadata probe. Success cannot clear budget/auth/protocol failures."""
        with self._lock:
            text = self._circuits["text"]
            if (not self.configured or self._stop.is_set() or self.clock() < self._probe_at
                    or any(c.active for c in self._circuits.values())
                    or (text.state == "offline" and text.reason != "network" and self.clock() < text.retry_at)):
                return False
            self._probe_at = self.clock() + self.settings.probe_interval_seconds
            generations = {name: c.generation for name, c in self._circuits.items()}
            attempts = self._metrics["attempts"]
        try:
            if probe(self._stop, self.settings.probe_timeout_seconds) is not True:
                raise ProviderUnavailable("probe_failed")
        except Exception as exc:
            with self._lock:
                if isinstance(exc, ProviderUnavailable) and str(exc) == "provider_busy":
                    if text.reason == "network":
                        self._probe_at = min(self._probe_at, self.clock() + 3)
                    return False
                if (not self._stop.is_set() and self._metrics["attempts"] == attempts
                        and self._circuits["text"].generation == generations["text"]):
                    self.report_unavailable(reason=self._reason(exc))
            return False
        with self._lock:
            for name, circuit in self._circuits.items():
                if (not self._stop.is_set() and self._metrics["attempts"] == attempts
                        and circuit.generation == generations[name]
                        and (circuit.state == "unknown" or circuit.reason == "network")):
                    circuit.state = "reachable" if name == "text" else "unknown"
                    circuit.reason, circuit.retry_at, circuit.failures = "", 0, 0
            self._metrics["successful_probes"] += 1
        return True

    def start(self, provider):
        if (not self.settings.monitor_enabled or not self.configured
                or getattr(provider, "supports_service_probe", False) is not True):
            return
        with self._lock:
            if self._stop.is_set():
                raise RuntimeError("offline controller is closed")
            if self._thread is not None and self._thread.is_alive():
                return
            self._thread = threading.Thread(target=self._monitor, args=(provider.probe_service,),
                                            name="volpe-service-monitor", daemon=True)
            self._thread.start()

    def _monitor(self, probe):
        while not self._stop.is_set():
            self._wake_monitor.clear()
            if self._stop.is_set():
                return
            self.check_service(probe)
            with self._lock:
                wait = max(1.0, self._probe_at - self.clock())
            self._wake_monitor.wait(min(wait, self.retry_seconds, self.settings.probe_interval_seconds))

    def take_notice(self, *, relevant=False):
        """Opt-in, coalesced notice, never a background spoken announcement."""
        if type(relevant) is not bool:
            raise ValueError("relevant must be boolean")
        with self._lock:
            text = self._circuits["text"]
            if not relevant or self.clock() - self._notice_at < self.settings.notice_interval_seconds:
                return None
            if text.state == "offline" and not self._offline_notified:
                self._offline_notified, self._notice_at = True, self.clock()
                return "La conversation en ligne est indisponible. Je reste disponible en mode local."
            if text.state == "online" and self._offline_notified:
                self._offline_notified, self._notice_at = False, self.clock()
                return "La conversation en ligne est de nouveau disponible."
            return None

    def snapshot(self):
        with self._lock:
            states = {name: {"state": c.state, "reason": c.reason, 'detail': c.detail,
                             "retry_in_seconds": max(0, round(c.retry_at - self.clock(), 1)),
                             "in_flight": c.active} for name, c in self._circuits.items()}
            text = states["text"]["state"]
            mode = "offline" if text in ("offline", "disabled") else text
            if mode == "reachable":
                mode = "recovering"
            if mode == "online" and any(c.state == "offline" for c in self._circuits.values()):
                mode = "degraded"
            return {"mode": mode, "cloud_configured": self.configured,
                    "channels": states, "metrics": dict(self._metrics)}

    def close(self):
        self._stop.set()
        self._wake_monitor.set()
        with self._lock:
            for circuit in self._circuits.values():
                circuit.cancellation.set()
                circuit.generation += 1
        if self._thread is not None and self._thread is not threading.current_thread():
            self._thread.join(self.settings.probe_timeout_seconds + 1)
            if self._thread.is_alive():
                raise RuntimeError("service probe is still stopping")


class OfflineAudioAdapter:
    """Cloud circuits plus an optional local segment recognizer, with no replay."""
    def __init__(self, provider, controller, local_transcriber=None):
        self.provider, self.controller = provider, controller
        self.local_transcriber = local_transcriber

    def transcribe_segment(self, segment, cancelled):
        if cancelled is not None and cancelled.is_set():
            raise TurnCancelled("turn_interrupted")
        if self.local_transcriber is not None:
            from .local_commands import canonical, command_intent
            try:
                text = self.local_transcriber.transcribe_segment(segment, cancelled)
                if cancelled is not None and cancelled.is_set():
                    raise TurnCancelled("turn_interrupted")
                if isinstance(text, str) and (command_intent(text) or canonical(text) in {"bonjour", "salut", "bonne nuit"}):
                    return text
            except TurnCancelled:
                raise
            except Exception as exc:
                LOGGER.warning("local_stt_failed reason=%s", type(exc).__name__)
        try:
            return self.controller.call("stt", lambda token: self.provider.transcribe_segment(segment, token), cancelled)
        except ServiceOffline:
            if cancelled is not None and cancelled.is_set():
                raise TurnCancelled("turn_interrupted")
            if self.local_transcriber is None:
                raise
            return ""

    def synthesize_sync(self, text, cancelled=None):
        return self.controller.call("tts", lambda token: self.provider.synthesize_sync(text, token), cancelled)
