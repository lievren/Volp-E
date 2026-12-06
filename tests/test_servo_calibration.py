"""Calibration uses simulated serial and temporary files only."""
import json,tempfile,unittest
from pathlib import Path
from dataclasses import replace
from unittest.mock import patch
from volpe.config import load_config
from volpe.core import BrainCore,BusyError
from volpe.gaze_settings import GazeSettings
from volpe.servo_maintenance import ServoMaintenanceError

class CalibrationTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory();self.addCleanup(self.folder.cleanup)
        cfg=replace(load_config(Path(__file__).resolve().parents[1]/'config/pi-core.json'),
            memory_path=Path(self.folder.name)/'memory.db',eyes_simulation=True,eyes_firmware='0.7',
            gaze=GazeSettings(travel_profile='v06-expanded',safe_min_us=1100,safe_max_us=2400))
        self.core=BrainCore.from_config(cfg);self.addCleanup(self.core.close)
        self.now=[100.];self.core.clock=lambda:self.now[0]
        self.cal=self.core.calibration

    def begin(self):
        result=self.cal.control({'action':'begin','initial_us':1500,'mechanically_prepared':True})
        self.token=result['session'];return result

    def step(self,delta):
        self.now[0]+=.2
        return self.cal.control({'action':'step','session':self.token,'sequence':self.cal.sequence+1,'delta':delta})

    def mark(self,name):return self.cal.control({'action':'mark','session':self.token,'mark':name})

    def test_read_only_startup_and_strict_confirmation(self):
        self.assertFalse(self.cal.snapshot()['active']);self.assertIsNone(self.core.eyes._serial)
        for payload in ({'action':'begin','initial_us':1500,'mechanically_prepared':False},
                        {'action':'begin','initial_us':True,'mechanically_prepared':True},
                        {'action':'begin','initial_us':1500,'mechanically_prepared':True,'channel':0}):
            with self.assertRaises(ValueError):self.cal.control(payload)
        self.assertIsNone(self.core.eyes._serial)

    def test_begin_only_channel3_no_start_and_blocks_conversations_and_neutral(self):
        self.begin();writes=self.core.eyes._serial.writes
        self.assertIn(b'STOP\n',writes);self.assertIn(b'CAL3:BEGIN:1500\n',writes)
        self.assertNotIn(b'START\n',writes)
        with self.assertRaises(BusyError):self.core.chat('bonjour')
        with self.assertRaises(ServoMaintenanceError):self.core.servos.control('neutral',mechanisms_clear=True)
        self.assertFalse(self.core.gaze.snapshot()['enabled'])
        self.assertNotIn('session',self.cal.snapshot())

    def test_single_steps_no_replay_or_other_channels(self):
        self.begin();self.step(5)
        count=len(self.core.eyes._serial.writes)
        for payload in ({'action':'step','session':self.token,'sequence':1,'delta':5},
                        {'action':'step','session':'x'*32,'sequence':2,'delta':5},
                        {'action':'step','session':self.token,'sequence':2,'delta':100}):
            with self.assertRaises((ValueError,ServoMaintenanceError)):self.cal.control(payload)
        self.assertEqual(len(self.core.eyes._serial.writes),count)
        self.assertEqual(self.cal.position,1505)

    def test_expiration_and_stop_invalidate_session_without_rearming(self):
        self.begin();self.now[0]+=1.9
        with self.assertRaises(ServoMaintenanceError):self.step(1)
        self.cal.control({'action':'stop'})
        self.assertFalse(self.cal.snapshot()['active']);self.assertEqual(self.core.eyes.firmware_mode,'STOP')
        self.assertTrue(self.core.servos.active)
        self.assertFalse(self.core.gaze.snapshot()['enabled'])

    def test_global_stop_cancellation_prevents_following_step(self):
        self.begin();self.core.servos.cancel()
        with self.assertRaises(ServoMaintenanceError):self.step(1)
        self.assertFalse(self.cal.snapshot()['active'])

    def test_recorded_marks_are_saved_atomically_without_enabling_motion(self):
        self.begin();self.mark('minimum_us');self.step(10);self.mark('centre_us');self.step(10);self.mark('maximum_us')
        self.cal.control({'action':'save','session':self.token,'confirmed':True})
        saved=json.loads(self.cal.path.read_text())
        self.assertEqual((saved['minimum_us'],saved['centre_us'],saved['maximum_us']),(1500,1510,1520))
        self.assertFalse(saved['normal_motion_enabled'])
        self.cal.control({'action':'stop'})
        self.assertEqual(self.cal.snapshot()['saved'],saved)
        self.assertFalse(list(self.cal.path.parent.glob('*.tmp-*')))

    def test_bad_marks_and_uncertain_ack_cannot_be_saved_or_replayed(self):
        self.begin();self.mark('minimum_us');self.mark('centre_us');self.mark('maximum_us')
        with self.assertRaises(ServoMaintenanceError):self.cal.control({'action':'save','session':self.token,'confirmed':True})
        from volpe.eyes import EyesTimeoutError
        with patch.object(self.core.eyes,'send_calibration_intent',side_effect=EyesTimeoutError('fake')) as send:
            with self.assertRaises(ServoMaintenanceError):self.step(1)
            self.assertEqual(send.call_count,1)
        self.assertIsNone(self.cal.session);self.assertFalse(self.cal.path.exists())
        self.assertEqual(self.core.eyes.firmware_mode,'STOP')

    def test_old_firmware_is_read_only_and_saved_values_do_not_start_output(self):
        self.core.eyes.firmware_version='0.6'
        self.assertFalse(self.cal.snapshot()['supported'])
        with self.assertRaises(ServoMaintenanceError):self.begin()
        self.assertIsNone(self.core.eyes._serial)

    def test_fifty_uses_five_bounded_steps_and_one_sequence(self):
        self.begin();self.step(50)
        commands=self.core.eyes._serial.writes
        self.assertEqual([c for c in commands if c.startswith(b'CAL3:SET:')],
            [b'CAL3:SET:1510\n',b'CAL3:SET:1520\n',b'CAL3:SET:1530\n',b'CAL3:SET:1540\n',b'CAL3:SET:1550\n'])
        self.assertEqual(self.cal.sequence,1)
        self.step(-50);self.assertEqual(self.cal.position,1500)

    def test_fifty_preflights_bounds_and_stop_interrupts_between_substeps(self):
        self.cal.control({'action':'begin','initial_us':2480,'mechanically_prepared':True});self.token=self.cal.session
        count=len(self.core.eyes._serial.writes)
        with self.assertRaises(ValueError):self.step(50)
        self.assertEqual(len(self.core.eyes._serial.writes),count)
        original=self.core.eyes.send_calibration_intent
        def cancel_after_first(command):
            result=original(command)
            if command.startswith('CAL3:SET:'):self.core.servos.cancel()
            return result
        with patch.object(self.core.eyes,'send_calibration_intent',side_effect=cancel_after_first):
            with self.assertRaises(ServoMaintenanceError):self.step(-50)
        self.assertEqual(sum(c.startswith(b'CAL3:SET:') for c in self.core.eyes._serial.writes),1)
        self.assertFalse(self.cal.snapshot()['active'])

    def test_draft_survives_stop_new_session_and_manager_restart(self):
        self.begin();self.mark('centre_us');self.step(10);self.mark('maximum_us')
        self.cal.control({'action':'stop'});self.begin()
        self.assertEqual(self.cal.marks,{'centre_us':1500,'maximum_us':1510})
        from volpe.servo_calibration import ServoCalibration
        other=ServoCalibration(self.core)
        self.assertFalse(other.snapshot()['active']);self.assertIsNone(other.position)
        self.assertEqual(other.marks,self.cal.marks)
        self.cal.control({'action':'stop'});self.cal.control({'action':'clear_marks','confirmed':True})
        self.assertEqual(ServoCalibration(self.core).marks,{})

    def test_v08_long_session_and_v07_limit_remain_firmware_matched(self):
        self.core.eyes.firmware_version='0.8';self.core.eyes.commands=__import__('volpe.eyes',fromlist=['command_table']).command_table('0.8')
        self.begin()
        for _ in range(1200):
            self.now[0]+=1
            self.cal.control({'action':'keep','session':self.token})
        self.assertTrue(self.cal.snapshot()['active']);self.assertEqual(self.cal.snapshot()['session_max_seconds'],1800)
        self.now[0]=self.cal.started+1799
        with self.assertRaises(ServoMaintenanceError):self.cal.control({'action':'keep','session':self.token})

    def test_lease_is_measured_before_serial_ack(self):
        self.begin();sent=self.now[0]
        original=self.core.eyes.send_calibration_intent
        def slow(command):
            result=original(command);self.now[0]+=.4;return result
        with patch.object(self.core.eyes,'send_calibration_intent',side_effect=slow):
            self.cal.control({'action':'keep','session':self.token})
        self.assertAlmostEqual(self.cal.until,sent+1.8)
