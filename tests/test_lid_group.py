"""Proposed four-lid protocol, no real serial or motion."""
import tempfile,unittest
from pathlib import Path
from dataclasses import replace
from volpe.eyes import EyesController,EyesProtocolError,EyesConnectionError,EyesFirmwareError


class LidGroupTests(unittest.TestCase):
    def test_v012_250_extension_returns_to_rest_within_watchdog(self):
        from volpe.lid_diagnostic import run
        eyes=EyesController(simulate=True,firmware_version='0.12');self.addCleanup(eyes.close)
        now=[0.]
        def sleep(value):now[0]+=value
        result=run(eyes,250,clock=lambda:now[0],sleep=sleep)
        self.assertEqual(result['extra_opening_us'],250)
        self.assertLess(now[0],24)
        self.assertIn(b'LIDCAL:OPEN:250\n',eyes._serial.writes)
        self.assertEqual(eyes._serial.writes[-2:], [b'LIDCAL:KEEP\n',b'STOP\n'])
        self.assertEqual(eyes.firmware_mode,'STOP')

    def test_larger_extension_requires_new_profile_before_io(self):
        from volpe.lid_diagnostic import run
        for version,extra in (('0.11',101),('0.11',250),('0.12',251)):
            eyes=EyesController(simulate=True,firmware_version=version)
            with self.assertRaises(ValueError):run(eyes,extra)
            with self.assertRaises(EyesProtocolError):eyes.send_lid_calibration_intent('LIDCAL:OPEN:'+str(extra))
            self.assertIsNone(eyes._serial)

    def test_new_capability_rejects_old_acknowledgement(self):
        from volpe.eyes import SimulatedSerial
        eyes=EyesController(simulate=True,firmware_version='0.12');self.addCleanup(eyes.close)
        eyes.connect()
        eyes._serial.firmware_version='0.11'
        with self.assertRaises(EyesProtocolError):eyes.send_lid_calibration_intent('LIDCAL:CAPS')
        self.assertFalse(eyes._lid_cal_verified)

    def test_normal_core_v011_keeps_vertical_neutral_and_cal3_contracts(self):
        from volpe.config import load_config
        from volpe.core import BrainCore
        cfg=load_config(Path(__file__).resolve().parents[1]/'config/pi-core.json')
        with tempfile.TemporaryDirectory() as folder:
            gaze=replace(cfg.gaze,travel_profile='v06-expanded',safe_min_us=1100,safe_max_us=2400,vertical_enabled=True)
            core=BrainCore.from_config(replace(cfg,memory_path=Path(folder)/'memory.sqlite3',eyes_simulation=True,eyes_firmware='0.11',gaze=gaze))
            try:
                self.assertEqual(core.servos.snapshot()['channels'],[0,1,2,3,4,5])
                self.assertTrue(core.calibration.snapshot()['normal_motion_enabled'])
                self.assertTrue(core.gaze._hardware_compatible())
            finally:core.close()
    def test_diagnostic_is_temporary_and_always_stops(self):
        from volpe.lid_diagnostic import run
        eyes=EyesController(simulate=True,firmware_version='0.11');self.addCleanup(eyes.close)
        now=[0.]
        def sleep(value):now[0]+=value
        result=run(eyes,100,clock=lambda:now[0],sleep=sleep)
        self.assertFalse(result['normal_limits_saved']);self.assertEqual(eyes.firmware_mode,'STOP')
        commands=eyes._serial.writes
        self.assertNotIn(b'START\n',commands);self.assertIn(b'LIDCAL:OPEN:100\n',commands)
        self.assertEqual(commands[-1],b'STOP\n')

    def test_diagnostic_interrupt_stops_without_replaying_motion(self):
        from volpe.lid_diagnostic import run
        eyes=EyesController(simulate=True,firmware_version='0.11');self.addCleanup(eyes.close)
        def interrupt(_):raise KeyboardInterrupt()
        with self.assertRaises(KeyboardInterrupt):run(eyes,sleep=interrupt)
        self.assertEqual(eyes.firmware_mode,'STOP');self.assertEqual(eyes._serial.writes[-1],b'STOP\n')

    def test_old_profile_and_invalid_commands_rejected_without_opening(self):
        old=EyesController(simulate=True,firmware_version='0.10')
        with self.assertRaises(EyesProtocolError):old.send_lid_calibration_intent('LIDCAL:BEGIN')
        self.assertIsNone(old._serial)
        eyes=EyesController(simulate=True,firmware_version='0.11');self.addCleanup(eyes.close)
        for command in ('LIDCAL:OPEN:101','LIDCAL:OPEN:-1','LIDCAL:OPEN:01','LIDCAL:SET:4:700',None,[]):
            with self.assertRaises(EyesProtocolError):eyes.send_lid_calibration_intent(command)
        self.assertIsNone(eyes._serial)

    def test_capability_mode_steps_and_stop(self):
        eyes=EyesController(simulate=True,firmware_version='0.11');self.addCleanup(eyes.close)
        with self.assertRaises(EyesConnectionError):eyes.send_lid_calibration_intent('LIDCAL:BEGIN')
        eyes.connect()
        with self.assertRaises(EyesProtocolError):eyes.send_lid_calibration_intent('LIDCAL:BEGIN')
        self.assertEqual(eyes.send_lid_calibration_intent('LIDCAL:CAPS').raw,'OK:LIDCAL:BOUNDED_100_V1')
        eyes.send_lid_calibration_intent('LIDCAL:BEGIN')
        self.assertEqual(eyes.get_status(),'STATUS:CALIBRATION')
        with self.assertRaises(EyesFirmwareError):eyes.start()
        with self.assertRaises(EyesFirmwareError):eyes.send_lid_calibration_intent('LIDCAL:OPEN:100')
        for n in range(0,101,10):eyes.send_lid_calibration_intent('LIDCAL:OPEN:'+str(n))
        eyes.send_lid_calibration_intent('LIDCAL:REST');eyes.send_lid_calibration_intent('LIDCAL:KEEP')
        self.assertEqual(eyes.stop(),'OK:STOP')
        self.assertEqual(eyes.get_status(),'STATUS:STOP')
