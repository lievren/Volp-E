"""Bounded measurements of this process; never extrapolate desktop results to a Pi."""
import platform
import time
from pathlib import Path


def rss_kib():
    try:
        for line in Path("/proc/self/status").read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1])
    except (OSError, ValueError):
        pass
    return None


class MouthMetrics:
    def __init__(self, target_fps):
        self.started, self.cpu_started = time.monotonic(), time.process_time()
        self.frames = self.missed = 0
        self.target_fps = target_fps
        self.draw_total = self.draw_max = 0.0
        self.buckets = [0] * 102  # draw time histogram, 1 ms buckets, overflow >=101 ms
        self.rss_start = rss_kib()
        self.rss_end = self.rss_peak = self.rss_start
        self._next_rss = 0.0

    def observe(self, draw_seconds, frame_seconds):
        self.frames += 1
        self.draw_total += draw_seconds
        self.draw_max = max(self.draw_max, draw_seconds)
        self.buckets[min(101, int(draw_seconds * 1000))] += 1
        self.missed += frame_seconds > 1.5 / self.target_fps
        now = time.monotonic()
        if now >= self._next_rss:
            self._next_rss = now + 5
            self.rss_end = rss_kib()
            if self.rss_end is not None:
                self.rss_peak = max(self.rss_peak or 0, self.rss_end)

    def report(self):
        current = rss_kib()
        if current is not None:
            self.rss_end = current
            self.rss_peak = max(self.rss_peak or 0, current)
        wall = max(.000001, time.monotonic() - self.started)
        count, p95 = 0, 0
        for i, value in enumerate(self.buckets):
            count += value
            if count >= self.frames * .95:
                p95 = i + 1
                break
        try:
            hardware = Path("/proc/device-tree/model").read_bytes().rstrip(b"\0").decode()[:150]
        except OSError:
            hardware = platform.machine()
        return {"platform": platform.system(), "hardware": hardware,
                "elapsed_seconds": round(wall, 3), "frames": self.frames,
                "target_fps": self.target_fps, "measured_fps": round(self.frames / wall, 2),
                "cpu_percent_one_core": round(100 * (time.process_time() - self.cpu_started) / wall, 2),
                "draw_mean_ms": round(self.draw_total * 1000 / max(1, self.frames), 3),
                "draw_max_ms": round(self.draw_max * 1000, 3), "draw_p95_upper_ms": p95,
                "missed_frames": self.missed, "rss_start_kib": self.rss_start,
                "rss_end_kib": self.rss_end, "rss_peak_sampled_kib": self.rss_peak}
