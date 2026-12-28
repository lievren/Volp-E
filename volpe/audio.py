"""Local TTS plus asynchronous, context-filtered listening without a wake word."""

import re
import math
import subprocess
import threading
import time
import logging
import wave
import tempfile
from pathlib import Path
from typing import Protocol

from .audio_interaction import ListeningContext
from .audio_listener import AudioListener
from .audio_segments import ListeningSettings
from .ai_types import ProviderError
from .voice_profile import local_voice, validate_profile, obsidienne_pcm


class _OutputCancellation:
    def __init__(self, manager):
        self.manager = manager

    def is_set(self):
        return self.manager._is_output_cancelled()


class SpeechRecognizer(Protocol):
    def transcribe(self, wav_path):
        """Return transcribed text or raise when unavailable."""
        ...


def attenuate_pcm(content, volume):
    """Attenuate signed mono PCM before lip synchronisation. Never boost."""
    if type(volume) is not int or not 0 <= volume <= 100:
        raise ValueError('invalid volume')
    gain = volume / 100
    try:
        import audioop
    except ImportError:
        from array import array
        return array('h', (int(sample * gain) for sample in array('h', content))).tobytes()
    return audioop.mul(content, 2, gain)


class AudioManager:
    def __init__(self, enabled=False, timeout=12, runner=subprocess.run, recognizer=None,
                 *, settings=None, microphone_device="default", silent=False,
                 segment_transcriber=None, clock=time.monotonic, output_device="default",
                 local_tts_amplitude=70, local_tts_rate=175, local_tts_max_seconds=60,
                 local_voice_profile="classic"):
        validate_profile(local_voice_profile)
        self.local_voice_profile = local_voice_profile
        if type(local_tts_amplitude) is not int or not 1 <= local_tts_amplitude <= 100:
            raise ValueError('local_tts_amplitude must be in 1..100')
        self.companion_volume = 100
        self.local_tts_amplitude = local_tts_amplitude
        if type(local_tts_rate) is not int or not 100 <= local_tts_rate <= 250:
            raise ValueError('local_tts_rate must be in 100..250')
        self.local_tts_rate = local_tts_rate
        if (type(local_tts_max_seconds) not in (int,float) or not math.isfinite(local_tts_max_seconds)
                or not 20 <= local_tts_max_seconds <= 120):
            raise ValueError('local_tts_max_seconds must be in 20..120')
        self.local_tts_max_seconds = local_tts_max_seconds
        self.last_output_error = None
        self.performance=None
        self.enabled = enabled
        self.timeout = timeout
        self.runner = runner
        self.recognizer = recognizer
        self.settings = settings or ListeningSettings()
        self.microphone_device = microphone_device
        self.fallback_device = microphone_device
        self.servo_motion = None
        self.output_device = output_device
        self.silent = silent
        self.segment_transcriber = segment_transcriber
        self._synthesizer = None
        self.clock = clock
        self._speaking = threading.Event()
        self._echo_until = 0.0
        self._output_lock = threading.Lock()
        self._output_cancelled = threading.Event()
        self._external_output_cancel = None
        self._reserve_clip = None
        self._output_guard = None
        self._activity_observer = None
        self.activity_phase = "idle"
        self._level_observer = None
        self._local_phrases = {}
        self._listener = None
        self._lifecycle_lock = threading.RLock()
        self._context_provider = ListeningContext
        self._on_text = None
        self._on_utterance = lambda seconds: None
        self._busy_provider = lambda: False

    @classmethod
    def from_config(cls, config):
        return cls(config.audio_enabled, config.audio_timeout, settings=config.listening,
                   microphone_device=config.microphone_device, silent=config.audio_silent,
                   output_device=config.audio_output_device, local_tts_amplitude=config.local_tts_amplitude,
                   local_tts_rate=config.local_tts_rate, local_tts_max_seconds=config.local_tts_max_seconds,
                   local_voice_profile=config.local_voice_profile)

    def configure_listening(self, *, context_provider, on_text, busy=lambda: False,
                            on_utterance=lambda seconds: None):
        """Bind trusted attention context and Brain callback before listening starts."""
        with self._lifecycle_lock:
            if self._listener is not None:
                raise RuntimeError("configure listening before the first start")
            self._context_provider, self._on_text, self._busy_provider = context_provider, on_text, busy
            self._on_utterance = on_utterance

    def output_busy(self):
        return self._speaking.is_set() or self.clock() < self._echo_until

    def set_activity_observer(self, callback):
        """Quick metadata-only observer for mouth/behavior state; never passes text."""
        if callback is not None and not callable(callback):
            raise ValueError("activity observer must be callable")
        self._activity_observer = callback

    def _notify_activity(self, phase):
        self.activity_phase = phase
        if self._activity_observer is not None:
            try:
                self._activity_observer(phase)
            except Exception as exc:
                logging.getLogger(__name__).warning("audio_activity_failed reason=%s", type(exc).__name__)

    def set_level_observer(self, callback):
        """Optional mouth envelope observer; receives only a normalized number."""
        if callback is not None and not callable(callback):
            raise ValueError("level observer must be callable")
        self._level_observer = callback

    def _notify_level(self, value):
        if self._level_observer is not None:
            try:
                self._level_observer(value)
            except Exception as exc:
                logging.getLogger(__name__).warning("audio_level_failed reason=%s", type(exc).__name__)

    def prime_interaction(self, context):
        listener = self._listener
        if listener is not None and not listener._stop.is_set() and listener.gate.eligible(context, self.clock()):
            listener.gate.accept(context, self.clock())

    def attach_transcriber(self, transcriber):
        """Install/replace a bounded, cancellation-aware PCM transcription adapter."""
        if transcriber is not None and not callable(getattr(transcriber, "transcribe_segment", None)):
            raise ValueError("transcriber must implement transcribe_segment")
        with self._lifecycle_lock:
            self.segment_transcriber = transcriber
            if self._listener is not None:
                self._listener.cancel_pending()
                self._listener.transcriber = transcriber

    def attach_synthesizer(self, synthesizer):
        if synthesizer is not None and not callable(getattr(synthesizer, "synthesize_sync", None)):
            raise ValueError("synthesizer must implement synthesize_sync")
        self._synthesizer = synthesizer

    @staticmethod
    def _phrase_key(text):
        return re.sub(r"\bvolp\s*[- ]?\s*e\b", "Volpi", " ".join(text.split()), flags=re.IGNORECASE)

    @staticmethod
    def _read_phrase(path, rates=(16000, 24000), max_seconds=20):
        if type(max_seconds) not in (int,float) or not math.isfinite(max_seconds) or not 1 <= max_seconds <= 120:
            raise ValueError('invalid audio duration bound')
        if Path(path).stat().st_size > max(1048576, int(max(rates)*2*max_seconds)+4096):
            raise ValueError("local recording too large")
        with wave.open(str(path), "rb") as clip:
            rate = clip.getframerate()
            if (clip.getnchannels() != 1 or clip.getsampwidth() != 2 or rate not in rates
                    or clip.getcomptype() != "NONE" or not 0 < clip.getnframes() <= rate * max_seconds):
                raise ValueError("recording must be bounded mono 16-bit PCM at an accepted sample rate")
            pcm = clip.readframes(clip.getnframes())
            if len(pcm) != clip.getnframes() * 2:
                raise ValueError("truncated local recording")
            return rate, pcm

    def register_local_phrase(self, text, path):
        """Explicit configuration only; keep paths, not all recordings in memory."""
        if not isinstance(text, str) or not text.strip() or len(text) > 2000:
            raise ValueError("invalid local phrase")
        self._read_phrase(path)
        with self._lifecycle_lock:
            key = self._phrase_key(text)
            if key not in self._local_phrases and len(self._local_phrases) >= 20:
                raise ValueError("too many local recordings")
            self._local_phrases[key] = Path(path)

    def interrupt_output(self):
        self._output_cancelled.set()
        if self._listener is not None:
            self._listener.cancel_pending()

    def _is_output_cancelled(self):
        cancelled = (self._output_cancelled.is_set() or self.silent
                     or (self._external_output_cancel is not None and self._external_output_cancel.is_set()))
        if not cancelled and self._output_guard is not None:
            try:
                cancelled = not self._output_guard()
            except Exception:
                cancelled = True
        return cancelled

    def select_array(self, motion):
        from .respeaker import DEVICE
        with self._lifecycle_lock:
            if bool(motion) == bool(self.servo_motion):
                return
            if self._listener and not self._listener.wait_stopped(0):
                raise RuntimeError("previous audio worker is still stopping")
            self._listener = None
            self.microphone_device = DEVICE if motion else self.fallback_device
            self.servo_motion = motion

    def start_listening(self, source_factory=None, vad=None):
        with self._lifecycle_lock:
            if self.servo_motion:
                from .respeaker import open_array
                source_factory = lambda: open_array(self.settings)
            if self._listener is None:
                from dataclasses import replace
                settings = self.settings
                if self.servo_motion:
                    settings = replace(settings, pre_roll_ms=max(400, settings.pre_roll_ms),
                                       end_silence_ms=max(800, settings.end_silence_ms))
                self._listener = AudioListener(settings=settings, device=self.microphone_device,
                    vad=vad, transcriber=self.segment_transcriber,
                    context_provider=self._context_provider, on_text=self._on_text,
                    on_utterance=self._on_utterance,
                    busy=lambda: self.output_busy() or self._busy_provider(), clock=self.clock)
            self._listener.quick_end_ms = self.settings.end_silence_ms if self.servo_motion else None
            self._listener.servo_motion = self.servo_motion
            self._listener.performance=self.performance
            self._listener.start(source_factory)
            return self._listener

    enable_microphone = start_listening

    def disable_microphone(self):
        with self._lifecycle_lock:
            if self._listener is not None:
                self._listener.disable_microphone()

    def set_silent(self, enabled=True):
        """Suppress future TTS, keeping capture and eligible text interactions active."""
        if type(enabled) is not bool:
            raise ValueError("silent mode must be boolean")
        self.silent = enabled
        if enabled:
            self._output_cancelled.set()

    def array_speech_active(self):
        if not self.servo_motion or not self._listener:
            return False
        state = self._listener.snapshot()
        at = state['acoustic_observed_at']
        return (state['microphone_enabled'] and state['speech_active'] is True
                and not state['acoustic_suppressed'] and at is not None
                and 0 <= self.clock()-at < .15 and not self.output_busy())

    def listening_status(self):
        base = {"microphone_enabled": False, "capture": "mic_off", "processing": False,
                "queued_segments": 0, "buffered_bytes": 0, "metrics": {}, "speech_active": None,
                "acoustic_observed_at": None, "quiet_since": None, "acoustic_suppressed": False}
        if self._listener is not None:
            base.update(self._listener.snapshot())
        return {**base, "silent": self.silent, "output_busy": self.output_busy(),
                'output_error': self.last_output_error}

    def close(self):
        self._output_cancelled.set()
        self.disable_microphone()

    def wait_stopped(self, timeout=5):
        return self._listener is None or self._listener.wait_stopped(timeout)

    def _speak_process(self, text):
        """Supervise real TTS so silent mode also interrupts current playback."""
        args, text = local_voice(text, self.local_voice_profile, self.local_tts_amplitude, self.local_tts_rate)
        if self.companion_volume != 100 or self.output_device != "default" or self.local_voice_profile == "obsidienne_v4":
            # A short temporary PCM clip gives ALSA an explicit output device
            # and supplies real levels to Mouth. Never persist conversation audio.
            with tempfile.TemporaryDirectory(prefix='volpe-tts-') as folder:
                path = Path(folder) / 'speech.wav'
                result = self._play_process(args + ['-w', str(path), '--stdin'], text,
                                            text_mode=True, phase='preparing')
                if result != 'spoken':
                    return result
                rate, pcm = self._read_phrase(path, rates=(16000, 22050, 24000), max_seconds=self.local_tts_max_seconds)
                if self.local_voice_profile == "obsidienne_v4" and not self._is_output_cancelled():
                    rate, pcm = obsidienne_pcm(pcm, rate, self.local_tts_amplitude)
                if self.performance is not None:self.performance.mark("tts_ready")
                if self._is_output_cancelled():
                    return 'silent' if self.silent else 'interrupted'
                return self._play_process(self._pcm_command(rate), pcm, sample_rate=rate)
        return self._play_process(args + ["--stdin"], text, text_mode=True)

    def _pcm_command(self, rate):
        return ['aplay', '-q', '-D', self.output_device, '-t', 'raw', '-f', 'S16_LE',
                '-c', '1', '-r', str(rate)]

    def _play_process(self, command, content, text_mode=False, sample_rate=None, phase='speaking'):
        timeout = self.timeout
        if sample_rate is not None:
            if type(sample_rate) is not int or sample_rate <= 0 or len(content)%2:
                raise ValueError('invalid playback PCM')
            duration = len(content)/(2*sample_rate)
            if duration > self.local_tts_max_seconds or (
                    self._reserve_clip is not None and not self._reserve_clip(duration)):
                self.last_output_error = 'clip_too_long'
                raise ValueError('playback exceeds configured duration')
            timeout = min(self.local_tts_max_seconds+3, max(self.timeout, duration+3))
        elif text_mode and phase == 'speaking':
            timeout = self.local_tts_max_seconds+3
        levels = None
        if sample_rate is not None:
            from .array_output import OUTPUT, limit_pcm, playback_levels
            if self.output_device == OUTPUT:
                content = limit_pcm(content)
            if self.companion_volume != 100:
                content = attenuate_pcm(content, self.companion_volume)
        if sample_rate is not None and self._level_observer is not None:
            from .mouth_audio import pcm_levels
            levels = pcm_levels(content, sample_rate, max_seconds=self.local_tts_max_seconds)
        # Python 3.9/Linux can stop feeding a partially written stdin pipe when
        # communicate() is retried after a timeout with input=None. A private,
        # unnamed file lets the player read at its own pace while we continue
        # monitoring cancellation/levels, without a writer thread or pipe stall.
        with tempfile.TemporaryFile() as stream:
            stream.write(content.encode('utf-8') if text_mode else content)
            stream.seek(0)
            if sample_rate is not None and self.output_device == OUTPUT:
                with playback_levels():
                    if self._is_output_cancelled():
                        return "silent" if self.silent else "interrupted"
                    return self._supervise_process(command, stream, levels, phase, text_mode, timeout)
            return self._supervise_process(command, stream, levels, phase, text_mode, timeout)

    def _supervise_process(self, command, input_stream, levels, phase, text_mode, timeout):
        process = subprocess.Popen(command, stdin=input_stream, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.DEVNULL, text=text_mode)
        deadline = time.monotonic() + timeout
        if self.performance is not None and phase=="speaking":self.performance.mark("playback_launch")
        self._notify_activity(phase)
        playback_started = time.monotonic()
        try:
            while True:
                if self._is_output_cancelled():
                    return "silent" if self.silent else "interrupted"
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    self.last_output_error = 'playback_timeout' if phase == 'speaking' else 'synthesis_timeout'
                    raise subprocess.TimeoutExpired(command[0], timeout)
                if levels is not None:
                    index = int((time.monotonic() - playback_started) * 50)
                    self._notify_level(levels[index] if index < len(levels) else 0.0)
                try:
                    process.communicate(timeout=min(0.02 if levels is not None else 0.1, remaining))
                    if process.returncode:
                        raise subprocess.CalledProcessError(process.returncode, command[0])
                    return "spoken"
                except subprocess.TimeoutExpired:
                    pass
        finally:
            self._notify_level(0.0)
            if process.poll() is None:
                process.kill()
            process.communicate(timeout=1)

    def speak(self, text, cancelled=None, *, local_only=False, before_play=None, reserve_clip=None):
        if not self.enabled:
            return "disabled"
        if self.silent:
            return "silent"
        if cancelled is not None and cancelled.is_set():
            return "interrupted"
        text = self._phrase_key(text)
        # stdin avoids interpreting user text as executable arguments.
        with self._output_lock:
            if self.silent:
                return "silent"
            if cancelled is not None and cancelled.is_set():
                return "interrupted"
            self._external_output_cancel = cancelled
            self._reserve_clip = reserve_clip
            self.last_output_error = None
            self._output_guard = before_play
            self._output_cancelled.clear()
            self._speaking.set()
            if self.performance is not None:self.performance.mark("tts_start")
            self._notify_activity("preparing")
            if self._listener is not None:
                self._listener.cancel_pending()
            try:
                if self._is_output_cancelled():
                    return "interrupted"
                with self._lifecycle_lock:
                    recording = self._local_phrases.get(text)
                if recording is not None:
                    try:
                        rate, pcm = self._read_phrase(recording)
                        if self.performance is not None:self.performance.mark("tts_ready")
                        return self._play_process(self._pcm_command(rate), pcm, sample_rate=rate)
                    except (OSError, ValueError, EOFError, wave.Error) as exc:
                        logging.getLogger(__name__).warning("local_recording_failed reason=%s", type(exc).__name__)
                if self._synthesizer is not None and not local_only:
                    try:
                        clip = self._synthesizer.synthesize_sync(text, _OutputCancellation(self))
                        if self.performance is not None:self.performance.mark("tts_ready")
                        if self._is_output_cancelled():
                            return "silent" if self.silent else "interrupted"
                        return self._play_process(self._pcm_command(clip.sample_rate), clip.pcm,
                                                  sample_rate=clip.sample_rate)
                    except ProviderError as exc:
                        if self._is_output_cancelled():
                            return "silent" if self.silent else "interrupted"
                        logging.getLogger(__name__).warning("cloud_speech_fallback reason=%s", type(exc).__name__)
                if self.runner is subprocess.run:
                    return self._speak_process(text)
                self._notify_activity("speaking")
                args, spoken = local_voice(text, self.local_voice_profile, self.local_tts_amplitude, self.local_tts_rate)
                self.runner(args + ["--stdin"], input=spoken,
                            text=True, check=True, timeout=self.timeout,
                            stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
            except (OSError, subprocess.SubprocessError, ValueError, wave.Error):
                if not self._is_output_cancelled() and not self.last_output_error:
                    self.last_output_error = "voice_failed"
                raise
            finally:
                if self.performance is not None:
                    self.performance.mark("playback_end");self.performance.expect_listening()
                self._echo_until = self.clock() + self.settings.echo_tail_seconds
                self._speaking.clear()
                self._external_output_cancel = None
                self._reserve_clip = None
                self._output_guard = None
                self._notify_activity("idle")
        return "spoken"

    def transcribe(self, path):
        if self.recognizer is None:
            raise RuntimeError("STT not configured in V0.1; text input remains available")
        return self.recognizer.transcribe(path)
