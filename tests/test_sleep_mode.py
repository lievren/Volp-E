"""Sleep latch, cancellation and restart safety, with simulated serial only."""
import json,tempfile,threading,time,unittest
from pathlib import Path
from dataclasses import replace
from unittest.mock import patch
from volpe.config import load_config
from volpe.core import BrainCore
from volpe.eyes import EyesFirmwareError,EyesTimeoutError
from volpe.servo_maintenance import ServoMaintenanceError
from volpe.voice_session import CapturePreparationError


class SleepTests(unittest.TestCase):
    def setUp(self):
        self.folder=tempfile.TemporaryDirectory();self.addCleanup(self.folder.cleanup)
        cfg=load_config(Path(__file__).resolve().parents[1]/'config/pi-core.json')
        self.cfg=replace(cfg,memory_path=Path(self.folder.name)/'memory.sqlite3',eyes_simulation=True,
            eyes_firmware='0.14',eyes_start_on_boot=True,
            gaze=replace(cfg.gaze,travel_profile='v06-expanded',safe_min_us=1100,safe_max_us=2400,
                         vertical_enabled=True,enabled=True,simulation=False,hardware_authorized=True))
        self.core=BrainCore.from_config(self.cfg);self.addCleanup(self.core.close)
        self.core.sleep_mode.settle_seconds=0;self.core.gaze.start=lambda:None

    def test_sleep_blocks_every_normal_source_and_wake_restores_tracking_without_microphone(self):
        c=self.core;c.eyes.start()
        self.assertEqual(c.sleep_mode.control('sleep')['phase'],'sleeping')
        self.assertEqual(c.eyes.firmware_mode,'SLEEP');self.assertFalse(c.gaze.snapshot()['enabled'])
        for f in (lambda:c.chat('bonjour'),lambda:c.control_companion_gaze(True),
                  lambda:c.eyes.happy(),lambda:c.eyes.start(),
                  lambda:c.servos.control('neutral',mechanisms_clear=True),lambda:c.set_initiatives(True)):
            with self.assertRaises(ServoMaintenanceError):f()
        with self.assertRaises(CapturePreparationError):c.start_voice_session(continuous=True,attention_confirmed=True)
        self.assertEqual(c.eyes.get_status(),'STATUS:SLEEP')
        before=len(c.eyes._serial.writes)
        with self.assertRaises(ServoMaintenanceError):c.eyes.send_tracking_intent('MODE:TRACKING',lambda:True)
        self.assertEqual(len(c.eyes._serial.writes),before)
        self.assertEqual(c.eyes.firmware_mode,'SLEEP')
        self.assertFalse(c.start_eyes())
        self.assertEqual(c.sleep_mode.control('wake')['phase'],'awake')
        self.assertTrue(c.gaze.snapshot()['enabled']);self.assertFalse(c.audio.listening_status()['microphone_enabled'])
        self.assertFalse(c.behavior.snapshot()['initiatives_enabled'])

    def test_tracking_ownership_dropped_without_serial_during_sleep(self):
        c = self.core
        c.eyes.start()
        c.gaze._owns = c.gaze._caps = c.gaze._listening_hold = True
        c.sleep_mode.control('sleep')
        before = len(c.eyes._serial.writes)
        with patch.object(c.eyes, 'send_tracking_intent') as send:
            for _ in range(10):
                c.gaze.tick()
            send.assert_not_called()
        self.assertFalse(c.gaze._owns or c.gaze._caps or c.gaze._listening_hold)
        self.assertEqual(c.gaze.snapshot()['output_errors'], 0)
        self.assertEqual(len(c.eyes._serial.writes), before)
        c.sleep_mode.control('wake')
        self.assertFalse(c.gaze.motion_reserved())
        self.assertTrue(c.gaze.snapshot()['enabled'])

    def test_reservation_while_waiting_for_serial_invalidates_intent(self):
        c = self.core
        c.eyes.start()
        c.gaze._resource_guard = lambda _: True
        c.gaze._owns = c.gaze._caps = True
        c.gaze.control(enabled=False, mode='MANUAL')
        with patch.object(c.gaze, 'motion_reserved', side_effect=[False, True]) as reserved:
            before = len(c.eyes._serial.writes)
            c.gaze.tick()
            self.assertEqual(reserved.call_count, 2)
            self.assertEqual(len(c.eyes._serial.writes), before)
            self.assertEqual(c.gaze.snapshot()['output_errors'], 0)

    def test_restart_preserves_latch_without_opening_or_starting_arduino(self):
        self.core.sleep_mode.control('sleep')
        other=BrainCore.from_config(self.cfg)
        try:
            other.sleep_mode.settle_seconds=0;other.gaze.start=lambda:None
            self.assertEqual(other.sleep_mode.snapshot()['phase'],'latched')
            self.assertFalse(other.start_eyes());self.assertIsNone(other.eyes._serial)
            self.assertFalse(other.gaze.snapshot()['enabled'])
            other.sleep_mode.control('wake')
            self.assertFalse(other.sleep_mode.active)
            self.assertEqual(other.eyes.firmware_mode,'IDLE')
        finally:other.close()

    def test_idle_before_sleep_does_not_enable_tracking_on_wake(self):
        self.core.gaze.control(enabled=False)
        self.core.sleep_mode.control('sleep');self.core.sleep_mode.control('wake')
        self.assertFalse(self.core.gaze.snapshot()['enabled'])

    def test_old_firmware_is_refused_before_hardware_or_persistence(self):
        other=BrainCore.from_config(replace(self.cfg,eyes_firmware='0.13'))
        try:
            with self.assertRaises(ServoMaintenanceError) as e:other.sleep_mode.control('sleep')
            self.assertEqual(e.exception.code,'sleep_firmware_required')
            self.assertIsNone(other.eyes._serial);self.assertFalse(other.sleep_mode.path.exists())
        finally:other.close()

    def test_corrupt_state_blocks_boot_until_explicit_wake(self):
        self.core.sleep_mode.path.write_text('{broken')
        other=BrainCore.from_config(self.cfg)
        try:
            self.assertTrue(other.sleep_mode.active);self.assertFalse(other.start_eyes())
            other.gaze.start=lambda:None;other.sleep_mode.control('wake')
            self.assertFalse(json.loads(other.sleep_mode.path.read_text())['active'])
        finally:other.close()

    def test_stop_during_closing_prevents_late_wake_or_restart(self):
        c=self.core;c.sleep_mode.settle_seconds=5;errors=[]
        def sleep():
            try:c.sleep_mode.control('sleep')
            except ServoMaintenanceError as e:errors.append(e.code)
        thread=threading.Thread(target=sleep);thread.start()
        deadline=time.monotonic()+3
        while c.eyes.firmware_mode!='SLEEP' and time.monotonic()<deadline:time.sleep(.01)
        self.assertEqual(c.eyes.firmware_mode,'SLEEP')
        c.eyes.stop();thread.join(3);self.assertFalse(thread.is_alive())
        self.assertIn('sleep_interrupted',errors);self.assertTrue(c.sleep_mode.active)
        self.assertEqual(c.eyes.firmware_mode,'STOP');self.assertEqual(c.eyes._serial.writes[-1],b'STOP\n')

    def test_lost_ack_latches_sleep_without_replaying_closure(self):
        c=self.core;c.eyes.start();command=c.eyes.command
        def send(value):
            if value=='MODE:SLEEP':raise EyesTimeoutError('missing acknowledgement')
            return command(value)
        with patch.object(c.eyes,'command',side_effect=send):
            with self.assertRaises(ServoMaintenanceError) as e:c.sleep_mode.control('sleep')
        self.assertEqual(e.exception.code,'sleep_unconfirmed');self.assertTrue(c.sleep_mode.active)
        self.assertEqual(c.eyes.firmware_mode,'STOP')
        self.assertTrue(json.loads(c.sleep_mode.path.read_text())['active'])

    def test_firmware_simulation_refuses_blink_and_start_while_asleep(self):
        # Standalone firmware simulator, without Core's additional policy guard.
        from volpe.eyes import EyesController
        eyes=EyesController(simulate=True,firmware_version='0.14');self.addCleanup(eyes.close)
        eyes.start();eyes.command('MODE:SLEEP')
        for c in ('START','MODE:IDLE','BLINK','EXPR:HAPPY'):
            with self.assertRaises(EyesFirmwareError):eyes.command(c)
        eyes.command('MODE:WAKE');self.assertEqual(eyes.firmware_mode,'IDLE')

    def test_http_sleep_wake_and_strict_payloads(self):
        from volpe.api import CoreServer
        from urllib.request import Request,urlopen
        from urllib.error import HTTPError
        server=CoreServer(('127.0.0.1',0),self.core)
        thread=threading.Thread(target=server.serve_forever,kwargs={'poll_interval':.01});thread.start()
        base='http://127.0.0.1:'+str(server.server_port)
        def post(payload):return urlopen(Request(base+'/sleep/control',data=json.dumps(payload).encode(),headers={'Content-Type':'application/json'}),timeout=3)
        try:
            for payload in ({},{'action':[]},{'action':'sleep','pwm':1000},{'action':'blink'}):
                with self.assertRaises(HTTPError) as e:post(payload)
                self.assertEqual(e.exception.code,400);e.exception.close()
            self.assertIsNone(self.core.eyes._serial)
            for action,active in (('sleep',True),('wake',False)):
                with post({'action':action}) as r:self.assertEqual(json.load(r)['active'],active)
                with urlopen(base+'/conversation/state') as r:self.assertEqual(json.load(r)['sleep']['active'],active)
        finally:server.shutdown();thread.join(3);server.server_close()

    def test_stop_during_wake_handshake_prevents_start_after_stop(self):
        c=self.core;c.sleep_mode.control('sleep')
        entered=threading.Event();resume=threading.Event();errors=[];connect=c.eyes.connect
        def waiting():entered.set();resume.wait(3);return connect()
        def wake():
            try:c.sleep_mode.control('wake')
            except ServoMaintenanceError as e:errors.append(e.code)
        with patch.object(c.eyes,'connect',side_effect=waiting):
            thread=threading.Thread(target=wake);thread.start();self.assertTrue(entered.wait(2))
            c.eyes.stop();count=len(c.eyes._serial.writes);resume.set();thread.join(3)
        self.assertFalse(thread.is_alive());self.assertIn('sleep_interrupted',errors)
        self.assertTrue(c.sleep_mode.active);self.assertEqual(c.eyes.firmware_mode,'STOP')
        self.assertNotIn(b'START\n',c.eyes._serial.writes[count:])
        self.assertNotIn(b'MODE:WAKE\n',c.eyes._serial.writes[count:])

    def test_wake_storage_failure_stops_idle_and_retains_sleep_latch(self):
        c=self.core;c.sleep_mode.control('sleep');persist=c.sleep_mode._persist
        def failing(active):
            if not active:raise ServoMaintenanceError('sleep_state_unwritable')
            return persist(active)
        with patch.object(c.sleep_mode,'_persist',side_effect=failing):
            with self.assertRaises(ServoMaintenanceError):c.sleep_mode.control('wake')
        self.assertTrue(c.sleep_mode.active);self.assertEqual(c.eyes.firmware_mode,'STOP')
