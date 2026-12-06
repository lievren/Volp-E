"""Bounded rendering and IPC settings for the Raspberry Pi 3A+ (512 MB)."""
import math
from dataclasses import dataclass


@dataclass(frozen=True)
class MouthSettings:
    enabled: bool = False  # Brain publisher opt-in; never starts a display itself.
    backend: str = 'sdl'  # 'framebuffer' is opt-in for legacy Raspberry Pi OS fbdev.
    rotation: int = 0  # Physical HDMI mounting: 0 or 180 degrees, display only.
    columns: int = 24
    rows: int = 12
    fps: int = 30
    width: int = 0  # zero/zero uses the selected desktop's current resolution
    height: int = 0
    display_index: int = 0
    brightness: float = 0.8
    color: tuple = (20, 230, 215)
    margin: float = 0.12
    transition_seconds: float = 0.16
    open_seconds: float = 0.055
    close_seconds: float = 0.10
    level_timeout_seconds: float = 0.25
    emotion_seconds: float = 1.5
    speaking_fallback: bool = True  # deterministic approximation ONLY without PCM levels
    socket_path: str = ""  # default: $XDG_RUNTIME_DIR/volpe-mouth/control.sock
    heartbeat_seconds: float = 0.5
    watchdog_seconds: float = 1.5
    reconnect_seconds: float = 1.0

    def __post_init__(self):
        if self.backend not in ('sdl', 'framebuffer'):
            raise ValueError('unsupported mouth backend')
        if type(self.rotation) is not int or self.rotation not in (0, 180):
            raise ValueError('mouth rotation must be 0 or 180')
        for name in ("enabled", "speaking_fallback"):
            if type(getattr(self, name)) is not bool:
                raise ValueError("invalid " + name)
        for name, lo, hi in (("columns", 12, 48), ("rows", 6, 24), ("fps", 10, 60),
                             ("width", 0, 1920), ("height", 0, 1200), ("display_index", 0, 7)):
            value = getattr(self, name)
            if type(value) is not int or not lo <= value <= hi:
                raise ValueError("invalid " + name)
        if bool(self.width) != bool(self.height) or (self.width and (self.width < 240 or self.height < 120)):
            raise ValueError("set width/height together, at least 240x120")
        if self.width * self.height > 2073600:
            raise ValueError("display allocation limited to 1920x1080 pixel count")
        for name, lo, hi in (("brightness", 0, 1), ("margin", .05, .30),
                             ("transition_seconds", .03, 2), ("open_seconds", .01, 1),
                             ("close_seconds", .01, 2), ("level_timeout_seconds", .05, 2),
                             ("emotion_seconds", .1, 10), ("heartbeat_seconds", .1, 2),
                             ("watchdog_seconds", .5, 10), ("reconnect_seconds", .1, 10)):
            value = getattr(self, name)
            if type(value) not in (int, float) or not math.isfinite(value) or not lo <= value <= hi:
                raise ValueError("invalid " + name)
        if self.heartbeat_seconds >= self.watchdog_seconds:
            raise ValueError("heartbeat must be faster than watchdog")
        if (not isinstance(self.color, (tuple, list)) or len(self.color) != 3
                or any(type(v) is not int or not 0 <= v <= 255 for v in self.color)):
            raise ValueError("color must be three RGB bytes")
        object.__setattr__(self, "color", tuple(self.color))
        if not isinstance(self.socket_path, str) or len(self.socket_path) > 100 or "\0" in self.socket_path:
            raise ValueError("invalid Unix socket path")
