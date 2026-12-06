"""One explicit bounded or continuous capture lease, independent of cloud sessions.

The caller confirms one person is addressing the robot in a quiet setting.
Outside that lease, the normal conservative context provider remains in charge.
"""
import math
import threading
import time

from .audio_interaction import ListeningContext


class VoiceSessionBusy(RuntimeError):
    pass


class CapturePreparationError(RuntimeError):
    """Safe fixed error category, with no transport paths or private details."""
    def __init__(self, code='eyes_unavailable'):
        self.code = code
        super().__init__(code)


class ExplicitVoiceSession:
    def __init__(self, audio, clock=time.monotonic, timer_factory=threading.Timer,
                 before_capture=lambda:None, after_capture=lambda:None,
                 attention_seconds=60, attention_guard=lambda:True):
        self.audio, self.clock, self.timer_factory = audio, clock, timer_factory
        self.before_capture, self.after_capture = before_capture, after_capture
        self._lock = threading.RLock()
        self._until = 0
        self._generation = 0
        self._timer = None
        self._owns_microphone = self._stopping = False
        self._prepared = False
        self._continuous = False
        self._started = self._attention_until = 0
        self.attention_seconds, self.attention_guard = attention_seconds, attention_guard

    def confirm_attention(self):
        with self._lock:
            if not self._owns_microphone or self._stopping:
                raise VoiceSessionBusy('no active session')
            self._attention_until = self.clock() + self.attention_seconds
        self.audio.prime_interaction(self.context())
        return self.snapshot()

    def accepted_turn(self, generation):
        # A late response must never renew a replacement session.
        with self._lock:
            if generation == self._generation and self._owns_microphone and not self._stopping:
                self._attention_until = self.clock() + self.attention_seconds

    def reserve_utterance(self, seconds):
        """Keep an already authorized utterance alive for its bounded lifetime.

        Called only after speech confirmation with eligible onset context. It
        cannot revive expired attention or override a current safety guard.
        """
        if type(seconds) not in (int, float) or not math.isfinite(seconds) or not 0 < seconds <= 120:
            raise ValueError('invalid utterance lifetime')
        with self._lock:
            now = self.clock()
            if self._owns_microphone and not self._stopping and self._attentive(now):
                self._attention_until = max(self._attention_until, now + seconds)

    def _attentive(self, now):
        return not self._continuous or (now < self._attention_until and self.attention_guard())

    def context(self):
        with self._lock:
            now = self.clock()
            if (not self._owns_microphone or self._stopping
                    or (not self._continuous and now >= self._until) or not self._attentive(now)):
                return None
            # Attention is explicitly asserted by the operator for this test,
            # never claimed as a vision observation or a recognized identity.
            return ListeningContext(now, 1, True, True, False,
                                    'explicit-test-' + str(self._generation))

    def snapshot(self):
        with self._lock:
            now = self.clock()
            active = self._owns_microphone and not self._stopping and (self._continuous or now < self._until)
            remaining = max(0, self._until-now) if active and not self._continuous else 0
            return {'active': bool(active), 'mode': 'continuous' if active and self._continuous else 'timed' if active else 'off',
                    'remaining_seconds': round(remaining, 2),
                    'elapsed_seconds': round(max(0, now-self._started), 1) if active else 0,
                    'attention_confirmed': bool(active and self._attentive(now)),
                    'generation': self._generation,
                    'source': 'operator-confirmed-test', 'stopping': self._stopping}

    def start(self, seconds=None, *, attention_confirmed, continuous=False):
        if (type(continuous) is not bool or attention_confirmed is not True
                or (continuous and seconds is not None)
                or (not continuous and (type(seconds) not in (float, int) or not math.isfinite(seconds)
                                        or not 1 <= seconds <= 60))):
            raise ValueError('confirm exclusive attention and select 1..60 seconds')
        try:
            with self._lock:
                if (self._timer is not None or self._stopping or self._owns_microphone
                        or self.audio.listening_status()['microphone_enabled']):
                    raise VoiceSessionBusy('microphone or session already active')
                self._generation += 1
                generation = self._generation
                self._continuous = continuous
                self._timer = None if continuous else self.timer_factory(seconds, lambda:self.stop(expected_generation=generation))
                if self._timer is not None:
                    self._timer.daemon = True
                self._prepared = True
                self.before_capture()
                self._started = self.clock()
                self._attention_until = self._started + self.attention_seconds
                self._until = 0 if continuous else self._started+seconds
                self._owns_microphone = True
                self.audio.enable_microphone()
                self.audio.prime_interaction(self.context())
                if self._timer is not None:
                    self._timer.start()
        except VoiceSessionBusy:
            raise
        except Exception:
            self.stop()
            raise
        return self.snapshot()

    def stop(self, expected_generation=None):
        with self._lock:
            if self._stopping:
                return self.snapshot()
            if expected_generation is not None and expected_generation != self._generation:
                return self.snapshot()
            timer, owned, prepared = self._timer, self._owns_microphone, self._prepared
            self._generation += 1
            self._until, self._timer, self._owns_microphone = 0, None, False
            self._prepared = False
            self._stopping = bool(owned or prepared)
            if timer is not None:
                timer.cancel()
        try:
            # Never join capture/processing while holding the context lock.
            if owned:
                self.audio.disable_microphone()
        finally:
            try:
                if prepared:
                    self.after_capture()
            finally:
                with self._lock:
                    self._stopping = False
        return self.snapshot()

    close = stop
