"""Mechanical maintenance uses only simulated serial and explicit confirmation."""
import json
import tempfile
import threading
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import patch
from urllib.error import HTTPError
from urllib.request import Request,urlopen
from volpe.config import load_config
from volpe.core import BrainCore,BusyError
from volpe.api import CoreServer
from volpe.gaze_settings import GazeSettings
from volpe.eyes import EyesConnectionError
from volpe.servo_maintenance import ServoMaintenanceError
from volpe.voice_session import CapturePreparationError


class ServoTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory();self.addCleanup(self.folder.cleanup)
        self.cfg=replace(load_config(Path(__file__).resolve().parents[1]/'config/pi-core.json'),
            memory_path=Path(self.folder.name)/'memory.sqlite3',eyes_simulation=True,eyes_firmware='0.5',
            gaze=GazeSettings(simulation=False,hardware_authorized=True))
        self.core=BrainCore.from_config(self.cfg);self.core.servos.settle_seconds=0
        self.addCleanup(self.core.close)

    def neutral(self):return self.core.servos.control('neutral',mechanisms_clear=True)

    def test_opening_state_or_unconfirmed_request_never_moves(self):
        self.assertFalse(self.core.companion_state()['servos']['active'])
        with self.assertRaises(ValueError):self.core.servos.control('neutral')
        self.assertIsNone(self.core.eyes._serial)
        self.assertFalse(self.core.servos._marker.exists())

    def test_neutral_holds_calibrated_group_without_tracking_or_raw_channels(self):
        result=self.neutral();core=self.core
        self.assertEqual(result['phase'],'holding');self.assertTrue(result['active'])
        self.assertFalse(result['vertical_enabled'])
        self.assertEqual(result['channels'],[0,1,2,4,5])
        commands=core.eyes._serial.writes
        self.assertIn(b'START\n',commands)
        self.assertEqual(commands[-2:],[b'MODE:INTERACTION\n',b'EXPR:NEUTRAL\n'])
        self.assertFalse(core.gaze.snapshot()['enabled'])
        self.assertEqual(core.gaze.snapshot()['mode'],'MANUAL')
        for function in (lambda:core.chat('Bonjour'),lambda:core.control_companion_gaze(True)):
            with self.assertRaises(BusyError):function()
        with self.assertRaises(CapturePreparationError):core.start_voice_session(continuous=True,attention_confirmed=True)
        with self.assertRaises(ServoMaintenanceError):core.eyes.idle()
        self.assertEqual(commands[-1],b'EXPR:NEUTRAL\n')

    def test_stop_releases_and_exit_never_restarts_autonomous_motion(self):
        self.neutral();commands=self.core.eyes._serial.writes
        self.assertEqual(self.core.servos.control('release')['phase'],'released')
        self.assertTrue(self.core.servos.active)
        self.assertEqual(self.core.eyes.firmware_mode,'STOP')
        count=len(commands)
        self.assertFalse(self.core.servos.control('finish')['active'])
        self.assertEqual(commands[count:],[b'STOP\n'])
        self.assertEqual(self.core.gaze.snapshot()['mode'],'STOP')
        self.assertFalse(self.core.gaze.snapshot()['enabled'])

    def test_restart_keeps_maintenance_latched_and_does_not_start_eyes(self):
        self.neutral()
        other=BrainCore.from_config(replace(self.cfg,eyes_start_on_boot=True))
        try:
            self.assertTrue(other.servos.active)
            self.assertEqual(other.servos.phase,'needs_check')
            self.assertFalse(other.start_eyes())
            self.assertIsNone(other.eyes._serial)
            with self.assertRaises(CapturePreparationError):other.start_voice_session(continuous=True,attention_confirmed=True)
        finally:other.close()

    def test_stop_during_handshake_prevents_late_start_and_neutral(self):
        entered=threading.Event();resume=threading.Event();errors=[]
        original=self.core.eyes.connect
        def connect():entered.set();resume.wait(2);return original()
        def move():
            try:self.neutral()
            except ServoMaintenanceError as error:errors.append(error.code)
        with patch.object(self.core.eyes,'connect',side_effect=connect):
            worker=threading.Thread(target=move);worker.start()
            self.assertTrue(entered.wait(1))
            stopper=threading.Thread(target=self.core.eyes.stop);stopper.start()
            try:self.assertTrue(self.core.servos._cancelled.wait(1))
            finally:resume.set();worker.join(3);stopper.join(3)
        self.assertFalse(worker.is_alive());self.assertFalse(stopper.is_alive())
        self.assertEqual(errors,['maintenance_interrupted'])
        self.assertNotIn(b'START\n',self.core.eyes._serial.writes)
        self.assertNotIn(b'EXPR:NEUTRAL\n',self.core.eyes._serial.writes)
        self.assertEqual(self.core.eyes.firmware_mode,'STOP')

    def test_failure_is_not_retried_and_does_not_unlock_conversations(self):
        with patch.object(self.core.eyes,'neutral',side_effect=EyesConnectionError('lost ACK')) as send:
            with self.assertRaises(ServoMaintenanceError):self.neutral()
            self.assertEqual(send.call_count,1)
        self.assertTrue(self.core.servos.active)
        self.assertEqual(self.core.servos.phase,'error')
        with self.assertRaises(BusyError):self.core.chat('Bonjour')

    def test_stop_precedes_capture_shutdown_and_failure_never_claims_release(self):
        self.neutral()
        def stopped_first():self.assertEqual(self.core.eyes.firmware_mode,'STOP')
        with patch.object(self.core.voice_session,'stop',side_effect=stopped_first):
            self.core.servos.control('release')
        self.neutral()
        with patch.object(self.core.eyes,'stop',side_effect=EyesConnectionError('USB timeout')), \
             patch.object(self.core.audio,'disable_microphone') as disable:
            with self.assertRaises(ServoMaintenanceError) as caught:self.core.servos.control('release')
            self.assertEqual(caught.exception.code,'servo_stop_unconfirmed')
            disable.assert_called_once()
        self.assertEqual(self.core.servos.phase,'error')
        self.assertEqual(self.core.servos.last_error,'servo_stop_unconfirmed')
        self.assertTrue(self.core.servos.active)

    def test_persistence_failure_does_not_send_start(self):
        with patch.object(self.core.servos,'_persist',side_effect=ServoMaintenanceError('maintenance_state_unwritable')):
            with self.assertRaises(ServoMaintenanceError):self.neutral()
        self.assertIsNone(self.core.eyes._serial)
        self.assertTrue(self.core.servos.active)

    def test_api_refuses_raw_pwm_and_missing_confirmation_before_serial(self):
        server=CoreServer(('127.0.0.1',0),self.core)
        thread=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':.01});thread.start()
        base='http://127.0.0.1:'+str(server.server_port)
        try:
            for payload in ({'action':'neutral'},{'action':'neutral','mechanisms_clear':True,'channel':3},
                            {'action':'PWM','pulse':1500},{'action':[]},{}):
                with self.assertRaises(HTTPError) as caught:
                    urlopen(Request(base+'/servos/control',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'}),timeout=3)
                self.assertEqual(caught.exception.code,400);caught.exception.close()
            self.assertIsNone(self.core.eyes._serial)
        finally:server.shutdown();thread.join(3);server.server_close()
