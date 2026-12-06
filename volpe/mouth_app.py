"""MouthEngine V0.1: fullscreen renderer, desktop demo and on-device measurements."""
import argparse
import json
import logging
import math
import os
import signal
import subprocess
import sys
import time
from dataclasses import replace
from pathlib import Path

from .mouth import MouthEngine, STATES, EMOTIONS
from .mouth_settings import MouthSettings
from .mouth_metrics import MouthMetrics

LOGGER = logging.getLogger(__name__)


def load_settings(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("mouth configuration must be an object")
    # Accept the same mouth section used by Brain Core, or a standalone file.
    return MouthSettings(**data.get("mouth", data))


def check_display_owner():
    if sys.platform != "linux":
        return True
    try:
        active = subprocess.run(["systemctl", "is-active", "--quiet", "volpe-face-fb.service"],
                                timeout=2, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        if active.returncode == 0:
            LOGGER.error("legacy_framebuffer_active review_display_services_before_starting_mouth")
            return False
    except (OSError, subprocess.TimeoutExpired):
        LOGGER.warning("display_owner_not_verified")
    return True


class Demo:
    """Keys 1..8; space conversation; arrows level; +/- brightness; ESC exits."""
    def __init__(self, engine):
        self.engine, self.conversation = engine, False
        self.started = 0.0
        self.level = .5
        self._last_stage = None
        self.cycle_expressions = False

    def key(self, key, pg, now):
        self.cycle_expressions = False
        if pg.K_1 <= key <= pg.K_8:
            self.conversation = False
            self.engine.set_state("idle")
            state = STATES[key - pg.K_1]
            self.engine.set_state(state, **({"duration": 10} if state in EMOTIONS else {}))
            if state == "speaking":
                self.engine.set_level(self.level)
        elif key == pg.K_SPACE:
            self.conversation, self.started, self._last_stage = True, now, None
        elif key in (pg.K_UP, pg.K_DOWN):
            self.conversation = False
            self.level = max(0, min(1, self.level + (.1 if key == pg.K_UP else -.1)))
            self.engine.set_state("speaking")
            self.engine.set_level(self.level)
        elif key in (pg.K_PLUS, pg.K_EQUALS, pg.K_KP_PLUS, pg.K_MINUS, pg.K_KP_MINUS):
            delta = -.1 if key in (pg.K_MINUS, pg.K_KP_MINUS) else .1
            self.engine.set_brightness(max(0, min(1, self.engine.snapshot()["brightness"] + delta)))

    def update(self, now):
        if self.cycle_expressions:
            stage = STATES[int((now - self.started) // 3) % len(STATES)]
            if stage != self._last_stage:
                self.engine.reset()
                self.engine.set_state(stage, **({'duration': 3} if stage in EMOTIONS else {}))
                self._last_stage = stage
            if stage == 'speaking':
                fraction = (now - self.started) % 1.4
                self.engine.set_level(.7 if fraction < .9 else 0)
            return
        if not self.conversation:
            # Hold the chosen demo level; production never invents fresh samples.
            if self.engine.snapshot()["state"] == "speaking":
                self.engine.set_level(self.level)
            return
        t = (now - self.started) % 18
        stage = "idle" if t < 3 or t >= 15 else "listening" if t < 7 else "thinking" if t < 10 else "speaking"
        if stage != self._last_stage:
            self.engine.set_state(stage)
            if stage == "idle" and self._last_stage == "speaking":
                self.engine.set_state("happy")
            self._last_stage = stage
        if stage == "speaking":
            # Explicit synthetic input, with silent gaps, used only by the demo.
            fraction = (t - 10) % 1.4
            level = 0 if fraction > 1.0 else max(0, math.sin(fraction * math.tau * 2.8)) * .9
            self.engine.set_level(level)


def main(argv=None):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config", default="config/pi-core.json")
    parser.add_argument("--demo", action="store_true")
    parser.add_argument("--conversation", action="store_true", help="start a synthetic demo conversation")
    parser.add_argument("--windowed", action="store_true", help="desktop development; production is fullscreen")
    parser.add_argument("--headless", action="store_true", help="SDL dummy driver, no real HDMI performance claim")
    parser.add_argument('--framebuffer', action='store_true', help='explicit Linux legacy fbdev output; no desktop required')
    parser.add_argument('--expressions', action='store_true', help='cycle all eight demo expressions, three seconds each')
    parser.add_argument('--snapshot', type=Path, help='optional PNG of the final rendered frame')
    parser.add_argument("--fps", type=int)
    parser.add_argument("--size", help="e.g. 800x480")
    parser.add_argument("--duration", type=float, default=0, help="seconds, 0 runs until stopped")
    parser.add_argument("--report", type=Path, help="optional measurement JSON file")
    args = parser.parse_args(argv)
    if args.framebuffer and (args.windowed or args.headless):
        parser.error('framebuffer is incompatible with windowed/headless')
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s %(message)s")
    if not math.isfinite(args.duration) or not 0 <= args.duration <= 86400:
        parser.error("duration must be in 0..86400 seconds")
    settings = load_settings(args.config)
    framebuffer_mode = args.framebuffer or (settings.backend == 'framebuffer' and not args.windowed and not args.headless)
    if framebuffer_mode and sys.platform != 'linux':
        parser.error('framebuffer output requires Linux; use the windowed demo on this computer')
    if args.fps is not None:
        settings = replace(settings, fps=args.fps)
    if args.size:
        width, height = map(int, args.size.lower().split("x"))
        settings = replace(settings, width=width, height=height)
    demo_mode = args.demo or args.conversation or args.expressions
    if not args.windowed and not args.headless and not check_display_owner():
        return 78  # Do not repeatedly restart over the legacy framebuffer renderer.
    if args.headless or framebuffer_mode:
        os.environ["SDL_VIDEODRIVER"] = "dummy"
    os.environ.setdefault("PYGAME_HIDE_SUPPORT_PROMPT", "1")
    try:
        import pygame as pg
    except ImportError:
        LOGGER.error("install_python3_pygame_or_requirements_mouth")
        return 1
    from .mouth_render import LedRenderer
    engine, server, framebuffer = MouthEngine(settings), None, None
    stopping = False
    def stop(signum, frame):
        nonlocal stopping
        stopping = True
    old_signals = {}
    for sig in (signal.SIGTERM, signal.SIGINT):
        old_signals[sig] = signal.signal(sig, stop)
    try:
        pg.display.init()  # Do not initialize audio/mixer, fonts, joystick or camera.
        sizes = pg.display.get_desktop_sizes()
        if settings.display_index >= len(sizes):
            raise RuntimeError("configured display is not available")
        size = (settings.width, settings.height) if settings.width else sizes[settings.display_index]
        if size[0] * size[1] > 2073600:
            raise RuntimeError("configure an HDMI mode at or below 1920x1080 pixel count")
        if args.windowed and not settings.width:
            size = 800, 480
        flags = 0 if args.headless else pg.RESIZABLE if args.windowed else pg.FULLSCREEN
        if framebuffer_mode:
            pg.display.set_mode((1, 1))  # pixel conversions only; not an HDMI window
            from .mouth_framebuffer import FramebufferOutput
            framebuffer = FramebufferOutput(pg)
            surface = framebuffer.surface
            size = surface.get_size()
        else:
            surface = pg.display.set_mode(size, flags, display=settings.display_index)
        if surface.get_width() * surface.get_height() > 2073600:
            raise RuntimeError("actual display allocation exceeds the supported pixel budget")
        pg.mouse.set_visible(False)
        pg.display.set_allow_screensaver(False)
        renderer = LedRenderer(surface, settings, pg)
        if not demo_mode:
            from .mouth_ipc import MouthServer
            server = MouthServer(engine)
        demo = Demo(engine) if demo_mode else None
        if args.conversation:
            demo.key(pg.K_SPACE, pg, time.monotonic())
        if args.expressions:
            demo.cycle_expressions, demo.started = True, time.monotonic()
        LOGGER.info("mouth_started size=%sx%s driver=%s target_fps=%s", *size, pg.display.get_driver(), settings.fps)
        if demo:
            LOGGER.info("demo_keys 1=idle 2=listening 3=thinking 4=speaking 5=happy 6=surprised 7=tired 8=curious space=conversation arrows=level +/-=brightness esc=exit")
        pacing = pg.time.Clock()
        metrics = MouthMetrics(settings.fps)
        next_log = time.monotonic() + 60
        while not stopping:
            now = time.monotonic()
            if args.duration and now - metrics.started >= args.duration:
                break
            for event in pg.event.get():
                if event.type == pg.QUIT or (event.type == pg.KEYDOWN and event.key == pg.K_ESCAPE):
                    stopping = True
                elif event.type == pg.KEYDOWN and demo:
                    demo.key(event.key, pg, now)
            if server:
                server.poll()
            if demo:
                demo.update(now)
            started = time.perf_counter()
            renderer.draw(engine.step(now))
            if framebuffer:
                framebuffer.present()
            else:
                pg.display.flip()
            draw = time.perf_counter() - started
            if server:
                server.report_frame()
            frame_time = pacing.tick(settings.fps) / 1000
            metrics.observe(draw, frame_time)
            if now >= next_log:
                LOGGER.info("mouth_metrics %s", json.dumps(metrics.report(), separators=(",", ":")))
                next_log = now + 60
        if args.snapshot:
            pg.image.save(surface, str(args.snapshot))
        result = {**metrics.report(), "display_driver": pg.display.get_driver(), "resolution": list(surface.get_size()),
                  "grid": [settings.columns, settings.rows], "renderer_cache_bytes": renderer.cache_bytes,
                  'output_backend': 'framebuffer' if framebuffer else 'sdl',
                  "headless": args.headless or (not framebuffer_mode and pg.display.get_driver() in {"dummy", "offscreen"}),
                  "demo": demo_mode, "pygame": pg.version.ver}
        if args.report:
            args.report.write_text(json.dumps(result, indent=2) + "\n", encoding="utf-8")
        LOGGER.info("mouth_stopped %s", json.dumps(result, separators=(",", ":")))
        return 0
    except (pg.error, OSError, RuntimeError, ValueError) as exc:
        LOGGER.error("mouth_display_failed reason=%s", type(exc).__name__)
        return 1
    finally:
        if server:
            server.close()
        if framebuffer:
            framebuffer.close()
        pg.display.quit()
        for sig, old in old_signals.items():
            signal.signal(sig, old)


if __name__ == "__main__":
    raise SystemExit(main())
