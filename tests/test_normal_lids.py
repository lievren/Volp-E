"""V0.13 works through the existing application/Core intentions, without hardware."""
import tempfile,unittest
from dataclasses import replace
from pathlib import Path
from volpe.config import load_config
from volpe.core import BrainCore
from volpe.eyes import EyesProtocolError

class NormalLidTests(unittest.TestCase):
    def test_app_controls_resume_maintenance_gaze_stop_and_voice_readiness(self):
        cfg=load_config(Path(__file__).resolve().parents[1]/'config/pi-core.json')
        with tempfile.TemporaryDirectory() as folder:
            gaze=replace(cfg.gaze,travel_profile='v06-expanded',safe_min_us=1100,safe_max_us=2400,
                         vertical_enabled=True,hardware_authorized=True,simulation=False)
            core=BrainCore.from_config(replace(cfg,memory_path=Path(folder)/'memory.sqlite3',
                 eyes_simulation=True,eyes_firmware='0.13',gaze=gaze))
            try:
                core.servos.settle_seconds=0
                self.assertTrue(core.gaze._hardware_compatible())
                core.servos.control('neutral',mechanisms_clear=True)
                self.assertEqual(core.eyes.firmware_mode,'INTERACTION')
                core.servos.control('finish')
                self.assertFalse(core.companion_state()['servos']['active'])
                core.control_companion_gaze(True)
                self.assertTrue(core.gaze.snapshot()['enabled'])
                core.control_companion_gaze(False)
                self.assertEqual(core.eyes.happy(),'OK:EXPR')
                core.eyes.idle()
                self.assertEqual(core.eyes.firmware_mode,'IDLE')
                self.assertEqual(core.eyes.stop(),'OK:STOP')
                self.assertFalse(core.audio.listening_status()['microphone_enabled'])
                with self.assertRaises(EyesProtocolError):core.eyes.send_lid_calibration_intent('LIDCAL:BEGIN')
            finally:core.close()
