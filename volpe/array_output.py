"""Scoped XVF3800 playback levels for the tested Volp-E speaker."""
import logging
import re
import subprocess
import sys
from array import array
from contextlib import contextmanager, ExitStack

from .respeaker import present

OUTPUT = "plughw:CARD=Array,DEV=0"


def limit_pcm(pcm):
    """Bound even prerecorded or remote S16_LE clips before mouth analysis."""
    if not pcm:
        return pcm
    if sys.version_info < (3, 11) and sys.byteorder == "little":
        import audioop
        peak = audioop.max(pcm, 2)
        return pcm if peak <= 14000 else audioop.mul(pcm, 2, 13999 / peak)
    samples = array("h", pcm)
    if sys.byteorder != "little":
        samples.byteswap()
    peak = max(abs(min(samples)), max(samples))
    if peak <= 14000:
        return pcm
    result = array("h", (int(x * 13999 / peak) for x in samples))
    if sys.byteorder != "little":
        result.byteswap()
    return result.tobytes()


def mixer(index, value=None):
    args = ["amixer", "-c", "Array", "cget" if value is None else "cset",
            "name=PCM Playback Volume,index=" + str(index)]
    if value is not None:
        args.append(value)
    out = subprocess.run(args, check=True, capture_output=True, timeout=1, text=True).stdout
    return parse_level(out, index)


def parse_level(out, index):
    match = re.search(r": values=([0-9,]+)", out)
    if not match or "min=0,max=60," not in out or "max=0.00dB" not in out:
        raise OSError("unexpected XVF3800 playback control")
    value = match.group(1)
    if not re.fullmatch(r"[0-9]+,[0-9]+" if index == 0 else r"[0-9]+", value):
        raise OSError("invalid XVF3800 channel count")
    if any(int(part) > 60 for part in value.split(",")):
        raise OSError("invalid XVF3800 level")
    return value


def read_levels():
    """Read both controls in one invocation before changing either one."""
    out = subprocess.run(["amixer", "-c", "Array", "contents"], check=True,
                         capture_output=True, timeout=1, text=True).stdout
    levels = {}
    for block in re.split(r"(?m)^numid=", out)[1:]:
        header = re.fullmatch(r"[0-9]+,iface=MIXER,name='PCM Playback Volume'(?:,index=([01]))?",
                              block.partition("\n")[0])
        if header:
            index = int(header.group(1) or 0)
            if index in levels:
                raise OSError("duplicate XVF3800 level")
            levels[index] = parse_level(block, index)
    if len(levels) != 2:
        raise OSError("missing XVF3800 level")
    return levels


def restore(index, value):
    try:
        if mixer(index, value) != value:
            raise OSError("restore mismatch")
    except (OSError, subprocess.SubprocessError):
        logging.getLogger(__name__).warning("array_volume_restore_failed index=%d", index)


@contextmanager
def playback_levels():
    if not present():
        raise OSError("XVF3800 unavailable")
    previous = read_levels()
    with ExitStack() as stack:
        for index, target in ((0, "60,60"), (1, "60")):
            before = previous[index]
            if before != target:
                stack.callback(restore, index, before)
                if mixer(index, target) != target:
                    raise OSError("XVF3800 playback level mismatch")
        yield
