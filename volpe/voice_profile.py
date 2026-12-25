"""Local French speech presets. No extra synthesis worker or network access."""

from .pronunciation import for_speech

# (eSpeak variant, pitch, speed adjustment in words/minute)
PROFILES = {"classic": ("fr", 50, 0),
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
