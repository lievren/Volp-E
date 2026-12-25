"""Two-axis intention settings; PWM and mechanical limits remain on Arduino."""
import math
from dataclasses import dataclass


@dataclass(frozen=True)
class GazeSettings:
    speaker_enabled: bool = False
    speaker_front_deg: float = 0.
    speaker_scale: float = 1.
    enabled: bool = False
    simulation: bool = True
    hardware_authorized: bool = False
    invert_x: bool = False
    horizontal_range_fraction: float = 1.0  # 0.1 = commissioning near centre, no calibration change
    tracking_gain: float = 1.0  # Camera-to-eye sensitivity; bounded by the unchanged safe travel.
    edge_softening: float = 0.0  # 0..0.2: only the outer camera field is compressed.
    edge_start: float = .6  # Signed intention distance, after gain, at shoulder.
    travel_profile: str = 'v05'  # Expanded travel requires matching V0.6 firmware.
    vertical_enabled: bool = False
    invert_y: bool = True  # Camera y grows downward; increasing PWM looks upward.
    vertical_range_fraction: float = .25  # First commissioning remains near centre.
    vertical_gain: float = 1.0
    vertical_max_speed: float = .20
    vertical_filter_seconds: float = .20
    vertical_dead_zone: float = .015
    vertical_command_delta: float = .008
    vertical_anchor_fraction: object = None  # Optional point within person bbox; not face recognition.
    vertical_min_us: int = 1050
    vertical_centre_us: int = 1480
    vertical_max_us: int = 1730
    vertical_margin_us: int = 20
    min_confidence: float = .60
    confirmation_frames: int = 3
    confirmation_seconds: float = .25
    switch_seconds: float = .65
    association_radius: float = .22
    max_target_jump: float = .35
    frame_ttl_seconds: float = .7
    lost_hold_seconds: float = .8
    filter_seconds: float = .20
    dead_zone: float = .015
    max_speed: float = .35  # normalized full horizontal travel / second
    command_hz: float = 8.0
    command_delta: float = .008
    keepalive_seconds: float = .35
    manual_hold_seconds: float = 3.0
    min_available_mib: float = 48.0
    max_load_per_cpu: float = 1.25
    max_detections: int = 16
    # Diagnostic estimates only. Arduino remains the sole owner of PWM limits.
    mechanical_min_us: int = 1200
    centre_us: int = 1680
    mechanical_max_us: int = 2320
    safe_min_us: int = 1300
    safe_max_us: int = 2200
    safety_margin_us: int = 100

    def __post_init__(self):
        if type(self.speaker_enabled) is not bool or abs(self.speaker_scale) < .2:
            raise ValueError('invalid speaker settings')
        for name in ('enabled', 'simulation', 'hardware_authorized', 'invert_x','vertical_enabled','invert_y'):
            if type(getattr(self, name)) is not bool:
                raise ValueError('invalid gaze ' + name)
        for name, low, high in (
            ('speaker_front_deg', 0, 359.99), ('speaker_scale', -3, 3),
            ('horizontal_range_fraction', .1, 1),
            ('tracking_gain', .5, 3),
            ('edge_softening', 0, .2), ('edge_start', .4, .9),
            ('vertical_range_fraction',.1,1),('vertical_gain',.5,3),('vertical_max_speed',.01,.20),
            ('vertical_filter_seconds',.03,2),('vertical_dead_zone',.001,.1),('vertical_command_delta',.001,.1),
            ('min_confidence', .1, 1), ('confirmation_seconds', 0, 5),
            ('switch_seconds', .1, 10), ('association_radius', .01, .5),
            ('max_target_jump', .05, .8), ('frame_ttl_seconds', .1, 3),
            ('lost_hold_seconds', .1, 5), ('filter_seconds', .03, 2),
            ('dead_zone', .001, .1), ('max_speed', .01, 1),
            ('command_hz', 2, 10), ('command_delta', .001, .1),
            ('keepalive_seconds', .2, .6),
            ('manual_hold_seconds', .1, 30), ('min_available_mib', 16, 256), ('max_load_per_cpu', .5, 4)):
            value = getattr(self, name)
            if type(value) not in (int, float) or not math.isfinite(value) or not low <= value <= high:
                raise ValueError('invalid gaze ' + name)
        for name, low, high in (('confirmation_frames', 2, 20), ('max_detections', 1, 32),
                                ('mechanical_min_us', 500, 2500), ('centre_us', 500, 2500),
                                ('mechanical_max_us', 500, 2500), ('safe_min_us', 500, 2500),
                                ('safe_max_us', 500, 2500), ('safety_margin_us', 20, 300)):
            if type(getattr(self, name)) is not int or not low <= getattr(self, name) <= high:
                raise ValueError('invalid gaze ' + name)
        if self.travel_profile not in {'v05','v06-expanded'}:
            raise ValueError('unknown horizontal travel profile')
        if self.travel_profile == 'v05' and not (self.mechanical_min_us + self.safety_margin_us <= self.safe_min_us
                < self.centre_us < self.safe_max_us <= self.mechanical_max_us - self.safety_margin_us):
            raise ValueError('unsafe horizontal diagnostic bounds')
        expected=(1200,1680,2320,1300,2200) if self.travel_profile=='v05' else (1200,1680,2320,1100,2400)
        # Historical measured mechanical limits remain metadata, never relabelled
        # as measurements of the newly requested travel. No invented safety margin.
        if (self.mechanical_min_us,self.centre_us,self.mechanical_max_us,
                self.safe_min_us,self.safe_max_us)!=expected:
            raise ValueError('horizontal bounds must match the explicit firmware travel profile')
        if self.vertical_anchor_fraction is not None and (type(self.vertical_anchor_fraction) not in (int,float)
                or not math.isfinite(self.vertical_anchor_fraction) or not 0<=self.vertical_anchor_fraction<=1):
            raise ValueError('invalid vertical anchor')
        if (any(type(v) is not int for v in (self.vertical_min_us,self.vertical_centre_us,self.vertical_max_us,self.vertical_margin_us))
                or (self.vertical_min_us,self.vertical_centre_us,self.vertical_max_us,self.vertical_margin_us)!=(1050,1480,1730,20)):
            raise ValueError('vertical calibration must match the approved V0.9 firmware')


def position_to_us(value, settings=None):
    """Estimate only: separate spans on either side of the asymmetric centre."""
    s = settings or GazeSettings()
    if type(value) not in (int, float) or not math.isfinite(value) or not 0 <= value <= 1:
        raise ValueError('horizontal position must be in 0..1')
    return round(s.centre_us + ((value - .5) * 2) *
                 (s.centre_us - s.safe_min_us if value < .5 else s.safe_max_us - s.centre_us))


def vertical_position_to_us(value, settings=None):
    s=settings or GazeSettings()
    if type(value) not in (int,float) or not math.isfinite(value) or not 0<=value<=1:
        raise ValueError('vertical position must be in 0..1')
    minimum=s.vertical_min_us+s.vertical_margin_us
    maximum=s.vertical_max_us-s.vertical_margin_us
    return round(s.vertical_centre_us+(value-.5)*2*(s.vertical_centre_us-minimum if value<.5 else maximum-s.vertical_centre_us))
