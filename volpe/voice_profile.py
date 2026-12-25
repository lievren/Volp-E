"""Local French speech presets. No extra synthesis worker or network access."""

from .pronunciation import for_speech

# (eSpeak variant, pitch, speed adjustment in words/minute)
PROFILES = {"classic": ("fr", 50, 0),
            "obsidienne_v4": ("fr+m3", 33, 0),
            "robot": ("fr+klatt3", 54, -5),
            "robot_bright": ("fr+anikaRobot", 49, -8)}


def validate_profile(name):
    if not isinstance(name, str) or name not in PROFILES:
        raise ValueError("unknown local_voice_profile")


def local_voice(text, name, amplitude, rate):
    """Return arguments and spoken copy, leaving chat history unchanged."""
    variant, pitch, adjustment = PROFILES[name]
    spoken = for_speech(text)
    if name == "classic":
        return ["espeak-ng", "-v", variant, "-a", str(amplitude), "-s", str(rate)], spoken
    if name == "obsidienne_v4":
        # One contour per progressive block, no extra synthesis processes.
        end = spoken.rstrip(" \t\r\n»”\"’')")
        if end.endswith(("...", "…")):
            pitch, speed = 29, 110
        elif len(end.split()) <= 6 and end.endswith("."):
            pitch, speed = 26, 112
        else:
            speed = 130
        speed = max(100, min(250, round(speed * rate / 160)))
        return ["espeak-ng", "-v", variant, "-p", str(pitch), "-s", str(speed),
                "-g", "1", "-a", str(amplitude)], spoken
    ending = spoken.rstrip(" \t\r\n»”\"’')…")
    if ending.endswith("?"):
        pitch += 6
        adjustment -= 3
    elif ending.endswith("!"):
        pitch += 4
        adjustment += 7
    rate = min(250, max(100, rate + adjustment))
    return ["espeak-ng", "-v", variant, "-a", str(amplitude),
            "-s", str(rate), "-p", str(pitch)], spoken


def obsidienne_pcm(pcm, rate, amplitude):
    """V4 mono mix before mouth analysis. Same 11 ms delay and peak as the trial."""
    import sys
    if sys.byteorder != "little":
        return rate, pcm
    try:
        import audioop as audio
    except ImportError:
        # Python 3.13 without audioop-lts retains the voice without the effect.
        return rate, pcm
    if rate != 16000:
        pcm = audio.ratecv(pcm, 2, 1, rate, 16000, None)[0]
    dry = audio.mul(pcm, 2, .68)
    if len(pcm) > 352:
        dry = audio.add(dry, bytes(352) + audio.mul(pcm[:-352], 2, .035), 2)
    rms, peak = audio.rms(dry, 2), audio.max(dry, 2)
    if rms:
        gain = min(1066 * amplitude / (100 * rms), 13999 / peak, 2.)
        dry = audio.mul(dry, 2, gain)
    return 16000, dry
