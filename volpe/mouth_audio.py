"""Bounded RMS envelope for already generated PCM, never microphone acquisition."""
import math
import sys
from array import array

# On the Pi's Python 3.9 the stdlib can compute RMS in C. Keep the portable
# implementation on newer interpreters and for non-native byte order.
_rms = None
if sys.byteorder == "little" and sys.version_info < (3, 11):
    try:
        from audioop import rms as _rms
    except ImportError:
        pass


def pcm_levels(pcm, sample_rate, *, max_seconds=None):
    limit = 1048576
    if max_seconds is not None:
        if type(max_seconds) not in (int,float) or not math.isfinite(max_seconds) or not 1 <= max_seconds <= 120:
            raise ValueError('invalid envelope duration bound')
        if type(sample_rate) is not int or not 8000 <= sample_rate <= 48000:
            raise ValueError('invalid envelope rate')
        limit = sample_rate*2*max_seconds
    if (not isinstance(pcm, bytes) or not pcm or len(pcm) % 2 or len(pcm) > limit
            or type(sample_rate) is not int or not 8000 <= sample_rate <= 48000):
        raise ValueError("invalid PCM envelope input")
    if _rms is not None:
        samples = memoryview(pcm).cast("h")
    else:
        samples = array("h")
        samples.frombytes(pcm)
        if sys.byteorder != "little":
            samples.byteswap()
    window = max(1, sample_rate // 50)  # 20 ms; bounded by clip size/duration.
    levels = []
    for at in range(0, len(samples), window):
        block = samples[at:at + window]
        # Integer RMS differs by <1/7000 in brightness and preserves the gate.
        rms = (_rms(block, 2) if _rms is not None else
               math.sqrt(sum(value * value for value in block) / len(block)))
        levels.append(0.0 if rms < 160 else min(1.0, rms / 7000))
    return tuple(levels)
