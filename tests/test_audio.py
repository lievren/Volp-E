"""No microphone required: segmentation, policy, faults, cancellation and WAV."""

import contextlib
import importlib.util
import io
import json
import queue
import subprocess
import tempfile
import threading
import time
import tracemalloc
import unittest
import wave
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from volpe.audio import AudioManager
from volpe.audio_diagnostic import main as diagnostic
from volpe.audio_interaction import InteractionGate, ListeningContext
from volpe.audio_listener import AudioListener
from volpe.audio_segments import ListeningSettings, SpeechSegmenter, WebRtcVad
from volpe.audio_sources import ArecordSource, WavSource
from volpe.config import load_config
from volpe.core import BrainCore


SETTINGS = ListeningSettings()
QUIET = b"\0" * SETTINGS.frame_bytes
VOICE = b"\x01\x01" * (SETTINGS.frame_bytes // 2)
ROOT = Path(__file__).resolve().parents[1]


class MarkerVad:
    """Deterministic test double, NOT a production energy-VAD fallback."""
    def is_speech(self, frame, rate):
        return frame[0] != 0


class SequenceSource:
    finite = True

    def __init__(self, frames):
        self.frames = iter(frames)
        self.closed = False

    def read_frame(self, size, stop):
        return b"" if self.closed or stop.is_set() else next(self.frames, b"")

    def close(self):
        self.closed = True


class ManualSource:
    finite = False

    def __init__(self):
        self.queue = queue.Queue()
        self.closed = False

    def read_frame(self, size, stop):
        while not stop.is_set() and not self.closed:
            try:
                value = self.queue.get(timeout=0.02)
                if isinstance(value, Exception):
                    raise value
                return value
            except queue.Empty:
                pass
        return b""

    def utterance(self):
        for frame in [QUIET] * 10 + [VOICE] * 15 + [QUIET] * 30:
            self.queue.put(frame)

    def close(self):
        self.closed = True


def engaged(now=None, **changes):
    return replace(ListeningContext(time.monotonic() if now is None else now,
                                   1, True, True, False, "person-a"), **changes)


def write_wav(path, frames, channels=1, rate=16000):
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(channels)
        wav.setsampwidth(2)
        wav.setframerate(rate)
        for frame in frames:
            wav.writeframesraw(frame)


class SegmentTests(unittest.TestCase):
    def feed(self, segmenter, frames):
        segments, starts = [], 0
        for i, frame in enumerate(frames):
            started, segment = segmenter.feed(frame, frame is VOICE, i * 0.02)
            starts += started
            if segment:
                segments.append(segment)
        return starts, segments

    def test_pre_roll_onset_and_end_silence(self):
        segmenter = SpeechSegmenter(SETTINGS)
        starts, segments = self.feed(segmenter, [QUIET] * 20 + [VOICE] * 15 + [QUIET] * 30)
        self.assertEqual(starts, 1)
        self.assertEqual(len(segments), 1)
        self.assertEqual(segments[0].voiced_ms, 300)
        self.assertEqual(segments[0].duration_ms, 640)  # 140 pre + 300 voice + 200 tail.
        self.assertEqual(segments[0].reason, "silence")
        with wave.open(io.BytesIO(segments[0].wav_bytes())) as wav:
            self.assertEqual((wav.getnchannels(), wav.getsampwidth(), wav.getframerate()), (1, 2, 16000))

    def test_click_short_voice_and_ambient_silence_rejected(self):
        segmenter = SpeechSegmenter(SETTINGS)
        starts, segments = self.feed(segmenter, [QUIET] * 10 + [VOICE] * 2 + [QUIET] * 40)
        self.assertEqual((starts, segments), (0, []))
        starts, segments = self.feed(segmenter, [VOICE] * 3 + [QUIET] * 30)
        self.assertEqual(starts, 1)
        self.assertEqual(segments, [])
        self.assertEqual(segmenter.too_short, 1)

    def test_short_pause_keeps_one_utterance_and_long_pause_splits(self):
        segmenter = SpeechSegmenter(SETTINGS)
        starts, segments = self.feed(segmenter, [VOICE] * 15 + [QUIET] * 10 + [VOICE] * 15 + [QUIET] * 30)
        self.assertEqual((starts, len(segments)), (1, 1))
        starts, segments = self.feed(segmenter, [VOICE] * 15 + [QUIET] * 30 + [VOICE] * 15 + [QUIET] * 30)
        self.assertEqual((starts, len(segments)), (2, 2))

    def test_max_duration_discards_until_quiet(self):
        settings = replace(SETTINGS, max_segment_ms=2000)
        segmenter = SpeechSegmenter(settings)
        starts, segments = self.feed(segmenter, [VOICE] * 1000 + [QUIET] * 30 + [VOICE] * 15 + [QUIET] * 30)
        self.assertEqual(starts, 2)
        self.assertEqual(len(segments), 1)
        self.assertEqual(segmenter.too_long, 1)
        self.assertLessEqual(segmenter.buffered_bytes, settings.pre_roll_ms * 32)

    def test_eof_emits_useful_speech_and_partial_frame_rejected(self):
        segmenter = SpeechSegmenter(SETTINGS)
        self.feed(segmenter, [VOICE] * 15)
        self.assertEqual(segmenter.finish(1).reason, "eof")
        with self.assertRaises(ValueError):
            segmenter.feed(b"short", True, 1)

    def test_two_hours_synthetic_stream_has_bounded_storage(self):
        segmenter = SpeechSegmenter(SETTINGS)
        tracemalloc.start()
        before = tracemalloc.get_traced_memory()[0]
        try:
            for index in range(360000):  # 2 h at 20 ms/frame, processed faster than real time.
                segmenter.feed(QUIET, False, index * 0.02)
            current, _ = tracemalloc.get_traced_memory()
            self.assertLess(current - before, 65536)
            self.assertLessEqual(segmenter.buffered_bytes, 6400)
        finally:
            tracemalloc.stop()

    def test_settings_reject_unbounded_or_invalid_values(self):
        for changes in ({"queue_size": 0}, {"queue_size": 100}, {"max_segment_ms": 999999},
                        {"vad_mode": 4}, {"frame_ms": 25}, {"sample_rate": 44100},
                        {"reconnect_seconds": float("nan")}, {"onset_frames": True}):
            with self.subTest(changes=changes), self.assertRaises(ValueError):
                replace(SETTINGS, **changes)


class GateTests(unittest.TestCase):
    def test_vad_presence_or_direct_text_alone_cannot_engage(self):
        gate = InteractionGate()
        for context in (ListeningContext(), engaged(1, attention_to_robot=False),
                        engaged(1, nearby=False), engaged(1, person_count=2),
                        engaged(1, other_conversation=True), engaged(1, interlocutor_id=""),
                        engaged(1, other_conversation=None),
                        engaged(1, observed_at="invalid"), engaged(1, interlocutor_id=["a"]),
                        engaged(1, observed_at=-5)):
            self.assertEqual(gate.decide("Bonjour", context, 1), "uncertain_context")

    def test_natural_direct_questions_do_not_require_wake_word(self):
        gate = InteractionGate()
        for text in ("Bonjour", "Salut !", "Peux-tu m'aider ?", "Dis-moi ce que tu en penses", "Tu peux regarder ?"):
            self.assertEqual(gate.decide(text, engaged(1), 1), "probably_addressed")
        self.assertEqual(gate.decide("Paul, tu as acheté du pain ?", engaged(1), 1), "uncertain_addressee")

    def test_session_expiry_identity_change_and_other_conversation(self):
        gate = InteractionGate()
        gate.accept(engaged(0), 0)
        self.assertEqual(gate.decide("Oui, en bleu", engaged(1), 1), "active_interaction")
        self.assertEqual(gate.decide("Oui", engaged(1, interlocutor_id="b"), 1), "uncertain_addressee")
        self.assertEqual(gate.decide("Oui", engaged(21), 21), "uncertain_addressee")
        gate.decide("Bonjour", engaged(2, other_conversation=True), 2)
        self.assertEqual(gate.decide("Oui", engaged(3), 3), "uncertain_addressee")


class ListenerTests(unittest.TestCase):
    def listener(self, frames=None, **kwargs):
        transcriber = kwargs.pop("transcriber", Mock())
        transcriber.transcribe_segment.return_value = "Bonjour"
        on_text = kwargs.pop("on_text", Mock(return_value=True))
        listener = AudioListener(vad=MarkerVad(), transcriber=transcriber,
                                 context_provider=kwargs.pop("context_provider", engaged),
                                 on_text=on_text, **kwargs)
        self.addCleanup(listener.close)
        if frames is not None:
            listener.start(lambda: SequenceSource(frames))
            self.assertTrue(listener.wait_idle(3))
        return listener, transcriber, on_text

    def test_transcription_diagnostics_are_private(self):
        from volpe.offline import ServiceOffline
        for result, expected in (("", "empty_transcript"),
                                 (ServiceOffline("private", "network"), "network"),
                                 (ServiceOffline("private", "budget"), "budget"),
                                 (OSError("private"), "transcription_failed")):
            with self.subTest(expected=expected):
                stt = Mock()
                stt.transcribe_segment.side_effect = [result]
                listener, _, callback = self.listener(
                    [QUIET] * 10 + [VOICE] * 15 + [QUIET] * 30, transcriber=stt)
                state = listener.snapshot()
                self.assertEqual(state["turn_error"], expected)
                self.assertFalse(state["transcribing"])
                self.assertNotIn("private", json.dumps(state))
                callback.assert_not_called()

    def test_voice_failure_is_cleared_by_next_playback(self):
        audio = AudioManager(enabled=True, runner=Mock(side_effect=[OSError("private"), None]))
        self.addCleanup(audio.close)
        with self.assertRaises(OSError):
            audio.speak("Bonjour")
        self.assertEqual(audio.listening_status()["output_error"], "voice_failed")
        self.assertEqual(audio.speak("Salut"), "spoken")
        self.assertIsNone(audio.listening_status()["output_error"])

    def test_stream_dispatches_in_memory_to_transcriber(self):
        listener, transcriber, callback = self.listener([QUIET] * 10 + [VOICE] * 15 + [QUIET] * 30)
        transcriber.transcribe_segment.assert_called_once()
        segment, cancel = transcriber.transcribe_segment.call_args.args
        self.assertEqual(segment.sample_rate, 16000)
        self.assertFalse(cancel.is_set())
        callback.assert_called_once_with("Bonjour")
        self.assertEqual(listener.snapshot()["metrics"]["accepted"], 1)

    def test_short_noise_does_not_display_listening_or_cancel_pending_transcription(self):
        entered, release, delivered = threading.Event(), threading.Event(), threading.Event()
        transcriber=Mock()
        def slow(segment,cancelled):
            entered.set();release.wait(3);return 'Bonjour'
        listener,_,callback=self.listener(transcriber=transcriber,
            on_text=Mock(side_effect=lambda text: delivered.set() or True))
        transcriber.transcribe_segment.side_effect=slow
        source=ManualSource();listener.start(lambda:source)
        source.utterance()
        try:
            self.assertTrue(entered.wait(2))
            token=transcriber.transcribe_segment.call_args.args[1]
            for _ in range(4):source.queue.put(VOICE)
            deadline=time.monotonic()+1
            while not source.queue.empty() and time.monotonic()<deadline:time.sleep(.005)
            time.sleep(.02)
            self.assertFalse(listener.snapshot()['speech_active'])
            self.assertFalse(token.is_set())
            for _ in range(30):source.queue.put(QUIET)
            release.set();self.assertTrue(delivered.wait(2))
            self.assertEqual(transcriber.transcribe_segment.call_count,1)
        finally:release.set()

    def test_precise_monotonic_context_is_sampled_before_freshness_check(self):
        now, lock = [100.0], threading.Lock()
        def precise_clock():
            with lock:
                now[0] += .000001
                return now[0]
        listener, transcriber, callback = self.listener(
            [QUIET] * 10 + [VOICE] * 15 + [QUIET] * 30, clock=precise_clock,
            context_provider=lambda: engaged(precise_clock()))
        transcriber.transcribe_segment.assert_called_once()
        callback.assert_called_once_with("Bonjour")

    def test_unknown_or_other_people_never_transmit_audio(self):
        for provider in (ListeningContext, lambda: engaged(person_count=2), lambda: engaged(other_conversation=True)):
            listener, transcriber, callback = self.listener([VOICE] * 15 + [QUIET] * 30, context_provider=provider)
            transcriber.transcribe_segment.assert_not_called()
            callback.assert_not_called()

    def test_unknown_addressee_ignored_after_transcription(self):
        transcriber = Mock()
        transcriber.transcribe_segment.side_effect = lambda *_: "Paul a acheté du pain"
        listener, _, callback = self.listener([VOICE] * 15 + [QUIET] * 30, transcriber=transcriber)
        callback.assert_not_called()
        self.assertEqual(listener.snapshot()["metrics"]["addressee_rejected"], 1)

    def test_busy_robot_never_transcribes_its_own_output(self):
        _, transcriber, callback = self.listener([VOICE] * 100, busy=lambda: True)
        transcriber.transcribe_segment.assert_not_called()
        callback.assert_not_called()

    def test_disable_closes_device_cancels_stt_and_drops_late_reply(self):
        entered, release = threading.Event(), threading.Event()
        transcriber = Mock()
        def slow(segment, cancelled):
            entered.set()
            release.wait(3)
            return "Bonjour"
        transcriber.transcribe_segment.side_effect = slow
        listener, _, callback = self.listener(transcriber=transcriber)
        source = ManualSource()
        listener.start(lambda: source)
        source.utterance()
        try:
            self.assertTrue(entered.wait(2))
            listener.disable_microphone()
            self.assertTrue(source.closed)
            self.assertFalse(listener.snapshot()["microphone_enabled"])
            self.assertTrue(transcriber.transcribe_segment.call_args.args[1].is_set())
            with self.assertRaises(RuntimeError):
                listener.start()
        finally:
            release.set()
        self.assertTrue(listener.wait_idle(2))
        callback.assert_not_called()

    def test_capture_reconnects_and_never_joins_audio_across_usb_gap(self):
        bad, good = ManualSource(), SequenceSource([VOICE] * 15 + [QUIET] * 30)
        for _ in range(5):
            bad.queue.put(VOICE)
        bad.queue.put(OSError("USB removed"))
        factory = Mock(side_effect=[bad, good])
        settings = replace(SETTINGS, reconnect_seconds=0.01)
        listener, _, callback = self.listener(settings=settings)
        listener.start(factory)
        self.assertTrue(listener.wait_idle(3))
        self.assertTrue(bad.closed)
        self.assertTrue(good.closed)
        self.assertEqual(factory.call_count, 2)
        callback.assert_called_once()

    def test_stt_exception_is_logged_without_transcript_or_exception_detail(self):
        transcriber = Mock()
        transcriber.transcribe_segment.side_effect = RuntimeError("SECRET conversation")
        with self.assertLogs("volpe.audio_listener", level="WARNING") as logs:
            listener, _, callback = self.listener([VOICE] * 15 + [QUIET] * 30, transcriber=transcriber)
        callback.assert_not_called()
        self.assertNotIn("SECRET", " ".join(logs.output))
        self.assertEqual(listener.snapshot()["metrics"]["processing_errors"], 1)

    def test_ttl_rejects_slow_transcription(self):
        now = [0.0]
        transcriber = Mock()
        def slow(*_):
            now[0] = 10.0
            return "Bonjour"
        transcriber.transcribe_segment.side_effect = slow
        listener, _, callback = self.listener([VOICE] * 15 + [QUIET] * 30, transcriber=transcriber,
                                             clock=lambda: now[0], context_provider=lambda: engaged(now[0]))
        callback.assert_not_called()
        self.assertEqual(listener.snapshot()["metrics"]["stale_dropped"], 1)

    def test_interlocutor_change_during_stt_discards_reply(self):
        current = ["a"]
        transcriber = Mock()
        def changed(*_):
            current[0] = "b"
            return "Bonjour"
        transcriber.transcribe_segment.side_effect = changed
        listener, _, callback = self.listener([VOICE] * 15 + [QUIET] * 30, transcriber=transcriber,
                                             context_provider=lambda: engaged(interlocutor_id=current[0]))
        callback.assert_not_called()
        self.assertEqual(listener.snapshot()["metrics"]["interlocutor_changed"], 1)

    def test_queue_capacity_is_strict_even_without_worker(self):
        listener, _, _ = self.listener()
        segmenter = SpeechSegmenter(SETTINGS)
        for _ in range(15):
            segmenter.feed(VOICE, True, time.monotonic())
        segment = segmenter.finish(time.monotonic())
        listener._stop.clear()
        listener._onset_context = engaged()
        listener._onset_eligible = True
        for _ in range(100):
            listener._enqueue(segment)
        self.assertEqual(listener.snapshot()["queued_segments"], 2)
        self.assertEqual(listener.snapshot()["metrics"]["queue_dropped"], 98)

    def test_new_utterance_supersedes_pending_transcription(self):
        entered, cancelled = threading.Event(), threading.Event()
        transcriber = Mock()
        def slow(segment, cancel):
            entered.set()
            cancelled.set() if cancel.wait(2) else None
            return "Bonjour"
        transcriber.transcribe_segment.side_effect = slow
        listener, _, callback = self.listener(transcriber=transcriber)
        source = ManualSource()
        listener.start(lambda: source)
        source.utterance()
        self.assertTrue(entered.wait(2))
        # A confirmed utterance supersedes STT; a 60 ms motor click no longer does.
        for _ in range(15):
            source.queue.put(VOICE)
        self.assertTrue(cancelled.wait(2))
        listener.disable_microphone()
        callback.assert_not_called()

    def test_repeated_start_close_keeps_at_most_two_workers(self):
        listener, _, _ = self.listener()
        for _ in range(5):
            listener.start(lambda: SequenceSource([QUIET] * 20))
            self.assertTrue(listener.wait_idle(2))
            listener.close()
            self.assertFalse(listener._capture_thread.is_alive())
            self.assertFalse(listener._worker_thread.is_alive())
            self.assertEqual(listener.snapshot()["queued_segments"], 0)

    def test_accepted_turn_can_open_session_despite_own_tts_cancellation(self):
        audio = AudioManager(enabled=True, runner=Mock(), clock=lambda: 0.0)
        self.addCleanup(audio.close)
        audio.attach_transcriber(Mock())
        audio.segment_transcriber.transcribe_segment.return_value = "Bonjour"
        def respond(text):
            audio.speak("Salut")
            return True
        audio.configure_listening(context_provider=lambda: engaged(0), on_text=respond)
        listener = audio.start_listening(lambda: SequenceSource([VOICE] * 15 + [QUIET] * 30), vad=MarkerVad())
        self.assertTrue(listener.wait_idle(2))
        self.assertEqual(listener.gate.decide("Oui", engaged(1), 1), "active_interaction")


class SourcesAndManagerTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "sample.wav"

    def test_wav_streaming_and_invalid_formats(self):
        write_wav(self.path, [QUIET, VOICE])
        source = WavSource(self.path, SETTINGS)
        self.addCleanup(source.close)
        stop = threading.Event()
        self.assertEqual(source.read_frame(640, stop), QUIET)
        self.assertEqual(source.read_frame(640, stop), VOICE)
        self.assertEqual(source.read_frame(640, stop), b"")
        source.close()
        for channels, rate in ((2, 16000), (1, 44100)):
            write_wav(self.path, [QUIET], channels, rate)
            with self.assertRaises(ValueError):
                WavSource(self.path, SETTINGS)

    @unittest.skipUnless(importlib.util.find_spec("webrtcvad"), "optional WebRTC dependency not installed")
    def test_real_webrtc_vad_silence_and_wav_diagnostic(self):
        self.assertFalse(WebRtcVad().is_speech(QUIET, 16000))
        write_wav(self.path, [QUIET] * 100)
        output = io.StringIO()
        with contextlib.redirect_stdout(output):
            self.assertEqual(diagnostic(["--wav", str(self.path)]), 0)
        self.assertEqual(json.loads(output.getvalue())["metrics"], {})

    def test_diagnostic_fake_transcript_only_with_explicit_test_context(self):
        write_wav(self.path, [VOICE] * 15 + [QUIET] * 30)
        output = io.StringIO()
        with patch("volpe.audio_listener.WebRtcVad", return_value=MarkerVad()), contextlib.redirect_stdout(output):
            self.assertEqual(diagnostic(["--wav", str(self.path), "--assume-attention", "--test-transcript", "Bonjour SECRET"]), 0)
        self.assertNotIn("SECRET", output.getvalue())
        self.assertEqual(json.loads(output.getvalue())["metrics"]["accepted"], 1)

    def test_silent_mode_and_tts_echo_cooldown(self):
        now = [0.0]
        runner = Mock()
        audio = AudioManager(enabled=True, runner=runner, silent=True, clock=lambda: now[0])
        self.addCleanup(audio.close)
        self.assertEqual(audio.speak("Bonjour"), "silent")
        runner.assert_not_called()
        audio.set_silent(False)
        self.assertEqual(audio.speak("Bonjour"), "spoken")
        self.assertTrue(audio.output_busy())
        now[0] = 1.0
        self.assertFalse(audio.output_busy())

    def test_silent_interrupts_default_tts_process(self):
        audio = AudioManager(enabled=True)
        process = Mock()
        process.poll.return_value = None
        def interrupt(**kwargs):
            audio.set_silent(True)
            raise subprocess.TimeoutExpired("espeak-ng", 0.1)
        calls = [0]
        def communicate(**kwargs):
            calls[0] += 1
            if calls[0] == 1:
                interrupt(**kwargs)
            return None, None
        process.communicate.side_effect = communicate
        with patch("volpe.audio.subprocess.Popen", return_value=process):
            self.assertEqual(audio.speak("Bonjour"), "silent")
        process.kill.assert_called_once()

    def test_arecord_partial_reads_and_process_cleanup_without_hardware(self):
        process = Mock()
        process.stdout.fileno.return_value = 42
        process.poll.return_value = None
        selector = Mock()
        selector.select.return_value = [(None, None)]
        popen = Mock(return_value=process)
        with patch("volpe.audio_sources.os.name", "posix"), patch("volpe.audio_sources.selectors.DefaultSelector", return_value=selector), patch("volpe.audio_sources.os.read", side_effect=[VOICE[:200], VOICE[200:]]):
            source = ArecordSource("plughw:CARD=Mic,DEV=0", SETTINGS, popen=popen)
            self.assertEqual(source.read_frame(640, threading.Event()), VOICE)
            source.close()
            source.close()
        command = popen.call_args.args[0]
        self.assertIn("S16_LE", command)
        self.assertIn("plughw:CARD=Mic,DEV=0", command)
        process.terminate.assert_called_once()
        process.stdout.close.assert_called_once()
        selector.close.assert_called_once()

    def test_arecord_eof_and_hung_process_are_handled(self):
        process = Mock()
        process.stdout.fileno.return_value = 42
        process.poll.return_value = None
        process.wait.side_effect = [subprocess.TimeoutExpired("arecord", 0.5), 0]
        selector = Mock()
        selector.select.return_value = [(None, None)]
        with patch("volpe.audio_sources.os.name", "posix"), patch("volpe.audio_sources.selectors.DefaultSelector", return_value=selector), patch("volpe.audio_sources.os.read", return_value=b""):
            source = ArecordSource("default", SETTINGS, popen=Mock(return_value=process))
            with self.assertRaises(OSError):
                source.read_frame(640, threading.Event())
            source.close()
        process.kill.assert_called_once()

    def test_long_utterance_keeps_fresh_context_at_end_not_old_snapshot(self):
        # Original onset snapshot expires after 2.5 s, but the trusted local
        # adapter keeps observing the same attentive participant during speech.
        now = [0.0]
        class ClockSource(SequenceSource):
            def read_frame(self, size, stop):
                now[0] += 0.02
                return super().read_frame(size, stop)
        transcriber = Mock()
        transcriber.transcribe_segment.return_value = "Bonjour"
        callback = Mock(return_value=True)
        listener = AudioListener(vad=MarkerVad(), transcriber=transcriber, on_text=callback,
                                 clock=lambda: now[0], context_provider=lambda: engaged(now[0]))
        self.addCleanup(listener.close)
        listener.start(lambda: ClockSource([VOICE] * 200 + [QUIET] * 30))
        self.assertTrue(listener.wait_idle(2))
        callback.assert_called_once()

    def test_core_configuration_attention_and_microphone_disabled_by_default(self):
        config = replace(load_config(ROOT / "config/pi-core.json"), memory_path=Path(self.tmp.name) / "memory.db")
        core = BrainCore.from_config(config)
        self.addCleanup(core.close)
        self.assertFalse(core.health()["listening"]["microphone_enabled"])
        core.observe_presence(True)
        self.assertFalse(core.audio._context_provider().attention_to_robot)
        core.observe_attention(person_count=1, attention_to_robot=True, nearby=True, interlocutor_id="a")
        self.assertTrue(core.audio._context_provider().attention_to_robot)
        with self.assertRaises(ValueError):
            core.observe_attention(person_count=True, attention_to_robot=True, nearby=True, interlocutor_id="a")

    def test_core_does_not_close_memory_under_a_live_audio_callback(self):
        config = replace(load_config(ROOT / "config/pi-core.json"), memory_path=Path(self.tmp.name) / "memory.db")
        core = BrainCore.from_config(config)
        core.audio.wait_stopped = Mock(side_effect=[False, True])
        original_close = core.memory.close
        core.memory.close = Mock(wraps=original_close)
        try:
            with self.assertRaises(RuntimeError):
                core.close()
            core.memory.close.assert_not_called()
        finally:
            core.close()
        core.memory.close.assert_called_once()


if __name__ == "__main__":
    unittest.main()
