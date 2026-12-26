"""Two-worker streaming listener with bounded buffers and conservative dispatch."""

import logging
import queue
import threading
import time
import math
from collections import Counter
from typing import Protocol

from .audio_interaction import InteractionGate, ListeningContext
from .audio_segments import ListeningSettings, SpeechSegmenter, WebRtcVad
from .audio_sources import ArecordSource
from .ai_types import TurnCancelled


LOGGER = logging.getLogger(__name__)


class SegmentTranscriber(Protocol):
    def transcribe_segment(self, segment, cancelled):
        """Return text from in-memory PCM/WAV, checking cancellation before I/O.

        Must have bounded network/compute time, honor the Event promptly, avoid
        persistence, and never create unbounded threads. Runs on one worker.
        """
        ...


class AudioListener:
    def __init__(self, *, settings=None, device="default", vad=None, transcriber=None,
                 context_provider=ListeningContext, on_text=None, busy=lambda: False,
                 clock=time.monotonic, gate=None, on_utterance=lambda seconds: None):
        self.performance=None
        self._was_busy=False
        self.servo_motion = None
        self.settings = settings or ListeningSettings()
        self.device, self.vad, self.transcriber = device, vad, transcriber
        self.context_provider, self.on_text, self.busy, self.clock = context_provider, on_text, busy, clock
        self.on_utterance = on_utterance
        self.turn_error = None
        self.transcribing = False
        self.input_error = None
        self.gate = gate or InteractionGate()
        self.segmenter = SpeechSegmenter(self.settings)
        self.quick_end_ms = None
        self._queue = queue.Queue(maxsize=self.settings.queue_size)
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._stop.set()
        self._capture_thread = self._worker_thread = None
        self._source = None
        self._source_factory = lambda: ArecordSource(self.device, self.settings)
        self._generation = self._revision = 0
        self._cancelled = threading.Event()
        self._processing = False
        self._metrics = Counter()
        self.capture_status = "mic_off"
        self._onset_context = ListeningContext()
        self._onset_eligible = False
        self._reset_capture = threading.Event()
        self._acoustic_at = float("-inf")
        self._human_voice = None
        self._quiet_since = None
        self._acoustic_suppressed = False
        self._utterance_confirmed = False

    def _count(self, key):
        with self._lock:
            self._metrics[key] += 1

    def snapshot(self):
        with self._lock:
            return {"microphone_enabled": not self._stop.is_set(), "capture": self.capture_status,
                    "processing": self._processing, "queued_segments": self._queue.qsize(),
                    "buffered_bytes": self.segmenter.buffered_bytes,
                    "speech_active": self._human_voice,
                    "acoustic_observed_at": self._acoustic_at if math.isfinite(self._acoustic_at) else None,
                    "quiet_since": self._quiet_since,
                    "acoustic_suppressed": self._acoustic_suppressed,
                    "workers_alive": sum(bool(t and t.is_alive()) for t in (self._capture_thread, self._worker_thread)),
                    "too_long": self.segmenter.too_long, "too_short": self.segmenter.too_short,
                    "turn_error": self.turn_error, "transcribing": self.transcribing,
                    "input_error": self.input_error, "max_utterance_seconds": self.settings.max_segment_ms / 1000,
                    "conversation": self.gate.snapshot(self.clock()),
                    "metrics": dict(self._metrics)}

    def start(self, source_factory=None):
        """Start asynchronously; keep at most one capture and one processing thread."""
        with self._lock:
            if not self._stop.is_set():
                return
            if any(t and t.is_alive() for t in (self._capture_thread, self._worker_thread)):
                raise RuntimeError("previous audio worker is still stopping")
            self.vad = self.vad or WebRtcVad(self.settings.vad_mode)
            if source_factory is not None:
                self._source_factory = source_factory
            self._generation += 1
            self._stop.clear()
            self.segmenter.reset()
            self.turn_error = None
            self.input_error = None
            self._utterance_confirmed = False
            self.gate.reset()
            self.capture_status = "starting"
            self._worker_thread = threading.Thread(target=self._process, name="volpe-stt", daemon=True)
            self._capture_thread = threading.Thread(target=self._capture, name="volpe-capture", daemon=True)
            self._worker_thread.start()
            self._capture_thread.start()
        LOGGER.info("microphone_enabled")

    def _drain(self):
        while True:
            try:
                self._queue.get_nowait()
                self._queue.task_done()
            except queue.Empty:
                return

    def cancel_pending(self):
        """Invalidate queued/in-flight transcripts without interrupting capture."""
        with self._lock:
            self._generation += 1
            self._cancelled.set()
            self._drain()
            self._reset_capture.set()

    def disable_microphone(self):
        """Stop capture, close ALSA, clear pending PCM and suppress late results.

        An external transcription already transmitted cannot be recalled. An
        uncooperative injected adapter is not force-killed; restart is refused
        while that sole worker remains alive, preventing accumulating workers.
        """
        with self._lock:
            self._stop.set()
            self._generation += 1
            self._cancelled.set()
            self._drain()
            self.gate.reset()
            source = self._source
            self.capture_status = "mic_off"
            self._human_voice, self._quiet_since = None, None
            self._acoustic_at = float("-inf")
        if source is not None:
            self._close_source(source)
        for thread in (self._capture_thread, self._worker_thread):
            if thread and thread is not threading.current_thread():
                thread.join(timeout=1.5)
        LOGGER.info("microphone_disabled")

    close = disable_microphone

    def wait_stopped(self, timeout):
        """Bounded shutdown wait for a cooperating transcription/Brain adapter."""
        deadline = time.monotonic() + timeout
        for thread in (self._capture_thread, self._worker_thread):
            if thread and thread is not threading.current_thread():
                thread.join(timeout=max(0, deadline - time.monotonic()))
        return not any(t and t.is_alive() for t in (self._capture_thread, self._worker_thread))

    @staticmethod
    def _close_source(source):
        try:
            source.close()
        except Exception as exc:
            LOGGER.warning("capture_close_failed reason=%s", type(exc).__name__)

    def _context(self):
        try:
            context = self.context_provider()
            return context if isinstance(context, ListeningContext) else ListeningContext()
        except Exception as exc:
            LOGGER.warning("audio_context_failed reason=%s", type(exc).__name__)
            return ListeningContext()

    def _observe_acoustic(self, voiced, suppressed=False):
        with self._lock:
            now = self.clock()
            self._acoustic_at = now
            self._human_voice = voiced
            self._acoustic_suppressed = suppressed
            if voiced is not False:
                self._quiet_since = None
            elif self._quiet_since is None:
                self._quiet_since = now

    def _enqueue(self, segment):
        if segment is None:
            return
        self._count("segments")
        context = self._context()
        # Sample now AFTER the producer's observation: on Linux the monotonic
        # clock is precise enough that sampling before it makes a freshly read
        # context appear to come from the future. Keep the strict freshness gate.
        now = self.clock()
        if (self._stop.is_set() or self.busy()
                or not self._onset_eligible
                or not self.gate.eligible(context, now)
                or context.interlocutor_id != self._onset_context.interlocutor_id):
            self._count("context_rejected")
            self.gate.reset()
            return
        with self._lock:
            if self._stop.is_set():
                return
            job = (segment, self._generation, self._revision, context.interlocutor_id)
            try:
                self._queue.put_nowait(job)
                self.input_error = None
            except queue.Full:
                self._count("queue_dropped")

    def _capture(self):
        while not self._stop.is_set():
            source = None
            try:
                from .respeaker import ServoFilter
                gate = ServoFilter(self.settings.vad_mode) if self.servo_motion else None
                frame_size = self.settings.frame_bytes * (2 if gate else 1)
                source = self._source_factory()
                with self._lock:
                    if self._stop.is_set():
                        break
                    self._source = source
                    self.capture_status = "listening"
                while not self._stop.is_set():
                    frame = source.read_frame(frame_size, self._stop)
                    if not frame:
                        if not source.finite and not self._stop.is_set():
                            raise OSError("microphone disconnected")
                        self._enqueue(self.segmenter.finish(self.clock()))
                        if not self._stop.is_set():
                            self.capture_status = "eof"
                        return
                    if len(frame) != frame_size:
                        if source.finite:
                            self._enqueue(self.segmenter.finish(self.clock()))
                            self.capture_status = "eof"
                            return
                        raise OSError("short microphone frame")
                    if self._reset_capture.is_set():
                        if gate:
                            gate = ServoFilter(self.settings.vad_mode)
                        self.segmenter.reset()
                        self._utterance_confirmed = False
                        self._reset_capture.clear()
                    if self.busy():
                        self._was_busy=True
                        self.segmenter.reset()
                        self._utterance_confirmed = False
                        self._observe_acoustic(None, suppressed=True)
                        continue
                    if self._was_busy and gate:
                        gate = ServoFilter(self.settings.vad_mode)
                    if self._was_busy and self.performance is not None:self.performance.listening_ready()
                    self._was_busy=False
                    if gate:
                        frame, voiced = gate.feed(frame, self.servo_motion())
                        if any(gate.raw) and not voiced:
                            self._count("respeaker_filtered_frames")
                    else:
                        voiced = self.vad.is_speech(frame, self.settings.sample_rate)
                    short_before = self.segmenter.too_short
                    rejected_before = self.segmenter.too_long
                    # Keep listening while either raw channel suggests a new onset.
                    quick = self.quick_end_ms if gate and not any(gate.raw) else None
                    started, segment = self.segmenter.feed(frame, voiced, self.clock(), quick_end_ms=quick)
                    if self.segmenter.too_long != rejected_before:
                        self.input_error = 'utterance_too_long'
                    if (self.segmenter.too_short != short_before and not self._processing
                            and not self.input_error and not self.turn_error):
                        self.input_error = 'utterance_too_short'
                    if started:
                        self._onset_context = self._context()
                        self._onset_eligible = self.gate.eligible(self._onset_context, self.clock())
                        self._count('onset_candidates')
                    confirmed = self.segmenter.speech_confirmed
                    self._observe_acoustic(confirmed)
                    if confirmed and not self._utterance_confirmed:
                        # Reserve only an already eligible, confirmed turn. VAD
                        # alone cannot revive expired or ambiguous attention.
                        context = self._context()
                        now = self.clock()
                        if (self._onset_eligible and self.gate.eligible(context, now)
                                and context.interlocutor_id == self._onset_context.interlocutor_id):
                            lifetime = self.settings.max_segment_ms / 1000 + self.settings.segment_ttl_seconds + 1
                            self.on_utterance(lifetime)
                            self.gate.reserve_utterance(context, now, lifetime)
                        with self._lock:
                            self._revision += 1
                            self._cancelled.set()  # Only confirmed speech supersedes STT.
                            self._drain()
                        self._count("speech_started")
                    self._utterance_confirmed = confirmed
                    self._enqueue(segment)
            except Exception as exc:
                if not self._stop.is_set():
                    self._count("capture_errors")
                    self.capture_status = "reconnecting"
                    LOGGER.warning("capture_unavailable reason=%s", type(exc).__name__)
                # Never join samples across a USB gap or a capture failure.
                self.segmenter.reset()
                self._observe_acoustic(None)
                self.cancel_pending()
                self.gate.reset()
                if source is not None and source.finite:
                    self.capture_status = "error"
                    return
            finally:
                if source is not None:
                    self._close_source(source)
                with self._lock:
                    self._source = None
            if self._stop.wait(self.settings.reconnect_seconds):
                break
        self.segmenter.reset()

    def _valid(self, generation, revision):
        return (not self._stop.is_set() and generation == self._generation
                and revision == self._revision and not self._cancelled.is_set())

    def _process(self):
        while not self._stop.is_set():
            try:
                segment, generation, revision, interlocutor = self._queue.get(timeout=0.1)
            except queue.Empty:
                continue
            trace=None;outcome="failed"
            try:
                with self._lock:
                    self._cancelled = threading.Event()
                    valid = self._valid(generation, revision)
                    self._processing = valid
                if not valid or self.clock() - segment.ended_at > self.settings.segment_ttl_seconds:
                    if valid:
                        self.turn_error = "expired"
                    self._count("stale_dropped")
                    continue
                if self.transcriber is None or self.on_text is None:
                    self.turn_error = "transcription_failed"
                    self._count("transcriber_unavailable")
                    continue
                before_context = self._context()
                if (self.busy() or not self.gate.eligible(before_context, self.clock())
                        or before_context.interlocutor_id != interlocutor):
                    self._count("busy_or_context_rejected")
                    continue
                if self.performance is not None:
                    trace=self.performance.begin("audio")
                    for stage,at in (("onset",segment.onset_at),("confirmed",segment.confirmed_at),("last_voice",segment.last_voice_at),("segment_ready",segment.ended_at)):
                        if at is not None:self.performance.mark(stage,at)
                    self.performance.mark("stt_start")
                self._count("transcriptions")
                self.transcribing = True
                text = self.transcriber.transcribe_segment(segment, self._cancelled)
                self.transcribing = False
                if self.performance is not None:self.performance.mark("stt_end")
                if not self._valid(generation, revision) or self.busy():
                    self._count("interrupted")
                    continue
                if not isinstance(text, str):
                    self.turn_error = "invalid_transcript"
                    self._count("invalid_transcript")
                    continue
                if not text.strip():
                    self.turn_error = 'empty_transcript'
                    self._count('empty_transcripts')
                    continue
                context = self._context()
                if context.interlocutor_id != interlocutor:
                    self.gate.reset()
                    self._count("interlocutor_changed")
                    continue
                decision = self.gate.decide(text, context, self.clock())
                if decision not in {"probably_addressed", "active_interaction"}:
                    self.turn_error = "attention"
                    self._count("addressee_rejected")
                    continue
                # Check again after slow STT: do not deliver stale conversations.
                if self.clock() - segment.ended_at > self.settings.segment_ttl_seconds:
                    self.turn_error = "expired"
                    self._count("stale_dropped")
                    continue
                self.turn_error = None
                accepted=self.on_text(text)
                outcome="completed" if accepted else "cancelled"
                if (accepted is True and not self._stop.is_set()
                        and revision == self._revision):
                    # TTS deliberately invalidates pending STT generations. It
                    # must not prevent this already accepted turn opening a session.
                    self.gate.accept(context, self.clock())
                    self._count("accepted")
                    LOGGER.info("audio_turn_accepted reason=%s duration_ms=%d", decision, segment.duration_ms)
            except TurnCancelled:
                outcome='cancelled'
                self._count('interrupted')
            except Exception as exc:
                if self._valid(generation, revision):
                    reason = getattr(exc, "reason", "")
                    if self.transcribing:
                        allowed = ("network", "budget", "authentication", "configuration", "protocol", "service")
                        self.turn_error = reason if reason in allowed else "transcription_failed"
                    else:
                        self.turn_error = "response_failed"
                self._count("processing_errors")
                LOGGER.warning("audio_processing_failed reason=%s", type(exc).__name__)
            finally:
                self.transcribing = False
                # Release potentially private PCM/text promptly, never append logs/history.
                segment = None
                text = None
                with self._lock:
                    self._processing = False
                self._queue.task_done()
                if self.performance is not None:self.performance.finish(trace,outcome)

    def wait_idle(self, timeout=5):
        """Test/diagnostic helper; capture and processing remain asynchronous."""
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            if (not self._capture_thread or not self._capture_thread.is_alive()) and self._queue.unfinished_tasks == 0:
                return True
            time.sleep(0.01)
        return False
