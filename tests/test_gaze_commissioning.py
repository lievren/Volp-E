"""Larger ranges remain simulated until each mechanical stage is approved."""
import unittest
import tempfile
from pathlib import Path
from unittest.mock import patch
from dataclasses import replace
from volpe.config import load_config
from volpe.core import BrainCore
from volpe.gaze_runtime import GazeRuntime
from volpe.gaze_settings import GazeSettings, position_to_us
from volpe.gaze_diagnostic import NoHardware, person


class RangeTests(unittest.TestCase):
    def test_explicit_enable_after_boot_connects_and_starts_but_polling_does_not(self):
        with tempfile.TemporaryDirectory() as folder:
            cfg = replace(load_config(Path(__file__).resolve().parents[1]/'config/pi-core.json'),
                memory_path=Path(folder)/'db', eyes_simulation=True, eyes_firmware='0.5',
                gaze=GazeSettings(simulation=False,hardware_authorized=True))
            core = BrainCore.from_config(cfg)
            try:
                self.assertIsNone(core.eyes.firmware_mode)
                core.companion_state()
                self.assertIsNone(core.eyes._serial)
                with patch.object(core.gaze,'start'):
                    core.control_companion_gaze(True)
                self.assertIn(b'START\n',core.eyes._serial.writes)
                self.assertTrue(core.gaze.tracker.enabled)
            finally:core.close()

    def test_range_cannot_exceed_approved_config_and_zero_vertical(self):
        engine = GazeRuntime(NoHardware(),GazeSettings(horizontal_range_fraction=.25))
        try:
            for value in (.251,1,True,float('nan')):
                with self.assertRaises(ValueError):engine.control(range_fraction=value)
            engine.control(range_fraction=.1)
            self.assertEqual(engine.snapshot()['horizontal_range_fraction'],.1)
            self.assertFalse(engine.snapshot()['vertical_actuation'])
        finally:engine.close()

    def test_reduced_to_full_simulation_preserves_bounds_and_speed(self):
        for fraction in (.1,.25,.5,1):
            now = [0.]
            cfg = GazeSettings(enabled=True,horizontal_range_fraction=fraction,max_speed=.12,command_hz=5)
            engine = GazeRuntime(NoHardware(),cfg,clock=lambda:now[0],resource_guard=lambda _:True)
            last = .5
            try:
                for seq in range(1200):
                    now[0] = seq*.05
                    x = 0.01 if seq<600 else .99
                    engine.observe({'version':1,'stream_id':'test','seq':seq,'captured_at':now[0], 'detections':[person(x,'A')]})
                    engine.tick()
                    state = engine.snapshot()
                    self.assertLessEqual(abs(state['position']-last),.12*.05+1e-8)
                    self.assertGreaterEqual(state['position'],.5-.5*fraction)
                    self.assertLessEqual(state['position'],.5+.5*fraction)
                    self.assertTrue(1300<=position_to_us(state['position'],cfg)<=2200)
                    self.assertEqual(state['physical_commands_sent'],0)
                    last = state['position']
            finally:engine.close()
