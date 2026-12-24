"""Local speech admission for the two processed 16 kHz XVF3800 USB channels.

No inference or audio history. Keep the first channel intact for STT and use
the second as corroboration. Autonomous blinks have no serial notification.
"""
import math
import sys
from array import array
from collections import deque
from pathlib import Path

from .audio_segments import WebRtcVad

DEVICE = "hw:CARD=Array,DEV=0"


def open_array(settings):
    from .audio_sources import ArecordSource
    if not present():
        raise OSError("XVF3800 unavailable")
    return ArecordSource(DEVICE, settings, channels=2)


def present(root=Path("/proc/asound")):
    try:
        card = root / "Array"
        capture = (card / "stream0").read_text().partition("Capture:")[2]
        formats = {line.strip() for line in capture.splitlines()}
        return ((card / "usbid").read_text().strip().lower() == "2886:001a"
                and {"Format: S16_LE", "Channels: 2", "Rates: 16000"} <= formats)
    except (OSError, UnicodeError):
        return False


def level(samples):
    return math.sqrt(sum(v*v for v in samples) / len(samples))


class ServoFilter:
    """20 ms stereo frames. Evidence is bounded, and never a hard motor mute."""
    def __init__(self, mode=2, vad_factory=WebRtcVad):
        self.vads = [vad_factory(mode), vad_factory(mode)]
        self.noise = [70., 85.]
        self.votes = deque(maxlen=11)
        self.open = False
        self.quiet = 0
        self.levels = (0, 0)
        self.raw = (False, False)

    def feed(self, stereo, moving=False):
        if len(stereo) != 1280:
            raise ValueError("expected 20 ms of stereo S16_LE at 16 kHz")
        samples = array("h", stereo)
        if sys.byteorder != "little":
            samples.byteswap()
        left, right = samples[::2], samples[1::2]
        self.levels = a, b = level(left), level(right)
        if sys.byteorder != "little":
            left.byteswap()
            right.byteswap()
        mono = left.tobytes()
        self.raw = va, vb = (self.vads[0].is_speech(mono, 16000),
                             self.vads[1].is_speech(right.tobytes(), 16000))
        if not (va or vb or self.open):
            for i, rms in enumerate(self.levels):
                # A burst must not drag the ambient estimate up.
                self.noise[i] += .04 * (min(220, rms) - self.noise[i])
        gain = 1.15 if moving else 1.
        strong = (va and vb and a >= max(620, self.noise[0]*5)*gain
                  and b >= max(530, self.noise[1]*5)*gain)
        self.votes.append((strong, strong and min(a, b) >= 950*gain))
        if not self.open:
            # Require several vowel-strength frames, not just WebRTC hangover.
            self.open = (strong and sum(v[0] for v in self.votes) >= 6
                         and sum(v[1] for v in self.votes) >= 2)
            return mono, self.open
        sustained = va and vb and a >= max(270, self.noise[0]*2) and b >= max(220, self.noise[1]*2)
        self.quiet = 0 if sustained else self.quiet + 1
        if self.quiet >= 8:
            self.open = False
            self.quiet = 0
            self.votes.clear()
        return mono, self.open
