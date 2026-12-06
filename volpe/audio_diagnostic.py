"""Inspect a WAV with real WebRTC VAD, without saving audio or printing text."""

import argparse
import json
import logging
import time

from .audio import AudioManager
from .audio_interaction import ListeningContext
from .audio_sources import WavSource
from .config import load_config


class TestTranscriber:
    """Explicit synthetic test input; never a real recognition engine."""

    def __init__(self, text):
        self.text = text

    def transcribe_segment(self, segment, cancelled):
        return "" if cancelled.is_set() else self.text


def main(argv=None):
    parser = argparse.ArgumentParser(description="Volp-E audio diagnostic, real VAD, no audio persistence")
    parser.add_argument("--config", default="config/pi-core.json")
    parser.add_argument("--wav", required=True, help="PCM mono 16-bit WAV, 16 kHz")
    parser.add_argument("--assume-attention", action="store_true", help="synthetic trusted context, tests only")
    parser.add_argument("--test-transcript", help="fake recognition result, tests only, not printed")
    args = parser.parse_args(argv)
    audio = None
    source = None
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    try:
        config = load_config(args.config)
        audio = AudioManager.from_config(config)
        if args.test_transcript:
            audio.segment_transcriber = TestTranscriber(args.test_transcript)
        def context():
            return (ListeningContext(time.monotonic(), 1, True, True, False, "diagnostic")
                    if args.assume_attention else ListeningContext())
        audio.configure_listening(context_provider=context, on_text=lambda text: True)
        source = WavSource(args.wav, audio.settings)
        listener = audio.start_listening(source_factory=lambda: source)
        # Streaming input: timeout is a diagnostic watchdog, not a file-size load.
        if not listener.wait_idle(timeout=120):
            raise RuntimeError("diagnostic timed out")
        state = audio.listening_status()
        print(json.dumps(state))
        return 2 if state["capture"] == "error" else 0
    except (OSError, ValueError, RuntimeError) as exc:
        # Only the exception type; third-party errors can contain private text.
        print(json.dumps({"error": type(exc).__name__}))
        return 2
    except KeyboardInterrupt:
        return 130
    finally:
        if audio is not None:
            audio.close()
        if source is not None:
            source.close()


if __name__ == "__main__":
    raise SystemExit(main())
