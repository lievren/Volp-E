"""Accelerated, deterministic day simulation: no audio, hardware or cloud I/O."""

import argparse
import json
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .behavior import BehaviorEngine
from .behavior_runtime import BehaviorContext, BehaviorEvent, PRIORITIES, PRODUCERS
from .behavior_settings import BehaviorSettings


class SimulationClock:
    def __init__(self):
        self.seconds = 0.0
        self.origin = datetime(2026, 11, 15, 7, tzinfo=timezone.utc)

    def __call__(self):
        return self.seconds

    def wall(self):
        return self.origin + timedelta(seconds=self.seconds)


def simulate(hours=8, *, blocked=False):
    clock = SimulationClock()
    engine = BehaviorEngine(Path(__file__).resolve().parents[1] / "desktop-brain/phrases.json",
                            settings=BehaviorSettings(enabled=True), clock=clock, wall_clock=clock.wall)
    selected = []
    maximum_queue = 0
    kinds = list(PRIORITIES)
    for minute in range(int(hours * 60)):
        clock.seconds = minute * 60.0
        kind = kinds[minute % len(kinds)]
        engine.post_event(BehaviorEvent(kind, "fixture-" + str(minute), "sujet simulé " + str(minute),
                                       "simulation-person", clock(), sorted(PRODUCERS[kind] - {"user"})[0]))
        context = BehaviorContext(clock(), "simulation-person", 1, True, True,
                                  False, clock() - 10, blocked, output_allowed=True)
        for _ in range(3):
            action = engine.next_action(context)
            if action is not None and action.kind == "speech":
                selected.append(clock())
                engine.complete(action, True)
                break
        maximum_queue = max(maximum_queue, engine.snapshot()["queued_events"])
    violations = []
    if any(b - a < 900 for a, b in zip(selected, selected[1:])):
        violations.append("minimum_interval")
    if any(sum(0 <= at - other < 3600 for other in selected) > 2 for at in selected):
        violations.append("hourly_quota")
    counts = {}
    for at in selected:
        day = (clock.origin + timedelta(seconds=at)).astimezone(engine._timezone).date().isoformat()
        counts[day] = counts.get(day, 0) + 1
    if any(value > 8 for value in counts.values()):
        violations.append("daily_quota")
    return {"hours": hours, "initiatives": len(selected), "times_seconds": selected,
            "maximum_queue": maximum_queue, "daily_counts": counts, "violations": violations}


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--hours", type=int, default=8, choices=range(1, 169))
    parser.add_argument("--other-conversation", action="store_true")
    args = parser.parse_args()
    result = simulate(args.hours, blocked=args.other_conversation)
    print(json.dumps(result, ensure_ascii=False))
    return bool(result["violations"])


if __name__ == "__main__":
    raise SystemExit(main())
