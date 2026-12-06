"""Same real-source safety harness with a thirty-minute hard session limit."""
import unittest
from tests import test_eyes_firmware_v07 as previous
from tests.test_eyes_firmware_v05 import ROOT

class FirmwareV08Tests(previous.CalibrationFirmwareTests):
    sketch='firmware/volpe_eyes_v08/volpe_eyes_v08.ino'
    harness=previous.HARNESS.replace('i<599','i<1799')

class SourceChangeTests(unittest.TestCase):
    def test_only_banner_and_hard_duration_changed(self):
        old=(ROOT/'firmware/volpe_eyes_v07/volpe_eyes_v07.ino').read_text()
        expected=old.replace('VOLP-E EYES V0.7','VOLP-E EYES V0.8').replace('calibrationStart >= 600000UL','calibrationStart >= 1800000UL')
        self.assertEqual(expected,(ROOT/FirmwareV08Tests.sketch).read_text())
