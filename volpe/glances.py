"""Small transient offsets from a tracked face. No I/O or servo commands."""
import math
import random


class Glances:
    def __init__(self):
        self.level = 0
        self.listening = False
        self.thinking = None
        self.counts = dict(observation=0, reflection=0, curiosity=0)
        self.side = 1
        self.reset()

    def reset(self):
        self.kind = None
        self.since = None
        self.next_at = None
        self.anchor = None

    def offsets(self, tracker, now):
        level = self.level
        thinking = self.thinking
        if (not level or tracker.phase != 'tracking' or tracker.target is None
                or (self.listening and thinking is None)):
            self.reset()
            return 0., 0.
        p = tracker.target
        if (self.anchor is None or p.track_id != self.anchor.track_id
                or math.hypot(p.x-self.anchor.x, p.y-self.anchor.y) > .055):
            self.reset()
            self.anchor = p
            self.next_at = now + random.uniform(8, 13) * (1.6 if level == 1 else 1)
        if thinking is not None:
            elapsed = now-thinking
            if not .35 <= elapsed < 1.35:
                self.kind = None
                return 0., 0.
            if self.kind != 'reflection':
                self.counts['reflection'] += 1
                self.side *= -1
            self.kind = 'reflection'
            phase = elapsed-.35
            dx, dy = .073, .043
        else:
            if self.kind == 'reflection':
                self.reset()
                return 0., 0.
            if now >= self.next_at:
                self.kind = 'observation'
                self.counts['observation'] += 1
                self.since = now
                self.next_at = now + random.uniform(12, 21) * (1.6 if level == 1 else 1)
                self.side *= -1
            if self.kind != 'observation':
                return 0., 0.
            phase = (now-self.since)/.9
            if phase >= 1:
                self.kind = None
                return 0., 0.
            dx, dy = .056, -.026
        amount = math.sin(math.pi*phase)**2 * (.72 if level == 1 else 1.)
        s = tracker.settings
        return (self.side * dx * amount * s.horizontal_range_fraction,
                dy * amount * s.vertical_range_fraction)
