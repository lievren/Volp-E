"""Explicit 30s local test only. No files, STT, playback or servo commands."""
import argparse
import json
import subprocess
from urllib.request import urlopen

from volpe.audio_segments import ListeningSettings, SpeechSegmenter
from volpe.respeaker import DEVICE, ServoFilter, present


def stats():
    with urlopen("http://127.0.0.1:8766/components/state", timeout=2) as response:
        d = json.load(response)
    if d["session"]["active"] or d["audio"]["microphone_enabled"]:
        raise RuntimeError("stop voice session first")
    print("vision", d["vision"]["frames"], d["vision"]["fresh"], d["eyes"]["mode"], flush=True)


def run():
    stats()
    if not present():
        raise RuntimeError("expected XVF3800 stereo 16k")
    gate = ServoFilter()
    segments = [SpeechSegmenter(ListeningSettings()) for _ in range(3)]
    counts = [0]*3
    print("starting local capture", flush=True)
    with subprocess.Popen(["timeout", "34", "arecord", "-q", "-D", DEVICE, "-t", "raw",
                           "-f", "S16_LE", "-r", "16000", "-c", "2", "-d", "30"],
                          stdout=subprocess.PIPE) as process:
        try:
            for sec in range(30):
                block = process.stdout.read(64000)
                if len(block) != 64000:
                    raise RuntimeError("short capture")
                votes = [0]*3
                peaks = []
                for j in range(50):
                    mono, passed = gate.feed(block[j*1280:(j+1)*1280], moving=True)
                    peaks.append(int(min(gate.levels)))
                    for i, flag in enumerate((*gate.raw, passed)):
                        votes[i] += int(flag)
                        before = segments[i].speech_confirmed
                        segments[i].feed(mono, flag, sec+j/50)
                        counts[i] += int(not before and segments[i].speech_confirmed)
                print(sec+1, votes, counts, sorted(peaks)[-6], max(peaks), flush=True)
            if process.wait(timeout=3):
                raise RuntimeError("capture error")
        finally:
            if process.poll() is None:
                process.kill()
    stats()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--local-30s", action="store_true", required=True)
    parser.parse_args()
    run()
