"""Pure, bounded two-axis target selection and intent generation. No I/O."""
import math
import time
from .gaze_models import parse_frame
from .direction import SpeakerDirection
from .glances import Glances
from .gaze_settings import GazeSettings, position_to_us,vertical_position_to_us

PRIORITIES = {'STOP': 5, 'MANUAL': 4, 'INTERACTION': 3, 'TRACKING': 2, 'IDLE': 1}


def distance(a, b):
    return math.hypot(a.x - b.x, a.y - b.y)


def horizontal_target(x, settings):
    """Preserve the central response; smoothly reduce peripheral overreach.

    Operate before gain clipping, otherwise an existing gain of 1.5 would
    conceal the correction. The exponential shoulder preserves slope at entry
    and is monotone: a more peripheral target never reverses the intention.
    This is an intention transform, never a change of mechanical calibration.
    """
    camera = 2 * (1-x if settings.invert_x else x) - 1
    travel = abs(camera)*settings.tracking_gain
    if settings.edge_softening:
        ceiling = 1-settings.edge_softening
        shoulder = min(settings.edge_start, ceiling*.9)
        if travel > shoulder:
            width = ceiling-shoulder
            travel = shoulder-width*math.expm1(-(travel-shoulder)/width)
    travel = min(1., travel)
    return .5 + math.copysign(travel*.5*settings.horizontal_range_fraction, camera)


class GazeTracker:
    def __init__(self, settings=None, *, clock=time.monotonic):
        self.settings = settings or GazeSettings()
        self.clock = clock
        self.enabled = self.settings.enabled
        self.stopped = False
        self.interaction = False
        self.manual_until = 0.0
        self.explicit_target = None
        self.explicit_point = None
        self.target = self.candidate = None
        self.candidate_since = self.candidate_at = self.last_seen = None
        self.candidate_count = 0
        self.filtered_x = self.position = .5
        self.filtered_y=self.position_y=.5
        self._last_sent_y=.5
        self._last_filter = self._last_step = clock()
        self._seq, self._stream, self._frame_at = -1, None, None
        self._last_send = float('-inf')
        self._last_sent_position = .5
        self._latest = ()
        self.metrics = {}
        self.frames = self.rejected_frames = self.intents = 0
        self.epoch = 0
        self.phase = 'idle'
        self.resource_ok = True
        self.glances = Glances()
        self._glance_until = 0.0
        self.speaker = SpeakerDirection(self.settings)
        self.speaker_switches = 0

    def allow_speaker(self, now):
        return (self.settings.speaker_enabled and self.enabled and self.resource_ok
                and self.mode(now) in ('TRACKING', 'IDLE')
                and self.explicit_target is None and self.explicit_point is None)

    def _matches(self, a, b):
        limit = self.settings.max_target_jump if a.track_id and a.track_id == b.track_id else self.settings.association_radius
        if a.track_id and b.track_id and a.track_id != b.track_id:
            return False
        return distance(a, b) <= limit

    def _best(self, values):
        # Bounding-box area is intentionally absent: it is not a distance sensor.
        return min(values, key=lambda d: abs(d.x-.5) + .2*abs(d.y-.5) + .25*(1-d.score))

    def observe(self, data, now=None):
        now = self.clock() if now is None else now
        try:
            at, seq, stream, detections, metrics = parse_frame(data, now, self.settings)
            if self._frame_at is not None and (at <= self._frame_at or (stream == self._stream and seq <= self._seq)):
                raise ValueError('replayed or reordered vision frame')
        except (ValueError, TypeError):
            self.rejected_frames += 1
            raise
        if self._stream is not None and stream != self._stream:
            self.target = self.candidate = None
            self.last_seen = self.candidate_since = self.candidate_at = None
            self.candidate_count = 0
            self.explicit_target = self.explicit_point = None
            self.epoch += 1
        self._seq, self._stream, self._frame_at = seq, stream, at
        self._latest, self.metrics = detections, metrics
        self.frames += 1
        eligible = [d for d in detections if d.kind == 'person' and d.score >= self.settings.min_confidence]
        matches = [d for d in eligible if self.target is not None and self._matches(self.target, d)]
        same_id = [d for d in matches if self.target.track_id is not None and d.track_id == self.target.track_id]
        matches = same_id or matches
        current = min(matches, key=lambda d: distance(self.target, d)) if matches else None
        ambiguous = False
        if not same_id and len(matches) > 1:
            ordered = sorted(distance(self.target, d) for d in matches)
            ambiguous = ordered[1]-ordered[0] < .02
            if ambiguous:
                current = None
        explicit = [d for d in eligible if self.explicit_target is not None and d.track_id == self.explicit_target]
        if self.explicit_point is not None and eligible:
            px, py = self.explicit_point
            selected = min(eligible, key=lambda d: math.hypot(d.x-px, d.y-py))
            if math.hypot(selected.x-px, selected.y-py) <= self.settings.max_target_jump:
                explicit = [selected]
        if current is not None:
            self._update_target(current, at)
        if ambiguous and self.explicit_target is None and self.explicit_point is None:
            self._clear_candidate()
            return  # Hold briefly, then centre; do not invent identity at a crossing.
        # An explicit selection can request a confirmed switch; otherwise keep
        # the existing target even if a more central/larger box appears.
        needs_switch = bool(explicit and (self.target is None or self.target.track_id != self.explicit_target))
        if self.explicit_point is not None:
            needs_switch = bool(explicit and (current is None or not self._matches(current, explicit[0])))
            if current is not None and not needs_switch:
                self.explicit_point = None
        speaker = self.speaker.choose(eligible, now) if self.allow_speaker(now) else None
        if speaker is not None and speaker is not current:
            needs_switch = True
        if current is not None and not needs_switch:
            self._clear_candidate()
            return
        choices = explicit if self.explicit_target is not None or self.explicit_point is not None else eligible
        if not choices:
            self._clear_candidate()
            return
        proposed = speaker or self._best(choices)
        coherent = (self.candidate is not None and self._matches(self.candidate, proposed)
                    and self.candidate_at is not None and at - self.candidate_at <= self.settings.frame_ttl_seconds)
        if not coherent:
            self.candidate, self.candidate_since, self.candidate_count = proposed, at, 1
        else:
            self.candidate, self.candidate_count = proposed, self.candidate_count + 1
        self.candidate_at = at
        wait = self.settings.switch_seconds if self.target is not None else self.settings.confirmation_seconds
        missing_long_enough = (self.target is None or needs_switch or self.last_seen is None
                               or at - self.last_seen >= self.settings.lost_hold_seconds)
        if (missing_long_enough and self.candidate_count >= self.settings.confirmation_frames
                and at - self.candidate_since >= wait):
            if speaker is not None:
                self.speaker_switches += 1
            self._update_target(proposed, at)
            self.explicit_point = None
            self._clear_candidate()
            self.epoch += 1

    def _clear_candidate(self):
        self.candidate = None
        self.candidate_since = self.candidate_at = None
        self.candidate_count = 0

    def _update_target(self, detection, at):
        desired = horizontal_target(detection.x, self.settings)
        dt = max(0, min(.5, at-self._last_filter))
        self.filtered_x += (desired-self.filtered_x) * -math.expm1(-dt/self.settings.filter_seconds)
        if self.settings.vertical_enabled:
            y=detection.y
            if self.settings.vertical_anchor_fraction is not None and detection.kind=='person':
                y=detection.bbox[1]+(detection.bbox[3]-detection.bbox[1])*self.settings.vertical_anchor_fraction
            y=1-y if self.settings.invert_y else y
            y=.5+(max(0,min(1,.5+(y-.5)*self.settings.vertical_gain))-.5)*self.settings.vertical_range_fraction
            self.filtered_y+=(y-self.filtered_y)*-math.expm1(-dt/self.settings.vertical_filter_seconds)
        self._last_filter = at
        self.target, self.last_seen = detection, at

    def note_command(self, command):
        if command in {'STATUS', 'CAPS'}:
            return
        now = self.clock()
        self.epoch += 1
        if command == 'STOP':
            self.stopped = True
        elif command == 'START':
            self.stopped = False
            self.position = self._last_sent_position = .5
            self.position_y=self._last_sent_y=.5
            self.manual_until = now + self.settings.manual_hold_seconds
        else:
            # A tuned tracking hold of .1 s must not truncate a 1.1 s eyelid
            # expression or a full blink. STOP still preempts immediately.
            pose_seconds = (1.2 if command.startswith('EXPR:') else
                            .7 if command.startswith('LOOK:') else
                            .6 if command == 'BLINK' else 0)
            self.manual_until = max(self.manual_until, now + max(self.settings.manual_hold_seconds,pose_seconds))

    def set_interaction(self, active):
        if type(active) is not bool:
            raise ValueError('interaction must be boolean')
        if active != self.interaction:
            self.interaction = active
            self.epoch += 1

    def mode(self, now=None):
        now = self.clock() if now is None else now
        if self.stopped:
            return 'STOP'
        if now < self.manual_until:
            return 'MANUAL'
        if self.interaction:
            return 'INTERACTION'
        if self.enabled and self.resource_ok and self.target is not None:
            return 'TRACKING'
        return 'IDLE'

    def step(self, now=None):
        now = self.clock() if now is None else now
        dt = max(0, min(.25, now-self._last_step))
        self._last_step = now
        mode = self.mode(now)
        if mode != 'TRACKING':
            self.glances.reset()
            self.phase = mode.lower()
            return None
        fresh = self.last_seen is not None and now-self.last_seen <= self.settings.lost_hold_seconds
        desired = self.filtered_x if fresh else .5
        self.phase = ('tracking' if self._frame_at == self.last_seen and now-self._frame_at <= self.settings.frame_ttl_seconds
                      else 'holding') if fresh else 'returning'
        dx, offset_y = self.glances.offsets(self, now)
        if dx or offset_y:
            self._glance_until = now + .6
        settling = now < self._glance_until and not dx and not offset_y
        def bounded(value, span):
            return max(.5-span/2, min(.5+span/2, value))
        if dx:
            desired = bounded(desired+dx, self.settings.horizontal_range_fraction)
        difference = desired-self.position
        if settling or not fresh or abs(difference) > self.settings.dead_zone:
            self.position += max(-self.settings.max_speed*dt, min(self.settings.max_speed*dt, difference))
        if self.settings.vertical_enabled:
            vertical = self.filtered_y if fresh else .5
            if offset_y:
                vertical = bounded(vertical+offset_y, self.settings.vertical_range_fraction)
            dy=vertical-self.position_y
            if settling or not fresh or abs(dy)>self.settings.vertical_dead_zone:
                limit=self.settings.vertical_max_speed*dt
                self.position_y+=max(-limit,min(limit,dy))
        if settling and abs(desired-self.position)<1e-8 and (
                not self.settings.vertical_enabled or abs(vertical-self.position_y)<1e-8):
            self._glance_until = 0.0
        if not fresh and abs(self.position-.5) < 1e-9 and (not self.settings.vertical_enabled or abs(self.position_y-.5)<1e-9):
            self.position = .5
            self.target = None
            self.phase = 'idle'
        if (now-self._last_send < 1/self.settings.command_hz
                or (abs(self.position-self._last_sent_position) < self.settings.command_delta
                    and (not self.settings.vertical_enabled or abs(self.position_y-self._last_sent_y)<self.settings.vertical_command_delta))):
            return None
        self._last_send, self._last_sent_position = now, self.position
        self._last_sent_y=self.position_y
        self.intents += 1
        return {'position': self.position,'position_y':self.position_y,
                'command': self.command(),
                'estimated_us': position_to_us(self.position, self.settings), 'epoch': self.epoch}

    def command(self,position=None,position_y=None):
        x=self.position if position is None else position
        y=self.position_y if position_y is None else position_y
        return ('GAZE:XY:'+str(round(x*1000))+':'+str(round(y*1000)) if self.settings.vertical_enabled
                else 'GAZE:X:'+str(round(x*1000)))

    def snapshot(self):
        now = self.clock()
        return {'mode': self.mode(now), 'phase': self.phase, 'enabled': self.enabled,
                'tracking_gain':self.settings.tracking_gain,'max_speed':self.settings.max_speed,
                'command_hz':self.settings.command_hz,'filter_seconds':self.settings.filter_seconds,
                'horizontal_range_fraction': self.settings.horizontal_range_fraction,
                'edge_softening':self.settings.edge_softening,'edge_start':self.settings.edge_start,
                'target': self.target.as_dict() if self.target else None,
                'candidate': self.candidate.as_dict() if self.candidate else None,
                'explicit_target': self.explicit_target, 'explicit_point': self.explicit_point, 'position': self.position,
                'filtered_x': self.filtered_x, 'estimated_us': position_to_us(self.position, self.settings),
                'last_frame_age_seconds': now-self._frame_at if self._frame_at is not None else None,
                'last_seen_age_seconds': now-self.last_seen if self.last_seen is not None else None,
                'detections': [d.as_dict() for d in self._latest], 'vision_metrics': self.metrics,
                'frames': self.frames, 'rejected_frames': self.rejected_frames, 'intents': self.intents,
                'resource_ok': self.resource_ok, 'vertical_actuation': self.settings.vertical_enabled,
                'position_y':self.position_y,'filtered_y':self.filtered_y,
                'vertical_estimated_us':vertical_position_to_us(self.position_y,self.settings) if self.settings.vertical_enabled else None,
                'vertical_range_fraction':self.settings.vertical_range_fraction}
