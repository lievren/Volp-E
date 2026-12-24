"""Streaming WAV input and Linux ALSA capture via a supervised arecord process."""

import os
import selectors
import subprocess
import threading
import time
import wave


class WavSource:
    finite = True

    def __init__(self, path, settings):
        self._wav = wave.open(str(path), "rb")
        if (self._wav.getnchannels(), self._wav.getsampwidth(), self._wav.getframerate(), self._wav.getcomptype()) != (1, 2, settings.sample_rate, "NONE"):
            self._wav.close()
            raise ValueError("WAV must be uncompressed PCM mono 16-bit, 16000 Hz")

    def read_frame(self, size, stop):
        if stop.is_set():
            return b""
        return self._wav.readframes(size // 2)

    def close(self):
        self._wav.close()


class ArecordSource:
    finite = False

    def __init__(self, device, settings, popen=subprocess.Popen, *, channels=1):
        if os.name != "posix":
            raise RuntimeError("ALSA capture is Linux-only; use a WAV on this platform")
        if not isinstance(device, str) or not device:
            raise ValueError("configure an ALSA capture device")
        self._lock = threading.Lock()
        self._closed = False
        self._process = popen(["arecord", "-q", "-D", device, "-t", "raw", "-f", "S16_LE",
                               "-r", str(settings.sample_rate), "-c", str(channels), "--buffer-time=100000"],
                              stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, bufsize=0)
        self._selector = selectors.DefaultSelector()
        try:
            self._selector.register(self._process.stdout, selectors.EVENT_READ)
        except Exception:
            self.close()
            raise

    def read_frame(self, size, stop):
        data = bytearray()
        deadline = time.monotonic() + 3.0
        while len(data) < size and not stop.is_set() and not self._closed:
            if time.monotonic() >= deadline:
                raise OSError("microphone stream stalled")
            if not self._selector.select(0.1):
                continue
            chunk = os.read(self._process.stdout.fileno(), size - len(data))
            if not chunk:
                raise OSError("microphone stream disconnected")
            data.extend(chunk)
        return bytes(data) if not stop.is_set() and not self._closed else b""

    def close(self):
        with self._lock:
            if self._closed:
                return
            self._closed = True
            self._selector.close()
            process = self._process
            try:
                if process.poll() is None:
                    try:
                        process.terminate()
                    except ProcessLookupError:
                        pass
                    try:
                        process.wait(timeout=0.5)
                    except subprocess.TimeoutExpired:
                        try:
                            process.kill()
                        except ProcessLookupError:
                            pass
                        process.wait(timeout=0.5)
                else:
                    process.wait()
            finally:
                process.stdout.close()
