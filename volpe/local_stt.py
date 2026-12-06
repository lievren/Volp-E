"""Optional small Vosk model, loaded once from disk; command-only, never downloads."""

import json
import threading
from pathlib import Path

from .ai_types import ProviderUnavailable, TurnCancelled
from .audio_segments import SpeechSegment
from .local_commands import COMMANDS, canonical, command_intent


class VoskCommandTranscriber:
    def __init__(self, model_path, *, minimum_confidence=0.85, vosk_module=None):
        if not Path(model_path).is_dir():
            raise ValueError("local STT model directory missing")
        if not 0.5 <= minimum_confidence <= 1:
            raise ValueError("invalid confidence threshold")
        if vosk_module is None:
            try:
                import vosk as vosk_module
            except ImportError:
                raise ProviderUnavailable("local_vosk_not_installed") from None
        vosk_module.SetLogLevel(-1)
        self._model = vosk_module.Model(str(model_path))
        self._recognizer = vosk_module.KaldiRecognizer
        self._lock = threading.Lock()
        self.minimum_confidence = minimum_confidence
        self.grammar = json.dumps(sorted(set(COMMANDS) | {"bonjour", "salut", "bonne nuit", "[unk]"}), ensure_ascii=False)

    def transcribe_segment(self, segment, cancelled):
        if (not isinstance(segment, SpeechSegment) or segment.sample_rate != 16000
                or not isinstance(segment.pcm, bytes) or len(segment.pcm) % 2
                or not 0 < len(segment.pcm) <= 640000):
            raise ValueError("invalid local speech segment")
        if not self._lock.acquire(False):
            raise ProviderUnavailable("local_recognizer_busy")
        try:
            recognizer = self._recognizer(self._model, 16000, self.grammar)
            recognizer.SetWords(True)
            parts = []
            for at in range(0, len(segment.pcm), 4000):
                if cancelled is not None and cancelled.is_set():
                    raise TurnCancelled("turn_interrupted")
                if recognizer.AcceptWaveform(segment.pcm[at:at + 4000]):
                    parts.append(json.loads(recognizer.Result()))
            parts.append(json.loads(recognizer.FinalResult()))
            if cancelled is not None and cancelled.is_set():
                raise TurnCancelled("turn_interrupted")
            text = " ".join(part.get("text", "") for part in parts).strip()
            words = [word for part in parts for word in part.get("result", [])]
            if (not words or any(type(w.get("conf")) not in (int, float)
                                 or not self.minimum_confidence <= w["conf"] <= 1 for w in words)):
                return ""
            return text if command_intent(text) or canonical(text) in {"bonjour", "salut", "bonne nuit"} else ""
        finally:
            self._lock.release()
