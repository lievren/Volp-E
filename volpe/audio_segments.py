"""Fixed-size WebRTC frames and bounded, deterministic speech segmentation."""

import io
import math
import wave
from collections import deque
from dataclasses import dataclass


@dataclass(frozen=True)
class ListeningSettings:
    sample_rate: int = 16000
    frame_ms: int = 20
    vad_mode: int = 2
    pre_roll_ms: int = 200
    onset_frames: int = 3
    minimum_speech_ms: int = 200
    end_silence_ms: int = 600
    max_segment_ms: int = 12000
    queue_size: int = 2
    segment_ttl_seconds: float = 5.0
    reconnect_seconds: float = 2.0
    echo_tail_seconds: float = 0.7
    prefer_respeaker: bool = True

    def __post_init__(self):
        if type(self.prefer_respeaker) is not bool:
            raise ValueError("prefer_respeaker must be boolean")
        if self.sample_rate != 16000 or self.frame_ms != 20:
            raise ValueError("listener requires 16 kHz, mono S16_LE, 20 ms frames")
        for name, low, high in (("vad_mode", 0, 3), ("pre_roll_ms", 60, 500),
                                ("onset_frames", 1, 5), ("minimum_speech_ms", 100, 1000),
                                ("end_silence_ms", 200, 2000), ("max_segment_ms", 2000, 60000),
                                ("queue_size", 1, 4)):
            value = getattr(self, name)
            if type(value) is not int or not low <= value <= high:
                raise ValueError("invalid " + name)
        if self.pre_roll_ms < self.onset_frames * self.frame_ms:
            raise ValueError("pre-roll must retain the entire onset")
        for name in ("segment_ttl_seconds", "reconnect_seconds", "echo_tail_seconds"):
            value = getattr(self, name)
            if isinstance(value, bool) or not isinstance(value, (int, float)) or not math.isfinite(value) or not 0 < value <= 30:
                raise ValueError("invalid " + name)

    @property
    def frame_bytes(self):
        return self.sample_rate * self.frame_ms // 1000 * 2


class WebRtcVad:
    """One C-backed VAD instance per listener, no neural model or fallback guess."""

    def __init__(self, mode=2):
        try:
            import webrtcvad
        except ImportError as exc:
            raise RuntimeError("install requirements-audio.txt to enable WebRTC VAD") from exc
        self._vad = webrtcvad.Vad(mode)

    def is_speech(self, pcm, sample_rate):
        return self._vad.is_speech(pcm, sample_rate)


@dataclass(frozen=True)
class SpeechSegment:
    pcm: bytes
    sample_rate: int
    voiced_ms: int
    ended_at: float
    reason: str
    onset_at: float = None
    confirmed_at: float = None
    last_voice_at: float = None

    @property
    def duration_ms(self):
        return len(self.pcm) * 1000 // (self.sample_rate * 2)

    def wav_bytes(self):
        """In-memory WAV for a transcription adapter; never writes to disk."""
        out = io.BytesIO()
        with wave.open(out, "wb") as wav:
            wav.setnchannels(1)
            wav.setsampwidth(2)
            wav.setframerate(self.sample_rate)
            wav.writeframes(self.pcm)
        return out.getvalue()


class SpeechSegmenter:
    """Onset debounce, pre-roll, end silence, and drain after oversized speech.

    feed returns (speech_started, completed_segment). Large utterances are
    discarded whole and cannot trigger further segments until a quiet gap.
    """

    def __init__(self, settings):
        self.settings = settings
        self.too_long = 0
        self.too_short = 0
        self.reset()

    def reset(self):
        self._pre = deque(maxlen=self.settings.pre_roll_ms // self.settings.frame_ms)
        self._onset = 0
        self._buffer = bytearray()
        self._voiced = 0
        self._hesitation = False
        self._silence = 0
        self.active = False
        self._draining = False
        self.onset_at=self.confirmed_at=self.last_voice_at=None

    @property
    def buffered_bytes(self):
        return len(self._buffer) + len(self._pre) * self.settings.frame_bytes

    @property
    def speech_confirmed(self):
        return self.active and self._voiced >= self.settings.minimum_speech_ms

    def feed(self, frame, voiced, now, *, quick_end_ms=None):
        s = self.settings
        if len(frame) != s.frame_bytes:
            raise ValueError("invalid PCM frame size")
        if self._draining:
            self._silence = 0 if voiced else self._silence + s.frame_ms
            if self._silence >= s.end_silence_ms:
                self.reset()
            return False, None
        if not self.active:
            if voiced and self._onset==0:self.onset_at=now
            elif not voiced:self.onset_at=None
            if voiced:self.last_voice_at=now
            self._pre.append((frame, voiced))
            self._onset = self._onset + 1 if voiced else 0
            if self._onset < s.onset_frames:
                return False, None
            self.active = True
            self._buffer.extend(b"".join(item for item, _ in self._pre))
            self._voiced = sum(s.frame_ms for _, flag in self._pre if flag)
            self._pre.clear()
            if self.speech_confirmed:self.confirmed_at=now
            return True, None
        self._buffer.extend(frame)
        if voiced:
            if self._silence >= 240:
                self._hesitation = True
            self._voiced += s.frame_ms
            self._silence = 0
            self.last_voice_at=now
            if self.speech_confirmed and self.confirmed_at is None:self.confirmed_at=now
        else:
            self._silence += s.frame_ms
        if len(self._buffer) >= s.max_segment_ms * s.sample_rate * 2 // 1000:
            self.too_long += 1
            self.reset()
            self._draining = True
            return False, None
        # Use the shorter tail only after sustained, uninterrupted speech.
        # Keep the full pause for short starts, hesitations and oversized input.
        tail = s.end_silence_ms
        if quick_end_ms is not None and self._voiced >= 1200 and not self._hesitation:
            tail = min(tail, max(600, quick_end_ms))
        if self._silence >= tail:
            return False, self.finish(now, "silence")
        return False, None

    def finish(self, now, reason="eof"):
        segment = None
        if self.active and self._voiced >= self.settings.minimum_speech_ms:
            # Retain 200 ms tail, without sending the full end-of-turn silence.
            trim = max(0, self._silence - 200) * self.settings.sample_rate * 2 // 1000
            pcm = bytes(self._buffer[:-trim] if trim else self._buffer)
            segment = SpeechSegment(pcm, self.settings.sample_rate, self._voiced, now, reason,
                                    self.onset_at,self.confirmed_at,self.last_voice_at)
        elif self.active:
            self.too_short += 1
        self.reset()
        return segment
