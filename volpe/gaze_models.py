"""Bounded vision metadata, normalized in the processed image's coordinates."""
import math
from dataclasses import dataclass


def finite(value):
    return type(value) in (int, float) and math.isfinite(value)


@dataclass(frozen=True)
class Detection:
    x: float
    y: float
    bbox: tuple
    score: object
    track_id: object = None
    kind: str = 'person'

    def __post_init__(self):
        if not all(finite(v) and 0 <= v <= 1 for v in (self.x, self.y)):
            raise ValueError('invalid detection coordinates')
        if (not isinstance(self.bbox, (list, tuple)) or len(self.bbox) != 4
                or not all(finite(v) and 0 <= v <= 1 for v in self.bbox)):
            raise ValueError('invalid normalized bbox')
        left, top, right, bottom = self.bbox
        if not (left < right and top < bottom and left <= self.x <= right and top <= self.y <= bottom):
            raise ValueError('invalid detection geometry')
        object.__setattr__(self, 'bbox', tuple(self.bbox))
        if self.kind not in ('person', 'face'):
            raise ValueError('unsupported detection kind')
        if self.score is None:
            if self.kind != 'face':
                raise ValueError('person confidence is required')
        elif not finite(self.score) or not 0 <= self.score <= 1:
            raise ValueError('invalid detection confidence')
        if self.track_id is not None and (not isinstance(self.track_id, str)
                or not 1 <= len(self.track_id) <= 64 or any(ord(c) < 32 for c in self.track_id)):
            raise ValueError('invalid temporary track ID')

    def as_dict(self):
        return {'x': self.x, 'y': self.y, 'bbox': self.bbox, 'score': self.score,
                'track_id': self.track_id, 'kind': self.kind}


def parse_frame(data, now, settings):
    if not isinstance(data, dict) or data.get('version') != 1 or type(data.get('version')) is not int:
        raise ValueError('unsupported vision frame')
    if set(data) - {'version', 'seq', 'stream_id', 'captured_at', 'detections', 'metrics'}:
        raise ValueError('unknown vision frame fields')
    at, seq, stream = data.get('captured_at'), data.get('seq'), data.get('stream_id')
    if not finite(at) or not -.05 <= now - at <= settings.frame_ttl_seconds:
        raise ValueError('stale or future vision frame')
    if type(seq) is not int or not 0 <= seq < 2**63:
        raise ValueError('invalid vision sequence')
    if not isinstance(stream, str) or not 1 <= len(stream) <= 64 or any(ord(c) < 32 for c in stream):
        raise ValueError('invalid vision stream')
    values = data.get('detections')
    if not isinstance(values, list) or len(values) > settings.max_detections:
        raise ValueError('too many or invalid detections')
    detections = tuple(Detection(**v) if isinstance(v, dict) else None for v in values)
    if any(v is None for v in detections):
        raise ValueError('invalid detection')
    ids = [v.track_id for v in detections if v.track_id is not None]
    if len(ids) != len(set(ids)):
        raise ValueError('duplicate temporary track ID')
    metrics = data.get('metrics', {})
    if not isinstance(metrics, dict) or set(metrics) - {'inference_ms', 'capture_ms', 'fps', 'source'}:
        raise ValueError('invalid vision metrics')
    for name in ('inference_ms', 'capture_ms', 'fps'):
        if name in metrics and (not finite(metrics[name]) or not 0 <= metrics[name] <= 60000):
            raise ValueError('invalid vision timing')
    if 'source' in metrics and metrics['source'] not in ('coral-person', 'coral-face', 'coral-unsupported', 'haar-face', 'simulation'):
        raise ValueError('invalid detector source')
    return at, seq, stream, detections, dict(metrics)
