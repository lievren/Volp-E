"""Pure mouth state/transition tests plus optional SDL and local IPC integration."""
import importlib.util
import json
import math
import os
import socket
import struct
import subprocess
import tempfile
import threading
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from volpe.audio import AudioManager
from volpe.config import load_config
from volpe.core import BrainCore
from volpe.mouth import MouthControl, MouthEngine, STATES, brain_mouth_state
from volpe.mouth_audio import pcm_levels
from volpe.mouth_ipc import MouthClient, MouthServer, validate_snapshot
from volpe.mouth_settings import MouthSettings

ROOT = Path(__file__).resolve().parents[1]


class MouthTests(unittest.TestCase):
    def setUp(self):
        self.now = [100.0]
        self.engine = MouthEngine(clock=lambda: self.now[0])

    def advance(self, duration, fps=30):
        pixels = None
        for _ in range(round(duration * fps)):
            self.now[0] += 1 / fps
            pixels = self.engine.step()
        return pixels

    def test_eight_distinct_bounded_expressions_without_graphics_dependency(self):
        frames = []
        for state in STATES:
            self.engine.reset()
            self.engine.set_state(state)
            if state == 'speaking':
                for _ in range(15):
                    self.engine.set_level(.8)
                    self.advance(1 / 30)
            else:
                self.advance(.5)
            pixels = self.engine.step()
            self.assertEqual(len(pixels), 24 * 12)
            self.assertTrue(all(0 <= value <= 1 for value in pixels))
            self.assertGreater(sum(pixels), 2)
            frames.append(tuple(round(x, 2) for x in pixels))
        self.assertEqual(len(set(frames)), 8)

    def test_opening_and_closing_are_smoothed(self):
        self.engine.set_state('speaking')
        self.engine.set_level(1)
        self.advance(1 / 30)
        first = self.engine.opening
        self.assertTrue(0 < first < 1)
        for _ in range(5):
            self.engine.set_level(1)
            self.advance(1 / 30)
        self.assertGreater(self.engine.opening, first)
        self.engine.set_level(0)
        opened = self.engine.opening
        self.advance(1 / 30)
        self.assertTrue(0 < self.engine.opening < opened)
        self.advance(1)
        self.assertLess(self.engine.opening, .001)

    def test_stale_real_levels_close_without_restarting_fallback(self):
        self.engine.set_state('speaking')
        self.engine.set_level(.9)
        self.advance(.2)
        self.assertGreater(self.engine.opening, .5)
        self.advance(2)
        self.assertLess(self.engine.opening, .0001)
        self.engine.set_level(0)
        self.advance(1)
        self.assertLess(self.engine.opening, .0001)

    def test_pcm_zero_never_triggers_random_or_synthetic_motion(self):
        self.engine.set_state('speaking')
        for _ in range(200):
            self.engine.set_level(0)
            self.advance(1 / 30)
            self.assertEqual(self.engine.opening, 0)

    def test_fallback_is_opt_out_and_deterministic(self):
        settings = replace(MouthSettings(), speaking_fallback=False)
        engine = MouthEngine(settings, clock=lambda: self.now[0])
        engine.set_state('speaking')
        for _ in range(30):
            self.now[0] += 1 / 30
            engine.step()
        self.assertEqual(engine.opening, 0)

    def test_emotion_expires_and_cannot_block_speech(self):
        self.engine.set_state('listening')
        self.engine.set_state('happy', duration=.5)
        self.advance(.2)
        self.assertEqual(self.engine.effective_state, 'happy')
        self.advance(.5)
        self.assertEqual(self.engine.effective_state, 'listening')
        self.engine.set_state('surprised')
        self.engine.set_state('speaking')
        self.engine.set_level(.5)
        self.advance(.1)
        self.assertEqual(self.engine.effective_state, 'speaking')

    def test_heartbeat_does_not_restart_state_or_emotion(self):
        self.engine.set_state('happy', duration=.2)
        snapshot = self.engine.snapshot()
        self.advance(.3)
        self.engine.apply_snapshot(snapshot)
        self.advance(.1)
        self.assertEqual(self.engine.effective_state, 'idle')

    def test_transition_crossfades_instead_of_jumping(self):
        before = self.engine.step()
        self.engine.set_state('happy')
        immediate = self.engine.step()
        self.assertEqual(before, immediate)
        after = self.advance(.2)
        self.assertNotEqual(immediate, after)

    def test_brightness_zero_eventually_black(self):
        self.engine.set_brightness(0)
        pixels = self.advance(2)
        self.assertLess(max(pixels), .0001)

    def test_invalid_states_levels_and_durations(self):
        for value in (-.1, 1.1, float('nan'), float('inf'), True, '0.5'):
            with self.assertRaises(ValueError):
                self.engine.set_level(value)
            with self.assertRaises(ValueError):
                self.engine.set_brightness(value)
        for state in ('eyes', 'servos', 1, None):
            with self.assertRaises(ValueError):
                self.engine.set_state(state)
        with self.assertRaises(ValueError):
            self.engine.set_state('idle', duration=1)

    def test_mapping_respects_actual_audio_and_text_only_answers(self):
        expected = {'IDLE': 'idle', 'LISTENING': 'listening', 'PROCESSING': 'thinking',
                    'THINKING': 'thinking', 'RESPONDING': 'speaking'}
        for state, mouth in expected.items():
            self.assertEqual(brain_mouth_state(state), mouth)
        self.assertEqual(brain_mouth_state('responding', 'preparing'), 'thinking')
        self.assertEqual(brain_mouth_state('responding', 'idle'), 'idle')
        self.assertEqual(brain_mouth_state('idle', 'speaking'), 'speaking')

    def test_pcm_envelope_closes_silence_and_bounds_peak(self):
        pcm = b'\0\0' * 320 + struct.pack('<h', 5000) * 320 + struct.pack('<h', -32768) * 320
        self.assertEqual(pcm_levels(pcm, 16000), (0.0, 5000 / 7000, 1.0))
        for pcm, rate in ((b'x', 16000), (b'', 16000), (b'\0\0', 0), (b'\0\0', True)):
            with self.assertRaises(ValueError):
                pcm_levels(pcm, rate)

    def test_equal_elapsed_time_is_independent_of_render_frequency(self):
        openings = []
        for fps in (15, 30, 60):
            now = [0.0]
            engine = MouthEngine(clock=lambda: now[0])
            engine.set_state('speaking')
            for _ in range(fps):
                engine.set_level(.8)
                now[0] += 1 / fps
                engine.step()
            openings.append(engine.opening)
        self.assertLess(max(openings) - min(openings), .000001)

    def test_audio_process_emits_real_levels_and_final_zero(self):
        process = Mock()
        process.returncode = 0
        process.poll.return_value = 0
        process.communicate.return_value = (None, None)
        audio = AudioManager(enabled=True)
        levels, phases = [], []
        audio.set_level_observer(levels.append)
        audio.set_activity_observer(phases.append)
        with patch('volpe.audio.subprocess.Popen', return_value=process):
            result = audio._play_process(['aplay'], struct.pack('<h', 5000) * 2400, sample_rate=24000)
        self.assertEqual(result, 'spoken')
        self.assertGreater(levels[0], 0)
        self.assertEqual(levels[-1], 0)
        self.assertIn('speaking', phases)

    def test_interrupted_audio_closes_mouth_even_if_player_fails(self):
        process = Mock()
        process.poll.return_value = None
        process.communicate.return_value = (None, None)
        audio = AudioManager(enabled=True)
        levels = []
        audio.set_level_observer(levels.append)
        audio.interrupt_output()
        with patch('volpe.audio.subprocess.Popen', return_value=process):
            self.assertEqual(audio._play_process(['aplay'], b'\0\0' * 2400, sample_rate=24000), 'interrupted')
        self.assertEqual(levels[-1], 0)
        process.kill.assert_called_once()

    def test_settings_bound_allocations_and_validate_dimensions(self):
        for options in ({'columns': 100000}, {'rows': 2}, {'width': 800}, {'fps': 0},
                        {'brightness': True}, {'width': 1920, 'height': 1200},
                        {'heartbeat_seconds': 2, 'watchdog_seconds': 1}, {'color': [0, 256, 0]}):
            with self.assertRaises(ValueError):
                MouthSettings(**options)

    def test_accelerated_hours_keep_only_one_frame_and_no_animation_queue(self):
        # The renderer handles an arbitrary elapsed time; transitions allocate no history.
        identities = id(self.engine._pixels), id(self.engine.patterns), id(self.engine.speaking)
        for tick in range(8 * 3600):
            self.now[0] += 1
            if tick % 180 == 0:
                self.engine.set_state('curious')
            self.engine.step()
        self.assertEqual(identities, (id(self.engine._pixels), id(self.engine.patterns), id(self.engine.speaking)))
        self.assertEqual(len(self.engine._pixels), 288)


class MouthProtocolTests(unittest.TestCase):
    def test_invalid_packets_are_rejected_without_arbitrary_commands(self):
        control = MouthControl(clock=lambda: 100)
        good = control.snapshot()
        self.assertEqual(validate_snapshot(good, 100, 1.5)['state'], 'idle')
        for delta in ({'state': 'START'}, {'seq': True}, {'level': float('nan')},
                      {'sent_at': 90}, {'sent_at': 200}, {'level_at': 101}, {'extra': 'command'},
                      {'version': 2}, {'emotion_until': 200}):
            with self.assertRaises(ValueError):
                validate_snapshot({**good, **delta}, 100, 1.5)

    def make_transport(self):
        # Windows test-only loopback fixture; production exposes Unix sockets only.
        listener = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        listener.bind(('127.0.0.1', 0))
        listener.listen(1)
        engine = MouthEngine()
        server = MouthServer(engine, listener=listener)
        self.addCleanup(server.close)
        address = listener.getsockname()
        return engine, server, lambda path, timeout: socket.create_connection(address, timeout)

    def wait_for(self, server, predicate, timeout=2):
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            server.poll()
            if predicate():
                return True
            time.sleep(.01)
        return False

    def test_publisher_coalesces_levels_and_restores_latest_state_after_failure(self):
        engine, server, connect = self.make_transport()
        settings = replace(MouthSettings(), socket_path='test-socket', reconnect_seconds=.1)
        client = MouthClient(settings, connector=connect)
        self.addCleanup(client.close)
        client.start()
        client.set_state('speaking')
        for i in range(1000):
            client.set_level((i % 10) / 10)
        self.assertTrue(self.wait_for(server, lambda: engine.snapshot()['level'] == .9))
        server._disconnect()
        client.set_state('listening')
        self.assertTrue(self.wait_for(server, lambda: engine.snapshot()['state'] == 'listening'))
        client.close()
        self.assertFalse(client.connected)

    def test_disconnected_or_silent_client_returns_to_idle(self):
        engine, server, connect = self.make_transport()
        connection = connect(None, 1)
        self.addCleanup(connection.close)
        control = MouthControl()
        control.set_state('speaking')
        connection.sendall(json.dumps(control.snapshot()).encode() + b'\n')
        self.assertTrue(self.wait_for(server, lambda: engine.snapshot()['state'] == 'speaking'))
        self.assertTrue(self.wait_for(server, lambda: engine.snapshot()['state'] == 'idle', timeout=2))

    def test_oversized_and_out_of_order_packets_do_not_replay_state(self):
        engine, server, connect = self.make_transport()
        connection = connect(None, 1)
        self.addCleanup(connection.close)
        control = MouthControl()
        old = control.snapshot()
        control.set_state('listening')
        connection.sendall(json.dumps(control.snapshot()).encode() + b'\n')
        self.assertTrue(self.wait_for(server, lambda: engine.snapshot()['state'] == 'listening'))
        connection.sendall(json.dumps(old).encode() + b'\n')
        server.poll()
        self.assertEqual(engine.snapshot()['state'], 'listening')
        connection.sendall(b'x' * 2048)
        self.assertTrue(self.wait_for(server, lambda: engine.snapshot()['state'] == 'idle'))

    @unittest.skipUnless(hasattr(socket, 'AF_UNIX'), 'real Unix socket lifecycle requires Linux')
    def test_real_unix_socket_restart_and_protection_of_existing_files(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / 'mouth.sock'
            settings = replace(MouthSettings(), socket_path=str(path), reconnect_seconds=.1)
            engine = MouthEngine(settings)
            server = MouthServer(engine)
            client = MouthClient(settings)
            try:
                client.start()
                client.set_state('listening')
                self.assertTrue(self.wait_for(server, lambda: engine.snapshot()['state'] == 'listening'))
                server.close()
                restored = MouthEngine(settings)
                server = MouthServer(restored)
                client.set_state('thinking')
                self.assertTrue(self.wait_for(server, lambda: restored.snapshot()['state'] == 'thinking'))
            finally:
                client.close()
                server.close()
            path.write_text('KEEP', encoding='utf-8')
            with self.assertRaises(FileExistsError):
                MouthServer(MouthEngine(settings))
            self.assertEqual(path.read_text(), 'KEEP')


class MouthCoreTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        config = replace(load_config(ROOT / 'config/pi-core.json'),
                         memory_path=Path(self.tmp.name) / 'memory.db',
                         mouth=replace(MouthSettings(), enabled=True))
        self.core = BrainCore.from_config(config)
        self.addCleanup(self.core.close)

    def test_optional_mouth_does_not_import_or_require_pygame_in_brain(self):
        self.assertIsInstance(self.core.mouth, MouthClient)
        self.assertIsNone(self.core.mouth._thread)
        self.assertFalse(self.core.health()['mouth']['connected'])
        self.assertEqual(self.core.chat('Bonjour')['source'], 'offline')

    def test_audio_phases_update_both_behavior_and_mouth(self):
        for phase, state in (('preparing', 'thinking'), ('speaking', 'speaking'), ('idle', 'idle')):
            self.core.audio._notify_activity(phase)
            self.assertEqual(self.core.behavior.snapshot()['audio_phase'], phase)
            self.assertEqual(self.core.mouth.snapshot()['state'], state)
        self.core.audio._notify_activity('speaking')
        self.core.audio._notify_level(.7)
        self.assertEqual(self.core.mouth.snapshot()['level'], .7)

    def test_unavailable_renderer_never_blocks_a_conversation(self):
        self.core.mouth._connector = Mock(side_effect=OSError('not installed'))
        self.core.start_mouth()
        self.assertTrue(self.core.chat('Souviens-toi que je teste la bouche')['text'])
        self.assertEqual(len(self.core.memory.facts()), 1)


@unittest.skipUnless(importlib.util.find_spec('pygame'), 'optional pygame not installed')
class MouthRenderingTests(unittest.TestCase):
    def setUp(self):
        os.environ['SDL_VIDEODRIVER'] = 'dummy'
        os.environ['PYGAME_HIDE_SUPPORT_PROMPT'] = '1'
        import pygame
        self.pg = pygame
        pygame.display.init()
        self.addCleanup(pygame.display.quit)

    def test_rotation_moves_asymmetric_led_to_opposite_corner(self):
        from volpe.mouth_render import LedRenderer
        surface = self.pg.display.set_mode((800, 480))
        for rotation in (0, 180):
            settings = replace(MouthSettings(), rotation=rotation)
            renderer = LedRenderer(surface, settings)
            pixels = [0.0] * (settings.rows * settings.columns)
            pixels[0] = 1.0
            renderer.draw(pixels)
            lit = (10, 10) if rotation == 0 else (renderer.grid.get_width() - 10,
                                                renderer.grid.get_height() - 10)
            dark = (renderer.grid.get_width() - lit[0], renderer.grid.get_height() - lit[1])
            self.assertGreater(renderer.grid.get_at(lit).g, 100)
            self.assertEqual(renderer.grid.get_at(dark)[:3], (0, 0, 0))
        for value in (True, 90, -180, '180'):
            with self.assertRaises(ValueError):
                MouthSettings(rotation=value)

    def test_only_cyan_circular_leds_and_black_margins_with_bounded_cache(self):
        from volpe.mouth_render import LedRenderer
        surface = self.pg.display.set_mode((800, 480))
        engine = MouthEngine()
        renderer = LedRenderer(surface, engine.settings)
        renderer.draw(engine.step())
        self.assertEqual(surface.get_at((0, 0))[:3], (0, 0, 0))
        self.assertEqual(surface.get_at((799, 479))[:3], (0, 0, 0))
        self.assertEqual(surface.get_at((400, 10))[:3], (0, 0, 0))
        self.assertLess(renderer.cache_bytes, 2 * 1024 * 1024)
        identities = tuple(id(sprite) for sprite in renderer.sprites)
        for _ in range(200):
            renderer.draw(engine.step())
        self.assertEqual(identities, tuple(id(sprite) for sprite in renderer.sprites))

    def test_headless_demo_exits_cleanly_and_writes_honest_measurements(self):
        from volpe.mouth_app import main
        with tempfile.TemporaryDirectory() as tmp:
            report = Path(tmp) / 'metrics.json'
            self.assertEqual(main(['--config', str(ROOT / 'config/pi-core.json'), '--demo', '--headless',
                                   '--size', '800x480', '--duration', '.2', '--report', str(report)]), 0)
            data = json.loads(report.read_text())
            self.assertTrue(data['headless'])
            self.assertEqual(data['display_driver'], 'dummy')
            self.assertGreater(data['frames'], 0)

    def test_legacy_fullscreen_owner_is_not_stopped_or_overwritten(self):
        from volpe.mouth_app import check_display_owner
        with patch('volpe.mouth_app.sys.platform', 'linux'), patch('volpe.mouth_app.subprocess.run') as run:
            run.return_value.returncode = 0
            self.assertFalse(check_display_owner())
        self.assertEqual(run.call_args.args[0], ['systemctl', 'is-active', '--quiet', 'volpe-face-fb.service'])

    def test_fbdev_native_pixel_copy_releases_surface_lock(self):
        from volpe.mouth_framebuffer import FramebufferInfo, FramebufferOutput
        output = FramebufferOutput.__new__(FramebufferOutput)
        masks = (0xff0000, 0xff00, 0xff, 0xff000000)
        output.info = FramebufferInfo(4, 2, 2, 16, 0, 0, masks)
        output._mapping = bytearray(32)
        output.surface = self.pg.Surface((4, 2), 0, 32, masks)
        output.surface.fill((0x12, 0x34, 0x56))
        output.present()
        self.assertEqual(output._mapping[:3], b'\x56\x34\x12')
        self.assertFalse(output.surface.get_locked())


if __name__ == '__main__':
    unittest.main()
