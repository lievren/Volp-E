"""One optional latest-frame worker. Simulation never touches serial hardware."""
import logging
import os
import threading
import time
from dataclasses import replace
from collections import deque
from pathlib import Path
from .gaze import GazeTracker, PRIORITIES
from .gaze_models import finite

LOGGER = logging.getLogger(__name__)


def memory_available(minimum_mib, max_load_per_cpu=1.25):
    try:
        values = Path('/proc/meminfo').read_text().splitlines()
        available = next(int(v.split()[1]) for v in values if v.startswith('MemAvailable:'))
        return (available >= minimum_mib*1024
                and os.getloadavg()[0] <= max_load_per_cpu*(os.cpu_count() or 1))
    except (OSError, StopIteration, ValueError):
        # Desktop simulation has no /proc; on Linux an unreadable guard fails closed.
        import sys
        return sys.platform != 'linux'


class GazeRuntime:
    def __init__(self, eyes, settings, *, clock=time.monotonic, resource_guard=None):
        self.eyes, self.settings, self.clock = eyes, settings, clock
        self.tracker = GazeTracker(settings, clock=clock)
        self.simulation = settings.simulation
        self._lock = threading.RLock()
        self._stop = threading.Event()
        self._thread = None
        self._resource_guard = resource_guard or (lambda minimum: memory_available(minimum, settings.max_load_per_cpu))
        self._next_resource = 0.0
        self._next_wire = 0.0
        self._caps = self._owns = False
        self._listening_hold = False
        self._last_wire_position = .5
        self._last_wire_y=.5
        self._last_wire_at = float('-inf')
        self._motion_until = 0.
        self._recent = deque(maxlen=64)
        self._last_error = ''
        self._error_log_at = 0.0
        self._errors = 0
        self._sent = 0
        self._physical_sent = 0
        self._simulated_sent = 0
        self._last_latency = None
        self.speech_active = lambda: False
        self.motion_reserved = lambda: False
        self.on_idle_face = None

    def _hardware_compatible(self):
        return (self.eyes.firmware_version in {'0.5','0.6','0.7','0.8','0.9','0.10','0.11','0.12','0.13','0.14'}
                and (not self.settings.vertical_enabled or self.eyes.firmware_version in {'0.9','0.10','0.11','0.12','0.13','0.14'}))

    def start(self):
        with self._lock:
            if self._stop.is_set():
                raise RuntimeError('gaze runtime is closed')
            if self._thread is not None and self._thread.is_alive():
                return
            self._thread = threading.Thread(target=self._run, name='volpe-gaze', daemon=True)
            self._thread.start()

    def _run(self):
        while not self._stop.is_set():
            if self.settings.speaker_enabled and not self.simulation:
                try:
                    now = self.clock()
                    t = self.tracker
                    t.speaker.poll(now, t.allow_speaker(now) and self.speech_active())
                except Exception:
                    self.tracker.speaker.clear()
                    self.tracker.speaker.errors += 1
            try:
                self.tick()
                if self.on_idle_face:
                    self.on_idle_face()
            except Exception as exc:
                LOGGER.warning('gaze_tick_failed reason=%s', type(exc).__name__)
            self._stop.wait(.05)

    def observe(self, frame):
        with self._lock:
            self.tracker.observe(frame)
            return bool(self.tracker._latest)  # Preserve legacy face-as-presence; not attention/identity.

    def note_command(self, command):
        if command in {'STATUS', 'CAPS'}:
            return
        with self._lock:
            self._motion_until = self.clock() + .55
            self.tracker.note_command(command)
            # Any higher command relinquishes gaze ownership. Firmware V0.5's
            # normal command path ends TRACKING before a manual expression/look.
            self._owns = False
            self._caps = False
            self._listening_hold = False

    def recent_motion(self):
        return self.clock() < self._motion_until

    def note_listening_hold(self):
        """Release a confirmed attentive pose through the usual priority guard."""
        with self._lock:
            if not self.tracker.stopped and self.eyes.firmware_mode == 'INTERACTION':
                self._listening_hold = True

    def set_interaction(self, active):
        with self._lock:
            self.tracker.set_interaction(active)

    def control(self, *, enabled=None, simulation=None, mode=None, target_id=None, select=False, target_point=None, resume=False, range_fraction=None):
        if range_fraction is not None and (not finite(range_fraction) or not .1 <= range_fraction <= self.settings.horizontal_range_fraction):
            raise ValueError('range exceeds approved configuration')
        for value in (enabled, simulation):
            if value is not None and type(value) is not bool:
                raise ValueError('gaze flags must be boolean')
        if mode is not None and mode not in PRIORITIES:
            raise ValueError('unsupported gaze mode')
        if type(select) is not bool or type(resume) is not bool:
            raise ValueError('invalid gaze control')
        if select and target_id is not None and (not isinstance(target_id, str)
                or not 1 <= len(target_id) <= 64 or any(ord(c) < 32 for c in target_id)):
            raise ValueError('invalid temporary target ID')
        if target_point is not None and (not isinstance(target_point, (tuple, list)) or len(target_point) != 2
                or not all(finite(v) and 0 <= v <= 1 for v in target_point)):
            raise ValueError('invalid target point')
        with self._lock:
            requested_simulation = self.simulation if simulation is None else simulation
            if (not requested_simulation and
                    (not self.settings.hardware_authorized or not self._hardware_compatible())):
                raise PermissionError('real gaze requires explicit authorization and approved GAZE_X_V1 firmware')
            if simulation is not None and simulation != self.simulation and self._owns:
                raise ValueError('disable and release tracking before changing output backend')
            self.simulation = requested_simulation
            t = self.tracker
            if range_fraction is not None:
                t.settings = replace(t.settings, horizontal_range_fraction=range_fraction)
            if enabled is not None:
                t.enabled = enabled
            if resume:
                t.stopped = False  # Explicit software resume; never sends Arduino START.
            if mode == 'STOP':
                t.stopped = True
            elif mode == 'MANUAL':
                t.manual_until = float('inf')
            elif mode == 'INTERACTION':
                t.interaction = True
            elif mode in {'TRACKING', 'IDLE'}:
                t.manual_until = 0
                t.interaction = False
                t.enabled = mode == 'TRACKING'
            if select:
                t.explicit_target = target_id
                t.explicit_point = None
                t._clear_candidate()
            if target_point is not None:
                t.explicit_point = tuple(target_point)
                t.explicit_target = None
                t._clear_candidate()
            t.epoch += 1
            should_start = t.enabled or self._owns
        if should_start:
            self.start()
        if mode == 'STOP' and not self.simulation:
            # Only an explicitly authorized future backend can reach this path.
            # The latch was set before acquiring the serial lock in eyes.stop().
            self.eyes.stop()
        return self.snapshot()

    def tick(self):
        now = self.clock()
        with self._lock:
            # Sleep, maintenance and shutdown own the controller. On release
            # negotiate again instead of refreshing the pre-sleep position.
            if self.motion_reserved():
                self._owns = self._caps = self._listening_hold = False
                return
            t = self.tracker
            if not self.simulation and (not self.settings.hardware_authorized or not self._hardware_compatible()):
                self._last_error = 'hardware_not_authorized_or_unsupported'
                return
            if now >= self._next_resource:
                t.resource_ok = self._resource_guard(self.settings.min_available_mib)
                self._next_resource = now+5
            intent = t.step(now)
            mode = t.mode(now)
            if not self.simulation and (self.eyes.status not in {'connected', 'simulated'}
                                        or self.eyes.firmware_mode == 'STOP'):
                # Opening USB can reset an Uno. Wait for an explicit START;
                # normal STOP/disconnection must not generate repeated errors.
                self._owns = self._caps = False
                self._last_error = 'awaiting_explicit_start'
                return
            epoch = t.epoch
            frame_at = t._frame_at
            simulation = self.simulation
            command = None
            if now < self._next_wire or mode == 'STOP' or not t.resource_ok:
                return
            if mode in {'INTERACTION', 'MANUAL'}:
                command = 'MODE:INTERACTION' if self._owns else None
            elif mode == 'IDLE':
                if self._owns or self._listening_hold:
                    command = 'MODE:IDLE' if self._caps else 'CAPS'
            elif not self._caps:
                command = 'CAPS'
            elif not self._owns:
                command = 'MODE:TRACKING'
            elif intent is not None:
                command = intent['command']
            elif (abs(t.position-self._last_wire_position) >= self.settings.command_delta
                    or (self.settings.vertical_enabled and abs(t.position_y-self._last_wire_y)>=self.settings.vertical_command_delta)):
                command = t.command()
            elif now-self._last_wire_at >= self.settings.keepalive_seconds:
                # Refresh ownership without restarting a move for an unchanged
                # target. Proposed firmware must ACK identical values idempotently.
                command = t.command(self._last_wire_position,self._last_wire_y)
            if command is None:
                return
            self._next_wire = now+1/self.settings.command_hz
        def guard():
            with self._lock:
                return (not self._stop.is_set() and not self.motion_reserved()
                        and self.tracker.epoch == epoch
                        and self.tracker.mode() == mode and self.tracker.resource_ok
                        and self.clock()-now <= 1/self.settings.command_hz)
        try:
            if simulation:
                if not guard():
                    return
            else:
                response = self.eyes.send_tracking_intent(command, guard)
                if response is None:
                    return
            with self._lock:
                self._sent += 1
                self._physical_sent += not simulation
                self._simulated_sent += simulation
                self._last_wire_at = now
                self._recent.append({'at': now, 'command': command, 'simulation': simulation})
                if command == 'CAPS':
                    self._caps = True
                elif command == 'MODE:TRACKING':
                    self._owns = True
                    self._listening_hold = False
                elif command.startswith('MODE:'):
                    self._owns = False
                    self._listening_hold = False
                elif command.startswith('GAZE:X:'):
                    self._last_wire_position = int(command[7:])/1000
                    self._last_latency = max(0, now-frame_at) if frame_at is not None else None
                elif command.startswith('GAZE:XY:'):
                    x,y=command[8:].split(':')
                    if (int(x)/1000, int(y)/1000) != (self._last_wire_position, self._last_wire_y):
                        self._motion_until = now + .35
                    self._last_wire_position=int(x)/1000;self._last_wire_y=int(y)/1000
                    self._last_latency=max(0,now-frame_at) if frame_at is not None else None
                self._last_error = ''
        except Exception as exc:
            with self._lock:
                self._caps = self._owns = False
                self._last_error = type(exc).__name__
                self._next_wire = now+1
                self._errors += 1
                log_error = now >= self._error_log_at
                if log_error:
                    self._error_log_at = now+60
            if log_error:
                LOGGER.warning('gaze_output_blocked reason=%s', type(exc).__name__)

    def snapshot(self):
        with self._lock:
            return {**self.tracker.snapshot(), 'simulation': self.simulation,
                    'speaker_enabled': self.settings.speaker_enabled,
                    'speaker_hints': self.tracker.speaker.accepted,
                    'speaker_errors': self.tracker.speaker.errors,
                    'speaker_selections': self.tracker.speaker_switches,
                    'listening_hold': self._listening_hold,
                    'hardware_authorized': self.settings.hardware_authorized,
                    'hardware_compatible': self._hardware_compatible(),
                    'firmware_capability_verified': not self.simulation and bool(getattr(self.eyes, 'gaze_verified', False)),
                    'simulation_protocol': 'proposed GAZE_X_V1', 'sent': self._sent,
                    'physical_commands_sent': self._physical_sent, 'simulated_commands': self._simulated_sent,
                    'recent_commands': list(self._recent), 'last_error': self._last_error,
                    'output_errors': self._errors,
                    'detection_to_intent_seconds': self._last_latency,
                    'latency_is_physical_measurement': False}

    def close(self):
        self._stop.set()
        if self._thread is not None:
            self._thread.join(2)
            if self._thread.is_alive():
                raise RuntimeError('gaze worker did not stop')
