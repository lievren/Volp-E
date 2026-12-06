"""Tracking and arbitration without PWM, cameras, serial devices or model loads."""
import json
import math
import tempfile
import threading
import time
import unittest
from dataclasses import replace
from pathlib import Path
from unittest.mock import Mock, patch

from volpe.gaze import GazeTracker
from volpe.gaze_models import Detection
from volpe.gaze_settings import GazeSettings, position_to_us
from volpe.gaze_runtime import GazeRuntime
from volpe.gaze_diagnostic import NoHardware, person, simulate
from volpe.eyes import EyesController, EyesProtocolError


def packet(at, detections, seq=None, stream='test'):
    return {'version': 1, 'seq': round(at*1000)+1 if seq is None else seq,
            'stream_id': stream, 'captured_at': at, 'detections': detections}


class TrackerTests(unittest.TestCase):
    def setUp(self):
        self.now = [0.0]
        self.settings = GazeSettings(enabled=True)
        self.tracker = GazeTracker(self.settings, clock=lambda: self.now[0])

    def feed(self, at, detections):
        self.now[0] = at
        self.tracker.observe(packet(at, detections))
        return self.tracker.step()

    def lock(self, x=.8, name='A'):
        for t in (0, .16, .32, .48):
            self.feed(t, [person(x, name)])
        self.assertIsNotNone(self.tracker.target)

    def test_asymmetric_conversion_preserves_firmware_margin(self):
        self.assertEqual([position_to_us(x) for x in (0, .25, .5, .75, 1)], [1300, 1490, 1680, 1940, 2200])
        for value in (-.01, 1.01, True, float('nan'), float('inf')):
            with self.assertRaises(ValueError):
                position_to_us(value)
        with self.assertRaises(ValueError):
            replace(self.settings, safe_min_us=1200)
        with self.assertRaises(ValueError):
            replace(self.settings, command_hz=11)

    def test_commissioning_range_reduces_excursion_without_changing_calibration(self):
        self.settings = replace(self.settings, horizontal_range_fraction=.1)
        self.tracker = GazeTracker(self.settings, clock=lambda:self.now[0])
        self.lock(.8)
        for i in range(1,50):
            intent = self.feed(.48+i*.16,[person(.8,'A')])
            self.assertTrue(.45 <= self.tracker.position <= .55)
            if intent:
                self.assertTrue(450 <= int(intent['command'][7:]) <= 550)
        self.assertAlmostEqual(self.tracker.target.x,.8)
        self.assertLess(self.tracker.position,.55)
        self.assertGreater(self.tracker.position,.52)
        self.assertEqual(position_to_us(0,self.settings),1300)
        for value in (0,.09,1.01,True,float('nan')):
            with self.assertRaises(ValueError):
                replace(self.settings,horizontal_range_fraction=value)

    def test_confirmation_and_centre_selection_not_bbox_area(self):
        values = [person(.5, 'central', width=.1, score=.85), person(.2, 'large', width=.4, score=.99)]
        self.feed(0, values)
        self.feed(.16, values)
        self.assertIsNone(self.tracker.target)
        self.feed(.32, values)
        self.assertEqual(self.tracker.target.track_id, 'central')

    def test_keep_existing_target_despite_more_central_person(self):
        self.lock(.8)
        for i in range(1, 20):
            self.feed(.48+i*.16, [person(.8, 'A'), person(.5, 'B', score=.99)])
        self.assertEqual(self.tracker.target.track_id, 'A')

    def test_switch_after_missing_hold_and_confirmation(self):
        self.lock(.75)
        for t in (.64, .80, .96, 1.12):
            self.feed(t, [person(.3, 'B')])
            self.assertEqual(self.tracker.target.track_id, 'A')
        for t in (1.28, 1.44, 1.60):
            self.feed(t, [person(.3, 'B')])
        self.assertEqual(self.tracker.target.track_id, 'B')

    def test_explicit_id_and_point_selection_without_identity_claim(self):
        self.lock(.5)
        self.tracker.explicit_target = 'B'
        for i in range(1, 8):
            self.feed(.48+i*.16, [person(.5, 'A'), person(.2, 'B')])
        self.assertEqual(self.tracker.target.track_id, 'B')
        self.tracker.explicit_target = None
        self.tracker.explicit_point = (.7, .5)
        for i in range(8, 16):
            self.feed(.48+i*.16, [person(.2, None), person(.7, None)])
        self.assertAlmostEqual(self.tracker.target.x, .7)
        self.assertIsNone(self.tracker.explicit_point)

    def test_geometry_association_when_detector_has_no_id(self):
        self.lock(.5, None)
        self.feed(.64, [person(.54, None), person(.1, None)])
        self.assertAlmostEqual(self.tracker.target.x, .54)

    def test_existing_temporary_id_wins_over_nearer_unidentified_box(self):
        self.lock(.5)
        self.feed(.64, [person(.501, None), person(.6, 'A')])
        self.assertEqual(self.tracker.target.track_id, 'A')
        self.assertAlmostEqual(self.tracker.target.x, .6)

    def test_ambiguous_crossing_holds_instead_of_claiming_identity(self):
        self.lock(.5, None)
        last = self.tracker.last_seen
        self.feed(.64, [person(.45, None), person(.55, None)])
        self.assertEqual(self.tracker.last_seen, last)

    def test_outlier_and_low_confidence_do_not_teleport_target(self):
        self.lock(.15)
        self.feed(.64, [person(.95, 'A')])
        self.assertAlmostEqual(self.tracker.target.x, .15)
        self.feed(.80, [person(.2, 'A', score=.1)])
        self.assertAlmostEqual(self.tracker.target.x, .15)

    def test_replayed_stale_future_nan_and_overfull_frames_rejected(self):
        self.now[0] = 1
        self.tracker.observe(packet(1, [person(.5)], seq=10))
        for data in (packet(1, [], seq=10), packet(.9, [], seq=11), packet(0, []),
                     packet(2, []), packet(1.01, [dict(person(.5), x=float('nan'))]),
                     packet(1.01, [person(.5, str(i)) for i in range(17)])):
            with self.subTest(data=data):
                with self.assertRaises((ValueError, TypeError)):
                    self.tracker.observe(data)

    def test_camera_restart_clears_temporary_selection(self):
        self.lock()
        self.tracker.explicit_target = 'A'
        self.now[0] = .64
        self.tracker.observe(packet(.64, [person(.8, 'A')], seq=1, stream='new-camera-session'))
        self.assertIsNone(self.tracker.target)
        self.assertIsNone(self.tracker.explicit_target)

    def test_slew_dead_zone_frequency_and_loss_return(self):
        previous = .5
        commands = []
        for i in range(600):
            t = self.now[0] = i*.05
            if i % 4 == 0 and t < 8:
                self.tracker.observe(packet(t, [person(.8 + .003*math.sin(t), 'A')]))
            intent = self.tracker.step()
            self.assertLessEqual(abs(self.tracker.position-previous), self.settings.max_speed*.05+1e-9)
            previous = self.tracker.position
            if intent:
                commands.append((t, intent))
                self.assertTrue(1300 <= intent['estimated_us'] <= 2200)
                self.assertTrue(intent['command'].startswith('GAZE:X:'))
        for (before, _), (after, _) in zip(commands, commands[1:]):
            self.assertGreaterEqual(after-before, 1/self.settings.command_hz-1e-9)
        self.assertFalse([v for t, v in commands if 5 < t < 7.5])
        self.assertEqual(self.tracker.mode(), 'IDLE')
        self.assertAlmostEqual(self.tracker.position, .5)
        self.assertFalse(self.tracker.snapshot()['vertical_actuation'])

    def test_inversion_only_changes_horizontal_mapping(self):
        self.tracker = GazeTracker(replace(self.settings, invert_x=True), clock=lambda: self.now[0])
        self.lock(.8)
        self.assertLess(self.tracker.filtered_x, .5)
        self.assertEqual(self.tracker.target.y, .5)

    def test_unknown_haar_confidence_is_not_a_person(self):
        face = dict(person(.5), kind='face', score=None)
        for t in (0, .2, .4, .6):
            self.feed(t, [face])
        self.assertIsNone(self.tracker.target)
        with self.assertRaises(ValueError):
            Detection(**dict(face, kind='person'))


class RuntimeTests(unittest.TestCase):
    def setUp(self):
        self.now = [0.0]
        self.runtime = GazeRuntime(NoHardware(), GazeSettings(enabled=True),
                                   clock=lambda: self.now[0], resource_guard=lambda _: True)
        self.addCleanup(self.runtime.close)

    def advance(self, start=0, count=100):
        for i in range(count):
            t = self.now[0] = start+i*.05
            if i % 4 == 0:
                self.runtime.observe(packet(t, [person(.8)]))
            self.runtime.tick()

    def test_shadow_output_no_hardware_and_no_idle_after_each_gaze(self):
        self.advance()
        commands = [v['command'] for v in self.runtime.snapshot()['recent_commands']]
        self.assertEqual(commands.count('MODE:TRACKING'), 1)
        self.assertTrue(any(v.startswith('GAZE:X:') for v in commands))
        self.assertNotIn('MODE:IDLE', commands)
        self.assertLessEqual(len(commands), 64)

    def test_stationary_keepalive_keeps_same_position_without_idle_or_jitter(self):
        self.advance(count=240)
        values = [v for v in self.runtime.snapshot()['recent_commands'] if v['at'] > 8]
        self.assertGreater(len(values), 3)
        self.assertTrue(all(v['command'].startswith('GAZE:X:') for v in values))
        self.assertEqual(len(set(v['command'] for v in values)), 1)

    def test_proposed_real_stop_reaches_firmware_and_blocks_further_gaze(self):
        eyes = EyesController(simulate=True, firmware_version='0.5')
        self.addCleanup(eyes.close)
        eyes.start()
        r = GazeRuntime(eyes, GazeSettings(simulation=False, hardware_authorized=True),
                        clock=lambda: self.now[0], resource_guard=lambda _: True)
        self.addCleanup(r.close)
        eyes.set_intent_observer(r.note_command)
        r.control(mode='STOP')
        self.assertEqual(eyes._serial.writes[-1], b'STOP\n')
        self.assertEqual(eyes.firmware_mode, 'STOP')
        self.assertEqual(r.snapshot()['mode'], 'STOP')

    def test_stop_manual_interaction_priority_and_explicit_resume(self):
        self.advance()
        r = self.runtime
        r.set_interaction(True)
        self.assertEqual(r.snapshot()['mode'], 'INTERACTION')
        r.note_command('EXPR:HAPPY')
        self.assertEqual(r.snapshot()['mode'], 'MANUAL')
        r.note_command('STOP')
        self.assertEqual(r.snapshot()['mode'], 'STOP')
        before = r.snapshot()['sent']
        self.advance(5, 10)
        self.assertEqual(r.snapshot()['sent'], before)
        with patch.object(r, 'start'):
            r.control(enabled=True, mode='TRACKING')
            self.assertEqual(r.snapshot()['mode'], 'STOP')
            r.control(mode='TRACKING', resume=True)
        self.assertEqual(r.snapshot()['mode'], 'TRACKING')

    def test_v04_real_request_and_unauthorized_startup_fail_closed(self):
        with self.assertRaises(PermissionError):
            self.runtime.control(enabled=True, simulation=False)
        r = GazeRuntime(NoHardware(), GazeSettings(enabled=True, simulation=False, hardware_authorized=True),
                        clock=lambda: self.now[0], resource_guard=lambda _: True)
        self.addCleanup(r.close)
        r.observe(packet(0, [person(.5)]))
        r.tick()
        self.assertEqual(r.snapshot()['sent'], 0)
        self.assertEqual(r.snapshot()['last_error'], 'hardware_not_authorized_or_unsupported')

    def test_resource_pressure_blocks_tracking(self):
        r = self.runtime
        r._resource_guard = lambda _: False
        self.advance()
        self.assertFalse(r.snapshot()['resource_ok'])
        self.assertEqual(r.snapshot()['sent'], 0)

    def test_proposed_v05_negotiation_and_stop_preemption(self):
        eyes = EyesController(simulate=True, firmware_version='0.5')
        self.addCleanup(eyes.close)
        eyes.start()
        r = GazeRuntime(eyes, GazeSettings(enabled=True, simulation=False, hardware_authorized=True),
                        clock=lambda: self.now[0], resource_guard=lambda _: True)
        self.addCleanup(r.close)
        eyes.set_intent_observer(r.note_command)
        for i in range(80):
            self.now[0] = i*.05
            if i % 4 == 0:
                r.observe(packet(self.now[0], [person(.8)]))
            r.tick()
        self.assertTrue(eyes.gaze_verified)
        self.assertEqual(eyes.firmware_mode, 'TRACKING')
        eyes.happy()
        self.assertEqual(eyes.firmware_mode, 'INTERACTION')
        eyes.stop()
        size = len(eyes._serial.writes)
        self.now[0] += 1
        r.tick()
        self.assertEqual(len(eyes._serial.writes), size)
        self.assertEqual(r.snapshot()['mode'], 'STOP')

    def test_real_waits_for_explicit_start_without_opening_usb_or_counting_errors(self):
        eyes = EyesController(simulate=True, firmware_version='0.5')
        self.addCleanup(eyes.close)
        runtime = GazeRuntime(eyes, GazeSettings(enabled=True,simulation=False,hardware_authorized=True),
                              clock=lambda:self.now[0],resource_guard=lambda _:True)
        self.addCleanup(runtime.close)
        for i in range(80):
            self.now[0]=i*.05
            if i%4==0:runtime.observe(packet(self.now[0],[person(.8)]))
            runtime.tick()
        self.assertIsNone(eyes._serial)
        self.assertEqual(runtime.snapshot()['output_errors'],0)
        self.assertEqual(runtime.snapshot()['last_error'],'awaiting_explicit_start')

    def test_listening_pose_releases_to_idle_without_target_and_stop_stays_prioritary(self):
        eyes=EyesController(simulate=True,firmware_version='0.5');self.addCleanup(eyes.close)
        eyes.start()
        runtime=GazeRuntime(eyes,GazeSettings(enabled=True,simulation=False,hardware_authorized=True),
                            clock=lambda:self.now[0],resource_guard=lambda _:True)
        self.addCleanup(runtime.close);eyes.set_intent_observer(runtime.note_command)
        runtime.set_interaction(True);eyes.listening();runtime.note_listening_hold()
        self.assertTrue(runtime.snapshot()['listening_hold'])
        runtime.set_interaction(False)
        self.now[0]=4;runtime.tick()
        self.now[0]=4.2;runtime.tick()
        self.assertEqual(eyes.firmware_mode,'IDLE')
        self.assertFalse(runtime.snapshot()['listening_hold'])
        runtime.set_interaction(True);eyes.listening();runtime.note_listening_hold()
        eyes.stop();runtime.set_interaction(False)
        count=len(eyes._serial.writes);self.now[0]=9;runtime.tick()
        self.assertEqual(len(eyes._serial.writes),count)
        self.assertEqual(eyes.firmware_mode,'STOP')

    def test_preempted_intent_is_never_written_after_waiting_for_serial_lock(self):
        eyes = EyesController(simulate=True, firmware_version='0.5')
        self.addCleanup(eyes.close)
        eyes.start()
        eyes.send_tracking_intent('CAPS', lambda: True)
        eyes.send_tracking_intent('MODE:TRACKING', lambda: True)
        permitted = threading.Event()
        permitted.set()
        with eyes._lock:
            thread = threading.Thread(target=lambda: eyes.send_tracking_intent('GAZE:X:900', permitted.is_set))
            thread.start()
            permitted.clear()
            eyes.stop()
        thread.join(1)
        self.assertFalse(thread.is_alive())
        self.assertNotIn(b'GAZE:X:900\n', eyes._serial.writes)
        self.assertEqual(eyes._serial.writes[-1], b'STOP\n')

    def test_v04_tracking_fails_without_open_or_reset(self):
        factory = Mock()
        eyes = EyesController('/dev/test', factory=factory)
        with self.assertRaises(EyesProtocolError):
            eyes.send_tracking_intent('GAZE:X:500', lambda: True)
        factory.assert_not_called()
        future = EyesController(simulate=True, firmware_version='0.5')
        for command in ('GAZE:Y:500', 'GAZE:X:1001', 'GAZE:X:-1', 'GAZE:X:NaN', 'GAZE:X:0500'):
            with self.assertRaises(ValueError):
                future.send_tracking_intent(command, lambda: True)

    def test_proposed_profile_rejects_actual_v04_banner(self):
        from volpe.eyes import SimulatedSerial
        wire = SimulatedSerial('0.4')
        eyes = EyesController('/dev/test', firmware_version='0.5',
                              factory=Mock(return_value=wire), sleep=Mock())
        with self.assertRaises(EyesProtocolError):
            eyes.connect()
        self.assertEqual(wire.writes, [b'STATUS\n'])
        self.assertFalse(wire.is_open)

    def test_diagnostic_and_html_are_standalone_without_hardware(self):
        with tempfile.TemporaryDirectory() as folder:
            html = Path(folder)/'gaze.html'
            result = simulate(4, 'multiple', html=html, quiet=True)
            self.assertFalse(result['hardware_access'])
            self.assertLessEqual(result['max_commands_in_one_second'], 8)
            self.assertIn('Aucune commande', html.read_text(encoding='utf-8'))
            self.assertIsNotNone(result['final']['target'])


if __name__ == '__main__':
    unittest.main()
