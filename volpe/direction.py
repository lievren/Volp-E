"""Read-only XVF3800 DOA_VALUE, Linux USBFS (no interface claim or reset)."""
import ctypes
import math
import os
from collections import deque
from statistics import median
import re
import struct
from pathlib import Path


def read_angle():
    import fcntl
    card = Path('/proc/asound/Array')
    bus = (card / 'usbbus').read_text().strip()
    if not re.fullmatch(r'[0-9]{3}/[0-9]{3}', bus):
        raise ValueError('invalid array bus')
    with open('/dev/bus/usb/' + bus, 'r+b', buffering=0) as device:
        if os.read(device.fileno(), 18)[8:12] != bytes.fromhex('86281a00'):
            raise ValueError('unexpected device')
        buf = ctypes.create_string_buffer(5)
        req = bytearray(struct.pack('@BBHHHIP', 0xc0, 0, 0x92, 20, 5, 30, ctypes.addressof(buf)))
        size = fcntl.ioctl(device, 0xc0005500 | (len(req) << 16), req)
        status, angle, speech = struct.unpack('<BHH', buf.raw)
        if size != 5 or status or angle >= 360 or speech not in (0, 1):
            raise ValueError('invalid DOA_VALUE')
        return angle if speech else None


class SpeakerDirection:
    """Project stable speech onto the camera, never onto servo coordinates."""

    def __init__(self, settings, reader=read_angle):
        self.settings = settings
        self.reader = reader
        self.samples = deque(maxlen=5)
        self.next_read = 0.
        self.errors = self.accepted = 0
        self.hint = None

    def clear(self):
        self.samples.clear()
        self.hint = None

    def poll(self, now, active):
        if not active:
            self.clear()
            return
        if now < self.next_read:
            return
        self.next_read = now + .11
        try:
            angle = self.reader()
        except (OSError, ValueError, ImportError):
            self.errors += 1
            self.next_read = now + 3
            self.clear()
            return
        if self.samples and now - self.samples[-1][0] > .35:
            self.clear()
        if angle is None:
            return
        delta = (angle - self.settings.speaker_front_deg + 180) % 360 - 180
        if abs(delta) > 65:
            self.clear()
            return
        self.samples.append((now, delta))
        recent = [a for t, a in self.samples if now - t <= .65]
        if len(recent) >= 3 and max(recent[-3:])-min(recent[-3:]) <= 10:
            x = .5 + math.tan(math.radians(median(recent[-3:]))) * self.settings.speaker_scale
            self.hint = (now, x) if 0 <= x <= 1 else None
            self.accepted += int(self.hint is not None)
        else:
            self.hint = None

    def choose(self, people, now):
        if not self.hint or not 0 <= now-self.hint[0] <= .45 or len(people) < 2:
            return None
        error = lambda p: abs(p.x-self.hint[1])
        first, second = sorted(people, key=error)[:2]
        if error(first) <= .14 and error(second)-error(first) >= .10:
            return first
        return None
