"""French eSpeak spellings for playback only. Keep ambiguous verbs intact."""
import re

WORDS = {"tournevis": "tournevisse", "secours": "secourre"}
_WORD = re.compile(r"\b(?:" + "|".join(map(re.escape, WORDS)) + r")\b", re.I)
_SCREW = re.compile(
    r"\b(une|la|cette|ma|ta|sa|les|des|ces|mes|tes|ses|deux|trois|quatre|"
    r"cinq|six|sept|huit|neuf|dix|\d+)(\s+)vis\b(?![-‑–]à)", re.I)
_LIAISON = re.compile(r"\b(je|tu)(\s+)tiens(?=\s+encore\b)", re.I)


def for_speech(text):
    """Apply exact words first, then narrowly scoped pronunciation rules."""
    text = _WORD.sub(lambda m: WORDS[m[0].lower()], text)
    text = _SCREW.sub(lambda m: m[1] + m[2] + "visse", text)
    return _LIAISON.sub(lambda m: m[1] + m[2] + "tien", text)
