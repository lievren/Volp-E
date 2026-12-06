"""Expanded travel is opt-in, paired with matching firmware, never physical IO."""
import unittest
from dataclasses import replace
from pathlib import Path
from tests import test_eyes_firmware_v05 as old
from volpe.gaze_settings import GazeSettings,position_to_us
from volpe.config import Config
from volpe.eyes import EyesController,EyesConnectionError,EyesProtocolError,SimulatedSerial

class ExpandedFirmwareTests(old.FirmwareTests):
    sketch='firmware/volpe_eyes_v06/volpe_eyes_v06.ino'
    pwm_stub=old.PWM.replace('us>=1300&&us<=2200','us>=1100&&us<=2400')

class ExpandedProfileTests(unittest.TestCase):
    def settings(self):
        return GazeSettings(travel_profile='v06-expanded',safe_min_us=1100,safe_max_us=2400)

    def test_exact_candidate_diff_preserves_lids_centre_and_channel_exclusion(self):
        before=(old.ROOT/'firmware/volpe_eyes_v05/volpe_eyes_v05.ino').read_text()
        expected=before.replace('VOLP-E EYES V0.5','VOLP-E EYES V0.6').replace('1300, 1660, 1320, 810, 1620','1100, 1660, 1320, 810, 1620').replace('2200, 2210, 1760, 1240, 2420','2400, 2210, 1760, 1240, 2420')
        self.assertEqual(expected,(old.ROOT/ExpandedFirmwareTests.sketch).read_text())

    def test_asymmetric_conversion_and_old_defaults(self):
        self.assertEqual([position_to_us(x,self.settings()) for x in (0,.25,.5,.75,1)],[1100,1390,1680,2040,2400])
        self.assertEqual(position_to_us(0),1300)
        for i in range(1001):self.assertTrue(1100<=position_to_us(i/1000,self.settings())<=2400)
        with self.assertRaises(ValueError):replace(self.settings(),safe_min_us=1099)
        with self.assertRaises(ValueError):replace(GazeSettings(),safe_min_us=1100)

    def test_config_rejects_mismatched_firmware_and_travel(self):
        args={'memory_path':Path('unused.db'),'phrases_path':Path('unused.json')}
        with self.assertRaises(ValueError):Config(**args,gaze=self.settings(),eyes_firmware='0.5')
        with self.assertRaises(ValueError):Config(**args,eyes_firmware='0.6')
        Config(**args,eyes_firmware='0.6',gaze=self.settings())

    def test_protocol_and_stop_latch(self):
        eyes=EyesController(simulate=True,firmware_version='0.6');self.addCleanup(eyes.close)
        eyes.connect();self.assertEqual(eyes.firmware_mode,'STOP')
        self.assertTrue(eyes._firmware_verified)
        with self.assertRaises(EyesConnectionError):eyes.send_tracking_intent('GAZE:X:500',lambda:True)
        self.assertIn('STOP',str(eyes.get_status()))
        eyes.start()
        eyes.send_tracking_intent('CAPS',lambda:True)
        eyes.send_tracking_intent('MODE:TRACKING',lambda:True)
        self.assertIn('1000',eyes.send_tracking_intent('GAZE:X:1000',lambda:True).raw)
        eyes.stop()
        with self.assertRaises(EyesConnectionError):eyes.send_tracking_intent('GAZE:X:0',lambda:True)

    def test_old_boot_banner_is_rejected_before_motion(self):
        wire=SimulatedSerial('0.5')
        eyes=EyesController('/dev/fake',firmware_version='0.6',factory=lambda *_:wire,
                            boot_delay=0,sleep=lambda _:None,connect_attempts=1)
        self.addCleanup(eyes.close)
        with self.assertRaises((EyesProtocolError,EyesConnectionError)):eyes.connect()
